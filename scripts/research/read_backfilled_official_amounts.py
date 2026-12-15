"""讀取 11/16–17 官方原件綁定的事後補抓金額，嚴守實際擷取時鐘。"""
from datetime import date, datetime
import csv
import hashlib
import io
import json
from pathlib import Path
import re

from data_module import tpex_daily_price_publication as tpex
from data_module import twse_daily_price_publication as twse

DATA = Path('F:/Min/Python/Project/FA_Data')
OUTPUT = DATA / 'output'
SUMMARY = Path('output/tasks/nonml-public-data-completion-20261117/group1_20261116_1117_update_receipt.json')
SUMMARY_PIN = '9dbed7789b2e8d7c2f17e88e5075d43a0ad78140ac51cea19588093aa1686901'


def _descriptor(summary: dict, day: date, venue: str) -> tuple[dict, datetime]:
    if venue == 'twse':
        entries = [r for r in summary['twse_daily']['source_diagnostics'] if r['date'] == day.isoformat()]
        if len(entries) != 1 or entries[0]['outcome'] != 'success':
            raise ValueError('missing TWSE backfill receipt')
        custody, descriptor = entries[0]['source_custody'], entries[0]['row_projection_manifest']
    elif venue == 'tpex':
        entries = [r for r in summary['tpex_daily']['source_custody'] if r['source_date'] == day.isoformat()]
        if len(entries) != 1:
            raise ValueError('missing TPEx backfill receipt')
        custody, descriptor = entries[0], entries[0]['row_projection_manifest']
    else:
        raise ValueError('invalid venue')
    observed = datetime.fromisoformat(custody['captured_at'])
    if observed.utcoffset() is None or custody.get('status') != 'captured':
        raise ValueError('invalid custody clock')
    return descriptor, observed


def read_amounts(*, day: date, venue: str, symbols: list[str], known_at: datetime) -> dict:
    if (day not in (date(2026, 11, 16), date(2026, 11, 17)) or venue not in ('twse', 'tpex')
            or known_at.utcoffset() is None or not symbols or len(set(symbols)) != len(symbols)
            or any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols)):
        raise ValueError('invalid scope')
    raw_summary = SUMMARY.read_bytes()
    if hashlib.sha256(raw_summary).hexdigest() != SUMMARY_PIN:
        raise ValueError('backfill receipt hash mismatch')
    descriptor, observed = _descriptor(json.loads(raw_summary), day, venue)
    result = {'event_date': day.isoformat(), 'venue': venue, 'known_at': known_at.isoformat(),
              'rows': {}, 'pending': {symbol: 'not_captured_yet' for symbol in symbols},
              'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'limitation': '事後官方補抓僅能於實際擷取後使用；正式來源資格及歷史首版未驗'}
    if observed > known_at:
        return result
    if venue == 'twse':
        manifest = twse._load_projection_manifest(output_root=OUTPUT, data_root=DATA, descriptor=descriptor)
        csv_path = (DATA / manifest['csv_relative_path']).resolve()
        if not csv_path.is_relative_to(DATA.resolve()):
            raise ValueError('csv path escapes data root')
        csv_raw = csv_path.read_bytes()
        if 'sha256:' + hashlib.sha256(csv_raw).hexdigest() != manifest['csv_sha256']:
            raise ValueError('csv changed after validation')
        rows = list(csv.DictReader(io.StringIO(csv_raw.decode('utf-8-sig'), newline='')))
    else:
        manifest, rows = tpex._verify_download_manifest(output_root=OUTPUT, data_root=DATA, descriptor=descriptor)
    manifest_observed = datetime.fromisoformat(manifest['observed_at'])
    if manifest_observed.utcoffset() is None or manifest_observed != observed or manifest_observed > known_at:
        raise ValueError('validated source clock mismatch')
    grouped = {symbol: [] for symbol in symbols}
    for row in rows:
        symbol = str(row['證券代號']).strip()
        if symbol in grouped:
            grouped[symbol].append(str(row['成交金額']).strip())
    for symbol, values in grouped.items():
        if len(values) != 1:
            result['pending'][symbol] = 'missing_or_ambiguous_row'
        elif not re.fullmatch(r'[0-9]+', values[0]) or int(values[0]) <= 0:
            result['pending'][symbol] = 'invalid_amount'
        else:
            result['rows'][symbol] = {'amount_raw_twd': int(values[0])}
            del result['pending'][symbol]
    result['evidence'] = {'observed_at': observed.isoformat(), 'summary_sha256': SUMMARY_PIN,
                          'projection_sha256': descriptor['sha256'], 'raw_response_sha256': manifest['raw_response_sha256']}
    return result
