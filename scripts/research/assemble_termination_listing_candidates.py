"""合併上市櫃事後掛牌線索，保留所有終止事件及未知狀態。"""
from collections import Counter
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import re

from scripts.research.audit_termination_price_identity import FOLDER, MANIFEST_SHA, ROOT

PINS = {
    'TWSE': ('twse-listing-history-audit-v1', 'f4f836e0fe6439c44e9a62e590ba46ed63825e1b4d1667a04aa227c0ad08f8a5'),
    'TPEx': ('tpex-listing-history-audit-v1', 'de9250df17785e4e5be8dfdc20f322696c9e32bfbb970a0f8702100bc99dff56'),
}


def assemble(events, audits):
    by_key = {}
    for market, audit in audits.items():
        for item in audit['matches']:
            key = (market, item['code'], item['termination_date'])
            if key in by_key or item['listing_date'] >= item['termination_date']:
                raise ValueError('duplicate or invalid listing candidate')
            by_key[key] = item
    result, seen = [], set()
    for event in events:
        if event['market'] not in audits or not re.fullmatch(r'\d{4}', event['code']):
            continue
        key = (event['market'], event['code'], event['termination_date'])
        if key in seen:
            raise ValueError('duplicate termination event')
        seen.add(key)
        listing = by_key.get(key)
        if listing and listing['termination_name'] != event['company_name']:
            raise ValueError('termination source mismatch')
        result.append({'market': event['market'], 'code': event['code'],
                       'termination_date': event['termination_date'],
                       'listing_date_candidate': listing['listing_date'] if listing else None,
                       'listing_name': listing['listing_name'] if listing else None,
                       'termination_name': event['company_name'],
                       'status': 'identity_unverified' if listing else 'listing_date_unknown',
                       'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False})
    if set(by_key) - seen:
        raise ValueError('listing candidate lacks matching termination')
    return result


def main():
    manifest_raw = (FOLDER / 'manifest.json').read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != MANIFEST_SHA:
        raise ValueError('termination manifest hash mismatch')
    manifest = json.loads(manifest_raw)
    filename = 'issuer_termination_events_2014_2026.csv.gz'
    raw = (FOLDER / filename).read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest['artifacts'][filename]['sha256']:
        raise ValueError('termination source hash mismatch')
    events = list(csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf8'), newline='')))
    if len(events) != manifest['artifacts'][filename]['row_count']:
        raise ValueError('termination count mismatch')
    audits = {}
    for market, (folder, pin) in PINS.items():
        path = ROOT / 'output/tasks/p0-ml-research-20261215/evidence' / folder / 'audit.log'
        blob = path.read_bytes()
        if hashlib.sha256(blob).hexdigest() != pin:
            raise ValueError('listing audit hash mismatch')
        audits[market] = json.loads(blob)
    rows = assemble(events, audits)
    counts = Counter(row['market'] + ':' + row['status'] for row in rows)
    print(json.dumps({'counts': dict(counts), 'rows': rows,
                      'listing_observed_at_utc': {market: doc['observed_at_utc'] for market, doc in audits.items()},
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['同代號不證明發行人、普通股、連續 episode 或可交易性',
                                      '掛牌清單及事件均為事後版本，不能回填歷史 PIT',
                                      '只列既有終止事件，不是完整歷史母體或訓練資料']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
