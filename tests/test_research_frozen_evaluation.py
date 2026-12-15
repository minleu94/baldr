from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal as D

import pytest

from ml_module.research_feature_matrix_qualification import FeatureRow
from ml_module.research_frozen_evaluation import evaluate_frozen, freeze_predictions
from ml_module.research_outcome_labels import OutcomeEvidence
from ml_module.research_training_dataset import TrainingCandidate


def stamp(day, hour='09:00:00'):
    return datetime.fromisoformat(f'2026-01-{day:02d}T{hour}+08:00')


def test_frozen_candidates_cannot_be_dropped_when_label_missing():
    decision = stamp(2, '21:00:00')
    rows = [{'decision_at': decision, 'symbol': 'a', 'features': (D(1),)},
            {'decision_at': decision, 'symbol': 'b', 'features': (D(2),)}]
    frozen, digest = freeze_predictions(rows, {(decision, 'a'): D('0.1'), (decision, 'b'): D('0.2')},
                                        model_spec_sha256='a' * 64, feature_names=['x'])
    def candidate(symbol):
        outcome = OutcomeEvidence(symbol, stamp(3), stamp(4), stamp(4, '10:00:00'),
                                  'filled', D(100), D(90), 'proof', D(100))
        return TrainingCandidate(FeatureRow(date(2026, 1, 2), symbol, {'x': 1 if symbol == 'a' else 2}), decision, outcome)
    candidates = [candidate('a'), candidate('b')]
    kwargs = dict(sessions=[date(2026, 1, i) for i in (2, 3, 4, 5, 6)], known_at=stamp(5),
                  latest_exclusive=stamp(6), outcome_verified=lambda item, cutoff: True)
    report = evaluate_frozen(frozen, digest, candidates, **kwargs)
    assert len(report['rows']) == 2 and report['rows'][0]['target'] == D('-0.1')
    changed = replace(candidates[0], feature_row=FeatureRow(date(2026, 1, 2), 'a', {'x': 9}))
    with pytest.raises(ValueError, match='feature mismatch'):
        evaluate_frozen(frozen, digest, [changed, candidates[1]], **kwargs)
    with pytest.raises(ValueError, match='outcome'):
        evaluate_frozen(frozen, digest, [candidates[0], replace(candidates[1], outcome=None)], **kwargs)
    with pytest.raises(ValueError, match='receipt'):
        evaluate_frozen(frozen + b' ', digest, candidates, **kwargs)
    with pytest.raises(ValueError, match='outcome'):
        evaluate_frozen(frozen, digest, candidates, **{**kwargs, 'known_at': stamp(4)})
    with pytest.raises(ValueError, match='receipt'):
        evaluate_frozen(frozen, digest, candidates, **{**kwargs, 'stress': 'loss_50_pct'})


def test_prediction_freeze_requires_exact_coverage_and_finite_scores():
    d = stamp(2, '21:00:00')
    rows = [{'decision_at': d, 'symbol': 'a', 'features': (D(1),)}]
    with pytest.raises(ValueError, match='coverage'):
        freeze_predictions(rows, {}, model_spec_sha256='a' * 64, feature_names=['x'])
    with pytest.raises(ValueError, match='prediction'):
        freeze_predictions(rows, {(d, 'a'): D('NaN')}, model_spec_sha256='a' * 64, feature_names=['x'])
    with pytest.raises(ValueError, match='prediction'):
        freeze_predictions(rows, {(d, 'a'): D('1')}, model_spec_sha256='a' * 64, feature_names=['x', 'y'])
    with pytest.raises(ValueError, match='digest'):
        freeze_predictions(rows, {(d, 'a'): D('1')}, model_spec_sha256='a' * 64, feature_names=['x', 'x'])
