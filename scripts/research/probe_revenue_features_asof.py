"""以現行庫版本日期重播少量固定決策日，不建立訓練資料。"""
from datetime import date, datetime
from decimal import Decimal
import json
import sqlite3

from ml_module.research_monthly_revenue import RevenueObservation, revenue_features, revenue_features_with_freshness
from scripts.research.audit_f22_acceleration import DB

SYMBOLS = ('2330', '2317', '6488', '8069')
DECISIONS = ('2018-01-02', '2020-01-02', '2022-01-03', '2024-01-02', '2026-10-05', '2026-12-14')


def main():
    result = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for symbol in SYMBOLS:
            observations = []
            rejected = 0
            rows = db.execute("""SELECT period, announced_date, available_date, revenue, source_version
                FROM fundamental_monthly_revenues WHERE stock_code=? AND quality='observed'
                ORDER BY period, announced_date, source_version""", (symbol,))
            for period, announced, available, value, source in rows:
                if not announced or not available or value is None or not source or Decimal(str(value)) <= 0:
                    rejected += 1
                    continue
                observations.append(RevenueObservation(period, Decimal(str(value)), date.fromisoformat(announced),
                                    datetime.fromisoformat(available + 'T23:59:59+08:00'), source))
            result[symbol] = {'input_rows': len(observations), 'rejected_input_rows': rejected, 'decisions': {}}
            for day in DECISIONS:
                cutoff = datetime.fromisoformat(day + 'T21:20:00+08:00')
                eligible = [row.period for row in observations
                            if row.announced_date < cutoff.date() and row.available_at <= cutoff]
                values = revenue_features(observations, cutoff)
                freshness = {str(limit): revenue_features_with_freshness(observations, cutoff, max_age_months=limit)
                             for limit in (2, 3)}
                result[symbol]['decisions'][day] = {'latest_eligible_period': max(eligible) if eligible else None,
                                                    'features': sorted(values), 'feature_count': len(values),
                                                    'freshness': {limit: {'status': item['status'],
                                                                          'age_months': item['age_months']}
                                                                  for limit, item in freshness.items()}}
    print(json.dumps({'results': result, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['日期精度按台北日末保守處理；現行庫不是完整歷史版本',
                                      '2、3 個月僅為固定敏感度上限，非已接受的產品或研究政策',
                                      '四檔及固定日期非隨機樣本；未建立母體或訓練資料']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
