from datetime import datetime
import hashlib
import json

import pytest

from ml_module.research_tradability_events import observed_status
from scripts.research import read_5371_stop_notice as module


@pytest.mark.skipif(not (module.OUT / 'receipt.json').exists(), reason='local retrospective capture unavailable')
def test_captured_notice_keeps_observation_clock():
    before = datetime.fromisoformat('2026-08-24T10:00:00+08:00')
    after = datetime.fromisoformat('2026-12-16T10:00:00+08:00')
    assert module.read_stop_notice(module.OUT, known_at=before) is None
    event = module.read_stop_notice(module.OUT, known_at=after)
    assert event is not None and event.symbol == '5371'
    assert event.effective_at.isoformat() == '2026-08-24T00:00:00+08:00'
    assert observed_status('5371', 'TPEx', before, [event]) == 'unknown'
    assert observed_status('5371', 'TPEx', after, [event]) == 'suspended'


def test_valid_isolated_notice(tmp_path, monkeypatch):
    html = ('發文日期：中華民國115年08月04日 停止股票櫃檯買賣日期：自115年8月24日起 '
            '股份轉換基準日：115年9月3日 有價證券種類：普通股股票 中光電(5371)').encode()
    receipt = {'observed_at_utc': '2026-12-15T15:14:26+00:00', 'formal_database_written': False,
               'model_trained': False, 'bytes': len(html), 'sha256': hashlib.sha256(html).hexdigest()}
    serialized = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(serialized)
    (tmp_path / 'source.html').write_bytes(html)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(serialized).hexdigest())
    event = module.read_stop_notice(tmp_path, known_at=datetime.fromisoformat('2026-12-16T00:00:00+00:00'))
    assert event.effective_at.isoformat() == '2026-08-24T00:00:00+08:00'
    assert event.available_at.isoformat() == '2026-12-15T15:14:26+00:00'


def test_future_source_is_not_read_and_tampering_fails(tmp_path, monkeypatch):
    raw = b'wrong source'
    receipt = {'observed_at_utc': '2026-12-15T15:14:26+00:00', 'formal_database_written': False,
               'model_trained': False, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
    serialized = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(serialized)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(serialized).hexdigest())
    assert module.read_stop_notice(tmp_path, known_at=datetime.fromisoformat('2026-09-01T00:00:00+00:00')) is None
    (tmp_path / 'source.html').write_bytes(b'tampered')
    with pytest.raises(ValueError, match='source hash'):
        module.read_stop_notice(tmp_path, known_at=datetime.fromisoformat('2026-12-16T00:00:00+00:00'))
    (tmp_path / 'source.html').write_bytes(raw)
    with pytest.raises(ValueError, match='terms mismatch'):
        module.read_stop_notice(tmp_path, known_at=datetime.fromisoformat('2026-12-16T00:00:00+00:00'))
    with pytest.raises(ValueError, match='timezone'):
        module.read_stop_notice(tmp_path, known_at=datetime(2026, 12, 16))
