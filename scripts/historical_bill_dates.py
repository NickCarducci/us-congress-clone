"""Fill early federal catalog dates from Congress.gov's paginated bill lists."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import time
import urllib.parse
import urllib.request

TYPES = {'hr', 's', 'hres', 'sres', 'hjres', 'sjres', 'hconres', 'sconres'}
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def fetch(congress, cache, key):
    if not key:
        raise ValueError('CONGRESS_API_KEY is required')
    folder = cache / str(congress) / datetime.date.today().strftime('%Y-%m')
    folder.mkdir(parents=True, exist_ok=True)
    offset, total, records = 0, None, []
    while total is None or offset < total:
        page = folder / f'{offset}.json'
        if page.exists():
            data = json.loads(page.read_text())
        else:
            params = urllib.parse.urlencode({'api_key': key, 'format': 'json', 'limit': 250, 'offset': offset})
            request = urllib.request.Request(f'https://api.congress.gov/v3/bill/{congress}?{params}', headers={'User-Agent': 'populist-historical-bills/1.0'})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    data = json.load(response)
            except Exception as error:
                raise RuntimeError(f'Congress.gov request failed at Congress {congress}, offset {offset}: {type(error).__name__}') from None
            if not isinstance(data.get('bills'), list) or not isinstance(data.get('pagination', {}).get('count'), int):
                raise ValueError('Congress.gov returned an invalid page')
            fields = ('congress', 'type', 'number', 'introducedDate', 'latestAction')
            data = {'bills': [{k: bill[k] for k in fields if k in bill} for bill in data['bills']],
                    'pagination': {'count': data['pagination']['count']}}
            temp = page.with_suffix('.tmp')
            temp.write_text(json.dumps(data))
            temp.replace(page)
            time.sleep(1)
        count = data['pagination']['count']
        if total is not None and count != total:
            raise ValueError('Congress.gov count changed during pagination; clear this Congress checkpoint before retrying')
        total = count
        bills = data['bills']
        if not bills and offset < total:
            raise ValueError('Congress.gov returned an incomplete page')
        records.extend(bills)
        offset += len(bills)
    return records


def apply(root, congress, records):
    changed = matched = introductions = actions = 0
    for bill in records:
        typ = str(bill.get('type', '')).lower()
        number = str(bill.get('number', ''))
        if typ not in TYPES or not number.isdigit() or bill.get('congress') != congress:
            raise ValueError('Invalid Congress.gov bill identity')
        path = root / 'data' / str(congress) / 'bills' / typ / f'{typ}{number}' / 'data.json'
        if not path.is_file():
            continue
        value = json.loads(path.read_text())
        if value.get('archive_source') != 'govinfo-mods':
            continue
        matched += 1
        original = dict(value)
        introduced = bill.get('introducedDate')
        latest = bill.get('latestAction') or {}
        action_date = latest.get('actionDate')
        if introduced and DATE.fullmatch(introduced):
            value['introduced_at'] = introduced
            introductions += 1
        if action_date and DATE.fullmatch(action_date):
            value['status_at'] = action_date
            if latest.get('text'):
                value['status'] = latest['text']
            actions += 1
        if value != original:
            temp = path.with_name(f'data.json.{os.getpid()}.tmp')
            temp.write_text(json.dumps(value, ensure_ascii=False))
            temp.replace(path)
            changed += 1
    if not matched:
        raise ValueError(f'No archived bills matched Congress {congress}')
    print(json.dumps({'congress': congress, 'matched': matched, 'introduced': introductions, 'latestAction': actions, 'changed': changed}))
    return changed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('congress', type=int, choices=range(103, 108))
    parser.add_argument('--root', type=Path, default=Path('/home/ubuntu/us-congress-data'))
    parser.add_argument('--cache', type=Path, default=Path('/home/ubuntu/us-congress-data/.congress-gov-dates'))
    args = parser.parse_args()
    apply(args.root, args.congress, fetch(args.congress, args.cache, os.environ.get('CONGRESS_API_KEY')))


if __name__ == '__main__':
    main()
