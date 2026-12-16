"""同次讀取逐股接合法人、信用與官方候選，輸出不可晉級的覆蓋摘要。"""
from collections import Counter, defaultdict
from datetime import date, datetime
import json
import sqlite3

from scripts.research.build_universe_top300_diff import process_io
from scripts.research.chip_join_view import joined_rows
from scripts.research.colab_shards import sessions
from scripts.research.map_credit_lag_candidates import map_rows
from scripts.research.probe_join_v27_coverage import NEW, OLD
from scripts.research.read_credit_gap_series import full_gap_candidates

FLOW = ('foreign_investor_net', 'investment_trust_net', 'dealer_net')
CREDIT = ('margin_balance', 'short_balance')


def summarize(rows, credit_rows):
    credit = {}
    for row in credit_rows:
        key = (row['date'], row['symbol'])
        if key in credit:
            raise ValueError('duplicate credit identity')
        credit[key] = row
    days = defaultdict(Counter)
    for row in rows:
        count = days[row['decision_day']]
        count['price_candidates'] += 1
        for lag in ('1', '2'):
            item = row[lag]
            source = credit.get((item['source_day'], row['symbol']))
            states = [source['fields'][f]['status'] if source else 'missing' for f in CREDIT]
            flow_ok = all(item[name] in ('single_source', 'equal') for name in FLOW)
            before = flow_ok and all(state in ('single_source', 'equal') for state in states)
            # 未對帳或部分來源不可與官方報表拼接；僅雙欄皆缺才加入。
            added = (flow_ok and all(state == 'missing' for state in states)
                     and all(item[field] == 'equal_raw_proxy' for field in ('margin', 'short')))
            count[f'lag{lag}:database_candidate'] += before
            count[f'lag{lag}:official_disjoint_candidate_added'] += added
            count[f'lag{lag}:combined_candidate'] += before or added
            count[f'lag{lag}:remaining'] += not (before or added)
            count[f'lag{lag}:partial_or_conflicting_database'] += any(
                state not in ('single_source', 'equal', 'missing') for state in states
            ) or (states.count('missing') == 1)
    return {day: dict(values) for day, values in sorted(days.items())}


def main():
    before = process_io()
    calendar = list(sessions(date(2026, 11, 18), date(2026, 12, 14)))
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    reports = [row for venue in ('twse', 'tpex') for row in full_gap_candidates(venue, cutoff)]
    prices = defaultdict(set)
    with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db, sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old:
        for connection in (old, db):
            connection.execute('PRAGMA query_only=ON')
            connection.execute('PRAGMA temp_store=MEMORY')
            connection.execute('BEGIN')
        for day, symbol in db.execute('SELECT "日期", "證券代號" FROM daily_prices WHERE "日期" BETWEEN ? AND ?',
                                      ('20261118', '20261214')):
            day, symbol = str(day), str(symbol)
            if len(day) == 8 and len(symbol) == 4 and symbol.isascii() and symbol.isdigit() and not symbol.startswith('0'):
                prices[day[:4] + '-' + day[4:6] + '-' + day[6:]].add(symbol)
        flows = list(joined_rows(old, db, table='institutional_flows', first=calendar[0], last=calendar[-1], order='symbol'))
        credits = list(joined_rows(old, db, table='credit_transactions', first=calendar[0], last=calendar[-1], order='symbol'))
        days = summarize(map_rows(calendar, prices, reports, flows), credits)
    after = process_io()
    print(json.dumps({'days': days, 'calendar': calendar, 'candidate_only': True, 'formal_pit': False,
        'promotion_eligible': False, 'process_logical_read_bytes': after[0]-before[0],
        'process_logical_write_bytes': after[1]-before[1],
        'limitations': ['each database read transaction is separate, not a cross-database atomic snapshot',
            'official reports retrospectively obtained and fixed cutoff is not historical availability',
            'stock identity, ordinary-share status, units and actual session calendar unverified',
            'database and official candidates use different evidentiary quality; no formal PIT or training authorization']}, sort_keys=True))


if __name__ == '__main__':
    main()
