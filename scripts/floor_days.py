#!/usr/bin/env python3
"""The day each bill comes up, as early as each chamber's leadership says it.

The Congressional Record names a chamber's next day ("Next Meeting") only the
morning after the session before it. Two sources say it sooner:

  House: the Majority Leader's weekly schedule (majorityleader.gov), posted
    before the week. Its headings are days ("TUESDAY, DECEMBER 8"), each with
    its bills; a heading spanning days ("WEDNESDAY, DECEMBER 9 AND THE BALANCE
    OF THE WEEK") names none, so its bills stay known by their week.
  Senate: the Senate Democrats' "Schedule for <day>" posts
    (democrats.senate.gov/floor), published the evening before: "The Senate
    stands adjourned until 3:00pm on Monday, December 7, 2026", then the
    business it takes up.
  Senate, a second source: the Senate Press Gallery's live floor log
    (dailypress.senate.gov, nonpartisan Senate staff), whose unanimous-consent
    agreements set business for a day ("... vote on the adoption of the
    resolution at 5:30 p.m. on Monday, December 7th"). Only "on <day>": "no
    earlier than <day>" names no day. And senate.gov's floor schedule XML,
    the Senate's own next convening time, for the Senate items' meets_at.

Each writes data/upcoming_floor_days/<source>.json in the floor programs'
item shape (floor_program.py), so the server reads them all alike:

    {"source": "https://...", "fetched": "2026-12-06T12:00:00Z",
     "items": [{"bill_id": "hr8225-119", "chamber": "house",
                "scheduled_for": "2026-12-08", "meets_at": "2026-12-08T14:00:00-05:00",
                "consideration": "suspension", "description": "H.R. 8225 - ..."}]}

A source that can't be read leaves its last file in place (the server drops
days already past).

Usage: floor_days.py DATA_DIR
"""

import datetime
import html
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from floor_program import EASTERN_OFFSETS, MONTHS, bill_ids, congress_for, sentence_with  # noqa: E402

LEADER_URL = "https://www.majorityleader.gov/schedule/weekly-schedule.htm"
SENATE_FEED_URL = "https://www.democrats.senate.gov/floor/feed"
PRESS_URL = "https://www.dailypress.senate.gov/"
CONVENE_URL = "https://www.senate.gov/legislative/schedule/floor_schedule.xml"
USER_AGENT = "Mozilla/5.0 (compatible; floor-days/1.0)"

WEEKDAYS = "MONDAY|TUESDAY|WEDNESDAY|THURSDAY|FRIDAY|SATURDAY|SUNDAY"


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")


def plain_lines(page):
    """A page's text, one block element a line."""
    text = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S | re.I)
    text = re.sub(r"<(br|p|div|h\d|li|tr)\b[^>]*>", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
    return [re.sub(r"\s+", " ", line).strip() for line in text.split("\n") if line.strip()]


def eastern_iso(day, hour, minute):
    march = datetime.date(day.year, 3, 8 + (6 - datetime.date(day.year, 3, 8).weekday()) % 7)
    november = datetime.date(day.year, 11, 1 + (6 - datetime.date(day.year, 11, 1).weekday()) % 7)
    offset = EASTERN_OFFSETS["EDT" if march <= day < november else "EST"]
    return f"{day.isoformat()}T{hour:02d}:{minute:02d}:00{offset}"


def clock(text):
    """"2:00 p.m.", "3:00pm", "noon", "10 a.m." -> (hour, minute)."""
    if re.fullmatch(r"noon", text.strip(), re.I):
        return 12, 0
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s?m\.?", text.strip(), re.I)
    if not m:
        return None
    return int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0), int(m.group(2) or 0)


def nearest_day(month, day, today):
    """A month and day without a year: the nearest such date to today."""
    candidates = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            candidates.append(datetime.date(year, month, day))
        except ValueError:
            pass
    return min(candidates, key=lambda date: abs((date - today).days)) if candidates else None


def parse_leader(lines, today):
    """The Leader's weekly schedule: the first week's single-day sections."""
    items, day, meets_at, consideration, in_week = [], None, None, "unknown", False
    for line in lines:
        if line.upper().startswith("WEEK OF"):
            if in_week:
                break  # the page also keeps older weeks below the current one
            in_week = True
            continue
        if not in_week:
            continue
        heading = re.fullmatch(rf"({WEEKDAYS}),\s+([A-Z]+)\s+(\d{{1,2}})(.*)", line.upper())
        if heading:
            month = MONTHS.get(heading.group(2).lower())
            # "... AND THE BALANCE OF THE WEEK": not one day.
            single = month and not heading.group(4).strip()
            day = nearest_day(month, int(heading.group(3)), today) if single else None
            meets_at, consideration = None, "unknown"
            continue
        if day is None:
            continue
        if line.startswith("On ") and "House will meet" in line:
            m = re.search(r"([\w:. ]+?)\s+for legislative business", line) or re.search(r"meet at ([\w:. ]+?)(?:\s+for|\.|,)", line)
            parts = m and clock(m.group(1).split(" and ")[-1].replace("at ", "").strip())
            meets_at = eastern_iso(day, *parts) if parts else None
            continue
        lowered = line.lower()
        if lowered.startswith("legislation considered under suspension"):
            consideration = "suspension"
            continue
        if lowered.startswith("legislation considered pursuant to a rule"):
            consideration = "rule"
            continue
        if lowered.startswith("legislation that may be considered"):
            consideration = "unknown"
            continue
        # A bill's line opens with its citation: "H.R. 8225 - To designate ..."
        lead = re.match(r"((?:Senate Amendments? to )?[HS]\.[^–\-]{0,24}?\d{1,5})\s*[–\-]", line)
        if not lead:
            continue
        for bill in bill_ids(lead.group(1), congress_for(day)):
            items.append({"bill_id": bill, "chamber": "house", "scheduled_for": day.isoformat(),
                          "meets_at": meets_at, "consideration": consideration,
                          "description": line[:300]})
    return items


