from datetime import datetime, timedelta
import hashlib
import json

import pytest

from ml_module.research_tradability_events import observed_status
from scripts.research.capture_3037_halt_notices import SOURCES
from scripts.research.read_3037_halt_notices import read_notices


def test_captured_notice_cannot_be_backdated_and_hash_is_enforced(tmp_path):
    entries = []
    for i, (kind, publication, effective, url) in enumerate(SOURCES):
        raw = b'%PDF-' + kind.encode()
        (tmp_path / (kind + '.pdf')).write_bytes(raw)
        entries.append({'kind': kind, 'symbol': '3037', 'market': 'TWSE', 'url': url,
                        'publication_date_only': publication, 'effective_date': effective,
                        'observed_at_utc': f'2026-12-15T12:22:1{i}+00:00', 'file': kind + '.pdf',
                        'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)})
    receipt = {'schema': 'baldr.official-dated-halt-notices.v1', 'candidate_only': True,
               'formal_pit': False, 'promotion_eligible': False, 'entries': entries}
    data = json.dumps(receipt).encode()
    (tmp_path / 'capture_receipt.json').write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    historic = datetime.fromisoformat('2022-02-22T09:00:00+08:00')
    assert read_notices(tmp_path, digest, historic) == []
    later = datetime.fromisoformat('2026-12-16T00:00:00+08:00')
    events = read_notices(tmp_path, digest, later)
    assert len(events) == 2 and observed_status('3037', 'TWSE', later, events) == 'unknown'
    assert all(event.available_at > historic for event in events)
    first = events[0].available_at
    assert len(read_notices(tmp_path, digest, first - timedelta(microseconds=1))) == 0
    assert len(read_notices(tmp_path, digest, first)) == 1
    (tmp_path / 'halt.pdf').write_bytes(b'%PDF-corrupt')
    with pytest.raises(ValueError, match='hash mismatch'):
        read_notices(tmp_path, digest, later)
