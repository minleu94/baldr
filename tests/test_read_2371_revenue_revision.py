from datetime import datetime
import hashlib
import json

import pytest

from scripts.research import read_2371_revenue_revision as module


@pytest.mark.skipif(not (module.OUT / 'receipt.json').exists(), reason='未保存本機事後原件')
def test_revision_only_visible_after_capture():
    assert module.read_revision(module.OUT, known_at=datetime.fromisoformat('2024-08-13T09:00:00+08:00')) is None
    result = module.read_revision(module.OUT, known_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    assert result['before_value'] - result['after_value'] == 166444
    assert result['prior_version_available_at'] is None and result['formal_pit'] is False


def test_future_source_not_read_and_hash_mismatch_rejected(tmp_path, monkeypatch):
    item = {'name': 'detail.html', 'spoke_date': '20240812', 'spoke_time': '173251', 'seq_no': '2',
            'observed_at_utc': '2026-12-15T15:58:24+00:00', 'bytes': 3, 'sha256': hashlib.sha256(b'abc').hexdigest()}
    receipt = {'symbol': '2371', 'formal_database_written': False, 'model_trained': False, 'items': [item]}
    raw = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(raw)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(raw).hexdigest())
    assert module.read_revision(tmp_path, known_at=datetime.fromisoformat('2024-08-13T00:00:00+00:00')) is None
    (tmp_path / 'detail.html').write_bytes(b'bad')
    with pytest.raises(ValueError, match='原件雜湊'):
        module.read_revision(tmp_path, known_at=datetime.fromisoformat('2026-12-16T00:00:00+00:00'))
    with pytest.raises(ValueError, match='時區'):
        module.read_revision(tmp_path, known_at=datetime(2026, 12, 16))
