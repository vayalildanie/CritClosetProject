"""Offline tests for bot-protection handling, the truncated-crawl guard and the CLI exit codes."""
import json
from pathlib import Path

import pytest

from criterion_closet_bot import cli, details_cli, interview_details, interviews, movies, sitemap
from criterion_closet_bot.errors import EXIT_BLOCKED, EXIT_INCOMPLETE, ChallengeError, IncompleteCrawlError
from criterion_closet_bot.export import check_not_truncated
from criterion_closet_bot.http import is_challenge, wait_for_rows

FIXTURES = Path(__file__).parent / "fixtures"


# --- challenge detection -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("title", ["Just a moment...", "just a moment", "Attention Required! | Cloudflare",
                                   "Verify you are human"])
def test_is_challenge_recognises_cloudflare_titles(title):
    assert is_challenge(title)


@pytest.mark.parametrize("title", ["Search all Closet Picks", "Browse | The Criterion Collection", ""])
def test_is_challenge_ignores_real_pages(title):
    assert not is_challenge(title)


class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class _Page:
    """Scripted page: `states` is a list of (title, row_count), one per poll; the last state repeats."""

    def __init__(self, states):
        self.states = list(states)
        self.polls = 0

    def _state(self):
        return self.states[min(self.polls, len(self.states) - 1)]

    def title(self):
        return self._state()[0]

    def count(self, selector):
        n = self._state()[1]
        self.polls += 1
        return n

    def html(self):
        return "<html>ok</html>"


def _wait(page, clock, timeout=60, grace=20):
    return wait_for_rows(page, "https://x/list", "tr", timeout=timeout, challenge_grace=grace,
                         clock=clock, sleep=clock.sleep)


def test_wait_returns_html_once_row_count_is_stable():
    clock = _Clock()
    assert _wait(_Page([("List", 0), ("List", 5), ("List", 9), ("List", 9)]), clock) == "<html>ok</html>"


def test_challenge_that_clears_within_grace_is_fine():
    clock = _Clock()
    page = _Page([("Just a moment...", 0)] * 5 + [("List", 9), ("List", 9)])
    assert _wait(page, clock) == "<html>ok</html>"


def test_challenge_that_does_not_clear_fails_fast_with_challenge_error():
    clock = _Clock()
    with pytest.raises(ChallengeError) as err:
        _wait(_Page([("Just a moment...", 0)]), clock, timeout=60, grace=20)
    assert clock.now < 25  # gave up after the grace period, not the full 60 s timeout
    assert "https://x/list" in str(err.value)


def test_page_without_rows_and_without_challenge_times_out():
    clock = _Clock()
    with pytest.raises(TimeoutError) as err:
        _wait(_Page([("Some page", 0)]), clock, timeout=10)
    assert not isinstance(err.value, ChallengeError)


# --- truncated-crawl guard ------------------------------------------------------------------------------------------

def test_guard_allows_first_run_and_small_changes():
    check_not_truncated("movies", None, [{}] * 3)
    check_not_truncated("movies", [{}] * 100, [{}] * 95)
    check_not_truncated("movies", [{}] * 100, [{}] * 120)


def test_guard_rejects_a_sharp_drop():
    with pytest.raises(IncompleteCrawlError):
        check_not_truncated("movies", [{}] * 100, [{}] * 50)


def test_guard_rejects_empty_result():
    with pytest.raises(IncompleteCrawlError):
        check_not_truncated("movies", None, [])


# --- list CLI ---------------------------------------------------------------------------------------------------------

class _ScriptedClient:
    """Fake fetcher: `pages` maps URL -> HTML string or an exception to raise. Records every requested URL."""

    pages: dict = {}
    requested: list = []

    def __init__(self, delay=0, headless=True, **_):
        pass

    def get_html(self, url, row_selector):
        type(self).requested.append(url)
        result = type(self).pages[url]
        if isinstance(result, Exception):
            raise result
        return result


def _run_cli(monkeypatch, tmp_path, pages, *argv):
    _ScriptedClient.pages = pages
    _ScriptedClient.requested = []
    monkeypatch.setattr(cli, "FirefoxFetcher", _ScriptedClient)
    monkeypatch.setattr(sitemap, "crawl", lambda: [{"url": "https://www.criterion.com/films/1-x", "type": "film",
                                                     "lastmod": None}])  # `all` runs the catalog step first
    return cli.main([*argv, "--output-dir", str(tmp_path)])


