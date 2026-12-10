# Criterion Closet Bot

Crawlers for criterion.com that write JSON files. Work is split into phases:

- **Phase A, list crawlers: complete.** Interview list and movie list (both JSON), each diffed against the previous run.
- **Phase B, interview detail crawler: built, rollout in progress.** A slow, separate crawler that visits each interview's `shop_url` and adds data to the interview JSON. It has been run on only the 3 oldest interviews so far (416 of 419 still have no details).
- **Later phases:** daily run on a Raspberry Pi, emailed reports, a public site. See Future work.

## Phase A: list crawlers

| Crawler | Source | Output |
|---|---|---|
| `interviews` | https://www.criterion.com/closet-picks/search | `output/closet_picks_interviews.json`, a flat list of `{name, title, filmed_date, shop_url, image_url}` |
| `movies` | https://www.criterion.com/shop/browse/list, plus https://www.criterion.com/shop/browse?popular=coming-soon | `output/movies.json`, a flat list of `{spine, title, director, country, year, type, url, image_url, available_date}` |

Each run also compares the new data with the previous run's output (read before it is overwritten) and writes `output/changes_interviews.json` and `output/changes_movies.json`. Each holds `added`, `removed`, `changed` (field-level `[old, new]` pairs), `counts` and `generated_at`. Records are matched on `shop_url` (interviews) and `url` (movies). The first run has no previous data, so it writes no diff. Only the latest run is kept, so a diff always means "since the last run".

All data files are JSON, so later crawlers can add fields to them. In `movies.json`, `available_date` (`YYYY-MM-DD`, or `null`) comes from the coming-soon page: each title listed there is matched to a movie row on `url`. Titles on that page with no matching row are logged and skipped. The date is recomputed every run, so a title that has been released (or dropped off the page) goes back to `null`, which appears in `changes_movies.json` as a change. If the coming-soon page fails, the run keeps the fresh list and the previous run's dates instead of failing.

Both pages ship their full list in one HTML response. There is no pagination. The movies page states its own result count (1,891 rows), and the crawler's row count matches it. Box sets have an empty director, country and year. The interview list is in site order, newest first.

## Phase B: interview detail crawler (built, rollout in progress)

Done so far, test first: `src/criterion_closet_bot/interview_details.py` has `parse(html)`, `crawl_one(client, shop_url)`, `select_batch`, `apply_details` and `crawl_batch`. They are covered by offline tests on `tests/fixtures/interview_detail_del_toro_2010.html` (the oldest interview, 8 picks, Vimeo link) and by one live test: `uv run pytest -m live` (live tests are skipped by default). The command is built and works live (`details_cli.py`): the first run added details to the 3 oldest interviews (Del Toro 2010, Michael K. Williams, Bill Hader 2011). The list crawler is updated to coexist with it (see "Meshing with the list crawler"), so both commands can be run in any order.

Run separately from the list crawlers with its own command, `uv run criterion-closet-bot-details` (options `--batch`, `--delay` default 8, `--headed`, `--output-dir`), so `criterion-closet-bot all` stays fast. It exits non-zero if any page in the batch failed.

