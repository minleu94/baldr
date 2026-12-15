from datetime import datetime
import hashlib
import json

import pytest

from scripts.research import read_2371_revenue_third_party as module


@pytest.mark.skipif(not (module.OUT / 'receipt.json').exists(), reason='未保存第三方文章原件')
def test_third_party_clue_is_not_available_before_capture():
    assert module.read_clue(module.OUT, known_at=datetime.fromisoformat('2024-07-11T09:00:00+08:00')) is None
    item = module.read_clue(module.OUT, known_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    assert item['reported_revenue_thousand_twd'] == 4931114
    assert item['formal_pit'] is False and item['promotion_eligible'] is False


def test_future_payload_is_not_read(tmp_path, monkeypatch):
    receipt = {'formal_database_written': False, 'model_trained': False,
               'observed_at_utc': '2026-12-15T16:14:09+00:00'}
    raw = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(raw)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(raw).hexdigest())
    assert module.read_clue(tmp_path, known_at=datetime.fromisoformat('2024-07-11T00:00:00+00:00')) is None
