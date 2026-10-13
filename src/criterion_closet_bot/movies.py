"""Crawler 2: every film and box set on the shop browse list, plus availability dates from "coming soon"."""
import logging
import re
from datetime import datetime

from bs4 import BeautifulSoup

from .export import carry_over
from .http import BASE_URL, FirefoxFetcher

log = logging.getLogger(__name__)

URL = f"{BASE_URL}/shop/browse/list"
ROW_SELECTOR = "tr.gridFilm"
COMING_SOON_URL = f"{BASE_URL}/shop/browse?popular=coming-soon"
COMING_SOON_SELECTOR = ".filmWrap"


def _text(row, selector: str) -> str:
    cell = row.select_one(selector)
    return " ".join(cell.get_text(" ", strip=True).split()) if cell else ""


def _countries(row) -> str:
    cell = row.select_one(".g-country")
    if not cell:
        return ""
    for comma in cell.select(".g-country__comma"):
        comma.decompose()
    return ", ".join(part for part in (s.strip() for s in cell.get_text("|").split("|")) if part)


def parse(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    records = []
    for row in soup.select("tr.gridFilm"):
        url = row.get("data-href", "")
        img = row.select_one("img")
        records.append(
            {
                "spine": _text(row, ".g-spine"),
                "title": _text(row, ".g-title"),
                "director": _text(row, ".g-director"),
                "country": _countries(row),
                "year": _text(row, ".g-year"),
                "type": "boxset" if "/boxsets/" in url else "film",
                "url": url,
                "image_url": img.get("src") if img else "",
                "available_date": None,  # filled in from the coming-soon page
            }
        )
    return records


def parse_coming_soon(html: str) -> dict[str, str]:
    """Return {url: "YYYY-MM-DD"} for each upcoming release on the coming-soon page."""
    soup = BeautifulSoup(html, "html.parser")
    dates = {}
    for wrap in soup.select(COMING_SOON_SELECTOR):
        link = wrap.find("a", href=True)
        label = wrap.select_one(".preorderText")
        if not link or not label:
            continue
        found = re.search(r"([A-Z][a-z]{2,8}\.? \d{1,2}, \d{4})", label.get_text(" ", strip=True))
        try:
            dates[link["href"]] = datetime.strptime(found.group(1).replace(".", ""), "%b %d, %Y").date().isoformat()
        except (AttributeError, ValueError):
            log.warning("could not read availability date %r for %s", label.get_text(strip=True), link["href"])
    return dates


def apply_availability(records: list[dict], dates: dict[str, str]) -> list[str]:
    """Set `available_date` on every record. Returns the dated URLs that match no record."""
    for rec in records:
        rec["available_date"] = dates.get(rec["url"])
    known = {rec["url"] for rec in records}
    return [url for url in dates if url not in known]


def crawl(client: FirefoxFetcher, previous: list[dict] | None = None) -> list[dict]:
    # The list page ships the complete list (the "N Results" count matches the row count), so there is no pagination.
    records = parse(client.get_html(URL, ROW_SELECTOR))
    try:
        dates = parse_coming_soon(client.get_html(COMING_SOON_URL, COMING_SOON_SELECTOR))
    except Exception as exc:  # keep the fresh list and the last known dates rather than failing the whole run
        log.warning("coming-soon page failed (%s); keeping available_date from the previous run", exc)
        return carry_over(previous, records, "url", ("available_date",))
    for url in apply_availability(records, dates):
        log.warning("coming-soon title not in the movie list, skipped: %s", url)
    log.info("%d movies have an upcoming availability date", sum(1 for r in records if r["available_date"]))
    return records
