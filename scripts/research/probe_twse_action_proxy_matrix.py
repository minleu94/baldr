"""以固定兩股及兩個時點驗證上市標籤的研究資格，不訓練。"""
from datetime import date, datetime, timedelta
import json
import sqlite3
from types import SimpleNamespace

from ml_module.pit_interval_qualification import append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import qualify_matrix
from scripts.research.read_twse_action_vintage import ROOT
from scripts.research.twse_action_proxy_matrix import FEATURE, proxy_rows


def main() -> None:
    output = {}
    for stamp in ('2026-08-06T21:20:00+08:00', '2026-08-07T00:05:00+08:00'):
        rows, intervals = proxy_rows(ROOT, event_day=date(2026, 8, 5), symbols=['1519', '2330'],
                                     decision_at=datetime.fromisoformat(stamp), max_age=timedelta(hours=48))
        with sqlite3.connect(':memory:') as db:
            create_research_ledger(db)
            append_intervals(db, intervals)
            record = SimpleNamespace(feature_id=FEATURE, formal_training_eligible=False, is_numeric_feature=True)
            matrix = qualify_matrix(db, rows, [record])
        output[stamp] = {'tiers': {item.symbol: item.tier for item in intervals},
                         'reasons': {item.symbol: item.reason for item in intervals},
                         'main_rows': int(matrix['main_rows'].sum()), 'formal_rows': int(matrix['formal_rows'].sum()),
                         'proxy_rows': int(matrix['proxy_rows'].sum())}
    print(json.dumps({'results': output, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitation': '報表標籤不是股數無變動證明，48 小時為示範非政策'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
