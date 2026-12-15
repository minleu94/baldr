from datetime import datetime
import hashlib
import json

import pytest

from scripts.research import read_8249_reduction_notice as module


@pytest.mark.skipif(not (module.OUT / 'receipt.json').exists(), reason='未保存本機事後原件')
def test_actual_notice_and_clock():
    assert module.read_notice(module.OUT, known_at=datetime.fromisoformat('2024-10-21T09:00:00+08:00')) is None
    result = module.read_notice(module.OUT, known_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    assert (result['new_shares_numerator'], result['old_shares_denominator']) == (900, 1000)
    assert result['gross_cash_twd_per_old_share'] == '1' and result['actual_cash_received_at'] is None


def test_future_is_not_read_and_tampering_rejected(tmp_path, monkeypatch):
    receipt = {'symbol': '8249', 'formal_database_written': False, 'model_trained': False,
               'items': [{'name': 'detail-20240813.html', 'spoke_date': '20240813', 'spoke_time': '150718',
                          'seq_no': '1', 'observed_at_utc': '2026-12-15T15:29:46+00:00',
                          'bytes': 3, 'sha256': hashlib.sha256(b'abc').hexdigest()}]}
    raw = json.dumps(receipt).encode()
    (tmp_path / 'receipt.json').write_bytes(raw)
    monkeypatch.setattr(module, 'RECEIPT_SHA', hashlib.sha256(raw).hexdigest())
    assert module.read_notice(tmp_path, known_at=datetime.fromisoformat('2024-10-21T09:00:00+08:00')) is None
    (tmp_path / 'detail-20240813.html').write_bytes(b'bad')
    with pytest.raises(ValueError, match='原件雜湊'):
        module.read_notice(tmp_path, known_at=datetime.fromisoformat('2026-12-16T00:00:00+00:00'))
    with pytest.raises(ValueError, match='時區'):
        module.read_notice(tmp_path, known_at=datetime(2026, 12, 16))