def parse_senate_schedule(lines):
    """A "Schedule for <day>" post: when the Senate convenes and what it takes up."""
    text = " ".join(lines)
    m = re.search(r"stands adjourned until ([\w: .]+?) on \w+day, (\w+) (\d{1,2}), (\d{4})", text)
    if not m:
        return []
    month = MONTHS.get(m.group(2).lower())
    if not month:
        return []
    day = datetime.date(int(m.group(4)), month, int(m.group(3)))
    parts = clock(m.group(1))
    meets_at = eastern_iso(day, *parts) if parts else None
    # The business: from the adjournment line to the post's end (its footer
    # starts at "Print").
    business = text[m.end():].split(" Print ")[0]
    return [{"bill_id": bill, "chamber": "senate", "scheduled_for": day.isoformat(),
             "meets_at": meets_at, "consideration": "program",
             "description": sentence_with(business, bill)}
            for bill in bill_ids(business, congress_for(day))]


def parse_press_log(lines, today):
    """The Press Gallery's log: bills a unanimous-consent agreement sets "on <day>"."""
    items, seen = [], set()
    for line in lines:
        for clause in re.split(r",? and that |; ", line):
            m = re.search(r"\bon (?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), (\w+) (\d{1,2})(?:st|nd|rd|th)?\b", clause)
            if not m or re.search(r"(no earlier|not before|not earlier) than", clause, re.I):
                continue
            month = MONTHS.get(m.group(1).lower())
            day = month and nearest_day(month, int(m.group(2)), today)
            if not day or day < today:
                continue
            for bill in bill_ids(clause, congress_for(day)):
                if bill in seen:
                    continue
                seen.add(bill)
                items.append({"bill_id": bill, "chamber": "senate", "scheduled_for": day.isoformat(),
                              "meets_at": None, "consideration": "program",
                              "description": re.sub(r"^\d{1,2}:\d{2} [ap]\.m\. ", "", clause.strip())[:300]})
    return items


def next_convenings(xml, now):
    """senate.gov's floor schedule: each next convening still ahead, by day."""
    convenings = {}
    for stamp in re.findall(r"<NextConveneDate>([^<]+)</NextConveneDate>", xml):
        try:
            at = datetime.datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if at >= now:
            convenings[at.date().isoformat()] = stamp
    return convenings


def senate_schedule_links(feed_page, today):
    """Schedule posts for today or later, from the floor feed's links."""
    links = {}
    for url in re.findall(r'href="(https://www\.democrats\.senate\.gov/\d{4}/\d{2}/\d{2}/schedule-for-[a-z]+-([a-z]+)-(\d{1,2})-(\d{4}))"', feed_page):
        address, month, day, year = url
        number = MONTHS.get(month)
        if number and datetime.date(int(year), number, int(day)) >= today:
            links[address] = True
    return sorted(links)


def write(data_dir, name, source, items):
    out_dir = os.path.join(data_dir, "upcoming_floor_days")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{name}.json")
    fetched = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(path + ".tmp", "w") as out:
        json.dump({"source": source, "fetched": fetched, "items": items}, out, indent=2, sort_keys=True)
    os.replace(path + ".tmp", path)
    print(f"{name}: {len(items)} bills named for a day -> {path}")


def eastern_today():
    # Eastern standard time is close enough to pick the day.
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5)).date()


def run(data_dir):
    today = eastern_today()
    failed = False
    try:
        write(data_dir, "house-leader", LEADER_URL, parse_leader(plain_lines(fetch(LEADER_URL)), today))
    except Exception as error:  # keep the last file
        print(f"::warning::House Leader schedule unavailable: {error}", file=sys.stderr)
        failed = True
    try:
        convenings = next_convenings(fetch(CONVENE_URL), datetime.datetime.now(datetime.timezone.utc))
    except Exception as error:
        print(f"::warning::Senate convening times unavailable: {error}", file=sys.stderr)
        convenings = {}

    def convening(items):
        # The Senate's own convening time for the day, where a post didn't say.
        for item in items:
            item["meets_at"] = item["meets_at"] or convenings.get(item["scheduled_for"])
        return items

    try:
        items = []
        for url in senate_schedule_links(fetch(SENATE_FEED_URL), today)[:3]:
            items += parse_senate_schedule(plain_lines(fetch(url)))
        write(data_dir, "senate-schedule", SENATE_FEED_URL, convening(items))
    except Exception as error:
        print(f"::warning::Senate schedule unavailable: {error}", file=sys.stderr)
        failed = True
    try:
        write(data_dir, "senate-press", PRESS_URL, convening(parse_press_log(plain_lines(fetch(PRESS_URL)), today)))
    except Exception as error:
        print(f"::warning::Senate Press Gallery log unavailable: {error}", file=sys.stderr)
        failed = True
    return not failed


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    run(sys.argv[1])
