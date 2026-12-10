# Running on a Raspberry Pi

Assumes Raspberry Pi OS (64-bit) and SSH access as `pi@raspberrypi.local`. Adjust the user and host to suit.

## 1. Copy the project

Copy the source only. Do not copy `.venv/` (Windows binaries) or `output/`.

**Option A: git bundle (keeps history).** On your PC, in the project folder:

```bash
git bundle create ccb.bundle --all
scp ccb.bundle pi@raspberrypi.local:~/
```

On the Pi:

```bash
git clone ~/ccb.bundle criterion-closet-bot && cd criterion-closet-bot
```

**Option B: plain copy.** On your PC:

```bash
scp -r src tests scripts pyproject.toml uv.lock .python-version AGENTS.md pi@raspberrypi.local:~/criterion-closet-bot/
```

(Run `ssh pi@raspberrypi.local mkdir -p criterion-closet-bot` first.)

## 2. Install system requirements (once)

```bash
sudo apt update && sudo apt install -y firefox-esr curl
curl -LsSf https://astral.sh/uv/install.sh | sh && source ~/.bashrc
```

The project looks for Firefox at `/usr/bin/firefox-esr`. It runs headless, so no display is needed.

## 3. Install dependencies

```bash
cd ~/criterion-closet-bot
uv sync
```

`uv sync` creates a fresh `.venv` for the Pi and installs the exact versions in `uv.lock`. If the Pi's Python is too old, uv downloads a suitable one.

## 4. Run the tests

```bash
uv run pytest                           # parser and diff tests, no browser or network
uv run python scripts/smoke_firefox.py  # live check: example.com, then both Criterion pages
```

The first browser run makes Selenium Manager download `geckodriver`. If it fails there, see "If geckodriver fails" below.

## 5. Run the crawl

```bash
uv run criterion-closet-bot all
ls output/
```

`output/` then contains `catalog.json`, `closet_picks_interviews.json` and `movies.json`.

For a daily unattended run, `uv run criterion-closet-bot catalog` is the dependable part. It reads the S3 sitemap over plain HTTP, needs no Firefox and is never challenged. Run it, and check it exits `0`, before trying the browser crawlers.

When the catalog log says URLs have no row in `movies.json`, refresh the full list by hand:
1. On your PC, open https://www.criterion.com/shop/browse/list, wait for the films to show, and save the page (Ctrl+S).
2. Copy it to the Pi: `scp list.html pi@raspberrypi.local:~/criterion-closet-bot/`
3. On the Pi, run `uv run criterion-closet-bot movies --from-file list.html`. Exit `4` means the file was a challenge page or only partly loaded, so save it again. From the second run on it also contains `changes_interviews.json` and `changes_movies.json`.

The Pi is slower than a PC, so if a page times out, raise the delay: `uv run criterion-closet-bot all --delay 10`.

## If geckodriver fails

I have not verified that Selenium Manager provides an arm64 `geckodriver`. If the smoke test errors while locating or downloading it:

1. Download the `linux-aarch64` build from https://github.com/mozilla/geckodriver/releases.
2. Unpack it to `/usr/local/bin/geckodriver` and run `sudo chmod +x /usr/local/bin/geckodriver`.
3. Rerun the smoke test. Selenium uses a `geckodriver` found on `PATH`.

## If Cloudflare blocks it

The smoke script prints `BLOCKED` for a stage, and the crawler exits with code `3`, when a Cloudflare challenge does not clear within 20 seconds. The run then stops with no further requests, and the previous output is left unchanged. That means the Pi setup itself works but the site refused the request. A raised `--delay` did not fix this in earlier tests. Do not add spoofing, automate the checkbox or reuse challenge cookies. Report it instead. Exit code `1` (`FAIL`) means a real setup or code problem, and `4` means the crawl looked truncated.

---

# Resume Criterion Closet Crawler debugging on the Raspberry Pi

