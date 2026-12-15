from datetime import datetime, timedelta

import pytest

from scripts.research.read_5820_merger_notice import OUT, RECEIPT_SHA, read_notice


def test_observation_clock_and_raw_integrity(tmp_path):
    for name in ('receipt.json', 'notice.html'):
        (tmp_path / name).write_bytes((OUT / name).read_bytes())
    observed = datetime.fromisoformat('2026-12-15T19:44:50.669687+00:00')
    assert read_notice(tmp_path, receipt_sha256=RECEIPT_SHA, asof=observed - timedelta(microseconds=1)) is None
    notice = read_notice(tmp_path, receipt_sha256=RECEIPT_SHA, asof=observed)
    assert notice['terms']['gross_cash_per_share_twd'] == '11.71'
    assert notice['terms']['cash_payment_date'] is None
    body = tmp_path / 'notice.html'
    body.write_bytes(body.read_bytes() + b' ')
    with pytest.raises(ValueError, match='hash mismatch'):
        read_notice(tmp_path, receipt_sha256=RECEIPT_SHA, asof=observed)
