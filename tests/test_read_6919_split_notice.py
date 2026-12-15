from datetime import datetime
import hashlib
import json

import pytest

from scripts.research import read_6919_split_notice as module


@pytest.mark.skipif(not (module.OUT / 'receipt.json').exists(), reason='未保存本機事後原件')
def test_actual_notice_keeps_capture_clock():
    before = datetime.fromisoformat('2025-07-21T09:00:00+08:00')
    after = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    assert module.read_notice(module.OUT, known_at=before) is None
    result = module.read_notice(module.OUT, known_at=after)
    assert result['aggregate_ratio'] == [10, 1]
    assert not result['individual_exchange_terms_verified'] and result['cash_terms'] is None


def test_future_source_not_read_and_tampering_rejected(tmp_path, monkeypatch):
    receipt = {'symbol': '6919', 'formal_database_written': False, 'model_trained': False,
               'items': [{'name': 'detail-2.html', 'spoke_date': '20250626', 'spoke_time': '154526',
                          'seq_no': '2', 'observed_at_utc': '2026-12-15T15:27:58+00:00',
                          'bytes': 3, 'sha256': hashlib.sha256(b'abc').hexdigest()}]}
    raw = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(raw)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(raw).hexdigest())
    assert module.read_notice(tmp_path, known_at=datetime.fromisoformat('2025-07-21T09:00:00+08:00')) is None
    (tmp_path / 'detail-2.html').write_bytes(b'bad')
    with pytest.raises(ValueError, match='原件雜湊'):
        module.read_notice(tmp_path, known_at=datetime.fromisoformat('2026-12-16T00:00:00+00:00'))
    with pytest.raises(ValueError, match='時區'):
        module.read_notice(tmp_path, known_at=datetime(2026, 12, 16))
