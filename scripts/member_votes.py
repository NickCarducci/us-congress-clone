"""Each member's roll-call votes across every Congress they served in.

The server used to rescan the current Congress's raw roll calls on every
request, so a member who had left showed no votes at all and their agreement
was never indexed. This reduces the scraper's roll calls to:

  member-votes/congress/<N>.json   one per Congress: its roll calls and who
                                   voted how (past Congresses never change,
                                   so their raw files can then be dropped)
  member-votes/members/<ID>.json   one per member: every vote across all
                                   compacted Congresses, newest first, in the
                                   record shape the server's indexer returns,
                                   and their party in each Congress
  member-votes/party-medians/<N>.json
                                   per roll call, each party's yea and nay
                                   counts and majority, by party in that Congress

    python3 member_votes.py compact <scraper-root> <congress>
    python3 member_votes.py members <scraper-root> --legislators <yaml>...
"""
import argparse
import json
import pathlib
import re

BIOGUIDE = re.compile(r"^[A-Z]\d{6}$")


def _text(value):
    return str(value) if value not in (None, "") else None


def rollcall(data):
    """A roll call's record (no member position), as the server's
    parseVoteFile builds it from the scraper's data.json."""
    chamber = _text(data.get("chamber") or (data.get("vote_id") or "")[:1])
    chamber = chamber.lower() if chamber else None
    congress = data.get("congress")
    session = data.get("session")
    number = data.get("number")
    congress = int(congress) if congress else None
    session = int(session) if str(session or "").isdigit() else None
    number = int(number) if str(number or "").isdigit() else None
    bill = data.get("bill") or {}
    bill_type, bill_number, bill_title = _text(bill.get("type")), _text(bill.get("number")), _text(bill.get("title"))
    return {
        "congress": congress,
        "session": session,
        "rollNumber": number,
        "chamber": chamber,
        "date": data.get("date") or data.get("updated_at"),
        "question": data.get("question"),
        "description": data.get("description") or data.get("vote_desc"),
        "result": data.get("result") or data.get("result_text"),
        "bill": {"type": bill_type, "number": bill_number, "title": bill_title}
        if bill_type or bill_number or bill_title else None,
        "category": _text(data.get("category")),
        "voteType": _text(data.get("type")),
        "subject": _text(data.get("subject")),
        "rollCallKey": "-".join(str(part) if part is not None else ""
                                for part in (chamber or "x", congress, session, number)),
    }


def voters(data, lis_to_bioguide):
    """(bioguide, position) for each member on the roll call. Senate voters
    carry LIS IDs, resolved through the lookup."""
    for position, members in (data.get("votes") or {}).items():
        if not isinstance(members, list):
            continue
        for member in members:
            if not isinstance(member, dict):
                continue
            raw = str(member.get("id") or member.get("bioguide_id") or "").upper()
            bioguide = raw if BIOGUIDE.match(raw) else lis_to_bioguide.get(raw)
            if bioguide:
                yield bioguide.upper(), position


def compact(root, congress):
    root = pathlib.Path(root)
    lookup_path = root / "legislators-lis-to-bioguide.json"
    lis_to_bioguide = json.loads(lookup_path.read_text()) if lookup_path.exists() else {}
    rollcalls, positions = [], {}
    for path in sorted((root / "data" / str(congress) / "votes").glob("*/*/data.json")):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        index = len(rollcalls)
        rollcalls.append(rollcall(data))
        for bioguide, position in voters(data, lis_to_bioguide):
            positions.setdefault(bioguide, []).append([index, position])
    out = root / "member-votes" / "congress" / f"{congress}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"congress": int(congress), "rollcalls": rollcalls, "positions": positions},
                              separators=(",", ":")))
    return len(rollcalls), len(positions)


def party_code(name):
    """The server's party codes (analytics.js normalizePartyCode)."""
    value = str(name or "").lower()
    for part, code in (("democrat", "D"), ("republican", "R"), ("independent", "I"),
                       ("libertarian", "L"), ("green", "G"), ("no party", "N"), ("nonpartisan", "N")):
        if part in value:
            return code
    return "O" if value else None


