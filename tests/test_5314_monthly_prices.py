from datetime import datetime, timedelta

import pytest

from scripts.research.capture_5314_monthly_prices import OUT
from scripts.research.read_5314_monthly_prices import RECEIPT_SHA, read_month


def test_quote_identity_clock_and_hash(tmp_path):
    for name in ('receipt.json', '2025-02.json', '2025-03.json'):
        (tmp_path / name).write_bytes((OUT / name).read_bytes())
    observed = datetime.fromisoformat('2026-12-15T19:38:22.761956+00:00')
    assert not read_month(tmp_path, month='2025-02', receipt_sha256=RECEIPT_SHA,
                          asof=observed - timedelta(microseconds=1))['observed']
    result = read_month(tmp_path, month='2025-02', receipt_sha256=RECEIPT_SHA, asof=observed)
    assert result['source_code'] == '5314' and len(result['rows']) == 7
    path = tmp_path / '2025-02.json'
    path.write_bytes(path.read_bytes() + b' ')
    with pytest.raises(ValueError, match='hash mismatch'):
        read_month(tmp_path, month='2025-02', receipt_sha256=RECEIPT_SHA, asof=observed)
