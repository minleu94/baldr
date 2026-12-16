import sqlite3

import pytest

from scripts.research.colab_budget import initialize, reserve, settle


def test_reserve_recovery_settlement_and_limit():
    with sqlite3.connect(":memory:") as db:
        initialize(db, 2500)
        reserve(db, "one", 300)
        reserve(db, "two", 2200)
        with pytest.raises(ValueError, match="budget exceeded"):
            reserve(db, "three", 1)
        settle(db, "one", 10)
        reserve(db, "three", 290)
        with pytest.raises(ValueError, match="settled"):
            settle(db, "one", 0)
        with pytest.raises(ValueError, match="differs"):
            initialize(db, 3000)


def test_v27_failed_start_still_settles_after_runtime_is_released(monkeypatch, tmp_path):
    from decimal import Decimal
    from pathlib import Path
    from ml_module import research_trial_registry
    from scripts.research import run_v27_trees

    balances = iter([(Decimal("20"), Decimal("0"), 0), (Decimal("19.99"), Decimal("0"), 0)])
    monkeypatch.setattr(run_v27_trees, "usage", lambda: next(balances))

    def invoke(args, *unused, **kwargs):
        if args[0] == "new":
            raise RuntimeError("failed")
        return ""

    monkeypatch.setattr(run_v27_trees, "invoke", invoke)
    monkeypatch.setattr(run_v27_trees, "ROOT", tmp_path)
    registry_dir = tmp_path / "output/tasks/p0-ml-research-20261215"
    registry_dir.mkdir(parents=True)
    monkeypatch.setattr(research_trial_registry, "_RESEARCH_ROOT", tmp_path / "output/tasks")
    worker = Path(__file__).resolve().parents[1] / "colab_distribution/v27_tree_worker.py"
    from scripts.research.v27_warmup_source import transform
    project = worker.parents[1]
    stage2 = (project / "output/tasks/ml-arena-stage2-20261123/src/stage2_features.py").read_bytes()
    files = {"worker.py": worker.read_bytes(), "input_license_manifest.json": b"{}",
             "stage2_features.py": transform(stage2),
             "research_causal_price_features.py": (project / "ml_module/research_causal_price_features.py").read_bytes(),
             "causal_adjusted_prices.py": (project / "colab_distribution/causal_adjusted_prices.py").read_bytes(),
             "v27_fit_guard.py": worker.with_name("v27_fit_guard.py").read_bytes()}
    with sqlite3.connect(":memory:") as db:
        initialize(db, 2500)
        with pytest.raises(RuntimeError, match="failed"):
            run_v27_trees.trial(tmp_path, files, Decimal("3"), budget_db=db)
        assert db.execute("SELECT reserved, spent FROM runs").fetchone() == (300, 1)
