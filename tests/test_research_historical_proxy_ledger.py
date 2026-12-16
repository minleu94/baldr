import sqlite3
from copy import deepcopy
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from ml_module.pit_interval_qualification import append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import qualify_matrix
from ml_module.research_historical_proxy import FIELDS
from ml_module.research_historical_proxy_ledger import build_proxy_ledger_candidate, verify_proxy_research_evidence
from tests.test_research_historical_proxy import example, run


def definitions():
    return [SimpleNamespace(feature_id=f'{table}.{name}', formal_training_eligible=False, unit='shares',
                            is_numeric_feature=True)
            for table, names in FIELDS.items() for name in names]


def test_proxy_intervals_require_evidence_and_never_enter_main_mask():
    candidate = run(example())
    result = build_proxy_ledger_candidate(candidate, definitions(), unit_verified=lambda *_: True)
    assert len(result['intervals']) == len(result['evidence']) == 5
    assert all(x.tier == 'C' for x in result['intervals'])
    assert result['training_authorized'] is False
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, result['intervals'])
        without = qualify_matrix(db, [result['row']], definitions(), require_proxy_evidence=True)
        assert without['main_rows'].tolist() == [False]
        assert without['proxy_rows'].tolist() == [False]
        candidate_mask = qualify_matrix(db, [result['row']], definitions())
        assert candidate_mask['proxy_rows'].tolist() == [True]
        assert candidate_mask['main_rows'].tolist() == [False]


def test_missing_or_forbidden_feature_fails_closed():
    candidate = run(example())
    partial = build_proxy_ledger_candidate(candidate, definitions()[:-1], unit_verified=lambda *_: True)
    assert len(partial['intervals']) == 4
    forbidden = definitions()
    forbidden[0].is_numeric_feature = False
    with pytest.raises(ValueError):
        build_proxy_ledger_candidate(candidate, forbidden, unit_verified=lambda *_: True)
    candidate['source_evidence']['margin_balance'] = []
    with pytest.raises(ValueError):
        build_proxy_ledger_candidate(candidate, definitions(), unit_verified=lambda *_: True)


def test_retrospective_proof_can_only_enable_explicit_proxy_research_after_capture():
    candidate = run(example())
    bridge = build_proxy_ledger_candidate(candidate, definitions(), unit_verified=lambda *_: True)
    decision = candidate['decision_at']
    sessions = (date(2017, 1, 4), date(2017, 1, 5), date(2017, 1, 6))
    cutoff = datetime.fromisoformat('2026-12-17T00:00:00+00:00')
    interval = bridge['intervals'][0]
    proof = bridge['evidence'][interval.evidence_id]
    args = dict(envelope=proof, research_at=cutoff, sessions=sessions, source_verified=lambda *_: True)
    assert verify_proxy_research_evidence(interval, decision, **args)
    assert not verify_proxy_research_evidence(interval, decision, **{**args, 'research_at': decision})
    assert not verify_proxy_research_evidence(interval, decision, **{**args, 'source_verified': lambda *_: False})
    changed = deepcopy(proof)
    changed['value'] = '11'
    assert not verify_proxy_research_evidence(interval, decision, **{**args, 'envelope': changed})
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, bridge['intervals'])
        matrix = qualify_matrix(db, [bridge['row']], definitions(), require_proxy_evidence=True,
            evidence_verified=lambda item, day: verify_proxy_research_evidence(
                item, decision, envelope=bridge['evidence'][item.evidence_id],
                research_at=cutoff, sessions=sessions, source_verified=lambda *_: True))
    assert matrix['proxy_rows'].tolist() == [True]
    assert matrix['main_rows'].tolist() == [False]
    assert matrix['formal_rows'].tolist() == [False]


def test_unverified_units_never_generate_qualified_features():
    result = build_proxy_ledger_candidate(run(example()), definitions())
    assert not result['intervals']
    assert not result['row'].values
    assert set(result['excluded'].values()) == {'unit_unverified'}
