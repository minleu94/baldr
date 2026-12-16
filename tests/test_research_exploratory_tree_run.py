from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from ml_module.research_exploratory_tree_run import TAIPEI, run_fold
from ml_module.research_nested_registry import NestedFitRegistrar


def test_unverified_fold_fails_before_any_fit_or_registry_write(tmp_path):
    registry = tmp_path / 'registry.jsonl'
    registrar = NestedFitRegistrar(registry, run_id='test', outer_id='one', input_hashes={'input': 'a' * 64})
    cutoff = datetime(2022, 1, 3, tzinfo=TAIPEI)
    fold = {'formal_pit': False, 'training_authorized': False, 'cloud_upload_authorized': False,
            'cutoff': cutoff, 'train': [], 'predict': []}
    with pytest.raises(ValueError, match='source not verified'):
        run_fold(fold, start=date(2022, 1, 3), end=date(2022, 1, 3),
                 registrar=registrar, verify_input=lambda _: False, fit_key_prefix='outer')
    assert not registry.exists()


def test_future_prediction_payload_rejected_before_fit(tmp_path):
    registrar = NestedFitRegistrar(tmp_path / 'r.jsonl', run_id='test', outer_id='one', input_hashes={'input': 'b' * 64})
    cutoff = datetime(2022, 1, 3, tzinfo=TAIPEI)
    fold = {'formal_pit': False, 'training_authorized': False, 'cloud_upload_authorized': False, 'cutoff': cutoff,
            'train': [{'decision_at': datetime(2021, 1, 1, tzinfo=timezone.utc),
                       'assumed_maturity_at': datetime(2021, 2, 1, tzinfo=timezone.utc)}],
            'predict': [{'decision_at': datetime(2022, 1, 3, 12, tzinfo=timezone.utc), 'symbol': '1',
                         'features': (Decimal('1'), Decimal('2')), 'target': Decimal('3')}]}
    with pytest.raises(ValueError, match='future fields'):
        run_fold(fold, start=date(2022, 1, 3), end=date(2022, 1, 3),
                 registrar=registrar, verify_input=lambda _: True, fit_key_prefix='outer')
    assert not (tmp_path / 'r.jsonl').exists()


def test_verified_fold_registers_each_fit_and_freezes_both_models(tmp_path, monkeypatch):
    import json
    import ml_module.research_exploratory_tree_run as worker
    import ml_module.research_trial_registry as registry_module

    class FakeAdapter:
        spec_hashes = {'hgb': 'a' * 64, 'lgbm': 'b' * 64}

        def __call__(self, family, train, *, registrar, fit_event):
            registrar.require_planned(fit_event)
            return lambda rows: {(r['decision_at'], r['symbol']): Decimal('1') for r in rows}

    monkeypatch.setattr(worker, 'TreeFitAdapter', FakeAdapter)
    monkeypatch.setattr(registry_module, '_RESEARCH_ROOT', tmp_path.resolve())
    registry = tmp_path / 'master_trial_registry_v2.jsonl'
    registrar = NestedFitRegistrar(registry, run_id='test', outer_id='one', input_hashes={'input': 'c' * 64})
    cutoff = datetime(2022, 1, 3, tzinfo=TAIPEI)
    fold = {'formal_pit': False, 'training_authorized': False, 'cloud_upload_authorized': False, 'cutoff': cutoff,
            'train': [{'decision_at': datetime(2021, 1, 1, tzinfo=timezone.utc),
                       'assumed_maturity_at': datetime(2021, 2, 1, tzinfo=timezone.utc)}],
            'predict': [{'decision_at': datetime(2022, 1, 3, 12, tzinfo=timezone.utc), 'symbol': '1',
                         'features': (Decimal('1'), Decimal('2'))}]}
    result = run_fold(fold, start=date(2022, 1, 3), end=date(2022, 1, 3),
                      registrar=registrar, verify_input=lambda _: True, fit_key_prefix='outer')
    assert set(result['models']) == {'hgb', 'lgbm'}
    assert len(registry.read_text().splitlines()) == 4
    assert json.loads(result['models']['hgb']['predictions'])['rows'][0]['score'] == '1'


def test_real_hgb_adapter_connects_to_exploratory_runner(tmp_path, monkeypatch):
    import ml_module.research_exploratory_tree_run as worker
    import ml_module.research_trial_registry as registry_module
    from ml_module.research_nested_trees import TreeFitAdapter as RealAdapter

    class HgbOnlyAdapter:
        def __init__(self):
            self.real = RealAdapter()
            self.spec_hashes = self.real.spec_hashes

        def __call__(self, family, train, *, registrar, fit_event):
            if family == 'hgb':
                return self.real(family, train, registrar=registrar, fit_event=fit_event)
            registrar.require_planned(fit_event)
            return lambda rows: {(r['decision_at'], r['symbol']): Decimal('0') for r in rows}

    monkeypatch.setattr(worker, 'TreeFitAdapter', HgbOnlyAdapter)
    monkeypatch.setattr(registry_module, '_RESEARCH_ROOT', tmp_path.resolve())
    registrar = NestedFitRegistrar(tmp_path / 'master_trial_registry_v2.jsonl', run_id='test-real-hgb',
                                   outer_id='one', input_hashes={'synthetic': 'd' * 64})
    cutoff = datetime(2022, 1, 3, tzinfo=TAIPEI)
    train = [{'decision_at': datetime(2021, 1, 1, tzinfo=timezone.utc),
              'assumed_maturity_at': datetime(2021, 2, 1, tzinfo=timezone.utc),
              'features': (Decimal(i), Decimal(i % 7)), 'target': Decimal(i) / 100} for i in range(60)]
    fold = {'formal_pit': False, 'training_authorized': False, 'cloud_upload_authorized': False,
            'cutoff': cutoff, 'train': train,
            'predict': [{'decision_at': datetime(2022, 1, 3, 12, tzinfo=timezone.utc), 'symbol': '1',
                         'features': (Decimal('1'), Decimal('2'))}]}
    result = run_fold(fold, start=date(2022, 1, 3), end=date(2022, 1, 3),
                      registrar=registrar, verify_input=lambda _: True, fit_key_prefix='outer')
    assert len(result['models']['hgb']['sha256']) == 64
