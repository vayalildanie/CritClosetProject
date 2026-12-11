"""Catalog watcher: every film and box set URL from Criterion's public sitemap, with its last-modified date.

The sitemap is the one robots.txt names (http://sitemap.criterion.com/index.xml). It is static XML on Amazon S3,
not behind Cloudflare, and regenerated daily (about 04:30 UTC). Two small requests per run cover the whole catalog,
coming-soon titles included, so additions and removals are caught within a day without a browser.

It has URLs only (no spine, director, country or year). The URLs use the same form as `url` in movies.json, so the
two join directly. `lastmod` changes for reasons other than catalog edits (probably price or stock), so a changed
lastmod means "worth a look", not proof that a field changed.

Plain HTTP is used because the S3 host does not serve HTTPS. Responses are therefore validated: each must be a
sitemap <urlset> whose URLs all sit under the expected criterion.com path.
"""
import logging
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from .errors import StaleSourceError
from .http import BASE_URL

log = logging.getLogger(__name__)

SITEMAPS = {
    "film": "http://sitemap.criterion.com/films.xml",
    "boxset": "http://sitemap.criterion.com/boxsets.xml",
}
URL_PREFIX = {"film": f"{BASE_URL}/films/", "boxset": f"{BASE_URL}/boxsets/"}
FIELDS = ("url", "type", "lastmod")
MAX_AGE = timedelta(days=3)  # regenerated daily; older than this means the sitemap has stopped updating
PAUSE = 2.0  # seconds between the two requests
USER_AGENT = "criterion-closet-bot (personal, non-commercial; reads the public sitemap once a day)"
_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def http_get(url: str) -> tuple[str, dict]:
    """Fetch `url` and return (body, headers). Raises on network errors and non-2xx responses."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read().decode("utf-8")
        headers = dict(response.headers.items())
    if headers.get("Server") != "AmazonS3":
        log.warning("%s: unexpected Server header %r (expected AmazonS3)", url, headers.get("Server"))
    return body, headers


def parse(xml: str, kind: str) -> list[dict]:
    """Return [{url, type, lastmod}] from one sitemap. Raises ValueError if it is not the expected sitemap."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise ValueError(f"{kind} sitemap is not valid XML: {exc}") from exc
    if root.tag != f"{_NS}urlset":
        raise ValueError(f"{kind} sitemap: expected <urlset>, got <{root.tag}>")
    prefix = URL_PREFIX[kind]
    records = []
    for entry in root.iter(f"{_NS}url"):
        url = (entry.findtext(f"{_NS}loc") or "").strip()
        if not url.startswith(prefix):
            raise ValueError(f"{kind} sitemap: unexpected URL {url!r} (expected it to start with {prefix})")
        lastmod = (entry.findtext(f"{_NS}lastmod") or "").strip() or None
        records.append({"url": url, "type": kind, "lastmod": lastmod})
    return records


def check_fresh(label: str, last_modified: str | None, now: datetime | None = None, max_age: timedelta = MAX_AGE) -> None:
    """Raise StaleSourceError if the HTTP Last-Modified date is older than `max_age`."""
    if not last_modified:
        log.warning("%s sitemap has no Last-Modified header; cannot check that it is current", label)
        return
    modified = parsedate_to_datetime(last_modified)
    age = (now or datetime.now(timezone.utc)) - modified
    if age > max_age:
        raise StaleSourceError(f"{label} sitemap was last regenerated {modified.isoformat()} "
                               f"({age.days} days ago); it may have stopped updating")


def crawl(fetch=None, now: datetime | None = None, pause: float | None = None) -> list[dict]:
    """Fetch and parse the film and box set sitemaps. Returns all records sorted by URL."""
    fetch = fetch or http_get
    pause = PAUSE if pause is None else pause
    records = []
    for i, (kind, url) in enumerate(SITEMAPS.items()):
        if i:
            time.sleep(pause)
        log.info("GET %s", url)
        body, headers = fetch(url)
        check_fresh(kind, headers.get("Last-Modified"), now)
        found = parse(body, kind)
        log.info("%s sitemap: %d URLs", kind, len(found))
        records.extend(found)
    return sorted(records, key=lambda r: r["url"])


_TITLE_ID = re.compile(r"/(films|boxsets)/(\d+)")


def title_key(url: str) -> tuple[str, str] | str:
    """("films" | "boxsets", Criterion's numeric ID) for a title URL, or the URL itself if it has no ID.

    The slug after the ID is not stable between sources: the sitemap writes 8½ as "150-8" and Kaurismäki as
    "kaurismaeki". The type matters too, because films and box sets have separate ID ranges (/films/564 is not
    /boxsets/564).
    """
    found = _TITLE_ID.search(url or "")
    return (found.group(1), found.group(2)) if found else url


def missing_from(catalog: list[dict], movies: list[dict] | None) -> list[str]:
    """Catalog URLs with no row in movies.json (new titles the full list has not been refreshed for).

    Matched on title_key (type + ID), so a title spelled differently in the two sources still counts as present.
    """
    if movies is None:
        return []
    known = {title_key(m.get("url", "")) for m in movies}
    return [r["url"] for r in catalog if title_key(r["url"]) not in known]
