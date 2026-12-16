from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal as D
import sqlite3
from types import SimpleNamespace

import pytest

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow
from ml_module.research_outcome_labels import OutcomeEvidence
from ml_module.research_training_dataset import (TrainingCandidate, assemble_training_rows,
                                                  prepare_validation_fold, prepare_nested_folds)


def at(day, time='09:00:00'):
    return datetime.fromisoformat(f'2026-01-{day:02d}T{time}+08:00')


def test_feature_and_outcome_evidence_are_separate_and_time_guarded():
    days = [date(2026, 1, n) for n in (2, 3, 4, 5)]
    def candidate(symbol, day, available, state='filled'):
        result = OutcomeEvidence(symbol, at(day + 1), at(day + 2), available, state, D(100),
                                 D(10) if state == 'filled' else None, 'proof', D(100))
        return TrainingCandidate(FeatureRow(days[day - 2], symbol, {'x': D(1)}), at(day, '21:00:00'), result)
    rows = [candidate('a', 2, at(4, '09:30:00')), candidate('b', 2, at(4, '09:30:00')),
            candidate('c', 2, at(5, '09:00:00'))]
    definition = SimpleNamespace(feature_id='x', formal_training_eligible=True, is_numeric_feature=True)
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval(symbol, 'x', days[0], days[0], tier, symbol, 'test')
                              for symbol, tier in (('a', 'A'), ('b', 'C'), ('c', 'A'))])
        kwargs = dict(sessions=days, training_cutoff=at(5), feature_verified=lambda item, when: when == at(2, '21:00:00'),
                      outcome_verified=lambda item, cutoff: True)
        main = assemble_training_rows(db, rows, [definition], **kwargs)
        assert [row['symbol'] for row in main['rows']] == ['a']
        assert main['rows'][0]['target'] == D('-0.9')
        assert main['excluded'] == {'feature_ineligible': 1, 'outcome_not_mature': 1}
        assert [(item['symbol'], item['reason']) for item in main['excluded_rows']] == [
            ('b', 'feature_ineligible'), ('c', 'outcome_not_mature')]
        assert main['excluded_rows'][0]['feature_reasons']['x'] == 'proxy_only'
        sensitivity = assemble_training_rows(db, rows, [definition], mode='proxy_sensitivity', **kwargs)
        assert [row['symbol'] for row in sensitivity['rows']] == ['a', 'b']
        late_proxy = assemble_training_rows(db, rows, [definition], mode='proxy_sensitivity',
                    **{**kwargs, 'feature_verified': lambda item, when: item.tier != 'C' or when >= at(3)})
        assert [row['symbol'] for row in late_proxy['rows']] == ['a']
        assert next(row for row in late_proxy['excluded_rows'] if row['symbol'] == 'b')['reason'] == 'feature_ineligible'
        no_proof = assemble_training_rows(db, rows, [definition], sessions=days, training_cutoff=at(5))
        assert not no_proof['rows']
        proxy_without_proof = assemble_training_rows(db, rows, [definition], sessions=days, training_cutoff=at(5),
                                                      mode='proxy_sensitivity', outcome_verified=lambda *_: True)
        assert not proxy_without_proof['rows']
        with pytest.raises(ValueError, match='research mode'):
            assemble_training_rows(db, rows, [definition], stress='loss_50_pct', **kwargs)


def test_late_future_labels_do_not_change_prior_training_set():
    from dataclasses import replace
    days = [date(2026, 1, n) for n in (2, 3, 4, 5)]
    outcome = OutcomeEvidence('a', at(3), at(4), at(5), 'filled', D(100), D(10), 'proof', D(100))
    row = TrainingCandidate(FeatureRow(days[0], 'a', {'x': 1}), at(2, '21:00:00'), outcome)
    record = SimpleNamespace(feature_id='x', formal_training_eligible=True, is_numeric_feature=True)
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval('a', 'x', days[0], days[0], 'A', 'proof', 'test')])
        args = dict(sessions=days, training_cutoff=at(5), feature_verified=lambda item, when: True,
                    outcome_verified=lambda item, cutoff: True)
        first = assemble_training_rows(db, [row], [record], **args)
        changed = replace(row, outcome=replace(outcome, exit_net_proceeds=D(0)))
        assert assemble_training_rows(db, [changed], [record], **args) == first
        with pytest.raises(ValueError, match='next-session'):
            assemble_training_rows(db, [replace(row, outcome=replace(outcome, entry_at=at(4)))], [record], **args)


