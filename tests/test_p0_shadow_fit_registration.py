"""Shadow 研究擬合必須先持久登錄；共用校準器的其他使用方式保持獨立。"""
import json
import numpy as np
import pytest

from ml_module import research_trial_registry
from ml_module.arena_fit_registry import ArenaFitRegistrationError, registered_arena_run
from ml_module.boosted_challengers import BoostedShadowChallengerTrainer
from ml_module.historical_training_service import HistoricalTrainingService, HistoricalTrainingSample


def test_shadow_fit_rejects_without_registration_before_model_fit(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('model fit must not execute')
    monkeypatch.setattr('sklearn.ensemble.HistGradientBoostingRegressor.fit', forbidden)
    x = np.asarray([[i] for i in range(20)], dtype=float)
    with pytest.raises(ArenaFitRegistrationError, match='registration required'):
        BoostedShadowChallengerTrainer().fit(dataset_id='s', feature_names=('x',), x=x,
                                             return_target_bp=x[:, 0], downside_target=np.arange(20) % 2)
    rows = tuple(HistoricalTrainingSample(str(i), '2024-01-01', '2024-01-02', '2024-01-02',
                                          (i,), i, i % 2, i) for i in range(20))
    with pytest.raises(ArenaFitRegistrationError, match='registration required'):
        HistoricalTrainingService()._fit_family('hist_gradient_boosting', rows)


def test_boosted_records_each_fit_with_source_hash(tmp_path, monkeypatch):
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    path = tmp_path / 'master_trial_registry_v2.jsonl'
    x = np.asarray([[i] for i in range(20)], dtype=float)
    with registered_arena_run(path, run_id='synthetic', input_hashes={'input': 'a' * 64}):
        BoostedShadowChallengerTrainer(max_iter=2).fit(dataset_id='s', feature_names=('x',), x=x,
                                  return_target_bp=x[:, 0], downside_target=np.arange(20) % 2)
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    assert [row['details']['status'] for row in rows] == ['planned', 'fit_succeeded'] * 2
    from hashlib import sha256
    from pathlib import Path
    source = Path(__file__).resolve().parents[1] / 'ml_module/boosted_challengers.py'
    assert all(row['spec']['source_sha256'] == sha256(source.read_bytes()).hexdigest() for row in rows)
