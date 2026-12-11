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
| `catalog` | http://sitemap.criterion.com/films.xml and `boxsets.xml` (the sitemap named in robots.txt) | `output/catalog.json`, a flat list of `{url, type, lastmod}` sorted by `url`; diff in `output/changes_catalog.json` |

**Catalog watcher (`catalog`, built and verified live 2026-12-10).** This is the daily change detector, and it needs no browser. The sitemap is static XML on Amazon S3, not behind Cloudflare, and regenerated daily at about 04:30 UTC. Two plain-HTTP requests (S3 serves no HTTPS), 2 s apart, cover every film and box set URL, coming-soon titles included: 1,908 URLs (1,751 films, 157 box sets) on 2026-12-10. It has no spine, director, country or year. Its `url` has the same `/films/<id>-<slug>` form as `movies.json`, but the slug can differ for titles with non-ASCII characters: the sitemap writes 8½ as `/films/150-8` and Kaurismäki as `kaurismaeki`. So the two are joined with `sitemap.title_key`, which uses type plus numeric ID (films and box sets have separate ID ranges), not the full URL. On the first real saved-page import (Pi, 2026-12-10), matching on the full URL reported 12 "missing" titles. All 12 were confirmed against the Pi's `movies.json` as slug differences, with none truly missing. The list page drops accented letters (`kaurismaki`, `haxan`, `8-1-2`) and leaves a double hyphen for leading punctuation (`28101--alambrista`, `29031--round-midnight`), while the sitemap transliterates (`kaurismaeki`, `haexan`, `8`) and drops the punctuation. After each run the CLI logs catalog titles with no row in `movies.json`, as a cue to refresh the full list. Safeguards:
- every response must be a sitemap `<urlset>` whose URLs all start with `https://www.criterion.com/films/` (or `/boxsets/`), otherwise it raises `ValueError`;
- a non-`AmazonS3` `Server` header is logged as a warning;
- an HTTP `Last-Modified` older than 3 days raises `StaleSourceError` (exit 5), because a child sitemap can stop updating (`shop.xml` did in May 2026);
- the usual truncated-crawl guard applies.

A changed `lastmod` probably also reflects price or stock updates, so it means "worth a look", not proof that a field changed. `all` runs `catalog` first, so a later Cloudflare block cannot stop it.

**Saved-page import (`movies --from-file`, built 2026-12-10, not yet checked on a real saved page).** This refreshes `movies.json` with every field without the browser crawler. A person opens https://www.criterion.com/shop/browse/list in their own browser, passes any checkbox themselves, waits for the films to show, and saves the page (Ctrl+S). Then:
```bash
uv run criterion-closet-bot movies --from-file list.html [--coming-soon-file coming_soon.html]
```
It makes no requests. `movies.load_saved_list` refuses three kinds of file (exit 4, output unchanged):
- a saved challenge page;
- a page with no rows;
- a page whose row count does not match the "N Results" count it states (saved before it finished loading).

