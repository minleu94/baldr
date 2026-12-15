from datetime import datetime, timedelta

import pytest

from scripts.research.capture_5314_official_notice import OUT
from scripts.research.read_5314_official_notice import RECEIPT_SHA, read_notice


def test_notice_observation_clock_and_original_integrity(tmp_path):
    raw = (OUT / 'notice.html').read_bytes()
    receipt = (OUT / 'receipt.json').read_bytes()
    (tmp_path / 'notice.html').write_bytes(raw)
    (tmp_path / 'receipt.json').write_bytes(receipt)
    observed = datetime.fromisoformat('2026-12-15T19:36:11.047206+00:00')
    assert read_notice(tmp_path, receipt_sha256=RECEIPT_SHA, asof=observed - timedelta(microseconds=1)) is None
    result = read_notice(tmp_path, receipt_sha256=RECEIPT_SHA, asof=observed)
    assert result['terms']['new_shares_per_old'] == 20
    assert result['terms']['delivery_date'] == '2025-03-31'
    assert result['terms']['cash_terms'] is None and result['formal_pit'] is False
    (tmp_path / 'notice.html').write_bytes(raw + b' ')
    with pytest.raises(ValueError, match='hash mismatch'):
        read_notice(tmp_path, receipt_sha256=RECEIPT_SHA, asof=observed)
