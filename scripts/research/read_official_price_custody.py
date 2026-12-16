"""依原件保管時鐘讀取官方成交金額；僅供隔離來源敏感度。"""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlparse

from data_module import tpex_daily_price_publication as tpex
from data_module.tpex_daily_price_source import _rows_from_after_trading_response
from scripts.research.audit_price_custody_window import ROOTS, available_receipts


def parse_integer(value: object) -> int | None:
    text = str(value).strip()
    if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)', text):
        return None
    number = int(text.replace(',', ''))
    return number if number > 0 else None


def parse_amounts(raw: bytes, *, venue: str, day: date, symbols: list[str]) -> tuple[dict, dict]:
    payload = json.loads(raw.decode('utf-8-sig'))
    rows = []
    if venue == 'twse':
        if not isinstance(payload, dict) or payload.get('stat') != 'OK' or str(payload.get('date')) != day.strftime('%Y%m%d'):
            raise ValueError('TWSE response status or date mismatch')
        tables = [table for table in payload.get('tables', [])
                  if isinstance(table, dict) and {'證券代號', '成交金額'} <= set(table.get('fields', []))]
        if len(tables) != 1:
            raise ValueError('TWSE stock table missing or ambiguous')
        fields = tables[0]['fields']
        if len(fields) != len(set(fields)):
            raise ValueError('duplicate TWSE columns')
        for values in tables[0]['data']:
            row = dict(zip(fields, values, strict=True))
            rows.append((str(row['證券代號']).strip(), row['成交金額']))
    elif venue == 'tpex':
        if isinstance(payload, dict):
            if str(payload.get('stat', '')).lower() != 'ok' or str(payload.get('date')) != day.strftime('%Y%m%d'):
                raise ValueError('TPEx response status or date mismatch')
            parsed = _rows_from_after_trading_response(payload, fallback_date=day.strftime('%Y%m%d'))
        elif isinstance(payload, list):
            parsed = payload
        else:
            raise ValueError('invalid TPEx response')
        for row in parsed:
            if str(row.get('Date', '')).replace('/', '').replace('-', '') != day.strftime('%Y%m%d'):
                raise ValueError('TPEx row date mismatch')
            rows.append((str(row.get('SecuritiesCompanyCode', row.get('Code', ''))).strip(),
                         row.get('TransactionAmount', row.get('Amount'))))
    else:
        raise ValueError('invalid venue')
    grouped = {symbol: [] for symbol in symbols}
    for symbol, amount in rows:
        if symbol in grouped:
            grouped[symbol].append(amount)
    valid, pending = {}, {}
    for symbol, values in grouped.items():
        amount = parse_integer(values[0]) if len(values) == 1 else None
        if amount is not None:
            valid[symbol] = amount
        else:
            pending[symbol] = 'missing_or_ambiguous_row' if len(values) != 1 else 'invalid_amount'
    return valid, pending


def parse_opens(raw: bytes, *, venue: str, day: date, symbols: list[str]) -> tuple[dict, dict]:
    payload = json.loads(raw.decode('utf-8-sig'))
    if venue == 'twse':
        if not isinstance(payload, dict) or payload.get('stat') != 'OK' or str(payload.get('date')) != day.strftime('%Y%m%d'):
            raise ValueError('TWSE response status or date mismatch')
        tables = [table for table in payload.get('tables', []) if isinstance(table, dict)
                  and {'證券代號', '開盤價'} <= set(table.get('fields', []))]
        if len(tables) != 1 or len(tables[0]['fields']) != len(set(tables[0]['fields'])):
            raise ValueError('TWSE stock table missing or ambiguous')
        rows = [dict(zip(tables[0]['fields'], values, strict=True)) for values in tables[0]['data']]
        pairs = [(str(row['證券代號']).strip(), row['開盤價']) for row in rows]
    elif venue == 'tpex':
        if isinstance(payload, dict):
            if str(payload.get('stat', '')).lower() != 'ok' or str(payload.get('date')) != day.strftime('%Y%m%d'):
                raise ValueError('TPEx response status or date mismatch')
            rows = _rows_from_after_trading_response(payload, fallback_date=day.strftime('%Y%m%d'))
        elif isinstance(payload, list):
            rows = payload
        else:
            raise ValueError('invalid TPEx response')
        if any(str(row.get('Date', '')).replace('/', '').replace('-', '') != day.strftime('%Y%m%d') for row in rows):
            raise ValueError('TPEx row date mismatch')
        pairs = [(str(row.get('SecuritiesCompanyCode', row.get('Code', ''))).strip(), row.get('Open')) for row in rows]
    else:
        raise ValueError('invalid venue')
    grouped = {symbol: [] for symbol in symbols}
    for symbol, value in pairs:
        if symbol in grouped:
            grouped[symbol].append(value)
    valid, pending = {}, {}
    for symbol, values in grouped.items():
        if len(values) != 1:
            pending[symbol] = 'missing_or_ambiguous_row'
            continue
        try:
            text = str(values[0]).strip()
            if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?', text):
                raise InvalidOperation
            value = Decimal(text.replace(',', ''))
            if not value.is_finite() or value <= 0:
                raise InvalidOperation
            valid[symbol] = value
        except InvalidOperation:
            pending[symbol] = 'invalid_open'
    return valid, pending


