# CritClosetProject

Crawlers for criterion.com that collect the Criterion Closet Picks interviews and the shop's film and box set catalog into JSON files, built to run daily on a Raspberry Pi.

This is a personal, non-commercial project. All data belongs to the Criterion Collection. Criterion's Terms of Use (§5.8 vii) prohibit collecting data by automated means, so keep the footprint small, credit Criterion, and do not republish without permission. Design notes for contributors and coding agents are in [AGENTS.md](AGENTS.md).

## How the pipeline works

| Command | Source | Needs Firefox? | Output (in `output/`) |
|---|---|---|---|
| `catalog` | Criterion's public sitemap (`films.xml`, `boxsets.xml`), which robots.txt points to | No | `catalog.json`: every film and box set URL with its last-modified date (1,908 on 2026-12-10) |
| `interviews` | Closet Picks search page | Yes | `closet_picks_interviews.json`: about 419 interviews with `name, title, filmed_date, shop_url, image_url` |
| `movies` | Shop browse list, plus the "coming soon" page | Yes | `movies.json`: about 1,891 films and box sets with `spine, title, director, country, year, type, url, image_url, available_date` |
| `movies --from-file` | A copy of the shop list page that **you** saved in your browser | No | `movies.json` (same fields) |
| `criterion-closet-bot-details` | Each interview's page | Yes | Adds `description, video_url, picks, details_crawled_at` to interviews, 3 at a time |

