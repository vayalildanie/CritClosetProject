# CritClosetProject

crawler for my raspberry pi

Crawlers for criterion.com that collect the Criterion Closet Picks interviews and the shop's film list into JSON files. Pages are loaded in the already-installed Firefox through Selenium (criterion.com sits behind a Cloudflare challenge that a real browser passes), and parsed with BeautifulSoup. Python is managed with [uv](https://docs.astral.sh/uv/).

Project status: the list crawlers are complete, the interview detail crawler is built and being rolled out, and the Raspberry Pi run, email reports and a public site are planned. See [AGENTS.md](AGENTS.md) for the full design notes.

## What it collects

| Crawler | Source | Output (in `output/`) |
|---|---|---|
| `interviews` | Closet Picks search page | `closet_picks_interviews.json`: 419 interviews with `name, title, filmed_date, shop_url, image_url` |
| `movies` | Shop browse list, plus the "coming soon" page | `movies.json`: 1,891 films and box sets with `spine, title, director, country, year, type, url, image_url, available_date` |
| `details` | Each interview's `shop_url` page | Adds `description, video_url, picks, details_crawled_at` to each interview in `closet_picks_interviews.json` |

- **Diffs:** every list run compares against the previous run and writes `changes_interviews.json` and `changes_movies.json` (added, removed, changed). Only the latest run is kept.
- **Availability dates:** `available_date` is the release date for titles on the coming-soon page, and `null` otherwise. A title that is released goes back to `null`, which shows up in the diff.
- **Interview details:** the detail crawler is slow on purpose. Each run takes the 3 oldest interviews that have no details yet and adds them, saving after every page. The list crawler keeps those details when it re-runs, and a lock file stops the two commands from running at once. So far, only 3 of the 419 interviews have details.

## Setup

You need Python 3.11+, [uv](https://docs.astral.sh/uv/), and Firefox installed in its default location (Windows, or Linux at `/usr/bin/firefox`, `/usr/bin/firefox-esr` or `/snap/bin/firefox`). Selenium downloads `geckodriver` on the first run.

```bash
uv sync
```

## Usage

```bash
uv run criterion-closet-bot all                 # both list crawlers (or: interviews | movies)
uv run criterion-closet-bot movies --delay 5    # seconds between page loads, default 3
uv run criterion-closet-bot-details             # add details to the next 3 oldest interviews
uv run criterion-closet-bot-details --batch 10  # a larger group (default delay 8 seconds)
```

Both commands accept `--headed` to show the Firefox window and `--output-dir` to change where files go. Be polite to the site: keep the delays, and do not run the crawlers in a tight loop.

## Tests

```bash
uv run pytest                            # 23 offline tests on saved HTML, no browser or network
uv run pytest -m live                    # 1 live test: loads one real interview page in Firefox
uv run python scripts/smoke_firefox.py   # staged live check of Firefox and both Criterion pages
```

The offline tests cover the parsers, the diff and merge logic, atomic writes, the run lock, the detail parser and batching, and availability dates. The browser fetcher and the command-line wiring are checked only by live runs.

## Not done yet

- Detail crawl of the remaining 416 interviews.
- A test run on Linux, then the Raspberry Pi (including an arm64 `geckodriver`).
- A daily scheduled run, and an emailed report of new and changed interviews and movies.
- A public site (a static site, Flask or similar, still to be decided).
- More crawlers (film catalog detail, new releases, shop stock), a run history, a sanity check for truncated crawls, and a robots.txt check in code.
