"""真實候選庫的單股兩時點唯讀示例，不輸出原始欄位數值。"""
from datetime import date, datetime
import json
import sqlite3

from scripts.research.audit_historical_chip_clocks import DB
from scripts.research.read_historical_chip_asof import read_asof


def main() -> None:
    report = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for table in ('institutional_flows', 'credit_transactions'):
            report[table] = {}
            for cutoff in ('2017-01-10T21:20:00+08:00', '2026-12-14T21:20:00+08:00'):
                result = read_asof(db, table=table, symbol='2330', first=date(2017, 1, 3),
                                   last=date(2017, 1, 6), decision_at=datetime.fromisoformat(cutoff))
                report[table][cutoff] = {'rows': len(result['rows']), 'excluded': result['excluded'],
                                         'tier': result['tier']}
    print(json.dumps({'symbol': '2330', 'event_range': ['2017-01-03', '2017-01-06'], 'results': report,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['現行資料庫記錄可能有後續修訂，觀測時鐘未獨立驗證',
                                      '僅單股單窗口；代理資料不得作主要研究或正式模型']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
