"""Each member's roll-call votes across every Congress they served in.

The server used to rescan the current Congress's raw roll calls on every
request, so a member who had left showed no votes at all and their agreement
was never indexed. This reduces the scraper's roll calls to:

  member-votes/congress/<N>.json   one per Congress: its roll calls and who
                                   voted how (past Congresses never change,
                                   so their raw files can then be dropped)
  member-votes/members/<ID>.json   one per member: their newest votes across
                                   all compacted Congresses, in the record
                                   shape the server's indexer returns

    python3 member_votes.py compact <scraper-root> <congress>
    python3 member_votes.py members <scraper-root> [--keep N]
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


def members(root, keep):
    root = pathlib.Path(root)
    votes = {}
    for path in sorted((root / "member-votes" / "congress").glob("*.json")):
        congress = json.loads(path.read_text())
        for bioguide, cast in congress["positions"].items():
            votes.setdefault(bioguide, []).extend({**congress["rollcalls"][i], "vote": position} for i, position in cast)
    out = root / "member-votes" / "members"
    out.mkdir(parents=True, exist_ok=True)
    written = 0
    for bioguide, cast in votes.items():
        cast.sort(key=lambda vote: (vote["date"] or "", vote["rollCallKey"]), reverse=True)
        body = json.dumps({"bioguideId": bioguide, "totalVotes": len(cast), "votes": cast[:keep]}, separators=(",", ":"))
        path = out / f"{bioguide}.json"
        # Unchanged files keep their mtime, so the rsync to the server skips them.
        if not path.exists() or path.read_text() != body:
            path.write_text(body)
            written += 1
    return len(votes), written


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("compact")
    one.add_argument("root")
    one.add_argument("congress", type=int)
    every = commands.add_parser("members")
    every.add_argument("root")
    every.add_argument("--keep", type=int, default=500)
    args = parser.parse_args()
    if args.command == "compact":
        count, voting = compact(args.root, args.congress)
        print(f"Congress {args.congress}: {count} roll calls, {voting} members")
    else:
        count, written = members(args.root, args.keep)
        print(f"{count} members' vote histories, {written} changed")


if __name__ == "__main__":
    main()
