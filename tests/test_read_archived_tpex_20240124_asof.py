from datetime import datetime
import hashlib
import json
from zipfile import ZipFile

from scripts.research.read_archived_tpex_20240124_asof import read_archived


def test_archive_completion_time_prevents_historical_backfill(tmp_path):
    doc = {'stat': 'ok', 'date': '20240124', 'tables': [{'date': '113/01/24',
           'fields': ['代號', '開盤', '最高', '最低', '收盤', '成交股數', '成交金額(元)'],
           'data': [['3078', '10', '11', '9', '10', '100', '1000'],
                    ['paused', '----', '----', '----', '----', '0', '0']]}]}
    raw = json.dumps(doc, ensure_ascii=False).encode()
    receipts = json.dumps([{'source': 'tpex_no1430', 'date': '2024-01-24',
                            'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}]).encode()
    manifest = {'schema_version': 'baldr.arena.2024_jan_price_gap_sources.v1',
                'created_at_utc': '2026-11-11T21:28:01+00:00',
                'artifacts': {'request_receipts.json': {'sha256': hashlib.sha256(receipts).hexdigest()}}}
    path = tmp_path / 'sample.zip'
    with ZipFile(path, 'w') as z:
        z.writestr('manifest.json', json.dumps(manifest))
        z.writestr('request_receipts.json', receipts)
        z.writestr('raw/tpex_no1430/2024-01-24.json', raw)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    args = {'archive_sha256': digest, 'symbols': ['3078', 'paused']}
    assert not read_archived(path, **args, known_at=datetime.fromisoformat('2026-11-11T21:28:01+00:00'))['rows']
    after = read_archived(path, **args, known_at=datetime.fromisoformat('2026-11-11T21:28:02+00:00'))
    assert after['rows']['3078']['open_raw'] == '10' and after['pending'] == ['paused']
