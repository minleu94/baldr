"""將信用候選按市場交易日映射到決策日行情分母，僅供事後研究。"""
from collections import Counter, defaultdict
from datetime import date, datetime
import argparse
import json
import sqlite3

from scripts.research.colab_shards import sessions
from scripts.research.probe_join_v27_coverage import NEW, OLD
from scripts.research.chip_join_view import joined_rows
from scripts.research.read_credit_gap_series import full_gap_candidates


def map_rows(calendar, prices, reports, flows=()):
    """依共同日曆位移，每個決策股票日保留未知身分及欄位狀態。"""
    if calendar != sorted(set(calendar)):
        raise ValueError('invalid calendar')
    indexed = defaultdict(list)
    for row in reports:
        day = datetime.strptime(row['report_date'], '%Y%m%d').date().isoformat()
        indexed[(day, row['symbol'])].append(row)
    flow_index = {}
    for row in flows:
        key = (row['date'], row['symbol'])
        if key in flow_index:
            raise ValueError('duplicate flow identity')
        flow_index[key] = row
    for index, decision_day in enumerate(calendar):
        if index < 2:
            continue
        for symbol in sorted(prices.get(decision_day, ())):
            output = {'decision_day': decision_day, 'symbol': symbol, 'identity': 'unverified'}
            for lag in (1, 2):
                source_day = calendar[index - lag]
                candidates = indexed.get((source_day, symbol), [])
                result = {'source_day': source_day, 'venue': None}
                if len(candidates) == 1:
                    source = candidates[0]
                    result['venue'] = source['venue']
                    result['credit_source_hashes'] = source['source_hashes']
                    result['credit_observed_at'] = source['available_at']
                    for field in ('margin', 'short'):
                        result[field] = source['values'][field]['status']
                        result[field + '_raw'] = source['values'][field]['raw_value']
                else:
                    for field in ('margin', 'short'):
                        result[field] = 'missing' if not candidates else 'ambiguous_venue'
                flow = flow_index.get((source_day, symbol))
                result['flow_sources'] = flow['sources'] if flow else {}
                for field in ('foreign_investor_net', 'investment_trust_net', 'dealer_net'):
                    result[field] = flow['fields'][field]['status'] if flow else 'missing'
                output[str(lag)] = result
            yield output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--symbol', help='只輸出此代碼的逐決策日候選')
    parser.add_argument('--rows', action='store_true', help='逐列輸出所有決策日候選')
    args = parser.parse_args()
    if args.symbol and (len(args.symbol) != 4 or not args.symbol.isascii() or not args.symbol.isdigit()):
        parser.error('symbol must contain four ASCII digits')
    calendar = list(sessions(date(2026, 11, 18), date(2026, 12, 14)))
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    reports = [row for venue in ('twse', 'tpex') for row in full_gap_candidates(venue, cutoff)]
    prices = defaultdict(set)
    with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db, sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old:
        db.execute('PRAGMA query_only=ON')
        old.execute('PRAGMA query_only=ON')
        for connection in (old, db):
            connection.execute('PRAGMA temp_store=MEMORY')
        for day, symbol in db.execute('SELECT "日期", "證券代號" FROM daily_prices WHERE "日期" BETWEEN ? AND ?',
                                      ('20261118', '20261214')):
            day = str(day)
            symbol = str(symbol)
            if len(day) == 8 and len(symbol) == 4 and symbol.isdigit() and not symbol.startswith('0'):
                prices[f'{day[:4]}-{day[4:6]}-{day[6:]}'].add(symbol)
        flows = list(joined_rows(old, db, table='institutional_flows', first=calendar[0],
                                 last=calendar[-1], order='symbol'))
    days = defaultdict(Counter)
    for row in map_rows(calendar, prices, reports, flows):
        if args.symbol or args.rows:
            if not args.symbol or row['symbol'] == args.symbol:
                print(json.dumps(row, ensure_ascii=True, sort_keys=True, default=str))
            continue
        count = days[row['decision_day']]
        count['price_candidates'] += 1
        for lag in ('1', '2'):
            for field in ('margin', 'short'):
                count[f'lag{lag}:{field}:{row[lag][field]}'] += 1
            if all(row[lag][field] == 'equal_raw_proxy' for field in ('margin', 'short')):
                count[f'lag{lag}:both_equal'] += 1
            for field in ('foreign_investor_net', 'investment_trust_net', 'dealer_net'):
                count[f'lag{lag}:{field}:{row[lag][field]}'] += 1
            if (all(row[lag][field] == 'equal_raw_proxy' for field in ('margin', 'short'))
                    and all(row[lag][field] in ('single_source', 'equal')
                            for field in ('foreign_investor_net', 'investment_trust_net', 'dealer_net'))):
                count[f'lag{lag}:credit_and_flow_candidates'] += 1
        if all(row[lag][field] == 'equal_raw_proxy' for lag in ('1', '2') for field in ('margin', 'short')):
            count['both_lags_both_fields_equal'] += 1
    if args.symbol or args.rows:
        return
    print(json.dumps({'calendar': calendar, 'days': {d: dict(v) for d, v in sorted(days.items())},
                      'candidate_only': True, 'formal_pit': False,
                      'limitations': ['price denominator is retrospective and not a verified universe',
                                      'identity, venue continuity and units unverified',
                                      'equal raw values do not establish historical availability',
                                      'calendar is a scheduled calendar with known closures, not verified actual sessions']},
                     ensure_ascii=True, sort_keys=True))


if __name__ == '__main__':
    main()
