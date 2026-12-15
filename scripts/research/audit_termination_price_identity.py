"""比對事後終止事件與行情代號，僅辨識身分重建風險。"""
from collections import Counter
import csv
from datetime import date, datetime
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from scripts.research.audit_f22_acceleration import DB

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / 'output/historical_issuer_denominator_research/arena_issuer_identity_candidates_20261108_v3'
MANIFEST_SHA = '79408d06d4c8134d3c4f4446d3372f7c0c6b7996b5695879b8aed187e6b3526b'


def classify(first, last, termination):
    if first is None or last is None:
        return 'no_price_for_code'
    if first > last:
        raise ValueError('invalid observed range')
    if first >= termination:
        return 'only_on_or_after_termination'
    if last >= termination:
        return 'before_and_on_or_after_termination'
    return 'only_before_termination'


def roster_relation(event, matches):
    if not matches:
        return 'not_in_current_roster'
    if len(matches) != 1:
        return 'ambiguous_current_roster'
    current = matches[0]
    if not current['listing_date']:
        return 'current_listing_unknown'
    listing = date.fromisoformat(current['listing_date'][:10])
    termination = date.fromisoformat(event['termination_date'])
    if current['market'] != event['market'] and listing >= termination:
        return 'different_market_later_or_same_listing'
    if current['market'] == event['market'] and listing >= termination:
        return 'same_market_later_or_same_listing'
    return 'current_listing_predates_termination'


def main():
    manifest_raw = (FOLDER / 'manifest.json').read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != MANIFEST_SHA:
        raise ValueError('manifest hash mismatch')
    manifest = json.loads(manifest_raw)
    datasets = {}
    for name in ('current_issuer_rosters.csv.gz', 'issuer_termination_events_2014_2026.csv.gz'):
        raw = (FOLDER / name).read_bytes()
        expected = manifest['artifacts'][name]
        if hashlib.sha256(raw).hexdigest() != expected['sha256']:
            raise ValueError('source hash mismatch')
        text = gzip.decompress(raw).decode('utf8')
        rows = list(csv.DictReader(text.splitlines()))
        if len(rows) != expected['row_count']:
            raise ValueError('source count mismatch')
        datasets[name] = rows
    roster = datasets['current_issuer_rosters.csv.gz']
    events = datasets['issuer_termination_events_2014_2026.csv.gz']
    symbols = sorted({row['code'] for row in events if re.fullmatch(r'\d{4}', row['code'])})
    counts_by_code = Counter(row['code'] for row in events)
    roster_by_code = {}
    for row in roster:
        roster_by_code.setdefault(row['code'], []).append(row)
    current = set(roster_by_code)
    marks = ','.join('?' for _ in symbols)
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        rows = db.execute(f'SELECT "證券代號", MIN("日期"), MAX("日期") FROM daily_prices '
                          f'WHERE "證券代號" IN ({marks}) GROUP BY "證券代號"', symbols)
        bounds = {str(symbol): (datetime.strptime(str(first), '%Y%m%d').date(),
                                datetime.strptime(str(last), '%Y%m%d').date())
                  for symbol, first, last in rows}
    grouped, by_market, overlap, joint, review = Counter(), {}, Counter(), Counter(), []
    for row in events:
        symbol = row['code']
        if not re.fullmatch(r'\d{4}', symbol):
            grouped['non_four_digit_event'] += 1
            continue
        first, last = bounds.get(symbol, (None, None))
        status = classify(first, last, date.fromisoformat(row['termination_date']))
        grouped[status] += 1
        by_market.setdefault(row['market'], Counter())[status] += 1
        overlap['multiple_termination_events'] += int(counts_by_code[symbol] > 1)
        overlap['code_in_current_roster'] += int(symbol in current)
        relation = roster_relation(row, roster_by_code.get(symbol, []))
        joint[status + ':' + relation] += 1
        if status == 'before_and_on_or_after_termination' or relation != 'not_in_current_roster':
            matches = roster_by_code.get(symbol, [])
            review.append({'symbol': symbol, 'termination_market': row['market'],
                           'termination_date': row['termination_date'], 'termination_name': row['company_name'],
                           'price_relation': status, 'first_price_day': first.isoformat() if first else None,
                           'last_price_day': last.isoformat() if last else None, 'roster_relation': relation,
                           'current_roster': [{'market': item['market'], 'listing_date': item['listing_date'],
                                               'name': item['company_name']} for item in matches],
                           'event_source_sha256': row['source_sha256']})
    print(json.dumps({'event_rows': len(events), 'four_digit_codes': len(symbols), 'event_counts': dict(grouped),
                      'markets': {key: dict(value) for key, value in by_market.items()}, 'overlaps': dict(overlap),
                      'joint_status': dict(joint), 'review_candidates': review,
                      'manifest_sha256': MANIFEST_SHA, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['價格首末日是代號全歷史觀測，不代表同一市場或發行人 episode',
                                      '終止日當日或之後有行情僅為衝突線索，可能市場轉換或代號重用',
                                      '現行價格與事件均為事後來源；不證明普通股、上市起始、完整母體或 PIT']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
