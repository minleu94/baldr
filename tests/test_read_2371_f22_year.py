from datetime import datetime
import hashlib
import json

import pytest

from scripts.research import read_2371_f22_year as module


@pytest.mark.skipif(not (module.OUT / 'receipt.json').exists(), reason='未保存本機索引原件')
def test_actual_index_respects_capture_clock():
    assert module.read_index(module.OUT, known_at=datetime.fromisoformat('2024-08-13T00:00:00+08:00')) is None
    result = module.read_index(module.OUT, known_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    assert result['rows'] == 12 and result['current_index_june_event_at'] == '2024-08-12T17:38:20+08:00'
    assert result['first_announcement_at'] is None and result['formal_pit'] is False


def test_future_payload_not_read(tmp_path, monkeypatch):
    receipt = {'symbol': '2371', 'year': 2024, 'radio_cm': '2', 'item': 'F22', 'http_status': 200,
               'formal_database_written': False, 'model_trained': False,
               'observed_at_utc': '2026-12-15T16:10:56+00:00'}
    raw = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(raw)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(raw).hexdigest())
    assert module.read_index(tmp_path, known_at=datetime.fromisoformat('2024-08-13T00:00:00+00:00')) is None
    with pytest.raises(ValueError, match='時區'):
        module.read_index(tmp_path, known_at=datetime(2024, 8, 13))
