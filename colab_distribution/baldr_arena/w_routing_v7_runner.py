"""Baldr Arena P1 Workflow Topologies Routing Runner (C0, C1, W1, W3, W4, W5, W2, W6).

Pre-registered comparison across unified 460,950-row Top-150 daily universe
(E0-E3 v7 + W1/W2-W6/W3/W4/W5 companion bundles):
  - C0_E0_Baseline: Global single HGB on E0 (10 local features)
  - C1_Global_Regime: Global single HGB on full 36 causal local + regime + factor + attr features
  - W1_Regime_HardGate: Hard-gated 2x2 causal market regime specialist HGBs
  - W3_Risk_Cascade: Tail-risk classifier screening top 20% risky names/day -> Stage-2 HGB ranker
  - W4_Coarse_To_Fine: Expanding OOF Stage-1 coarse Ridge Top-50 -> Stage-2 fine HGB ranker
  - W5_Hierarchical_Regime_Mcap: Dual-condition (2x2 regime x mcap tercile) specialists + parent fallback
  - W2_Soft_MoE_OOF: Regime-conditioned Ridge meta-blend over causal quarterly OOF experts
  - W6_Causal_Hedge_OOF: Delayed-feedback online Hedge over 21d-matured causal OOF expert ICs

Anti-leakage & methodology guarantees:
  - Fixed >= 5.0-year purged walk-forward splits (fold-2020..fold-2024 primary;
    fold-2025-dev development_only; fold-2026-dev exploratory; holdout unavailable).
  - Ex-ante full 150-candidate ranking BEFORE checking label availability
    (no 0-fill, no ex-post rank-21 backfill).
  - HistGradientBoostingRegressor & Classifier strictly enforce early_stopping=False
    and verify do_early_stopping_ is False, len(validation_score_) == 0, n_iter_ == max_iter.
  - Checkpoint identity binds code SHA-256 across all shared loader/runner modules,
    all companion bundle SHA-256s, run_id, seed, fold specs, and package environment.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import gzip
import hashlib
import json
from pathlib import Path
import time
from typing import Any, Callable, Mapping, Sequence

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from .cross_market_v5_loader import E0_FEATURES, compute_file_sha256, parse_aware_iso_timestamp
from .cross_market_v7_loader import (
    CrossMarketV7LoadedDataset,
    KNOWN_LATE_MATURITY_SAMPLE_ID,
    SENTINEL_MISSING_TARGET_BP,
)
from .e0_e3_experiment_runner import (
    CheckpointIdentityMismatchError,
    MICRO_IC_SCALE,
    collect_runtime_environment_info,
    compute_spearman_micro_ic,
)
from .e0_e3_v7_experiment_runner import (
    DEFAULT_V7_TEST_YEARS,
    MATURE_EVAL_CUTOFF_DECISION_DATE,
    DailyExAnteEvalRecord,
    V7CheckpointManager,
    V7GroupModelFoldCheckpoint,
    V7WalkForwardFold,
    _compute_v7_daily_records_payload_sha256,
    build_v7_purged_walk_forward_folds,
    compute_arena_modules_code_sha256,
    evaluate_daily_ex_ante_candidates,
    recompute_daily_records_from_predictions_csv_gz,
    summarize_v7_daily_records,
    compute_v7_paired_daily_ic_difference,
    write_fold_predictions_csv_gz,
)
from .w_routing_v7_loader import (
    EXPERT_FEATURE_POOLS,
    ROUTING_FULL_LOCAL_FEATURES,
    W3_STAGE1_RISK_FEATURES,
    W4_SHORT_CORE_FEATURES,
    W5_STOCK_ATTRIBUTE_FEATURES,
    RoutingV7LoadedDataset,
)

DEFAULT_ROUTING_V7_RUN_ID = "baldr_p1_cadence_routing_v7_20261114_r1"

ROUTING_V7_CODE_DEPENDENCIES: tuple[str, ...] = (
    "__init__.py",
    "cross_market_v5_loader.py",
    "cross_market_v7_loader.py",
    "e0_e3_experiment_runner.py",
    "e0_e3_v7_experiment_runner.py",
    "w_routing_v7_loader.py",
    "w_routing_v7_runner.py",
)

WORKFLOW_SYSTEM_IDS: tuple[str, ...] = (
    "C0_E0_Baseline",
    "C1_Global_Regime",
    "W1_Regime_HardGate",
    "W3_Risk_Cascade",
    "W4_Coarse_To_Fine",
    "W5_Hierarchical_Regime_Mcap",
    "W2_Soft_MoE_OOF",
    "W6_Causal_Hedge_OOF",
)

CORE_WORKFLOW_BENCHMARK_ID = "C1_Global_Regime"


def _dates_to_yyyymmdd_int32(dates: Sequence[str], *, missing_sentinel: int = 99999999) -> np.ndarray:
    """Convert YYYY-MM-DD strings into int32 YYYYMMDD integers for fast vectorized comparisons."""
    out = np.empty(len(dates), dtype=np.int32)
    for i, d in enumerate(dates):
        if len(d) == 10 and d[4] == "-" and d[7] == "-":
            out[i] = int(d[:4] + d[5:7] + d[8:10])
        else:
            out[i] = missing_sentinel
    return out


def compute_routing_v7_code_sha256() -> str:
    """Compute reproducible SHA-256 covering all loader, shared, and routing runner modules."""
    return compute_arena_modules_code_sha256(
        package_dir=Path(__file__).resolve().parent,
        module_names=ROUTING_V7_CODE_DEPENDENCIES,
    )


def get_hgb_regressor_params(seed: int = 42, *, max_iter: int = 100) -> dict[str, Any]:
    return {
        "loss": "squared_error",
        "learning_rate": 0.05,
        "max_iter": max_iter,
        "max_leaf_nodes": 31,
        "max_depth": 6,
        "min_samples_leaf": 50,
        "l2_regularization": 1.0,
        "early_stopping": False,
        "random_state": seed,
    }


def get_hgb_classifier_params(seed: int = 42, *, max_iter: int = 80) -> dict[str, Any]:
    return {
        "learning_rate": 0.05,
        "max_iter": max_iter,
        "max_leaf_nodes": 31,
        "max_depth": 5,
        "min_samples_leaf": 50,
        "l2_regularization": 1.0,
        "early_stopping": False,
        "random_state": seed,
    }


def _assert_hgb_no_random_early_stopping(model: Any, expected_max_iter: int) -> dict[str, Any]:
    """Verify post-fit scikit-learn HistGradientBoosting attributes confirm early_stopping=False."""
    if getattr(model, "early_stopping", None) is not False:
        raise ValueError("HistGradientBoosting.early_stopping 必須為 False。")
    if getattr(model, "do_early_stopping_", None) is not False:
        raise ValueError(
            f"HistGradientBoosting.do_early_stopping_ 必須為 False，實際={getattr(model, 'do_early_stopping_', None)!r}"
        )
    val_score = getattr(model, "validation_score_", None)
    if val_score is None or len(val_score) != 0:
        raise ValueError(
            f"HistGradientBoosting 不應產生 validation_score_ (len={len(val_score) if val_score is not None else 'missing'})"
        )
    train_score = getattr(model, "train_score_", None)
    if train_score is not None and len(train_score) != 0:
        raise ValueError(f"early_stopping=False 下不應產生 train_score_ (len={len(train_score)})")
    n_iter_actual = int(getattr(model, "n_iter_", 0))
    if n_iter_actual != expected_max_iter:
        raise ValueError(
            f"HistGradientBoosting 應執行固定 max_iter={expected_max_iter}，實際 n_iter_={n_iter_actual}"
        )
    return {
        "n_iter_actual": n_iter_actual,
        "do_early_stopping_": False,
        "validation_score_len": 0,
        "early_stopping_enabled": False,
    }


def _fit_hgb_regressor(
    X_train: np.ndarray,
    y_train_bp: np.ndarray,
    *,
    seed: int,
    max_iter: int = 100,
) -> tuple[HistGradientBoostingRegressor, dict[str, Any]]:
    from .legacy_fit_guard import reject_unregistered_legacy_fit
    reject_unregistered_legacy_fit()
    params = get_hgb_regressor_params(seed=seed, max_iter=max_iter)
    model = HistGradientBoostingRegressor(**params)
    model.fit(X_train.astype(np.float64), y_train_bp.astype(np.float64))
    diag = _assert_hgb_no_random_early_stopping(model, expected_max_iter=max_iter)
    return model, diag


def _fit_predict_ridge_with_train_median_impute(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
    *,
    alpha: float = 100.0,
) -> np.ndarray:
    """Fit Ridge strictly using training-fold column medians for warmup NaNs and train-only StandardScaler."""
    from .legacy_fit_guard import reject_unregistered_legacy_fit
    reject_unregistered_legacy_fit()
    X_tr = X_train.astype(np.float64, copy=True)
    X_te = X_test.astype(np.float64, copy=True)
    col_medians = np.nanmedian(X_tr, axis=0)
    col_medians = np.where(np.isfinite(col_medians), col_medians, 0.0)
    tr_nan = ~np.isfinite(X_tr)
    if tr_nan.any():
        r_idx, c_idx = np.where(tr_nan)
        X_tr[r_idx, c_idx] = col_medians[c_idx]
    te_nan = ~np.isfinite(X_te)
    if te_nan.any():
        r_idx, c_idx = np.where(te_nan)
        X_te[r_idx, c_idx] = col_medians[c_idx]

    scaler = StandardScaler()
    X_tr_s = scaler.fit_transform(X_tr)
    X_te_s = scaler.transform(X_te)
    model = Ridge(alpha=alpha, fit_intercept=True, solver="svd")
    model.fit(X_tr_s, y_train.astype(np.float64))
    preds = np.asarray(model.predict(X_te_s), dtype=np.float64)
    if not np.all(np.isfinite(preds)):
        raise ValueError("Ridge 產生非有限預測值。")
    return preds


def _scores_to_cs_rank_pct_by_date(
    dates: Sequence[str],
    scores_f64: np.ndarray,
) -> np.ndarray:
    """Convert raw scores into within-decision-date percentile ranks in [0, 1]."""
    out = np.empty(len(dates), dtype=np.float64)
    date_to_pos: dict[str, list[int]] = defaultdict(list)
    for idx, d in enumerate(dates):
        date_to_pos[d].append(idx)
    for pos_list in date_to_pos.values():
        pos = np.asarray(pos_list, dtype=np.int64)
        vals = scores_f64[pos]
        n = vals.size
        if n <= 1:
            out[pos] = 0.5
        else:
            # Average rank using double argsort (exact deterministic tie handling when sorted)
            order = np.argsort(vals, kind="mergesort")
            ranks = np.empty(n, dtype=np.float64)
            ranks[order] = np.arange(n, dtype=np.float64) / float(n - 1)
            out[pos] = ranks
    return out


@dataclass(frozen=True)
class ChronologicalOOFStore:
    """Strictly purged expanding quarterly OOF predictions for W2/W6 experts + W4 Stage-1."""

    expert_names: tuple[str, ...]
    # Shape: (460,950, len(expert_names)), NaN before OOF coverage start (2016-01-01)
    raw_preds_f64: np.ndarray
    # Shape: (460,950, len(expert_names)), cross-sectional [0, 1] percentile rank per day
    cs_rank_pct_f64: np.ndarray
    # Shape: (460,950,), train_max_label_available_at epoch used for that row's OOF prediction
    train_max_available_epoch: np.ndarray
    # Shape: (460,950,), Stage-1 Ridge coarse OOF score for W4_Coarse_To_Fine
    w4_stage1_oof_score_f64: np.ndarray
    # Coverage & causal invariants summary
    coverage_audit: Mapping[str, Any]
    oof_artifact_sha256: str


def build_or_load_chronological_oof_store(
    routing_data: RoutingV7LoadedDataset,
    *,
    usable_label_mask: np.ndarray,
    checkpoint_dir: Path,
    run_id: str,
    seed: int = 42,
    oof_start_year: int = 2016,
    hgb_max_iter: int = 100,
) -> ChronologicalOOFStore:
    """Build or verify cached strictly chronological purged quarterly OOF predictions.

    Every OOF window [q_start .. q_end] uses ONLY training rows with:
      - exit_date < q_start_date
      - label_available_epoch <= q_start_decision_epoch
    satisfying `train_max_label_available_at <= decision_at(T)` (W2/W6 v3 contract).
    """
    v7 = routing_data.v7
    n_rows = len(v7.all_sample_ids)
    expert_names = tuple(EXPERT_FEATURE_POOLS.keys())
    expert_col_indices = {name: routing_data.feature_indices(cols) for name, cols in EXPERT_FEATURE_POOLS.items()}
    w4_stage1_cols = routing_data.feature_indices(
        E0_FEATURES + W4_SHORT_CORE_FEATURES + W5_STOCK_ATTRIBUTE_FEATURES
    )

    code_sha = compute_routing_v7_code_sha256()
    usable_hash = hashlib.sha256(np.packbits(usable_label_mask.astype(np.uint8)).tobytes()).hexdigest()
    bundle_hashes_sha = hashlib.sha256(
        json.dumps(dict(routing_data.bundle_sha256s), sort_keys=True).encode("utf-8")
    ).hexdigest()
    expert_pools_sha = hashlib.sha256(
        json.dumps({k: list(v) for k, v in sorted(EXPERT_FEATURE_POOLS.items())}, sort_keys=True).encode("utf-8")
    ).hexdigest()
    env_info = collect_runtime_environment_info()
    env_sig = {
        "python_version": env_info["python_version"],
        "scikit_learn_version": env_info["scikit_learn_version"],
        "numpy_version": env_info["numpy_version"],
    }
    expected_identity = {
        "schema_version": "baldr.arena.w2_w6_chronological_oof_cache.v2",
        "run_id": run_id,
        "code_sha256": code_sha,
        "bundle_hashes_sha256": bundle_hashes_sha,
        "expert_pools_sha256": expert_pools_sha,
        "v7_bundle_sha256": v7.summary.bundle_sha256,
        "usable_label_mask_sha256": usable_hash,
        "seed": seed,
        "oof_start_year": oof_start_year,
        "hgb_max_iter": hgb_max_iter,
        "expert_names": list(expert_names),
        "env_signature": env_sig,
    }

    cache_npz = checkpoint_dir / "oof_cache.npz"
    cache_meta = checkpoint_dir / "oof_cache_identity.json"
    oof_csv_gz = checkpoint_dir / "oof_expert_predictions.csv.gz"
    if cache_npz.is_file() and cache_meta.is_file() and oof_csv_gz.is_file():
        meta_raw = json.loads(cache_meta.read_text(encoding="utf-8"))
        if meta_raw.get("identity") != expected_identity:
            raise CheckpointIdentityMismatchError(
                f"OOF cache 身分驗證失敗 ({cache_meta.name})：程式、伴隨包、環境、seed 或標籤設定已變更！"
            )
        npz_sha = compute_file_sha256(cache_npz)
        if npz_sha != meta_raw.get("npz_sha256"):
            raise CheckpointIdentityMismatchError("OOF cache .npz SHA-256 不符！")
        csv_gz_sha = compute_file_sha256(oof_csv_gz)
        if csv_gz_sha != meta_raw.get("oof_csv_gz_sha256"):
            raise CheckpointIdentityMismatchError("OOF cache oof_expert_predictions.csv.gz SHA-256 不符！")
        loaded = np.load(cache_npz)
        return ChronologicalOOFStore(
            expert_names=expert_names,
            raw_preds_f64=loaded["raw_preds_f64"],
            cs_rank_pct_f64=loaded["cs_rank_pct_f64"],
            train_max_available_epoch=loaded["train_max_available_epoch"],
            w4_stage1_oof_score_f64=loaded["w4_stage1_oof_score_f64"],
            coverage_audit=meta_raw["coverage_audit"],
            oof_artifact_sha256=meta_raw["oof_csv_gz_sha256"],
        )

    # Group row indices by YYYY-Q# quarter
    quarter_rows: dict[str, list[int]] = defaultdict(list)
    for idx, d_str in enumerate(v7.all_decision_dates):
        year = int(d_str[:4])
        if year < oof_start_year:
            continue
        month = int(d_str[5:7])
        q_num = (month - 1) // 3 + 1
        quarter_rows[f"{year}-Q{q_num}"].append(idx)

    raw_preds = np.full((n_rows, len(expert_names)), np.nan, dtype=np.float64)
    train_max_ep = np.full(n_rows, -1, dtype=np.int64)
    w4_oof = np.full(n_rows, np.nan, dtype=np.float64)

    exit_int = _dates_to_yyyymmdd_int32(v7.all_exit_dates)
    dec_int = _dates_to_yyyymmdd_int32(v7.all_decision_dates)
    y_all = v7.all_targets_bp_nullable
    avail_ep = v7.all_label_available_epoch_seconds

    sorted_quarters = sorted(quarter_rows.keys())
    causal_violations = 0
    window_audits: list[dict[str, Any]] = []

    t0 = time.perf_counter()
    for q_key in sorted_quarters:
        q_idx = np.asarray(quarter_rows[q_key], dtype=np.int64)
        q_min_date_int = int(dec_int[q_idx].min())
        q_min_date = f"{q_min_date_int // 10000:04d}-{(q_min_date_int // 100) % 100:02d}-{q_min_date_int % 100:02d}"
        q_min_dec_epoch = int(v7.all_decision_epoch_seconds[q_idx].min())

        train_mask = (
            usable_label_mask
            & (exit_int < q_min_date_int)
            & (avail_ep >= 0)
            & (avail_ep <= q_min_dec_epoch)
        )
        tr_idx = np.flatnonzero(train_mask)
        if tr_idx.size < 2000:
            continue

        tr_max_avail_ep = int(avail_ep[tr_idx].max())
        if tr_max_avail_ep > q_min_dec_epoch:
            causal_violations += 1
            raise ValueError(f"OOF 季度 {q_key} 發生未來因果洩漏：max_avail > q_min_dec")

        train_max_ep[q_idx] = tr_max_avail_ep
        y_tr = y_all[tr_idx]

        # Fit 3 diverse HGB experts
        for e_i, e_name in enumerate(expert_names):
            c_idx = expert_col_indices[e_name]
            X_tr = routing_data.all_routing_features_f32[tr_idx][:, c_idx]
            X_q = routing_data.all_routing_features_f32[q_idx][:, c_idx]
            model, _ = _fit_hgb_regressor(X_tr, y_tr, seed=seed + e_i, max_iter=hgb_max_iter)
            raw_preds[q_idx, e_i] = np.asarray(model.predict(X_q.astype(np.float64)), dtype=np.float64)

        # Fit W4 Stage-1 linear coarse Ridge OOF on the same quarterly purged split
        X_w4_tr = routing_data.all_routing_features_f32[tr_idx][:, w4_stage1_cols]
        X_w4_q = routing_data.all_routing_features_f32[q_idx][:, w4_stage1_cols]
        w4_oof[q_idx] = _fit_predict_ridge_with_train_median_impute(X_w4_tr, y_tr, X_w4_q, alpha=100.0)

        window_audits.append(
            {
                "quarter": q_key,
                "train_rows": int(tr_idx.size),
                "oof_rows": int(q_idx.size),
                "q_start_date": q_min_date,
                "train_max_label_available_epoch": tr_max_avail_ep,
            }
        )
        if len(window_audits) % 10 == 0 or q_key == sorted(quarter_rows.keys())[-1]:
            print(
                f"[OOF] {q_key} ({len(window_audits)}/{len(quarter_rows)}) "
                f"train_rows={int(tr_idx.size)} oof_rows={int(q_idx.size)}",
                flush=True,
            )

    # Cross-sectional daily rank pct [0, 1] per expert on valid OOF rows
    oof_valid_mask = np.all(np.isfinite(raw_preds), axis=1)
    cs_rank_pct = np.full_like(raw_preds, np.nan)
    valid_pos = np.flatnonzero(oof_valid_mask)
    valid_dates = [v7.all_decision_dates[i] for i in valid_pos]
    for e_i in range(len(expert_names)):
        cs_rank_pct[valid_pos, e_i] = _scores_to_cs_rank_pct_by_date(valid_dates, raw_preds[valid_pos, e_i])

    # Export W2/W6 schema-compliant OOF CSV.gz artifact (`schemas/oof_expert_predictions_schema.v1.json`)
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    oof_rows_written = 0
    with gzip.open(oof_csv_gz, "wt", encoding="utf-8", newline="") as gz:
        gz.write(
            "sample_id,symbol,decision_date,decision_at,label_available_at,"
            "expert_id,fold_id,train_max_label_available_at,y_pred_raw,"
            "y_pred_cs_rank_pct,is_real_model_oof\n"
        )
        for idx in valid_pos:
            d_str = v7.all_decision_dates[idx]
            yr = int(d_str[:4])
            q_num = (int(d_str[5:7]) - 1) // 3 + 1
            f_id = f"{yr}-Q{q_num}"
            tr_max_iso = datetime.fromtimestamp(int(train_max_ep[idx]), tz=timezone.utc).isoformat()
            sid = v7.all_sample_ids[idx]
            sym = v7.all_symbols[idx]
            d_at = v7.all_decision_ats[idx]
            l_at = v7.all_label_available_ats[idx]
            for e_i, e_name in enumerate(expert_names):
                gz.write(
                    f"{sid},{sym},{d_str},{d_at},{l_at},{e_name},{f_id},"
                    f"{tr_max_iso},{raw_preds[idx, e_i]:.6f},{cs_rank_pct[idx, e_i]:.6f},true\n"
                )
                oof_rows_written += 1

    oof_csv_sha = compute_file_sha256(oof_csv_gz)
    np.savez_compressed(
        cache_npz,
        raw_preds_f64=raw_preds,
        cs_rank_pct_f64=cs_rank_pct,
        train_max_available_epoch=train_max_ep,
        w4_stage1_oof_score_f64=w4_oof,
    )
    npz_sha = compute_file_sha256(cache_npz)

    coverage_audit = {
        "quarterly_windows": len(window_audits),
        "oof_valid_sample_rows": int(valid_pos.size),
        "oof_exported_expert_rows": oof_rows_written,
        "causal_violations": causal_violations,
        "elapsed_seconds": round(time.perf_counter() - t0, 3),
        "first_window": window_audits[0] if window_audits else None,
        "last_window": window_audits[-1] if window_audits else None,
    }
    cache_meta.write_text(
        json.dumps(
            {
                "identity": expected_identity,
                "npz_sha256": npz_sha,
                "oof_csv_gz_sha256": oof_csv_sha,
                "coverage_audit": coverage_audit,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    return ChronologicalOOFStore(
        expert_names=expert_names,
        raw_preds_f64=raw_preds,
        cs_rank_pct_f64=cs_rank_pct,
        train_max_available_epoch=train_max_ep,
        w4_stage1_oof_score_f64=w4_oof,
        coverage_audit=coverage_audit,
        oof_artifact_sha256=oof_csv_sha,
    )


def select_w4_stage2_training_rows(
    train_dates: Sequence[str],
    date_to_candidate_indices: Mapping[str, Sequence[int]],
    w4_stage1_oof_score_f64: np.ndarray,
    usable_label_mask: np.ndarray,
    exit_dates: Sequence[str],
    avail_epochs: np.ndarray,
    test_start_date: str,
    test_start_epoch: int,
    *,
    min_keep: int = 20,
    max_keep: int = 50,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Strictly ex-ante daily Top-K selection for W4 Stage-2 fine training.

    Guarantees:
      1. On each training date, ranks all finite Stage-1 OOF candidate stocks descending.
      2. Selects Top-K (min 20, max 50, or n // 3).
      3. For selected stocks, checks whether label is usable AND matured before test_start.
      4. If a selected stock lacks a mature label, it is OMITTED.
         - NEVER fills missing target with 0.
         - NEVER backfills from rank K+1 to compensate.
    """
    test_start_date_int = int(test_start_date.replace("-", ""))
    exit_int = _dates_to_yyyymmdd_int32(exit_dates)

    fine_train_indices: list[int] = []
    total_selected_candidates = 0
    retained_mature_labeled_count = 0
    omitted_unusable_or_unmatured_count = 0
    daily_stats: list[dict[str, Any]] = []

    for d_str in train_dates:
        cands = date_to_candidate_indices.get(d_str, ())
        if not cands:
            continue
        cands_arr = np.asarray(cands, dtype=np.int64)
        s1_scores = w4_stage1_oof_score_f64[cands_arr]
        valid_s1_mask = np.isfinite(s1_scores)
        valid_cands = cands_arr[valid_s1_mask]
        valid_scores = s1_scores[valid_s1_mask]
        n_cands = valid_cands.size
        if n_cands == 0:
            continue

        k_keep = min(max_keep, max(min_keep, n_cands // 3))
        order = np.argsort(-valid_scores, kind="mergesort")
        top_k_indices = valid_cands[order[:k_keep]]
        total_selected_candidates += int(top_k_indices.size)

        day_retained: list[int] = []
        day_omitted = 0
        for r_idx in top_k_indices:
            is_usable = bool(usable_label_mask[r_idx])
            is_matured = bool(exit_int[r_idx] < test_start_date_int and avail_epochs[r_idx] <= test_start_epoch)
            if is_usable and is_matured:
                day_retained.append(int(r_idx))
            else:
                day_omitted += 1

        fine_train_indices.extend(day_retained)
        retained_mature_labeled_count += len(day_retained)
        omitted_unusable_or_unmatured_count += day_omitted
        daily_stats.append(
            {
                "decision_date": d_str,
                "rankable_candidates": n_cands,
                "selected_top_k": int(top_k_indices.size),
                "retained_count": len(day_retained),
                "omitted_count": day_omitted,
            }
        )

    fine_tr_idx = np.asarray(fine_train_indices, dtype=np.int64)
    audit = {
        "train_days": len(train_dates),
        "total_selected_candidates": total_selected_candidates,
        "retained_mature_labeled_count": retained_mature_labeled_count,
        "omitted_unusable_or_unmatured_count": omitted_unusable_or_unmatured_count,
        "daily_stats_sample": daily_stats[:3] + daily_stats[-3:] if len(daily_stats) > 6 else daily_stats,
    }
    return fine_tr_idx, audit


def _predict_system_fold(
    system_id: str,
    routing_data: RoutingV7LoadedDataset,
    fold: V7WalkForwardFold,
    oof_store: ChronologicalOOFStore,
    *,
    usable_label_mask: np.ndarray,
    exclude_symbol_0050: bool = False,
    seed: int = 42,
    hgb_max_iter: int = 100,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Train and generate strictly ex-ante predictions (micro-bp int64) for one topology & outer fold."""
    from .legacy_fit_guard import reject_unregistered_legacy_fit
    reject_unregistered_legacy_fit()
    v7 = routing_data.v7
    tr_idx = fold.train_labeled_indices
    te_idx = fold.test_candidate_indices
    y_tr = v7.all_targets_bp_nullable[tr_idx]
    diag: dict[str, Any] = {"system_id": system_id, "fold_id": fold.fold_id}

    full_cols = routing_data.feature_indices(ROUTING_FULL_LOCAL_FEATURES)
    e0_cols = routing_data.feature_indices(E0_FEATURES)

    if system_id == "C0_E0_Baseline":
        X_tr = routing_data.all_routing_features_f32[tr_idx][:, e0_cols]
        X_te = routing_data.all_routing_features_f32[te_idx][:, e0_cols]
        model, hgb_diag = _fit_hgb_regressor(X_tr, y_tr, seed=seed, max_iter=hgb_max_iter)
        preds = np.asarray(model.predict(X_te.astype(np.float64)), dtype=np.float64)
        diag.update(hgb_diag)

    elif system_id == "C1_Global_Regime":
        X_tr = routing_data.all_routing_features_f32[tr_idx][:, full_cols]
        X_te = routing_data.all_routing_features_f32[te_idx][:, full_cols]
        model, hgb_diag = _fit_hgb_regressor(X_tr, y_tr, seed=seed, max_iter=hgb_max_iter)
        preds = np.asarray(model.predict(X_te.astype(np.float64)), dtype=np.float64)
        diag.update(hgb_diag)

    elif system_id == "W1_Regime_HardGate":
        X_tr_all = routing_data.all_routing_features_f32[tr_idx][:, full_cols]
        X_te_all = routing_data.all_routing_features_f32[te_idx][:, full_cols]
        global_model, hgb_diag = _fit_hgb_regressor(X_tr_all, y_tr, seed=seed, max_iter=hgb_max_iter)
        preds = np.asarray(global_model.predict(X_te_all.astype(np.float64)), dtype=np.float64)

        tr_reg = np.asarray([routing_data.all_regime_2x2_causal[i] for i in tr_idx])
        te_reg = np.asarray([routing_data.all_regime_2x2_causal[i] for i in te_idx])
        min_cell = 4000
        regime_counts: dict[str, Any] = {}
        for reg_name in ("bull_low_vol", "bull_high_vol", "bear_low_vol", "bear_high_vol"):
            te_mask = te_reg == reg_name
            if not np.any(te_mask):
                continue
            tr_mask = tr_reg == reg_name
            cnt = int(np.sum(tr_mask))
            if cnt >= min_cell:
                spec_model, _ = _fit_hgb_regressor(
                    X_tr_all[tr_mask], y_tr[tr_mask], seed=seed, max_iter=hgb_max_iter
                )
                preds[te_mask] = np.asarray(
                    spec_model.predict(X_te_all[te_mask].astype(np.float64)), dtype=np.float64
                )
                regime_counts[reg_name] = {"mode": "specialist", "train_rows": cnt, "test_rows": int(np.sum(te_mask))}
            else:
                regime_counts[reg_name] = {"mode": "fallback_global", "train_rows": cnt, "test_rows": int(np.sum(te_mask))}
        diag.update(hgb_diag)
        diag["regime_routing"] = regime_counts

    elif system_id == "W3_Risk_Cascade":
        # Stage 1: tail risk classifier strictly on matured W3 risk20 training labels BEFORE test_start
        test_start_ep = int(parse_aware_iso_timestamp(fold.test_start_decision_at).timestamp())
        test_start_date_int = int(fold.test_date_min.replace("-", ""))
        dec_int = _dates_to_yyyymmdd_int32(v7.all_decision_dates)
        w3_exit_int = _dates_to_yyyymmdd_int32(routing_data.all_w3_exit_date_20d)
        w3_tr_mask = (
            (dec_int < test_start_date_int)
            & routing_data.all_w3_risk20_usable_mask
            & (w3_exit_int < test_start_date_int)
            & (routing_data.all_w3_tail_available_epoch >= 0)
            & (routing_data.all_w3_tail_available_epoch <= test_start_ep)
            & (~v7.all_symbol_0050_mask if exclude_symbol_0050 else np.ones(len(v7.all_sample_ids), dtype=bool))
        )
        w3_tr_idx = np.flatnonzero(w3_tr_mask)
        if w3_tr_idx.size < 2000:
            raise ValueError(f"W3 Stage-1 成熟風險標籤不足：{w3_tr_idx.size}")

        def _build_w3_X(indices: np.ndarray) -> np.ndarray:
            base_cols = routing_data.feature_indices([c for c in W3_STAGE1_RISK_FEATURES if c != "trailing_atr20_pct_bp"])
            base = routing_data.all_routing_features_f32[indices][:, base_cols]
            atr = routing_data.w3_trailing_atr20_pct_bp_f32[indices][:, None]
            return np.hstack([base, atr]).astype(np.float64)

        X_w3_tr = _build_w3_X(w3_tr_idx)
        y_w3_tr = routing_data.all_w3_drop_gt1500bp20d[w3_tr_idx]
        cls_iter = min(80, hgb_max_iter)
        risk_clf = HistGradientBoostingClassifier(**get_hgb_classifier_params(seed=seed, max_iter=cls_iter))
        risk_clf.fit(X_w3_tr, y_w3_tr)
        _assert_hgb_no_random_early_stopping(risk_clf, expected_max_iter=cls_iter)

        X_w3_te = _build_w3_X(te_idx)
        p_risk_te = risk_clf.predict_proba(X_w3_te)[:, 1]

        # Stage 2: Return ranker (trained cleanly on full training rows)
        X_tr = routing_data.all_routing_features_f32[tr_idx][:, full_cols]
        X_te = routing_data.all_routing_features_f32[te_idx][:, full_cols]
        ret_model, hgb_diag = _fit_hgb_regressor(X_tr, y_tr, seed=seed, max_iter=hgb_max_iter)
        ret_preds = np.asarray(ret_model.predict(X_te.astype(np.float64)), dtype=np.float64)

        # Ex-ante risk funnel: exclude top 20% highest predicted tail-risk stocks each day from Top-20
        preds = np.empty_like(ret_preds)
        date_to_pos: dict[str, list[int]] = defaultdict(list)
        for pos, row_idx in enumerate(te_idx):
            date_to_pos[v7.all_decision_dates[row_idx]].append(pos)
        filtered_total = 0
        for pos_list in date_to_pos.values():
            p_arr = np.asarray(pos_list, dtype=np.int64)
            n_day = p_arr.size
            n_screen = max(1, int(round(0.20 * n_day)))
            # Sort descending by predicted risk; top n_screen go to filtered tier
            risk_order = np.argsort(-p_risk_te[p_arr], kind="mergesort")
            filtered_pos = p_arr[risk_order[:n_screen]]
            safe_pos = p_arr[risk_order[n_screen:]]
            preds[safe_pos] = ret_preds[safe_pos] + 100_000.0
            preds[filtered_pos] = ret_preds[filtered_pos] - 100_000.0
            filtered_total += int(filtered_pos.size)
        diag.update(hgb_diag)
        diag["w3_stage1_train_rows"] = int(w3_tr_idx.size)
        diag["w3_test_risk_screened_rows"] = filtered_total

    elif system_id == "W4_Coarse_To_Fine":
        # Strictly ex-ante selection of Stage-2 fine training rows:
        test_start_ep = int(parse_aware_iso_timestamp(fold.test_start_decision_at).timestamp())
        test_start_d = fold.test_date_min

        # Unique training dates for this fold
        tr_dates_set = {v7.all_decision_dates[i] for i in tr_idx}
        tr_dates_sorted = sorted(tr_dates_set)

        # Collect candidate indices per training date (honoring 0050 exclusion if active)
        cand_indices_by_date: dict[str, list[int]] = defaultdict(list)
        for i, d in enumerate(v7.all_decision_dates):
            if d in tr_dates_set:
                if exclude_symbol_0050 and v7.all_symbol_0050_mask[i]:
                    continue
                cand_indices_by_date[d].append(i)

        fine_tr_idx, w4_audit = select_w4_stage2_training_rows(
            train_dates=tr_dates_sorted,
            date_to_candidate_indices=cand_indices_by_date,
            w4_stage1_oof_score_f64=oof_store.w4_stage1_oof_score_f64,
            usable_label_mask=usable_label_mask,
            exit_dates=v7.all_exit_dates,
            avail_epochs=v7.all_label_available_epoch_seconds,
            test_start_date=test_start_d,
            test_start_epoch=test_start_ep,
        )
        if fine_tr_idx.size < 2000:
            raise ValueError(f"W4 Stage-2 經 ex-ante 選樣與成熟度過濾後訓練列不足：{fine_tr_idx.size}")

        X_fine_tr = routing_data.all_routing_features_f32[fine_tr_idx][:, full_cols]
        y_fine_tr = v7.all_targets_bp_nullable[fine_tr_idx]
        fine_model, hgb_diag = _fit_hgb_regressor(X_fine_tr, y_fine_tr, seed=seed, max_iter=hgb_max_iter)

        # Full-training Stage-1 Ridge coarse scorer for test fold
        w4_s1_cols = routing_data.feature_indices(
            E0_FEATURES + W4_SHORT_CORE_FEATURES + W5_STOCK_ATTRIBUTE_FEATURES
        )
        s1_te_scores = _fit_predict_ridge_with_train_median_impute(
            routing_data.all_routing_features_f32[tr_idx][:, w4_s1_cols],
            y_tr,
            routing_data.all_routing_features_f32[te_idx][:, w4_s1_cols],
            alpha=100.0,
        )
        X_te = routing_data.all_routing_features_f32[te_idx][:, full_cols]
        s2_te_scores = np.asarray(fine_model.predict(X_te.astype(np.float64)), dtype=np.float64)

        preds = np.empty_like(s2_te_scores)
        date_to_pos = defaultdict(list)
        for pos, row_idx in enumerate(te_idx):
            date_to_pos[v7.all_decision_dates[row_idx]].append(pos)
        for pos_list in date_to_pos.values():
            p_arr = np.asarray(pos_list, dtype=np.int64)
            k_keep = min(50, max(20, p_arr.size // 3))
            order = np.argsort(-s1_te_scores[p_arr], kind="mergesort")
            pass_pos = p_arr[order[:k_keep]]
            drop_pos = p_arr[order[k_keep:]]
            preds[pass_pos] = s2_te_scores[pass_pos] + 100_000.0
            preds[drop_pos] = s1_te_scores[drop_pos] - 100_000.0
        diag.update(hgb_diag)
        diag["w4_stage2_fine_train_rows"] = int(fine_tr_idx.size)
        diag["w4_stage2_selection_audit"] = w4_audit

    elif system_id == "W5_Hierarchical_Regime_Mcap":
        # Hierarchical: (regime_2x2 x mcap_tercile) >= 3,000 -> fallback regime_2x2 >= 4,000 -> global C1
        X_tr_all = routing_data.all_routing_features_f32[tr_idx][:, full_cols]
        X_te_all = routing_data.all_routing_features_f32[te_idx][:, full_cols]
        global_model, hgb_diag = _fit_hgb_regressor(X_tr_all, y_tr, seed=seed, max_iter=hgb_max_iter)
        preds = np.asarray(global_model.predict(X_te_all.astype(np.float64)), dtype=np.float64)

        tr_reg = np.asarray([routing_data.all_regime_2x2_causal[i] for i in tr_idx])
        te_reg = np.asarray([routing_data.all_regime_2x2_causal[i] for i in te_idx])
        tr_grid = np.asarray([routing_data.all_w5_grid_2x2_mcap[i] for i in tr_idx])
        te_grid = np.asarray([routing_data.all_w5_grid_2x2_mcap[i] for i in te_idx])

        parent_models: dict[str, HistGradientBoostingRegressor] = {}
        for reg_name in ("bull_low_vol", "bull_high_vol", "bear_low_vol", "bear_high_vol"):
            r_tr_mask = tr_reg == reg_name
            r_te_mask = te_reg == reg_name
            if np.any(r_te_mask) and int(np.sum(r_tr_mask)) >= 4000:
                p_mod, _ = _fit_hgb_regressor(
                    X_tr_all[r_tr_mask], y_tr[r_tr_mask], seed=seed, max_iter=hgb_max_iter
                )
                parent_models[reg_name] = p_mod
                preds[r_te_mask] = np.asarray(
                    p_mod.predict(X_te_all[r_te_mask].astype(np.float64)), dtype=np.float64
                )

        cell_routing_audit: dict[str, Any] = {}
        min_cell = 3000
        for reg_name in ("bull_low_vol", "bull_high_vol", "bear_low_vol", "bear_high_vol"):
            for m_t in (1, 2, 3):
                cell_key = f"{reg_name}__mcap{m_t}"
                c_te_mask = te_grid == cell_key
                if not np.any(c_te_mask):
                    continue
                c_tr_mask = tr_grid == cell_key
                cnt = int(np.sum(c_tr_mask))
                if cnt >= min_cell:
                    c_mod, _ = _fit_hgb_regressor(
                        X_tr_all[c_tr_mask], y_tr[c_tr_mask], seed=seed, max_iter=hgb_max_iter
                    )
                    preds[c_te_mask] = np.asarray(
                        c_mod.predict(X_te_all[c_te_mask].astype(np.float64)), dtype=np.float64
                    )
                    mode = "cell_specialist"
                elif reg_name in parent_models:
                    mode = "parent_regime_fallback"
                else:
                    mode = "global_fallback"
                cell_routing_audit[cell_key] = {
                    "mode": mode,
                    "train_rows": cnt,
                    "test_rows": int(np.sum(c_te_mask)),
                }
        diag.update(hgb_diag)
        diag["w5_cell_routing"] = cell_routing_audit

    elif system_id == "W2_Soft_MoE_OOF":
        # Fit regime-conditioned Ridge weights ONLY on matured outer-train OOF predictions
        tr_has_oof = np.all(np.isfinite(oof_store.cs_rank_pct_f64[tr_idx]), axis=1)
        tr_oof_idx = tr_idx[tr_has_oof]
        te_has_oof = np.all(np.isfinite(oof_store.cs_rank_pct_f64[te_idx]), axis=1)
        if not np.all(te_has_oof):
            raise ValueError(f"W2 test fold {fold.fold_id} 存在未涵蓋真實 OOF 的列！")
        if tr_oof_idx.size < 5000:
            raise ValueError(f"W2 outer train {fold.fold_id} 真實 OOF 列不足：{tr_oof_idx.size}")

        X_meta_tr = oof_store.cs_rank_pct_f64[tr_oof_idx]
        y_meta_tr = v7.all_targets_bp_nullable[tr_oof_idx].astype(np.float64)
        X_meta_te = oof_store.cs_rank_pct_f64[te_idx]

        # Global Ridge meta-model fallback
        global_meta = Ridge(alpha=500.0, fit_intercept=True, solver="svd")
        global_meta.fit(X_meta_tr, y_meta_tr)
        preds = np.asarray(global_meta.predict(X_meta_te), dtype=np.float64)

        tr_reg = np.asarray([routing_data.all_regime_2x2_causal[i] for i in tr_oof_idx])
        te_reg = np.asarray([routing_data.all_regime_2x2_causal[i] for i in te_idx])
        w2_weights: dict[str, Any] = {"global": [round(float(x), 6) for x in global_meta.coef_]}
        for reg_name in ("bull_low_vol", "bull_high_vol", "bear_low_vol", "bear_high_vol"):
            r_te = te_reg == reg_name
            r_tr = tr_reg == reg_name
            if np.any(r_te) and int(np.sum(r_tr)) >= 4000:
                r_meta = Ridge(alpha=500.0, fit_intercept=True, solver="svd")
                r_meta.fit(X_meta_tr[r_tr], y_meta_tr[r_tr])
                preds[r_te] = np.asarray(r_meta.predict(X_meta_te[r_te]), dtype=np.float64)
                w2_weights[reg_name] = [round(float(x), 6) for x in r_meta.coef_]
        diag["w2_meta_weights"] = w2_weights
        diag["w2_train_oof_rows"] = int(tr_oof_idx.size)

    elif system_id == "W6_Causal_Hedge_OOF":
        # Causal online Exponential Hedge on matured prior OOF daily Rank ICs
        te_has_oof = np.all(np.isfinite(oof_store.cs_rank_pct_f64[te_idx]), axis=1)
        if not np.all(te_has_oof):
            raise ValueError(f"W6 test fold {fold.fold_id} 存在未涵蓋真實 OOF 的列！")

        # Precompute daily Rank IC per expert on all OOF dates where labels are usable
        n_exp = len(oof_store.expert_names)
        oof_mask_all = np.all(np.isfinite(oof_store.cs_rank_pct_f64), axis=1) & usable_label_mask
        oof_pos_all = np.flatnonzero(oof_mask_all)
        by_date_pos: dict[str, list[int]] = defaultdict(list)
        for row_i in oof_pos_all:
            by_date_pos[v7.all_decision_dates[row_i]].append(row_i)

        sorted_oof_dates = sorted(by_date_pos.keys())
        daily_ic_matrix = np.zeros((len(sorted_oof_dates), n_exp), dtype=np.float64)
        daily_max_avail_ep = np.empty(len(sorted_oof_dates), dtype=np.int64)
        for d_i, d_str in enumerate(sorted_oof_dates):
            pos = np.asarray(by_date_pos[d_str], dtype=np.int64)
            y_d = v7.all_targets_bp_nullable[pos]
            daily_max_avail_ep[d_i] = int(v7.all_label_available_epoch_seconds[pos].max())
            for e_i in range(n_exp):
                s_d = np.rint(oof_store.cs_rank_pct_f64[pos, e_i] * 1_000_000.0).astype(np.int64)
                daily_ic_matrix[d_i, e_i] = float(compute_spearman_micro_ic(s_d, y_d)) / float(MICRO_IC_SCALE)

        # Evaluate each test day causally: only prior dates fully matured <= decision_at(T) contribute
        te_by_date: dict[str, list[int]] = defaultdict(list)
        for local_pos, row_idx in enumerate(te_idx):
            te_by_date[v7.all_decision_dates[row_idx]].append(local_pos)

        preds = np.empty(te_idx.size, dtype=np.float64)
        eta = 2.0
        min_warmup = 20
        hedge_records: list[dict[str, Any]] = []
        date_to_idx = {d: i for i, d in enumerate(sorted_oof_dates)}

        for d_str in sorted(te_by_date.keys()):
            local_pos_arr = np.asarray(te_by_date[d_str], dtype=np.int64)
            row_arr = te_idx[local_pos_arr]
            d_epoch = int(v7.all_decision_epoch_seconds[row_arr[0]])
            m_info = routing_data.maturity_by_date[d_str]
            max_matured_date = str(m_info["max_fully_matured_prior_decision_date"])

            if max_matured_date and max_matured_date in date_to_idx:
                end_i = date_to_idx[max_matured_date] + 1
                # Double-check hard epoch invariant even on partial boundaries like 2025-07-15
                valid_prior = daily_max_avail_ep[:end_i] <= d_epoch
                matured_ics = daily_ic_matrix[:end_i][valid_prior]
            else:
                matured_ics = np.empty((0, n_exp), dtype=np.float64)

            m_cnt = int(matured_ics.shape[0])
            if m_cnt < min_warmup:
                w = np.full(n_exp, 1.0 / float(n_exp), dtype=np.float64)
                fb_mode = "equal_weight_warmup"
                cum_means = np.zeros(n_exp, dtype=np.float64)
            else:
                cum_means = np.mean(matured_ics, axis=0)
                logits = eta * cum_means * np.sqrt(float(min(m_cnt, 252)))
                logits -= np.max(logits)
                w = np.exp(logits)
                w /= np.sum(w)
                fb_mode = "hedge_active"

            # Combine cross-sectional rank percentiles using Hedge weights (scale by 1000 for bp precision)
            blended_rank = oof_store.cs_rank_pct_f64[row_arr] @ w
            preds[local_pos_arr] = blended_rank * 1000.0
            for e_i, e_name in enumerate(oof_store.expert_names):
                hedge_records.append(
                    {
                        "decision_date": d_str,
                        "decision_at": v7.all_decision_ats[row_arr[0]],
                        "max_matured_prior_decision_date_used": max_matured_date,
                        "matured_prior_dates_used_count": m_cnt,
                        "expert_id": e_name,
                        "weight_float": round(float(w[e_i]), 8),
                        "cumulative_matured_rank_ic_mean": round(float(cum_means[e_i]), 6),
                        "fallback_mode": fb_mode,
                    }
                )
        diag["w6_hedge_records"] = hedge_records

    else:
        raise ValueError(f"未知的 Workflow 拓撲 ID：{system_id!r}")

    if not np.all(np.isfinite(preds)):
        raise ValueError(f"{system_id} 於 {fold.fold_id} 產生非有限預測分數！")
    pred_scaled_int = np.rint(preds * 1000.0).astype(np.int64)
    return pred_scaled_int, diag


def _summarize_regime_slices(
    daily_records: Sequence[DailyExAnteEvalRecord],
    date_to_regime: Mapping[str, str],
) -> dict[str, Any]:
    by_reg: dict[str, list[DailyExAnteEvalRecord]] = defaultdict(list)
    for rec in daily_records:
        reg = date_to_regime.get(rec.decision_date, "unknown")
        by_reg[reg].append(rec)
    return {
        reg: summarize_v7_daily_records(recs)
        for reg, recs in sorted(by_reg.items())
    }


def build_routing_walk_forward_folds(
    dataset: CrossMarketV7LoadedDataset,
    *,
    cadence: str = "annual",
    exclude_symbol_0050: bool = False,
    exclude_905_factor_one_labels: bool = False,
    exclude_late_maturity_exception: bool = False,
    min_train_years: float = 5.0,
    min_train_dates: int = 1000,
) -> tuple[np.ndarray, np.ndarray, tuple[V7WalkForwardFold, ...], dict[str, Any]]:
    """建立符合「初始訓練至少滿五年」且支援 annual 與 quarterly 更新頻率之 Purged Walk-Forward 折。

    回傳：
    - `ex_ante_candidate_mask`: shape (460950,) bool
    - `usable_label_mask`: shape (460950,) bool
    - `folds`: 外層折序列
    - `split_audit`: 切分與排除數稽核報告
    """
    n_total = dataset.summary.total_rows
    ex_ante_candidate_mask = np.ones(n_total, dtype=bool)
    excluded_0050_candidates = 0
    if exclude_symbol_0050:
        ex_ante_candidate_mask = ~dataset.all_symbol_0050_mask
        excluded_0050_candidates = int(np.sum(dataset.all_symbol_0050_mask))

    usable_label_mask = dataset.all_scoped_candidate_mask & ex_ante_candidate_mask
    excluded_905_count = 0
    if exclude_905_factor_one_labels:
        active_905 = usable_label_mask & dataset.all_factor_one_905_mask
        excluded_905_count = int(np.sum(active_905))
        usable_label_mask = usable_label_mask & (~dataset.all_factor_one_905_mask)

    excluded_late_4763_count = 0
    if exclude_late_maturity_exception:
        active_4763 = usable_label_mask & dataset.all_late_maturity_4763_mask
        excluded_late_4763_count = int(np.sum(active_4763))
        usable_label_mask = usable_label_mask & (~dataset.all_late_maturity_4763_mask)

    date_to_candidate_rows: dict[str, list[int]] = defaultdict(list)
    date_to_min_decision_epoch: dict[str, int] = {}
    date_to_min_decision_at: dict[str, str] = {}

    date_to_labeled_rows: dict[str, list[int]] = defaultdict(list)
    date_to_unlabeled_rows: dict[str, list[int]] = defaultdict(list)
    date_to_max_exit_date: dict[str, str] = {}
    date_to_max_avail_epoch: dict[str, int] = {}

    dec_epochs = dataset.all_decision_epoch_seconds
    avail_epochs = dataset.all_label_available_epoch_seconds

    for idx in np.flatnonzero(ex_ante_candidate_mask):
        i = int(idx)
        d = dataset.all_decision_dates[i]
        dc_ep = int(dec_epochs[i])
        dc_at = dataset.all_decision_ats[i]
        date_to_candidate_rows[d].append(i)
        if d not in date_to_min_decision_epoch or dc_ep < date_to_min_decision_epoch[d]:
            date_to_min_decision_epoch[d] = dc_ep
            date_to_min_decision_at[d] = dc_at

        if usable_label_mask[i]:
            ex = dataset.all_exit_dates[i]
            av_ep = int(avail_epochs[i])
            date_to_labeled_rows[d].append(i)
            if d not in date_to_max_exit_date or ex > date_to_max_exit_date[d]:
                date_to_max_exit_date[d] = ex
            if d not in date_to_max_avail_epoch or av_ep > date_to_max_avail_epoch[d]:
                date_to_max_avail_epoch[d] = av_ep
        else:
            date_to_unlabeled_rows[d].append(i)

    all_evaluable_dates = sorted(d for d in date_to_candidate_rows if d <= MATURE_EVAL_CUTOFF_DECISION_DATE)

    if cadence == "annual":
        periods = ("2020", "2021", "2022", "2023", "2024", "2025", "2026")
    elif cadence == "quarterly":
        periods = tuple(
            f"{y}-Q{q}"
            for y in range(2020, 2027)
            for q in range(1, 5)
        )
    else:
        raise ValueError(f"不支援的 cadence: {cadence!r}，必須為 'annual' 或 'quarterly'")

    folds: list[V7WalkForwardFold] = []
    for period in periods:
        if cadence == "annual":
            test_dates = [d for d in all_evaluable_dates if d[:4] == period]
        else:
            yr, qn = period.split("-Q")
            test_dates = [d for d in all_evaluable_dates if d[:4] == yr and (int(d[5:7]) - 1) // 3 + 1 == int(qn)]

        if not test_dates:
            continue

        test_start_date = test_dates[0]
        test_end_date = test_dates[-1]
        test_start_epoch = date_to_min_decision_epoch[test_start_date]
        test_start_at = date_to_min_decision_at[test_start_date]

        prior_dates = [d for d in all_evaluable_dates if d < test_start_date]
        if not prior_dates:
            raise ValueError(f"測試期 {period} 之前無訓練決策日。")

        train_dates: list[str] = []
        purged_dates: list[str] = []
        train_labeled_list: list[int] = []
        purged_labeled_list: list[int] = []
        prior_unlabeled_list: list[int] = []
        test_candidate_list: list[int] = []
        test_labeled_count = 0
        test_missing_count = 0

        for d in prior_dates:
            prior_unlabeled_list.extend(date_to_unlabeled_rows.get(d, ()))
            labeled_on_d = date_to_labeled_rows.get(d, ())
            if not labeled_on_d:
                continue
            if date_to_max_exit_date[d] < test_start_date and date_to_max_avail_epoch[d] <= test_start_epoch:
                train_dates.append(d)
                train_labeled_list.extend(labeled_on_d)
            else:
                purged_dates.append(d)
                purged_labeled_list.extend(labeled_on_d)

        for d in test_dates:
            cands_on_d = date_to_candidate_rows[d]
            test_candidate_list.extend(cands_on_d)
            for r_idx in cands_on_d:
                if usable_label_mask[r_idx]:
                    test_labeled_count += 1
                else:
                    test_missing_count += 1

        if not train_dates:
            raise ValueError(f"折 {period} 經 purge 後無有效訓練決策日。")

        span_days = (date.fromisoformat(train_dates[-1]) - date.fromisoformat(train_dates[0])).days
        span_years_float = span_days / 365.25
        if span_years_float < min_train_years or len(train_dates) < min_train_dates:
            raise ValueError(
                f"訓練窗口未達最低五年門檻（折 {period}）：實際 {span_years_float:.2f} 年 ({len(train_dates)} 交易日)，"
                f"要求至少 {min_train_years:.1f} 年且 >= {min_train_dates} 交易日。"
            )

        if set(train_dates) & set(test_dates) or set(train_dates) & set(purged_dates):
            raise ValueError(f"折 {period} 發生決策日集合重疊違規。")

        yr_prefix = period[:4]
        if yr_prefix < "2025":
            fold_id = f"fold-{period}"
            period_role = "pre_2025_walk_forward"
        elif yr_prefix == "2025":
            fold_id = f"fold-{period}-dev"
            period_role = "development_only"
        else:
            fold_id = f"fold-{period}-dev"
            period_role = "development_post_2025_exploratory"

        span_years_str = str(Decimal(str(span_years_float)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        folds.append(
            V7WalkForwardFold(
                fold_id=fold_id,
                test_year=period,
                period_role=period_role,
                holdout_status="unavailable",
                train_labeled_indices=np.asarray(train_labeled_list, dtype=np.int64),
                purged_labeled_indices=np.asarray(purged_labeled_list, dtype=np.int64),
                prior_unlabeled_indices=np.asarray(prior_unlabeled_list, dtype=np.int64),
                test_candidate_indices=np.asarray(test_candidate_list, dtype=np.int64),
                train_date_min=train_dates[0],
                train_date_max=train_dates[-1],
                train_unique_dates=len(train_dates),
                train_span_days=span_days,
                train_span_years=span_years_str,
                purged_unique_dates=len(purged_dates),
                test_date_min=test_dates[0],
                test_date_max=test_dates[-1],
                test_unique_dates=len(test_dates),
                test_start_decision_at=test_start_at,
                test_labeled_row_count=test_labeled_count,
                test_missing_label_row_count=test_missing_count,
            )
        )

    split_audit = {
        "cadence": cadence,
        "total_rows": n_total,
        "ex_ante_candidate_rows": int(np.sum(ex_ante_candidate_mask)),
        "usable_label_rows": int(np.sum(usable_label_mask)),
        "excluded_0050_candidates": excluded_0050_candidates,
        "excluded_905_factor_one_labels": excluded_905_count,
        "excluded_late_4763_labels": excluded_late_4763_count,
        "folds_count": len(folds),
        "fold_ids": [f.fold_id for f in folds],
        "evaluable_dates_count": len(all_evaluable_dates),
        "min_train_years_threshold": min_train_years,
        "min_train_dates_threshold": min_train_dates,
    }
    return ex_ante_candidate_mask, usable_label_mask, tuple(folds), split_audit


def run_routing_v7_smoke_test(
    routing_data: RoutingV7LoadedDataset,
    *,
    smoke_output_dir: str | Path,
    run_id: str = DEFAULT_ROUTING_V7_RUN_ID,
    seed: int = 42,
) -> dict[str, Any]:
    """Run fast real-data smoke test on fold-2024 across all 8 topologies + checkpoint code hash check."""
    out_dir = Path(smoke_output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    v7 = routing_data.v7
    _, usable_mask, folds, split_audit = build_v7_purged_walk_forward_folds(
        v7, test_years=("2024",), exclude_905_factor_one_labels=False
    )
    fold_2024 = folds[0]

    # Fast OOF store for smoke test (still uses real HGB with early_stopping=False)
    oof_store = build_or_load_chronological_oof_store(
        routing_data,
        usable_label_mask=usable_mask,
        checkpoint_dir=out_dir / "oof_smoke_cache",
        run_id=f"{run_id}_smoke",
        seed=seed,
        hgb_max_iter=30,
    )

    smoke_results: dict[str, Any] = {}
    ckpt_mgr = V7CheckpointManager(out_dir / "smoke_ckpts")
    code_sha = compute_routing_v7_code_sha256()

    for sys_id in WORKFLOW_SYSTEM_IDS:
        t0 = time.perf_counter()
        pred_scaled_int, diag = _predict_system_fold(
            sys_id,
            routing_data,
            fold_2024,
            oof_store,
            usable_label_mask=usable_mask,
            seed=seed,
            hgb_max_iter=30,
        )
        # Ex-ante daily ranking BEFORE label inspection
        te_idx = fold_2024.test_candidate_indices
        by_date_pos: dict[str, list[int]] = defaultdict(list)
        for pos, row_idx in enumerate(te_idx):
            by_date_pos[v7.all_decision_dates[row_idx]].append(pos)

        daily_records: list[DailyExAnteEvalRecord] = []
        sample_rows: list[Any] = []
        for d_str in sorted(by_date_pos.keys()):
            pos = np.asarray(by_date_pos[d_str], dtype=np.int64)
            rows_idx = te_idx[pos]
            rec, s_rows = evaluate_daily_ex_ante_candidates(
                decision_date=d_str,
                sample_ids=[v7.all_sample_ids[i] for i in rows_idx],
                symbols=[v7.all_symbols[i] for i in rows_idx],
                predicted_scores_micro_bp=pred_scaled_int[pos],
                usable_label_flags=usable_mask[rows_idx],
                actual_returns_bp_nullable=v7.all_targets_bp_nullable[rows_idx],
                bundle_label_statuses=[v7.all_label_statuses[i] for i in rows_idx],
                scoped_label_origins=[v7.all_scoped_label_origins[i] for i in rows_idx],
                top_n=20,
            )
            daily_records.append(rec)
            sample_rows.extend(s_rows)

        pred_path = ckpt_mgr.predictions_path(sys_id, "HGB_Protocol", fold_2024.fold_id)
        pred_sha, row_cnt = write_fold_predictions_csv_gz(pred_path, sample_rows)
        recomputed = recompute_daily_records_from_predictions_csv_gz(pred_path, top_n=20)
        if tuple(recomputed) != tuple(daily_records):
            raise ValueError(f"Smoke roundtrip .csv.gz 重算不一致：{sys_id}")

        summary = summarize_v7_daily_records(daily_records)
        identity = {
            "run_id": f"{run_id}_smoke",
            "code_sha256": code_sha,
            "v7_bundle_sha256": v7.summary.bundle_sha256,
            "seed": seed,
            "system_id": sys_id,
            "fold_spec_sha256": fold_2024.fold_spec_sha256(),
        }
        ckpt_mgr.save_checkpoint(
            V7GroupModelFoldCheckpoint(
                experiment_group=sys_id,
                model_id="HGB_Protocol",
                fold_id=fold_2024.fold_id,
                identity=identity,
                daily_records=tuple(daily_records),
                summary=summary,
                predictions_relpath=f"predictions/{pred_path.name}",
                predictions_sha256=pred_sha,
                predictions_row_count=row_cnt,
                fit_predict_elapsed_ms=int((time.perf_counter() - t0) * 1000),
                completed_at_utc=datetime.now(timezone.utc).isoformat(),
                payload_sha256=_compute_v7_daily_records_payload_sha256(daily_records),
            )
        )
        # Verify same-session read & mismatch rejection
        _ = ckpt_mgr.load_verified(sys_id, "HGB_Protocol", fold_2024.fold_id, expected_identity=identity)
        smoke_results[sys_id] = {
            "mean_rank_ic": summary["mean_rank_ic"],
            "mean_top20_gross_bp": summary["mean_top_n_gross_bp"],
            "days": summary["days"],
            "elapsed_sec": round(time.perf_counter() - t0, 3),
        }

    # Check code identity rejection works
    tampered_rejected = False
    try:
        ckpt_mgr.load_verified(
            WORKFLOW_SYSTEM_IDS[0],
            "HGB_Protocol",
            fold_2024.fold_id,
            expected_identity={
                "run_id": f"{run_id}_smoke",
                "code_sha256": "0" * 64,
                "v7_bundle_sha256": v7.summary.bundle_sha256,
                "seed": seed,
                "system_id": WORKFLOW_SYSTEM_IDS[0],
                "fold_spec_sha256": fold_2024.fold_spec_sha256(),
            },
        )
    except CheckpointIdentityMismatchError:
        tampered_rejected = True
    if not tampered_rejected:
        raise AssertionError("Smoke checkpoint identity mismatch check failed!")

    report = {
        "schema_version": "baldr.arena.p1_workflow_routing_smoke.v1",
        "status": "passed",
        "run_id": f"{run_id}_smoke",
        "code_sha256": code_sha,
        "runtime_environment": collect_runtime_environment_info(),
        "oof_audit": oof_store.coverage_audit,
        "code_mismatch_rejection_verified": tampered_rejected,
        "fold_2024_smoke_leaderboard": smoke_results,
    }
    (out_dir / "routing_smoke_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


def run_routing_v7_full_experiment(
    routing_data: RoutingV7LoadedDataset,
    *,
    checkpoint_dir: str | Path,
    run_id: str = DEFAULT_ROUTING_V7_RUN_ID,
    cadence: str = "annual",
    seed: int = 42,
    test_years: Sequence[str] | None = None,
    exclude_symbol_0050: bool = False,
    exclude_905_factor_one_labels: bool = False,
    systems: Sequence[str] = WORKFLOW_SYSTEM_IDS,
    hgb_max_iter: int = 100,
    bootstrap_draws: int = 1000,
) -> dict[str, Any]:
    """Run full Purged Walk-Forward Workflow Routing Arena with fold checkpoints & per-sample .csv.gz."""
    v7 = routing_data.v7
    ckpt_path = Path(checkpoint_dir)
    ckpt_mgr = V7CheckpointManager(ckpt_path)

    _, usable_mask, folds, split_audit = build_routing_walk_forward_folds(
        v7,
        cadence=cadence,
        exclude_symbol_0050=exclude_symbol_0050,
        exclude_905_factor_one_labels=exclude_905_factor_one_labels,
    )
    if test_years is not None:
        target_years = set(test_years)
        folds = tuple(f for f in folds if f.test_year in target_years or any(f.test_year.startswith(y) for y in target_years))

    oof_store = build_or_load_chronological_oof_store(
        routing_data,
        usable_label_mask=usable_mask,
        checkpoint_dir=ckpt_path / "oof_store",
        run_id=run_id,
        seed=seed,
        hgb_max_iter=hgb_max_iter,
    )

    code_sha = compute_routing_v7_code_sha256()
    env_info = collect_runtime_environment_info()
    env_sig = {
        "python_version": env_info["python_version"],
        "scikit_learn_version": env_info["scikit_learn_version"],
        "numpy_version": env_info["numpy_version"],
    }
    bundle_hashes_sha = hashlib.sha256(
        json.dumps(dict(routing_data.bundle_sha256s), sort_keys=True).encode("utf-8")
    ).hexdigest()

    date_to_regime2x2: dict[str, str] = {}
    date_to_regime6quad: dict[str, str] = {}
    for d_str, r2, r6 in zip(
        v7.all_decision_dates,
        routing_data.all_regime_2x2_causal,
        routing_data.all_regime_6quad_causal,
    ):
        if d_str not in date_to_regime2x2:
            date_to_regime2x2[d_str] = r2
            date_to_regime6quad[d_str] = r6

    total_units = len(systems) * len(folds)
    reused_units = 0
    executed_units = 0
    all_records: dict[str, dict[str, list[DailyExAnteEvalRecord]]] = defaultdict(dict)
    unit_diagnostics: dict[str, dict[str, Any]] = defaultdict(dict)
    w6_all_hedge_rows: list[dict[str, Any]] = []

    for sys_id in systems:
        for fold in folds:
            identity = {
                "schema_version": "baldr.arena.p1_workflow_routing_ckpt.v2",
                "run_id": run_id,
                "cadence": cadence,
                "code_sha256": code_sha,
                "bundle_hashes_sha256": bundle_hashes_sha,
                "seed": seed,
                "hgb_max_iter": hgb_max_iter,
                "exclude_symbol_0050": exclude_symbol_0050,
                "exclude_905_factor_one_labels": exclude_905_factor_one_labels,
                "system_id": sys_id,
                "fold_id": fold.fold_id,
                "fold_spec_sha256": fold.fold_spec_sha256(),
                "oof_artifact_sha256": oof_store.oof_artifact_sha256,
                "env_signature": env_sig,
            }
            existing = ckpt_mgr.load_verified(
                sys_id,
                "HGB_Protocol",
                fold.fold_id,
                expected_identity=identity,
            )
            if existing is not None:
                reused_units += 1
                all_records[sys_id][fold.fold_id] = list(existing.daily_records)
                continue

            t0 = time.perf_counter()
            pred_scaled_int, diag = _predict_system_fold(
                sys_id,
                routing_data,
                fold,
                oof_store,
                usable_label_mask=usable_mask,
                exclude_symbol_0050=exclude_symbol_0050,
                seed=seed,
                hgb_max_iter=hgb_max_iter,
            )
            if "w6_hedge_records" in diag:
                w6_all_hedge_rows.extend(diag.pop("w6_hedge_records"))

            te_idx = fold.test_candidate_indices
            by_date_pos: dict[str, list[int]] = defaultdict(list)
            for pos, row_idx in enumerate(te_idx):
                by_date_pos[v7.all_decision_dates[row_idx]].append(pos)

            daily_records: list[DailyExAnteEvalRecord] = []
            sample_rows: list[Any] = []
            for d_str in sorted(by_date_pos.keys()):
                pos = np.asarray(by_date_pos[d_str], dtype=np.int64)
                rows_idx = te_idx[pos]
                rec, s_rows = evaluate_daily_ex_ante_candidates(
                    decision_date=d_str,
                    sample_ids=[v7.all_sample_ids[i] for i in rows_idx],
                    symbols=[v7.all_symbols[i] for i in rows_idx],
                    predicted_scores_micro_bp=pred_scaled_int[pos],
                    usable_label_flags=usable_mask[rows_idx],
                    actual_returns_bp_nullable=v7.all_targets_bp_nullable[rows_idx],
                    bundle_label_statuses=[v7.all_label_statuses[i] for i in rows_idx],
                    scoped_label_origins=[v7.all_scoped_label_origins[i] for i in rows_idx],
                    top_n=20,
                )
                daily_records.append(rec)
                sample_rows.extend(s_rows)

            pred_path = ckpt_mgr.predictions_path(sys_id, "HGB_Protocol", fold.fold_id)
            pred_sha, row_cnt = write_fold_predictions_csv_gz(pred_path, sample_rows)
            recomputed = recompute_daily_records_from_predictions_csv_gz(pred_path, top_n=20)
            if tuple(recomputed) != tuple(daily_records):
                raise ValueError(f"{sys_id} {fold.fold_id} .csv.gz 重算結果與記憶中 daily_records 不符！")

            ckpt = V7GroupModelFoldCheckpoint(
                experiment_group=sys_id,
                model_id="HGB_Protocol",
                fold_id=fold.fold_id,
                identity=identity,
                daily_records=tuple(daily_records),
                summary=summarize_v7_daily_records(daily_records),
                predictions_relpath=f"predictions/{pred_path.name}",
                predictions_sha256=pred_sha,
                predictions_row_count=row_cnt,
                fit_predict_elapsed_ms=int((time.perf_counter() - t0) * 1000),
                completed_at_utc=datetime.now(timezone.utc).isoformat(),
                payload_sha256=_compute_v7_daily_records_payload_sha256(daily_records),
            )
            ckpt_mgr.save_checkpoint(ckpt)
            executed_units += 1
            all_records[sys_id][fold.fold_id] = daily_records
            unit_diagnostics[sys_id][fold.fold_id] = diag
            print(
                f"[Routing] {sys_id} {fold.fold_id} done in {time.perf_counter()-t0:.1f}s "
                f"(reused={reused_units}, fresh={executed_units}/{total_units})",
                flush=True,
            )

    # Export W6 hedge weights CSV.gz if any freshly computed rows exist
    w6_weights_path = ckpt_path / "w6_hedge_weights.csv.gz"
    if w6_all_hedge_rows and not w6_weights_path.is_file():
        with gzip.open(w6_weights_path, "wt", encoding="utf-8", newline="") as gz:
            gz.write(
                "decision_date,decision_at,max_matured_prior_decision_date_used,"
                "matured_prior_dates_used_count,expert_id,weight_float,"
                "cumulative_matured_rank_ic_mean,fallback_mode\n"
            )
            for row in w6_all_hedge_rows:
                gz.write(
                    f"{row['decision_date']},{row['decision_at']},"
                    f"{row['max_matured_prior_decision_date_used']},{row['matured_prior_dates_used_count']},"
                    f"{row['expert_id']},{row['weight_float']},{row['cumulative_matured_rank_ic_mean']},"
                    f"{row['fallback_mode']}\n"
                )

    def _collect_period(period_roles: set[str]) -> dict[str, Any]:
        target_folds = [f for f in folds if f.period_role in period_roles]
        fold_ids = [f.fold_id for f in target_folds]
        sys_summaries: dict[str, Any] = {}
        sys_regime_2x2_slices: dict[str, Any] = {}
        sys_regime_6quad_slices: dict[str, Any] = {}
        sys_flat_records: dict[str, list[DailyExAnteEvalRecord]] = {}

        for sys_id in systems:
            flat: list[DailyExAnteEvalRecord] = []
            by_fold: dict[str, Any] = {}
            for fid in fold_ids:
                recs = all_records[sys_id][fid]
                flat.extend(recs)
                by_fold[fid] = summarize_v7_daily_records(recs)
            sys_flat_records[sys_id] = flat
            summary = summarize_v7_daily_records(flat)
            summary["by_fold"] = by_fold
            sys_summaries[sys_id] = summary
            sys_regime_2x2_slices[sys_id] = _summarize_regime_slices(flat, date_to_regime2x2)
            sys_regime_6quad_slices[sys_id] = _summarize_regime_slices(flat, date_to_regime6quad)

        paired_vs_c1: dict[str, Any] = {}
        if CORE_WORKFLOW_BENCHMARK_ID in sys_flat_records:
            c1_recs = sys_flat_records[CORE_WORKFLOW_BENCHMARK_ID]
            for sys_id in systems:
                if sys_id == CORE_WORKFLOW_BENCHMARK_ID:
                    continue
                paired_vs_c1[f"{sys_id}_minus_{CORE_WORKFLOW_BENCHMARK_ID}"] = compute_v7_paired_daily_ic_difference(
                    sys_flat_records[sys_id],
                    c1_recs,
                    comparison_label=f"{sys_id} - {CORE_WORKFLOW_BENCHMARK_ID}",
                    block_size_days=21,
                    bootstrap_draws=bootstrap_draws,
                    seed=seed,
                )

        return {
            "fold_ids": fold_ids,
            "systems": sys_summaries,
            "paired_differences_vs_c1": paired_vs_c1,
            "market_regime_2x2_slices": sys_regime_2x2_slices,
            "market_regime_6quad_slices": sys_regime_6quad_slices,
            "_flat_records": sys_flat_records,
        }

    return {
        "schema_version": "baldr.arena.p1_workflow_routing_experiment.v2",
        "run_id": run_id,
        "cadence": cadence,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "code_sha256": code_sha,
        "lane": "R_exploratory_research_only",
        "blind_test_status": {
            "2014_2024": "post_v5_v7_exploratory_not_untouched_blind",
            "2025": "development_only",
            "2026_post_2025": "development_post_2025_exploratory",
            "holdout": "unavailable",
        },
        "qualification": {
            "formal_label_eligible_rows": 0,
            "historical_pit_qualified": False,
            "bfi82u_included": False,
            "yahoo_us_indices_included": False,
            "factor_one_905_rows_included": not exclude_905_factor_one_labels,
            "symbol_0050_included": not exclude_symbol_0050,
            "net_return": "unknown",
        },
        "preregistered_configuration": {
            "benchmark_system": CORE_WORKFLOW_BENCHMARK_ID,
            "systems": list(systems),
            "hgb_max_iter": hgb_max_iter,
            "early_stopping": False,
            "seed": seed,
            "bundle_sha256s": dict(routing_data.bundle_sha256s),
        },
        "runtime_environment": collect_runtime_environment_info(),
        "split_audit": split_audit,
        "oof_audit": oof_store.coverage_audit,
        "checkpoint_execution": {
            "checkpoint_dir": str(ckpt_path),
            "total_units": total_units,
            "reused_checkpoint_units": reused_units,
            "executed_fresh_units": executed_units,
        },
        "evaluation_periods": {
            "pre_2025_walk_forward": _collect_period({"pre_2025_walk_forward"}),
            "development_2025_only": _collect_period({"development_only"}),
            "post_2025_exploratory_2026": _collect_period({"development_post_2025_exploratory"}),
            "all_mature_folds": _collect_period(
                {"pre_2025_walk_forward", "development_only", "development_post_2025_exploratory"}
            ),
        },
        "unit_diagnostics": dict(unit_diagnostics),
    }


def run_routing_cadence_experiment(
    routing_data: RoutingV7LoadedDataset,
    *,
    checkpoint_dir: str | Path,
    run_id: str = DEFAULT_ROUTING_V7_RUN_ID,
    cadence: str = "both",
    seed: int = 42,
    test_years: Sequence[str] | None = None,
    exclude_symbol_0050: bool = False,
    exclude_905_factor_one_labels: bool = False,
    systems: Sequence[str] = WORKFLOW_SYSTEM_IDS,
    hgb_max_iter: int = 100,
    bootstrap_draws: int = 1000,
) -> dict[str, Any]:
    """Execute fair annual vs. quarterly model updating frequency comparison across workflow topologies.

    Key guarantees:
      - Evaluated on identical pre-2025 trading days (exactly 1,216 trading days).
      - Evaluated on identical daily Top-150 candidate pool per day.
      - Purged walk-forward with initial training window >= 5.0 years.
      - Total Rank IC delta vs. C1_Annual is decomposed into:
          Total_Delta(S_Q - C1_A) = Cadence_Effect(S_Q - S_A) + Architecture_Effect(S_A - C1_A)
      - Explicitly documents that W6's online weighting layer updates daily on quarterly base experts.
    """
    ckpt_root = Path(checkpoint_dir)
    ckpt_root.mkdir(parents=True, exist_ok=True)

    annual_rep: dict[str, Any] | None = None
    quarterly_rep: dict[str, Any] | None = None

    if cadence in ("annual", "both"):
        print("\n================== [Cadence 1/2] RUNNING ANNUAL EXPANDING EXPERIMENT ==================", flush=True)
        annual_rep = run_routing_v7_full_experiment(
            routing_data,
            checkpoint_dir=ckpt_root / "annual",
            run_id=f"{run_id}_annual",
            cadence="annual",
            seed=seed,
            test_years=test_years,
            exclude_symbol_0050=exclude_symbol_0050,
            exclude_905_factor_one_labels=exclude_905_factor_one_labels,
            systems=systems,
            hgb_max_iter=hgb_max_iter,
            bootstrap_draws=bootstrap_draws,
        )

    if cadence in ("quarterly", "both"):
        print("\n================= [Cadence 2/2] RUNNING QUARTERLY EXPANDING EXPERIMENT =================", flush=True)
        quarterly_rep = run_routing_v7_full_experiment(
            routing_data,
            checkpoint_dir=ckpt_root / "quarterly",
            run_id=f"{run_id}_quarterly",
            cadence="quarterly",
            seed=seed,
            test_years=test_years,
            exclude_symbol_0050=exclude_symbol_0050,
            exclude_905_factor_one_labels=exclude_905_factor_one_labels,
            systems=systems,
            hgb_max_iter=hgb_max_iter,
            bootstrap_draws=bootstrap_draws,
        )

    synthesis: dict[str, Any] = {}
    if annual_rep is not None and quarterly_rep is not None:
        ann_pre2025 = annual_rep["evaluation_periods"]["pre_2025_walk_forward"]
        qtr_pre2025 = quarterly_rep["evaluation_periods"]["pre_2025_walk_forward"]
        ann_records = ann_pre2025["_flat_records"]
        qtr_records = qtr_pre2025["_flat_records"]

        c1_ann = ann_records[CORE_WORKFLOW_BENCHMARK_ID]
        c1_qtr = qtr_records[CORE_WORKFLOW_BENCHMARK_ID]

        cadence_effects: dict[str, Any] = {}
        arch_effects_ann: dict[str, Any] = {}
        arch_effects_qtr: dict[str, Any] = {}
        total_deltas_vs_c1_ann: dict[str, Any] = {}
        decomposition_table: list[dict[str, Any]] = []

        for sys_id in systems:
            rec_a = ann_records[sys_id]
            rec_q = qtr_records[sys_id]

            # Cadence effect: S_Q - S_A
            diff_cad = compute_v7_paired_daily_ic_difference(
                rec_q,
                rec_a,
                comparison_label=f"{sys_id}_Q - {sys_id}_A",
                block_size_days=21,
                bootstrap_draws=bootstrap_draws,
                seed=seed,
            )
            cadence_effects[sys_id] = diff_cad

            # Architecture effect Annual: S_A - C1_A
            if sys_id != CORE_WORKFLOW_BENCHMARK_ID:
                diff_arch_a = compute_v7_paired_daily_ic_difference(
                    rec_a,
                    c1_ann,
                    comparison_label=f"{sys_id}_A - C1_A",
                    block_size_days=21,
                    bootstrap_draws=bootstrap_draws,
                    seed=seed,
                )
                diff_arch_q = compute_v7_paired_daily_ic_difference(
                    rec_q,
                    c1_qtr,
                    comparison_label=f"{sys_id}_Q - C1_Q",
                    block_size_days=21,
                    bootstrap_draws=bootstrap_draws,
                    seed=seed,
                )
                diff_tot = compute_v7_paired_daily_ic_difference(
                    rec_q,
                    c1_ann,
                    comparison_label=f"{sys_id}_Q - C1_A",
                    block_size_days=21,
                    bootstrap_draws=bootstrap_draws,
                    seed=seed,
                )
            else:
                diff_arch_a = {
                    "comparison": f"{sys_id}_A - C1_A",
                    "days": len(rec_a),
                    "mean_diff_micro_ic": 0,
                    "mean_diff_rank_ic": "0.000000",
                    "std_diff_micro_ic": 0,
                    "std_diff_rank_ic": "0.000000",
                    "t_stat": "0.0000",
                    "block_bootstrap_ci95_micro_ic": [0, 0],
                    "block_bootstrap_ci95_rank_ic": ["0.000000", "0.000000"],
                    "block_size_days": 21,
                    "bootstrap_draws": bootstrap_draws,
                    "positive_diff_days": 0,
                    "negative_diff_days": 0,
                    "positive_diff_ratio": "0.0000",
                }
                diff_arch_q = {
                    "comparison": f"{sys_id}_Q - C1_Q",
                    "days": len(rec_q),
                    "mean_diff_micro_ic": 0,
                    "mean_diff_rank_ic": "0.000000",
                    "std_diff_micro_ic": 0,
                    "std_diff_rank_ic": "0.000000",
                    "t_stat": "0.0000",
                    "block_bootstrap_ci95_micro_ic": [0, 0],
                    "block_bootstrap_ci95_rank_ic": ["0.000000", "0.000000"],
                    "block_size_days": 21,
                    "bootstrap_draws": bootstrap_draws,
                    "positive_diff_days": 0,
                    "negative_diff_days": 0,
                    "positive_diff_ratio": "0.0000",
                }
                diff_tot = diff_cad

            arch_effects_ann[sys_id] = diff_arch_a
            arch_effects_qtr[sys_id] = diff_arch_q
            total_deltas_vs_c1_ann[sys_id] = diff_tot

            mean_ann_ic = ann_pre2025["systems"][sys_id]["mean_rank_ic"]
            mean_qtr_ic = qtr_pre2025["systems"][sys_id]["mean_rank_ic"]
            c_eff = float(diff_cad["mean_diff_rank_ic"])
            a_eff_ann = float(diff_arch_a["mean_diff_rank_ic"])
            tot_d = float(diff_tot["mean_diff_rank_ic"])

            w6_note = (
                "W6線上日頻Hedge權重更新；Base專家為季度OOF"
                if sys_id == "W6_Causal_Hedge_OOF"
                else ""
            )
            decomposition_table.append(
                {
                    "system_id": sys_id,
                    "annual_mean_rank_ic": round(float(mean_ann_ic), 6),
                    "quarterly_mean_rank_ic": round(float(mean_qtr_ic), 6),
                    "cadence_effect_delta": round(c_eff, 6),
                    "cadence_effect_t_stat": round(float(diff_cad["t_stat"]), 3),
                    "cadence_effect_ci95": diff_cad["block_bootstrap_ci95_rank_ic"],
                    "cadence_effect_positive_ratio": float(diff_cad["positive_diff_ratio"]),
                    "arch_effect_annual_delta": round(a_eff_ann, 6),
                    "arch_effect_annual_t_stat": round(float(diff_arch_a["t_stat"]), 3),
                    "total_delta_vs_c1_annual": round(tot_d, 6),
                    "math_identity_error": round(abs(tot_d - (c_eff + a_eff_ann)), 8),
                    "notes": w6_note,
                }
            )

        ann_days_count = int(ann_pre2025["systems"][CORE_WORKFLOW_BENCHMARK_ID]["days"])
        synthesis = {
            "schema_version": "baldr.arena.cadence_comparison_synthesis.v1",
            "evaluated_pre_2025_dates_count": ann_days_count,
            "is_dates_identical": bool(
                [r.decision_date for r in ann_records[CORE_WORKFLOW_BENCHMARK_ID]]
                == [r.decision_date for r in qtr_records[CORE_WORKFLOW_BENCHMARK_ID]]
            ),
            "cadence_effects_by_system": cadence_effects,
            "architecture_effects_annual": arch_effects_ann,
            "architecture_effects_quarterly": arch_effects_qtr,
            "total_deltas_vs_c1_annual": total_deltas_vs_c1_ann,
            "decomposition_table": decomposition_table,
            "w6_adaptive_topology_explanation": (
                "W6_Causal_Hedge_OOF 的權重層在日頻線上更新（以已成熟之 OOF 歷史 IC 計算 Hedge 權重），"
                "底層 Base 專家則是季度 OOF 模型。因此在 Annual 組中，W6 也是基於季度 OOF 進行日頻權重更新；"
                "在 Quarterly 組中，底層專家與外層折保持季度一致。"
            ),
        }
        (ckpt_root / "cadence_comparison_synthesis.json").write_text(
            json.dumps(synthesis, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    # Clean in-memory flat records before serialization
    if annual_rep is not None:
        for p_info in annual_rep["evaluation_periods"].values():
            p_info.pop("_flat_records", None)
        (ckpt_root / "annual_experiment_report.json").write_text(
            json.dumps(annual_rep, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if quarterly_rep is not None:
        for p_info in quarterly_rep["evaluation_periods"].values():
            p_info.pop("_flat_records", None)
        (ckpt_root / "quarterly_experiment_report.json").write_text(
            json.dumps(quarterly_rep, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    combined_report = {
        "schema_version": "baldr.arena.p1_cadence_routing_experiment.v1",
        "run_id": run_id,
        "cadence_mode": cadence,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "code_sha256": compute_routing_v7_code_sha256(),
        "annual_experiment": annual_rep,
        "quarterly_experiment": quarterly_rep,
        "cadence_comparison_synthesis": synthesis,
    }
    (ckpt_root / "routing_cadence_experiment_report.json").write_text(
        json.dumps(combined_report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return combined_report
