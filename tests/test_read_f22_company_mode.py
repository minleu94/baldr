from datetime import datetime
import hashlib
import json

import pytest

from scripts.research import read_f22_company_mode as module


@pytest.mark.skipif(not (module.OUT / 'receipt.json').exists(), reason='未保存本機搜尋原件')
def test_company_mode_control_and_capture_clock():
    assert module.read_search(module.OUT, known_at=datetime.fromisoformat('2024-07-11T00:00:00+08:00')) is None
    result = module.read_search(module.OUT, known_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    assert result['target_count'] == 0 and result['control_count'] == 1


def test_future_source_not_read(tmp_path, monkeypatch):
    item = lambda symbol, start, end: {'symbol': symbol, 'start': start, 'end': end,
                                      'observed_at_utc': '2026-12-15T16:07:29+00:00'}
    receipt = {'mode': 'company', 'radio_cm': '2', 'item': 'F22', 'formal_database_written': False,
               'model_trained': False, 'items': [item('2371', '1130701', '1130731'),
                                                item('6589', '1130710', '1130710')]}
    raw = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(raw)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(raw).hexdigest())
    assert module.read_search(tmp_path, known_at=datetime.fromisoformat('2024-07-11T00:00:00+00:00')) is None
    with pytest.raises(ValueError, match='時區'):
        module.read_search(tmp_path, known_at=datetime(2024, 7, 11))
