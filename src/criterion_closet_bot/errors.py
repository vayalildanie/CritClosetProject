"""Errors that end a run on purpose, and the exit codes the commands use for them.

Exit codes (for cron and scripts):
    0  success
    1  other failure (a page timed out, a crash, some detail pages failed)
    2  bad command-line arguments (argparse)
    3  blocked by bot protection: no further requests were made and previous output is unchanged
    4  crawl looked incomplete (sharp drop in rows): previous output is unchanged
    5  a source looked stale (sitemap not regenerated recently): previous output is unchanged
"""

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_BLOCKED = 3
EXIT_INCOMPLETE = 4
EXIT_STALE = 5


class ChallengeError(RuntimeError):
    """The site served a bot-protection challenge that did not clear. Stop making requests for this run."""


class IncompleteCrawlError(RuntimeError):
    """A crawl returned far fewer rows than the previous run, so it is not trusted and not written."""


class StaleSourceError(RuntimeError):
    """A source has not been updated for longer than expected, so a "no changes" result could not be trusted."""
