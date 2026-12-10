"""Offline tests for importing a list page the user saved by hand (`criterion-closet-bot movies --from-file`)."""
import json
from pathlib import Path

import pytest

from criterion_closet_bot import cli, movies
from criterion_closet_bot.errors import EXIT_INCOMPLETE, IncompleteCrawlError

FIXTURES = Path(__file__).parent / "fixtures"
MALLE = "https://www.criterion.com/boxsets/397-3-films-by-louis-malle"


def _rows():
    return (FIXTURES / "movies.html").read_text(encoding="utf-8")


def _saved_page(results="3 Results", title="Browse | The Criterion Collection", rows=None):
    """A whole saved page around the fixture rows, as a browser's "Save Page As" would produce."""
    return (f"<!DOCTYPE html><html><head><title>{title}</title></head><body>"
            f"<div class='results-count'><span>{results}</span></div>{_rows() if rows is None else rows}"
            "</body></html>")


# --- stated result count ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [("1,891 Results", 1891), ("3 results", 3), ("Showing 12 Results", 12)])
def test_stated_count_reads_the_pages_own_count(text, expected):
    assert movies.stated_count(_saved_page(results=text)) == expected


def test_stated_count_is_none_when_the_page_does_not_say():
    assert movies.stated_count(_rows()) is None


# --- loading a saved list page ----------------------------------------------------------------------------------------

def test_load_saved_list_parses_rows():
    records = movies.load_saved_list(_saved_page())
    assert len(records) == 3 and MALLE in {r["url"] for r in records}


def test_load_saved_list_rejects_a_saved_challenge_page():
    with pytest.raises(IncompleteCrawlError, match="challenge"):
        movies.load_saved_list(_saved_page(title="Just a moment...", rows="", results=""))


def test_load_saved_list_rejects_a_page_without_rows():
    with pytest.raises(IncompleteCrawlError, match="no film rows"):
        movies.load_saved_list(_saved_page(rows="", results=""))


def test_load_saved_list_rejects_a_partly_saved_page():
    with pytest.raises(IncompleteCrawlError, match="1,891"):
        movies.load_saved_list(_saved_page(results="1,891 Results"))


def test_load_saved_list_accepts_a_page_without_a_stated_count():
    assert len(movies.load_saved_list(_saved_page(results=""))) == 3


# --- dates when importing ---------------------------------------------------------------------------------------------

def test_from_files_keeps_previous_dates_without_a_coming_soon_file():
    previous = [{"url": MALLE, "available_date": "2026-10-01"}]
    records = movies.from_files(_saved_page(), previous=previous)
    assert {r["url"]: r["available_date"] for r in records}[MALLE] == "2026-10-01"


def test_from_files_uses_a_saved_coming_soon_page():
    coming_soon = (FIXTURES / "coming_soon.html").read_text(encoding="utf-8")
    records = movies.from_files(_saved_page(), coming_soon, previous=[{"url": MALLE, "available_date": "x"}])
    assert {r["url"]: r["available_date"] for r in records}[MALLE] == "2026-11-03"


# --- CLI --------------------------------------------------------------------------------------------------------------

class _NoBrowser:
    """Any page load in file mode is a bug."""

    def __init__(self, *args, **kwargs):
        pass

    def get_html(self, url, row_selector):
        raise AssertionError(f"file import must not load {url}")


def _run(monkeypatch, tmp_path, *argv):
    monkeypatch.setattr(cli, "FirefoxFetcher", _NoBrowser)
    return cli.main([*argv, "--output-dir", str(tmp_path)])


def test_cli_imports_a_saved_page_without_loading_anything(monkeypatch, tmp_path):
    saved = tmp_path / "list.html"
    saved.write_text(_saved_page(), encoding="utf-8")
    previous = [{"url": MALLE, "title": "old", "available_date": "2026-10-01"}]
    (tmp_path / "movies.json").write_text(json.dumps(previous), encoding="utf-8")

    assert _run(monkeypatch, tmp_path, "movies", "--from-file", str(saved), "--allow-shrink") == 0
    written = json.loads((tmp_path / "movies.json").read_text(encoding="utf-8"))
    assert len(written) == 3
    assert {r["url"]: r["available_date"] for r in written}[MALLE] == "2026-10-01"
    diff = json.loads((tmp_path / "changes_movies.json").read_text(encoding="utf-8"))
    assert len(diff["added"]) == 2


def test_cli_saved_challenge_page_keeps_previous_output(monkeypatch, tmp_path):
    saved = tmp_path / "list.html"
    saved.write_text(_saved_page(title="Just a moment...", rows="", results=""), encoding="utf-8")
    previous = [{"url": MALLE, "title": "kept"}]
    (tmp_path / "movies.json").write_text(json.dumps(previous), encoding="utf-8")

    assert _run(monkeypatch, tmp_path, "movies", "--from-file", str(saved)) == EXIT_INCOMPLETE
    assert json.loads((tmp_path / "movies.json").read_text(encoding="utf-8")) == previous


def test_cli_from_file_is_only_for_the_movies_target(monkeypatch, tmp_path):
    saved = tmp_path / "list.html"
    saved.write_text(_saved_page(), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, tmp_path, "all", "--from-file", str(saved))
    assert exc.value.code == 2


def test_cli_missing_file_is_a_usage_error(monkeypatch, tmp_path):
    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, tmp_path, "movies", "--from-file", str(tmp_path / "nope.html"))
    assert exc.value.code == 2
