"""以同一市場官方原始單位計算信用餘額變化，僅供事後研究。"""
from datetime import date, datetime
from decimal import Decimal


def reduction(first, last, *, field, decision_at):
    """比較兩個已核對的報表日，同一來源單位相除，不換算單位。"""
    if field not in ('margin', 'short') or decision_at.utcoffset() is None:
        raise ValueError('invalid scope')
    if (first['venue'] != last['venue'] or first['symbol'] != last['symbol']
            or first['report_date'] >= last['report_date']):
        raise ValueError('endpoint mismatch')
    for item in (first, last):
        value = item['values'][field]
        stamp = item['available_at']
        if (value['status'] != 'equal_raw_proxy' or type(value['raw_value']) is not int
                or stamp is None or stamp.utcoffset() is None or stamp > decision_at):
            return {'value': None, 'tier': 'D', 'reason': 'endpoint_unavailable',
                    'formal_pit': False}
    before, after = first['values'][field]['raw_value'], last['values'][field]['raw_value']
    if before <= 0 or after < 0:
        return {'value': None, 'tier': 'D', 'reason': 'invalid_balance', 'formal_pit': False}
    return {'value': (Decimal(before) - Decimal(after)) / Decimal(before),
            'tier': 'C', 'available_at': max(first['available_at'], last['available_at']),
            'source_hashes': tuple(first['source_hashes']) + tuple(last['source_hashes']),
            'formal_pit': False, 'promotion_eligible': False}


def reduction_over_sessions(first, last, *, field, decision_at, sessions, horizon):
    """必須精確對齊呼叫端日曆的持有間隔，避免把短窗口標成 H20。"""
    if (type(horizon) is not int or horizon < 1 or not sessions
            or list(sessions) != sorted(set(sessions))):
        raise ValueError('invalid calendar or horizon')
    try:
        start = date.fromisoformat(first['report_date'][:4] + '-' + first['report_date'][4:6] + '-' + first['report_date'][6:])
        end = date.fromisoformat(last['report_date'][:4] + '-' + last['report_date'][4:6] + '-' + last['report_date'][6:])
        offset = sessions.index(end) - sessions.index(start)
    except (ValueError, KeyError) as exc:
        raise ValueError('endpoint absent from calendar') from exc
    if offset != horizon:
        raise ValueError('endpoint horizon mismatch')
    result = reduction(first, last, field=field, decision_at=decision_at)
    return {**result, 'horizon_sessions': horizon}
