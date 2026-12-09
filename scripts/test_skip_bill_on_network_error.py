import unittest

import requests

import skip_bill_on_network_error as skip


class Scraper:
    def __init__(self, failing):
        self.failing, self.warnings = failing, []

    def warning(self, message):
        self.warnings.append(message)

    def scrape_bill(self, bill_id):
        if bill_id in self.failing:
            raise requests.exceptions.ConnectTimeout("Connection to malegislature.gov timed out")
        yield {"id": bill_id}

    def scrape(self, ids):
        for bill_id in ids:
            yield from self.scrape_bill(bill_id)


class SkipBillOnNetworkError(unittest.TestCase):
    def test_a_timed_out_bill_is_skipped_and_the_rest_kept(self):
        scraper = Scraper({"H1071"})
        skip.install(scraper, "ma")
        self.assertEqual([b["id"] for b in scraper.scrape(["H1070", "H1071", "H1072"])], ["H1070", "H1072"])
        self.assertEqual(len(scraper.warnings), 1)
        self.assertIn("ConnectTimeout", scraper.warnings[0])

    def test_other_states_still_fail_loudly(self):
        scraper = Scraper({"H1"})
        skip.install(scraper, "pa")
        with self.assertRaises(requests.exceptions.ConnectTimeout):
            list(scraper.scrape(["H1"]))

    def test_other_errors_are_not_swallowed(self):
        scraper = Scraper(set())
        scraper.scrape_bill = lambda bill_id: (_ for _ in ()).throw(ValueError("bad page"))
        skip.install(scraper, "ma")
        with self.assertRaises(ValueError):
            list(scraper.scrape(["H1"]))


if __name__ == "__main__":
    unittest.main()
