from datetime import datetime
import hashlib
import json

import pytest

from scripts.research import read_2371_f22_search as module


@pytest.mark.skipif(not (module.OUT / 'receipt.json').exists(), reason='未保存本機搜尋原件')
def test_actual_capture_respects_clock_and_reports_server_filter():
    assert module.read_search(module.OUT, known_at=datetime.fromisoformat('2024-07-11T00:00:00+08:00')) is None
    result = module.read_search(module.OUT, known_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    assert result['rows'] == 375 and result['matching_2371'] == 0 and result['other_company_rows'] == 375


def test_future_payload_is_not_read(tmp_path, monkeypatch):
    receipt = {'request': {'start': '1130710', 'end': '1130710', 'co_id': '2371', 'market': 'sii', 'item': 'F22'},
               'formal_database_written': False, 'model_trained': False,
               'observed_at_utc': '2026-12-15T16:04:45+00:00'}
    raw = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(raw)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(raw).hexdigest())
    assert module.read_search(tmp_path, known_at=datetime.fromisoformat('2024-07-11T00:00:00+00:00')) is None
    with pytest.raises(ValueError, match='時區'):
        module.read_search(tmp_path, known_at=datetime(2024, 7, 11))
