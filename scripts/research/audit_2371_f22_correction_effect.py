"""比較 2371 封存 F22 的同月比率與事後更正前後分母；非 PIT 重建。"""
from collections import Counter
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import gzip
import hashlib
import json
import sqlite3

from scripts.research.audit_f22_acceleration import DB, PATH, PIN
from scripts.research.read_2371_revenue_revision import OUT, read_revision


def ratio(numerator: int, denominator: int) -> str:
    if type(numerator) is not int or type(denominator) is not int or min(numerator, denominator) <= 0:
        raise ValueError('營收輸入無效')
    return str((Decimal(numerator) / Decimal(denominator) - 1).quantize(Decimal('0.000000000001'),
                                                                         rounding=ROUND_HALF_UP))


def main():
    raw = PATH.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('封存雜湊不符')
    bundle = json.loads(gzip.decompress(raw))
    notice = read_revision(OUT, known_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    if notice is None:
        raise ValueError('公告不可得')
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        rows = db.execute('''SELECT revenue, announced_date, available_date, source_version
                             FROM fundamental_monthly_revenues WHERE stock_code=? AND period=?
                             AND quality='observed' ''', ('2371', '2024-07')).fetchall()
    if len(rows) != 1 or not isinstance(rows[0][0], str) or not rows[0][0].isdigit():
        raise ValueError('七月現行版本不唯一或無效')
    value, announced, available, source = rows[0]
    june_after, june_before = notice['after_value'], notice['before_value']
    actual, alternative = ratio(int(value), june_after), ratio(int(value), june_before)
    day = '2024-08-12'
    entry = bundle['by_day'][day]['2371']
    stored = entry['values']['revenue_mom']
    if stored != actual or entry['available_dates']['revenue_mom'] != day:
        raise ValueError('封存值不能由現行版本重現')
    earlier = Counter()
    for decision, symbols in bundle['by_day'].items():
        if '2024-07-10' <= decision < day and '2371' in symbols:
            item = symbols['2371']
            earlier[item['available_dates'].get('revenue_mom', '<missing>')] += 1
    print(json.dumps({'symbol': '2371', 'decision': day, 'bundle_sha256': PIN, 'stored_mom': stored,
                      'current_july': value, 'current_july_announced': announced,
                      'current_july_available': available, 'current_july_source': source,
                      'using_corrected_june': actual, 'using_pre_correction_june_sensitivity': alternative,
                      'preceding_decision_dates_by_reported_availability': dict(earlier),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['事後資料重現算術關係，並不證明各版本的歷史實際可得性',
                                      '更正前數字的首次發布時鐘未知；敏感度不是 PIT 重建或績效',
                                      '封存日期僅為日精度，不能證明同日決策時鐘']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