- **Change reports.** Each run compares the new data with the previous run and writes `changes_catalog.json`, `changes_interviews.json` and `changes_movies.json`, each listing `added`, `removed` and `changed`. The first run writes no diff, and only the latest run is kept.
- **The catalog watcher is the dependable daily part.** The sitemap is static XML regenerated daily, with no bot protection, and two small requests cover the whole catalog, coming-soon titles included. It has URLs only. Spine, director and the other fields come from the movie list.
- **The movie list page is often blocked.** It sits behind a Cloudflare "Verify you are human" check that the crawler does not and must not get past. When the catalog reports titles that `movies.json` lacks, refresh the list by hand (see [Refreshing the movie list by hand](#refreshing-the-movie-list-by-hand)).
- **Safety rails.** A run never overwrites good data with bad. On a bot-protection block, a sharp drop in rows, or a sitemap that has stopped updating, the run stops, makes no further requests, leaves the previous files unchanged, and exits with a specific code (see [Exit codes](#exit-codes)).

## Install (fresh clone)

You need git, [uv](https://docs.astral.sh/uv/) and, for the browser crawlers, Firefox. uv installs the right Python (3.12) by itself.

**Windows**

```powershell
winget install --id astral-sh.uv -e --source winget
```

Open a new terminal so `uv` is on your PATH. Install Firefox in its default location (`C:\Program Files\Mozilla Firefox`).

**Linux / Raspberry Pi OS (64-bit)**

```bash
sudo apt update && sudo apt install -y git firefox-esr curl
curl -LsSf https://astral.sh/uv/install.sh | sh && source ~/.bashrc
```

Firefox is looked for at `/usr/bin/firefox`, `/usr/bin/firefox-esr` or `/snap/bin/firefox`. It runs headless, so no display is needed.

**Then, on any system**

```bash
git clone https://github.com/vayalildanie/CritClosetProject.git
cd CritClosetProject
uv sync                      # creates .venv with the exact versions in uv.lock
uv run pytest                # offline tests: should all pass, no browser or network
uv run criterion-closet-bot catalog   # first real run: no browser needed
```

On the first browser run, Selenium downloads `geckodriver` into `~/.cache/selenium`. On a Raspberry Pi, if that fails (arm64 builds are not guaranteed):
1. Download the `linux-aarch64` build from https://github.com/mozilla/geckodriver/releases.
2. Unpack it to `/usr/local/bin/geckodriver` and run `sudo chmod +x /usr/local/bin/geckodriver`.

Do not copy `.venv/` or `output/` between machines. Run `uv sync` on each machine instead.

## Usage

```bash
uv run criterion-closet-bot catalog            # sitemap watcher only (no browser)
uv run criterion-closet-bot interviews         # Closet Picks interview list
uv run criterion-closet-bot movies             # full movie list + coming-soon dates (often blocked)
uv run criterion-closet-bot all                # catalog, then interviews, then movies (the default)
uv run criterion-closet-bot-details            # add details to the next 3 oldest interviews
uv run criterion-closet-bot-details --batch 10 # a larger group (8 s between pages by default)
```

Options:
- `--delay` sets the seconds between page loads (default 3 for the list crawlers, 8 for details).
- `--headed` shows the Firefox window.
- `--output-dir` changes where files go (default `output/`).
- `--allow-shrink` accepts a result with far fewer rows than the last run, once you have checked the drop is real.

The two commands share a lock file (`output/.lock`), so they never run at the same time. Be polite to the site: keep the delays, and do not run the crawlers in a loop.

### Refreshing the movie list by hand

Use this when `criterion-closet-bot movies` exits with code 3 (blocked), or when the catalog run logs `catalog URLs have no row in movies.json`.

1. In your own browser, open https://www.criterion.com/shop/browse/list. If it asks, confirm you are human, then wait until the films are listed.
2. Save the page (Ctrl+S, "Web Page, complete"), for example as `output/list.html`.
3. Optionally do the same for https://www.criterion.com/shop/browse?popular=coming-soon to refresh release dates.
4. Import it. This makes no requests:

   ```bash
   uv run criterion-closet-bot movies --from-file output/list.html
   uv run criterion-closet-bot movies --from-file output/list.html --coming-soon-file output/coming_soon.html
   ```

The import refuses a saved challenge page, a page with no film rows, and a page saved before it finished loading (its row count does not match the page's own "N Results" count). In each case it exits with code 4 and leaves `movies.json` unchanged, so just save the page again. Without `--coming-soon-file`, release dates from the previous run are kept.

To refresh the Pi, save the page on your PC, copy it over (`scp list.html pi@raspberrypi.local:~/CritClosetProject/output/`), and run the import on the Pi.

### Daily run (Raspberry Pi)

A good unattended sequence is `catalog`, then `interviews`, then one details batch. Check each exit code and refresh the movie list by hand when the catalog asks for it. For example, with cron (`crontab -e`):

```cron
30 6 * * * cd ~/CritClosetProject && ~/.local/bin/uv run criterion-closet-bot catalog >> output/cron.log 2>&1
40 6 * * * cd ~/CritClosetProject && ~/.local/bin/uv run criterion-closet-bot interviews >> output/cron.log 2>&1
0  7 * * * cd ~/CritClosetProject && ~/.local/bin/uv run criterion-closet-bot-details >> output/cron.log 2>&1
```

The sitemap is regenerated at about 04:30 UTC, so run `catalog` after that. Scheduling and email reports are not yet built into the project.

### Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | Success | Nothing |
| 1 | Failure (timeout, crash, some detail pages failed) | Read the log. Failed detail pages are retried on the next run. |
| 2 | Bad command-line arguments, or a `--from-file` that does not exist | Fix the command |
| 3 | Blocked by Cloudflare's bot check | Retry another day, or use the saved-page import. Never work around the check. |
| 4 | Result looked incomplete (sharp drop in rows, or an unusable saved page) | Check the site, then save the page again or rerun with `--allow-shrink` |
| 5 | The sitemap has not been regenerated for 3+ days | Check http://sitemap.criterion.com/index.xml. Criterion may have moved or dropped it. |

## Testing

```bash
uv run pytest                            # offline suite: no browser, network blocked
uv run pytest -m live                    # 1 live test: loads one real interview page in Firefox
uv run python scripts/smoke_firefox.py   # staged live check of the whole pipeline
```

| Layer | What it checks | Where |
|---|---|---|
| Unit | Parsers for every source (saved HTML and XML in `tests/fixtures/`), name cleaning, diff, `carry_over`, atomic writes, run lock, challenge detection and the fetcher's wait loop, the truncation and staleness guards | `tests/test_*.py` |
| Integration | Both commands end to end with a fake fetcher: exit codes, "previous output kept" on every failure, no requests after a block, the saved-page import | `test_blocking.py`, `test_sitemap.py`, `test_saved_page.py` |
| Contract | Repeat runs on unchanged input report no changes; the browser crawl and the saved-page import write identical records; catalog URLs join to movie URLs | `test_pipeline_contract.py` |
| Live | The real sitemap, Firefox and each Criterion page, in the same order as `all` | `scripts/smoke_firefox.py`, `pytest -m live` |

`tests/conftest.py` blocks network access in every test not marked `live`. A test that reaches the network fails loudly instead of quietly depending on the site.

The smoke script prints one line per stage:
- `PASS`: the stage worked.
- `FAIL` (exit 1): a setup or code problem.
- `BLOCKED` (exit 3): Cloudflare refused this machine. Setup and code are fine. The movie list stage is often blocked, which is expected.
- `STALE` (exit 5): the sitemap is out of date.

On a new machine, catalog sitemap, example.com and closet picks passing means the install works.

## Not done yet

- Checking the saved-page import against a real saved page. The "N Results" markup has not been seen offline yet.
- Detail crawl of the remaining 416 interviews.
- A tested run on Linux and on the Raspberry Pi (including an arm64 `geckodriver`).
- A built-in daily schedule and an emailed report of new and changed titles and interviews.
- Filling in fields for new catalog URLs automatically (for example from Wikidata), and asking Criterion for permission or a feed.
- A public site, a run history, and a robots.txt check in code.
