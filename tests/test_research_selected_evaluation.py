from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal as D

from ml_module.research_feature_matrix_qualification import FeatureRow
from ml_module.research_frozen_evaluation import freeze_predictions
from ml_module.research_outcome_labels import OutcomeEvidence
from ml_module.research_selected_evaluation import evaluate_selected
from ml_module.research_training_dataset import TrainingCandidate


def stamp(day, hour='09:00:00'):
    return datetime.fromisoformat(f'2026-01-{day:02d}T{hour}+08:00')


def test_missing_selected_is_pending_and_never_replaced():
    decision = stamp(2, '21:00:00')
    rows = [{'decision_at': decision, 'symbol': symbol, 'features': (D(i),)}
            for i, symbol in enumerate(('a', 'b', 'c'), 1)]
    scores = {(decision, 'a'): D(3), (decision, 'b'): D(2), (decision, 'c'): D(1)}
    raw, sha = freeze_predictions(rows, scores, model_spec_sha256='a' * 64, feature_names=['x'])
    def candidate(symbol, i):
        outcome = OutcomeEvidence(symbol, stamp(3), stamp(4), stamp(4, '10:00:00'),
                                  'filled', D(100), D(90), 'proof', D(100))
        return TrainingCandidate(FeatureRow(date(2026, 1, 2), symbol, {'x': D(i)}), decision, outcome)
    a, b, c = (candidate(symbol, i) for i, symbol in enumerate(('a', 'b', 'c'), 1))
    args = dict(top_n=2, sessions=[date(2026, 1, i) for i in (2, 3, 4, 5, 6)], known_at=stamp(5),
                latest_exclusive=stamp(6), outcome_verified=lambda item, when: True)
    pending = evaluate_selected(raw, sha, [a, replace(b, outcome=None), c], **args)['days'][0]
    assert pending['selected'] == ['a', 'b'] and pending['status'] == 'pending' and pending['rows'] is None
    assert pending == evaluate_selected(raw, sha, [a, replace(b, outcome=None), replace(c, outcome=None)], **args)['days'][0]
    complete = evaluate_selected(raw, sha, [a, b, replace(c, outcome=None)], **args)['days'][0]
    assert complete['selected'] == ['a', 'b'] and complete['status'] == 'complete'
    assert {row['symbol'] for row in complete['rows']} == {'a', 'b'}
