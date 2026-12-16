"""唯讀按共同交易日曆映射歷史籌碼，保留來源與不合格狀態。"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
from decimal import Decimal
import gzip
import hashlib
import io
import json
import sqlite3

from scripts.research.chip_join_view import joined_rows
from scripts.research.colab_shards import sessions
from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA
from scripts.research.probe_join_v27_coverage import NEW, OLD
from scripts.research.benchmark_chip_stream_order import io_counts

FIELDS = {'institutional_flows': ('foreign_investor_net', 'investment_trust_net', 'dealer_net'),
          'credit_transactions': ('margin_balance', 'short_balance')}


def calendar_days(raw):
    if hashlib.sha256(raw).hexdigest() != CALENDAR_SHA:
        raise ValueError('calendar hash mismatch')
    history = {row['date'] for row in csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf8')))
               if row['date'] < '2026-01-01'}
    return sorted(history | set(sessions(date(2026, 1, 1), date(2026, 12, 14))))


def candidate_2016_prefix(connection):
    """取固定兩個指數觀測，僅作事後日曆候選，不授官方 PIT。"""
    rows = connection.execute('SELECT 日期, 收盤指數 FROM market_indices WHERE 指數名稱=? AND 日期 IN (?,?)',
                              ('TAIEX', '20161229', '20161230')).fetchall()
    expected = {'20161229': Decimal('9153.09'), '20161230': Decimal('9253.50')}
    if len(rows) != 2 or len({str(day) for day, _ in rows}) != 2:
        raise ValueError('missing or duplicate 2016 TAIEX observations')
    if any(str(day) not in expected or Decimal(str(close)) != expected[str(day)] for day, close in rows):
        raise ValueError('2016 TAIEX observation mismatch')
    return ['2016-12-29', '2016-12-30']


def map_day(decision, source_days, symbols, by_table):
    if len(source_days) != 2 or not source_days[1] < source_days[0] < decision:
        raise ValueError('invalid source sessions')
    for symbol in sorted(symbols):
        result = {'decision_day': decision, 'symbol': symbol, 'identity': 'unverified', 'lags': {}}
        for lag, source_day in enumerate(source_days, 1):
            values = {}
            for table, fields in FIELDS.items():
                row = by_table[table].get((source_day, symbol))
                values[table] = {'fields': {field: row['fields'][field] if row else
                                             {'status': 'missing', 'value': None} for field in fields},
                                 'sources': row['sources'] if row else {}}
            result['lags'][str(lag)] = {'source_day': source_day, 'tables': values}
        yield result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--first', required=True)
    parser.add_argument('--last', required=True)
    parser.add_argument('--rows', action='store_true')
    parser.add_argument('--candidate-2016-prefix', action='store_true')
    args = parser.parse_args()
    first, last = date.fromisoformat(args.first), date.fromisoformat(args.last)
    if not date(2017, 1, 1) <= first <= last <= date(2026, 12, 14) or (last - first).days > 100:
        raise ValueError('unsupported date range or batch exceeds 100 days')
    calendar = calendar_days(CALENDAR.read_bytes())
    if args.candidate_2016_prefix:
        with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db:
            db.execute('PRAGMA query_only=ON')
            prefix = candidate_2016_prefix(db)
        if prefix[-1] >= calendar[0]:
            raise ValueError('calendar prefix overlaps')
        calendar = prefix + calendar
    insufficient_history = [day for i, day in enumerate(calendar) if args.first <= day <= args.last and i < 2]
    selected = [(i, day) for i, day in enumerate(calendar) if args.first <= day <= args.last and i >= 2]
    if not selected:
        raise ValueError('no decision sessions')
    start = calendar[selected[0][0] - 2]
    io_before = io_counts()
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
        prices = defaultdict(set)
        for raw_day, symbol in recent.execute('SELECT "日期", "證券代號" FROM daily_prices WHERE "日期" BETWEEN ? AND ?',
                                              (args.first.replace('-', ''), args.last.replace('-', ''))):
            raw_day, symbol = str(raw_day), str(symbol)
            if len(raw_day) == 8 and len(symbol) == 4 and symbol.isascii() and symbol.isdigit() and not symbol.startswith('0'):
                prices[raw_day[:4] + '-' + raw_day[4:6] + '-' + raw_day[6:]].add(symbol)
        symbols = set().union(*prices.values()) if prices else set()
        by_table = {}
        for table in FIELDS:
            by_table[table] = {(row['date'], row['symbol']): row for row in joined_rows(
                old, recent, table=table, first=start, last=selected[-1][1], order='symbol', symbols=symbols)}
    result = {}
    for index, day in selected:
        counts = Counter()
        for row in map_day(day, (calendar[index-1], calendar[index-2]), prices[day], by_table):
            if args.rows:
                print(json.dumps(row, ensure_ascii=True, sort_keys=True))
            counts['price_candidates'] += 1
            for lag, mapped in row['lags'].items():
                joint = True
                recent_joint = True
                for table, item in mapped['tables'].items():
                    for field, value in item['fields'].items():
                        counts[f'{lag}:{field}:{value["status"]}'] += 1
                        joint &= value['status'] in ('single_source', 'equal')
                        recent = item['sources'].get('recent')
                        recent_joint &= recent is not None and recent['values'][field] is not None
                counts[f'{lag}:joined_all_fields_candidate'] += joint
                counts[f'{lag}:recent_all_fields_present'] += recent_joint
        result[day] = dict(counts)
    if not args.rows:
        io_after = io_counts()
        print(json.dumps({'days': result, 'calendar_sha256': CALENDAR_SHA, 'candidate_only': True,
                          'candidate_2016_prefix': args.candidate_2016_prefix,
                          'insufficient_calendar_history': insufficient_history,
                          'process_read_bytes': io_after[0] - io_before[0],
                          'process_write_bytes': io_after[1] - io_before[1],
                          'formal_pit': False, 'limitations': ['retrospective values and identity unverified',
                          'scheduled 2026 sessions not independently proven complete',
                          'no PIT qualification or model training authorization']}, sort_keys=True))


if __name__ == '__main__':
    main()