def test_validation_test_population_never_depends_on_future_outcomes():
    from dataclasses import replace
    days = [date(2026, 1, n) for n in range(2, 10)]
    outcome = OutcomeEvidence('a', at(3), at(4), at(4, '10:00:00'), 'filled', D(100), D(90), 'proof', D(100))
    train = TrainingCandidate(FeatureRow(days[0], 'a', {'x': D(1)}), at(2, '21:00:00'), outcome)
    test = TrainingCandidate(FeatureRow(date(2026, 1, 7), 'b', {'x': D(2)}), at(7, '21:00:00'), None)
    excluded_test = TrainingCandidate(FeatureRow(date(2026, 1, 7), 'c', {'x': None}), at(7, '21:00:00'), None)
    record = SimpleNamespace(feature_id='x', formal_training_eligible=True, is_numeric_feature=True)
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval('a', 'x', days[0], days[0], 'A', 'a', 'test'),
                              QualificationInterval('b', 'x', date(2026, 1, 7), date(2026, 1, 7), 'A', 'b', 'test')])
        args = dict(sessions=days, test_start=date(2026, 1, 7), test_end=date(2026, 1, 8),
                    training_cutoff=at(7, '00:00:00'), purge=1,
                    feature_verified=lambda item, when: True, outcome_verified=lambda item, cutoff: True)
        first = prepare_validation_fold(db, [train, test, excluded_test], [record], **args)
        # 任意更換測試結果，包括不合法時間，不影響測試候選集合。
        changed = replace(test, outcome=replace(outcome, symbol='b', exit_net_proceeds=D(0)))
        assert prepare_validation_fold(db, [train, changed, excluded_test], [record], **args) == first
        assert first['test'][0]['symbol'] == 'b' and 'target' not in first['test'][0]
        assert first['test_excluded_rows'][0]['symbol'] == 'c'
        assert first['test_excluded_rows'][0]['feature_reasons'] == {'x': 'missing_or_invalid_value'}
        assert first['train']['rows'][0]['target'] == D('-0.1')
        with pytest.raises(ValueError, match='cutoff'):
            prepare_validation_fold(db, [train, test], [record], **{**args, 'training_cutoff': at(7, '00:00:01')})


def test_nested_folds_rebuild_train_and_keep_outer_test_out_of_inner():
    from dataclasses import replace
    tz = timezone(timedelta(hours=8))
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(32)]
    candidates = []
    for i, day in enumerate(days[:-2]):
        decision = datetime.combine(day, time(21), tz)
        entry = datetime.combine(days[i + 1], time(9), tz)
        exit_at = datetime.combine(days[i + 2], time(9), tz)
        outcome = OutcomeEvidence('a', entry, exit_at, exit_at, 'filled', D(100), D(90), 'proof', D(100))
        candidates.append(TrainingCandidate(FeatureRow(day, 'a', {'x': D(i)}), decision, outcome))
    record = SimpleNamespace(feature_id='x', formal_training_eligible=True, is_numeric_feature=True)
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval('a', 'x', days[0], days[-1], 'A', 'proof', 'test')])
        args = dict(sessions=days, outer_minimum_train=16, outer_test_size=3, inner_minimum_train=4,
                    inner_test_size=3, purge=1, embargo=1,
                    feature_verified=lambda item, when: True, outcome_verified=lambda item, cutoff: True)
        first = prepare_nested_folds(db, candidates, [record], **args)
        assert len(first['folds']) == 4
        for nested in first['folds']:
            outer = nested['outer']
            for inner in nested['inner']:
                assert inner['test_end'] < outer['test_start']
                assert inner['evaluation_latest_exclusive'] == outer['training_cutoff']
                assert all(row['label_available_at'] < inner['training_cutoff'] for row in inner['train']['rows'])
                assert all('target' not in row for row in inner['test'])
            assert all('target' not in row for row in outer['test'])
        outer_day = first['folds'][0]['outer']['test_start']
        altered = [replace(c, outcome=None) if c.feature_row.day >= outer_day else c for c in candidates]
        assert prepare_nested_folds(db, altered, [record], **args)['folds'][0] == first['folds'][0]
