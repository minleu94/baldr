from datetime import date
from decimal import Decimal
import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow, qualify_matrix


def test_per_stock_day_all_features_and_proxy_are_isolated():
    day, tomorrow = date(2026, 1, 2), date(2026, 1, 3)
    records = [SimpleNamespace(feature_id=name, formal_training_eligible=True, is_numeric_feature=True)
               for name in ('flow', 'revenue')]
    rows = [FeatureRow(day, 'a', {'flow': 1, 'revenue': Decimal('2')}),
            FeatureRow(day, 'b', {'flow': 1, 'revenue': Decimal('2')}),
            FeatureRow(tomorrow, 'a', {'flow': 1, 'revenue': Decimal('NaN')})]
    intervals = [QualificationInterval('a', 'flow', day, tomorrow, 'A', 'a', 'x'),
                 QualificationInterval('a', 'revenue', day, tomorrow, 'B', 'b', 'x'),
                 QualificationInterval('b', 'flow', day, day, 'A', 'a', 'x'),
                 QualificationInterval('b', 'revenue', day, day, 'C', 'c', 'proxy')]
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, intervals)
        result = qualify_matrix(db, rows, records, evidence_verified=lambda item, d: d == day)
    assert result['bits'].dtype == np.uint8
    assert result['bits'].tolist() == [[3, 2], [3, 4], [0, 0]]
    assert result['formal_rows'].tolist() == [False, False, False]
    assert result['main_rows'].tolist() == [True, False, False]
    assert result['proxy_rows'].tolist() == [True, True, False]
    assert result['reasons'][-1] == ['ineligible_feature_or_evidence', 'missing_or_invalid_value']


def test_future_proof_cannot_enable_past_and_ambiguous_input_rejected():
    day, tomorrow = date(2026, 1, 2), date(2026, 1, 3)
    record = SimpleNamespace(feature_id='flow', formal_training_eligible=True, is_numeric_feature=True)
    rows = [FeatureRow(day, 'a', {'flow': 1}), FeatureRow(tomorrow, 'a', {'flow': 1})]
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval('a', 'flow', day, tomorrow, 'A', 'proof', 'x')])
        result = qualify_matrix(db, rows, [record], evidence_verified=lambda item, d: d >= tomorrow)
        assert result['formal_rows'].tolist() == [False, True]
        assert qualify_matrix(db, rows, [record])['main_rows'].tolist() == [False, False]
        with pytest.raises(ValueError):
            qualify_matrix(db, rows + rows[:1], [record])
        with pytest.raises(ValueError):
            qualify_matrix(db, rows, [])


def test_training_proxy_mask_requires_evidence_at_each_decision_day():
    early, later = date(2026, 1, 2), date(2026, 1, 3)
    record = SimpleNamespace(feature_id='flow', formal_training_eligible=False, is_numeric_feature=True)
    rows = [FeatureRow(early, 'a', {'flow': 1}), FeatureRow(later, 'a', {'flow': 1})]
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval('a', 'flow', early, later, 'C', 'late-proof', 'proxy')])
        candidate = qualify_matrix(db, rows, [record])
        guarded = qualify_matrix(db, rows, [record], require_proxy_evidence=True,
                                 evidence_verified=lambda interval, day: day >= later)
        no_proof = qualify_matrix(db, rows, [record], require_proxy_evidence=True)
    assert candidate['proxy_rows'].tolist() == [True, True]
    assert guarded['proxy_rows'].tolist() == [False, True]
    assert no_proof['proxy_rows'].tolist() == [False, False]
