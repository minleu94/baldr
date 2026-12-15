"""一次掃描各來源原始列，建立年度分母線索，不推定普通股或 PIT。"""
from collections import defaultdict
import json
import sqlite3

from scripts.research.probe_join_v27_coverage import OLD, NEW


def main():
    result = defaultdict(dict)
    for label, path in (('historical', OLD), ('recent', NEW)):
        with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
            for table in ('institutional_flows', 'credit_transactions'):
                query = f"""SELECT substr(decision_date,1,4), count(*),
                    count(DISTINCT decision_date), min(decision_date), max(decision_date),
                    sum(CASE WHEN length(stock_code)=4 AND stock_code NOT GLOB '*[^0-9]*'
                        AND substr(stock_code,1,1)!='0' THEN 1 ELSE 0 END)
                    FROM {table} WHERE decision_date BETWEEN '2017-01-01' AND '2026-12-14'
                    GROUP BY substr(decision_date,1,4) ORDER BY 1"""
                result[label][table] = [dict(year=year, rows=n, observed_dates=days,
                    first=first, last=last, four_digit_nonzero=candidates)
                    for year, n, days, first, last, candidates in db.execute(query)]
    print(json.dumps({'sources': result, 'formal_pit': False, 'candidate_only': True,
                      'limitations': ['來源列可能重疊，尚未去重', '四碼篩選不等於普通股母體',
                                      '實有日非完整交易日曆或可得時鐘']}))


if __name__ == '__main__':
    main()