def _fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_cli_stops_the_whole_run_when_challenged_and_keeps_previous_output(monkeypatch, tmp_path):
    previous = [{"shop_url": "https://x/1", "name": "kept"}]
    (tmp_path / "closet_picks_interviews.json").write_text(json.dumps(previous), encoding="utf-8")
    pages = {interviews.URL: ChallengeError("blocked")}

    assert _run_cli(monkeypatch, tmp_path, pages, "all") == EXIT_BLOCKED
    assert _ScriptedClient.requested == [interviews.URL]  # movies were never requested
    assert json.loads((tmp_path / "closet_picks_interviews.json").read_text(encoding="utf-8")) == previous
    assert not (tmp_path / "changes_interviews.json").exists()


def test_cli_blocked_on_movie_list_keeps_previous_movies(monkeypatch, tmp_path):
    previous = [{"url": "https://x/m", "title": "kept"}]
    (tmp_path / "movies.json").write_text(json.dumps(previous), encoding="utf-8")
    pages = {movies.URL: ChallengeError("blocked")}

    assert _run_cli(monkeypatch, tmp_path, pages, "movies") == EXIT_BLOCKED
    assert _ScriptedClient.requested == [movies.URL]  # no coming-soon request after the block
    assert json.loads((tmp_path / "movies.json").read_text(encoding="utf-8")) == previous


def test_cli_refuses_to_write_a_sharply_smaller_list(monkeypatch, tmp_path):
    previous = [{"url": f"https://x/{i}", "title": str(i)} for i in range(100)]
    (tmp_path / "movies.json").write_text(json.dumps(previous), encoding="utf-8")
    pages = {movies.URL: _fixture("movies.html"), movies.COMING_SOON_URL: _fixture("coming_soon.html")}

    assert _run_cli(monkeypatch, tmp_path, pages, "movies") == EXIT_INCOMPLETE
    assert json.loads((tmp_path / "movies.json").read_text(encoding="utf-8")) == previous
    assert not (tmp_path / "changes_movies.json").exists()


def test_cli_succeeds_on_a_normal_run(monkeypatch, tmp_path):
    pages = {movies.URL: _fixture("movies.html"), movies.COMING_SOON_URL: _fixture("coming_soon.html")}
    assert _run_cli(monkeypatch, tmp_path, pages, "movies") == 0
    assert len(json.loads((tmp_path / "movies.json").read_text(encoding="utf-8"))) == 3


# --- detail crawler ---------------------------------------------------------------------------------------------------

def _rec(n):
    return {"name": f"n{n}", "shop_url": f"https://x/{n}"}


def test_crawl_batch_stops_at_a_challenge_and_keeps_finished_pages():
    detail_html = _fixture("interview_detail_del_toro_2010.html")
    requested, saves = [], []

    class Client:
        def get_html(self, url, row_selector):
            requested.append(url)
            if url == "https://x/4":
                raise ChallengeError("blocked")
            return detail_html

    records = [_rec(1), _rec(2), _rec(3), _rec(4), _rec(5)]
    with pytest.raises(ChallengeError):
        interview_details.crawl_batch(Client(), records, size=3, save=lambda: saves.append(1))
    assert requested == ["https://x/5", "https://x/4"]  # nothing after the challenged page
    assert len(saves) == 1 and records[4].get("details_crawled_at")


def test_details_cli_returns_blocked_exit_code(monkeypatch, tmp_path):
    records = [_rec(1), _rec(2)]
    (tmp_path / "closet_picks_interviews.json").write_text(json.dumps(records), encoding="utf-8")
    _ScriptedClient.pages = {"https://x/2": ChallengeError("blocked")}
    _ScriptedClient.requested = []
    monkeypatch.setattr(details_cli, "FirefoxFetcher", _ScriptedClient)

    assert details_cli.main(["--output-dir", str(tmp_path), "--delay", "0"]) == EXIT_BLOCKED
    assert _ScriptedClient.requested == ["https://x/2"]
