from copy import deepcopy

import pytest

from scripts.research.build_p0_unresolved_evidence import attach
from scripts.research.read_pending_research_evidence import MANIFEST_SHA


def inputs():
    slot = {'fold': '2024', 'horizon': 20, 'model': 'hgb', 'decision': '2024-01-02',
            'rank': 1, 'symbol': '1234', 'entry': '2024-01-03', 'scheduled_exit': '2024-02-01'}
    rec = {'schema': 'baldr.p0.unresolved-reconciliation.v2', 'pending_manifest_sha256': MANIFEST_SHA,
           'formal_pit': False, 'strict_states': {'pending': 1}, 'scenario_states': {'pending': 1},
           'distinct_current_missing_stock_days': [],
           'slots': [{'slot': slot, 'original_state': 'pending', 'simulated_state': 'pending',
                      'current_database_missing_endpoints': ['scheduled_exit']}]}
    row = {'slot': deepcopy(slot), 'outcome_status': 'pending', 'event_lead': None,
           'endpoints': {'entry': {'day': slot['entry'], 'current_db_open': 'positive', 'retrospective_official_price': None},
                         'scheduled_exit': {'day': slot['scheduled_exit'], 'current_db_open': 'missing_or_invalid',
                                            'retrospective_official_price': {'observed_at': '2026-12-15T00:00:00+00:00'}}}}
    return rec, {'formal_pit': False, 'rows': [row]}


def test_attaches_quote_without_settling():
    rec, bundle = inputs()
    result = attach(rec, bundle)
    assert result['strict_states']['pending'] == 1
    assert result['training_eligible'] is False
    assert result['evidence_counts']['slots_with_any_official_quote'] == 1
    assert result['slots'][0]['endpoint_evidence']['scheduled_exit']['retrospective_official_price']['observed_at'] == '2026-12-15T00:00:00+00:00'


def test_rejects_mismatched_slot_or_presence():
    rec, bundle = inputs()
    bundle['rows'][0]['slot']['symbol'] = '9999'
    with pytest.raises(ValueError, match='slot mismatch'):
        attach(rec, bundle)
    rec, bundle = inputs()
    bundle['rows'][0]['endpoints']['scheduled_exit']['current_db_open'] = 'positive'
    with pytest.raises(ValueError, match='presence mismatch'):
        attach(rec, bundle)


def test_rejects_duplicate_source():
    rec, bundle = inputs()
    bundle['rows'].append(deepcopy(bundle['rows'][0]))
    with pytest.raises(ValueError, match='duplicate'):
        attach(rec, bundle)
