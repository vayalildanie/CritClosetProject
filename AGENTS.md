# Criterion Closet Bot

Crawlers for criterion.com. The MVP is data collection only: two crawlers that write JSON and CSV files. Later phases add a daily Raspberry Pi run with emailed reports and a front end.

## MVP scope

| Crawler | Source | Output |
|---|---|---|
| `interviews` | https://www.criterion.com/closet-picks/search | `output/closet_picks_interviews.json`, a flat list of `{name, title, filmed_date, shop_url, image_url}` |
| `movies` | https://www.criterion.com/shop/browse/list | `output/movies.csv` with columns `spine, title, director, country, year, type, url, image_url` |

Each run also compares the new data with the previous run's output (read before it is overwritten) and writes `output/changes_interviews.json` and `output/changes_movies.json`. Each holds `added`, `removed`, `changed` (field-level `[old, new]` pairs), `counts` and `generated_at`. Records are matched on `shop_url` (interviews) and `url` (movies). The first run has no previous data, so it writes no diff. Only the latest run is kept, so a diff always means "since the last run".

Both pages ship their full list in one HTML response. There is no pagination. The movies page states its own result count (about 1,891 rows), and the crawler's row count should match it. Box sets have an empty director, country and year.

## Stack and conventions

- Python managed by **uv**. Dependencies live in `pyproject.toml` and `uv.lock`. Never use `pip install`.
- Pages are loaded in the **already-installed Firefox** through **Selenium** (not Scrapy, `requests` or Playwright). Parsing uses `beautifulsoup4`. The project hardcodes the Firefox install paths for Windows and Linux (see `FIREFOX_PATHS` in `http.py`) and does not download a browser. Selenium Manager fetches `geckodriver` on first run and caches it in `~/.cache/selenium`.
- `src/criterion_closet_bot/` layout:
  - `http.py`: `FirefoxFetcher`, which opens a fresh headless Firefox per page, waits for the table rows to appear and stop growing, then returns the HTML.
  - `interviews.py` and `movies.py`: one module per crawler, with `parse(html)` (pure, testable) and `crawl(client)`.
  - `diff.py`: `compute_diff(old, new, key)`, a pure function that is unit-tested.
  - `export.py`: JSON and CSV readers and writers.
  - `cli.py`: entry point.
- Be polite. Keep the delay between page loads and do not hammer the site. Do not work around bot protection with spoofing or impersonation. robots.txt was checked by hand and allows both pages (it disallows only cart, checkout, `sort=` and heavily stacked filters).
- Tests parse saved HTML in `tests/fixtures/` and never hit the network.
- `output/` is gitignored.
- `main.py` is the original Scrapy prototype. It is reference only and is to be deleted once the new crawlers are accepted.

## Commands

```bash
uv sync                                   # install dependencies
uv run criterion-closet-bot all           # run both crawlers (or: interviews | movies)
uv run criterion-closet-bot movies --delay 5 --headed   # --headed shows the Firefox window
uv run pytest                             # run parser tests (no browser or network)
uv run python scripts/smoke_firefox.py    # staged live check: example.com, then both Criterion pages
```

## Site notes

- The apostrophe in interview titles is a curly one (U+2019), so name cleaning must handle both forms. Titles also come as "Mobile Closet Picks", "Closet Picks 2023" and "Closet Picks (2014)". `name` is the person, `title` is the raw text. Some people appear more than once, so `name` is not unique.
- The interview shop URL is read from the Alpine.js `@click` attribute on each row.

## Cloudflare notes

- criterion.com is behind Cloudflare. Plain `requests` gets `403 "Just a moment..."`, and Playwright's Firefox build would not start on the dev machine (Windows side-by-side error). Selenium with the installed Firefox works.
- Loading two pages back-to-back in one browser session triggered a challenge on the second page. The fetcher therefore uses a fresh session per page, with a delay between pages (default 3 seconds).
- The pages never reach `readyState == "complete"` (a slow third-party resource). The fetcher uses `page_load_strategy = "none"` and waits for the rows instead.
- If a crawl ever times out on "Just a moment...", report it. Do not add TLS or browser impersonation without asking.

## Status

The MVP crawl works live: 419 interviews and 1,891 movies (matches the site's result count). Tests cover the parsers against saved HTML fixtures.

## Future work (not started)

1. Run daily on a Raspberry Pi (cron or a systemd timer), using `uv sync` on the Pi. Model and OS are not yet decided. It needs Firefox ESR and `geckodriver` for arm64 (Selenium Manager may not provide an arm64 build, so verify this).
2. Email a daily report of new and changed interviews and movies. SMTP provider is not yet decided.
3. A front end, to be designed after the data collection output is accepted.
4. Additional crawlers (film catalog detail, new releases, shop stock, closet-pick contents). Not yet specified.
5. Possibly a database in place of flat files.
6. Keeping a history of runs. Today only the last run is kept, so the diff only covers one day.
