from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

COLAB_DIR = Path(__file__).resolve().parents[1] / "colab_distribution"
if str(COLAB_DIR) not in sys.path:
    sys.path.insert(0, str(COLAB_DIR))

from baldr_arena.e0_candidate_v2_readonly_adapter import CandidateBundleError  # noqa: E402
from baldr_arena.e0_e3_experiment_runner import CheckpointIdentityMismatchError  # noqa: E402
from baldr_arena.e0_v2_experiment_runner import (  # noqa: E402
    generate_synthetic_e0_v2_bundle,
    run_e0_v2_experiment,
)


def test_e0_v2_synthetic_end_to_end_and_checkpoint_resume(tmp_path: Path) -> None:
    data_path, ev_dir = generate_synthetic_e0_v2_bundle(
        tmp_path / "syn_bundle", num_dates=220, num_symbols=25, seed=42
    )
    ckpt_dir = tmp_path / "ckpts"
    scorecard_path = tmp_path / "scorecard.json"

    report = run_e0_v2_experiment(
        data_path=data_path,
        evidence_dir=ev_dir,
        checkpoint_dir=ckpt_dir,
        output_scorecard=scorecard_path,
        run_id="test_e0_v2_syn",
        test_years=("2023",),
        min_train_dates=60,
        min_train_years=0.1,
        top_n=10,
        seed=42,
    )

    assert report["formal_eligible_rows"] == 0
    assert report["final_holdout_available"] is False
    assert report["overlay_applied_rows"] == 1
    assert report["excluded_rows"] == 1
    assert report["checkpoints"] == {"executed": 2, "reused": 0}
    assert set(report["summary_by_system"].keys()) == {
        "EqualWeight_AllUniverse",
        "FirstNBySymbol_Baseline",
        "Momentum20_Simple_Rule",
        "Ridge",
        "HistGradientBoosting",
    }
    for sys_metrics in report["summary_by_system"].values():
        assert "top_n_missing_label_rate" in sys_metrics
        assert "top_n_selected_slots" in sys_metrics
        assert "mean_fold_top_n_net58_5bp_ref_excess_bp" in sys_metrics
    # 合成資料訊號為正向 momentum20，Momentum20 與模型 IC 應為正
    assert report["summary_by_system"]["Momentum20_Simple_Rule"]["mean_fold_rank_ic"] > 0.2
    assert report["summary_by_system"]["Ridge"]["mean_fold_rank_ic"] > 0.2

    # 續跑應重用 2 個 checkpoints
    resumed = run_e0_v2_experiment(
        data_path=data_path,
        evidence_dir=ev_dir,
        checkpoint_dir=ckpt_dir,
        output_scorecard=scorecard_path,
        run_id="test_e0_v2_syn",
        test_years=("2023",),
        min_train_dates=60,
        min_train_years=0.1,
        top_n=10,
        seed=42,
    )
    assert resumed["checkpoints"] == {"executed": 0, "reused": 2}

    # 變更 seed 必須 fail-closed
    with pytest.raises(CheckpointIdentityMismatchError):
        run_e0_v2_experiment(
            data_path=data_path,
            evidence_dir=ev_dir,
            checkpoint_dir=ckpt_dir,
            output_scorecard=scorecard_path,
            run_id="test_e0_v2_syn",
            test_years=("2023",),
            min_train_dates=60,
            min_train_years=0.1,
            top_n=10,
            seed=99,
        )


def test_e0_v2_fails_closed_on_sha256_mismatch(tmp_path: Path) -> None:
    data_path, ev_dir = generate_synthetic_e0_v2_bundle(
        tmp_path / "syn_bundle", num_dates=220, num_symbols=25, seed=42
    )
    with pytest.raises(CandidateBundleError, match="SHA-256"):
        run_e0_v2_experiment(
            data_path=data_path,
            evidence_dir=ev_dir,
            checkpoint_dir=tmp_path / "ckpts",
            output_scorecard=tmp_path / "scorecard.json",
            expected_sha256="0" * 64,
            test_years=("2023",),
            min_train_dates=60,
            min_train_years=0.1,
        )
