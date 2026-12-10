"""Staged live check that uses the crawler's own fetchers, URLs, selectors and parsers.

Run:  uv run python scripts/smoke_firefox.py [--delay 3] [--headed]

Stages run in the same order and pacing as `criterion-closet-bot all`, and stop at the first problem:
  1. catalog sitemap  films.xml + boxsets.xml over plain HTTP (no browser): valid, fresh and complete?
  2. example.com      can Selenium drive the installed Firefox at all?
  3. closet picks     interview list, parsed with interviews.parse
  4. movie list       full shop list, parsed with movies.parse
  5. coming soon      availability dates, parsed with movies.parse_coming_soon

Each stage prints PASS, FAIL, STALE or BLOCKED:
  FAIL     a setup or code problem (exit 1)
  BLOCKED  Cloudflare served a challenge that did not clear: the code and browser worked, but the site refused this
           machine right now. Nothing further is requested (exit 3). The movie list is often blocked; refresh it
           with `criterion-closet-bot movies --from-file` (see README).
  STALE    the sitemap has not been regenerated for 3+ days (exit 5)

Exit codes: 0 all passed, 1 failed, 3 blocked, 5 stale.
"""
import argparse
import sys

from criterion_closet_bot import interviews, movies, sitemap
from criterion_closet_bot.errors import EXIT_BLOCKED, EXIT_FAILED, EXIT_OK, EXIT_STALE, ChallengeError, StaleSourceError
from criterion_closet_bot.http import FirefoxFetcher

# Sanity floors, well below the last known counts (1,908 catalog URLs, 419 interviews, 1,891 movies).
CATALOG_MINIMUM = 1800
STAGES = [
    ("closet picks", interviews.URL, interviews.ROW_SELECTOR, interviews.parse, 400),
    ("movie list", movies.URL, movies.ROW_SELECTOR, movies.parse, 1800),
    ("coming soon", movies.COMING_SOON_URL, movies.COMING_SOON_SELECTOR, movies.parse_coming_soon, 1),
]


def report(status: str, name: str, detail: str) -> None:
    print(f"[{status}] {name}: {detail}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--delay", type=float, default=3.0, help="seconds between Criterion pages (list CLI default)")
    parser.add_argument("--headed", action="store_true", help="show the Firefox window")
    args = parser.parse_args()

    # Stage 1: the sitemap, the dependable unattended source.
    try:
        catalog = sitemap.crawl()
    except StaleSourceError as exc:
        report("STALE", "catalog sitemap", str(exc))
        return EXIT_STALE
    except Exception as exc:
        report("FAIL", "catalog sitemap", f"{type(exc).__name__}: {exc}")
        return EXIT_FAILED
    films = sum(1 for r in catalog if r["type"] == "film")
    ok = len(catalog) >= CATALOG_MINIMUM
    report("PASS" if ok else "FAIL", "catalog sitemap",
           f"{len(catalog)} URLs ({films} films, {len(catalog) - films} box sets; expected >= {CATALOG_MINIMUM})")
    if not ok:
        return EXIT_FAILED

    # Stage 2: the browser itself.
    try:
        html = FirefoxFetcher(headless=not args.headed, timeout=30).get_html("https://example.com", "p")
    except Exception as exc:
        report("FAIL", "example.com", f"{type(exc).__name__}: {exc}")
        return EXIT_FAILED
    report("PASS" if "Example Domain" in html else "FAIL", "example.com", "Firefox and geckodriver work")
    if "Example Domain" not in html:
        return EXIT_FAILED

    # Stages 3-5: one fetcher, like the real run, so the delay between Criterion pages matches production.
    client = FirefoxFetcher(delay=args.delay, headless=not args.headed)
    for name, url, selector, parse, minimum in STAGES:
        try:
            parsed = parse(client.get_html(url, selector))
        except ChallengeError as exc:
            report("BLOCKED", name, f"{exc}. Stopping: no further requests this run.")
            return EXIT_BLOCKED
        except Exception as exc:
            report("FAIL", name, f"{type(exc).__name__}: {exc}")
            return EXIT_FAILED
        ok = len(parsed) >= minimum
        report("PASS" if ok else "FAIL", name, f"{len(parsed)} records parsed (expected >= {minimum})")
        if not ok:
            return EXIT_FAILED

    print("All stages passed.")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
