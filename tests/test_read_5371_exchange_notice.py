import hashlib
import json
from datetime import datetime

import pytest
from scripts.research import read_5371_exchange_notice as module


def test_observed_clock_and_source_hash(tmp_path, monkeypatch):
    raw = ('發文日期：中華民國115年08月28日 證券代號：3718 證券代號：5371 '
           '以1股換1股之換股比率 股份轉換基準日(115年9月3日)').encode()
    receipt = {'observed_at_utc': '2026-12-15T15:10:15+00:00', 'bytes': len(raw),
               'sha256': hashlib.sha256(raw).hexdigest(), 'url': 'https://example.test'}
    receipt_raw = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(receipt_raw)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(receipt_raw).hexdigest())
    before = datetime.fromisoformat('2026-09-03T09:00:00+08:00')
    assert module.read_notice(tmp_path, known_at=before) is None
    (tmp_path / 'source.html').write_bytes(raw)
    after = datetime.fromisoformat('2026-12-16T00:00:00+08:00')
    item = module.read_notice(tmp_path, known_at=after)
    assert item['ratio'] == [1, 1] and not item['formal_pit']
    (tmp_path / 'source.html').write_bytes(raw + b'x')
    with pytest.raises(ValueError, match='source hash'):
        module.read_notice(tmp_path, known_at=after)
