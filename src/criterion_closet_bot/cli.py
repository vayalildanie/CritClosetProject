import argparse
import logging
from datetime import datetime, timezone
from pathlib import Path

from . import interview_details, interviews, movies
from .diff import compute_diff
from .export import carry_over, read_json, write_json
from .http import FirefoxFetcher
from .lock import run_lock

log = logging.getLogger("criterion_closet_bot")


def _record_diff(label: str, previous: list[dict] | None, current: list[dict], key: str, path: Path, fields=None) -> None:
    """Write the changes since the previous run to `path`. A first run has no previous data, so no diff."""
    if previous is None:
        log.info("%s: no previous run found, this run is the baseline (no diff written)", label)
        return
    diff = compute_diff(previous, current, key, fields)
    diff["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_json(diff, path)
    log.info(
        "%s: %d added, %d removed, %d changed since previous run -> %s",
        label, len(diff["added"]), len(diff["removed"]), len(diff["changed"]), path,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="criterion-closet-bot", description="Crawl criterion.com")
    parser.add_argument("target", choices=["interviews", "movies", "all"], nargs="?", default="all")
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--delay", type=float, default=3.0, help="seconds between page loads")
    parser.add_argument("--headed", action="store_true", help="show the Firefox window")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = FirefoxFetcher(delay=args.delay, headless=not args.headed)
    out = args.output_dir

    with run_lock(out):
        _crawl(args, client, out)
    return 0


def _crawl(args, client, out: Path) -> None:
    if args.target in ("interviews", "all"):
        data_path = out / "closet_picks_interviews.json"
        previous = read_json(data_path)  # read before overwriting
        records = interviews.crawl(client)
        # keep the details added by criterion-closet-bot-details
        carry_over(previous, records, "shop_url", interview_details.DETAIL_FIELDS)
        write_json(records, data_path)
        log.info("Wrote %d interviews to %s", len(records), data_path)
        _record_diff("interviews", previous, records, "shop_url", out / "changes_interviews.json", interviews.LIST_FIELDS)
    if args.target in ("movies", "all"):
        data_path = out / "movies.json"
        previous = read_json(data_path)
        records = movies.crawl(client, previous)
        write_json(records, data_path)
        log.info("Wrote %d movies to %s", len(records), data_path)
        _record_diff("movies", previous, records, "url", out / "changes_movies.json")
