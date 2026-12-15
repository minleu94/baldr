"""比較固定截止代理與每個歷史下一交易日時鐘；不授 PIT 資格。"""
from collections import Counter
import csv
from datetime import date, datetime, time
import gzip
import hashlib
import io
import json
import sqlite3

from scripts.research.audit_historical_chip_clocks import DB
from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA
from scripts.research.probe_chip_boundary_asof import RECENT
from scripts.research.read_historical_chip_asof import TAIPEI, join_historical_recent


def classify(row, next_day):
    """僅核對現行列記錄時鐘；來源版本及原始首次可得性仍未知。"""
    cutoff = datetime.combine(next_day, time(21, 20), TAIPEI)
    observed = datetime.fromisoformat(row['recorded_observed_at'])
    available = row['recorded_available_date']
    if observed.utcoffset() is None or observed > cutoff:
        return 'recorded_after_next_decision'
    if available is not None and date.fromisoformat(available) >= next_day:
        return 'date_only_not_prior_to_decision'
    return 'recorded_clock_pass'


def main():
    raw = CALENDAR.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CALENDAR_SHA:
        raise ValueError('calendar hash mismatch')
    first, last = date(2017, 1, 3), date(2026, 11, 17)
    calendar = sorted({date.fromisoformat(row['date']) for row in
                       csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf8')))})
    positions = {day: i for i, day in enumerate(calendar)}
    sessions = [day for day in calendar if first <= day <= last]
    if not sessions or positions[sessions[-1]] + 1 >= len(calendar):
        raise ValueError('calendar does not cover next decision')
    cutoff = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    results = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as old, \
         sqlite3.connect(RECENT.resolve().as_uri() + '?mode=ro', uri=True) as new:
        for db in (old, new):
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
        for symbol in ('2330', '2317', '6488', '8069'):
            results[symbol] = {}
            for table in ('institutional_flows', 'credit_transactions'):
                joined = join_historical_recent(old, new, table=table, symbol=symbol, first=first, last=last,
                                                decision_at=cutoff, expected_sessions=sessions)
                by_day = {row['event_day']: row for row in joined['rows']}
                totals = Counter()
                years = {}
                for day in sessions:
                    row = by_day.get(day.isoformat())
                    status = (classify(row, calendar[positions[day] + 1]) if row else
                              'missing_or_excluded_at_late_cutoff')
                    totals[status] += 1
                    years.setdefault(str(day.year), Counter())[status] += 1
                results[symbol][table] = {'totals': dict(totals),
                                          'by_year': {y: dict(v) for y, v in sorted(years.items())}}
    print(json.dumps({'results': results, 'sessions': len(sessions), 'fixed_cutoff': cutoff.isoformat(),
                      'next_session_decision_time': '21:20 Asia/Taipei', 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['只檢現行列記錄時鐘，未證明歷史來源版本、單位或身分',
                                      '四檔非隨機樣本；提供的日曆未證明完整，不能外推全市場',
                                      '較晚截止已排除的列合併計數，不能推論當時必然缺值']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