If no count is found it logs a warning and relies on the truncated-crawl guard. Without `--coming-soon-file` the previous `available_date` values are kept. The normal diff is written, and catalog URLs still missing from `movies.json` are logged. The crawler never automates the challenge; this path exists so a person does that step.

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
  - `http.py`: `FirefoxFetcher`, which opens a fresh headless Firefox per page, waits for the table rows to appear and stop growing, then returns the HTML. The wait logic is the pure, unit-tested `wait_for_rows`; `is_challenge(title)` recognises Cloudflare interstitials.
  - `errors.py`: `ChallengeError`, `IncompleteCrawlError`, `StaleSourceError` and the exit codes (see "Bot protection and exit codes").
  - `sitemap.py`: the catalog watcher (`parse`, `check_fresh`, `crawl`, `missing_from`), using stdlib `urllib` and `xml.etree`.
  - `interviews.py` and `movies.py`: one module per crawler, with `parse(html)` (pure, testable) and `crawl(client)`.
  - `diff.py`: `compute_diff(old, new, key, fields=None)`, a pure function that is unit-tested.
  - `export.py`: JSON reader and writer (atomic), `carry_over`, and `check_not_truncated` (the truncated-crawl guard).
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
uv run criterion-closet-bot all           # catalog, interviews, then movies (or one of: catalog | interviews | movies)
uv run criterion-closet-bot catalog       # sitemap watcher only: no browser, never challenged
uv run criterion-closet-bot movies --from-file list.html   # import a list page saved by hand (no requests)
uv run criterion-closet-bot movies --delay 5 --headed   # --headed shows the Firefox window
uv run criterion-closet-bot-details       # Phase B: add details to the next 3 oldest interviews
uv run pytest                             # run offline tests (no browser or network)
uv run pytest -m live                     # live test: loads the Del Toro 2010 page in Firefox
uv run python scripts/smoke_firefox.py    # staged live check with the real fetcher: PASS / FAIL / BLOCKED per stage
```

## Site and browser notes

- The apostrophe in interview titles is a curly one (U+2019), so name cleaning handles both forms. Titles also come as "Mobile Closet Picks", "Closet Picks 2023" and "Closet Picks (2014)". `name` is the person, `title` is the raw text. Some people appear more than once, so `name` is not unique.
- The interview shop URL is read from the Alpine.js `@click` attribute on each row.
- criterion.com is behind a Cloudflare challenge ("Just a moment..."). A real Firefox driven by Selenium passes it.
- Loading two pages back-to-back in one browser session triggered a challenge on the second page. The fetcher therefore uses a fresh session per page, with a delay between pages (default 3 seconds).
- The pages never reach `readyState == "complete"` (a slow third-party resource). The fetcher uses `page_load_strategy = "none"` and waits for the rows instead, with a 60 second timeout.
- If a crawl ever times out on "Just a moment...", report it. Do not add TLS or browser impersonation without asking.

## Bot protection and exit codes

- **Challenge handling.** Cloudflare's "Just a moment..." page often clears by itself within seconds. If a challenge title is still showing with no rows after `challenge_grace` (20 s), the fetcher raises `ChallengeError` and does not wait out the full 60 s timeout. Both commands then stop the run at once: no further requests, and the data file for that crawler is left unchanged (a detail batch keeps the pages it already finished). The challenge is never automated, spoofed or bypassed, and challenge cookies are never reused.
- **Truncated-crawl guard.** Before overwriting `closet_picks_interviews.json` or `movies.json`, `check_not_truncated` refuses an empty result or one with fewer than 90% of the previous run's rows (`MIN_KEEP_RATIO`). The file and its diff are left unchanged. If the drop is real, rerun with `criterion-closet-bot --allow-shrink`.
- **Exit codes** (for cron): `0` success, `1` other failure, `2` bad arguments, `3` blocked by bot protection, `4` crawl looked incomplete, `5` a source looked stale (sitemap not regenerated for 3+ days). A coming-soon failure (including a challenge) is still tolerated: it is the last request of a run, and the previous dates are kept.
- **Smoke script.** `scripts/smoke_firefox.py` uses the real fetchers, URLs, selectors and parsers, in the same order and with the same delay as `criterion-closet-bot all`. The stages are: catalog sitemap (no browser), example.com, closet picks, movie list, coming soon. Each stage prints one of:
  - `PASS`;
  - `FAIL` (exit 1): a setup or code problem;
  - `BLOCKED` (exit 3): the code and browser worked but the site refused this machine at that time;
  - `STALE` (exit 5): the sitemap is out of date.

  Live result on 2026-12-10 (Windows PC): sitemap PASS (1,908 URLs), example.com PASS, closet picks PASS (440), movie list BLOCKED.
- **Observed (2026-12-10, Windows PC):** example.com and the closet picks list passed (440 interviews). The movie list (`/shop/browse/list`) was `BLOCKED` after 21 s. Together with the Pi notes, this suggests the challenge is specific to that URL and not to the machine. A permitted alternative source is being researched (see Remaining Phase B work).

## Status

Phase A is complete and works live: 419 interviews and 1,891 movies (matches the site's result count), with 18 movies carrying an `available_date`. A repeat run reports 0 added, 0 removed and 0 changed.

Phase B works live but is only partly rolled out: details exist for the 3 oldest interviews (Del Toro 2010, Michael K. Williams, Bill Hader 2011). The remaining 416 need about 140 runs at the default batch of 3.

Tests: 74 offline tests and 1 live test. `tests/test_pipeline_contract.py` checks that repeat runs on unchanged input report no changes, that the browser crawl and the saved-page import write identical records, and that catalog URLs join to movie URLs. The README's Testing section describes the layers (unit, integration, contract, live). `tests/test_saved_page.py` covers the saved-page import (stated count, challenge and partial pages, dates, CLI). `tests/conftest.py` blocks network access in every test not marked `live`. The sitemap watcher (parsing, validation, freshness, diff, CLI exit codes) is covered by `tests/test_sitemap.py`. They cover the interview and movie parsers, name cleaning, the diff (including field-restricted diffs), `carry_over`, atomic writes, the run lock, the detail parser, batch selection and merge, availability dates, challenge detection and the fetcher's wait loop (`wait_for_rows` with a fake page and clock), the truncated-crawl guard, and both CLIs' exit codes and "keep previous output" behaviour (with a fake fetcher), all offline. The live test loads the Del Toro 2010 page. Only the Selenium driver itself (`_make_driver`, `_DriverPage`) is covered just by live runs and `scripts/smoke_firefox.py`.

Not yet tested: a run on Linux (Firefox install paths and the `geckodriver` download), and anything on the Raspberry Pi.

Known limitations: only the 3 oldest interviews have details; the movie list (`/shop/browse/list`) is often blocked by a Cloudflare challenge, so `movies.json` can go stale until a permitted source is found; only the latest run is kept; robots.txt is checked by hand, not in code.

## Remaining Phase B work

- Run the detail crawler over the remaining 416 interviews. Decide between a larger `--batch`, a loop, or a schedule, keeping the delay polite.
- Test on Linux (see Status).
- Movie list source (research done 2026-12-10): Criterion has no API or data feed. The sitemap watcher (`catalog`) is built and handles daily change detection. Still open:
  - checking the saved-page import (`movies --from-file`, built) on a real saved page. The "N Results" markup was not available offline, so the count check uses a text regex that is unconfirmed. Wikidata (CC0: P9584 Criterion film ID, P12279 spine number) plus the Wikipedia list (CC BY-SA, needs attribution) remain an option for filling fields automatically;
  - why the sitemap has 1,908 URLs against 1,891 list rows. `/shop/browse` pages are challenged just like `/shop/browse/list`. Terms §5.8(vii) still apply, and permission would be requested through https://www.criterion.com/contact_us.

## Future work (not started)

1. Run daily on a Raspberry Pi (cron or a systemd timer), using `uv sync` on the Pi. Model and OS are not yet decided. It needs Firefox ESR and `geckodriver` for arm64 (Selenium Manager may not provide an arm64 build, so verify this). Test on a desktop Linux machine first.
2. Email a daily report of new and changed interviews and movies. SMTP provider is not yet decided.
3. A public site, to be designed once the detail crawl has covered all interviews. Under consideration: a static site generated from the JSON files (Jinja2 plus browser-side search, served by Caddy or nginx), moving to Flask if server-side search or routes are needed. Django is likely more than needed because there are no user accounts and the crawler is the only writer. Not yet decided.
4. Additional crawlers (film catalog detail pages, new releases, shop stock). Not yet specified.
5. Possibly a database in place of flat files.
6. Keeping a history of runs. Today only the last run is kept, so the diff only covers one day.
7. A robots.txt check in code. (The row-count sanity check is done: see "Bot protection and exit codes".)
8. Early v0 ideas (consolidated from `AGENTS_1.md`, not yet started): optional TMDB/IMDb metadata enrichment (with required attribution), YouTube Closet Picks playlist embeds (`youtube-nocookie.com`) with per-pick start/end timestamps ("Pick Moments"), and storing data/SQLite/cache on an external Seagate drive mounted at `/mnt/seagate` (with an `ismount` startup guard).

See [Raspberry Pi setup and debugging notes](RASPBERRY_PI.md).
