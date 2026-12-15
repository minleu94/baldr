"""唯讀盤點月營收現行版本的日期證據，不推定歷史首次發布。"""
from collections import Counter
from datetime import date
import json
import sqlite3

from scripts.research.audit_f22_acceleration import DB

SYMBOLS = ('2330', '2317', '6488', '8069')


def classify(announced, available):
    if not announced:
        return 'announcement_missing'
    announcement = date.fromisoformat(announced)
    if not available:
        return 'version_available_date_missing'
    version = date.fromisoformat(available)
    if version < announcement:
        return 'version_before_announcement_invalid'
    if version == announcement:
        return 'version_recorded_on_announcement_day'
    return 'version_recorded_after_announcement_day'


def main():
    result = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for symbol in SYMBOLS:
            counts, years, periods = Counter(), {}, set()
            rows = db.execute("""SELECT period, announced_date, available_date, revenue, source_version
                FROM fundamental_monthly_revenues
                WHERE stock_code=? AND period BETWEEN ? AND ? AND quality='observed'
                ORDER BY period, announced_date, source_version""", (symbol, '2017-01', '2026-11'))
            for period, announced, available, value, source in rows:
                status = classify(announced, available)
                counts[status] += 1
                years.setdefault(period[:4], Counter())[status] += 1
                periods.add(period)
            result[symbol] = {'rows': sum(counts.values()), 'distinct_periods': len(periods),
                              'counts': dict(counts),
                              'years': {year: dict(group) for year, group in sorted(years.items())}}
    print(json.dumps({'symbols': SYMBOLS, 'period_range': ['2017-01', '2026-11'], 'results': result,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['按現行 observed 列而非完整歷史版本統計，可能同一期間多列',
                                      '資料庫日期不證明官方首版、修訂史、來源或日內時鐘',
                                      '四檔非隨機樣本，無法代表全市場或特徵可用率']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
