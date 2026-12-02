import importlib.util
import json
import pathlib
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("member_votes", pathlib.Path(__file__).with_name("member_votes.py"))
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)


def roll_call(root, congress, year, name, data):
    path = root / "data" / str(congress) / "votes" / str(year) / name / "data.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data))


class MemberVotes(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        (self.root / "legislators-lis-to-bioguide.json").write_text(json.dumps({"S123": "K000001"}))
        roll_call(self.root, 118, 2023, "h50", {
            "chamber": "h", "congress": 118, "session": "2023", "number": 50, "date": "2023-03-01T12:00:00-05:00",
            "question": "On Passage", "result": "Passed", "category": "passage", "type": "On Passage",
            "bill": {"congress": 118, "type": "hr", "number": 4691},
            "votes": {"Yea": [{"id": "P000594"}], "Nay": [{"id": "A000001"}]}})
        roll_call(self.root, 118, 2024, "s50", {
            "chamber": "s", "congress": 118, "session": "2024", "number": 50, "date": "2024-05-01T12:00:00-04:00",
            "question": "On the Nomination", "result": "Confirmed",
            "votes": {"Yea": [{"id": "S123"}], "Not Voting": [{"id": "S999"}]}})
        roll_call(self.root, 117, 2021, "h9", {
            "chamber": "h", "congress": 117, "session": "2021", "number": 9, "date": "2021-01-20T12:00:00-05:00",
            "question": "On Agreeing", "result": "Agreed to", "votes": {"Aye": [{"id": "P000594"}]}})

    def test_a_former_member_has_every_congress_they_voted_in_newest_first(self):
        module.compact(self.root, 118); module.compact(self.root, 117)
        self.assertEqual(module.members(self.root), (3, 3))
        history = json.loads((self.root / "member-votes" / "members" / "P000594.json").read_text())
        self.assertEqual([v["rollCallKey"] for v in history["votes"]], ["h-118-2023-50", "h-117-2021-9"])
        first = history["votes"][0]
        self.assertEqual((first["vote"], first["chamber"], first["rollNumber"]), ("Yea", "h", 50))
        self.assertEqual(first["bill"], {"type": "hr", "number": "4691", "title": None})

    def test_senators_resolve_through_their_lis_id_and_unknown_ids_are_dropped(self):
        module.compact(self.root, 118)
        positions = json.loads((self.root / "member-votes" / "congress" / "118.json").read_text())["positions"]
        self.assertIn("K000001", positions)
        self.assertNotIn("S999", positions)

    def test_unchanged_files_are_not_rewritten(self):
        module.compact(self.root, 118); module.compact(self.root, 117)
        module.members(self.root)
        self.assertEqual(module.members(self.root), (3, 0))

    def test_party_by_congress_follows_each_term_including_a_switch(self):
        parties = module.parties_by_congress([
            {"id": {"bioguide": "P000594"}, "terms": [
                {"start": "2019-01-03", "end": "2021-01-03", "party": "Democrat"},
                {"start": "2021-01-03", "end": "2025-01-03", "party": "Independent"}]},
            {"id": {}, "terms": [{"start": "2019-01-03", "end": "2021-01-03", "party": "Republican"}]}])
        self.assertEqual(parties, {"P000594": {"116": "D", "117": "I", "118": "I"}})

    def test_party_medians_count_real_yeas_and_nays_by_party_in_that_congress(self):
        roll_call(self.root, 118, 2023, "h51", {
            "chamber": "h", "congress": 118, "session": "2023", "number": 51, "date": "2023-03-02",
            "votes": {"Nay": [{"id": "P000594"}, {"id": "B000001"}], "Yea": [{"id": "C000001"}],
                      "Not Voting": [{"id": "D000001"}]}})
        module.compact(self.root, 118)
        parties = {bioguide: {"118": "D"} for bioguide in ("P000594", "B000001", "C000001", "D000001")}
        module.members(self.root, parties)
        medians = json.loads((self.root / "member-votes" / "party-medians" / "118.json").read_text())["parties"]["D"]
        self.assertEqual(medians["rollCalls"]["h-118-2023-51"], {"yea": 1, "nay": 2, "majority": "nay"})
        self.assertEqual(medians["members"], 4)
        history = json.loads((self.root / "member-votes" / "members" / "P000594.json").read_text())
        self.assertEqual(history["parties"], {"118": "D"})


if __name__ == "__main__":
    unittest.main()
