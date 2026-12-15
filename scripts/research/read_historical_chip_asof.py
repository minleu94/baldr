"""以候選庫記錄時鐘讀取歷史回補資料，僅供隔離代理診斷。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import sqlite3
from typing import Sequence

TAIPEI = timezone(timedelta(hours=8))
TABLES = {
    'institutional_flows': ('foreign_investor_net', 'investment_trust_net'),
    'credit_transactions': ('margin_balance', 'short_balance'),
}


def read_asof(connection: sqlite3.Connection, *, table: str, symbol: str,
              first: date, last: date, decision_at: datetime) -> dict:
    """候選列需 T-1、記錄觀測時鐘不晚於決策時間；不升格來源或單位。"""
    if (table not in TABLES or not symbol.strip() or first > last
            or decision_at.utcoffset() is None):
        raise ValueError('invalid table, symbol, interval or decision clock')
    if connection.execute('PRAGMA query_only').fetchone()[0] != 1:
        raise ValueError('connection must be query_only')
    fields = TABLES[table]
    columns = {row[1] for row in connection.execute(f'PRAGMA table_info({table})')}
    available_col = 'available_date' if 'available_date' in columns else 'NULL'
    rows = connection.execute(f'''SELECT decision_date, observed_at, source_version, quality, {fields[0]}, {fields[1]}, {available_col}
        FROM {table} WHERE stock_code=? AND decision_date BETWEEN ? AND ? ORDER BY decision_date''',
        (symbol, first.isoformat(), last.isoformat()))
    accepted, excluded, excluded_by_day = [], {}, {}
    local_day = decision_at.astimezone(TAIPEI).date()
    seen = set()
    for event, observed, source, quality, value1, value2, available in rows:
        if event in seen:
            raise ValueError('duplicate symbol-date')
        seen.add(event)
        event_day = date.fromisoformat(event)
        try:
            timestamp = datetime.fromisoformat(observed)
            valid_clock = (timestamp.utcoffset() is not None and timestamp.astimezone(TAIPEI).date() >= event_day)
        except (TypeError, ValueError):
            valid_clock = False
        if event_day >= local_day:
            reason = 'event_not_prior_day'
        elif not valid_clock:
            reason = 'invalid_observation_clock'
        elif timestamp > decision_at:
            reason = 'recorded_after_decision'
        elif available is not None and date.fromisoformat(available) >= local_day:
            # 日期精度不足以證明同日盤中可得，保守延後至下一日。
            reason = 'available_date_not_prior_day'
        elif (not isinstance(source, str) or not source.strip() or quality not in ('degraded', 'accepted', 'good', 'verified')
              or type(value1) is not int or type(value2) is not int):
            reason = 'invalid_source_or_values'
        else:
            accepted.append({'event_day': event, 'recorded_observed_at': timestamp.isoformat(),
                             'recorded_available_date': available,
                             'source_version': source, 'quality': quality,
                             'values_raw': {fields[0]: value1, fields[1]: value2}})
            continue
        excluded[reason] = excluded.get(reason, 0) + 1
        excluded_by_day[event] = reason
    return {'table': table, 'symbol': symbol, 'decision_at': decision_at.isoformat(),
            'rows': accepted, 'excluded': excluded, 'excluded_by_day': excluded_by_day, 'tier': 'C_proxy_only',
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitation': '資料庫內記錄時鐘不證明原始版本完整或不可竄改；單位及身分仍需驗證'}


def join_historical_recent(historical: sqlite3.Connection, recent: sqlite3.Connection, *,
                           table: str, symbol: str, first: date, last: date,
                           decision_at: datetime, boundary: date = date(2026, 8, 25),
                           expected_sessions: Sequence[date] | None = None) -> dict:
    """分段讀取兩個隔離來源，保留來源與排除原因，不做單位換算或插補。"""
    if first > last or not first <= boundary < last:
        raise ValueError('interval must straddle boundary')
    old = read_asof(historical, table=table, symbol=symbol, first=first, last=boundary, decision_at=decision_at)
    new = read_asof(recent, table=table, symbol=symbol, first=boundary + timedelta(days=1),
                    last=last, decision_at=decision_at)
    rows = [{**row, 'segment': name} for name, part in (('historical', old), ('recent', new)) for row in part['rows']]
    if len({row['event_day'] for row in rows}) != len(rows):
        raise ValueError('overlapping segment dates')
    missing, unexpected, missing_reasons = None, None, None
    if expected_sessions is not None:
        if (not expected_sessions or list(expected_sessions) != sorted(set(expected_sessions))
                or any(day < first or day > last or day >= decision_at.astimezone(TAIPEI).date()
                       for day in expected_sessions)):
            raise ValueError('invalid expected session scope')
        accepted = {date.fromisoformat(row['event_day']) for row in rows}
        missing = [day.isoformat() for day in expected_sessions if day not in accepted]
        unexpected = sorted(day.isoformat() for day in accepted - set(expected_sessions))
        excluded_by_day = {**old['excluded_by_day'], **new['excluded_by_day']}
        missing_reasons = {day: excluded_by_day.get(day, 'missing_source_row') for day in missing}
    return {'table': table, 'symbol': symbol, 'decision_at': decision_at.isoformat(), 'boundary': boundary.isoformat(),
            'rows': rows, 'excluded': {'historical': old['excluded'], 'recent': new['excluded']},
            'missing_expected_sessions': missing, 'missing_session_reasons': missing_reasons,
            'accepted_outside_expected_sessions': unexpected,
            'tier': 'C_proxy_only', 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitation': '分段僅依記錄時間過濾；來源版本、單位、歷史一致性與證券身分未證實，不能直接計算跨界因子'}