I’m starting this session from `/home/vayalildanie/Documents/CCC` so you can inspect the parent project context as well as the crawler repo. The actual repo is `Criterion-Closet-Crawler/`. Read both `AGENTS.md` files and check the current Git status before changing anything.

## Goal

Make the crawler work reliably on this Pi, including fetching the current Criterion movie catalog and passing all stages of `scripts/smoke_firefox.py`. I ultimately want unattended cron operation, so prefer headless Firefox. A test that skips the movie list, lowers its threshold to turn a failure green, or substitutes fixture data for the live catalog does not meet the goal.

## What we observed

- Device: Raspberry Pi 4, arm64, 4 GB RAM. At the time of testing, installed Firefox was 161.0 and Selenium Manager had cached arm64 geckodriver 0.37.1. Selenium launched Firefox successfully and the example.com smoke stage passed.
- The smoke script loads the closet-picks list and movie list in separate, fresh Firefox sessions, with a 45-second wait per page. It stops at the first failure. Production `src/criterion_closet_bot/http.py` defaults to a 60-second timeout and waits for matching rows to stabilize. The smoke script has its own driver and wait code, so a production fetcher change does not automatically change the smoke script.
- My original failure was at the final movie-list stage (`https://www.criterion.com/shop/browse/list`, selector `tr.gridFilm`). One later full smoke run failed earlier: the closet-picks list showed “Just a moment...” with zero rows, so that run never reached the movie list.
- In subsequent isolated headless probes, the closet-picks list loaded 436 rows in about 5–6 seconds on four attempts. One interview detail page (Del Toro 2010) loaded eight picks in about six seconds. These checks do not establish that every detail page works.
- Three headless movie-list probes still showed Cloudflare verification and zero movie rows after 150 seconds. A screenshot confirmed a “Verify you are human” checkbox. The proposed increase to 120 seconds therefore was not a reliable fix.
- One headed probe also ended on Cloudflare verification at about 150 seconds. A visible window alone did not fix it. We did not establish why Cloudflare challenges the request, or whether the decision depends on the URL, host environment, network, or something else. Selenium reporting `navigator.webdriver = true` is normal and is not proof of the trigger.
- No crawler source or timeout defaults were changed during these experiments. Temporary diagnostics and screenshots may still be under `/tmp/cfdiag/`.

## What to investigate next

Use systematic debugging. Start with the current smoke script, `http.py`, `movies.py`, the movie fixtures, and the existing JSON schema. Check whether Criterion currently offers a permitted way to fetch the same catalog, such as a documented feed or another public catalog view that supports unattended use. `/shop/browse` was mentioned as a candidate, not verified as a replacement. Before adopting a source, check current terms, request scope, and any permission requirements. If access is challenged, stop further requests for that run and report it; don’t automate the checkbox, spoof browser identity, or reuse challenge tokens.

If a suitable source exists, verify catalog completeness, pagination and request cost, field coverage, stable film/box-set URLs used for joins and diffs, and compatibility with the coming-soon availability enrichment. Don’t assume the old count of 1,891 films is still current. Preserve the last good output if the catalog fetch is blocked, empty, or clearly incomplete. Keep any live checks limited and polite.

Validate with offline parser and failure-path tests, then run the full live smoke test on this Pi against the same source the crawler actually uses. Report which stages passed and what confirmed a complete catalog. If you can’t establish a permitted, reliable unattended source, say so explicitly and identify what would unblock it, such as a feed or permission from Criterion. Don’t mark the issue fixed on the basis of offline tests alone.

## Separate cron context

`Criterion-Closet-Crawler-cron/` is a Git worktree on `feature/pi-cron`, not a runtime dependency. At the last check it contained a design and implementation plan (`c6a31f8`), but no implemented cron runner or installed user crontab. The main checkout can be scheduled directly later. Leave the worktree and scheduling alone for now; first verify that the crawler can run successfully unattended.
