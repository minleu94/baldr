"""依實際擷取時鐘唯讀事後 TPEx 行情，不推定歷史即時可得。"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path

from scripts.research.capture_tpex_20220504_prices import analyze


def parse_raw_prices(doc: dict, *, day: str, symbols: list[str]) -> dict:
    """只回傳具有效開收價的股票；缺值個股不阻擋其他股票。"""
    analyze(doc, symbols, day=day)
    table = next(t for t in doc['tables'] if all(n in [str(f).strip() for f in t.get('fields', [])]
                                                  for n in ('代號', '開盤', '收盤')) and t.get('data'))
    fields = [str(field).strip() for field in table['fields']]
    symbol_idx, open_idx, close_idx = (fields.index(name) for name in ('代號', '開盤', '收盤'))
    wanted, result = set(symbols), {}
    for row in table['data']:
        symbol = str(row[symbol_idx]).strip()
        if symbol not in wanted:
            continue
        try:
            op, close = (Decimal(str(row[index]).replace(',', '')) for index in (open_idx, close_idx))
            if not all(value.is_finite() and value > 0 for value in (op, close)):
                continue
        except (InvalidOperation, ValueError):
            continue
        result[symbol] = (op, close)
    return result


def read_prices(folder: Path, *, receipt_sha256: str, day: str,
                symbols: list[str], known_at: datetime) -> dict:
    if known_at.utcoffset() is None or not symbols or len(symbols) != len(set(symbols)):
        raise ValueError('invalid scope')
    receipt_raw = (folder / 'capture_receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != receipt_sha256:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(receipt_raw)
    if (receipt.get('candidate_only') is not True or receipt.get('formal_pit') is not False
            or receipt.get('promotion_eligible') is not False):
        raise ValueError('invalid receipt scope')
    candidates = receipt.get('reports', [receipt])
    entries = [r for r in candidates if r.get('requested_date') == day and 'error' not in r]
    if len(entries) != 1:
        raise ValueError('missing or ambiguous capture')
    entry = entries[0]
    observed = datetime.fromisoformat(entry['observed_at_utc'])
    if observed.utcoffset() is None:
        raise ValueError('invalid capture clock')
    result = {'day': day, 'known_at': known_at.isoformat(), 'rows': {}, 'pending': list(symbols),
              'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'limitation': '事後官方原件，歷史版本、可成交及單位未驗；不得倒填觀測時鐘'}
    if observed > known_at:
        return result
    path = (folder / entry.get('file', 'response.json')).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError('source escapes capture directory')
    raw = path.read_bytes()
    if len(raw) != entry['bytes'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
        raise ValueError('source hash mismatch')
    values = parse_raw_prices(json.loads(raw.decode('utf-8-sig')), day=day, symbols=symbols)
    for symbol, (op, close) in values.items():
        result['rows'][symbol] = {'open_raw': str(op), 'close_raw': str(close),
                                  'observed_at': observed.isoformat(), 'source_sha256': entry['sha256']}
    result['pending'] = [symbol for symbol in symbols if symbol not in result['rows']]
    return result