def parse_bars(raw: bytes, *, venue: str, day: date, symbols: list[str]) -> tuple[dict, dict]:
    """解析官方原始價量候選；缺列、無效或歧義不能補成零。"""
    from ml_module.research_causal_price_features import PriceBar

    payload = json.loads(raw.decode('utf-8-sig'))
    if venue == 'twse':
        fields_needed = {'證券代號', '最高價', '最低價', '收盤價', '成交股數', '成交金額'}
        if not isinstance(payload, dict) or payload.get('stat') != 'OK' or str(payload.get('date')) != day.strftime('%Y%m%d'):
            raise ValueError('TWSE response status or date mismatch')
        tables = [t for t in payload.get('tables', []) if isinstance(t, dict) and fields_needed <= set(t.get('fields', []))]
        if len(tables) != 1 or len(tables[0]['fields']) != len(set(tables[0]['fields'])):
            raise ValueError('TWSE stock table missing or ambiguous')
        rows = [dict(zip(tables[0]['fields'], values, strict=True)) for values in tables[0]['data']]
        pairs = [(str(r['證券代號']).strip(), (r['最高價'], r['最低價'], r['收盤價'], r['成交股數'], r['成交金額'])) for r in rows]
    elif venue == 'tpex':
        if isinstance(payload, dict):
            if str(payload.get('stat', '')).lower() != 'ok' or str(payload.get('date')) != day.strftime('%Y%m%d'):
                raise ValueError('TPEx response status or date mismatch')
            rows = _rows_from_after_trading_response(payload, fallback_date=day.strftime('%Y%m%d'))
        elif isinstance(payload, list):
            rows = payload
        else:
            raise ValueError('invalid TPEx response')
        if any(str(r.get('Date', '')).replace('/', '').replace('-', '') != day.strftime('%Y%m%d') for r in rows):
            raise ValueError('TPEx row date mismatch')
        pairs = [(str(r.get('SecuritiesCompanyCode', r.get('Code', ''))).strip(),
                  (r.get('High'), r.get('Low'), r.get('Close'), r.get('TradingShares'), r.get('TransactionAmount')))
                 for r in rows]
    else:
        raise ValueError('invalid venue')
    grouped = {symbol: [] for symbol in symbols}
    for symbol, values in pairs:
        if symbol in grouped:
            grouped[symbol].append(values)
    valid, pending = {}, {}
    for symbol, matches in grouped.items():
        if len(matches) != 1:
            pending[symbol] = 'missing_or_ambiguous_row'
            continue
        try:
            high, low, close, volume, amount = matches[0]
            decimals = []
            for value in (high, low, close):
                text = str(value).strip()
                if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?', text):
                    raise ValueError('invalid price')
                decimals.append(Decimal(text.replace(',', '')))
            vol, amt = parse_integer(volume), parse_integer(amount)
            if (vol is None or amt is None or not all(x.is_finite() and x > 0 for x in decimals)
                    or not decimals[1] <= decimals[2] <= decimals[0]):
                raise ValueError('invalid price or activity')
            valid[symbol] = PriceBar(*decimals, Decimal(vol), Decimal(amt))
        except (ValueError, InvalidOperation):
            pending[symbol] = 'invalid_bar'
    return valid, pending


