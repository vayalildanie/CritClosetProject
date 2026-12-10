"""Crawler 2: every film and box set on the shop browse list, plus availability dates from "coming soon"."""
import logging
import re
from datetime import datetime

from bs4 import BeautifulSoup

from .errors import IncompleteCrawlError
from .export import carry_over
from .http import BASE_URL, FirefoxFetcher, is_challenge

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


def stated_count(html: str) -> int | None:
    """The result count the list page states about itself ("1,891 Results"), or None if it does not say."""
    text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
    found = re.search(r"(\d[\d,]*)\s+Results\b", text, re.IGNORECASE)
    return int(found.group(1).replace(",", "")) if found else None


def load_saved_list(html: str) -> list[dict]:
    """Parse a list page the user saved by hand, refusing anything that is not a complete list page.

    Raises IncompleteCrawlError for a saved challenge page, a page with no rows, or a page whose row count does not
    match the count the page states (a page saved before it finished loading).
    """
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    records = parse(html)
    if not records:
        if is_challenge(title):
            raise IncompleteCrawlError(f"saved file is the bot-protection challenge page ({title!r}), not the list; "
                                       "open the list page, wait for the films to show, then save it again")
        raise IncompleteCrawlError(f"saved file has no film rows (title={title!r}); is it the {URL} page?")
    expected = stated_count(html)
    if expected is None:
        log.warning("saved page does not state a result count; relying on the row-count guard only")
    elif len(records) != expected:
        raise IncompleteCrawlError(f"saved page has {len(records)} rows but states {expected:,} results; "
                                   "it was probably saved before it finished loading, so save it again")
    else:
        log.info("saved page: %d rows, matching its stated result count", len(records))
    return records


def _merge_dates(records: list[dict], dates: dict[str, str] | None, previous: list[dict] | None) -> list[dict]:
    """Apply coming-soon dates, or keep the previous run's dates when there are none (`dates` is None)."""
    if dates is None:
        return carry_over(previous, records, "url", ("available_date",))
    for url in apply_availability(records, dates):
        log.warning("coming-soon title not in the movie list, skipped: %s", url)
    log.info("%d movies have an upcoming availability date", sum(1 for r in records if r["available_date"]))
    return records


def from_files(list_html: str, coming_soon_html: str | None = None, previous: list[dict] | None = None) -> list[dict]:
    """Build movie records from saved pages. Makes no requests. Without a coming-soon page, previous dates are kept."""
    records = load_saved_list(list_html)
    if coming_soon_html is None:
        log.info("no coming-soon file given; keeping available_date from the previous run")
        return _merge_dates(records, None, previous)
    return _merge_dates(records, parse_coming_soon(coming_soon_html), previous)


def crawl(client: FirefoxFetcher, previous: list[dict] | None = None) -> list[dict]:
    # The list page ships the complete list (the "N Results" count matches the row count), so there is no pagination.
    records = parse(client.get_html(URL, ROW_SELECTOR))
    try:
        dates = parse_coming_soon(client.get_html(COMING_SOON_URL, COMING_SOON_SELECTOR))
    except Exception as exc:  # keep the fresh list and the last known dates rather than failing the whole run
        # This is the last request of a run, so even a ChallengeError here needs no further stopping.
        log.warning("coming-soon page failed (%s); keeping available_date from the previous run", exc)
        dates = None
    return _merge_dates(records, dates, previous)
