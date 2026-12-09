"""One bill's page timing out shouldn't end a whole scrape.

Massachusetts' scraper already skips a bill whose main page fails, but its
cosponsor and action pages are fetched without that guard, so a single
connection timeout (malegislature.gov drops a request every hour or two from
GitHub's runners) ended passes of one to three hours. For the states listed
here, a network error inside one bill's scrape skips that bill with a warning;
the bills before and after it are kept, and a later pass fetches it again.
"""
import requests

STATES = {"ma"}


def guard(scrape_bill, warn):
    """Wraps a scraper's scrape_bill generator: a requests error (timeouts,
    refused connections, 5xx after retries) skips the bill instead of raising."""
    def guarded(*args, **kwargs):
        try:
            yield from scrape_bill(*args, **kwargs)
        except requests.exceptions.RequestException as error:
            warn(f"skipped a bill after a network error ({type(error).__name__}: {error}); a later pass fetches it again")
    return guarded


def install(scraper, state):
    if state in STATES and callable(getattr(scraper, "scrape_bill", None)):
        scraper.scrape_bill = guard(scraper.scrape_bill, scraper.warning)
