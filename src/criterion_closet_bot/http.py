"""Browser fetcher: loads pages in the already-installed Firefox via Selenium.

criterion.com sits behind Cloudflare, which blocks plain HTTP clients, so pages are loaded in a real Firefox.
A fresh browser session is used per page: reusing one session for back-to-back pages triggered a challenge.
"""
import logging
import sys
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service

BASE_URL = "https://www.criterion.com"

# The project expects Firefox to already be installed (geckodriver is fetched by Selenium Manager).
FIREFOX_PATHS = [
    Path(r"C:\Program Files\Mozilla Firefox\firefox.exe"),
    Path(r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe"),
    Path("/usr/bin/firefox"),
    Path("/usr/bin/firefox-esr"),
    Path("/snap/bin/firefox"),
]

log = logging.getLogger(__name__)


def find_firefox() -> str:
    for path in FIREFOX_PATHS:
        if path.exists():
            return str(path)
    sys.exit("Firefox not found in the expected locations: " + ", ".join(map(str, FIREFOX_PATHS)))


class FirefoxFetcher:
    def __init__(self, delay: float = 3.0, timeout: float = 60.0, headless: bool = True):
        self.delay = delay  # pause before each page load after the first
        self.timeout = timeout
        self.headless = headless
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
            deadline = time.monotonic() + self.timeout
            last = -1
            while time.monotonic() < deadline:
                count = len(driver.find_elements("css selector", row_selector))
                if count and count == last:
                    return driver.page_source
                last = count
                time.sleep(1)
            raise TimeoutError(f"{url}: no '{row_selector}' rows after {self.timeout:.0f}s (title={driver.title!r})")
        finally:
            driver.quit()
