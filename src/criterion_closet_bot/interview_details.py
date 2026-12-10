"""Phase B: details for one Closet Picks interview, read from its shop_url page.

Works in small batches of the oldest interviews that have no details yet. The list crawler owns the list
fields; this module owns DETAIL_FIELDS.
"""
import logging
import re
from datetime import datetime, timezone
from typing import Callable

from bs4 import BeautifulSoup

from .errors import ChallengeError

log = logging.getLogger(__name__)

ROW_SELECTOR = ".store-list-of-films .filmWrap"
BATCH_SIZE = 3
DETAIL_FIELDS = ("description", "video_url", "picks", "details_crawled_at")


def _text(node) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True).replace("\xa0", " ")).strip() if node else ""


def parse(html: str) -> dict:
    """Return {"description", "video_url", "picks"} for a closet-picks collection page."""
    soup = BeautifulSoup(html, "html.parser")

    picks, seen = [], set()
    for wrap in soup.select(ROW_SELECTOR):
        link = wrap.find("a", href=True)
        if not link or link["href"] in seen:
            continue
        seen.add(link["href"])
        url = link["href"]
        picks.append({
            "title": _text(wrap.find("dt")),
            "director": _text(wrap.find("dd")),
            "url": url,
            "type": "boxset" if "/boxsets/" in url else "film",
        })
    if not picks:
        title = soup.title.get_text(strip=True) if soup.title else "no title"
        raise ValueError(f"no picks found on page ({title})")

    meta = soup.find("meta", attrs={"name": "description"})
    video = soup.select_one(".pk-c-closet-picks-collection__video a[href]")
    return {
        "description": meta["content"].strip() if meta and meta.get("content") else "",
        "video_url": video["href"] if video else None,
        "picks": picks,
    }


def crawl_one(client, shop_url: str) -> dict:
    return parse(client.get_html(shop_url, ROW_SELECTOR))


def select_batch(records: list[dict], size: int = BATCH_SIZE) -> list[dict]:
    """The `size` oldest records still without details, walking from the end of the list (oldest) forward."""
    pending = (r for r in reversed(records) if r.get("shop_url") and not r.get("details_crawled_at"))
    return [r for _, r in zip(range(size), pending)]


def apply_details(records: list[dict], shop_url: str, details: dict) -> None:
    """Set the detail fields on the record with this shop_url. List fields are never touched."""
    for rec in records:
        if rec.get("shop_url") == shop_url:
            rec.update({k: details[k] for k in ("description", "video_url", "picks")})
            rec["details_crawled_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            return
    raise KeyError(shop_url)


def crawl_batch(client, records: list[dict], size: int = BATCH_SIZE, save: Callable[[], None] | None = None) -> int:
    """Crawl the next batch and add its details to `records`. Calls `save` after each page. Returns pages done.

    A failed page is logged and skipped. It still has no details_crawled_at, so a later run retries it.
    A bot-protection challenge (ChallengeError) stops the batch: pages already done are saved, and no further
    requests are made this run.
    """
    done = 0
    for rec in select_batch(records, size):
        try:
            details = crawl_one(client, rec["shop_url"])
        except ChallengeError:
            raise
        except Exception as exc:  # one bad page must not lose the rest of the batch
            log.warning("details failed for %s: %s", rec["shop_url"], exc)
            continue
        apply_details(records, rec["shop_url"], details)
        done += 1
        if save:
            save()
        log.info("details added for %s (%d picks)", rec.get("title"), len(details["picks"]))
    return done
