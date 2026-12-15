"""唯讀量化封存 F22 加速度公式差異，不產出訓練資料。"""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
import gzip
import hashlib
import json
import sqlite3

from scripts.research.audit_f22_acceleration import DB, PATH, PIN


def fmt(value: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = 34
        return value.quantize(Decimal('0.000000000001'), rounding=ROUND_HALF_UP)


def period(year: int, month: int, offset: int) -> str:
    y, m = divmod(year * 12 + month - 1 - offset, 12)
    return f'{y:04d}-{m + 1:02d}'


def compare(series: dict[str, tuple[str, Decimal]], stored: str) -> tuple[str, Decimal | None]:
    if not series:
        return 'no_series', None
    year, month = map(int, max(series).split('-'))
    current = period(year, month, 0)
    yoy = period(year, month, 12)
    previous = period(year, month, 1)
    previous_yoy = period(year, month, 13)
    # 重現舊程式：非一月時使用前一年上個月與前兩年上個月。
    old_numerator = previous if month == 1 else previous_yoy
    old_denominator = previous_yoy if month == 1 else period(year, month, 25)
    if any(p not in series for p in (current, yoy, old_numerator, old_denominator)):
        return 'old_inputs_missing', None
    old = series[current][1] / series[yoy][1] - series[old_numerator][1] / series[old_denominator][1]
    if fmt(old) != Decimal(stored):
        return 'old_mismatch', None
    if previous not in series or previous_yoy not in series:
        return 'corrected_inputs_missing', None
    corrected = series[current][1] / series[yoy][1] - series[previous][1] / series[previous_yoy][1]
    return 'comparable', fmt(corrected) - Decimal(stored)


def main() -> None:
    raw = PATH.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('bundle hash mismatch')
    bundle = json.loads(gzip.decompress(raw))
    by_symbol = defaultdict(list)
    for day, entries in bundle['by_day'].items():
        for symbol, item in entries.items():
            value = item['values'].get('revenue_yoy_acceleration')
            if value is not None:
                by_symbol[symbol].append((day, value))
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        rows = db.execute("""SELECT stock_code, period, announced_date, revenue, source_version
          FROM fundamental_monthly_revenues WHERE quality='observed' AND announced_date IS NOT NULL
          ORDER BY stock_code, period, announced_date, source_version""")
        source = defaultdict(list)
        for symbol, p, announced, value, version in rows:
            if symbol not in by_symbol or value is None:
                continue
            amount = Decimal(str(value))
            if amount.is_finite() and amount > 0:
                source[symbol].append((announced, p, version or '', amount))
    counts: Counter = Counter()
    by_year = defaultdict(Counter)
    by_month = defaultdict(Counter)
    max_abs = Decimal(0)
    total_abs = Decimal(0)
    for symbol, candidates in by_symbol.items():
        events = sorted(source[symbol], key=lambda x: (x[0], x[1], x[2]))
        known: dict[str, tuple[str, Decimal]] = {}
        cursor = 0
        for day, stored in sorted(candidates):
            while cursor < len(events) and events[cursor][0] <= day:
                announced, p, _version, amount = events[cursor]
                if p not in known or announced > known[p][0]:
                    known[p] = (announced, amount)
                cursor += 1
            status, difference = compare(known, stored)
            counts[status] += 1
            by_year[day[:4]][status] += 1
            if difference is not None:
                month = max(known)[5:7]
                by_month[month]['comparable'] += 1
                if difference:
                    counts['changed'] += 1
                    by_year[day[:4]]['changed'] += 1
                    by_month[month]['changed'] += 1
                total_abs += abs(difference)
                max_abs = max(max_abs, abs(difference))
    n = counts['comparable']
    print(json.dumps({'schema': 'f22-acceleration-scope-v1', 'bundle_sha256': PIN,
                      'counts': counts, 'by_decision_year': by_year, 'by_latest_period_month': by_month,
                      'mean_absolute_difference': str(total_abs / n) if n else None,
                      'maximum_absolute_difference': str(max_abs) if n else None,
                      'limitation': 'current database replay, not historical PIT or a corrected training dataset'},
                     ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
