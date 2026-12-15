"""對固定候選抽查月營收版本日期，不推定首次公告或訓練資格。"""
from collections import Counter
import gzip
import hashlib
import json
import sqlite3

from scripts.research.audit_chip_twenty_symbol_clocks import select_sample
from scripts.research.audit_f22_acceleration import DB
from scripts.research.audit_recovered_sleeve_coverage import REPORT_SHA
from scripts.research.audit_revenue_version_clocks import classify
from scripts.research.audit_v27_warmup_result import WARM


def summarize(rows):
    counts, years, periods, sources = Counter(), {}, set(), Counter()
    for period, announced, available, source in rows:
        status = classify(announced, available)
        counts[status] += 1
        years.setdefault(period[:4], Counter())[status] += 1
        periods.add(period)
        sources[str(source) if source is not None else '<missing>'] += 1
    return {'rows': sum(counts.values()), 'distinct_periods': len(periods), 'counts': dict(counts),
            'years': {year: dict(group) for year, group in sorted(years.items())}, 'sources': dict(sources)}


def main():
    raw = (WARM / 'report.json.gz').read_bytes()
    if hashlib.sha256(raw).hexdigest() != REPORT_SHA:
        raise ValueError('封存雜湊不符')
    report = json.loads(gzip.decompress(raw))
    if (report.get('candidate_only') is not True or report.get('formal_pit') is not False
            or report.get('promotion_eligible') is not False):
        raise ValueError('研究範圍不符')
    symbols, through = select_sample(report)
    results = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for symbol in symbols:
            rows = db.execute('''SELECT period, announced_date, available_date, source_version
                FROM fundamental_monthly_revenues WHERE stock_code=? AND period BETWEEN ? AND ?
                AND quality='observed' ORDER BY period, announced_date, source_version''',
                (symbol, '2017-01', '2026-11')).fetchall()
            results[symbol] = summarize(rows)
    print(json.dumps({'symbols': symbols, 'selection_through': through, 'period_range': ['2017-01', '2026-11'],
                      'results': results, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False, 'limitations': [
                          '固定候選為 2022 年模型名單，非隨機或完整歷史母體',
                          '現行列不代表全部歷史版本；同月多列不得當獨立月份',
                          '同日日期不能證明日內可得，未核實原件、來源身分或 PIT']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
