"""Baldr Arena P1 Workflow Routing Real-Data Bundle Loader (v7 + W1/W2-W6/W3/W4/W5).

Loads and cross-verifies the immutable E0-E3 v7 baseline ZIP alongside the
v7-aligned companion archives:
  - W1/W5 Market Regime Sidecar v2 + 2024 Patch v1 (excluding non-PIT BFI82U flows)
  - W4 Core Factors v1 (Top-150 subset) + 2024 Increment v2
  - W5 Stock Attributes v1 + 2024 Increment v2
  - W3 Risk Labels v1 + 2024 Increment v2
  - W2/W6 OOF Wiring & Causal Maturity Index v3

Fail-closed guarantees:
  1. Verifies every ZIP archive SHA-256 (if provided/defaulted) before reading.
  2. Verifies exact 1:1 `sample_id` equality (460,950 rows) and `decision_date`
     equality (3,073 dates) across all companion packs against E0-E3 v7.
  3. Explicitly excludes BFI82U institutional flow columns (`bfi_pit_qualified=false`)
     and all target/audit columns from model feature allowlists.
  4. Never falls back to synthetic data on any error or mismatch.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence
import zipfile

import numpy as np
import pandas as pd

from .cross_market_v5_loader import E0_FEATURES, compute_file_sha256, parse_aware_iso_timestamp
from .cross_market_v7_loader import (
    CrossMarketV7LoadedDataset,
    EXPECTED_BUNDLE_V7_SHA256,
    SENTINEL_MISSING_TARGET_BP,
    load_cross_market_v7_bundle,
)

# Verified companion archive filenames & SHA-256 digests (aligned to E0-E3 v7)
EXPECTED_COMPANION_BUNDLE_SHA256: dict[str, str] = {
    "e0_e3_v7": EXPECTED_BUNDLE_V7_SHA256,
    "w1_regime_v2": "fb63a9c1e12d96833bc5be7213be1569114fd4514da5aa1932d4e006de35d4b3",
    "w1_regime_patch_v1": "689dada494c3d2324625744f834c07ef665ac4c330c18d7d44bf2e3610641172",
    "w2_w6_wiring_v3": "6bcf9ef81534f3af6a1be9d8cae875ddc1b6a1893d7afeacbb4fbf11bff074b5",
    "w3_risk_v1": "9f0d822b55824eab8e478c34e99cd2b5d103123e79c9ad08b735a1c85612a5ff",
    "w3_risk_inc_v2": "1734e69214733f6fef24051d87f21118e89035fec4784991f0f1a6bcc34ffc39",
    "w4_core_v1": "e814a3de0dc6c3510f9b40906abacae310314e03b663d252ef4ba1e56b355e96",
    "w4_core_inc_v2": "1b8058e980b3ea276884d3b1a1e2879bd17e9ed449b4bfd30841754675f3da78",
    "w5_attr_v1": "49be1a2b28930ad67525445c62ec5e337e8e40c64098e21a120e8e45f48b920f",
    "w5_attr_inc_v2": "20a70c92b8a8126a1e211b6a4aafa54e580278060903d0d486119013f2529855",
}

DEFAULT_BUNDLE_FILENAMES: dict[str, str] = {
    "e0_e3_v7": "arena_cross_market_e0_e3_input_bundle_v7.zip",
    "w1_regime_v2": "arena_w1_w5_market_regime_sidecar_v2.zip",
    "w1_regime_patch_v1": "arena_w1_w5_regime_2024_patch_v1.zip",
    "w2_w6_wiring_v3": "arena_w2_w6_oof_wiring_schema_v3.zip",
    "w3_risk_v1": "arena_w3_risk_labels_v1.zip",
    "w3_risk_inc_v2": "arena_w3_risk_labels_2024_increment_v2.zip",
    "w4_core_v1": "arena_w4_universe_core_factors_v1.zip",
    "w4_core_inc_v2": "arena_w4_universe_core_factors_2024_increment_v2.zip",
    "w5_attr_v1": "arena_w5_stock_attributes_v1.zip",
    "w5_attr_inc_v2": "arena_w5_stock_attributes_2024_increment_v2.zip",
}

DEFAULT_BUNDLE_SUBDIRS: dict[str, str] = {
    "e0_e3_v7": "ml_arena_cross_market_e0_e3_input_bundle_20261111_v7",
    "w1_regime_v2": "ml_arena_w1_w5_market_regime_sidecar_20261111_v2",
    "w1_regime_patch_v1": "ml_arena_w1_w5_regime_2024_patch_20261111_v1",
    "w2_w6_wiring_v3": "ml_arena_w2_w6_oof_wiring_schema_20261111_v3",
    "w3_risk_v1": "ml_arena_w3_risk_labels_20261111_v1",
    "w3_risk_inc_v2": "ml_arena_w3_risk_labels_2024_increment_20261111_v2",
    "w4_core_v1": "ml_arena_w4_universe_core_factors_20261111_v1",
    "w4_core_inc_v2": "ml_arena_w4_universe_core_factors_2024_increment_20261111_v2",
    "w5_attr_v1": "ml_arena_w5_stock_attributes_20261111_v1",
    "w5_attr_inc_v2": "ml_arena_w5_stock_attributes_2024_increment_20261111_v2",
}

# Causal Taiwanese Market Regime features from W1/W5 sidecar v2 + 2024 patch v1
# Note: Strictly EXCLUDES BFI82U institutional flow columns (`bfi_pit_qualified=false`)
W1_CAUSAL_REGIME_FEATURES: tuple[str, ...] = (
    "taiex_price_return5_bp",
    "taiex_price_return10_bp",
    "taiex_close_vs_ma20_bp",
    "taiex_close_vs_ma60_bp",
    "taiex_drawdown_from_60d_high_bp",
    "taiex_realized_volatility10_bp",
    "taiex_realized_volatility60_bp",
    "observed_ew_momentum20_mean_bp",
    "observed_positive_mom20_breadth_bp",
    "observed_momentum20_iqr_bp",
    "taiex_ret60_causal_pct_rank_252d_bp",
    "taiex_vol20_causal_pct_rank_252d_bp",
    "breadth60_causal_pct_rank_252d_bp",
    "taiex_ret20_winsor_252d_bp",
    "taiex_vol20_winsor_252d_bp",
)

# W4 Causal Core Factors (all columns clean on Top-150; 60d columns allow native NaN)
W4_SHORT_CORE_FEATURES: tuple[str, ...] = (
    "ret5_adj_bp",
    "ret10_adj_bp",
    "rev5_neg_ret5_bp",
    "vol10_adj_bp",
    "close_vs_ma20_bp",
    "intraday_range20_mean_bp",
    "amihud_illiq20_bp_per_mtwd",
)

W4_60D_CORE_FEATURES: tuple[str, ...] = (
    "ret60_adj_bp",
    "vol60_adj_bp",
    "close_vs_ma60_bp",
    "close_in_60d_range_bp",
    "drawdown_from_60d_high_bp",
)

# W5 Causal Stock Attributes (strictly historical market cap separated from liquidity/vol)
W5_STOCK_ATTRIBUTE_FEATURES: tuple[str, ...] = (
    "mcap_log_e_milli",
    "mcap_pct_rank_daily_bp",
    "liquidity_pct_rank_daily_bp",
    "volatility_pct_rank_daily_bp",
)

# W3 Causal Pre-Decision Trailing Risk Feature
W3_TRAILING_RISK_FEATURES: tuple[str, ...] = (
    "trailing_atr20_pct_bp",
)

# Full unified Taiwanese local causal feature matrix (36 features: zero US/Yahoo cols, zero BFI82U cols)
ROUTING_FULL_LOCAL_FEATURES: tuple[str, ...] = (
    E0_FEATURES
    + W1_CAUSAL_REGIME_FEATURES
    + W4_SHORT_CORE_FEATURES
    + W4_60D_CORE_FEATURES
    + W5_STOCK_ATTRIBUTE_FEATURES
)

# Expert Feature Pools for W2 / W6 Chronological OOF Topologies (purely local Taiwanese causal)
EXPERT_FEATURE_POOLS: dict[str, tuple[str, ...]] = {
    "Expert_MomPV": E0_FEATURES,  # 10 E0 features (local 20d mom/vol/turnover + basic TAIEX)
    "Expert_ShortRevLiq": (
        W4_SHORT_CORE_FEATURES
        + W4_60D_CORE_FEATURES
        + W5_STOCK_ATTRIBUTE_FEATURES
    ),  # 16 short-horizon reversal, 60d range, illiquidity & mcap/vol/liq rank features
    "Expert_RegimeCond": ROUTING_FULL_LOCAL_FEATURES,  # All 40 causal local + market regime features
}

W3_STAGE1_RISK_FEATURES: tuple[str, ...] = (
    E0_FEATURES
    + W1_CAUSAL_REGIME_FEATURES[:10]
    + W4_SHORT_CORE_FEATURES
    + W5_STOCK_ATTRIBUTE_FEATURES
    + W3_TRAILING_RISK_FEATURES
)

FORBIDDEN_ROUTING_COLUMN_PREFIXES: tuple[str, ...] = (
    "gspc_",
    "ixic_",
    "sox_",
    "dji_",
    "rut_",
    "bfi_",
    "market_foreign_",
    "market_dealer_",
    "market_investment_trust",
    "market_market_total",
    "forward_",
    "actual_",
    "scoped_label_",
    "label_",
    "exit_",
    "tail_label",
)


@dataclass(frozen=True)
class RoutingV7LoadedDataset:
    """E0-E3 v7 aligned 1:1 with W1/W2-W6/W3/W4/W5 companion packs (460,950 rows)."""

    v7: CrossMarketV7LoadedDataset
    bundle_paths: Mapping[str, str]
    bundle_sha256s: Mapping[str, str]
    # Unified local causal feature matrix (460,950 x len(ROUTING_FULL_LOCAL_FEATURES)), float32 for HGB speed/NaN support
    routing_feature_names: tuple[str, ...]
    all_routing_features_f32: np.ndarray
    # Separate W3 trailing ATR20 risk feature (float32, NaN where missing trailing OHLC)
    w3_trailing_atr20_pct_bp_f32: np.ndarray
    # Per-sample regime & stock attribute buckets (length 460,950)
    all_regime_2x2_causal: tuple[str, ...]
    all_regime_6quad_causal: tuple[str, ...]
    all_asset_class: tuple[str, ...]
    all_mcap_tercile: np.ndarray  # int8 (1, 2, 3)
    all_liquidity_tercile: np.ndarray  # int8 (1, 2, 3)
    all_volatility_tercile: np.ndarray  # int8 (1, 2, 3)
    all_w5_grid_2x2_mcap: tuple[str, ...]
    # W3 causal tail-risk labels (strictly separate from features)
    all_w3_risk20_status: tuple[str, ...]
    all_w3_risk20_usable_mask: np.ndarray  # bool
    all_w3_drop_gt1500bp20d: np.ndarray  # int8 (0, 1, or -1 if missing/blocked)
    all_w3_worst_low_return20_bp: np.ndarray  # int64 (SENTINEL_MISSING_TARGET_BP if missing)
    all_w3_tail_available_epoch: np.ndarray  # int64 (-1 if missing)
    all_w3_exit_date_20d: tuple[str, ...]
    # W2/W6 causal maturity index by decision_date (exact 3,073 entries)
    maturity_by_date: Mapping[str, Mapping[str, Any]]

    def feature_indices(self, names: Sequence[str]) -> tuple[int, ...]:
        name_to_idx = {n: i for i, n in enumerate(self.routing_feature_names)}
        out: list[int] = []
        for col in names:
            for pref in FORBIDDEN_ROUTING_COLUMN_PREFIXES:
                if col.startswith(pref):
                    raise ValueError(f"安全違規：禁止欄位 {col!r} 進入路由特徵矩陣！")
            if col not in name_to_idx:
                raise ValueError(f"找不到路由特徵：{col!r}")
            out.append(name_to_idx[col])
        return tuple(out)


def resolve_companion_bundle_paths(bundle_root: str | Path) -> dict[str, Path]:
    """Resolve ZIP paths either from a flat staging folder or an output/ repo hierarchy."""
    root = Path(bundle_root)
    if not root.exists():
        raise FileNotFoundError(f"找不到資料包根目錄：{root}")

    resolved: dict[str, Path] = {}
    for key, fname in DEFAULT_BUNDLE_FILENAMES.items():
        flat_candidate = root / fname
        nested_candidate = root / DEFAULT_BUNDLE_SUBDIRS[key] / fname
        if flat_candidate.is_file():
            resolved[key] = flat_candidate
        elif nested_candidate.is_file():
            resolved[key] = nested_candidate
        else:
            raise FileNotFoundError(
                f"找不到資料包 {key!r}：嘗試過 {flat_candidate} 與 {nested_candidate}"
            )
    return resolved


def _verify_all_bundle_hashes(
    bundle_paths: Mapping[str, Path],
    expected_hashes: Mapping[str, str] | None,
) -> dict[str, str]:
    actual: dict[str, str] = {}
    for key, path in bundle_paths.items():
        digest = compute_file_sha256(path)
        if expected_hashes is not None and key in expected_hashes:
            exp = expected_hashes[key]
            if digest.lower() != exp.lower():
                raise ValueError(
                    f"資料包 {key!r} ({path.name}) SHA-256 不符（fail-closed 停止）：expected={exp}, actual={digest}"
                )
        actual[key] = digest
    return actual


def _load_w1_regime_aligned(
    v7: CrossMarketV7LoadedDataset,
    w1_v2_path: Path,
    w1_patch_path: Path,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load W1/W5 sidecar v2 + 2024 patch v1, strictly exclude BFI82U, and align to v7 decision_dates."""
    need_cols = (
        ["decision_date", "w5_regime_2x2_causal", "w5_regime_6quad_causal", "bfi_pit_qualified"]
        + list(W1_CAUSAL_REGIME_FEATURES)
    )
    with zipfile.ZipFile(w1_v2_path) as zf:
        df_base = pd.read_csv(zf.open("market_regime_by_decision_date.csv.gz"), compression="gzip", usecols=need_cols)
    with zipfile.ZipFile(w1_patch_path) as zf:
        df_patch = pd.read_csv(zf.open("w1_w5_market_regime_2024_patch_rows.csv.gz"), compression="gzip", usecols=need_cols)

    # Confirm BFI PIT status remains false everywhere
    if not (df_base["bfi_pit_qualified"].astype(str).str.lower() == "false").all():
        raise ValueError("W1 sidecar bfi_pit_qualified 非預期的 false 狀態！")

    df_base = df_base.set_index("decision_date")
    df_patch = df_patch.set_index("decision_date")
    df_base.update(df_patch)
    df_merged = df_base.reset_index()

    unique_v7_dates = sorted(set(v7.all_decision_dates))
    if len(df_merged) != len(unique_v7_dates):
        raise ValueError(f"W1 日期數 ({len(df_merged)}) 與 v7 ({len(unique_v7_dates)}) 不符！")
    df_merged = df_merged.set_index("decision_date")
    if set(df_merged.index) != set(unique_v7_dates):
        raise ValueError("W1 決策日集合與 v7 決策日集合不符！")

    # Map to all 460,950 sample rows via v7.all_decision_dates
    aligned = df_merged.loc[list(v7.all_decision_dates)].reset_index()
    return df_merged, aligned


