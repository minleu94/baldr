"""本機競技場擬合前持久登錄與失敗紀錄。"""
import json
import ast
from pathlib import Path

import pytest

from ml_module import research_trial_registry
from ml_module.arena_fit_registry import ArenaFitRegistrationError, registered_arena_run, registered_fit


class Model:
    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail

    def get_params(self, deep=True):
        return {'fail': self.fail}

    def fit(self, x, y):
        self.calls += 1
        if self.fail:
            raise ValueError('synthetic failure')
        return self


def test_requires_scope_before_fit():
    model = Model()
    with pytest.raises(ArenaFitRegistrationError, match='registration required'):
        registered_fit(model, [1], [2])
    assert model.calls == 0


def test_persists_plan_success_and_failure_and_rejects_reuse(monkeypatch, tmp_path):
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    path = tmp_path / 'master_trial_registry_v2.jsonl'
    with registered_arena_run(path, run_id='test', input_hashes={'synthetic': 'a' * 64}):
        assert registered_fit(Model(), [1], [2]).calls == 1
        with pytest.raises(ValueError, match='synthetic failure'):
            registered_fit(Model(fail=True), [1], [2])
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    assert [row['details']['status'] for row in rows] == [
        'planned', 'fit_succeeded', 'planned', 'fit_failed'
    ]
    assert all(not row['formal_pit'] and not row['promotion_eligible'] for row in rows)
    model = Model()
    with registered_arena_run(path, run_id='test', input_hashes={'synthetic': 'a' * 64}):
        with pytest.raises(ArenaFitRegistrationError, match='persisted'):
            registered_fit(model, [1], [2])
    assert model.calls == 0


def test_cannot_fit_if_registry_is_corrupt(monkeypatch, tmp_path):
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    path = tmp_path / 'master_trial_registry_v2.jsonl'
    path.write_text('incomplete', encoding='utf-8')
    model = Model()
    with registered_arena_run(path, run_id='test', input_hashes={'synthetic': 'a' * 64}):
        with pytest.raises(ArenaFitRegistrationError, match='persisted'):
            registered_fit(model, [1], [2])
    assert model.calls == 0


def test_model_sees_its_plan_before_fit(monkeypatch, tmp_path):
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    path = tmp_path / 'master_trial_registry_v2.jsonl'

    class ObservingModel(Model):
        def fit(self, x, y):
            rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
            assert [row['details']['status'] for row in rows] == ['planned']
            return super().fit(x, y)

    with registered_arena_run(path, run_id='test', input_hashes={'synthetic': 'a' * 64}):
        registered_fit(ObservingModel(), [1], [2])


def test_local_arena_has_no_direct_fit_calls():
    source = Path(__file__).resolve().parents[1] / 'ml_module/arena_offline_skeleton.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    assert not [node for node in calls if isinstance(node.func, ast.Attribute)
                and node.func.attr in {'fit', 'fit_transform', 'partial_fit', 'fit_predict'}]
    assert sum(isinstance(node.func, ast.Name) and node.func.id == 'registered_fit' for node in calls) == 7
