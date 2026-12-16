"""2022 每日行情母體與事後流動性候選；保留未知身分與缺列。"""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3

from scripts.research.build_daily_top300_price_diff import candidate
from scripts.research.build_universe_top300_diff import TOP, TOP_SHA, extract_top300, process_io
from scripts.research.map_historical_chip_lags import CALENDAR, CALENDAR_SHA, calendar_days
from scripts.research.probe_join_v27_coverage import NEW

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/universe_daily_candidate_2022_v1.json.gz'
DIFF = ROOT / 'output/tasks/p0-ml-research-20261215/historical_universe_diff_v3.json'
DIFF_SHA = '466fde400abae4d06df111fb8dd8383767b7b30286c4d961e649d132de5e9299'


def amount(raw):
    if raw is None:
        return None
    try:
        value = Decimal(str(raw).replace(',', '').strip())
        return value if value.is_finite() and value > 0 else None
    except (InvalidOperation, ValueError):
        return None


def make_day(day, history, today, old_symbols, snapshot):
    """T 日名單以 T-1 起連續 20 個所供市場日的成交金額計候選排序。"""
    if len(history) != 20 or len(set(old_symbols)) != len(old_symbols):
        raise ValueError('invalid rolling history or old universe')
    all_symbols = set(today) | set(old_symbols)
    entries = []
    for symbol in sorted(all_symbols):
        values = [day_values.get(symbol) for day_values in history]
        valid = candidate(symbol) and today.get(symbol) is not None and all(value is not None for value in values)
        entries.append({'symbol': symbol, 'price_row_present': symbol in today,
                        'old_top300': symbol in old_symbols, 'four_digit_candidate': candidate(symbol),
                        'prior_amount_days_present': sum(value is not None for value in values),
                        'prior_20_amount_sum': str(sum(values, Decimal(0))) if valid else None,
                        'liquidity_rank_candidate': None,
                        'snapshot_2026_category': snapshot.get(symbol, 'not_in_fixed_inventory'),
                        'historical_identity': 'unknown'})
    ranked = sorted((item for item in entries if item['prior_20_amount_sum'] is not None),
                    key=lambda item: (-Decimal(item['prior_20_amount_sum']), item['symbol']))
    for rank, item in enumerate(ranked, 1):
        item['liquidity_rank_candidate'] = rank
    counts = Counter()
    for item in entries:
        counts['denominator_rows'] += 1
        counts['observed_price_rows'] += item['price_row_present']
        counts['old_top300'] += item['old_top300']
        counts['old_without_price_row'] += item['old_top300'] and not item['price_row_present']
        counts['eligible_liquidity_candidate'] += item['liquidity_rank_candidate'] is not None
        counts['rank_top300_candidate'] += item['liquidity_rank_candidate'] is not None and item['liquidity_rank_candidate'] <= 300
        counts['old_and_new_top300'] += item['old_top300'] and item['liquidity_rank_candidate'] is not None and item['liquidity_rank_candidate'] <= 300
    return {'day': day, 'counts': dict(counts), 'rows': entries}


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    before_io = process_io()
    if digest(TOP) != TOP_SHA or digest(DIFF) != DIFF_SHA:
        raise ValueError('fixed input hash mismatch')
    with gzip.open(TOP, 'rt', encoding='utf8') as stream:
        old = extract_top300(stream)
    raw = json.loads(DIFF.read_bytes())
    snapshot = {row['symbol']: row['snapshot_classification'] for row in raw['rows']}
    if len(snapshot) != len(raw['rows']):
        raise ValueError('duplicate snapshot code')
    calendar = calendar_days(CALENDAR.read_bytes())
    dates = [day for day in calendar if '2022-01-01' <= day <= '2022-12-31']
    if not dates or any(day not in old for day in dates):
        raise ValueError('old universe missing a decision day')
    start = calendar.index(dates[0])
    if start < 20:
        raise ValueError('insufficient calendar')
    source_days = calendar[start-20:calendar.index(dates[-1])+1]
    requested = set(source_days)
    before = NEW.stat()
    prices = {day: {} for day in source_days}
    with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for raw_day, symbol, value in db.execute('SELECT "日期", "證券代號", "成交金額" FROM daily_prices WHERE "日期" BETWEEN ? AND ?',
                                                  (source_days[0].replace('-', ''), source_days[-1].replace('-', ''))):
            text = str(raw_day)
            if len(text) != 8:
                raise ValueError('invalid database date')
            day = text[:4] + '-' + text[4:6] + '-' + text[6:]
            if day not in requested:
                continue
            symbol = str(symbol)
            if not symbol or symbol in prices[day]:
                raise ValueError('missing or duplicate stock code')
            prices[day][symbol] = amount(value)
    after = NEW.stat()
    if any(not prices[day] for day in source_days):
        raise ValueError('source day missing')
    meta = {'schema': 'baldr.p0.universe-daily-candidate.v1', 'first': dates[0], 'last': dates[-1],
            'observed_at': datetime.now(timezone.utc).isoformat(), 'calendar_sha256': CALENDAR_SHA,
            'old_top300_sha256': TOP_SHA, 'identity_snapshot_sha256': DIFF_SHA,
            'database_size_before': before.st_size, 'database_size_after': after.st_size,
            'database_mtime_ns_before': before.st_mtime_ns, 'database_mtime_ns_after': after.st_mtime_ns,
            'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
            'promotion_eligible': False,
            'limitations': ['current database is retrospective and not version-pinned',
                'historical identity and ordinary-share status are unknown',
                '2026 snapshot category is not historical eligibility',
                'price-row universe does not include unknown securities without price rows',
                'source calendar and turnover units not independently verified']}
    totals = Counter()
    with OUT.open('xb') as raw_file, gzip.GzipFile(fileobj=raw_file, mode='wb', mtime=0) as compressed, \
            io.TextIOWrapper(compressed, encoding='utf8', newline='') as output:
        output.write('{"metadata":' + json.dumps(meta, sort_keys=True, separators=(',', ':')) + ',"days":[')
        for index, day in enumerate(dates):
            position = calendar.index(day)
            prior = calendar[position-20:position]
            result = make_day(day, [prices[d] for d in prior], prices[day], old[day], snapshot)
            totals.update(result['counts'])
            output.write((',' if index else '') + json.dumps(result, sort_keys=True, separators=(',', ':')))
        output.write(']}')
    size = OUT.stat().st_size
    sha = digest(OUT)
    after_io = process_io()
    print(json.dumps({'days': len(dates), 'totals': totals, 'sha256': sha, 'bytes': size,
                      'process_logical_read_bytes': after_io[0]-before_io[0],
                      'process_logical_write_bytes': after_io[1]-before_io[1],
                      'formal_pit': False, 'training_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
