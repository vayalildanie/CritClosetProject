"""Pipeline-level guarantees: repeat runs are idempotent, and every path that writes a file writes the same shape.

Later consumers (the daily email report, the public site) read these files without knowing which path wrote them.
"""
import json
from pathlib import Path

from criterion_closet_bot import cli, movies, sitemap

FIXTURES = Path(__file__).parent / "fixtures"
CATALOG = [
    {"url": "https://www.criterion.com/boxsets/397-3-films-by-louis-malle", "type": "boxset", "lastmod": "a"},
    {"url": "https://www.criterion.com/films/151-the-400-blows", "type": "film", "lastmod": "b"},
]


def _fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def _saved_list():
    return f"<html><head><title>Browse</title></head><body><p>3 Results</p>{_fixture('movies.html')}</body></html>"


def _empty_diff(path: Path) -> bool:
    diff = json.loads(path.read_text(encoding="utf-8"))
    return diff["added"] == [] and diff["removed"] == [] and diff["changed"] == []


def test_catalog_rerun_on_unchanged_sitemap_reports_no_changes(monkeypatch, tmp_path):
    monkeypatch.setattr(sitemap, "crawl", lambda: [dict(r) for r in CATALOG])
    for _ in range(2):
        assert cli.main(["catalog", "--output-dir", str(tmp_path)]) == 0
    assert _empty_diff(tmp_path / "changes_catalog.json")


def test_saved_page_reimport_reports_no_changes(monkeypatch, tmp_path):
    saved = tmp_path / "list.html"
    saved.write_text(_saved_list(), encoding="utf-8")
    for _ in range(2):
        assert cli.main(["movies", "--from-file", str(saved), "--output-dir", str(tmp_path)]) == 0
    assert _empty_diff(tmp_path / "changes_movies.json")


def test_browser_crawl_and_saved_import_write_the_same_fields():
    class Client:
        def get_html(self, url, row_selector):
            return _fixture("coming_soon.html") if url == movies.COMING_SOON_URL else _fixture("movies.html")

    crawled = movies.crawl(Client())
    imported = movies.from_files(_saved_list(), _fixture("coming_soon.html"))
    assert crawled == imported  # same rows, same fields, same dates


def test_catalog_urls_join_to_movie_urls():
    """The sitemap and the list page must use the same URL form, or every title looks missing."""
    catalog = sitemap.parse(_fixture("sitemap_boxsets.xml"), "boxset")
    rows = movies.parse(_fixture("movies.html"))
    assert sitemap.missing_from(catalog, rows) == []