- **Input:** `shop_url` of each record in `output/closet_picks_interviews.json` (a page like `/shop/collection/1012-glenn-close-s-closet-picks`).
- **Order: oldest to newest, in groups of 3.** Each run takes the 3 oldest records that have no `details_crawled_at` (`BATCH_SIZE = 3`), walking the JSON from the end toward the start. New interviews are added at the front of the list as they are filmed, so they are reached last.
- **Output:** the details are merged into the same JSON file, matched on `shop_url`. Added fields: `description`, `video_url`, `picks` (list of `{title, director, url, type}`, where `type` is `film` or `boxset` and `url` joins to `movies.json`), and `details_crawled_at`.
- **Meshing with the list crawler (built and verified live):** the list crawler owns `LIST_FIELDS` (`name, title, filmed_date, shop_url, image_url`, in `interviews.py`) and the detail crawler owns `DETAIL_FIELDS`. When the list crawler rewrites the file it calls `export.carry_over` to copy the detail fields from the previous file (matched on `shop_url`). A new interview gets none and is picked up by a later detail run; a removed one drops out with its details. Its diff compares only `LIST_FIELDS`, so a detail run never shows up in `changes_interviews.json`. `write_json` writes a temp file then replace, so a crash cannot leave a half-written file. `lock.py` creates `output/.lock` so the two commands cannot run at once (a lock older than 6 hours is treated as stale and removed). A live list run on a file with details kept them and reported 0 changes.
- **Slow and resumable:** a longer delay between pages (default about 8 s), the file is written after every page, a failed page is logged and skipped within the run (no in-run retry), and because it still has no `details_crawled_at` the next run picks it up again. A page with no picks counts as a failure and not as empty data. A full run takes about 1 to 1.5 hours, so it is meant for background or overnight use.
- **Page structure** (confirmed on the Del Toro 2010 page): the picks are `.store-list-of-films .filmWrap`, each linking to `/films/<id>-<slug>` or `/boxsets/<id>-<slug>`, with the title in `dt` and the director in `dd`. The video is a Vimeo link (for example `https://vimeo.com/videos/videos/769121526`, a link and not an iframe) in `.pk-c-closet-picks-collection__video a`. The description is in `meta[name=description]`. Scoping to `.store-list-of-films` excludes the "other closet picks" links at the bottom. A page with no picks raises `ValueError`.

## Stack and conventions

- Python managed by **uv**. Dependencies live in `pyproject.toml` and `uv.lock`. Never use `pip install`.
- Pages are loaded in the **already-installed Firefox** through **Selenium**. Parsing uses `beautifulsoup4`. The project hardcodes the Firefox install paths for Windows and Linux (see `FIREFOX_PATHS` in `http.py`) and does not download a browser. Selenium Manager fetches `geckodriver` on first run and caches it in `~/.cache/selenium`.
- `src/criterion_closet_bot/` layout:
  - `http.py`: `FirefoxFetcher`, which opens a fresh headless Firefox per page, waits for the table rows to appear and stop growing, then returns the HTML.
  - `interviews.py` and `movies.py`: one module per crawler, with `parse(html)` (pure, testable) and `crawl(client)`.
  - `diff.py`: `compute_diff(old, new, key, fields=None)`, a pure function that is unit-tested.
  - `export.py`: JSON reader and writer (atomic), and `carry_over`.
  - `interview_details.py` and `details_cli.py`: the Phase B parser and the `criterion-closet-bot-details` entry point.
  - `lock.py`: `run_lock`, which stops the two commands running at once.
  - `cli.py`: entry point for the list crawlers.
- Be polite. Keep the delay between page loads and do not hammer the site. Do not work around bot protection with spoofing or impersonation. robots.txt was checked by hand and allows both pages (it disallows only cart, checkout, `sort=` and heavily stacked filters). Note: Criterion's Terms of Use (§5.8 vii) prohibit collecting or compiling data via manual or automated means; keep this a personal, non-commercial project with minimal footprint, credit Criterion, and consider asking Criterion for permission long-term.
- Offline tests parse saved HTML in `tests/fixtures/` and never hit the network. The one live test is marked `live` and skipped unless run with `-m live`.
- `output/` is gitignored.
- `main.py` is the original prototype. It is reference only and is to be deleted once the new crawlers are accepted (confirm first).

## Commands

```bash
uv sync                                   # install dependencies
uv run criterion-closet-bot all           # run both list crawlers (or: interviews | movies)
uv run criterion-closet-bot movies --delay 5 --headed   # --headed shows the Firefox window
uv run criterion-closet-bot-details       # Phase B: add details to the next 3 oldest interviews
uv run pytest                             # run offline tests (no browser or network)
uv run pytest -m live                     # live test: loads the Del Toro 2010 page in Firefox
uv run python scripts/smoke_firefox.py    # staged live check: example.com, then both Criterion pages
```

