"""擴大固定非隨機候選的籌碼記錄時鐘檢查；不授 PIT 資格。"""
from collections import Counter
import csv
from datetime import date, datetime
import gzip
import hashlib
import io
import json
import sqlite3

from scripts.research.audit_chip_next_session_clock import classify
from scripts.research.audit_historical_chip_clocks import DB
from scripts.research.audit_recovered_sleeve_coverage import REPORT_SHA
from scripts.research.audit_v27_warmup_result import WARM
from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA
from scripts.research.probe_chip_boundary_asof import RECENT
from scripts.research.read_historical_chip_asof import join_historical_recent


def select_sample(report, *, size=20):
    if type(size) is not int or size <= 0:
        raise ValueError('樣本數無效')
    models = report['folds']['2022']['fits']
    hgb, lgbm = models['hgb_combined']['daily'], models['lgbm_combined']['daily']
    if set(hgb) != set(lgbm):
        raise ValueError('模型決策日期不一致')
    selected, seen = [], set()
    for day in sorted(hgb):
        for group in (hgb, lgbm):
            top = group[day]['top']
            if len(top) != 10 or len(set(top)) != 10 or any(not isinstance(s, str) or not s.strip() for s in top):
                raise ValueError('前十名不完整')
            for symbol in top:
                if symbol not in seen:
                    selected.append(symbol)
                    seen.add(symbol)
                    if len(selected) == size:
                        return selected, day
    raise ValueError('樣本不足')


def main():
    raw, cal_raw = (WARM / 'report.json.gz').read_bytes(), CALENDAR.read_bytes()
    if hashlib.sha256(raw).hexdigest() != REPORT_SHA or hashlib.sha256(cal_raw).hexdigest() != CALENDAR_SHA:
        raise ValueError('封存雜湊不符')
    report = json.loads(gzip.decompress(raw))
    if (report.get('candidate_only') is not True or report.get('formal_pit') is not False
            or report.get('promotion_eligible') is not False):
        raise ValueError('研究範圍不符')
    symbols, selected_through = select_sample(report)
    calendar = sorted({date.fromisoformat(row['date']) for row in
                       csv.DictReader(io.StringIO(gzip.decompress(cal_raw).decode('utf8')))})
    positions = {day: i for i, day in enumerate(calendar)}
    first, last = date(2017, 1, 3), date(2026, 11, 17)
    sessions = [day for day in calendar if first <= day <= last]
    if not sessions or positions[sessions[-1]] + 1 >= len(calendar):
        raise ValueError('日曆缺少下一交易日')
    cutoff = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    totals = {table: {} for table in ('institutional_flows', 'credit_transactions')}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as old, \
         sqlite3.connect(RECENT.resolve().as_uri() + '?mode=ro', uri=True) as recent:
        for conn in (old, recent):
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
        for symbol in symbols:
            for table, by_year in totals.items():
                joined = join_historical_recent(old, recent, table=table, symbol=symbol, first=first, last=last,
                                                decision_at=cutoff, expected_sessions=sessions)
                by_day = {row['event_day']: row for row in joined['rows']}
                for day in sessions:
                    row = by_day.get(day.isoformat())
                    state = (classify(row, calendar[positions[day] + 1]) if row else
                             'missing_or_excluded_at_late_cutoff')
                    by_year.setdefault(str(day.year), Counter())[state] += 1
    print(json.dumps({'symbols': symbols, 'selection_through': selected_through, 'sessions': len(sessions),
                      'results_by_year': {table: {year: dict(counts) for year, counts in sorted(years.items())}
                                          for table, years in totals.items()},
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['由 2022 暖機報告選樣後回看歷史，有選樣及存活偏差，非全市場',
                                      '固定分母含可能尚未上市的日期，缺列不代表缺資料或零交易',
                                      '現行列記錄時鐘通過仍不證明當時原版、單位、身分或 PIT',
                                      '提供的日曆完整性未證明；無訓練或正式資料寫入']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
