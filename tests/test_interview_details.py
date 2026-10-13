from pathlib import Path

import pytest

from criterion_closet_bot import interview_details as details

FIXTURES = Path(__file__).parent / "fixtures"

DEL_TORO_PICKS = [
    ("The Red Shoes", "Michael Powell and Emeric Pressburger", "https://www.criterion.com/films/233-the-red-shoes"),
    ("The 400 Blows", "François Truffaut", "https://www.criterion.com/films/151-the-400-blows"),
    ("Charade", "Stanley Donen", "https://www.criterion.com/films/603-charade"),
    ("Crumb", "Terry Zwigoff", "https://www.criterion.com/films/2104-crumb"),
    ("The Thin Red Line", "Terrence Malick", "https://www.criterion.com/films/27513-the-thin-red-line"),
    ("The Magician", "Ingmar Bergman", "https://www.criterion.com/films/27521-the-magician"),
    ("Repulsion", "Roman Polanski", "https://www.criterion.com/films/404-repulsion"),
    ("Paths of Glory", "Stanley Kubrick", "https://www.criterion.com/films/27522-paths-of-glory"),
]


def assert_del_toro_2010(result: dict) -> None:
    """Shared expectations for the first Closet Picks interview, used by the offline and live tests."""
    assert "vimeo.com" in result["video_url"]
    assert "769121526" in result["video_url"]
    assert result["description"].startswith("In the very first entry in our Closet Picks series")
    picks = result["picks"]
    assert len(picks) == 8
    assert [(p["title"], p["director"], p["url"]) for p in picks] == DEL_TORO_PICKS
    assert all(p["type"] == "film" for p in picks)


def test_parse_del_toro_2010():
    html = (FIXTURES / "interview_detail_del_toro_2010.html").read_text(encoding="utf-8")
    assert_del_toro_2010(details.parse(html))


def test_parse_rejects_page_without_picks():
    with pytest.raises(ValueError):
        details.parse("<html><head><title>Just a moment...</title></head><body></body></html>")


def _rec(n, done=False):
    rec = {"name": f"n{n}", "shop_url": f"https://x/{n}"}
    if done:
        rec["details_crawled_at"] = "2026-01-01T00:00:00+00:00"
    return rec


def test_select_batch_takes_three_oldest_without_details():
    records = [_rec(1), _rec(2), _rec(3), _rec(4), _rec(5, done=True)]
    assert [r["name"] for r in details.select_batch(records)] == ["n4", "n3", "n2"]
    assert details.select_batch([_rec(1, done=True), _rec(2, done=True)]) == []
    assert [r["name"] for r in details.select_batch([_rec(1), _rec(2)])] == ["n2", "n1"]


def test_apply_details_only_touches_detail_fields():
    records = [_rec(1), _rec(2)]
    before = dict(records[1])
    payload = {"description": "d", "video_url": "https://vimeo.com/1", "picks": [{"title": "t"}]}
    details.apply_details(records, "https://x/2", payload)
    assert {k: v for k, v in records[1].items() if k not in details.DETAIL_FIELDS} == before
    assert set(details.DETAIL_FIELDS) <= set(records[1])
    assert records[1]["picks"] == [{"title": "t"}]
    assert "details_crawled_at" not in records[0]
    assert [r["name"] for r in details.select_batch(records)] == ["n1"]


class _FakeClient:
    """Returns the Del Toro fixture, except for URLs listed in `fail`."""

    def __init__(self, fail=()):
        self.fail = set(fail)
        self.requested = []

    def get_html(self, url, row_selector):
        self.requested.append(url)
        if url in self.fail:
            raise TimeoutError("boom")
        return (FIXTURES / "interview_detail_del_toro_2010.html").read_text(encoding="utf-8")


def test_crawl_batch_saves_each_page_and_skips_failures():
    records = [_rec(1), _rec(2), _rec(3), _rec(4), _rec(5)]
    client = _FakeClient(fail={"https://x/4"})
    saves = []
    done = details.crawl_batch(client, records, size=3, save=lambda: saves.append(1))
    assert client.requested == ["https://x/5", "https://x/4", "https://x/3"]  # oldest first
    assert done == 2 and len(saves) == 2
    assert [r["name"] for r in records if r.get("details_crawled_at")] == ["n3", "n5"]
    assert "details_crawled_at" not in records[3]  # failed page is retried next run
