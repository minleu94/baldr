from dataclasses import replace
from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal as D
import sqlite3
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow
from ml_module.research_nested_selection import select_and_freeze_outer
from ml_module.research_outcome_labels import OutcomeEvidence
from ml_module.research_training_dataset import TrainingCandidate, prepare_nested_folds


@pytest.fixture(autouse=True)
def _isolate_selection_unit_tests_from_coverage_gate(monkeypatch):
    """本檔測試選參及時鐘；完整 21 日覆蓋關卡另以整合測試驗證。"""
    import ml_module.research_nested_selection as selection
    monkeypatch.setattr(selection, '_verify_nested_coverage', lambda *args: None)
    monkeypatch.setattr(selection, '_verify_prediction_qualification', lambda *args: None)


def test_inner_selection_does_not_read_outer_outcomes(tmp_path, monkeypatch):
    tz = timezone(timedelta(hours=8))
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(26)]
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
        nested = prepare_nested_folds(db, candidates, [record], sessions=days, outer_minimum_train=16,
                    outer_test_size=3, inner_minimum_train=4, inner_test_size=3, purge=2, embargo=1,
                    feature_verified=lambda item, when: True, outcome_verified=lambda item, cutoff: True)['folds'][0]
    def fit_model(spec, train):
        assert train and all('target' in row for row in train)
        def predict(test):
            assert all('target' not in row for row in test)
            assert len({row['decision_at'] for row in test}) == 1
            return {(row['decision_at'], row['symbol']): D('-.1') if spec == 'good' else D('.3') for row in test}
        return predict
    events = []
    def register(event):
        events.append(event)
        return True
    kwargs = dict(sessions=days, model_specs={'good': 'a' * 64, 'bad': 'b' * 64},
                  fit_model=fit_model, register_fit=register, outcome_verified=lambda item, cutoff: True)
    corrupt = deepcopy(nested)
    corrupt['outer']['test'][0]['features'] = (D(999),)
    with pytest.raises(ValueError, match='fold features differ'):
        select_and_freeze_outer(corrupt, candidates, **kwargs)
    assert not events
    corrupt_label = deepcopy(nested)
    corrupt_label['inner'][0]['train']['rows'][0]['target'] = D('0.9')
    with pytest.raises(ValueError, match='outcome label differs'):
        select_and_freeze_outer(corrupt_label, candidates, **kwargs)
    corrupt_basis = deepcopy(nested)
    corrupt_basis['outer']['train']['rows'][0]['target_basis'] = 'loss_50_pct'
    with pytest.raises(ValueError, match='outcome label differs'):
        select_and_freeze_outer(corrupt_basis, candidates, **kwargs)
    with pytest.raises(ValueError, match='outcome evidence'):
        select_and_freeze_outer(nested, candidates, **{**kwargs, 'outcome_verified': lambda item, cutoff: False})
    assert not events
    reordered = deepcopy(nested)
    reordered['inner'][0]['train']['features'] = ['other']
    with pytest.raises(ValueError, match='feature order differs'):
        select_and_freeze_outer(reordered, candidates, **kwargs)
    assert not events
    two_features = deepcopy(nested)
    two_candidates = [replace(c, feature_row=FeatureRow(c.feature_row.day, c.feature_row.symbol,
                       {'x': c.feature_row.values['x'], 'y': c.feature_row.values['x'] + D(100)}))
                      for c in candidates]
    for fold in [two_features['outer'], *two_features['inner']]:
        fold['train']['features'] = ['x', 'y']
        for row in [*fold['train']['rows'], *fold['test']]:
            x = row['features'][0]
            row['features'] = (x, x + D(100))
    first = two_features['outer']['test'][0]
    first['features'] = tuple(reversed(first['features']))
    with pytest.raises(ValueError, match='fold features differ'):
        select_and_freeze_outer(two_features, two_candidates, **kwargs)
    assert not events
    first = select_and_freeze_outer(nested, candidates, **kwargs)
    assert first['selected_spec'] == 'good'
    assert first['inner_metrics']['good']['mean_squared_error'] == 0
    assert not first['promotion_eligible']
    assert [e['status'] for e in events] == ['planned', 'fit_succeeded'] * (2 * len(nested['inner']) + 1)
    with pytest.raises(ValueError, match='registration rejected'):
        select_and_freeze_outer(nested, candidates, **{**kwargs, 'register_fit': lambda event: False})
    outer_day = nested['outer']['test_start']
    altered = [replace(c, outcome=None) if c.feature_row.day >= outer_day else c for c in candidates]
    assert select_and_freeze_outer(nested, altered, **kwargs) == first
    changed_inner = [replace(c, outcome=None) if c.feature_row.day == nested['inner'][0]['test_start'] else c
                     for c in candidates]
    with pytest.raises(ValueError, match='outcome'):
        select_and_freeze_outer(nested, changed_inner, **kwargs)
    from ml_module import research_trial_registry
    from ml_module.research_nested_registry import NestedFitRegistrar
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    path = tmp_path / 'master_trial_registry_v2.jsonl'
    register = NestedFitRegistrar(path, run_id='run-1', outer_id='outer-1', input_hashes={'data': 'c' * 64})
    assert select_and_freeze_outer(nested, candidates, **{**kwargs, 'register_fit': register}) == first
    entries = [json.loads(line) for line in path.read_text(encoding='utf8').splitlines()]
    assert len(entries) == 2 * (2 * len(nested['inner']) + 1)
    assert all(row['spec']['feature_names'] == ['x'] for row in entries)
    assert all(not row['promotion_eligible'] and not row['formal_pit'] for row in entries)
    assert all(row['spec']['selection_metric'] == 'mean_squared_error' and row['spec']['top_n'] is None
               and row['spec']['mode'] == 'main' and row['spec']['stress'] is None for row in entries)
    reloaded = NestedFitRegistrar(path, run_id='run-1', outer_id='outer-1', input_hashes={'data': 'c' * 64})
    with pytest.raises(ValueError, match='already exists'):
        select_and_freeze_outer(nested, candidates, **{**kwargs, 'register_fit': reloaded})
    failure = NestedFitRegistrar(path, run_id='run-2', outer_id='outer-1', input_hashes={'data': 'c' * 64})
    def broken_model(spec, train):
        raise RuntimeError('synthetic fit failure')
    with pytest.raises(RuntimeError, match='synthetic fit failure'):
        select_and_freeze_outer(nested, candidates, **{**kwargs, 'fit_model': broken_model, 'register_fit': failure})
    entries = [json.loads(line) for line in path.read_text(encoding='utf8').splitlines()]
    assert [row['details']['status'] for row in entries[-2:]] == ['planned', 'fit_failed']
    from ml_module.research_nested_trees import TreeFitAdapter
    adapter = TreeFitAdapter(('hgb',))
    hgb_run_id = os.environ.get('BALDR_NESTED_RUN_ID', 'local') + '-hgb-only'
    actual_registry = NestedFitRegistrar(path, run_id=hgb_run_id, outer_id='outer-1',
                                         input_hashes=json.loads(os.environ['BALDR_NESTED_SOURCE_HASHES'])
                                         if os.environ.get('BALDR_NESTED_RECEIPT_PATH') else {'data': 'c' * 64})
    actual = select_and_freeze_outer(nested, candidates, **{**kwargs, 'fit_model': adapter,
                        'model_specs': adapter.spec_hashes, 'register_fit': actual_registry})
    assert actual['selected_spec'] == 'hgb' and actual['outer_sha256']
    with pytest.raises(ValueError, match='hash mismatch'):
        select_and_freeze_outer(nested, candidates, **{**kwargs, 'fit_model': adapter,
                                'model_specs': {'hgb': 'f' * 64}, 'register_fit': actual_registry})
    receipt_path = os.environ.get('BALDR_NESTED_RECEIPT_PATH')
    if receipt_path:
        pytest.importorskip('lightgbm')
        both = TreeFitAdapter(('hgb', 'lgbm'))
        run_id = os.environ['BALDR_NESTED_RUN_ID']
        source_hashes = json.loads(os.environ['BALDR_NESTED_SOURCE_HASHES'])
        both_registry = NestedFitRegistrar(path, run_id=run_id, outer_id='outer-1', input_hashes=source_hashes)
        result = select_and_freeze_outer(nested, candidates, **{**kwargs, 'fit_model': both,
                    'model_specs': both.spec_hashes, 'register_fit': both_registry,
                    'selection_metric': 'top_n_mean_target', 'top_n': 1})
        assert set(result['inner_metrics']) == {'hgb', 'lgbm'} and result['outer_sha256']
        from ml_module.research_frozen_sleeve_bridge import signals_from_frozen
        from ml_module.research_sleeve_backtest import CostPolicy, Quote, evaluate
        from ml_module.research_daily_diagnostics import sleeve_hac, sleeve_dsr_sensitivity
        decision_days = sorted({row['decision_at'].astimezone(tz).date() for row in nested['outer']['test']})
        frozen = signals_from_frozen(result['outer_frozen'], result['outer_sha256'], top_n=1,
                                     sessions=days, decision_sessions=decision_days)
        quotes = {(day, 'a'): Quote(D(100 + i % 5), D(100 + i % 5), True, True)
                  for i, day in enumerate(days)}
        sleeve = evaluate(sessions=days, signals=frozen['signals'], quotes=quotes, holding_sessions=1,
                          initial_cash=D(1000), costs=CostPolicy(0, 0, 0, D(0)))
        assert len(sleeve['trade_outcomes']) == len(decision_days)
        assert all(item['symbol'] == 'a' and item['state'] == 'filled' for item in sleeve['trade_outcomes'])
        session_dates = [day.isoformat() for day in days]
        hac = sleeve_hac(sleeve, sessions=session_dates, lags=1)
        dsr = sleeve_dsr_sensitivity(sleeve, sessions=session_dates, independent_trials=2,
                                     trial_sharpe_std=D('0.1'), assumption_id='synthetic-only')
        assert hac['n'] == len(days) and dsr['n'] == len(days)
        assert hac['promotion_eligible'] is False and dsr['promotion_eligible'] is False
        rows = [json.loads(line) for line in path.read_text(encoding='utf8').splitlines()]
        receipt = {'rows': [row for row in rows if row['run_id'] == run_id],
                   'hgb_only_rows': [row for row in rows if row['run_id'] == hgb_run_id],
                   'selected_spec': result['selected_spec'], 'outer_sha256': result['outer_sha256'],
                   'selection_metric': result['selection_metric'], 'top_n': result['top_n'],
                   'sleeve_signal_count': len(frozen['signals']), 'sleeve_trade_count': len(sleeve['trade_outcomes']),
                   'sleeve_candidate_only': sleeve['candidate_only'],
                   'sleeve_hac_n': hac['n'], 'sleeve_dsr_n': dsr['n']}
        Path(receipt_path).write_text(json.dumps(receipt, sort_keys=True), encoding='utf8')


