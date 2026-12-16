"""在唯讀行情快照中按同日核對舊 Top-300 與行情候選。"""
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import sqlite3

from scripts.research.build_universe_top300_diff import TOP, TOP_SHA, extract_top300, process_io
from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.probe_join_v27_coverage import NEW

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
PREVIOUS = BASE / 'coverage_before_after_v1.json'
PREVIOUS_SHA = '7b362e80a9f9a089c48456c8e644e3a2cb70e1f8c2d4d27d323b840edad387f2'


def candidate(symbol):
    return len(symbol) == 4 and symbol.isascii() and symbol.isdigit() and symbol[0] != '0'


def compare(daily, price_rows, previous):
    """逐日同一行情快照比對，記錄舊池缺行情及不符候選格式者。"""
    maps = {}
    for day, symbols in daily.items():
        if len(day) != 10 or not isinstance(symbols, list) or len(symbols) != len(set(symbols)):
            raise ValueError('invalid old universe')
        maps[day.replace('-', '')] = {'old': set(symbols), 'old_found': set(), 'price_count': 0}
    for day, symbol in price_rows:
        bucket = maps.get(str(day))
        if bucket is None:
            continue
        if candidate(symbol):
            bucket['price_count'] += 1
        if symbol in bucket['old']:
            bucket['old_found'].add(symbol)
    result = []
    for day, data in sorted(maps.items()):
        eligible_old = {s for s in data['old'] if candidate(s)}
        overlap = eligible_old & data['old_found']
        if len(overlap) > data['price_count']:
            raise ValueError('overlap exceeds denominator')
        prior = previous.get(day)
        result.append({'day': day, 'price_candidates': data['price_count'],
                       'old_top300_candidates': len(data['old']),
                       'old_top300_matching_price_candidates': len(overlap),
                       'price_candidates_outside_old': data['price_count'] - len(overlap),
                       'old_nonstandard_codes': sorted(data['old'] - eligible_old),
                       'old_missing_current_price': sorted(data['old'] - data['old_found']),
                       'previous_price_candidates': prior,
                       'previous_denominator_matches': None if prior is None else prior == data['price_count']})
    return result


def main():
    started = datetime.now(timezone.utc)
    io_start = process_io()
    h = hashlib.sha256()
    with TOP.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    if h.hexdigest() != TOP_SHA:
        raise ValueError('top300 package hash mismatch')
    raw = PREVIOUS.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PREVIOUS_SHA:
        raise ValueError('previous coverage hash mismatch')
    previous = {r['day']: r['price_candidates'] for r in json.loads(raw)['days']}
    with gzip.open(TOP, 'rt', encoding='utf8') as stream:
        daily = extract_top300(stream)
    if len(daily) != 2160:
        raise ValueError('unexpected top300 calendar')
    stat_before = NEW.stat()
    with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        query = '''SELECT "日期", "證券代號" FROM daily_prices INDEXED BY sqlite_autoindex_daily_prices_1
                   WHERE "日期" BETWEEN ? AND ?'''
        rows = compare(daily, db.execute(query, (min(daily).replace('-', ''), max(daily).replace('-', ''))), previous)
    stat_after = NEW.stat()
    if any(r['price_candidates'] == 0 for r in rows):
        raise ValueError('missing full market price day')
    counts = Counter()
    for row in rows:
        for field in ('price_candidates', 'old_top300_candidates', 'old_top300_matching_price_candidates',
                      'price_candidates_outside_old'):
            counts[field] += row[field]
        counts['days_with_old_missing_price'] += bool(row['old_missing_current_price'])
        counts['old_missing_current_price_slots'] += len(row['old_missing_current_price'])
        counts['days_previous_denominator_mismatch'] += row['previous_denominator_matches'] is False
        counts['days_previous_denominator_missing'] += row['previous_denominator_matches'] is None
    result = {'schema': 'baldr.p0.daily-top300-price-diff.v1', 'rows': rows, 'counts': dict(counts),
              'old_top300_sha256': TOP_SHA, 'previous_coverage_sha256': PREVIOUS_SHA,
              'query_started_at_utc': started.isoformat(), 'query_finished_at_utc': datetime.now(timezone.utc).isoformat(),
              'database_metadata': {'size_before': stat_before.st_size, 'size_after': stat_after.st_size,
                                    'mtime_ns_before': stat_before.st_mtime_ns, 'mtime_ns_after': stat_after.st_mtime_ns},
              'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'limitations': ['one current read-only price snapshot, not historical version evidence',
                              'price rows are not a verified ordinary-share or tradable universe',
                              'nonstandard old codes excluded from four-digit candidate overlap',
                              'previous counts are a separate snapshot; matching totals do not prove identical constituents',
                              'no model fitting or claim of incremental eligible training samples']}
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'daily_top300_price_diff_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    io_end = process_io()
    print(json.dumps({'days': len(rows), 'counts': dict(counts), 'sha256': hashlib.sha256(payload).hexdigest(),
                      'bytes': len(payload), 'process_logical_read_bytes': io_end[0] - io_start[0],
                      'process_logical_write_bytes': io_end[1] - io_start[1], 'formal_pit': False}))


if __name__ == '__main__':
    main()
