import argparse
import logging
from pathlib import Path

from . import interview_details
from .errors import EXIT_BLOCKED, ChallengeError
from .export import read_json, write_json
from .http import FirefoxFetcher
from .lock import run_lock

log = logging.getLogger("criterion_closet_bot")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="criterion-closet-bot-details",
        description="Add details (video link, picks) to the oldest Closet Picks interviews that have none",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--batch", type=int, default=interview_details.BATCH_SIZE, help="interviews per run")
    parser.add_argument("--delay", type=float, default=8.0, help="seconds between page loads")
    parser.add_argument("--headed", action="store_true", help="show the Firefox window")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = args.output_dir / "closet_picks_interviews.json"
    records = read_json(path)
    if records is None:
        log.error("%s not found. Run `criterion-closet-bot interviews` first.", path)
        return 1

    pending = sum(1 for r in records if r.get("shop_url") and not r.get("details_crawled_at"))
    if pending == 0:
        log.info("All %d interviews already have details.", len(records))
        return 0

    client = FirefoxFetcher(delay=args.delay, headless=not args.headed)
    wanted = min(args.batch, pending)
    try:
        with run_lock(args.output_dir):
            records = read_json(path)  # re-read under the lock in case a list crawl just finished
            done = interview_details.crawl_batch(client, records, args.batch, save=lambda: write_json(records, path))
    except ChallengeError as exc:
        log.error("Blocked by bot protection: %s. Stopped the batch; pages already done are saved. "
                  "Retry later; do not work around the challenge.", exc)
        return EXIT_BLOCKED
    log.info("Added details to %d of %d interviews; %d still without details", done, wanted, pending - done)
    return 0 if done == wanted else 1
