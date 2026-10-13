"""Staged smoke test: can Selenium drive the installed Firefox, and can it load the Criterion pages?

Run:  uv run python scripts/smoke_firefox.py
Stages run in order and stop at the first failure.
"""
import sys
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service

# Hardcoded: the project expects Firefox to already be installed.
FIREFOX_PATHS = [
    Path(r"C:\Program Files\Mozilla Firefox\firefox.exe"),
    Path(r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe"),
    Path("/usr/bin/firefox"),
    Path("/usr/bin/firefox-esr"),
    Path("/snap/bin/firefox"),
]


def find_firefox() -> str:
    for p in FIREFOX_PATHS:
        if p.exists():
            return str(p)
    sys.exit("Firefox not found in the expected locations: " + ", ".join(map(str, FIREFOX_PATHS)))


def make_driver() -> webdriver.Firefox:
    opts = Options()
    opts.binary_location = find_firefox()
    opts.add_argument("-headless")
    # The pages never reach document.readyState == "complete" (a slow third-party resource),
    # so don't block on the load event; wait for the table rows instead.
    opts.page_load_strategy = "none"
    return webdriver.Firefox(options=opts, service=Service())  # Selenium Manager locates geckodriver


def stage(name: str, ok: bool, detail: str) -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    if not ok:
        sys.exit(1)


def main() -> None:
    # Stage 1: any ordinary page loads in Firefox.
    driver = make_driver()
    try:
        driver.get("https://example.com")
        wait_for(lambda: "Example Domain" in driver.title, 30)
        stage("example.com", "Example Domain" in driver.title, f"title={driver.title!r}")
    finally:
        driver.quit()

    # Stage 2: each Criterion page loads in its own fresh browser session.
    # (Reusing one session for back-to-back pages triggered a Cloudflare challenge on the second.)
    for label, url, selector, minimum in [
        ("closet picks", "https://www.criterion.com/closet-picks/search", "tr.all-closet-picks-table-row", 400),
        ("movie list", "https://www.criterion.com/shop/browse/list", "tr.gridFilm", 1800),
    ]:
        driver = make_driver()
        try:
            driver.get(url)
            count = lambda: len(driver.find_elements("css selector", selector))
            wait_for(lambda: count() >= minimum, 45)
            stage(label, count() >= minimum, f"title={driver.title!r}, {count()} rows (expected >= {minimum})")
        finally:
            driver.quit()
        time.sleep(3)
    print("All stages passed.")


def wait_for(condition, seconds: int) -> None:
    for _ in range(seconds):
        if condition():
            return
        time.sleep(1)


if __name__ == "__main__":
    main()
