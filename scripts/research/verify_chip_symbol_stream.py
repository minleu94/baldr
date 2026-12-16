"""檢查真實來源按代碼串流的查詢計畫與首批輸出，不建立資料副本。"""
from collections import Counter
from itertools import islice
import json
import sqlite3
import time

from scripts.research.chip_join_view import FIELDS, joined_rows
from scripts.research.probe_join_v27_coverage import OLD, NEW


def main():
    results = {}
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
        for table in FIELDS:
            plans = {}
            for label, db in (('historical', old), ('recent', recent)):
                columns = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
                available = 'available_date' if 'available_date' in columns else 'NULL'
                query = (f'SELECT decision_date,stock_code,source_version,observed_at,quality,{available},'
                         + ','.join(FIELDS[table]) + f' FROM {table} INDEXED BY sqlite_autoindex_{table}_1 '
                         'WHERE decision_date BETWEEN ? AND ? ORDER BY stock_code,decision_date')
                details = [row[3] for row in db.execute('EXPLAIN QUERY PLAN ' + query, ('2017-01-01', '2026-12-14'))]
                if any('TEMP B-TREE' in detail.upper() for detail in details):
                    raise ValueError('unexpected temporary sort')
                plans[label] = details
            start = time.perf_counter()
            batch = list(islice(joined_rows(old, recent, table=table, first='2017-01-01',
                                            last='2026-12-14', order='symbol'), 2000))
            elapsed = time.perf_counter() - start
            keys = [(row['symbol'], row['date']) for row in batch]
            if len(batch) != 2000 or keys != sorted(set(keys)):
                raise ValueError('stream order or identity mismatch')
            results[table] = {'first_batch_rows': len(batch), 'elapsed_seconds': round(elapsed, 3),
                              'source_counts': dict(Counter('+'.join(sorted(row['sources'])) for row in batch)),
                              'query_plan': plans}
    print(json.dumps({'results': results, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['first 2000 rows only; full runtime and resource use not measured',
                                      'no original source, unit, security identity or PIT verification']}))


if __name__ == '__main__':
    main()