def test_lightgbm_adapter_with_synthetic_data(tmp_path, monkeypatch):
    pytest.importorskip('lightgbm')
    from ml_module.research_nested_trees import TreeFitAdapter
    adapter = TreeFitAdapter(('lgbm',))
    train = tuple({'features': (D(i),), 'target': D(i) / D(100)} for i in range(60))
    receipt_path = os.environ.get('BALDR_STANDALONE_RECEIPT_PATH')
    from ml_module import research_trial_registry
    from ml_module.research_nested_registry import NestedFitRegistrar
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    path = tmp_path / 'master_trial_registry_v2.jsonl'
    run_id = os.environ.get('BALDR_NESTED_RUN_ID', 'local') + '-standalone-lgbm'
    hashes = json.loads(os.environ['BALDR_NESTED_SOURCE_HASHES']) if receipt_path else {'data': 'c' * 64}
    register = NestedFitRegistrar(path, run_id=run_id, outer_id='standalone', input_hashes=hashes)
    event = {'fit_key': 'lgbm', 'model_spec_sha256': adapter.spec_hashes['lgbm'],
             'test_start': '2026-01-01', 'test_end': '2026-01-01',
             'training_cutoff': '2025-12-31T00:00:00+08:00', 'train_rows': len(train),
             'selection_metric': 'mean_squared_error', 'feature_names': ['x'],
             'top_n': None, 'mode': 'main', 'stress': None}
    assert register({**event, 'status': 'planned'})
    try:
        predict = adapter('lgbm', train, registrar=register, fit_event={**event, 'status': 'planned'})
    except Exception:
        if receipt_path:
            register({**event, 'status': 'fit_failed'})
        raise
    if receipt_path:
        assert register({**event, 'status': 'fit_succeeded'})
    decision = datetime.fromisoformat('2026-01-01T21:00:00+08:00')
    output = predict([{'decision_at': decision, 'symbol': 'a', 'features': (D(1),)}])
    assert output[(decision, 'a')].is_finite()
    if receipt_path:
        Path(receipt_path).write_text(json.dumps({'rows': [json.loads(line) for line in
            path.read_text(encoding='utf8').splitlines()]}), encoding='utf8')


