"""以已保存 gate 時鐘及雜湊讀取隔離行情候選，不賦予正式資格。"""
from datetime import date, datetime, timedelta, timezone
import csv
import hashlib
import io
import json
from pathlib import Path, PureWindowsPath
import re

TAIPEI = timezone(timedelta(hours=8))


def read_amounts(receipt_path: Path, *, receipt_sha256: str, data_root: Path, day: date,
                 venue: str, symbols: list[str], known_at: datetime) -> dict:
    if (venue not in ('twse', 'tpex') or type(day) is not date or known_at.utcoffset() is None
            or not symbols or any(not isinstance(s, str) or not s.strip() for s in symbols)
            or len(set(symbols)) != len(symbols) or not re.fullmatch(r'[0-9a-f]{64}', receipt_sha256)):
        raise ValueError('invalid scope')
    raw_receipt = receipt_path.read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != receipt_sha256:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(raw_receipt)
    observed = datetime.fromisoformat(receipt['observed_at'])
    if (receipt.get('schema_version') != 'paper-execution-dependency-gate.v1'
            or receipt.get('target_date') != day.isoformat() or observed.utcoffset() is None
            or observed.astimezone(TAIPEI).date() != day or receipt.get('query_only') is not True):
        raise ValueError('invalid receipt scope or clock')
    result = {'event_date': day.isoformat(), 'venue': venue, 'known_at': known_at.isoformat(),
              'rows': {}, 'pending': {symbol: 'receipt_not_yet_observed' for symbol in symbols},
              'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'limitation': '收據及現存檔相符不證官方原件、完整母體、身分、可交易性或正式 PIT'}
    if observed > known_at:
        return result
    if receipt.get('status') not in ('ready', 'ready_with_warnings') or receipt.get('ready') is not True:
        result['pending'] = {symbol: 'gate_not_ready' for symbol in symbols}
        return result
    folder = 'daily_price' if venue == 'twse' else 'daily_price_tpex'
    name = day.strftime('%Y%m%d') + '.csv'
    items = [item for item in receipt.get('source_files', [])
             if PureWindowsPath(item['path']).parent.name == folder and PureWindowsPath(item['path']).name == name]
    if len(items) != 1:
        raise ValueError('missing or ambiguous source evidence')
    source = (data_root / folder / name).resolve()
    if not source.is_relative_to(data_root.resolve()):
        raise ValueError('source escapes root')
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if items[0].get('sha256') != 'sha256:' + digest or items[0].get('size_bytes') != len(raw):
        raise ValueError('source file changed')
    stream = io.StringIO(raw.decode('utf-8-sig'), newline='')
    reader = csv.DictReader(stream)
    if (reader.fieldnames is None or len(set(reader.fieldnames)) != len(reader.fieldnames)
            or not {'證券代號', '成交金額'} <= set(reader.fieldnames)
            or venue == 'tpex' and '日期' not in reader.fieldnames):
        raise ValueError('unexpected source schema')
    grouped = {symbol: [] for symbol in symbols}
    for row in reader:
        if venue == 'tpex' and row['日期'] != day.strftime('%Y%m%d'):
            raise ValueError('source date mismatch')
        symbol = row['證券代號'].strip()
        if symbol in grouped:
            grouped[symbol].append(row['成交金額'].strip())
    result['evidence'] = {'observed_at': observed.isoformat(), 'receipt_sha256': receipt_sha256,
                          'source_sha256': digest, 'gate_status': receipt['status']}
    for symbol, matches in grouped.items():
        if len(matches) != 1:
            result['pending'][symbol] = 'missing_source_row' if not matches else 'ambiguous_source_row'
        elif not re.fullmatch(r'[0-9]+', matches[0]) or int(matches[0]) <= 0:
            result['pending'][symbol] = 'invalid_amount'
        else:
            result['rows'][symbol] = {'amount_raw_twd': int(matches[0])}
            del result['pending'][symbol]
    return result