## Site and browser notes

- The apostrophe in interview titles is a curly one (U+2019), so name cleaning handles both forms. Titles also come as "Mobile Closet Picks", "Closet Picks 2023" and "Closet Picks (2014)". `name` is the person, `title` is the raw text. Some people appear more than once, so `name` is not unique.
- The interview shop URL is read from the Alpine.js `@click` attribute on each row.
- criterion.com is behind a Cloudflare challenge ("Just a moment..."). A real Firefox driven by Selenium passes it.
- Loading two pages back-to-back in one browser session triggered a challenge on the second page. The fetcher therefore uses a fresh session per page, with a delay between pages (default 3 seconds).
- The pages never reach `readyState == "complete"` (a slow third-party resource). The fetcher uses `page_load_strategy = "none"` and waits for the rows instead, with a 60 second timeout.
- If a crawl ever times out on "Just a moment...", report it. Do not add TLS or browser impersonation without asking.

## Status

Phase A is complete and works live: 419 interviews and 1,891 movies (matches the site's result count), with 18 movies carrying an `available_date`. A repeat run reports 0 added, 0 removed and 0 changed.

Phase B works live but is only partly rolled out: details exist for the 3 oldest interviews (Del Toro 2010, Michael K. Williams, Bill Hader 2011). The remaining 416 need about 140 runs at the default batch of 3.

Tests: 23 offline tests and 1 live test. They cover the interview and movie parsers, name cleaning, the diff (including field-restricted diffs), `carry_over`, atomic writes, the run lock, the detail parser, batch selection and merge, and availability dates, all against saved HTML fixtures. The live test loads the Del Toro 2010 page. The browser fetcher (`http.py`) and the CLI wiring are covered only by live runs and `scripts/smoke_firefox.py`, not by unit tests.

Not yet tested: a run on Linux (Firefox install paths and the `geckodriver` download), and anything on the Raspberry Pi.

Known limitations: only the 3 oldest interviews have details; there is no sanity check against a truncated crawl, so one bad page would show as mass removals in the diff; only the latest run is kept; robots.txt is checked by hand, not in code.

## Remaining Phase B work

- Run the detail crawler over the remaining 416 interviews. Decide between a larger `--batch`, a loop, or a schedule, keeping the delay polite.
- Test on Linux (see Status).

## Future work (not started)

1. Run daily on a Raspberry Pi (cron or a systemd timer), using `uv sync` on the Pi. Model and OS are not yet decided. It needs Firefox ESR and `geckodriver` for arm64 (Selenium Manager may not provide an arm64 build, so verify this). Test on a desktop Linux machine first.
2. Email a daily report of new and changed interviews and movies. SMTP provider is not yet decided.
3. A public site, to be designed once the detail crawl has covered all interviews. Under consideration: a static site generated from the JSON files (Jinja2 plus browser-side search, served by Caddy or nginx), moving to Flask if server-side search or routes are needed. Django is likely more than needed because there are no user accounts and the crawler is the only writer. Not yet decided.
4. Additional crawlers (film catalog detail pages, new releases, shop stock). Not yet specified.
5. Possibly a database in place of flat files.
6. Keeping a history of runs. Today only the last run is kept, so the diff only covers one day.
7. A sanity check that fails a run when the row count drops sharply, and a robots.txt check in code.
8. Early v0 ideas (consolidated from `AGENTS_1.md`, not yet started): optional TMDB/IMDb metadata enrichment (with required attribution), YouTube Closet Picks playlist embeds (`youtube-nocookie.com`) with per-pick start/end timestamps ("Pick Moments"), and storing data/SQLite/cache on an external Seagate drive mounted at `/mnt/seagate` (with an `ismount` startup guard).

See [Raspberry Pi setup and debugging notes](RASPBERRY_PI.md).