def parse_quote_activity(raw: bytes, *, venue: str, day: date, symbols: list[str]) -> tuple[dict, dict]:
    """Classify invalid opens by reported share volume; no halt inference."""
    opens, missing = parse_opens(raw, venue=venue, day=day, symbols=symbols)
    payload = json.loads(raw.decode('utf-8-sig'))
    if venue == 'twse':
        tables = [table for table in payload.get('tables', []) if isinstance(table, dict)
                  and {'證券代號', '開盤價', '成交股數'} <= set(table.get('fields', []))]
        if len(tables) != 1 or len(tables[0]['fields']) != len(set(tables[0]['fields'])):
            raise ValueError('TWSE volume table missing or ambiguous')
        rows = [dict(zip(tables[0]['fields'], values, strict=True)) for values in tables[0]['data']]
        pairs = [(str(row['證券代號']).strip(), row['成交股數']) for row in rows]
    else:
        rows = (_rows_from_after_trading_response(payload, fallback_date=day.strftime('%Y%m%d'))
                if isinstance(payload, dict) else payload)
        pairs = [(str(row.get('SecuritiesCompanyCode', row.get('Code', ''))).strip(), row.get('TradingShares'))
                 for row in rows]
    grouped = {symbol: [] for symbol in symbols}
    for symbol, volume in pairs:
        if symbol in grouped:
            grouped[symbol].append(volume)
    result = {}
    for symbol in symbols:
        if symbol in opens:
            result[symbol] = 'valid_open'
        elif missing[symbol] != 'invalid_open' or len(grouped[symbol]) != 1:
            result[symbol] = 'missing_or_ambiguous_row'
        else:
            text = str(grouped[symbol][0]).strip()
            if re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)', text):
                result[symbol] = 'invalid_open_zero_volume' if int(text.replace(',', '')) == 0 else 'invalid_open_positive_volume'
            else:
                result[symbol] = 'invalid_open_unknown_volume'
    return result, {}


def _read(*, day: date, venue: str, symbols: list[str], known_at: datetime,
          roots: tuple[Path, ...], parser) -> dict:
    if (known_at.utcoffset() is None or not symbols or len(set(symbols)) != len(symbols)
            or any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols)):
        raise ValueError('invalid request')
    choices = [item for item in available_receipts(roots, venue=venue, day=day, cutoff=known_at) if item['raw_exists']]
    result = {'rows': {}, 'pending': {symbol: 'no_observed_custody' for symbol in symbols},
              'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
    if not choices:
        return result
    latest_at = max(datetime.fromisoformat(item['captured_at']) for item in choices)
    latest = [item for item in choices if datetime.fromisoformat(item['captured_at']) == latest_at]
    if len({item['raw_sha256'] for item in latest}) != 1:
        raise ValueError('ambiguous custody version at same clock')
    receipt_path = Path(latest[0]['receipt'])
    receipt_raw = receipt_path.read_bytes()
    receipt = tpex._verified_payload(receipt_raw, 'official-daily-price-response-capture.v1')
    if venue == 'tpex':
        tpex._verify_request_identity(receipt)
    else:
        requested, final = urlparse(receipt['requested_url']), urlparse(receipt['final_url'])
        params = receipt['request_parameters']
        if (requested.scheme != 'https' or requested.hostname != 'www.twse.com.tw'
                or final.scheme != 'https' or final.hostname != 'www.twse.com.tw'
                or requested.path != '/rwd/zh/afterTrading/MI_INDEX' or final.path != requested.path
                or params.get('date') != day.strftime('%Y%m%d') or str(params.get('type', '')).upper() != 'ALL'):
            raise ValueError('invalid TWSE request identity')
    path = (receipt_path.parent / receipt['raw_response_path']).resolve()
    if not path.is_relative_to(receipt_path.parent.resolve()):
        raise ValueError('raw path escapes custody')
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if receipt.get('raw_response_sha256') != 'sha256:' + digest or receipt.get('raw_response_bytes') != len(raw):
        raise ValueError('raw response hash or size mismatch')
    values, pending = parser(raw, venue=venue, day=day, symbols=symbols)
    result.update(rows=values, pending=pending, evidence={'captured_at': latest_at.isoformat(),
                  'receipt_sha256': hashlib.sha256(receipt_raw).hexdigest(), 'raw_sha256': digest})
    return result


def read_amounts(*, day: date, venue: str, symbols: list[str], known_at: datetime,
                 roots: tuple[Path, ...] = ROOTS) -> dict:
    return _read(day=day, venue=venue, symbols=symbols, known_at=known_at, roots=roots, parser=parse_amounts)


def read_opens(*, day: date, venue: str, symbols: list[str], known_at: datetime,
               roots: tuple[Path, ...] = ROOTS) -> dict:
    """回傳當時已保管官方開盤候選；不推定歷史首版、可成交或完整母體。"""
    return _read(day=day, venue=venue, symbols=symbols, known_at=known_at, roots=roots, parser=parse_opens)


def read_bars(*, day: date, venue: str, symbols: list[str], known_at: datetime,
              roots: tuple[Path, ...] = ROOTS) -> dict:
    """回傳原件時間與雜湊可核的候選價量，不授 PIT 資格。"""
    return _read(day=day, venue=venue, symbols=symbols, known_at=known_at, roots=roots, parser=parse_bars)


def read_quote_activity(*, day: date, venue: str, symbols: list[str], known_at: datetime,
                        roots: tuple[Path, ...] = ROOTS) -> dict:
    return _read(day=day, venue=venue, symbols=symbols, known_at=known_at, roots=roots, parser=parse_quote_activity)
