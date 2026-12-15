"""對照事後上櫃申請 CSV 與終止事件，保留身分待核界線。"""
from collections import Counter
import csv
from datetime import datetime
import gzip
import hashlib
import io
import json
import re

from scripts.research.audit_termination_price_identity import FOLDER, MANIFEST_SHA
from scripts.research.capture_tpex_listing_history import OUT

RECEIPT_SHA = '14109afe7cc17c8cab22d09426a2843f29be278f7ce0f82fd211b72ef8f90dcf'


def listing_rows(raw):
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''))
    required = {'股票代號', '公司名稱', '股票上櫃買賣日期'}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise ValueError('missing listing fields')
    rows, skipped = [], Counter()
    for item in reader:
        code, name, value = item['股票代號'].strip(), item['公司名稱'].strip(), item['股票上櫃買賣日期'].strip()
        if not re.fullmatch(r'\d{4}', code):
            skipped['non_four_digit'] += 1
            continue
        if not value:
            skipped['no_listing_date'] += 1
            continue
        if not re.fullmatch(r'\d{8}', value):
            raise ValueError('invalid listing date')
        stamp = datetime.strptime(value, '%Y%m%d').date().isoformat()
        rows.append({'code': code, 'name': name, 'listing_date': stamp})
    return rows, dict(skipped)


def main():
    receipt_raw = (OUT / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(receipt_raw)
    raw = (OUT / 'source.csv').read_bytes()
    if len(raw) != receipt['bytes'] or hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('listing source hash mismatch')
    manifest_raw = (FOLDER / 'manifest.json').read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != MANIFEST_SHA:
        raise ValueError('termination manifest hash mismatch')
    manifest = json.loads(manifest_raw)
    name = 'issuer_termination_events_2014_2026.csv.gz'
    events_raw = (FOLDER / name).read_bytes()
    if hashlib.sha256(events_raw).hexdigest() != manifest['artifacts'][name]['sha256']:
        raise ValueError('termination hash mismatch')
    events = list(csv.DictReader(io.StringIO(gzip.decompress(events_raw).decode('utf8'), newline='')))
    if len(events) != manifest['artifacts'][name]['row_count']:
        raise ValueError('termination count mismatch')
    listings, skipped = listing_rows(raw)
    by_code = {}
    for row in listings:
        by_code.setdefault(row['code'], []).append(row)
    counts, matches = Counter(), []
    for event in events:
        if event['market'] != 'TPEx' or not re.fullmatch(r'\d{4}', event['code']):
            continue
        eligible = [row for row in by_code.get(event['code'], []) if row['listing_date'] < event['termination_date']]
        status = 'no_prior_listing' if not eligible else 'one_prior_listing' if len(eligible) == 1 else 'ambiguous_prior_listings'
        counts[status] += 1
        if len(eligible) == 1:
            matches.append({'code': event['code'], 'listing_name': eligible[0]['name'],
                            'listing_date': eligible[0]['listing_date'], 'termination_name': event['company_name'],
                            'termination_date': event['termination_date']})
    print(json.dumps({'listing_rows': len(listings), 'skipped': skipped, 'termination_counts': dict(counts),
                      'matches': matches, 'source_sha256': receipt['sha256'], 'observed_at_utc': receipt['observed_at_utc'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['同代號時間相符只是候選，未證明同 issuer、證券類型或完整 episode',
                                      '事後下載的申請清單未證明歷史完整或當時版本，掛牌不代表可交易']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
