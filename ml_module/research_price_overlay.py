"""隔離研究來源疊合；保留衝突與來源，絕不產生可成交報價。"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Mapping


def _price_pair(value):
    if not isinstance(value, Mapping):
        raise ValueError('invalid price record')
    try:
        numbers = tuple(Decimal(str(value[name])) for name in ('open_raw', 'close_raw'))
    except (KeyError, InvalidOperation, ValueError) as exc:
        raise ValueError('invalid raw price') from exc
    if any(not item.is_finite() or item <= 0 for item in numbers):
        raise ValueError('invalid raw price')
    return numbers


def merge_day_prices(base: Mapping, recovered: Mapping, *, day: str, known_at: datetime) -> dict:
    """基礎來源與事後來源僅在明示截止內疊合；兩者不一致保留衝突。"""
    if (known_at.utcoffset() is None or recovered.get('day') != day
            or datetime.fromisoformat(recovered['known_at']) != known_at
            or recovered.get('candidate_only') is not True or recovered.get('formal_pit') is not False
            or recovered.get('promotion_eligible') is not False or not isinstance(base, Mapping)
            or not isinstance(recovered.get('rows'), Mapping) or not isinstance(recovered.get('pending'), list)):
        raise ValueError('invalid overlay scope')
    if set(recovered['rows']) & set(recovered['pending']):
        raise ValueError('ambiguous recovered scope')
    symbols = set(base) | set(recovered['rows']) | set(recovered['pending'])
    if any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols):
        raise ValueError('invalid symbol')
    rows = {}
    for symbol in sorted(symbols):
        original, extra = base.get(symbol), recovered['rows'].get(symbol)
        a = _price_pair(original) if original is not None else None
        b = _price_pair(extra) if extra is not None else None
        if extra is not None:
            observed = datetime.fromisoformat(extra['observed_at'])
            digest = extra.get('source_sha256')
            if (observed.utcoffset() is None or observed > known_at or not isinstance(digest, str)
                    or not re.fullmatch(r'[0-9a-f]{64}', digest)):
                raise ValueError('invalid recovered provenance')
        status = ('conflict' if a is not None and b is not None and a != b else
                  'both_equal' if a is not None and b is not None else
                  'base_only' if a is not None else 'recovered_only' if b is not None else 'missing')
        chosen = None if status in ('conflict', 'missing') else a if a is not None else b
        rows[symbol] = {'status': status, 'open_raw': chosen[0] if chosen else None,
                        'close_raw': chosen[1] if chosen else None,
                        'base': original, 'recovered': extra}
    return {'day': day, 'known_at': known_at.isoformat(), 'rows': rows, 'candidate_only': True,
            'formal_pit': False, 'promotion_eligible': False,
            'limitation': '只整合研究原始欄位；來源單位、版本、可成交性及歷史 PIT 未證明'}
