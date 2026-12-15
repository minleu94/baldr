"""四檔唯讀盤點兩段籌碼相對既有日曆的缺口；只供事後代理。"""
from collections import Counter
import csv
from datetime import date, datetime
import gzip
import hashlib
import io
import json
import sqlite3

from scripts.research.audit_historical_chip_clocks import DB
from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA
from scripts.research.probe_chip_boundary_asof import RECENT
from scripts.research.read_historical_chip_asof import join_historical_recent


def main():
    raw = CALENDAR.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CALENDAR_SHA:
        raise ValueError('calendar hash mismatch')
    first, last = date(2017, 1, 3), date(2026, 11, 17)
    sessions = sorted({date.fromisoformat(row['date']) for row in csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf8')))
                       if first <= date.fromisoformat(row['date']) <= last})
    cutoff = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    result = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as old, \
         sqlite3.connect(RECENT.resolve().as_uri() + '?mode=ro', uri=True) as new:
        for db in (old, new):
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
        for symbol in ('2330', '2317', '6488', '8069'):
            result[symbol] = {}
            for table in ('institutional_flows', 'credit_transactions'):
                joined = join_historical_recent(old, new, table=table, symbol=symbol, first=first, last=last,
                                                decision_at=cutoff, expected_sessions=sessions)
                result[symbol][table] = {'accepted': len(joined['rows']),
                                 'missing': len(joined['missing_expected_sessions']),
                                 'missing_dates': joined['missing_expected_sessions'],
                                 'missing_reasons': joined['missing_session_reasons'],
                                 'missing_by_year': dict(sorted(Counter(day[:4] for day in joined['missing_expected_sessions']).items())),
                                 'accepted_outside_calendar': joined['accepted_outside_expected_sessions'],
                                 'excluded': joined['excluded']}
    print(json.dumps({'symbols': list(result), 'first': first.isoformat(), 'last': last.isoformat(),
                      'cutoff': cutoff.isoformat(), 'expected_sessions': len(sessions), 'results': result,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['日曆與現行資料版本未證明歷史 PIT', '四檔非隨機樣本、非全市場，當時擷取版本可能不同',
                                      '缺失含資料不存在與時鐘或品質排除；未補零、未訓練']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
