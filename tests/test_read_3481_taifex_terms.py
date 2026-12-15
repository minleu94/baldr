from datetime import datetime, timedelta
import hashlib
import json

import pytest

from scripts.research.capture_3481_taifex_terms import SOURCES
from scripts.research.read_3481_taifex_terms import read_terms


def test_terms_use_real_capture_clock_and_require_intact_sources(tmp_path):
    entries = []
    for i, (year, url) in enumerate(SOURCES):
        raw = b'%PDF-' + year.encode()
        (tmp_path / f'{year}.pdf').write_bytes(raw)
        entries.append({'year': year, 'url': url, 'file': f'{year}.pdf',
                        'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
                        'observed_at_utc': f'2026-12-15T12:34:1{i}+00:00'})
    doc = {'schema': 'baldr.taifex-capital-terms-capture.v1', 'entries': entries,
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
    receipt = json.dumps(doc).encode()
    (tmp_path / 'capture_receipt.json').write_bytes(receipt)
    sha = hashlib.sha256(receipt).hexdigest()
    first = datetime.fromisoformat(entries[0]['observed_at_utc'])
    assert not read_terms(tmp_path, sha, first - timedelta(microseconds=1))
    assert len(read_terms(tmp_path, sha, first)) == 1
    both = read_terms(tmp_path, sha, first + timedelta(seconds=10))
    assert both[0]['new_shares_per_1000'] == 905 and both[1]['new_shares_per_1000'] == 950
    assert all(x['cash_payable_at'] is None and not x['formal_pit'] for x in both)
    (tmp_path / '2022.pdf').write_bytes(b'%PDF-corrupt')
    with pytest.raises(ValueError, match='invalid captured'):
        read_terms(tmp_path, sha, first + timedelta(seconds=10))
