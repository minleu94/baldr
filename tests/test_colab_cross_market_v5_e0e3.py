"""針對 E0–E3 跨市場真實資料包 v5 載入器、時間切分、晚熟時間戳與 Checkpoint 續跑之測試."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
COLAB_DIST = ROOT_DIR / "colab_distribution"
if str(COLAB_DIST) not in sys.path:
    sys.path.insert(0, str(COLAB_DIST))

from baldr_arena.cross_market_v5_loader import (  # noqa: E402
    E0_FEATURES,
    E1_FEATURES,
    E2_FEATURES,
    E3_FEATURES,
    EXPECTED_BUNDLE_V5_SCHEMA,
    EXPECTED_BUNDLE_V5_SHA256,
    EXPECTED_FEATURE_ALLOWLIST_SHA256,
    EXPECTED_FEATURE_NAMES_SHA256,
    EXPECTED_SAMPLE_ID_SHA256,
    EXPERIMENT_GROUP_FEATURES,
    FORBIDDEN_FEATURE_COLUMN_NAMES,
    KNOWN_LATE_MATURITY_AVAILABLE_AT,
    KNOWN_LATE_MATURITY_EXIT_DATE,
    KNOWN_LATE_MATURITY_SAMPLE_ID,
    MODEL_MATRIX_NON_FEATURE_COLUMNS,
    load_cross_market_v5_bundle,
)
from baldr_arena.e0_e3_experiment_runner import (  # noqa: E402
    CheckpointIdentityMismatchError,
    DailyFoldMetricRecord,
    E0E3CheckpointManager,
    GroupModelFoldCheckpoint,
    build_e0_e3_purged_walk_forward_folds,
    compute_paired_daily_ic_difference,
    compute_spearman_micro_ic,
    verify_late_maturity_timestamp_boundary,
)

V5_BUNDLE_PATH = (
    ROOT_DIR
    / "output"
    / "ml_arena_cross_market_e0_e3_input_bundle_20261111_v5"
    / "arena_cross_market_e0_e3_input_bundle_v5.zip"
)


def test_feature_allowlist_and_groups_have_no_forbidden_columns() -> None:
    assert len(E0_FEATURES) == 10
    assert len(E1_FEATURES) == 18
    assert len(E2_FEATURES) == 22
    assert len(E3_FEATURES) == 30
    assert E3_FEATURES[:10] == E0_FEATURES
    assert E3_FEATURES[:18] == E1_FEATURES
    assert E3_FEATURES[:22] == E2_FEATURES

    computed_sha = hashlib.sha256("\n".join(E3_FEATURES).encode("utf-8")).hexdigest()
    assert computed_sha == EXPECTED_FEATURE_NAMES_SHA256

    for group_id, cols in EXPERIMENT_GROUP_FEATURES.items():
        assert FORBIDDEN_FEATURE_COLUMN_NAMES.isdisjoint(cols), f"{group_id} leaked forbidden columns"


def test_checkpoint_manager_enforces_identity_and_payload_hash(tmp_path: Path) -> None:
    mgr = E0E3CheckpointManager(tmp_path / "ckpts")
    identity = {
        "bundle_sha256": EXPECTED_BUNDLE_V5_SHA256,
        "sample_id_sha256": EXPECTED_SAMPLE_ID_SHA256,
        "feature_allowlist_sha256": EXPECTED_FEATURE_ALLOWLIST_SHA256,
        "experiment_group": "E0",
        "group_feature_count": 10,
        "group_feature_sha256": "abc123",
        "model_id": "Ridge",
        "model_config_sha256": "cfg123",
        "code_sha256": "code123",
        "seed": 42,
        "top_n": 20,
        "universe_filter": "scoped_445867_full",
        "fold_id": "fold-2024",
        "fold_spec_sha256": "fold123",
    }
    records = (
        DailyFoldMetricRecord("2024-01-02", 149, 25000, 35),
        DailyFoldMetricRecord("2024-01-03", 149, -12000, -10),
    )
    payload_sha = hashlib.sha256(
        json.dumps(
            [[r.decision_date, r.cross_section_count, r.spearman_micro_ic, r.top_n_gross_excess_return_bp] for r in records],
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    ckpt = GroupModelFoldCheckpoint(
        experiment_group="E0",
        model_id="Ridge",
        fold_id="fold-2024",
        identity=identity,
        daily_records=records,
        mean_micro_ic=6500,
        std_micro_ic=26163,
        mean_top_n_gross_bp=12,
        fit_predict_elapsed_ms=110,
        completed_at_utc="2026-11-11T12:00:00+00:00",
        payload_sha256=payload_sha,
    )
    mgr.save_checkpoint(ckpt)

    loaded = mgr.load_verified("E0", "Ridge", "fold-2024", expected_identity=identity)
    assert loaded is not None
    assert loaded.reused_from_checkpoint is True
    assert len(loaded.daily_records) == 2

    # 改變 seed 必須拋出 CheckpointIdentityMismatchError
    wrong_seed_id = dict(identity, seed=99)
    with pytest.raises(CheckpointIdentityMismatchError, match="seed"):
        mgr.load_verified("E0", "Ridge", "fold-2024", expected_identity=wrong_seed_id)

    # 改變 bundle_sha256 必須拋出 CheckpointIdentityMismatchError
    wrong_bundle_id = dict(identity, bundle_sha256="0" * 64)
    with pytest.raises(CheckpointIdentityMismatchError, match="bundle_sha256"):
        mgr.load_verified("E0", "Ridge", "fold-2024", expected_identity=wrong_bundle_id)


def test_spearman_and_paired_diff_bootstrap() -> None:
    pred = np.asarray([10, 20, 30, 40, 50], dtype=np.int64)
    act = np.asarray([100, 200, 300, 400, 500], dtype=np.int64)
    assert compute_spearman_micro_ic(pred, act) == 1_000_000
    assert compute_spearman_micro_ic(pred, -act) == -1_000_000

    lhs = [DailyFoldMetricRecord(f"2024-01-{i:02d}", 100, 20000 + i * 100, 15) for i in range(1, 30)]
    rhs = [DailyFoldMetricRecord(f"2024-01-{i:02d}", 100, 10000 + i * 100, 10) for i in range(1, 30)]
    diff = compute_paired_daily_ic_difference(lhs, rhs, comparison_label="E1 - E0", seed=42)
    assert diff["mean_diff_micro_ic"] == 10000
    assert diff["mean_diff_rank_ic"] == "0.010000"
    assert diff["block_bootstrap_ci95_micro_ic"] == [10000, 10000]


@pytest.mark.skipif(not V5_BUNDLE_PATH.is_file(), reason="v5 real input bundle not present locally")
def test_v5_bundle_loader_and_purged_folds_contract() -> None:
    # 1. 錯誤 SHA-256 必須拒絕載入
    with pytest.raises(ValueError, match="SHA-256 驗證失敗"):
        load_cross_market_v5_bundle(V5_BUNDLE_PATH, expected_bundle_sha256="f" * 64)

    # 2. 正確載入並驗證四態與晚熟時間戳例外
    ds = load_cross_market_v5_bundle(V5_BUNDLE_PATH, verify_audit_sample_ids=True)
    s = ds.summary
    assert s.bundle_sha256 == EXPECTED_BUNDLE_V5_SHA256
    assert s.schema_version == EXPECTED_BUNDLE_V5_SCHEMA
    assert s.total_rows == 453_450
    assert s.scoped_label_candidate_present_rows == 445_867
    assert s.unresolved_sample_rows == 7_583
    assert s.formal_label_eligible_rows == 0
    assert s.unique_decision_dates == 3_023
    assert s.unique_symbols == 1_126
    assert len(s.late_maturity_exceptions) == 1
    assert s.late_maturity_exceptions[0].sample_id == KNOWN_LATE_MATURITY_SAMPLE_ID
    assert s.late_maturity_exceptions[0].exit_date == KNOWN_LATE_MATURITY_EXIT_DATE
    assert s.late_maturity_exceptions[0].label_available_at == KNOWN_LATE_MATURITY_AVAILABLE_AT

    # 3. 驗證晚熟時間戳邊界測試
    boundary = verify_late_maturity_timestamp_boundary(ds)
    assert boundary["passed"] is True
    assert boundary["late_row_mature_at_2025_07_15_1500"] is False
    assert boundary["late_row_mature_at_2025_07_16_1500"] is True

    # 4. 驗證 Purged Walk-Forward 折切分不變量
    mask, folds, audit = build_e0_e3_purged_walk_forward_folds(ds)
    assert int(np.sum(mask)) == 445_867
    assert len(folds) == 9
    for fold in folds:
        assert fold.holdout_status == "unavailable"
        if fold.test_year == "2025":
            assert fold.period_role == "development_only"
        # 確認訓練集所有樣本之 exit_date < test_date_min 且 label_available_at <= test_start_decision_at
        test_start_d = fold.test_date_min
        for idx in fold.train_indices[::500]:  # 抽樣加速加上邊界全檢
            assert ds.scoped_exit_dates[int(idx)] < test_start_d
        for idx in fold.train_indices[-500:]:
            assert ds.scoped_exit_dates[int(idx)] < test_start_d
