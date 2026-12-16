import hashlib
import json
from pathlib import Path

import pytest

from colab_distribution import v27_fit_guard, v27_horizons, v27_tree_worker


def test_worker_entrypoints_reject_missing_plan(monkeypatch):
    monkeypatch.delenv('BALDR_V27_PLAN_PATH', raising=False)
    monkeypatch.delenv('BALDR_V27_SESSION', raising=False)
    with pytest.raises(ValueError, match='registered fit plan required'):
        v27_tree_worker.main()
    with pytest.raises(ValueError, match='registered fit plan required'):
        v27_horizons.run()


def test_guard_checks_worker_session_hash_and_fit_key(tmp_path, monkeypatch):
    worker = tmp_path / 'worker.py'
    worker.write_bytes(b'worker contents')
    plan = {'schema': 'baldr.v27.fit-plan.v1', 'session': 'baldr-v27-0123456789',
            'family': 'v27_trees', 'worker_sha256': hashlib.sha256(worker.read_bytes()).hexdigest(),
            'guard_sha256': hashlib.sha256(Path(v27_fit_guard.__file__).read_bytes()).hexdigest(),
            'registry_plan_sha256': 'a' * 64, 'plan_status': 'registered_not_proof_of_fit',
            'fit_keys': [f'{fold}:{model}_{profile}' for fold in ('2022', '2023', '2024', '2025')
                         for profile in ('price', 'flow', 'quarter', 'combined', 'full') for model in ('hgb', 'lgbm')]}
    path = tmp_path / 'fit_plan.json'
    path.write_text(json.dumps(plan))
    monkeypatch.setenv('BALDR_V27_PLAN_PATH', str(path))
    monkeypatch.setenv('BALDR_V27_SESSION', plan['session'])
    accepted = v27_fit_guard.load_plan(str(worker), 'v27_trees')
    v27_fit_guard.require_fit(accepted, '2022:hgb_price')
    with pytest.raises(ValueError, match='absent'):
        v27_fit_guard.require_fit(accepted, 'unplanned')
    altered = {**plan, 'fit_keys': ['unplanned', *plan['fit_keys'][1:]]}
    path.write_text(json.dumps(altered))
    with pytest.raises(ValueError, match='invalid registered fit keys'):
        v27_fit_guard.load_plan(str(worker), 'v27_trees')
    path.write_text(json.dumps(plan))
    worker.write_bytes(b'changed')
    with pytest.raises(ValueError, match='invalid registered fit plan'):
        v27_fit_guard.load_plan(str(worker), 'v27_trees')
