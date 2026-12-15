"""以各日官方報表候選為共同分母，統計信用資料接入前後。"""
from collections import Counter, defaultdict
from datetime import datetime
import json
import sqlite3

from scripts.research.credit_integrated_view import credit_rows
from scripts.research.probe_join_v27_coverage import OLD, NEW


def main():
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    counts = defaultdict(Counter)
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as new:
        for db in (old, new):
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
        for row in credit_rows(old, new, first='2026-11-18', last='2026-12-14', decision_at=cutoff):
            for official in row['official']:
                group = counts[(row['identity'][0], official['venue'])]
                group['candidates'] += 1
                for field, source_field in (('margin', 'margin_balance'), ('short', 'short_balance')):
                    dbvalue = row['database']['fields'][source_field] if row['database'] else None
                    baseline = bool(dbvalue and dbvalue['value'] is not None)
                    status = official['values'][field]['status']
                    group[field + '_database_present_unqualified'] += baseline
                    group[field + '_official_' + status] += 1
                    group[field + '_added_proxy'] += int(not baseline and status == 'equal_raw_proxy')
    print(json.dumps({'cutoff': cutoff.isoformat(),
                      'days': [{'day': day, 'venue': venue, **values}
                               for (day, venue), values in sorted(counts.items())],
                      'candidate_only': True, 'formal_pit': False,
                      'limitations': ['官方各日報表分母包含非普通股', '庫值尚未核來源時鐘與單位',
                                      '代理事後擷取，衝突及缺失不計入增量']}))


if __name__ == '__main__':
    main()
