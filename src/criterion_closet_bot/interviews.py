"""Crawler 1: Closet Picks interview list."""
import re

from bs4 import BeautifulSoup

from .http import BASE_URL, FirefoxFetcher

URL = f"{BASE_URL}/closet-picks/search"
LIST_FIELDS = ("name", "title", "filmed_date", "shop_url", "image_url")  # owned by this crawler
ROW_SELECTOR = "tr.all-closet-picks-table-row"

_HREF_RE = re.compile(r"window\.location\.href\s*=\s*['\"]([^'\"]+)['\"]")
# "Glenn Close’s Closet Picks" / "Wim Wenders’ Closet Picks 2023" -> person name
_NAME_RE = re.compile(r"^(.*?)[’']s?\s+(?:Mobile\s+)?Closet\s+Picks\b.*$", re.IGNORECASE)


def clean_name(title: str) -> str:
    match = _NAME_RE.match(title)
    return match.group(1).strip() if match else title


def parse(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    records = []
    for row in soup.select("tr.all-closet-picks-table-row"):
        name_cell = row.select_one(".all-closet-picks-table-data-name")
        if not name_cell:
            continue
        title = name_cell.get_text(strip=True)
        date_cell = row.select_one(".all-closet-picks-table-data-filmed-on")
        # Alpine.js attribute: @click="window.location.href = '/shop/collection/...'"
        match = _HREF_RE.search(row.get("@click", ""))
        img = row.select_one("img")
        records.append(
            {
                "name": clean_name(title),
                "title": title,
                "filmed_date": date_cell.get_text(strip=True) if date_cell else None,
                "shop_url": f"{BASE_URL}{match.group(1)}" if match else None,
                "image_url": img.get("src") if img else None,
            }
        )
    return records


def crawl(client: FirefoxFetcher) -> list[dict]:
    return parse(client.get_html(URL, ROW_SELECTOR))
