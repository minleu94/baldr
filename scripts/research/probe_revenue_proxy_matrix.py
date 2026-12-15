"""以固定四股、六日期唯讀測試月營收矩陣遮罩，不作訓練。"""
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
from scripts.research.probe_revenue_features_asof import DECISIONS, SYMBOLS


def main():
    observations = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for symbol in SYMBOLS:
            observations[symbol] = []
            for period, announced, available, value, source in db.execute(
                """SELECT period, announced_date, available_date, revenue, source_version
                   FROM fundamental_monthly_revenues WHERE stock_code=? AND quality='observed'
                   ORDER BY period, announced_date, source_version""", (symbol,)):
                if not announced or not available or value is None or not source or Decimal(str(value)) <= 0:
                    continue
                observations[symbol].append(RevenueObservation(period, Decimal(str(value)),
                    date.fromisoformat(announced), datetime.fromisoformat(available + 'T23:59:59+08:00'), source))
    definitions = [SimpleNamespace(feature_id='revenue_proxy.' + name, formal_training_eligible=False,
                                   is_numeric_feature=True) for name in FEATURES]
    output = {}
    for limit in (2, 3):
        output[str(limit)] = {}
        for day in DECISIONS:
            rows, intervals = revenue_proxy_rows(observations, decision_at=datetime.fromisoformat(day + 'T21:20:00+08:00'),
                                                  max_age_months=limit)
            with sqlite3.connect(':memory:') as ledger:
                create_research_ledger(ledger)
                append_intervals(ledger, intervals)
                matrix = qualify_matrix(ledger, rows, definitions)
            output[str(limit)][day] = {'candidates': len(rows), 'formal': int(matrix['formal_rows'].sum()),
                                       'main': int(matrix['main_rows'].sum()), 'proxy': int(matrix['proxy_rows'].sum()),
                                       'cell_reasons': dict(Counter(item.reason for item in intervals))}
    print(json.dumps({'results': output, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['兩種上限僅為敏感度假設，非已接受政策',
                                      '來源、版本及母體未驗；C 僅為事後代理、不得進主訓練',
                                      '四股六日非隨機樣本，不代表全市場']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