def test_lightgbm_adapter_uses_same_named_columns_and_rejects_changed_width(monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import sys
    import numpy as np
    import pandas as pd
    from ml_module.research_nested_trees import TreeFitAdapter

    seen = []
    class FakeLGBM:
        def __init__(self, **kwargs):
            pass
        def fit(self, x, y):
            assert isinstance(x, pd.DataFrame)
            seen.append(list(x.columns))
        def predict(self, x):
            assert isinstance(x, pd.DataFrame)
            seen.append(list(x.columns))
            return np.zeros(len(x))
    monkeypatch.setitem(sys.modules, 'lightgbm', SimpleNamespace(LGBMRegressor=FakeLGBM))
    from ml_module import research_trial_registry
    from ml_module.research_nested_registry import NestedFitRegistrar
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    adapter = TreeFitAdapter(('lgbm',))
    train = [{'features': (D(1), D(2)), 'target': D('0.1')}]
    register = NestedFitRegistrar(tmp_path / 'master_trial_registry_v2.jsonl', run_id='test', outer_id='outer',
                                  input_hashes={'data': 'c' * 64})
    event = {'fit_key': 'lgbm', 'model_spec_sha256': adapter.spec_hashes['lgbm'],
             'test_start': '2026-01-01', 'test_end': '2026-01-01',
             'training_cutoff': '2025-12-31T00:00:00+08:00', 'train_rows': len(train),
             'selection_metric': 'mean_squared_error', 'feature_names': ['x', 'y'],
             'top_n': None, 'mode': 'main', 'stress': None, 'status': 'planned'}
    with pytest.raises(ValueError, match='registration required'):
        adapter('lgbm', train)
    assert not seen
    assert register(event)
    path = tmp_path / 'master_trial_registry_v2.jsonl'
    original = path.read_bytes()
    path.write_bytes(b'')
    with pytest.raises(ValueError, match='required plan missing'):
        adapter('lgbm', train, registrar=register, fit_event=event)
    assert not seen
    path.write_bytes(original)
    def claim_and_fit():
        try:
            return adapter('lgbm', train, registrar=register, fit_event=event)
        except ValueError as error:
            assert str(error) == 'planned fit already claimed'
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: claim_and_fit(), range(2)))
    predict, = [result for result in results if result is not None]
    decision = datetime.fromisoformat('2026-01-01T21:00:00+08:00')
    predict([{'decision_at': decision, 'symbol': 'a', 'features': (D(3), D(4))}])
    assert seen == [['feature_00000', 'feature_00001']] * 2
    with pytest.raises(ValueError, match='width differs'):
        predict([{'decision_at': decision, 'symbol': 'a', 'features': (D(3),)}])
    before = len(seen)
    with pytest.raises(ValueError, match='model or training rows'):
        adapter('lgbm', train, registrar=register, fit_event={**event, 'model_spec_sha256': 'f' * 64})
    with pytest.raises(ValueError, match='already claimed'):
        adapter('lgbm', train, registrar=register, fit_event=event)
    assert len(seen) == before
    short_event = {**event, 'fit_key': 'short', 'feature_names': ['x']}
    assert register(short_event)
    with pytest.raises(ValueError, match='feature width'):
        adapter('lgbm', train, registrar=register, fit_event=short_event)
    assert len(seen) == before


