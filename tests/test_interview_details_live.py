import pytest

from criterion_closet_bot import interview_details as details
from criterion_closet_bot.http import FirefoxFetcher

from test_interview_details import assert_del_toro_2010

DEL_TORO_URL = "https://www.criterion.com/shop/collection/645-guillermo-del-toro-s-closet-picks"


@pytest.mark.live
def test_crawl_one_del_toro_2010():
    """Loads the real page in Firefox once. Run with: uv run pytest -m live"""
    assert_del_toro_2010(details.crawl_one(FirefoxFetcher(), DEL_TORO_URL))
