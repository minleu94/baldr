from scripts.research.build_pending_research_evidence import assemble
from datetime import datetime, timedelta

import pytest

from scripts.research.build_pending_research_evidence import DEST
from scripts.research.read_pending_research_evidence import MANIFEST_SHA, read_bundle


def test_evidence_does_not_resolve_outcomes_or_fill_missing_values():
    slot = {'symbol': '5314', 'entry': '2025-02-19', 'scheduled_exit': '2025-03-20'}
    presence = {('5314', '2025-02-19'): 'positive', ('5314', '2025-03-20'): 'missing_or_invalid'}
    action = {'terms': {'pause_start': '2025-03-20', 'pause_end': '2025-03-28'},
              'observed_at': '2026-12-15T19:36:11+00:00', 'body_sha256': 'a' * 64}
    rows = assemble([slot], presence, {}, action)
    assert rows[0]['outcome_status'] == 'pending'
    assert rows[0]['endpoints']['scheduled_exit']['retrospective_official_price'] is None
    assert rows[0]['event_lead']['observed_at'] == action['observed_at']
    assert assemble([slot], presence, {}, None)[0]['event_lead'] is None


def test_real_bundle_clock_and_integrity(tmp_path):
    for name in ('manifest.json', 'evidence.json.gz'):
        (tmp_path / name).write_bytes((DEST / name).read_bytes())
    generated = datetime.fromisoformat('2026-12-15T19:41:45.224077+00:00')
    with pytest.raises(ValueError, match='not yet generated'):
        read_bundle(tmp_path, manifest_sha256=MANIFEST_SHA, asof=generated - timedelta(microseconds=1))
    bundle = read_bundle(tmp_path, manifest_sha256=MANIFEST_SHA, asof=generated)
    assert bundle['counts']['slots'] == bundle['counts']['pending'] == 3757
    evidence = tmp_path / 'evidence.json.gz'
    evidence.write_bytes(evidence.read_bytes() + b' ')
    with pytest.raises(ValueError, match='evidence hash'):
        read_bundle(tmp_path, manifest_sha256=MANIFEST_SHA, asof=generated)
