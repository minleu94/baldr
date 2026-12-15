"""以每日行情候選比較官方信用代理覆蓋，保留市場歧義。"""
from collections import Counter, defaultdict
from datetime import datetime
import json
import sqlite3

from scripts.research.probe_join_v27_coverage import NEW
from scripts.research.read_credit_gap_series import full_gap_candidates


def main():
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    sources = defaultdict(list)
    for venue in ('twse', 'tpex'):
        for row in full_gap_candidates(venue, cutoff):
            sources[(row['report_date'], row['symbol'])].append(row)
    results = defaultdict(Counter)
    with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        sql = '''SELECT "日期", "證券代號" FROM daily_prices
                 WHERE "日期" BETWEEN '20261118' AND '20261214'
                 AND length("證券代號")=4 AND "證券代號" NOT GLOB '*[^0-9]*'
                 AND substr("證券代號",1,1)!='0' '''
        for day, symbol in db.execute(sql):
            day = str(day)
            rows = sources.get((day, symbol), [])
            counts = results[day]
            counts['price_candidates'] += 1
            if len(rows) != 1:
                counts['no_official_row' if not rows else 'ambiguous_market'] += 1
                continue
            row = rows[0]
            counts['official_unique'] += 1
            for field in ('margin', 'short'):
                status = row['values'][field]['status']
                counts[field + ':' + status] += 1
    print(json.dumps({'cutoff': cutoff.isoformat(), 'days': dict(sorted(results.items())),
                      'formal_pit': False, 'candidate_only': True,
                      'limitations': ['current price database as denominator; no historical vintage proof',
                                      'four-digit codes are not verified ordinary shares',
                                      'official data were retrospectively captured, unit not verified',
                                      'venue and issuer identity not independently validated']}))


if __name__ == '__main__':
    main()
