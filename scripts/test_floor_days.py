import datetime, importlib.util, pathlib, sys, unittest

here = pathlib.Path(__file__).parent
sys.path.insert(0, str(here))
spec = importlib.util.spec_from_file_location("floor_days", here / "floor_days.py")
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)

# The Majority Leader's weekly schedule, trimmed (week of Dec 7, 2026), with an
# older week the page keeps below it.
LEADER = """
<h2>WEEK OF DECEMBER 7</h2>
<p><strong>TUESDAY, DECEMBER 8</strong></p>
<p>On Tuesday, the House will meet at noon for morning hour and 2:00 p.m. for legislative business. Votes will be postponed until 6:30 p.m.</p>
<p><strong>Legislation Considered Under Suspension of the Rules:</strong></p>
<p><a href="#"><strong>H.R. 8225</strong></a> &ndash; To designate the facility of the United States Postal Service (Sponsored by Rep. Moore (UT) / Oversight and Government Reform Committee)</p>
<p><strong>WEDNESDAY, DECEMBER 9 AND THE BALANCE OF THE WEEK</strong></p>
<p>On Wednesday, the House will meet at 10:00 a.m. for morning hour and noon for legislative business.</p>
<p><strong>Legislation Considered Pursuant to a Rule:</strong></p>
<p><strong>H.R. 5101</strong> &ndash; Rural Broadband Act (Sponsored by Rep. X / Energy and Commerce Committee)</p>
<h2>WEEK OF MARCH 23</h2>
<p><strong>MONDAY, MARCH 23</strong></p>
<p><strong>H.R. 1</strong> &ndash; An old bill</p>
"""

# A Senate Democrats "Schedule for" post, trimmed.
SENATE = """
<h1>Schedule for Monday, December 7, 2026</h1>
<p>The Senate stands adjourned until 3:00pm on Monday, December 7, 2026.</p>
<p>At approximately 5:30pm, the Senate will vote on adoption of S.Res.979, providing for en bloc consideration of certain nominations. Following disposition of the resolution, the Senate will vote on the motion to invoke cloture on the motion to proceed to Cal. #462, H.R.2913, the legislative vehicle for a CR.</p>
<a>Print</a> <p>H.R. 9999 in the footer</p>
"""

FEED = """
<a href="https://www.democrats.senate.gov/2026/12/03/schedule-for-monday-december-7-2026">Schedule for Monday</a>
<a href="https://www.democrats.senate.gov/2026/12/02/schedule-for-thursday-december-3-2026">Schedule for Thursday</a>
<a href="https://www.democrats.senate.gov/2026/12/03/wrap-up-for-thursday-december-3-2026">Wrap Up</a>
"""

# The Press Gallery's log (Dec 3, 2026), trimmed: what passed today, and the
# agreements setting business for later days.
PRESS = """
<p>Thursday, December 3, 2026</p>
<p>7:49 p.m. The Senate stands adjourned until 3:00 p.m. on Monday, December 7, 2026.</p>
<p>Passed S.388 &ndash; Promoting Resilient Buildings Act.</p>
<p>6:49 p.m. Senator Britt got unanimous consent that the cloture motion with respect to S.Res. 979, En bloc nominations, ripen immediately, if cloture is invoked, all post-cloture time be expired and the Senate vote on the adoption of the resolution at 5:30 p.m. on Monday, December 7th, and that Senator Merkley or his designee to make a motion to proceed to S.J.Res. 221, A joint resolution, no earlier than Tuesday, December 8th.</p>
<p>2:15 p.m. Senator Thune asked that the Senate vote on passage of S. 12 on Wednesday, December 2nd.</p>
"""

CONVENE = """<CongressSessionDayConvenings>
<SessionDay><NextConveneDate>2026-12-03T10:00:00-05:00</NextConveneDate></SessionDay>
<SessionDay><NextConveneDate>2026-12-07T15:00:00-05:00</NextConveneDate></SessionDay>
</CongressSessionDayConvenings>"""


class FloorDaysTest(unittest.TestCase):
    def test_press_log_takes_only_bills_set_on_a_day_ahead(self):
        items = module.parse_press_log(module.plain_lines(PRESS), datetime.date(2026, 12, 6))
        self.assertEqual([(i["bill_id"], i["scheduled_for"]) for i in items], [("sres979-119", "2026-12-07")],
                         "not what passed, not 'no earlier than', not a day past")

    def test_next_convenings_still_ahead(self):
        now = datetime.datetime(2026, 12, 6, tzinfo=datetime.timezone.utc)
        self.assertEqual(module.next_convenings(CONVENE, now), {"2026-12-07": "2026-12-07T15:00:00-05:00"})

    def test_leader_names_only_single_days_of_the_current_week(self):
        items = module.parse_leader(module.plain_lines(LEADER), datetime.date(2026, 12, 6))
        self.assertEqual([i["bill_id"] for i in items], ["hr8225-119"])
        self.assertEqual(items[0]["scheduled_for"], "2026-12-08")
        self.assertEqual(items[0]["consideration"], "suspension")
        self.assertEqual(items[0]["meets_at"], "2026-12-08T14:00:00-05:00")

    def test_senate_schedule_names_the_next_day_and_its_bills(self):
        items = module.parse_senate_schedule(module.plain_lines(SENATE))
        self.assertEqual([i["bill_id"] for i in items], ["sres979-119", "hr2913-119"])
        self.assertTrue(all(i["scheduled_for"] == "2026-12-07" for i in items))
        self.assertEqual(items[0]["meets_at"], "2026-12-07T15:00:00-05:00")

    def test_only_schedules_still_ahead(self):
        links = module.senate_schedule_links(FEED, datetime.date(2026, 12, 6))
        self.assertEqual(links, ["https://www.democrats.senate.gov/2026/12/03/schedule-for-monday-december-7-2026"])

    def test_clock(self):
        self.assertEqual(module.clock("noon"), (12, 0))
        self.assertEqual(module.clock("3:00pm"), (15, 0))
        self.assertEqual(module.clock("10 a.m."), (10, 0))


if __name__ == "__main__":
    unittest.main()
