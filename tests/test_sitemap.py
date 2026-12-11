"""Offline tests for the sitemap catalog watcher (no network)."""
import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import pytest

from criterion_closet_bot import cli, sitemap
from criterion_closet_bot.errors import EXIT_INCOMPLETE, EXIT_STALE, StaleSourceError

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
BLOWS = "https://www.criterion.com/films/151-the-400-blows"
MALLE = "https://www.criterion.com/boxsets/397-3-films-by-louis-malle"


def _xml(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def _http_date(dt):
    return format_datetime(dt, usegmt=True)


# --- parsing ----------------------------------------------------------------------------------------------------------

def test_parse_reads_url_lastmod_and_type():
    records = sitemap.parse(_xml("sitemap_films.xml"), "film")
    assert len(records) == 3
    assert {"url": BLOWS, "type": "film", "lastmod": "2026-09-21T20:00:18-04:00"} in records
    assert sitemap.parse(_xml("sitemap_boxsets.xml"), "boxset") == [
        {"url": MALLE, "type": "boxset", "lastmod": "2026-11-20T09:00:11-05:00"}
    ]


def test_parse_rejects_html_or_other_non_sitemap_content():
    with pytest.raises(ValueError):
        sitemap.parse("<html><head><title>Just a moment...</title></head></html>", "film")
    with pytest.raises(ValueError):
        sitemap.parse("not xml at all", "film")


def test_parse_rejects_urls_outside_the_expected_criterion_path():
    xml = ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           "<url><loc>https://evil.example/films/1-x</loc></url></urlset>")
    with pytest.raises(ValueError):
        sitemap.parse(xml, "film")
    xml = xml.replace("https://evil.example/films/1-x", "https://www.criterion.com/boxsets/1-x")
    with pytest.raises(ValueError):  # a box set URL in the films sitemap
        sitemap.parse(xml, "film")


# --- freshness --------------------------------------------------------------------------------------------------------

def test_fresh_sitemap_passes():
    sitemap.check_fresh("films", _http_date(NOW - timedelta(hours=8)), now=NOW)


def test_stale_sitemap_raises():
    with pytest.raises(StaleSourceError):
        sitemap.check_fresh("films", _http_date(NOW - timedelta(days=4)), now=NOW)


def test_missing_last_modified_is_tolerated():
    sitemap.check_fresh("films", None, now=NOW)


# --- crawl with a fake HTTP layer -------------------------------------------------------------------------------------

def _fake_fetch(age=timedelta(hours=8), bodies=None, base=NOW):
    """`base` is "now" for the Last-Modified header: NOW for crawl() tests, the real clock for CLI tests."""
    bodies = bodies or {sitemap.SITEMAPS["film"]: _xml("sitemap_films.xml"),
                        sitemap.SITEMAPS["boxset"]: _xml("sitemap_boxsets.xml")}
    requested = []

    def fetch(url):
        requested.append(url)
        return bodies[url], {"Last-Modified": _http_date(base - age), "Server": "AmazonS3"}

    fetch.requested = requested
    return fetch


def test_crawl_combines_films_and_boxsets_sorted_by_url():
    fetch = _fake_fetch()
    records = sitemap.crawl(fetch, now=NOW, pause=0)
    assert [r["url"] for r in records] == sorted(r["url"] for r in records)
    assert len(records) == 4 and {r["type"] for r in records} == {"film", "boxset"}
    assert fetch.requested == [sitemap.SITEMAPS["film"], sitemap.SITEMAPS["boxset"]]


def test_crawl_raises_when_a_sitemap_is_stale():
    with pytest.raises(StaleSourceError):
        sitemap.crawl(_fake_fetch(age=timedelta(days=10)), now=NOW, pause=0)


def test_missing_from_movies_lists_catalog_urls_not_in_movies_json():
    catalog = [{"url": BLOWS}, {"url": MALLE}]
    assert sitemap.missing_from(catalog, [{"url": MALLE}]) == [BLOWS]
    assert sitemap.missing_from(catalog, None) == []


def test_missing_from_matches_on_type_and_id_not_slug():
    """The sitemap spells non-ASCII titles differently (8½ -> "150-8", Kaurismäki -> "kaurismaeki")."""
    catalog = [{"url": "https://www.criterion.com/films/150-8"},
               {"url": "https://www.criterion.com/boxsets/564-eclipse-series-12-aki-kaurismaeki-s-proletariat-trilogy"}]
    movies = [{"url": "https://www.criterion.com/films/150-8-1-2"},
              {"url": "https://www.criterion.com/films/564-blood-for-dracula"}]  # same number, but a film
    assert sitemap.missing_from(catalog, movies) == [catalog[1]["url"]]


# --- CLI --------------------------------------------------------------------------------------------------------------

def _live_fetch(**kwargs):
    return _fake_fetch(base=datetime.now(timezone.utc), **kwargs)


def _run(monkeypatch, tmp_path, fetch):
    monkeypatch.setattr(sitemap, "http_get", fetch)
    monkeypatch.setattr(sitemap, "PAUSE", 0)
    return cli.main(["catalog", "--output-dir", str(tmp_path)])


def test_cli_catalog_writes_baseline_then_diff(monkeypatch, tmp_path):
    fresh = _live_fetch(age=timedelta(hours=1))
    assert _run(monkeypatch, tmp_path, fresh) == 0
    data = json.loads((tmp_path / "catalog.json").read_text(encoding="utf-8"))
    assert len(data) == 4
    assert not (tmp_path / "changes_catalog.json").exists()  # first run is the baseline

    films = _xml("sitemap_films.xml").replace("2026-09-21T20:00:18-04:00", "2026-12-09T10:00:00-05:00")
    films = films.replace("85-revanche", "99999-a-new-film")
    second = _live_fetch(age=timedelta(hours=1), bodies={sitemap.SITEMAPS["film"]: films,
                                                         sitemap.SITEMAPS["boxset"]: _xml("sitemap_boxsets.xml")})
    assert _run(monkeypatch, tmp_path, second) == 0
    diff = json.loads((tmp_path / "changes_catalog.json").read_text(encoding="utf-8"))
    assert [r["url"] for r in diff["added"]] == ["https://www.criterion.com/films/99999-a-new-film"]
    assert [r["url"] for r in diff["removed"]] == ["https://www.criterion.com/films/85-revanche"]
    assert [c["key"] for c in diff["changed"]] == [BLOWS]


def test_cli_catalog_stale_sitemap_keeps_previous_output(monkeypatch, tmp_path):
    previous = [{"url": BLOWS, "type": "film", "lastmod": "x"}]
    (tmp_path / "catalog.json").write_text(json.dumps(previous), encoding="utf-8")
    assert _run(monkeypatch, tmp_path, _live_fetch(age=timedelta(days=10))) == EXIT_STALE
    assert json.loads((tmp_path / "catalog.json").read_text(encoding="utf-8")) == previous


def test_cli_catalog_refuses_sharp_drop(monkeypatch, tmp_path):
    previous = [{"url": f"https://www.criterion.com/films/{i}-x", "type": "film", "lastmod": "x"} for i in range(50)]
    (tmp_path / "catalog.json").write_text(json.dumps(previous), encoding="utf-8")
    assert _run(monkeypatch, tmp_path, _live_fetch()) == EXIT_INCOMPLETE
    assert json.loads((tmp_path / "catalog.json").read_text(encoding="utf-8")) == previous
