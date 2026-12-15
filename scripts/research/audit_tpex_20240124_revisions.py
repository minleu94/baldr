"""比較兩次官方日行情回應，僅驗目標鍵，不推定歷史首版。"""
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

from scripts.research.audit_warmup_corporate_pause_leads import INPUT, INPUT_SHA256
from scripts.research.capture_tpex_20220504_prices import analyze
from scripts.research.probe_tpex_recovered_prices_asof import BATCH, PINS

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / 'output/arena_2024_jan_price_gap_sources_20261111_v1/arena_2024_jan_price_gap_sources_v1.zip'
ARCHIVE_SHA = '7cd369bf5ed9ed7e70a97d9e237b8b8c70db8b9cd69051858efc79a8b534e75a'
FIELDS = ('開盤', '最高', '最低', '收盤', '成交股數', '成交金額(元)')


def extract(doc, symbols):
    analyze(doc, symbols, day='2024-01-24')
    table = next(t for t in doc['tables'] if '代號' in [str(f).strip() for f in t.get('fields', [])]
                 and t.get('data'))
    fields = [str(f).strip() for f in table['fields']]
    indices = [fields.index(field) for field in FIELDS]
    result = {}
    for row in table['data']:
        symbol = row[fields.index('代號')].strip()
        if symbol in symbols:
            if symbol in result:
                raise ValueError('duplicate symbol')
            result[symbol] = tuple(Decimal(str(row[i]).replace(',', '')) for i in indices)
    return result


def main():
    audit_raw = INPUT.read_bytes()
    if hashlib.sha256(audit_raw).hexdigest() != INPUT_SHA256:
        raise ValueError('missing-key source changed')
    symbols = sorted(row['symbol'] for row in json.loads(audit_raw)['keys'] if row['day'] == '2024-01-24')
    old_archive = ARCHIVE.read_bytes()
    if hashlib.sha256(old_archive).hexdigest() != ARCHIVE_SHA:
        raise ValueError('archive hash mismatch')
    with ZipFile(io.BytesIO(old_archive)) as z:
        manifest = json.loads(z.read('manifest.json'))
        receipts = json.loads(z.read('request_receipts.json'))
        old_raw = z.read('raw/tpex_no1430/2024-01-24.json')
    old = next(row for row in receipts if row['source'] == 'tpex_no1430' and row['date'] == '2024-01-24')
    if hashlib.sha256(old_raw).hexdigest() != old['sha256']:
        raise ValueError('old source hash mismatch')
    new_receipt_raw = (BATCH / 'capture_receipt.json').read_bytes()
    if hashlib.sha256(new_receipt_raw).hexdigest() != PINS[BATCH]:
        raise ValueError('new receipt hash mismatch')
    new = next(row for row in json.loads(new_receipt_raw)['reports'] if row['requested_date'] == '2024-01-24')
    new_raw = (BATCH / new['file']).read_bytes()
    if hashlib.sha256(new_raw).hexdigest() != new['sha256']:
        raise ValueError('new source hash mismatch')
    left, right = extract(json.loads(old_raw), symbols), extract(json.loads(new_raw), symbols)
    if set(left) != set(symbols) or set(right) != set(symbols):
        raise ValueError('target coverage mismatch')
    conflicts = [{'symbol': symbol, 'field': field} for symbol in symbols for i, field in enumerate(FIELDS)
                 if left[symbol][i] != right[symbol][i]]
    created = datetime.fromisoformat(manifest['created_at_utc']) + timedelta(seconds=1)
    print(json.dumps({'symbols': len(symbols), 'fields': list(FIELDS), 'compared_cells': len(symbols) * len(FIELDS),
                      'conflicts': conflicts, 'old_sha256': old['sha256'], 'new_sha256': new['sha256'],
                      'old_archive_known_by': created.isoformat(), 'new_observed_at': new['observed_at_utc'],
                      'anchor_count': manifest['counts']['tpex_anchor_20240123_checked'],
                      'anchor_mismatches': manifest['counts']['tpex_anchor_mismatches'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['兩次事後相同不證明 2024 當時版本或可成交',
                                      '相鄰日 anchor 為封存報告聲明，本次未重讀 v12 資料']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
