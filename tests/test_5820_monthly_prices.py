from datetime import datetime, timedelta

import pytest

from scripts.research.read_5820_monthly_prices import OUT, RECEIPT_SHA, read_month


def test_quote_receipt_asof_and_integrity(tmp_path):
    for name in ('receipt.json', '2022-09.json', '2022-10.json'):
        (tmp_path / name).write_bytes((OUT / name).read_bytes())
    observed = datetime.fromisoformat('2026-12-15T19:50:39.427762+00:00')
    assert not read_month(tmp_path, month='2022-10', receipt_sha256=RECEIPT_SHA,
                          asof=observed - timedelta(microseconds=1))['observed']
    result = read_month(tmp_path, month='2022-10', receipt_sha256=RECEIPT_SHA, asof=observed)
    assert result['source_code'] == '5820' and len(result['rows']) == 12
    path = tmp_path / '2022-10.json'
    path.write_bytes(path.read_bytes() + b' ')
    with pytest.raises(ValueError, match='hash mismatch'):
        read_month(tmp_path, month='2022-10', receipt_sha256=RECEIPT_SHA, asof=observed)
