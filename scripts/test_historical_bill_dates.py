import json
from pathlib import Path
import tempfile
import unittest
from historical_bill_dates import apply


class HistoricalBillDatesTests(unittest.TestCase):
    def test_enriches_only_existing_text_archive_without_fabricating_history(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / 'data/103/bills/hr/hr1/data.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'congress': 103, 'archive_source': 'govinfo-mods', 'actions': [], 'official_title': 'Bill'}))
            bills = [{'congress': 103, 'type': 'HR', 'number': '1', 'introducedDate': '1993-01-05',
                      'latestAction': {'actionDate': '1993-04-06', 'text': 'Referred'}}]
            self.assertEqual(apply(root, 103, bills), 1)
            value = json.loads(path.read_text())
            self.assertEqual(value['introduced_at'], '1993-01-05')
            self.assertEqual(value['status_at'], '1993-04-06')
            self.assertEqual(value['status'], 'Referred')
            self.assertEqual(value['actions'], [])
            self.assertEqual(apply(root, 103, bills), 0)

    def test_rejects_bad_identity_and_preserves_other_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / 'data/103/bills/hr/hr1/data.json'
            path.parent.mkdir(parents=True)
            path.write_text('{"archive_source":"other"}')
            with self.assertRaisesRegex(ValueError, 'No archived bills'):
                apply(root, 103, [{'congress': 103, 'type': 'HR', 'number': '1'}])
            with self.assertRaisesRegex(ValueError, 'identity'):
                apply(root, 103, [{'congress': 103, 'type': '../x', 'number': '1'}])
            self.assertEqual(json.loads(path.read_text()), {'archive_source': 'other'})
