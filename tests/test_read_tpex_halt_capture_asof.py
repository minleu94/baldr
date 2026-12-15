from datetime import datetime
import hashlib
import json
from zipfile import ZipFile

import pytest

from scripts.research.read_tpex_halt_capture_asof import read_events, to_trading_events
from ml_module.research_tradability_events import observed_status


def test_events_only_after_capture_and_valid_hash(tmp_path):
    fields = ['有價證券類別', '有價證券代號', '暫停交易日期', '暫停交易時間', '恢復交易日期', '恢復交易時間']
    doc = {'stat': 'ok', 'date': '2023', 'tables': [{'fields': fields,
            'data': [['上櫃股票', '5478', '112/12/21', '8:00', '-', '-']]}]}
    raw = json.dumps(doc, ensure_ascii=False).encode()
    name = 'raw/tpex_sprc_historical_2023.json'
    archive_path = tmp_path / 'archive.zip'
    with ZipFile(archive_path, 'w') as z:
        z.writestr(name, raw)
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    receipt = {'archive_sha256': digest, 'archive_path': 'archive.zip', 'formal_database_written': False,
               'model_trained': False, 'requests': [{'raw_path': name, 'capture_status': 'captured_http_200',
               'finished_at_utc': '2026-11-09T13:27:30+00:00', 'sha256': hashlib.sha256(raw).hexdigest(),
               'received_bytes': len(raw)}]}
    receipt_raw = json.dumps(receipt).encode()
    (tmp_path / 'capture_receipt.json').write_bytes(receipt_raw)
    args = dict(receipt_sha256=hashlib.sha256(receipt_raw).hexdigest(), archive_sha256=digest, year=2023, symbol='5478')
    assert read_events(tmp_path, **args, asof=datetime.fromisoformat('2023-12-21T09:00:00+08:00')) == []
    rows = read_events(tmp_path, **args, asof=datetime.fromisoformat('2026-11-09T13:27:30+00:00'))
    assert rows[0]['halt_date_raw'] == '112/12/21' and rows[0]['formal_pit'] is False
    events = to_trading_events(rows)
    assert events[0].effective_at.isoformat() == '2023-12-21T08:00:00+08:00'
    assert observed_status('5478', 'TPEx', datetime.fromisoformat('2023-12-21T09:00:00+08:00'), events) == 'unknown'
    with pytest.raises(ValueError, match='receipt hash'):
        read_events(tmp_path, **{**args, 'receipt_sha256': '0' * 64}, asof=datetime.fromisoformat('2026-12-01T00:00:00+00:00'))
