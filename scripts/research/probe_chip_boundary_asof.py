"""檢查歷史／近期來源跨界的記錄時鐘，不輸出訓練資料。"""
from datetime import date, datetime
import json
from pathlib import Path
import sqlite3

from scripts.research.audit_historical_chip_clocks import DB
from scripts.research.read_historical_chip_asof import join_historical_recent

RECENT = Path('F:/Min/Python/Project/FA_Data/sqlite/twstock.db')


def main() -> None:
    results = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as old, \
         sqlite3.connect(RECENT.resolve().as_uri() + '?mode=ro', uri=True) as new:
        for db in (old, new):
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
        for table in ('institutional_flows', 'credit_transactions'):
            results[table] = {}
            for cutoff in ('2026-09-10T21:20:00+08:00', '2026-12-14T21:20:00+08:00'):
                item = join_historical_recent(old, new, table=table, symbol='2330',
                                              first=date(2026, 8, 24), last=date(2026, 9, 2),
                                              decision_at=datetime.fromisoformat(cutoff))
                results[table][cutoff] = {'dates_by_segment': {segment: [r['event_day'] for r in item['rows']
                                                   if r['segment'] == segment] for segment in ('historical', 'recent')},
                                          'excluded': item['excluded']}
    print(json.dumps({'symbol': '2330', 'results': results, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitation': '依庫內記錄時間的事後代理；未證實版本、單位或當時完整母體'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