def test_top_n_selection_requires_only_fixed_selected_outcomes():
    tz = timezone(timedelta(hours=8))
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(11)]
    stamp = datetime.combine(days[3], time(21), tz)
    cutoff = datetime.combine(days[7], time(0), tz)
    entry = datetime.combine(days[4], time(9), tz)
    exit_at = datetime.combine(days[5], time(9), tz)
    evidence = OutcomeEvidence('a', entry, exit_at, exit_at, 'filled', D(100), D(90), 'proof', D(100))
    candidates = [TrainingCandidate(FeatureRow(days[3], 'a', {'x': D(1)}), stamp, evidence),
                  TrainingCandidate(FeatureRow(days[3], 'b', {'x': D(2)}), stamp, None)]
    train_outcome = OutcomeEvidence('a', datetime.combine(days[1], time(9), tz),
                                    datetime.combine(days[2], time(9), tz),
                                    datetime.combine(days[2], time(9), tz), 'filled', D(100), D(100), 'proof', D(100))
    train = {'features': ['x'], 'mode': 'main', 'stress': None, 'rows': [{'features': (D(1),), 'target': D(0),
              'target_basis': 'supplied_net_cash', 'decision_at': datetime.combine(days[0], time(21), tz),
              'symbol': 'a',
              'label_event_at': train_outcome.event_at, 'label_available_at': train_outcome.available_at}]}
    inner = {'train': train, 'test': [{'decision_at': stamp, 'symbol': s, 'features': (D(i),)}
                                      for s, i in [('a', 1), ('b', 2)]],
             'training_cutoff': datetime.combine(days[3], time(0), tz),
             'test_start': days[3], 'test_end': days[3], 'evaluation_latest_exclusive': cutoff}
    outer_stamp = datetime.combine(days[7], time(21), tz)
    outer = {'train': train, 'test': [{'decision_at': outer_stamp, 'symbol': 'c', 'features': (D(3),)}],
             'training_cutoff': cutoff, 'test_start': days[7], 'test_end': days[7]}
    candidates.extend([TrainingCandidate(FeatureRow(days[0], 'a', {'x': D(1)}),
                                         train['rows'][0]['decision_at'], train_outcome),
                       TrainingCandidate(FeatureRow(days[7], 'c', {'x': D(3)}), outer_stamp, None)])
    def fit_model(spec, rows):
        return lambda test: {(row['decision_at'], row['symbol']): D(2) if row['symbol'] == 'a' else D(1)
                             for row in test}
    kwargs = dict(sessions=days, model_specs={'only': 'a' * 64}, fit_model=fit_model,
                  register_fit=lambda event: True, outcome_verified=lambda item, when: True,
                  selection_metric='top_n_mean_target', top_n=1)
    result = select_and_freeze_outer({'outer': outer, 'inner': [inner]}, candidates, **kwargs)
    assert result['inner_metrics']['only'] == {'mean_selected_target': D('-.1'), 'decision_count': 1}
    contaminated = {**inner, 'train': {**train, 'rows': [{**train['rows'][0], 'label_available_at': cutoff}]}}
    called = []
    with pytest.raises(ValueError, match='training label clock'):
        select_and_freeze_outer({'outer': outer, 'inner': [contaminated]}, candidates,
                                **{**kwargs, 'register_fit': lambda event: called.append(event) or True})
    assert called == []
    leaked = {**outer, 'test': [{**outer['test'][0], 'target': D('100')}]}
    with pytest.raises(ValueError, match='future fields'):
        select_and_freeze_outer({'outer': leaked, 'inner': [inner]}, candidates,
                                **{**kwargs, 'register_fit': lambda event: called.append(event) or True})
    assert called == []
    events = []
    select_and_freeze_outer({'outer': outer, 'inner': [inner]}, candidates,
                            **{**kwargs, 'register_fit': lambda event: events.append(event) or True})
    assert all(event['selection_metric'] == 'top_n_mean_target' and event['top_n'] == 1
               and event['mode'] == 'main' and event['stress'] is None for event in events)
    missing_selected = [replace(candidates[0], outcome=None), *candidates[1:]]
    with pytest.raises(ValueError, match='selected outcome pending'):
        select_and_freeze_outer({'outer': outer, 'inner': [inner]}, missing_selected, **kwargs)
    with pytest.raises(ValueError, match='invalid selection metric'):
        select_and_freeze_outer({'outer': outer, 'inner': [inner]}, candidates, **{**kwargs, 'top_n': 0})
