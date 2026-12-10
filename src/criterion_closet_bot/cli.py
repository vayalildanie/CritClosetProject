import argparse
import logging
from datetime import datetime, timezone
from pathlib import Path

from . import interview_details, interviews, movies, sitemap
from .diff import compute_diff
from .errors import (EXIT_BLOCKED, EXIT_INCOMPLETE, EXIT_OK, EXIT_STALE, ChallengeError, IncompleteCrawlError,
                     StaleSourceError)
from .export import MIN_KEEP_RATIO, carry_over, check_not_truncated, read_json, write_json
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
    parser.add_argument("target", choices=["catalog", "interviews", "movies", "all"], nargs="?", default="all",
                        help="catalog: sitemap watcher (no browser); all: catalog, interviews, then movies")
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--delay", type=float, default=3.0, help="seconds between page loads")
    parser.add_argument("--headed", action="store_true", help="show the Firefox window")
    parser.add_argument("--allow-shrink", action="store_true",
                        help="write the result even if it has far fewer rows than the previous run")
    parser.add_argument("--from-file", type=Path, metavar="HTML",
                        help="movies only: import a list page you saved by hand instead of loading it (no requests)")
    parser.add_argument("--coming-soon-file", type=Path, metavar="HTML",
                        help="with --from-file: a saved coming-soon page; without it the previous dates are kept")
    args = parser.parse_args(argv)
    if (args.from_file or args.coming_soon_file) and args.target != "movies":
        parser.error("--from-file and --coming-soon-file only work with the movies target")
    if args.coming_soon_file and not args.from_file:
        parser.error("--coming-soon-file needs --from-file")
    for path in (args.from_file, args.coming_soon_file):
        if path and not path.is_file():
            parser.error(f"file not found: {path}")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = FirefoxFetcher(delay=args.delay, headless=not args.headed)
    out = args.output_dir

    try:
        with run_lock(out):
            _crawl(args, client, out)
    except ChallengeError as exc:
        log.error("Blocked by bot protection: %s. Stopped the run; no further requests made and output for this "
                  "crawler left unchanged. Retry later; do not work around the challenge.", exc)
        return EXIT_BLOCKED
    except IncompleteCrawlError as exc:
        log.error("%s", exc)
        return EXIT_INCOMPLETE
    except StaleSourceError as exc:
        log.error("%s. Output left unchanged.", exc)
        return EXIT_STALE
    return EXIT_OK


def _crawl(args, client, out: Path) -> None:
    min_ratio = 0.0 if args.allow_shrink else MIN_KEEP_RATIO
    if args.target in ("catalog", "all"):  # first: it needs no browser and is never challenged
        data_path = out / "catalog.json"
        previous = read_json(data_path)
        records = sitemap.crawl()
        check_not_truncated("catalog", previous, records, min_ratio)
        write_json(records, data_path)
        log.info("Wrote %d catalog URLs to %s", len(records), data_path)
        _record_diff("catalog", previous, records, "url", out / "changes_catalog.json", sitemap.FIELDS)
        missing = sitemap.missing_from(records, read_json(out / "movies.json"))
        if missing:
            log.warning("%d catalog URLs have no row in movies.json (refresh the full list): %s%s",
                        len(missing), ", ".join(missing[:5]), " ..." if len(missing) > 5 else "")
    if args.target in ("interviews", "all"):
        data_path = out / "closet_picks_interviews.json"
        previous = read_json(data_path)  # read before overwriting
        records = interviews.crawl(client)
        check_not_truncated("interviews", previous, records, min_ratio)
        # keep the details added by criterion-closet-bot-details
        carry_over(previous, records, "shop_url", interview_details.DETAIL_FIELDS)
        write_json(records, data_path)
        log.info("Wrote %d interviews to %s", len(records), data_path)
        _record_diff("interviews", previous, records, "shop_url", out / "changes_interviews.json", interviews.LIST_FIELDS)
    if args.target in ("movies", "all"):
        data_path = out / "movies.json"
        previous = read_json(data_path)
        if args.from_file:
            log.info("Importing saved list page %s (no requests)", args.from_file)
            coming_soon = _read_text(args.coming_soon_file) if args.coming_soon_file else None
            records = movies.from_files(_read_text(args.from_file), coming_soon, previous)
        else:
            records = movies.crawl(client, previous)
        check_not_truncated("movies", previous, records, min_ratio)
        write_json(records, data_path)
        log.info("Wrote %d movies to %s", len(records), data_path)
        _record_diff("movies", previous, records, "url", out / "changes_movies.json")
        missing = sitemap.missing_from(read_json(out / "catalog.json") or [], records)
        if missing:
            log.warning("%d catalog URLs still have no row in movies.json: %s%s",
                        len(missing), ", ".join(missing[:5]), " ..." if len(missing) > 5 else "")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")
