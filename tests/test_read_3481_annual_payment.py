from datetime import datetime, timedelta
import hashlib
import json

import pytest

from scripts.research.capture_3481_issuer_annual_report import URL
from scripts.research.read_3481_annual_payment import read_report


def test_issuer_report_is_asof_gated_and_not_account_receipt(tmp_path):
    pdf = b'%PDF-synthetic'
    (tmp_path / '2023_annual.pdf').write_bytes(pdf)
    stamp = datetime.fromisoformat('2026-12-15T12:00:00+00:00')
    doc = {'schema': 'baldr.issuer-annual-capture.v1', 'symbol': '3481', 'year': 2023,
           'url': URL, 'file': '2023_annual.pdf', 'bytes': len(pdf), 'sha256': hashlib.sha256(pdf).hexdigest(),
           'observed_at_utc': stamp.isoformat(), 'candidate_only': True, 'formal_pit': False,
           'promotion_eligible': False}
    raw = json.dumps(doc).encode()
    (tmp_path / 'capture_receipt.json').write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    assert read_report(tmp_path, digest, stamp - timedelta(microseconds=1)) is None
    result = read_report(tmp_path, digest, stamp)
    assert result['issuer_reported_refund_date'] == '2023-09-01' and result['issuer_reported_completed']
    assert result['account_received_at'] is None and result['cash_payable_at'] is None
    (tmp_path / '2023_annual.pdf').write_bytes(b'%PDF-changed')
    with pytest.raises(ValueError, match='report hash mismatch'):
        read_report(tmp_path, digest, stamp)
