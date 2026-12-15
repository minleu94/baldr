"""以行情股票日作共同分母，按日期與欄位核對庫內來源列。"""
import argparse
from datetime import datetime
import json
import sqlite3

from scripts.research.probe_join_v27_coverage import OLD, NEW


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--first', default='20260824')
    parser.add_argument('--last', default='20261214')
    args = parser.parse_args()
    for day in (args.first, args.last):
        if len(day) != 8 or datetime.strptime(day, '%Y%m%d').strftime('%Y%m%d') != day:
            raise ValueError('invalid date')
    if args.first > args.last:
        raise ValueError('invalid range')
    with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('ATTACH DATABASE ? AS history', (OLD.as_uri() + '?mode=ro',))
        out = {}
        for table, fields in (
                ('institutional_flows', ('foreign_investor_net', 'investment_trust_net', 'dealer_net')),
                ('credit_transactions', ('margin_balance', 'short_balance'))):
            projections = ', '.join(f'SUM(CASE WHEN h.{field} IS NOT NULL OR n.{field} IS NOT NULL THEN 1 ELSE 0 END)'
                                    for field in fields)
            query = f'''SELECT p."日期", COUNT(*), SUM(CASE WHEN h.stock_code IS NOT NULL THEN 1 ELSE 0 END),
                SUM(CASE WHEN n.stock_code IS NOT NULL THEN 1 ELSE 0 END), {projections}
                FROM daily_prices p
                LEFT JOIN history.{table} h ON h.stock_code=p."證券代號"
                  AND h.decision_date=substr(p."日期",1,4)||'-'||substr(p."日期",5,2)||'-'||substr(p."日期",7,2)
                LEFT JOIN main.{table} n ON n.stock_code=p."證券代號"
                  AND n.decision_date=substr(p."日期",1,4)||'-'||substr(p."日期",5,2)||'-'||substr(p."日期",7,2)
                WHERE p."日期" BETWEEN ? AND ?
                  AND length(p."證券代號")=4 AND p."證券代號" NOT GLOB '*[^0-9]*'
                  AND substr(p."證券代號",1,1)!='0'
                GROUP BY p."日期" ORDER BY p."日期"'''
            out[table] = [{'day': row[0], 'price_candidates': row[1], 'historical_rows': row[2],
                           'recent_rows': row[3], 'field_present': dict(zip(fields, row[4:], strict=True))}
                          for row in db.execute(query, (args.first, args.last))]
    print(json.dumps({'coverage': out, 'formal_pit': False, 'candidate_only': True,
                      'limitations': ['four-digit price rows are not a verified ordinary share universe',
                                      'presence is not PIT or source validation',
                                      'official retrospective credit reports are not included']}))


if __name__ == '__main__':
    main()
