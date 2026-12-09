import unittest

from outage_crash import outage

FRAMES = "Traceback (most recent call last):\n  File \"x.py\", line 1, in <module>\n    go()\n"


class OutageCrash(unittest.TestCase):
    def test_site_outages(self):
        cases = {
            "requests.exceptions.ConnectTimeout: HTTPSConnectionPool(host='malegislature.gov', port=443): Max retries exceeded with url: /Bills/194/H1071/CoSponsor":
                "malegislature.gov: ConnectTimeout",
            "requests.exceptions.HTTPError: 429 Client Error: Too Many Requests for url: https://le.utah.gov/bills/billSearch.jsp":
                "le.utah.gov: rate limited (429)",
            "requests.exceptions.ConnectionError: HTTPSConnectionPool(host='le.utah.gov', port=443): Max retries exceeded (Caused by NameResolutionError(...))":
                "le.utah.gov: ConnectionError",
            "RuntimeError: HTTPSConnectionPool(host='legislation.nysenate.gov', port=443): Max retries exceeded with url: /api/3/bills/2025/S689":
                "legislation.nysenate.gov: RuntimeError",
            "scrapelib.HTTPError: 503 while retrieving https://www.palegis.us/legislation/bills":
                "www.palegis.us: HTTPError",
        }
        for line, expected in cases.items():
            self.assertEqual(outage(f"INFO saved bill\n{FRAMES}{line}\n"), expected, line)

    def test_chained_tracebacks_use_the_last_exception(self):
        log = (f"{FRAMES}TimeoutError: timed out\n\nDuring handling of the above exception, another exception occurred:\n\n"
               f"{FRAMES}urllib3.exceptions.ConnectTimeoutError: (<HTTPSConnection(host='www.palegis.us', port=443)>, 'timed out')\n")
        self.assertEqual(outage(log), "www.palegis.us: ConnectTimeoutError")

    def test_real_failures_are_not_outages(self):
        for line in ["openstates.exceptions.ScrapeError: no objects returned from CABillScraper scrape",
                     "KeyError: 'BillNumber'",
                     "requests.exceptions.HTTPError: 404 Client Error: Not Found for url: https://example.gov/x",
                     "RuntimeError: unexpected page layout"]:
            self.assertIsNone(outage(f"{FRAMES}{line}\n"), line)
        self.assertIsNone(outage("no traceback here\n"))


if __name__ == "__main__":
    unittest.main()
