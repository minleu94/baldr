"""將實際版本時鐘套入 2371 月營收研究遮罩；不修改資料或訓練。"""
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
import json
import sqlite3
from types import SimpleNamespace

from ml_module.pit_interval_qualification import append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import qualify_matrix
from ml_module.research_monthly_revenue import RevenueObservation
from ml_module.research_revenue_proxy_matrix import FEATURES, revenue_proxy_rows
from scripts.research.audit_f22_acceleration import DB


def main():
    observations = []
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for period, announced, available, value, source in db.execute(
            '''SELECT period, announced_date, available_date, revenue, source_version
               FROM fundamental_monthly_revenues WHERE stock_code=? AND period BETWEEN ? AND ?
               AND quality='observed' ORDER BY period, announced_date, source_version''',
            ('2371', '2023-01', '2024-07')):
            if not announced or not available or value is None or not source or Decimal(str(value)) <= 0:
                continue
            observations.append(RevenueObservation(period, Decimal(str(value)), date.fromisoformat(announced),
                    datetime.fromisoformat(available + 'T23:59:59+08:00'), source))
    if not observations:
        raise ValueError('缺少候選來源')
    records = [SimpleNamespace(feature_id='revenue_proxy.' + name, formal_training_eligible=False,
                               is_numeric_feature=True) for name in FEATURES]
    output = {}
    for stamp in ('2024-08-12T15:00:00+08:00', '2024-08-12T21:20:00+08:00',
                  '2024-08-13T21:20:00+08:00', '2026-06-18T21:20:00+08:00',
                  '2026-06-19T21:20:00+08:00'):
        rows, intervals = revenue_proxy_rows({'2371': observations}, decision_at=datetime.fromisoformat(stamp),
                                             max_age_months=24)
        with sqlite3.connect(':memory:') as ledger:
            create_research_ledger(ledger)
            append_intervals(ledger, intervals)
            matrix = qualify_matrix(ledger, rows, records)
        output[stamp] = {'main_rows': int(matrix['main_rows'].sum()),
                         'proxy_complete_rows': int(matrix['proxy_rows'].sum()),
                         'reasons': dict(Counter(item.reason for item in intervals)),
                         'mom': str(rows[0].values['revenue_proxy.revenue_mom'])
                                if rows[0].values['revenue_proxy.revenue_mom'] is not None else None}
    print(json.dumps({'symbol': '2371', 'period_scope': ['2023-01', '2024-07'],
                      'observation_count': len(observations), 'max_age_months': 24, 'results': output,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['限制來源期間及 24 個月上限僅為演示，不是實際最新值或新鮮度政策',
                                      '觀測日按資料庫日期日末保守建模；來源、版本及身分尚未驗證',
                                      '不以公告索引時鐘推定原始值在歷史時點可得，未訓練或寫正式庫']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