def parties_by_congress(legislators):
    """{bioguide: {congress: party code}} from congress-legislators records:
    the party of the member's last term overlapping each Congress (which runs
    from January 3 of its first year to January 3 two years later)."""
    parties = {}
    for person in legislators:
        bioguide = (person.get("id") or {}).get("bioguide")
        if not bioguide:
            continue
        for term in person.get("terms") or []:
            code = party_code(term.get("party"))
            if not code:
                continue
            start, end = str(term["start"]), str(term["end"])
            first = (int(start[:4]) - 1789) // 2 + 1
            last = (int(end[:4]) - 1789) // 2 + 1 - (1 if end[5:] <= "01-03" else 0)
            for congress in range(first, last + 1):
                parties.setdefault(bioguide, {})[str(congress)] = code
    return parties


def position(vote):
    """A real yea or nay; absences, Present and the like count for neither."""
    value = str(vote or "").strip().lower()
    if value in ("yea", "aye", "yes"):
        return "yea"
    if value in ("nay", "no"):
        return "nay"
    return None


def _write_if_changed(path, body):
    # Unchanged files keep their mtime, so the rsync to the server skips them.
    if path.exists() and path.read_text() == body:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return True


def members(root, parties=None):
    """Each member's file (every vote, newest first, and their party in each
    Congress), and each Congress's party medians: per roll call, how many of
    each party voted yea and nay, by the party members held in that Congress."""
    root = pathlib.Path(root)
    parties = parties or {}
    votes = {}
    for path in sorted((root / "member-votes" / "congress").glob("*.json")):
        congress = json.loads(path.read_text())
        number = str(congress["congress"])
        medians = {}
        for bioguide, cast in congress["positions"].items():
            votes.setdefault(bioguide, []).extend({**congress["rollcalls"][i], "vote": vote} for i, vote in cast)
            party = parties.get(bioguide, {}).get(number)
            if not party:
                continue
            tally = medians.setdefault(party, {"members": 0, "votes": 0, "rollCalls": {}})
            tally["members"] += 1
            for i, vote in cast:
                side = position(vote)
                if not side:
                    continue
                record = tally["rollCalls"].setdefault(congress["rollcalls"][i]["rollCallKey"], {"yea": 0, "nay": 0})
                record[side] += 1
                tally["votes"] += 1
        for tally in medians.values():
            for record in tally["rollCalls"].values():
                record["majority"] = None if record["yea"] == record["nay"] else \
                    ("yea" if record["yea"] > record["nay"] else "nay")
            tally["rollCalls"] = {key: record for key, record in tally["rollCalls"].items() if record["majority"]}
            tally["rollCallCount"] = len(tally["rollCalls"])
        _write_if_changed(root / "member-votes" / "party-medians" / f"{number}.json",
                          json.dumps({"congress": int(number), "parties": medians}, separators=(",", ":")))
    written = 0
    for bioguide, cast in votes.items():
        cast.sort(key=lambda vote: (vote["date"] or "", vote["rollCallKey"]), reverse=True)
        body = json.dumps({"bioguideId": bioguide, "totalVotes": len(cast),
                           "parties": parties.get(bioguide, {}), "votes": cast}, separators=(",", ":"))
        written += _write_if_changed(root / "member-votes" / "members" / f"{bioguide}.json", body)
    return len(votes), written


def load_legislators(paths):
    import yaml
    legislators = []
    for path in paths:
        with open(path) as handle:
            legislators += yaml.safe_load(handle)
    return legislators


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("compact")
    one.add_argument("root")
    one.add_argument("congress", type=int)
    every = commands.add_parser("members")
    every.add_argument("root")
    every.add_argument("--legislators", nargs="*", default=[],
                       help="congress-legislators YAML files, for each member's party by Congress")
    args = parser.parse_args()
    if args.command == "compact":
        count, voting = compact(args.root, args.congress)
        print(f"Congress {args.congress}: {count} roll calls, {voting} members")
    else:
        count, written = members(args.root, parties_by_congress(load_legislators(args.legislators)))
        print(f"{count} members' vote histories, {written} changed")


if __name__ == "__main__":
    main()
