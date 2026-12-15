"""唯讀 2024-01-24 封存官方行情，按封存完成時鐘保守放行。"""
from datetime import datetime, timedelta
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

from scripts.research.audit_tpex_20240124_revisions import ARCHIVE, ARCHIVE_SHA
from scripts.research.read_tpex_price_capture_asof import parse_raw_prices


def read_archived(path: Path, *, archive_sha256: str, symbols: list[str], known_at: datetime) -> dict:
    if known_at.utcoffset() is None or not symbols or len(set(symbols)) != len(symbols):
        raise ValueError('invalid scope')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != archive_sha256:
        raise ValueError('archive hash mismatch')
    with ZipFile(io.BytesIO(raw)) as z:
        manifest = json.loads(z.read('manifest.json'))
        completed = datetime.fromisoformat(manifest['created_at_utc'])
        if completed.utcoffset() is None or manifest.get('schema_version') != 'baldr.arena.2024_jan_price_gap_sources.v1':
            raise ValueError('invalid archive scope')
        available = completed + timedelta(seconds=1)
        result = {'day': '2024-01-24', 'known_at': known_at.isoformat(), 'rows': {}, 'pending': list(symbols),
                  'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                  'limitation': '封存完成時鐘不代表歷史首版、單位或可成交'}
        if known_at < available:
            return result
        receipts_raw = z.read('request_receipts.json')
        if hashlib.sha256(receipts_raw).hexdigest() != manifest['artifacts']['request_receipts.json']['sha256']:
            raise ValueError('request receipt hash mismatch')
        receipts = json.loads(receipts_raw)
        matches = [row for row in receipts if row.get('source') == 'tpex_no1430' and row.get('date') == '2024-01-24']
        if len(matches) != 1:
            raise ValueError('ambiguous source receipt')
        source = z.read('raw/tpex_no1430/2024-01-24.json')
    digest = hashlib.sha256(source).hexdigest()
    if digest != matches[0]['sha256'] or len(source) != matches[0]['bytes']:
        raise ValueError('source hash mismatch')
    values = parse_raw_prices(json.loads(source), day='2024-01-24', symbols=symbols)
    for symbol, (op, close) in values.items():
        result['rows'][symbol] = {'open_raw': str(op), 'close_raw': str(close),
                                  'observed_at': available.isoformat(), 'source_sha256': digest}
    result['pending'] = [symbol for symbol in symbols if symbol not in result['rows']]
    return result


def main():
    before = read_archived(ARCHIVE, archive_sha256=ARCHIVE_SHA, symbols=['3078'],
                           known_at=datetime.fromisoformat('2024-01-25T09:00:00+08:00'))
    after = read_archived(ARCHIVE, archive_sha256=ARCHIVE_SHA, symbols=['3078'],
                          known_at=datetime.fromisoformat('2026-12-14T21:20:00+08:00'))
    print(json.dumps({'historical': before, 'asof_20261214': after}, ensure_ascii=False))


if __name__ == '__main__':
    main()
