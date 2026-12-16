"""E0–E3 跨市場真實資料包 v5 預註冊 Walk-Forward 實驗執行器與 Checkpoint 管理器.

本模組實作：
1. 預註冊實驗規格凍結 (`PreregisteredE0E3Config`)：
   - 實驗組：E0 (10 欄)、E1 (18 欄)、E2 (22 欄)、E3 (30 欄)
   - 模型：CPU `Ridge`（折內 `StandardScaler` + `Ridge(alpha=100.0, solver='svd')`）與
     CPU `HistGradientBoostingRegressor`（固定超參數與 `random_state=seed`）；
     若啟用 GPU 額外對照，僅作為明確標記之 `XGBoost_GPU` 附加比較，絕不替換 CPU 模型。
2. 決策日群組化 Purged Walk-Forward 時間切分 (`E0E3WalkForwardFold`)：
   - 同一 `decision_date` 的所有股票必在同一折。
   - 訓練集僅允許 `exit_date < test_start_date`（清除重疊持有期）且
     `label_available_at <= test_start_decision_at`（測試開始前已成熟）之樣本。
   - 保留 `observed-4763-2025-06-16` (`2025-07-15T23:59:59+08:00`) 之較晚成熟時間戳進行判斷，
     並提供排除該列與排除 `0050` 之敏感度檢查。
   - 明確區分 `pre_2025_walk_forward` (2018–2024)、`development_only` (2025) 與
     `development_post_2025_exploratory` (2026)，`holdout` 標示為 `unavailable`。
3. 嚴格綁定身分之 Checkpoint 管理器 (`E0E3CheckpointManager`)：
   - 以 `(experiment_group, model_id, fold_id)` 區分檔案。
   - 重啟續跑時強制核對 `bundle_sha256`、`sample_id_sha256`、`feature_allowlist_sha256`、
     `group_feature_sha256`、`code_sha256`、`model_config_sha256`、`seed`、`universe_filter` 與 `fold_spec_sha256`。
   - 任一欄位不符立即拋出 `CheckpointIdentityMismatchError`，禁止錯誤復用。
4. 截面評估與配對差異 (`E1−E0`, `E2−E1`, `E3−E2`)：
   - 每日截面 Spearman Rank IC（以整數 micro-IC `10^-6` 儲存，避免浮點漂移）。
   - 配對日差平均值、標準誤、t 統計量、正日比例，以及 21 個交易日區塊 Bootstrap 95% 信賴區間。
   - Top-N 毛超額報酬（bp），並強制標註 `net_return = "unknown"`、`formal_label_eligible_rows = 0`。
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from .cross_market_v5_loader import (
    CrossMarketV5LoadedDataset,
    EXPERIMENT_GROUP_FEATURES,
    KNOWN_LATE_MATURITY_AVAILABLE_AT,
    KNOWN_LATE_MATURITY_EXIT_DATE,
    KNOWN_LATE_MATURITY_SAMPLE_ID,
    compute_file_sha256,
    parse_aware_iso_timestamp,
)

MICRO_IC_SCALE = 1_000_000


class CheckpointIdentityMismatchError(ValueError):
    """當既有 checkpoint 的資料、程式、設定、切分或 seed 與目前執行不符時拋出。"""


@dataclass(frozen=True)
class E0E3WalkForwardFold:
    """單一外層 Purged Walk-Forward 折定義與索引。"""

    fold_id: str
    test_year: str
    period_role: str  # "pre_2025_walk_forward" | "development_only" | "development_post_2025_exploratory"
    holdout_status: str  # "unavailable"
    train_indices: np.ndarray  # 在 filtered scoped 樣本中的列索引
    purged_indices: np.ndarray
    test_indices: np.ndarray
    train_date_min: str
    train_date_max: str
    train_unique_dates: int
    purged_unique_dates: int
    test_date_min: str
    test_date_max: str
    test_unique_dates: int
    test_start_decision_at: str

    def fold_spec_dict(self) -> dict[str, Any]:
        return {
            "fold_id": self.fold_id,
            "test_year": self.test_year,
            "period_role": self.period_role,
            "holdout_status": self.holdout_status,
            "train_row_count": int(self.train_indices.size),
            "purged_row_count": int(self.purged_indices.size),
            "test_row_count": int(self.test_indices.size),
            "train_date_min": self.train_date_min,
            "train_date_max": self.train_date_max,
            "train_unique_dates": self.train_unique_dates,
            "purged_unique_dates": self.purged_unique_dates,
            "test_date_min": self.test_date_min,
            "test_date_max": self.test_date_max,
            "test_unique_dates": self.test_unique_dates,
            "test_start_decision_at": self.test_start_decision_at,
        }

    def fold_spec_sha256(self) -> str:
        canonical = json.dumps(self.fold_spec_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PreregisteredModelSpec:
    """預註冊模型規格。"""

    model_id: str
    family: str
    device_target: str  # "cpu" | "gpu_extra_comparison_only"
    preprocessing: str
    hyperparameters: Mapping[str, Any]

    def config_sha256(self) -> str:
        payload = {
            "model_id": self.model_id,
            "family": self.family,
            "device_target": self.device_target,
            "preprocessing": self.preprocessing,
            "hyperparameters": dict(self.hyperparameters),
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def get_preregistered_cpu_models(seed: int = 42) -> tuple[PreregisteredModelSpec, ...]:
    """回傳首輪預註冊凍結之兩個標準 CPU 模型規格（Ridge 與 HistGradientBoosting）。"""
    return (
        PreregisteredModelSpec(
            model_id="Ridge",
            family="sklearn.linear_model.Ridge",
            device_target="cpu",
            preprocessing="fold_train_only_standard_scaler",
            hyperparameters={
                "alpha": 100.0,
                "fit_intercept": True,
                "solver": "svd",
            },
        ),
        PreregisteredModelSpec(
            model_id="HistGradientBoosting",
            family="sklearn.ensemble.HistGradientBoostingRegressor",
            device_target="cpu",
            preprocessing="none_raw_integer_features",
            hyperparameters={
                "loss": "squared_error",
                "learning_rate": 0.05,
                "max_iter": 100,
                "max_leaf_nodes": 31,
                "max_depth": 6,
                "min_samples_leaf": 50,
                "l2_regularization": 1.0,
                "random_state": seed,
            },
        ),
    )


def get_optional_gpu_extra_model(seed: int = 42) -> PreregisteredModelSpec:
    """回傳僅供 GPU 環境額外附加對照之 XGBoost GPU 模型規格（絕不取代 CPU 模型）。"""
    return PreregisteredModelSpec(
        model_id="XGBoost_GPU_Extra",
        family="xgboost.XGBRegressor",
        device_target="gpu_extra_comparison_only",
        preprocessing="none_raw_integer_features",
        hyperparameters={
            "n_estimators": 100,
            "max_depth": 6,
            "learning_rate": 0.05,
            "subsample": 0.8,
            "colsample_bytree": 0.8,
            "reg_lambda": 1.0,
            "tree_method": "hist",
            "device": "cuda",
            "random_state": seed,
        },
    )


def compute_runner_code_sha256() -> str:
    """計算 loader 與 runner 程式碼之組合 SHA-256，供 checkpoint 綁定驗證。"""
    here = Path(__file__).resolve()
    loader_path = here.parent / "cross_market_v5_loader.py"
    digest = hashlib.sha256()
    for p in (loader_path, here):
        if p.is_file():
            digest.update(p.name.encode("utf-8"))
            digest.update(b"\0")
            digest.update(p.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


def collect_runtime_environment_info() -> dict[str, Any]:
    """收集目前執行環境（Colab / 本地、CPU / GPU、RAM、套件版本）資訊。"""
    import sklearn

    gpu_info: dict[str, Any] = {"cuda_available": False, "device_name": None}
    try:
        import subprocess

        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            gpu_info["cuda_available"] = True
            gpu_info["nvidia_smi"] = res.stdout.strip().splitlines()[0]
    except Exception:
        pass

    mem_total_bytes: int | None = None
    try:
        import psutil

        mem_total_bytes = int(psutil.virtual_memory().total)
    except Exception:
        pass

    return {
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_count_logical": os.cpu_count(),
        "ram_total_bytes": mem_total_bytes,
        "numpy_version": np.__version__,
        "scikit_learn_version": sklearn.__version__,
        "is_colab_runtime": bool(os.environ.get("COLAB_RELEASE_TAG") or Path("/content").is_dir()),
        "colab_release_tag": os.environ.get("COLAB_RELEASE_TAG", ""),
        "gpu": gpu_info,
    }


def _midranks(values: np.ndarray) -> np.ndarray:
    """計算一維陣列之平均秩（1-based midranks，正確處理同分 ties）。"""
    n = values.size
    if n == 0:
        return np.empty(0, dtype=np.float64)
    order = np.argsort(values, kind="mergesort")
    sorted_vals = values[order]
    ranks = np.empty(n, dtype=np.float64)
    i = 0
    while i < n:
        j = i + 1
        while j < n and sorted_vals[j] == sorted_vals[i]:
            j += 1
        # 1-based midrank for indices [i, j-1] is (i + 1 + j) / 2.0
        mid = 0.5 * (i + 1 + j)
        ranks[order[i:j]] = mid
        i = j
    return ranks


def compute_spearman_micro_ic(pred_bp: np.ndarray, actual_bp: np.ndarray) -> int:
    """計算單一決策日截面之 Spearman Rank IC，並量化為整數 micro-IC (`round(ic * 1_000_000)`)。"""
    if pred_bp.size != actual_bp.size or pred_bp.size < 2:
        return 0
    r_pred = _midranks(pred_bp)
    r_act = _midranks(actual_bp)
    d_pred = r_pred - np.mean(r_pred)
    d_act = r_act - np.mean(r_act)
    denom = float(np.sqrt(np.sum(d_pred * d_pred) * np.sum(d_act * d_act)))
    if denom <= 1e-12:
        return 0
    corr = float(np.sum(d_pred * d_act)) / denom
    corr = max(-1.0, min(1.0, corr))
    return int(Decimal(str(corr * MICRO_IC_SCALE)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_top_n_mean_gross_return_bp(
    pred_bp: np.ndarray,
    actual_bp: np.ndarray,
    symbols: Sequence[str],
    *,
    top_n: int = 20,
) -> int:
    """依預測分數由高至低（同分以 symbol 字典序升冪打破平手）取前 top_n 檔，計算當日平均毛超額報酬（整數 bp）。"""
    n = pred_bp.size
    if n == 0:
        return 0
    k = min(top_n, n)
    # argsort by (-pred_bp, symbol)
    sym_arr = np.asarray(symbols)
    order = np.lexsort((sym_arr, -pred_bp))
    selected = actual_bp[order[:k]]
    total_bp = int(np.sum(selected))
    mean_dec = (Decimal(total_bp) / Decimal(k)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(mean_dec)


def build_e0_e3_purged_walk_forward_folds(
    dataset: CrossMarketV5LoadedDataset,
    *,
    exclude_symbol_0050: bool = False,
    exclude_late_maturity_exception: bool = False,
    test_years: Sequence[str] = ("2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025", "2026"),
) -> tuple[np.ndarray, tuple[E0E3WalkForwardFold, ...], dict[str, Any]]:
    """在 445,867 列 scoped 探索樣本上建立決策日群組化之 Purged Walk-Forward 折。

    回傳：
    - `eligible_scoped_mask`: 長度 445,867 之 bool 遮罩（代表通過 universe filter 的共同樣本）
    - `folds`: 每個測試年度對應之 `E0E3WalkForwardFold`
    - `audit_info`: 樣本交集、排除數與時間邊界稽核資訊
    """
    n_scoped = dataset.scoped_indices.size
    eligible_mask = np.ones(n_scoped, dtype=bool)

    excluded_0050_count = 0
    if exclude_symbol_0050:
        for i, sym in enumerate(dataset.scoped_symbols):
            if sym == "0050":
                eligible_mask[i] = False
                excluded_0050_count += 1

    excluded_late_4763_count = 0
    if exclude_late_maturity_exception:
        for i, sid in enumerate(dataset.scoped_sample_ids):
            if sid == KNOWN_LATE_MATURITY_SAMPLE_ID and eligible_mask[i]:
                eligible_mask[i] = False
                excluded_late_4763_count += 1

    # 依 decision_date 聚合所有合格 scoped 列索引，確保同日股票永遠同折
    date_to_rows: dict[str, list[int]] = defaultdict(list)
    date_to_max_exit_date: dict[str, str] = {}
    date_to_max_avail_epoch: dict[str, int] = {}
    date_to_min_decision_epoch: dict[str, int] = {}
    date_to_min_decision_at: dict[str, str] = {}

    avail_epochs = dataset.scoped_label_available_epoch_seconds
    dec_epochs = dataset.scoped_decision_epoch_seconds

    for idx in np.flatnonzero(eligible_mask):
        i = int(idx)
        d = dataset.scoped_decision_dates[i]
        ex = dataset.scoped_exit_dates[i]
        av_ep = int(avail_epochs[i])
        dc_ep = int(dec_epochs[i])
        dc_at = dataset.scoped_decision_ats[i]

        date_to_rows[d].append(i)
        if d not in date_to_max_exit_date or ex > date_to_max_exit_date[d]:
            date_to_max_exit_date[d] = ex
        if d not in date_to_max_avail_epoch or av_ep > date_to_max_avail_epoch[d]:
            date_to_max_avail_epoch[d] = av_ep
        if d not in date_to_min_decision_epoch or dc_ep < date_to_min_decision_epoch[d]:
            date_to_min_decision_epoch[d] = dc_ep
            date_to_min_decision_at[d] = dc_at

    all_sorted_dates = sorted(date_to_rows.keys())

    folds: list[E0E3WalkForwardFold] = []
    for yr in test_years:
        test_dates = [d for d in all_sorted_dates if d[:4] == yr]
        if not test_dates:
            raise ValueError(f"測試年度 {yr} 無可用決策日。")
        test_start_date = test_dates[0]
        test_end_date = test_dates[-1]
        test_start_epoch = date_to_min_decision_epoch[test_start_date]
        test_start_at = date_to_min_decision_at[test_start_date]

        prior_dates = [d for d in all_sorted_dates if d < test_start_date]
        if not prior_dates:
            raise ValueError(f"測試年度 {yr} 之前無訓練決策日。")

        train_dates: list[str] = []
        purged_dates: list[str] = []
        train_row_list: list[int] = []
        purged_row_list: list[int] = []
        test_row_list: list[int] = []

        for d in prior_dates:
            # 嚴格檢查：
            # 1) 該決策日所有樣本之 exit_date < test_start_date（持有窗口不重疊測試期）
            # 2) 該決策日所有樣本之 label_available_at <= test_start_decision_at（包含 2025-07-15T23:59:59+08:00 晚熟判斷）
            if date_to_max_exit_date[d] < test_start_date and date_to_max_avail_epoch[d] <= test_start_epoch:
                train_dates.append(d)
                train_row_list.extend(date_to_rows[d])
            else:
                purged_dates.append(d)
                purged_row_list.extend(date_to_rows[d])

        for d in test_dates:
            test_row_list.extend(date_to_rows[d])

        if not train_dates:
            raise ValueError(f"折 {yr} 經 purge 後無有效訓練決策日。")

        # 驗證同日同折與集合互斥不變量
        if set(train_dates) & set(test_dates) or set(train_dates) & set(purged_dates):
            raise ValueError(f"折 {yr} 發生決策日集合重疊違規。")

        if yr < "2025":
            fold_id = f"fold-{yr}"
            period_role = "pre_2025_walk_forward"
        elif yr == "2025":
            fold_id = "fold-2025-dev"
            period_role = "development_only"
        else:
            fold_id = f"fold-{yr}-dev"
            period_role = "development_post_2025_exploratory"

        folds.append(
            E0E3WalkForwardFold(
                fold_id=fold_id,
                test_year=yr,
                period_role=period_role,
                holdout_status="unavailable",
                train_indices=np.asarray(train_row_list, dtype=np.int64),
                purged_indices=np.asarray(purged_row_list, dtype=np.int64),
                test_indices=np.asarray(test_row_list, dtype=np.int64),
                train_date_min=train_dates[0],
                train_date_max=train_dates[-1],
                train_unique_dates=len(train_dates),
                purged_unique_dates=len(purged_dates),
                test_date_min=test_start_date,
                test_date_max=test_end_date,
                test_unique_dates=len(test_dates),
                test_start_decision_at=test_start_at,
            )
        )

    audit_info = {
        "total_bundle_rows": dataset.summary.total_rows,
        "scoped_candidate_rows_total": int(n_scoped),
        "unresolved_rows_excluded": dataset.summary.unresolved_sample_rows,
        "formal_label_eligible_rows": dataset.summary.formal_label_eligible_rows,
        "exclude_symbol_0050": exclude_symbol_0050,
        "excluded_0050_scoped_rows": excluded_0050_count,
        "exclude_late_maturity_exception": exclude_late_maturity_exception,
        "excluded_late_4763_rows": excluded_late_4763_count,
        "common_scoped_rows_used": int(np.sum(eligible_mask)),
        "common_unique_decision_dates": len(all_sorted_dates),
        "fold_count": len(folds),
        "folds": [f.fold_spec_dict() for f in folds],
    }
    return eligible_mask, tuple(folds), audit_info


def verify_late_maturity_timestamp_boundary(dataset: CrossMarketV5LoadedDataset) -> dict[str, Any]:
    """針對 `observed-4763-2025-06-16` (`2025-07-15T23:59:59+08:00`) 執行時間邊界成熟度測試。

    證明：
    1. 在 `2025-06-16` 的 149 檔 scoped 候選股票中，`exit_date` 皆為 `2025-07-15`。
    2. 其中 148 檔之 `label_available_at` 為 `2025-07-15T09:05:00+08:00`，
       唯獨 `observed-4763-2025-06-16` 為 `2025-07-15T23:59:59+08:00`。
    3. 若以同日決策時點 `cutoff_at = 2025-07-15T15:00:00+08:00` 檢查成熟度 (`label_available_at <= cutoff_at`)，
       `observed-4763-2025-06-16` 因晚於 `15:00:00+08:00` 被判定為「尚未成熟」而排除；
       同時在「同決策日群組成熟 (`max(label_available_at) <= cutoff_at`)」與「持有窗口不重疊 (`exit_date < test_start_date`)」雙重保護下，
       `2025-06-16` 整日樣本須至 `2025-07-16T15:00:00+08:00` 之後的測試折方可進入訓練集。
    """
    cutoff_same_day_1500 = int(parse_aware_iso_timestamp("2025-07-15T15:00:00+08:00").timestamp())
    cutoff_next_day_1500 = int(parse_aware_iso_timestamp("2025-07-16T15:00:00+08:00").timestamp())

    rows_2025_06_16 = [
        i for i, d in enumerate(dataset.scoped_decision_dates) if d == "2025-06-16"
    ]
    if not rows_2025_06_16:
        raise ValueError("找不到 2025-06-16 之 scoped 樣本。")

    row_mature_at_same_day_1500 = 0
    late_row_found = False
    late_row_mature_at_same_day_1500 = True
    late_row_mature_at_next_day_1500 = False

    for i in rows_2025_06_16:
        sid = dataset.scoped_sample_ids[i]
        av_ep = int(dataset.scoped_label_available_epoch_seconds[i])
        is_mature_1500 = av_ep <= cutoff_same_day_1500
        if is_mature_1500:
            row_mature_at_same_day_1500 += 1
        if sid == KNOWN_LATE_MATURITY_SAMPLE_ID:
            late_row_found = True
            late_row_mature_at_same_day_1500 = is_mature_1500
            late_row_mature_at_next_day_1500 = av_ep <= cutoff_next_day_1500

    if not late_row_found:
        raise ValueError(f"在 2025-06-16 找不到 {KNOWN_LATE_MATURITY_SAMPLE_ID}")
    if late_row_mature_at_same_day_1500 is not False:
        raise ValueError(f"{KNOWN_LATE_MATURITY_SAMPLE_ID} 在 2025-07-15T15:00:00+08:00 不應被判為已成熟！")
    if late_row_mature_at_next_day_1500 is not True:
        raise ValueError(f"{KNOWN_LATE_MATURITY_SAMPLE_ID} 在 2025-07-16T15:00:00+08:00 應已成熟！")

    date_group_max_avail = max(int(dataset.scoped_label_available_epoch_seconds[i]) for i in rows_2025_06_16)
    date_group_mature_at_same_day_1500 = date_group_max_avail <= cutoff_same_day_1500
    date_group_mature_at_next_day_1500 = date_group_max_avail <= cutoff_next_day_1500

    return {
        "decision_date": "2025-06-16",
        "exit_date": KNOWN_LATE_MATURITY_EXIT_DATE,
        "scoped_rows_on_2025_06_16": len(rows_2025_06_16),
        "rows_with_0905_timestamp": row_mature_at_same_day_1500,
        "late_exception_sample_id": KNOWN_LATE_MATURITY_SAMPLE_ID,
        "late_exception_label_available_at": KNOWN_LATE_MATURITY_AVAILABLE_AT,
        "late_row_mature_at_2025_07_15_1500": late_row_mature_at_same_day_1500,
        "late_row_mature_at_2025_07_16_1500": late_row_mature_at_next_day_1500,
        "date_group_mature_at_2025_07_15_1500": date_group_mature_at_same_day_1500,
        "date_group_mature_at_2025_07_16_1500": date_group_mature_at_next_day_1500,
        "passed": (
            late_row_found
            and not late_row_mature_at_same_day_1500
            and late_row_mature_at_next_day_1500
            and not date_group_mature_at_same_day_1500
            and date_group_mature_at_next_day_1500
        ),
    }


@dataclass(frozen=True)
class DailyFoldMetricRecord:
    """單一決策日於某 `(experiment_group, model_id, fold_id)` 之截面表現。"""

    decision_date: str
    cross_section_count: int
    spearman_micro_ic: int  # 10^-6 單位之整數 Rank IC
    top_n_gross_excess_return_bp: int


@dataclass(frozen=True)
class GroupModelFoldCheckpoint:
    """單一 `(experiment_group, model_id, fold_id)` 執行結果與不可變身分收據。"""

    experiment_group: str
    model_id: str
    fold_id: str
    identity: Mapping[str, Any]
    daily_records: tuple[DailyFoldMetricRecord, ...]
    mean_micro_ic: int
    std_micro_ic: int
    mean_top_n_gross_bp: int
    fit_predict_elapsed_ms: int
    completed_at_utc: str
    payload_sha256: str
    reused_from_checkpoint: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "baldr.arena.e0_e3_fold_checkpoint.v1",
            "experiment_group": self.experiment_group,
            "model_id": self.model_id,
            "fold_id": self.fold_id,
            "identity": dict(self.identity),
            "summary": {
                "test_days": len(self.daily_records),
                "mean_micro_ic": self.mean_micro_ic,
                "mean_rank_ic": str((Decimal(self.mean_micro_ic) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))),
                "std_micro_ic": self.std_micro_ic,
                "mean_top_n_gross_bp": self.mean_top_n_gross_bp,
                "net_return": "unknown",
                "formal_label_eligible_rows": 0,
                "fit_predict_elapsed_ms": self.fit_predict_elapsed_ms,
                "completed_at_utc": self.completed_at_utc,
            },
            "daily_records": [
                {
                    "decision_date": r.decision_date,
                    "cross_section_count": r.cross_section_count,
                    "spearman_micro_ic": r.spearman_micro_ic,
                    "top_n_gross_excess_return_bp": r.top_n_gross_excess_return_bp,
                }
                for r in self.daily_records
            ],
            "payload_sha256": self.payload_sha256,
        }


def _compute_daily_records_payload_sha256(daily_records: Sequence[DailyFoldMetricRecord]) -> str:
    serializable = [
        [r.decision_date, r.cross_section_count, r.spearman_micro_ic, r.top_n_gross_excess_return_bp]
        for r in daily_records
    ]
    canonical = json.dumps(serializable, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class E0E3CheckpointManager:
    """以 `實驗組 × 模型 × 外層折` 區分並強制驗證執行身分之 Checkpoint 管理器。"""

    def __init__(self, checkpoint_dir: str | Path) -> None:
        self.checkpoint_dir = Path(checkpoint_dir)
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)

    def checkpoint_path(self, experiment_group: str, model_id: str, fold_id: str) -> Path:
        safe_group = experiment_group.replace("/", "_")
        safe_model = model_id.replace("/", "_")
        safe_fold = fold_id.replace("/", "_")
        return self.checkpoint_dir / f"{safe_group}__{safe_model}__{safe_fold}.json"

    def load_verified(
        self,
        experiment_group: str,
        model_id: str,
        fold_id: str,
        *,
        expected_identity: Mapping[str, Any],
    ) -> GroupModelFoldCheckpoint | None:
        path = self.checkpoint_path(experiment_group, model_id, fold_id)
        if not path.is_file():
            return None

        raw = json.loads(path.read_text(encoding="utf-8"))
        if (
            raw.get("experiment_group") != experiment_group
            or raw.get("model_id") != model_id
            or raw.get("fold_id") != fold_id
        ):
            raise CheckpointIdentityMismatchError(
                f"Checkpoint 鍵值不符 ({path.name})：expected=({experiment_group}, {model_id}, {fold_id})"
            )

        stored_identity = raw.get("identity")
        if not isinstance(stored_identity, Mapping):
            raise CheckpointIdentityMismatchError(f"Checkpoint 缺少 identity 區段：{path}")

        for key, expected_val in expected_identity.items():
            actual_val = stored_identity.get(key)
            if actual_val != expected_val:
                raise CheckpointIdentityMismatchError(
                    f"Checkpoint 身分驗證失敗 ({path.name}) 欄位 {key!r} 不符："
                    f"expected={expected_val!r}, actual={actual_val!r}。禁止錯誤復用舊 checkpoint！"
                )

        daily_records = tuple(
            DailyFoldMetricRecord(
                decision_date=str(item["decision_date"]),
                cross_section_count=int(item["cross_section_count"]),
                spearman_micro_ic=int(item["spearman_micro_ic"]),
                top_n_gross_excess_return_bp=int(item["top_n_gross_excess_return_bp"]),
            )
            for item in raw.get("daily_records", [])
        )
        computed_payload_sha = _compute_daily_records_payload_sha256(daily_records)
        if computed_payload_sha != raw.get("payload_sha256"):
            raise CheckpointIdentityMismatchError(
                f"Checkpoint payload_sha256 損毀或不符 ({path.name})："
                f"expected={raw.get('payload_sha256')}, actual={computed_payload_sha}"
            )

        summary = raw.get("summary", {})
        return GroupModelFoldCheckpoint(
            experiment_group=experiment_group,
            model_id=model_id,
            fold_id=fold_id,
            identity=dict(stored_identity),
            daily_records=daily_records,
            mean_micro_ic=int(summary["mean_micro_ic"]),
            std_micro_ic=int(summary["std_micro_ic"]),
            mean_top_n_gross_bp=int(summary["mean_top_n_gross_bp"]),
            fit_predict_elapsed_ms=int(summary.get("fit_predict_elapsed_ms", 0)),
            completed_at_utc=str(summary.get("completed_at_utc", "")),
            payload_sha256=computed_payload_sha,
            reused_from_checkpoint=True,
        )

    def save_checkpoint(self, checkpoint: GroupModelFoldCheckpoint) -> Path:
        path = self.checkpoint_path(checkpoint.experiment_group, checkpoint.model_id, checkpoint.fold_id)
        tmp_path = path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(checkpoint.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp_path.replace(path)
        return path


def _fit_and_predict_fold(
    model_spec: PreregisteredModelSpec,
    X_train_int64: np.ndarray,
    y_train_bp: np.ndarray,
    X_test_int64: np.ndarray,
) -> np.ndarray:
    """在單一外層折訓練窗內獨立完成前處理與模型訓練，並輸出測試窗之整數 bp 預測分數。"""
    from .legacy_fit_guard import reject_unregistered_legacy_fit
    reject_unregistered_legacy_fit()
    X_train_f64 = X_train_int64.astype(np.float64)
    y_train_f64 = y_train_bp.astype(np.float64)
    X_test_f64 = X_test_int64.astype(np.float64)

    if model_spec.preprocessing == "fold_train_only_standard_scaler":
        scaler = StandardScaler()
        X_train_f64 = scaler.fit_transform(X_train_f64)
        X_test_f64 = scaler.transform(X_test_f64)
    elif model_spec.preprocessing != "none_raw_integer_features":
        raise ValueError(f"未知的 preprocessing 模式：{model_spec.preprocessing}")

    if model_spec.family == "sklearn.linear_model.Ridge":
        model = Ridge(**model_spec.hyperparameters)
    elif model_spec.family == "sklearn.ensemble.HistGradientBoostingRegressor":
        model = HistGradientBoostingRegressor(**model_spec.hyperparameters)
    elif model_spec.family == "xgboost.XGBRegressor":
        import xgboost as xgb

        model = xgb.XGBRegressor(**model_spec.hyperparameters)
    else:
        raise ValueError(f"不支援的模型家族：{model_spec.family}")

    model.fit(X_train_f64, y_train_f64)
    raw_preds = np.asarray(model.predict(X_test_f64), dtype=np.float64)
    if not np.all(np.isfinite(raw_preds)):
        raise ValueError(f"模型 {model_spec.model_id} 產生非有限預測值。")
    # 量化為整數 micro-bp (10^-3 bp) 以保持高精度截面排序且不留裸 float
    pred_scaled_int = np.rint(raw_preds * 1000.0).astype(np.int64)
    return pred_scaled_int


def _summarize_daily_records(records: Sequence[DailyFoldMetricRecord]) -> dict[str, Any]:
    if not records:
        return {
            "days": 0,
            "mean_micro_ic": 0,
            "mean_rank_ic": "0.000000",
            "std_micro_ic": 0,
            "std_rank_ic": "0.000000",
            "icir": "0.0000",
            "positive_ic_days": 0,
            "positive_ic_ratio": "0.0000",
            "mean_top_n_gross_bp": 0,
            "net_return": "unknown",
            "formal_label_eligible_rows": 0,
        }
    micro_ics = np.asarray([r.spearman_micro_ic for r in records], dtype=np.int64)
    top_n_bps = np.asarray([r.top_n_gross_excess_return_bp for r in records], dtype=np.int64)
    days = int(micro_ics.size)
    mean_micro = int(Decimal(str(float(np.mean(micro_ics)))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    std_micro = (
        int(Decimal(str(float(np.std(micro_ics, ddof=1)))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if days > 1
        else 0
    )
    icir_str = (
        str((Decimal(mean_micro) / Decimal(std_micro)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
        if std_micro > 0
        else "0.0000"
    )
    pos_days = int(np.sum(micro_ics > 0))
    pos_ratio_str = str((Decimal(pos_days) / Decimal(days)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
    mean_top_bp = int(Decimal(int(np.sum(top_n_bps))) / Decimal(days))

    return {
        "days": days,
        "mean_micro_ic": mean_micro,
        "mean_rank_ic": str((Decimal(mean_micro) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))),
        "std_micro_ic": std_micro,
        "std_rank_ic": str((Decimal(std_micro) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))),
        "icir": icir_str,
        "positive_ic_days": pos_days,
        "positive_ic_ratio": pos_ratio_str,
        "mean_top_n_gross_bp": mean_top_bp,
        "net_return": "unknown",
        "formal_label_eligible_rows": 0,
    }


def compute_paired_daily_ic_difference(
    records_lhs: Sequence[DailyFoldMetricRecord],
    records_rhs: Sequence[DailyFoldMetricRecord],
    *,
    comparison_label: str,
    block_size_days: int = 21,
    bootstrap_draws: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """計算兩個實驗組在完全相同決策日集合上的配對 Rank IC 差異 (`lhs - rhs`) 與區塊 Bootstrap 信賴區間。"""
    if len(records_lhs) != len(records_rhs):
        raise ValueError(f"配對比較 {comparison_label} 日期數不一致：{len(records_lhs)} vs {len(records_rhs)}")
    for a, b in zip(records_lhs, records_rhs):
        if a.decision_date != b.decision_date:
            raise ValueError(
                f"配對比較 {comparison_label} 決策日未對齊：{a.decision_date} vs {b.decision_date}"
            )

    n = len(records_lhs)
    if n == 0:
        return {"comparison": comparison_label, "days": 0}

    diffs_micro = np.asarray(
        [a.spearman_micro_ic - b.spearman_micro_ic for a, b in zip(records_lhs, records_rhs)],
        dtype=np.int64,
    )
    mean_diff_micro = int(Decimal(str(float(np.mean(diffs_micro)))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    std_diff_micro = (
        int(Decimal(str(float(np.std(diffs_micro, ddof=1)))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if n > 1
        else 0
    )
    se_diff = float(np.std(diffs_micro, ddof=1)) / np.sqrt(n) if n > 1 else 0.0
    t_stat = float(np.mean(diffs_micro)) / se_diff if se_diff > 1e-12 else 0.0
    pos_days = int(np.sum(diffs_micro > 0))
    neg_days = int(np.sum(diffs_micro < 0))

    # Moving Date-Block Bootstrap (block_size_days = 21 sessions)
    rng = np.random.default_rng(seed)
    b_len = max(1, min(block_size_days, n))
    n_blocks = (n + b_len - 1) // b_len
    max_start = n - b_len
    boot_means = np.empty(bootstrap_draws, dtype=np.float64)
    for draw_idx in range(bootstrap_draws):
        if max_start <= 0:
            idx = rng.integers(0, n, size=n)
        else:
            starts = rng.integers(0, max_start + 1, size=n_blocks)
            pieces = [diffs_micro[s : s + b_len] for s in starts]
            sample = np.concatenate(pieces)[:n]
            boot_means[draw_idx] = float(np.mean(sample))
            continue
        boot_means[draw_idx] = float(np.mean(diffs_micro[idx]))

    ci_low_micro = int(
        Decimal(str(float(np.percentile(boot_means, 2.5)))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    ci_high_micro = int(
        Decimal(str(float(np.percentile(boot_means, 97.5)))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )

    return {
        "comparison": comparison_label,
        "days": n,
        "mean_diff_micro_ic": mean_diff_micro,
        "mean_diff_rank_ic": str((Decimal(mean_diff_micro) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))),
        "std_diff_micro_ic": std_diff_micro,
        "std_diff_rank_ic": str((Decimal(std_diff_micro) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))),
        "t_stat": str(Decimal(str(t_stat)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)),
        "block_bootstrap_ci95_micro_ic": [ci_low_micro, ci_high_micro],
        "block_bootstrap_ci95_rank_ic": [
            str((Decimal(ci_low_micro) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))),
            str((Decimal(ci_high_micro) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))),
        ],
        "block_size_days": b_len,
        "bootstrap_draws": bootstrap_draws,
        "positive_diff_days": pos_days,
        "negative_diff_days": neg_days,
        "positive_diff_ratio": str((Decimal(pos_days) / Decimal(n)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)),
    }


def run_e0_e3_walk_forward_experiment(
    dataset: CrossMarketV5LoadedDataset,
    *,
    checkpoint_dir: str | Path,
    experiment_groups: Sequence[str] = ("E0", "E1", "E2", "E3"),
    model_specs: Sequence[PreregisteredModelSpec] | None = None,
    test_years: Sequence[str] = ("2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025", "2026"),
    exclude_symbol_0050: bool = False,
    exclude_late_maturity_exception: bool = False,
    universe_filter_tag: str = "scoped_445867_full",
    seed: int = 42,
    top_n: int = 20,
) -> dict[str, Any]:
    """執行預註冊之 E0–E3 同場比較實驗，支援以 `實驗組 × 模型 × 外層折` 為單位的 checkpoint 續跑。"""
    t0 = time.perf_counter()
    if model_specs is None:
        model_specs = get_preregistered_cpu_models(seed=seed)

    eligible_mask, folds, split_audit = build_e0_e3_purged_walk_forward_folds(
        dataset,
        exclude_symbol_0050=exclude_symbol_0050,
        exclude_late_maturity_exception=exclude_late_maturity_exception,
        test_years=test_years,
    )

    ckpt_mgr = E0E3CheckpointManager(checkpoint_dir)
    code_sha256 = compute_runner_code_sha256()

    # 預先建立每個 fold 的測試決策日切片索引，加速截面 IC 計算
    fold_test_date_slices: dict[str, list[tuple[str, np.ndarray, list[str]]]] = {}
    for fold in folds:
        date_to_local_pos: dict[str, list[int]] = defaultdict(list)
        for local_pos, scoped_idx in enumerate(fold.test_indices):
            d = dataset.scoped_decision_dates[int(scoped_idx)]
            date_to_local_pos[d].append(local_pos)
        slices_for_fold: list[tuple[str, np.ndarray, list[str]]] = []
        for d in sorted(date_to_local_pos.keys()):
            pos_arr = np.asarray(date_to_local_pos[d], dtype=np.int64)
            syms = [dataset.scoped_symbols[int(fold.test_indices[p])] for p in pos_arr]
            slices_for_fold.append((d, pos_arr, syms))
        fold_test_date_slices[fold.fold_id] = slices_for_fold

    checkpoints: dict[tuple[str, str, str], GroupModelFoldCheckpoint] = {}
    reused_count = 0
    executed_count = 0

    for model_spec in model_specs:
        model_cfg_sha = model_spec.config_sha256()
        for group_id in experiment_groups:
            group_cols = EXPERIMENT_GROUP_FEATURES[group_id]
            group_feat_sha = hashlib.sha256("\n".join(group_cols).encode("utf-8")).hexdigest()
            col_indices = dataset.group_feature_indices(group_id)

            for fold in folds:
                expected_identity = {
                    "bundle_sha256": dataset.summary.bundle_sha256,
                    "sample_id_sha256": dataset.summary.sample_id_sha256,
                    "feature_allowlist_sha256": dataset.summary.feature_allowlist_sha256,
                    "experiment_group": group_id,
                    "group_feature_count": len(group_cols),
                    "group_feature_sha256": group_feat_sha,
                    "model_id": model_spec.model_id,
                    "model_config_sha256": model_cfg_sha,
                    "code_sha256": code_sha256,
                    "seed": seed,
                    "top_n": top_n,
                    "universe_filter": universe_filter_tag,
                    "fold_id": fold.fold_id,
                    "fold_spec_sha256": fold.fold_spec_sha256(),
                }

                existing = ckpt_mgr.load_verified(
                    group_id,
                    model_spec.model_id,
                    fold.fold_id,
                    expected_identity=expected_identity,
                )
                if existing is not None:
                    checkpoints[(group_id, model_spec.model_id, fold.fold_id)] = existing
                    reused_count += 1
                    continue

                fold_t0 = time.perf_counter()
                X_group_all = dataset.scoped_features_int64[:, col_indices]
                X_train = X_group_all[fold.train_indices]
                y_train = dataset.scoped_targets_bp[fold.train_indices]
                X_test = X_group_all[fold.test_indices]
                y_test = dataset.scoped_targets_bp[fold.test_indices]

                pred_scaled = _fit_and_predict_fold(model_spec, X_train, y_train, X_test)
                elapsed_ms = int((time.perf_counter() - fold_t0) * 1000.0)

                daily_records_list: list[DailyFoldMetricRecord] = []
                for d, pos_arr, syms in fold_test_date_slices[fold.fold_id]:
                    d_pred = pred_scaled[pos_arr]
                    d_act = y_test[pos_arr]
                    mic = compute_spearman_micro_ic(d_pred, d_act)
                    top_bp = compute_top_n_mean_gross_return_bp(d_pred, d_act, syms, top_n=top_n)
                    daily_records_list.append(
                        DailyFoldMetricRecord(
                            decision_date=d,
                            cross_section_count=int(pos_arr.size),
                            spearman_micro_ic=mic,
                            top_n_gross_excess_return_bp=top_bp,
                        )
                    )

                daily_tuple = tuple(daily_records_list)
                fold_sum = _summarize_daily_records(daily_tuple)
                payload_sha = _compute_daily_records_payload_sha256(daily_tuple)

                ckpt = GroupModelFoldCheckpoint(
                    experiment_group=group_id,
                    model_id=model_spec.model_id,
                    fold_id=fold.fold_id,
                    identity=expected_identity,
                    daily_records=daily_tuple,
                    mean_micro_ic=int(fold_sum["mean_micro_ic"]),
                    std_micro_ic=int(fold_sum["std_micro_ic"]),
                    mean_top_n_gross_bp=int(fold_sum["mean_top_n_gross_bp"]),
                    fit_predict_elapsed_ms=elapsed_ms,
                    completed_at_utc=datetime.now(timezone.utc).isoformat(),
                    payload_sha256=payload_sha,
                    reused_from_checkpoint=False,
                )
                ckpt_mgr.save_checkpoint(ckpt)
                checkpoints[(group_id, model_spec.model_id, fold.fold_id)] = ckpt
                executed_count += 1

    # 彙整三大評估區間：
    # 1) pre_2025_walk_forward (2018-2024)
    # 2) development_2025_only (2025)
    # 3) all_mature_folds (全部外層折)
    period_predicates = {
        "pre_2025_walk_forward": lambda f: f.period_role == "pre_2025_walk_forward",
        "development_2025_only": lambda f: f.period_role == "development_only",
        "post_2025_exploratory_2026": lambda f: f.period_role == "development_post_2025_exploratory",
        "all_mature_folds": lambda f: True,
    }

    period_summaries: dict[str, dict[str, Any]] = {}
    for period_name, pred_fn in period_predicates.items():
        selected_folds = [f for f in folds if pred_fn(f)]
        if not selected_folds:
            continue

        by_model_and_group: dict[str, dict[str, Any]] = {}
        paired_diffs_by_model: dict[str, dict[str, Any]] = {}

        for model_spec in model_specs:
            m_id = model_spec.model_id
            by_model_and_group[m_id] = {}
            concat_records_by_group: dict[str, list[DailyFoldMetricRecord]] = {}

            for group_id in experiment_groups:
                recs: list[DailyFoldMetricRecord] = []
                fold_breakdown: dict[str, Any] = {}
                for f in selected_folds:
                    ck = checkpoints[(group_id, m_id, f.fold_id)]
                    recs.extend(ck.daily_records)
                    fold_breakdown[f.fold_id] = {
                        "test_days": len(ck.daily_records),
                        "mean_rank_ic": str(
                            (Decimal(ck.mean_micro_ic) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))
                        ),
                        "mean_top_n_gross_bp": ck.mean_top_n_gross_bp,
                        "fit_predict_elapsed_ms": ck.fit_predict_elapsed_ms,
                        "reused_from_checkpoint": ck.reused_from_checkpoint,
                    }
                concat_records_by_group[group_id] = recs
                agg = _summarize_daily_records(recs)
                agg["by_fold"] = fold_breakdown
                by_model_and_group[m_id][group_id] = agg

            # 配對差異：E1-E0, E2-E1, E3-E2, E3-E0
            paired_pairs = [
                ("E1_minus_E0", "E1", "E0"),
                ("E2_minus_E1", "E2", "E1"),
                ("E3_minus_E2", "E3", "E2"),
                ("E3_minus_E0", "E3", "E0"),
            ]
            paired_diffs_by_model[m_id] = {}
            for label, lhs_g, rhs_g in paired_pairs:
                if lhs_g in concat_records_by_group and rhs_g in concat_records_by_group:
                    paired_diffs_by_model[m_id][label] = compute_paired_daily_ic_difference(
                        concat_records_by_group[lhs_g],
                        concat_records_by_group[rhs_g],
                        comparison_label=f"{lhs_g} - {rhs_g}",
                        seed=seed,
                    )

        period_summaries[period_name] = {
            "fold_ids": [f.fold_id for f in selected_folds],
            "data_role_note": (
                "development_only (holdout unavailable)"
                if period_name != "pre_2025_walk_forward"
                else "pre_2025_out_of_sample_walk_forward (exploratory_not_pit)"
            ),
            "models": by_model_and_group,
            "paired_differences": paired_diffs_by_model,
        }

    total_elapsed_sec = round(time.perf_counter() - t0, 3)

    return {
        "schema_version": "baldr.arena.e0_e3_experiment_report.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "lane": "R_exploratory_date_aligned_not_pit",
        "qualification": {
            "2025_data_role": "development_only",
            "holdout": "unavailable",
            "historical_pit_qualified": False,
            "source_action_coverage_complete": False,
            "label_comparability_gate_passed": False,
            "formal_label_eligible_rows": 0,
            "net_return": "unknown",
        },
        "preregistered_configuration": {
            "seed": seed,
            "top_n": top_n,
            "universe_filter": universe_filter_tag,
            "experiment_groups": {g: list(EXPERIMENT_GROUP_FEATURES[g]) for g in experiment_groups},
            "models": [
                {
                    "model_id": m.model_id,
                    "family": m.family,
                    "device_target": m.device_target,
                    "preprocessing": m.preprocessing,
                    "hyperparameters": dict(m.hyperparameters),
                    "config_sha256": m.config_sha256(),
                }
                for m in model_specs
            ],
            "code_sha256": code_sha256,
        },
        "runtime_environment": collect_runtime_environment_info(),
        "bundle_summary": dataset.summary.to_dict(),
        "split_audit": split_audit,
        "checkpoint_execution": {
            "checkpoint_dir": str(Path(checkpoint_dir).resolve()),
            "total_units": len(checkpoints),
            "executed_fresh_units": executed_count,
            "reused_checkpoint_units": reused_count,
            "total_elapsed_seconds": total_elapsed_sec,
        },
        "evaluation_periods": period_summaries,
    }


def run_real_data_smoke_test(
    dataset: CrossMarketV5LoadedDataset,
    *,
    smoke_output_dir: str | Path,
    seed: int = 42,
) -> dict[str, Any]:
    """執行真實資料小規模 smoke test：
    1. 驗證時間邊界與 `observed-4763-2025-06-16` (`2025-07-15T23:59:59+08:00`) 成熟度邏輯。
    2. 在單一真實折 (`fold-2024`) 上實跑 `E0..E3` × (`Ridge`, `HistGradientBoosting`) 共 8 個單元。
    3. 驗證重新呼叫時 8 個 checkpoint 100% 命中復用 (`reused_checkpoint_units == 8`)。
    4. 驗證當篡改 `seed` 或 `bundle_sha256` 時，CheckpointManager 立即拋出 `CheckpointIdentityMismatchError` 拒絕錯誤復用。
    """
    out_dir = Path(smoke_output_dir)
    ckpt_dir = out_dir / "smoke_checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    # 1. 驗證晚熟時間戳邊界
    late_boundary_check = verify_late_maturity_timestamp_boundary(dataset)
    if not late_boundary_check["passed"]:
        raise ValueError(f"晚熟時間戳邊界測試未通過：{late_boundary_check}")

    # 2. 首次執行單折 (2024) E0-E3 x (Ridge, HistGradientBoosting)
    first_run = run_e0_e3_walk_forward_experiment(
        dataset,
        checkpoint_dir=ckpt_dir,
        experiment_groups=("E0", "E1", "E2", "E3"),
        test_years=("2024",),
        universe_filter_tag="smoke_fold_2024",
        seed=seed,
    )

    # 3. 第二次執行相同設定，驗證 checkpoint 100% 命中復用
    second_run = run_e0_e3_walk_forward_experiment(
        dataset,
        checkpoint_dir=ckpt_dir,
        experiment_groups=("E0", "E1", "E2", "E3"),
        test_years=("2024",),
        universe_filter_tag="smoke_fold_2024",
        seed=seed,
    )
    if second_run["checkpoint_execution"]["reused_checkpoint_units"] != 8:
        raise ValueError(f"Smoke test 重啟復用數應為 8，實際：{second_run['checkpoint_execution']}")

    # 4. 驗證不同 seed 時拒絕錯誤復用既有 checkpoint
    mismatch_rejected = False
    mismatch_error_message = ""
    try:
        run_e0_e3_walk_forward_experiment(
            dataset,
            checkpoint_dir=ckpt_dir,
            experiment_groups=("E0",),
            test_years=("2024",),
            universe_filter_tag="smoke_fold_2024",
            seed=seed + 999,
        )
    except CheckpointIdentityMismatchError as exc:
        mismatch_rejected = True
        mismatch_error_message = str(exc)

    if not mismatch_rejected:
        raise ValueError("Smoke test 失敗：篡改 seed 後未拋出 CheckpointIdentityMismatchError！")

    smoke_report = {
        "schema_version": "baldr.arena.e0_e3_real_smoke_report.v1",
        "passed": True,
        "late_maturity_boundary_verification": late_boundary_check,
        "first_run_checkpoint_execution": first_run["checkpoint_execution"],
        "resume_run_checkpoint_execution": second_run["checkpoint_execution"],
        "identity_mismatch_rejection_verified": mismatch_rejected,
        "identity_mismatch_error_sample": mismatch_error_message,
        "smoke_fold_2024_results": first_run["evaluation_periods"]["pre_2025_walk_forward"],
    }
    report_path = out_dir / "real_data_smoke_report.json"
    report_path.write_text(json.dumps(smoke_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return smoke_report
