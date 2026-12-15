"""依現存行情列盤點代碼觀測範圍，非證券身分或下市判定。"""
import argparse
import json
import sqlite3

from scripts.research.probe_join_v27_coverage import NEW


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--first', default='20170101', choices=('20140101', '20170101'))
    parser.add_argument('--all-codes', action='store_true')
    args = parser.parse_args()
    with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        code_filter = '' if args.all_codes else '''AND length("證券代號")=4
                   AND "證券代號" NOT GLOB '*[^0-9]*' AND substr("證券代號",1,1)!='0' '''
        query = '''SELECT "證券代號", min("日期"), max("日期"), count(*)
                   FROM daily_prices WHERE "日期" BETWEEN ? AND '20261214' ''' + code_filter + '''
                   GROUP BY "證券代號" ORDER BY "證券代號"'''
        rows = [{'symbol': symbol, 'first_price_row': first, 'last_price_row': last, 'price_rows': count}
                for symbol, first, last, count in db.execute(query, (args.first,))]
    print(json.dumps({'first': args.first, 'all_codes': args.all_codes, 'symbols': rows, 'count': len(rows), 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['price rows are not listing or delisting proof',
                                      'security identity, history and ordinary-share status unverified',
                                      'current database may contain revisions']}))


if __name__ == '__main__':
    main()