def _apply_remove_and_patch_by_sample_id(
    base_df: pd.DataFrame,
    removed_ids_df: pd.DataFrame,
    patch_dfs: Sequence[pd.DataFrame],
    target_sample_ids: tuple[str, ...],
    label_name: str,
) -> pd.DataFrame:
    """Apply exact `(base - removed) override patch` contract and assert 1:1 alignment to target_sample_ids."""
    removed_set = set(removed_ids_df["sample_id"].astype(str))
    df = base_df[~base_df["sample_id"].astype(str).isin(removed_set)].copy()
    df["sample_id"] = df["sample_id"].astype(str)
    df = df.set_index("sample_id")
    for p_df in patch_dfs:
        p_copy = p_df.copy()
        p_copy["sample_id"] = p_copy["sample_id"].astype(str)
        p_copy = p_copy.set_index("sample_id")
        overlap = df.index.intersection(p_copy.index)
        if len(overlap) > 0:
            df = df.drop(index=overlap)
        df = pd.concat([df, p_copy], axis=0)

    if len(df) != len(target_sample_ids):
        raise ValueError(
            f"{label_name} 合併後列數 ({len(df)}) 與 v7 ({len(target_sample_ids)}) 不符！"
        )
    target_set = set(target_sample_ids)
    if set(df.index) != target_set:
        raise ValueError(f"{label_name} 合併後 sample_id 集合與 v7 不符！")
    return df.loc[list(target_sample_ids)]


