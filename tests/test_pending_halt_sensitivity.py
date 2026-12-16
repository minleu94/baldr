from datetime import datetime

import pytest

from ml_module.research_tradability_events import TradingEvent
from scripts.research.build_pending_halt_sensitivity import attach
from scripts.research.read_pending_research_evidence import MANIFEST_SHA


def inputs(role):
    slot = {'fold': '2024', 'horizon': 20, 'model': 'hgb', 'decision': '2024-08-21',
            'rank': 1, 'symbol': '2887', 'entry': '2024-08-22', 'scheduled_exit': '2024-09-20'}
    if role == 'scheduled_exit':
        slot.update(entry='2024-07-22', scheduled_exit='2024-08-22')
    observed = datetime.fromisoformat('2026-10-25T10:00:00+08:00')
    halt = datetime.fromisoformat('2024-08-22T08:00:00+08:00')
    resume = datetime.fromisoformat('2024-08-23T08:00:00+08:00')
    base = {'schema': 'baldr.p0.unresolved-evidence.v1', 'formal_pit': False, 'promotion_eligible': False,
            'strict_states': {'pending': 1}, 'slots': [{'slot': slot, 'current_database_missing_endpoints': [role]}]}
    item = {'slot': slot, 'endpoint': role, 'kind': 'halt_candidate', 'outcome_status': 'pending',
            'event_effective_at': halt.isoformat(), 'source_observed_at': observed.isoformat(), 'source_sha256': 'a'*64}
    overlay = {'schema': 'baldr.pending_halt_overlay.v1', 'base_manifest_sha256': MANIFEST_SHA,
               'formal_pit': False, 'promotion_eligible': False, 'generated_at_utc': '2026-12-15T00:00:00+00:00',
               'rows': [item]}
    events = {'2887': [TradingEvent('2887', 'TWSE', 'halt', halt, observed, 'a'*64),
                       TradingEvent('2887', 'TWSE', 'resume', resume, observed, 'a'*64)]}
    return base, overlay, events


def test_entry_cancel_and_exit_remain_separate_hypotheses():
    entry = attach(*inputs('entry'))
    exit_case = attach(*inputs('scheduled_exit'))
    assert entry['counts'] == {'assumed_entry_cancelled': 1}
    assert exit_case['counts'] == {'exit_pending_no_assumed_sale': 1}
    assert entry['original_strict_states'] == {'pending': 1}
    assert entry['training_eligible'] is False


def test_future_observation_or_mismatched_endpoint_rejected():
    base, overlay, events = inputs('entry')
    overlay['generated_at_utc'] = '2025-01-01T00:00:00+00:00'
    with pytest.raises(ValueError, match='clock mismatch'):
        attach(base, overlay, events)
    base, overlay, events = inputs('entry')
    base['slots'][0]['current_database_missing_endpoints'] = []
    with pytest.raises(ValueError, match='halt evidence'):
        attach(base, overlay, events)
