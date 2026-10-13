from pathlib import Path

import pytest

from criterion_closet_bot import movies
from criterion_closet_bot.diff import compute_diff

FIXTURES = Path(__file__).parent / "fixtures"
SHOP = "https://www.criterion.com/films/29034-the-shop-around-the-corner"
SARA = "https://www.criterion.com/boxsets/9119-eclipse-series-50-sara-gomez-s-revolutionary-cuba"
MALLE = "https://www.criterion.com/boxsets/397-3-films-by-louis-malle"  # the only coming-soon URL also in movies.html


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_coming_soon():
    assert movies.parse_coming_soon(_read("coming_soon.html")) == {
        SHOP: "2026-12-15",
        SARA: "2026-12-15",
        MALLE: "2026-11-03",
    }
    assert movies.parse_coming_soon("<html><body><div class='filmWrap'><a href='x'></a></div></body></html>") == {}


def test_apply_availability():
    records = [{"url": MALLE}, {"url": "https://x/other"}]
    unmatched = movies.apply_availability(records, {MALLE: "2026-11-03", SHOP: "2026-12-15"})
    assert records == [{"url": MALLE, "available_date": "2026-11-03"}, {"url": "https://x/other", "available_date": None}]
    assert unmatched == [SHOP]


class _FakeClient:
    def __init__(self, fail_coming_soon=False):
        self.fail_coming_soon = fail_coming_soon

    def get_html(self, url, row_selector):
        if url == movies.COMING_SOON_URL:
            if self.fail_coming_soon:
                raise TimeoutError("Just a moment...")
            return _read("coming_soon.html")
        assert url == movies.URL
        return _read("movies.html")


def test_crawl_merges_both_pages():
    records = movies.crawl(_FakeClient())
    assert len(records) == 3 and all("available_date" in r for r in records)
    assert {r["url"]: r["available_date"] for r in records}[MALLE] == "2026-11-03"
    assert sum(1 for r in records if r["available_date"]) == 1


def test_crawl_keeps_previous_dates_when_coming_soon_fails():
    previous = [{"url": MALLE, "available_date": "2026-10-01", "title": "old title"}]
    records = movies.crawl(_FakeClient(fail_coming_soon=True), previous=previous)
    by_url = {r["url"]: r for r in records}
    assert by_url[MALLE]["available_date"] == "2026-10-01"  # kept from the previous run
    assert by_url[MALLE]["title"] == "3 Films by Louis Malle"  # list data is still current
    assert sum(1 for r in records if r["available_date"]) == 1


def test_list_failure_is_not_swallowed():
    class Broken:
        def get_html(self, url, row_selector):
            raise TimeoutError("list page")

    with pytest.raises(TimeoutError):
        movies.crawl(Broken())


def test_diff_reports_available_date_change():
    old = [{"url": "u", "title": "T", "available_date": "2026-12-15"}]
    new = [{"url": "u", "title": "T", "available_date": None}]
    changed = compute_diff(old, new, "url")["changed"]
    assert changed == [{"key": "u", "title": "T", "changes": {"available_date": ["2026-12-15", None]}}]
