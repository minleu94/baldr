"""驗證獨立 P0 擬合帳本的登錄及失敗防線。"""
import json

import numpy as np
import pytest

from sklearn.linear_model import Ridge
from ml_module.arena_fit_registry import ArenaFitRegistrationError, registered_arena_run, registered_fit
from ml_module import research_trial_registry


def test_registered_regression_requires_and_records_each_fit(tmp_path, monkeypatch):
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path)
    x = np.arange(30, dtype=np.float64).reshape(15, 2)
    y = np.arange(15, dtype=np.float64)
    with pytest.raises(ArenaFitRegistrationError, match='registration required'):
        registered_fit(Ridge(), x, y)
    registry = tmp_path / 'master_trial_registry_v2.jsonl'
    with registered_arena_run(registry, run_id='current-restated-test', input_hashes={'fixture': 'a' * 64}):
        registered_fit(Ridge(), x, y)
        registered_fit(Ridge(), x, y)
    records = [json.loads(line) for line in registry.read_text(encoding='utf-8').splitlines()]
    assert [row['details']['status'] for row in records] == ['planned', 'fit_succeeded'] * 2
    assert len({row['fit_key'] for row in records}) == 4


def test_persist_failure_precedes_model_fit(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(Ridge, 'fit', lambda *args, **kwargs: called.append(True))
    registry = tmp_path / 'outside' / 'master_trial_registry_v2.jsonl'
    with registered_arena_run(registry, run_id='test', input_hashes={'fixture': 'a' * 64}):
        with pytest.raises(ArenaFitRegistrationError, match='persisted'):
            registered_fit(Ridge(), np.ones((10, 2)), np.ones(10))
    assert called == []