def load_routing_v7_bundles(
    bundle_root: str | Path,
    *,
    expected_hashes: Mapping[str, str] | None = EXPECTED_COMPANION_BUNDLE_SHA256,
) -> RoutingV7LoadedDataset:
    """Load and cross-verify E0-E3 v7 plus W1/W2-W6/W3/W4/W5 companion packages."""
    paths = resolve_companion_bundle_paths(bundle_root)
    actual_hashes = _verify_all_bundle_hashes(paths, expected_hashes)

    # 1. Reuse existing strict v7 loader
    v7 = load_cross_market_v7_bundle(
        paths["e0_e3_v7"],
        expected_bundle_sha256=expected_hashes.get("e0_e3_v7") if expected_hashes else None,
        verify_audit_sample_ids=True,
    )

    # 2. Load W1 Market Regime (v2 + patch v1)
    _, w1_aligned = _load_w1_regime_aligned(v7, paths["w1_regime_v2"], paths["w1_regime_patch_v1"])

    # 3. Load W4 Core Factors Top-150 (v1 + inc v2)
    w4_cols = ["sample_id"] + list(W4_SHORT_CORE_FEATURES) + list(W4_60D_CORE_FEATURES)
    with zipfile.ZipFile(paths["w4_core_v1"]) as zf:
        w4_base = pd.read_csv(zf.open("w4_top150_core_factors.csv.gz"), compression="gzip", usecols=w4_cols)
    with zipfile.ZipFile(paths["w4_core_inc_v2"]) as zf:
        w4_rem = pd.read_csv(zf.open("w4_removed_v1_top150_sample_ids.csv.gz"), compression="gzip", usecols=["sample_id"])
        w4_inc = pd.read_csv(
            zf.open("w4_top150_core_factors_2024_77d_patch_and_increment.csv.gz"),
            compression="gzip",
            usecols=w4_cols,
        )
    w4_aligned = _apply_remove_and_patch_by_sample_id(
        w4_base, w4_rem, (w4_inc,), v7.all_sample_ids, "W4_Core_Factors"
    )

    # 4. Load W5 Stock Attributes (v1 + inc v2)
    w5_cols = [
        "sample_id",
        "asset_class",
        "mcap_tercile",
        "liquidity_tercile",
        "volatility_tercile",
        "w5_grid_2x2_x_mcap_tercile",
    ] + list(W5_STOCK_ATTRIBUTE_FEATURES)
    with zipfile.ZipFile(paths["w5_attr_v1"]) as zf:
        w5_base = pd.read_csv(zf.open("w5_stock_attributes_by_sample.csv.gz"), compression="gzip", usecols=w5_cols)
    with zipfile.ZipFile(paths["w5_attr_inc_v2"]) as zf:
        w5_rem = pd.read_csv(zf.open("w5_removed_v1_sample_ids.csv.gz"), compression="gzip", usecols=["sample_id"])
        w5_inc = pd.read_csv(
            zf.open("w5_stock_attributes_2024_66d_patch_and_increment.csv.gz"),
            compression="gzip",
            usecols=w5_cols,
        )
    w5_aligned = _apply_remove_and_patch_by_sample_id(
        w5_base, w5_rem, (w5_inc,), v7.all_sample_ids, "W5_Stock_Attributes"
    )

    # 5. Load W3 Risk Labels (v1 + boundary patch + inc v2)
    w3_cols = [
        "sample_id",
        "exit_date_20d",
        "tail_label20_available_at",
        "stock_risk20_status",
        "trailing_atr20_pct_bp",
        "forward_stock_drop_gt1500bp20d",
        "forward_stock_worst_low_return20_bp",
    ]
    with zipfile.ZipFile(paths["w3_risk_v1"]) as zf:
        w3_base = pd.read_csv(zf.open("w3_stock_and_market_risk_labels.csv.gz"), compression="gzip", usecols=w3_cols)
    with zipfile.ZipFile(paths["w3_risk_inc_v2"]) as zf:
        w3_rem = pd.read_csv(zf.open("w3_removed_v1_sample_ids.csv.gz"), compression="gzip", usecols=["sample_id"])
        w3_bp = pd.read_csv(zf.open("w3_stock_risk_labels_v1_boundary_patch.csv.gz"), compression="gzip", usecols=w3_cols)
        w3_inc = pd.read_csv(
            zf.open("w3_stock_risk_labels_2024_66d_patch_and_increment.csv.gz"),
            compression="gzip",
            usecols=w3_cols,
        )
    w3_aligned = _apply_remove_and_patch_by_sample_id(
        w3_base, w3_rem, (w3_bp, w3_inc), v7.all_sample_ids, "W3_Risk_Labels"
    )

    # 6. Load W2/W6 Causal Maturity Date Index (v3)
    with zipfile.ZipFile(paths["w2_w6_wiring_v3"]) as zf:
        w6_idx_df = pd.read_csv(zf.open("w6_causal_maturity_date_index.csv.gz"), compression="gzip")
    unique_dates = set(v7.all_decision_dates)
    if len(w6_idx_df) != len(unique_dates) or set(w6_idx_df["decision_date"].astype(str)) != unique_dates:
        raise ValueError("W2/W6 w6_causal_maturity_date_index 日期數與 v7 不符！")
    maturity_by_date: dict[str, dict[str, Any]] = {}
    for row in w6_idx_df.to_dict(orient="records"):
        d_str = str(row["decision_date"])
        maturity_by_date[d_str] = {
            "decision_at": str(row["decision_at"]),
            "matured_prior_decision_date_count": int(row["matured_prior_decision_date_count"]),
            "fully_matured_prior_decision_date_count": int(row["fully_matured_prior_decision_date_count"]),
            "max_any_matured_prior_decision_date": (
                "" if pd.isna(row["max_any_matured_prior_decision_date"]) else str(row["max_any_matured_prior_decision_date"])
            ),
            "max_fully_matured_prior_decision_date": (
                "" if pd.isna(row["max_fully_matured_prior_decision_date"]) else str(row["max_fully_matured_prior_decision_date"])
            ),
            "w6_hedge_min20_matured_dates_ready": bool(row["w6_hedge_min20_matured_dates_ready"]),
            "recommended_w6_fallback_policy": str(row["recommended_w6_fallback_policy"]),
        }

    # Assemble unified float32 routing feature matrix in exact ROUTING_FULL_LOCAL_FEATURES order
    e0_indices = v7.group_feature_indices("E0")
    e0_block = v7.all_features_int64[:, e0_indices].astype(np.float32)
    w1_block = w1_aligned[list(W1_CAUSAL_REGIME_FEATURES)].to_numpy(dtype=np.float32)
    w4_short_block = w4_aligned[list(W4_SHORT_CORE_FEATURES)].to_numpy(dtype=np.float32)
    w4_60d_block = w4_aligned[list(W4_60D_CORE_FEATURES)].to_numpy(dtype=np.float32)
    w5_block = w5_aligned[list(W5_STOCK_ATTRIBUTE_FEATURES)].to_numpy(dtype=np.float32)
    full_matrix = np.hstack([e0_block, w1_block, w4_short_block, w4_60d_block, w5_block])

    # Parse W3 risk labels and timestamps strictly
    w3_statuses = tuple(str(x) for x in w3_aligned["stock_risk20_status"].astype(str).tolist())
    w3_usable = np.array([s == "research_candidate_open_to_intrahorizon_low" for s in w3_statuses], dtype=bool)
    raw_drop = w3_aligned["forward_stock_drop_gt1500bp20d"].to_numpy(dtype=np.float64)
    w3_drop = np.full(len(v7.all_sample_ids), -1, dtype=np.int8)
    w3_drop[w3_usable] = raw_drop[w3_usable].astype(np.int8)

    raw_worst = w3_aligned["forward_stock_worst_low_return20_bp"].to_numpy(dtype=np.float64)
    w3_worst = np.full(len(v7.all_sample_ids), SENTINEL_MISSING_TARGET_BP, dtype=np.int64)
    w3_worst[w3_usable] = np.rint(raw_worst[w3_usable]).astype(np.int64)

    w3_avail_strs = w3_aligned["tail_label20_available_at"].fillna("").astype(str).tolist()
    w3_avail_epoch = np.full(len(v7.all_sample_ids), -1, dtype=np.int64)
    for idx, ts in enumerate(w3_avail_strs):
        if w3_usable[idx] and ts.strip():
            w3_avail_epoch[idx] = int(parse_aware_iso_timestamp(ts).timestamp())

    w3_exit_dates = tuple(str(x) for x in w3_aligned["exit_date_20d"].fillna("").astype(str).tolist())
    w3_atr = w3_aligned["trailing_atr20_pct_bp"].to_numpy(dtype=np.float32)

    return RoutingV7LoadedDataset(
        v7=v7,
        bundle_paths={k: str(p) for k, p in paths.items()},
        bundle_sha256s=actual_hashes,
        routing_feature_names=ROUTING_FULL_LOCAL_FEATURES,
        all_routing_features_f32=full_matrix,
        w3_trailing_atr20_pct_bp_f32=w3_atr,
        all_regime_2x2_causal=tuple(str(x) for x in w1_aligned["w5_regime_2x2_causal"].astype(str).tolist()),
        all_regime_6quad_causal=tuple(str(x) for x in w1_aligned["w5_regime_6quad_causal"].astype(str).tolist()),
        all_asset_class=tuple(str(x) for x in w5_aligned["asset_class"].astype(str).tolist()),
        all_mcap_tercile=w5_aligned["mcap_tercile"].to_numpy(dtype=np.int8),
        all_liquidity_tercile=w5_aligned["liquidity_tercile"].to_numpy(dtype=np.int8),
        all_volatility_tercile=w5_aligned["volatility_tercile"].to_numpy(dtype=np.int8),
        all_w5_grid_2x2_mcap=tuple(str(x) for x in w5_aligned["w5_grid_2x2_x_mcap_tercile"].astype(str).tolist()),
        all_w3_risk20_status=w3_statuses,
        all_w3_risk20_usable_mask=w3_usable,
        all_w3_drop_gt1500bp20d=w3_drop,
        all_w3_worst_low_return20_bp=w3_worst,
        all_w3_tail_available_epoch=w3_avail_epoch,
        all_w3_exit_date_20d=w3_exit_dates,
        maturity_by_date=maturity_by_date,
    )
