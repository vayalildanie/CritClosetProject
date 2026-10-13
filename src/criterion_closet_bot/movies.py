"""Crawler 2: every film and box set on the shop browse list."""
from bs4 import BeautifulSoup

from .http import BASE_URL, FirefoxFetcher

URL = f"{BASE_URL}/shop/browse/list"
ROW_SELECTOR = "tr.gridFilm"

FIELDS = ["spine", "title", "director", "country", "year", "type", "url", "image_url"]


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
            }
        )
    return records


def crawl(client: FirefoxFetcher) -> list[dict]:
    # The page ships the complete list (the "N Results" count matches the row count), so there is no pagination.
    return parse(client.get_html(URL, ROW_SELECTOR))
