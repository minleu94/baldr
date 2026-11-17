"""Tests for Baldr Arena P1 Workflow Topologies Routing Loader & Runner (v7 + W1..W5)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
COLAB_DIST = REPO_ROOT / "colab_distribution"
if str(COLAB_DIST) not in sys.path:
    sys.path.insert(0, str(COLAB_DIST))

from baldr_arena.e0_e3_experiment_runner import CheckpointIdentityMismatchError  # noqa: E402
from baldr_arena.e0_e3_v7_experiment_runner import (  # noqa: E402
    V7CheckpointManager,
    V7GroupModelFoldCheckpoint,
    _compute_v7_daily_records_payload_sha256,
    build_v7_purged_walk_forward_folds,
    evaluate_daily_ex_ante_candidates,
    summarize_v7_daily_records,
    write_fold_predictions_csv_gz,
)
from baldr_arena.w_routing_v7_loader import (  # noqa: E402
    EXPECTED_COMPANION_BUNDLE_SHA256,
    FORBIDDEN_ROUTING_COLUMN_PREFIXES,
    ROUTING_FULL_LOCAL_FEATURES,
    load_routing_v7_bundles,
)
from baldr_arena.w_routing_v7_runner import (  # noqa: E402
    WORKFLOW_SYSTEM_IDS,
    build_or_load_chronological_oof_store,
    build_routing_walk_forward_folds,
    compute_routing_v7_code_sha256,
    run_routing_cadence_experiment,
    run_routing_v7_full_experiment,
    run_routing_v7_smoke_test,
    select_w4_stage2_training_rows,
)

OUTPUT_DIR = REPO_ROOT / "output"
W2_W6_V3_ZIP = OUTPUT_DIR / "ml_arena_w2_w6_oof_wiring_schema_20261111_v3" / "arena_w2_w6_oof_wiring_schema_v3.zip"


def test_routing_v7_feature_allowlist_and_fail_closed_hash(tmp_path: Path) -> None:
    """Ensure BFI82U and Yahoo US indices are excluded from routing features and bad hashes fail closed."""
    for col in ROUTING_FULL_LOCAL_FEATURES:
        for pref in FORBIDDEN_ROUTING_COLUMN_PREFIXES:
            assert not col.startswith(pref), f"Forbidden feature leaked into routing allowlist: {col}"

    bad_dir = tmp_path / "bad_bundles"
    bad_dir.mkdir(parents=True)
    # Create dummy wrong-hash file for w1_regime_v2 while keeping others missing -> fail-closed
    (bad_dir / "arena_cross_market_e0_e3_input_bundle_v7.zip").write_bytes(b"corrupt")
    with pytest.raises((FileNotFoundError, ValueError)):
        load_routing_v7_bundles(bad_dir, expected_hashes=EXPECTED_COMPANION_BUNDLE_SHA256)


def test_routing_checkpoint_rejects_modified_shared_loader_code(tmp_path: Path) -> None:
    """Modifying w_routing_v7_loader.py must invalidate old routing checkpoints."""
    daily_rec, sample_rows = evaluate_daily_ex_ante_candidates(
        decision_date="2024-01-02",
        sample_ids=[f"observed-{i:04d}-2024-01-02" for i in range(1, 31)],
        symbols=[f"{i:04d}" for i in range(1, 31)],
        predicted_scores_micro_bp=np.array([(31 - i) * 100 for i in range(1, 31)], dtype=np.int64),
        usable_label_flags=np.ones(30, dtype=bool),
        actual_returns_bp_nullable=np.array([(31 - i) * 10 for i in range(1, 31)], dtype=np.int64),
        bundle_label_statuses=["scoped_label_candidate"] * 30,
        scoped_label_origins=["existing_persisted_20d_label"] * 30,
        top_n=20,
    )
    ckpt_dir = tmp_path / "routing_ckpts"
    mgr = V7CheckpointManager(ckpt_dir)
    csv_path = mgr.predictions_path("C1_Global_Regime", "HGB_Protocol", "fold-2024")
    csv_sha, row_cnt = write_fold_predictions_csv_gz(csv_path, sample_rows)
    orig_sha = compute_routing_v7_code_sha256()
    mgr.save_checkpoint(
        V7GroupModelFoldCheckpoint(
            experiment_group="C1_Global_Regime",
            model_id="HGB_Protocol",
            fold_id="fold-2024",
            identity={"run_id": "test_r1", "code_sha256": orig_sha},
            daily_records=(daily_rec,),
            summary=summarize_v7_daily_records((daily_rec,)),
            predictions_relpath=f"predictions/{csv_path.name}",
            predictions_sha256=csv_sha,
            predictions_row_count=row_cnt,
            fit_predict_elapsed_ms=5,
            completed_at_utc="2026-11-12T00:00:00+00:00",
            payload_sha256=_compute_v7_daily_records_payload_sha256((daily_rec,)),
        )
    )

    pkg_copy = tmp_path / "mod_pkg"
    shutil.copytree(COLAB_DIST / "baldr_arena", pkg_copy / "baldr_arena")
    loader_mod = pkg_copy / "baldr_arena" / "w_routing_v7_loader.py"
    loader_mod.write_text(loader_mod.read_text(encoding="utf-8") + "\n# simulated loader edit\n_EDIT = 1\n", encoding="utf-8")

    script = "\n".join(
        [
            "import sys",
            f"sys.path.insert(0, {str(pkg_copy)!r})",
            "from baldr_arena.e0_e3_experiment_runner import CheckpointIdentityMismatchError",
            "from baldr_arena.e0_e3_v7_experiment_runner import V7CheckpointManager",
            "from baldr_arena.w_routing_v7_runner import compute_routing_v7_code_sha256",
            "new_sha = compute_routing_v7_code_sha256()",
            f"assert new_sha != {orig_sha!r}",
            f"mgr = V7CheckpointManager({str(ckpt_dir)!r})",
            "try:",
            "    mgr.load_verified('C1_Global_Regime', 'HGB_Protocol', 'fold-2024', expected_identity={'run_id': 'test_r1', 'code_sha256': new_sha})",
            "except CheckpointIdentityMismatchError as exc:",
            "    assert 'code_sha256' in str(exc)",
            "    print('ROUTING_CODE_MISMATCH_REJECTED')",
            "else:",
            "    raise AssertionError('Expected CheckpointIdentityMismatchError')",
        ]
    )
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "ROUTING_CODE_MISMATCH_REJECTED" in proc.stdout


def test_real_routing_v7_loader_oof_causal_and_smoke(tmp_path: Path) -> None:
    """Load real v7 + W1..W5 companion packs, check 2025-07-15 boundary, and run fold-2024 smoke across 8 systems."""
    routing_data = load_routing_v7_bundles(OUTPUT_DIR)
    assert len(routing_data.v7.all_sample_ids) == 460_950
    assert routing_data.all_routing_features_f32.shape == (460_950, len(ROUTING_FULL_LOCAL_FEATURES))
    assert int(routing_data.all_w3_risk20_usable_mask.sum()) == 442_833

    # Verify late-maturity boundary in W6 maturity index (2025-07-15 must not treat 2025-06-16 as fully matured)
    m_2025_07_15 = routing_data.maturity_by_date["2025-07-15"]
    assert m_2025_07_15["max_fully_matured_prior_decision_date"] < "2025-06-16"
    assert m_2025_07_15["max_any_matured_prior_decision_date"] == "2025-06-16"

    smoke_dir = tmp_path / "routing_smoke"
    report = run_routing_v7_smoke_test(
        routing_data,
        smoke_output_dir=smoke_dir,
        run_id="pytest_p1_routing",
        seed=42,
    )
    assert report["status"] == "passed"
    assert report["code_mismatch_rejection_verified"] is True
    assert set(report["fold_2024_smoke_leaderboard"].keys()) == set(WORKFLOW_SYSTEM_IDS)
    assert report["oof_audit"]["causal_violations"] == 0

    # Cross-validate exported OOF CSV.gz using official W2/W6 v3 validate_oof_and_wiring.py
    oof_gz = smoke_dir / "oof_smoke_cache" / "oof_expert_predictions.csv.gz"
    oof_plain = smoke_dir / "oof_expert_predictions.csv"
    import gzip

    with gzip.open(oof_gz, "rt", encoding="utf-8") as fin:
        oof_plain.write_text(fin.read(), encoding="utf-8")

    validator_code = zipfile.ZipFile(W2_W6_V3_ZIP).read("validate_oof_and_wiring.py").decode("utf-8")
    ns: dict[str, object] = {}
    exec(validator_code, ns)
    val_res = ns["validate_oof_csv"](oof_plain, set(routing_data.v7.all_sample_ids))  # type: ignore[misc]
    assert val_res["status"] == "passed"


def test_routing_full_experiment_subset_and_resume(tmp_path: Path) -> None:
    """Verify full experiment orchestrator (env_sig, W6 hedge weights, checkpoint resume) on a 1-fold subset."""
    routing_data = load_routing_v7_bundles(OUTPUT_DIR, expected_hashes=EXPECTED_COMPANION_BUNDLE_SHA256)
    ckpt_dir = tmp_path / "full_subset_ckpts"
    first = run_routing_v7_full_experiment(
        routing_data,
        checkpoint_dir=ckpt_dir,
        run_id="pytest_routing_full_subset",
        seed=42,
        test_years=("2024",),
        systems=("C0_E0_Baseline", "C1_Global_Regime", "W6_Causal_Hedge_OOF"),
        hgb_max_iter=10,
        bootstrap_draws=20,
    )
    assert first["checkpoint_execution"]["total_units"] == 3
    assert first["checkpoint_execution"]["executed_fresh_units"] == 3
    assert first["checkpoint_execution"]["reused_checkpoint_units"] == 0
    assert (ckpt_dir / "w6_hedge_weights.csv.gz").is_file()
    assert "pre_2025_walk_forward" in first["evaluation_periods"]

    resumed = run_routing_v7_full_experiment(
        routing_data,
        checkpoint_dir=ckpt_dir,
        run_id="pytest_routing_full_subset",
        seed=42,
        test_years=("2024",),
        systems=("C0_E0_Baseline", "C1_Global_Regime", "W6_Causal_Hedge_OOF"),
        hgb_max_iter=10,
        bootstrap_draws=20,
    )
    assert resumed["checkpoint_execution"]["executed_fresh_units"] == 0
    assert resumed["checkpoint_execution"]["reused_checkpoint_units"] == 3


def test_w4_stage2_training_selection_counterexample_and_no_backfill() -> None:
    """Verify W4 Stage-2 ex-ante selection correctly drops unready labels without backfilling rank K+1.

    Counterexample scenario:
      - 150 daily candidates on 2023-01-05 (matching Top-150 daily universe).
      - Candidate 0 (Rank 1): Missing label (unusable).
      - Candidate 1 (Rank 2): Unmatured label (exit after test_start_date).
      - Candidates 2..49 (Ranks 3..50): Mature usable labels.
      - Candidate 50 (Rank 51): Mature usable label.
      - Candidate 51 (Rank 52): Mature usable label.
      - Candidates 52..149 (Ranks 53..150): Mature usable labels.
    
    Guarantees tested:
      - Ex-ante selection picks Top-50 (candidates 0..49) first (150 // 3 = 50).
      - Candidate 0 and Candidate 1 are omitted due to usability/maturity.
      - Exactly 48 rows retained (candidates 2..49).
      - Candidate 50 (Rank 51) is NEVER backfilled.
      - A post-hoc selection (filtering to usable labels first, then taking top 50) erroneously includes Candidate 50 & 51.
    """
    n_cands = 150
    cands_idx = list(range(n_cands))
    test_start_date = "2024-01-02"
    test_start_epoch = 1_704_153_600  # 2024-01-02 00:00:00 UTC

    # Stage 1 scores strictly descending: 0 is highest, 149 is lowest
    s1_scores = np.linspace(150.0, 1.0, n_cands, dtype=np.float64)

    usable_mask = np.ones(n_cands, dtype=bool)
    usable_mask[0] = False  # Candidate 0: unusable / missing label

    exit_dates = ["2023-02-05"] * n_cands
    exit_dates[1] = "2024-02-01"  # Candidate 1: unmatured (exits after 2024-01-02)

    avail_epochs = np.full(n_cands, 1_675_555_200, dtype=np.int64)  # matured in 2023
    avail_epochs[1] = 1_706_745_600  # unmatured

    # Run ex-ante selection
    fine_idx, audit = select_w4_stage2_training_rows(
        train_dates=["2023-01-05"],
        date_to_candidate_indices={"2023-01-05": cands_idx},
        w4_stage1_oof_score_f64=s1_scores,
        usable_label_mask=usable_mask,
        exit_dates=exit_dates,
        avail_epochs=avail_epochs,
        test_start_date=test_start_date,
        test_start_epoch=test_start_epoch,
        min_keep=20,
        max_keep=50,
    )

    # Invariants verification
    assert audit["total_selected_candidates"] == 50
    assert audit["retained_mature_labeled_count"] == 48
    assert audit["omitted_unusable_or_unmatured_count"] == 2
    assert fine_idx.size == 48
    assert list(fine_idx) == list(range(2, 50))

    # Proof that Rank 51 (candidate 50) is NOT backfilled
    assert 50 not in fine_idx
    assert 51 not in fine_idx

    # Counterexample proof: Buggy post-hoc approach produces a DIFFERENT, biased selection
    buggy_filtered_cands = [
        i for i in cands_idx
        if usable_mask[i] and exit_dates[i] < test_start_date and avail_epochs[i] <= test_start_epoch
    ]
    # Candidates 0 and 1 are dropped; remaining are 2..149 (148 candidates)
    buggy_scores = s1_scores[buggy_filtered_cands]
    buggy_top50 = [buggy_filtered_cands[i] for i in np.argsort(-buggy_scores, kind="mergesort")[:50]]

    # The buggy approach includes Candidate 50 and 51 to pad up to 50 rows!
    assert len(buggy_top50) == 50
    assert 50 in buggy_top50
    assert 51 in buggy_top50
    assert set(fine_idx) != set(buggy_top50)


def test_oof_cache_v2_identity_and_tamper_detection(tmp_path: Path) -> None:
    """Verify OOF cache v2 identity verification, csv.gz integrity check, and tampering rejection."""
    import gzip
    import json
    import hashlib
    from baldr_arena.cross_market_v5_loader import compute_file_sha256
    from baldr_arena.e0_e3_experiment_runner import collect_runtime_environment_info

    cache_dir = tmp_path / "oof_v2_cache"
    cache_dir.mkdir(parents=True)
    cache_npz = cache_dir / "oof_cache.npz"
    cache_meta = cache_dir / "oof_cache_identity.json"
    cache_csv_gz = cache_dir / "oof_expert_predictions.csv.gz"

    raw_preds = np.ones((10, 3), dtype=np.float64)
    np.savez_compressed(
        cache_npz,
        raw_preds_f64=raw_preds,
        cs_rank_pct_f64=raw_preds,
        train_max_available_epoch=np.zeros(10, dtype=np.int64),
        w4_stage1_oof_score_f64=np.ones(10, dtype=np.float64),
    )
    with gzip.open(cache_csv_gz, "wt", encoding="utf-8") as gz:
        gz.write("sample_id,y_pred_raw\nobserved-1,1.0\n")

    npz_sha = compute_file_sha256(cache_npz)
    csv_sha = compute_file_sha256(cache_csv_gz)

    class DummyV7Summary:
        bundle_sha256 = "c" * 64

    class DummyV7:
        summary = DummyV7Summary()
        all_sample_ids = [f"s-{i}" for i in range(10)]

    class DummyRoutingData:
        v7 = DummyV7()
        bundle_sha256s = {"b1": "a" * 64}
        def feature_indices(self, cols):
            return [0]

    usable_mask = np.ones(10, dtype=bool)

    usable_hash = hashlib.sha256(np.packbits(usable_mask.astype(np.uint8)).tobytes()).hexdigest()
    bundle_hashes_sha = hashlib.sha256(
        json.dumps(dict(DummyRoutingData.bundle_sha256s), sort_keys=True).encode("utf-8")
    ).hexdigest()
    expert_pools_sha = hashlib.sha256(
        json.dumps({"exp1": ["f1"], "exp2": ["f2"], "exp3": ["f3"]}, sort_keys=True).encode("utf-8")
    ).hexdigest()
    env_info = collect_runtime_environment_info()
    env_sig = {
        "python_version": env_info["python_version"],
        "scikit_learn_version": env_info["scikit_learn_version"],
        "numpy_version": env_info["numpy_version"],
    }

    identity = {
        "schema_version": "baldr.arena.w2_w6_chronological_oof_cache.v2",
        "run_id": "test_oof_v2",
        "code_sha256": compute_routing_v7_code_sha256(),
        "bundle_hashes_sha256": bundle_hashes_sha,
        "expert_pools_sha256": expert_pools_sha,
        "v7_bundle_sha256": DummyV7Summary.bundle_sha256,
        "usable_label_mask_sha256": usable_hash,
        "seed": 42,
        "oof_start_year": 2016,
        "hgb_max_iter": 100,
        "expert_names": ["exp1", "exp2", "exp3"],
        "env_signature": env_sig,
    }
    meta_payload = {
        "identity": identity,
        "npz_sha256": npz_sha,
        "oof_csv_gz_sha256": csv_sha,
        "coverage_audit": {"quarterly_windows": 10},
    }
    cache_meta.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")

    # Mock EXPERT_FEATURE_POOLS to match identity
    import baldr_arena.w_routing_v7_runner as runner_mod
    orig_pools = runner_mod.EXPERT_FEATURE_POOLS
    runner_mod.EXPERT_FEATURE_POOLS = {"exp1": ("f1",), "exp2": ("f2",), "exp3": ("f3",)}
    try:
        # 1. Tamper .csv.gz byte: must be rejected on load
        with gzip.open(cache_csv_gz, "wt", encoding="utf-8") as gz:
            gz.write("sample_id,y_pred_raw\nobserved-1,2.0\n")  # modified content

        with pytest.raises(CheckpointIdentityMismatchError, match="oof_expert_predictions.csv.gz SHA-256 不符"):
            build_or_load_chronological_oof_store(
                DummyRoutingData(),  # type: ignore[arg-type]
                usable_label_mask=usable_mask,
                checkpoint_dir=cache_dir,
                run_id="test_oof_v2",
                seed=42,
            )

        # Restore .csv.gz
        with gzip.open(cache_csv_gz, "wt", encoding="utf-8") as gz:
            gz.write("sample_id,y_pred_raw\nobserved-1,1.0\n")

        # 2. Tamper .npz byte: must be rejected on load
        cache_npz.write_bytes(b"tampered npz bytes")
        with pytest.raises(CheckpointIdentityMismatchError, match=r"\.npz SHA-256 不符"):
            build_or_load_chronological_oof_store(
                DummyRoutingData(),  # type: ignore[arg-type]
                usable_label_mask=usable_mask,
                checkpoint_dir=cache_dir,
                run_id="test_oof_v2",
                seed=42,
            )

        # Restore .npz
        np.savez_compressed(
            cache_npz,
            raw_preds_f64=raw_preds,
            cs_rank_pct_f64=raw_preds,
            train_max_available_epoch=np.zeros(10, dtype=np.int64),
            w4_stage1_oof_score_f64=np.ones(10, dtype=np.float64),
        )

        # 3. Tamper identity code_sha256: must be rejected
        meta_payload["identity"]["code_sha256"] = "0" * 64
        cache_meta.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")
        with pytest.raises(CheckpointIdentityMismatchError, match="身分驗證失敗"):
            build_or_load_chronological_oof_store(
                DummyRoutingData(),  # type: ignore[arg-type]
                usable_label_mask=usable_mask,
                checkpoint_dir=cache_dir,
                run_id="test_oof_v2",
                seed=42,
            )
    finally:
        runner_mod.EXPERT_FEATURE_POOLS = orig_pools


def test_cadence_folds_annual_and_quarterly_exact_dates() -> None:
    """Verify Annual (5 folds) and Quarterly (20 folds) span identical 1,216 pre-2025 trading days."""
    from baldr_arena.cross_market_v7_loader import load_cross_market_v7_bundle

    v7_zip = OUTPUT_DIR / "ml_arena_cross_market_e0_e3_input_bundle_20261111_v7" / "arena_cross_market_e0_e3_input_bundle_v7.zip"
    v7 = load_cross_market_v7_bundle(v7_zip)

    _, _, ann_folds, ann_audit = build_routing_walk_forward_folds(v7, cadence="annual")
    _, _, qtr_folds, qtr_audit = build_routing_walk_forward_folds(v7, cadence="quarterly")

    # Annual pre-2025 folds: 2020..2024 (5 folds)
    ann_pre2025 = [f for f in ann_folds if f.period_role == "pre_2025_walk_forward"]
    assert len(ann_pre2025) == 5
    ann_dates: list[str] = []
    for f in ann_pre2025:
        # Collect unique test dates from candidate rows
        f_dates = sorted(set(v7.all_decision_dates[i] for i in f.test_candidate_indices))
        ann_dates.extend(f_dates)
    assert len(ann_dates) == 1_216, f"Expected 1216 days, got {len(ann_dates)}"

    # Quarterly pre-2025 folds: 2020-Q1..2024-Q4 (20 folds)
    qtr_pre2025 = [f for f in qtr_folds if f.period_role == "pre_2025_walk_forward"]
    assert len(qtr_pre2025) == 20
    qtr_dates: list[str] = []
    for f in qtr_pre2025:
        f_dates = sorted(set(v7.all_decision_dates[i] for i in f.test_candidate_indices))
        qtr_dates.extend(f_dates)
        # Every quarterly fold must satisfy >= 5.0 years training
        assert float(f.train_span_years) >= 5.0
        assert f.train_unique_dates >= 1000
        assert f.holdout_status == "unavailable"

    assert len(qtr_dates) == 1_216, f"Expected 1216 days, got {len(qtr_dates)}"

    # Mathematical identity: the sets of pre-2025 test dates are 100% identical
    assert set(ann_dates) == set(qtr_dates)
    assert ann_dates == qtr_dates

    # Check 2025 development folds
    ann_2025 = [f for f in ann_folds if f.period_role == "development_only"]
    assert len(ann_2025) == 1
    assert ann_2025[0].test_unique_dates == 243

    qtr_2025 = [f for f in qtr_folds if f.period_role == "development_only"]
    assert len(qtr_2025) == 4
    assert sum(f.test_unique_dates for f in qtr_2025) == 243
