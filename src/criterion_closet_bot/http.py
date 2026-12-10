"""Browser fetcher: loads pages in the already-installed Firefox via Selenium.

criterion.com sits behind Cloudflare, which blocks plain HTTP clients, so pages are loaded in a real Firefox.
A fresh browser session is used per page: reusing one session for back-to-back pages triggered a challenge.

Cloudflare's "Just a moment..." page often clears by itself after a few seconds. If it is still showing after
`challenge_grace` seconds, the fetcher raises ChallengeError and the caller stops the run. The challenge is never
automated, spoofed or worked around.
"""
import logging
import sys
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service

from .errors import ChallengeError

BASE_URL = "https://www.criterion.com"

# The project expects Firefox to already be installed (geckodriver is fetched by Selenium Manager).
FIREFOX_PATHS = [
    Path(r"C:\Program Files\Mozilla Firefox\firefox.exe"),
    Path(r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe"),
    Path("/usr/bin/firefox"),
    Path("/usr/bin/firefox-esr"),
    Path("/snap/bin/firefox"),
]

# Page titles of bot-protection interstitials (lower case).
CHALLENGE_TITLES = ("just a moment", "attention required", "verify you are human")

log = logging.getLogger(__name__)


def find_firefox() -> str:
    for path in FIREFOX_PATHS:
        if path.exists():
            return str(path)
    sys.exit("Firefox not found in the expected locations: " + ", ".join(map(str, FIREFOX_PATHS)))


def is_challenge(title: str) -> bool:
    """True if `title` is a bot-protection interstitial and not the real page."""
    lowered = (title or "").lower()
    return any(marker in lowered for marker in CHALLENGE_TITLES)


def wait_for_rows(page, url: str, row_selector: str, timeout: float, challenge_grace: float,
                  *, clock=time.monotonic, sleep=time.sleep) -> str:
    """Poll `page` until `row_selector` matches and the row count stops growing, then return the HTML.

    `page` needs title(), count(selector) and html(). Raises ChallengeError if a challenge is still showing after
    `challenge_grace` seconds, and TimeoutError if no stable rows appear within `timeout` seconds.
    """
    start = clock()
    last = -1
    while True:
        count = page.count(row_selector)
        if count and count == last:
            return page.html()
        last = count
        elapsed = clock() - start
        title = page.title()
        if count == 0 and is_challenge(title) and elapsed >= challenge_grace:
            raise ChallengeError(f"{url}: bot-protection challenge did not clear after {elapsed:.0f}s "
                                 f"(title={title!r})")
        if elapsed >= timeout:
            raise TimeoutError(f"{url}: no '{row_selector}' rows after {timeout:.0f}s (title={title!r})")
        sleep(1)


class _DriverPage:
    """Adapter from a Selenium driver to the small interface wait_for_rows uses."""

    def __init__(self, driver):
        self.driver = driver

    def title(self) -> str:
        return self.driver.title

    def count(self, selector: str) -> int:
        return len(self.driver.find_elements("css selector", selector))

    def html(self) -> str:
        return self.driver.page_source


class FirefoxFetcher:
    def __init__(self, delay: float = 3.0, timeout: float = 60.0, headless: bool = True,
                 challenge_grace: float = 20.0):
        self.delay = delay  # pause before each page load after the first
        self.timeout = timeout
        self.headless = headless
        self.challenge_grace = challenge_grace
        self._first = True

    def _make_driver(self) -> webdriver.Firefox:
        opts = Options()
        opts.binary_location = find_firefox()
        if self.headless:
            opts.add_argument("-headless")
        # The pages never reach readyState "complete" (a slow third-party resource),
        # so don't block on the load event; wait for the table rows instead.
        opts.page_load_strategy = "none"
        return webdriver.Firefox(options=opts, service=Service())

    def get_html(self, url: str, row_selector: str) -> str:
        """Load `url` and return its HTML once `row_selector` matches and the row count has stopped growing."""
        if not self._first:
            time.sleep(self.delay)
        self._first = False
        log.info("GET %s", url)
        driver = self._make_driver()
        try:
            driver.get(url)
            return wait_for_rows(_DriverPage(driver), url, row_selector, self.timeout, self.challenge_grace)
        finally:
            driver.quit()
