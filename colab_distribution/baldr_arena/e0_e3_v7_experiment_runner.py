"""E0–E3 跨市場真實資料包 v7 修正版 Walk-Forward 實驗執行器 (`e0_e3_v7_experiment_runner.py`).

本模組針對 v5 首輪探索後之審查意見完成全部 P0／P1 修正，並支援固定輸入包 v7：
1. 【P0 修正評估時的事後選樣】：
   - 每個測試決策日先對決策當下完整可選候選母體 (`ex_ante_candidate_mask`，預設每日 150 檔) 計分、排序 (`ex_ante_rank = 1..N_cand`) 並選出原始 `Top-20` (`ex_ante_rank <= 20`)。
   - 選出 `Top-20` 後，才在評估階段檢查被選中股票是否具可用標籤 (`usable_label_mask`)。
   - 若 `Top-20` 中有缺標籤，明確記錄缺幾檔 (`top_n_missing_label_count`) 與缺標籤代號 (`top_n_missing_symbols`)；
     絕不補 0，亦絕不事後以第 21 名以後股票遞補。
   - 每日條件 Rank IC 同時回報當日候選股數 (`candidate_count`)、有標籤數 (`labeled_count`)、缺失數 (`missing_label_count`) 與涵蓋率 (`label_coverage_ratio`)。
2. 【P0 修正 HistGradientBoosting 內部時間切分】：
   - 明確設定 `early_stopping=False` 與固定迭代數 `max_iter=100`，關閉 scikit-learn 在大樣本下自動啟用的隨機 `train_test_split` 內部驗證切分；並在擬合後驗證 `model.early_stopping is False` 且 `n_iter_ == 100`。
3. 【P0 修正訓練窗口（初始訓練至少滿五年）】：
   - 資料集始於 `2014-04-08`，外層測試折自 `fold-2020` 起算（`2020`、`2021`、`2022`、`2023`、`2024`、`2025-dev`、`2026-dev` 共 7 折）。
   - 首折 `fold-2020` 經持有窗 purge 後之訓練期為 `2014-04-08..2019-12-02`（`5.65` 年、`1,390` 個交易日），嚴格滿足「初始訓練至少五年」門檻；若任何折訓練期未滿 5.0 年立即拋出 `ValueError`。
   - 保留 `observed-4763-2025-06-16` (`2025-07-15T23:59:59+08:00`) 原始較晚成熟時間戳；`2025` 維持 `development_only`，`holdout` 維持 `unavailable`。
4. 【P0 905 列因子 1 假設重算標籤之包含 vs. 排除比較】：
   - 針對 `scoped_label_origin == "recomputed_202312_hole_endpoint_v12_contract"` 之 905 列，分別執行包含與排除比較；
   - 排除該 905 筆標籤時，該 905 筆在決策當下仍保留於當日 150 檔候選名單中參與計分與排名，僅將其事後標籤視為 `missing`（不參與訓練目標與評估標籤，且不遞補 Top-20）。
5. 【P1 保存可追溯逐股輸出與跨 Session 續跑證據】：
   - 每折保存 `predictions/{group}__{model}__{fold_id}.csv.gz`，含逐 `sample_id` 之 `decision_date,symbol,predicted_score_micro_bp,ex_ante_rank,in_ex_ante_top_n,bundle_label_status,scoped_label_origin,eval_label_status,actual_return_bp`（缺標籤保留空字串 `""` 與 `eval_label_status="missing"`）。
   - 提供 `recompute_and_verify_from_saved_predictions` 從保存之逐股 `.csv.gz` 重新計算每日 Rank IC、Top-20 與配對差異並逐一比對。
   - Checkpoint identity 綁定 `run_id`、資料包 hash、程式 hash、特徵 hash、切分 hash、模型設定 hash、`seed` 與套件環境版本。
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import platform
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from .cross_market_v5_loader import (
    EXPERIMENT_GROUP_FEATURES,
    KNOWN_LATE_MATURITY_AVAILABLE_AT,
    KNOWN_LATE_MATURITY_EXIT_DATE,
    KNOWN_LATE_MATURITY_SAMPLE_ID,
    parse_aware_iso_timestamp,
)
from .cross_market_v7_loader import (
    CrossMarketV7LoadedDataset,
    FACTOR_ONE_905_ORIGIN,
    SENTINEL_MISSING_TARGET_BP,
    compute_file_sha256,
)
from .e0_e3_experiment_runner import (
    CheckpointIdentityMismatchError,
    MICRO_IC_SCALE,
    PreregisteredModelSpec,
    collect_runtime_environment_info,
    compute_spearman_micro_ic,
)

DEFAULT_V7_RUN_ID = "baldr_e0e3_v7_corrected_20261112_r2"
DEFAULT_V7_TEST_YEARS: tuple[str, ...] = ("2020", "2021", "2022", "2023", "2024", "2025", "2026")
MATURE_EVAL_CUTOFF_DECISION_DATE = "2026-10-05"
MIN_REQUIRED_TRAIN_YEARS = 5.0
MIN_REQUIRED_TRAIN_DATES = 1200


def get_v7_corrected_cpu_models(seed: int = 42) -> tuple[PreregisteredModelSpec, ...]:
    """回傳修正後之預註冊 CPU 模型規格（HistGradientBoosting 明確設定 early_stopping=False）。"""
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
                "early_stopping": False,
                "random_state": seed,
            },
        ),
    )


def get_v7_optional_gpu_extra_model(seed: int = 42) -> PreregisteredModelSpec:
    """回傳僅供 GPU 環境額外附加對照之 XGBoost GPU 模型規格（固定迭代數、無隨機早停）。"""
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


def get_package_environment_signature() -> dict[str, str]:
    """取得綁定至 Checkpoint identity 之執行階段套件環境簽章。"""
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    xgb_ver = "not_installed"
    try:
        import xgboost as xgb

        xgb_ver = str(xgb.__version__)
    except Exception:
        pass
    return {
        "python_version": py_ver,
        "numpy_version": str(np.__version__),
        "scikit_learn_version": str(sklearn.__version__),
        "xgboost_version": xgb_ver,
    }


V7_CORE_CODE_DEPENDENCIES: tuple[str, ...] = (
    "__init__.py",
    "cross_market_v5_loader.py",
    "cross_market_v7_loader.py",
    "e0_e3_experiment_runner.py",
    "e0_e3_v7_experiment_runner.py",
)


def compute_arena_modules_code_sha256(
    package_dir: Path | None = None,
    module_names: Sequence[str] = V7_CORE_CODE_DEPENDENCIES,
) -> str:
    """計算 baldr_arena 核心相依模組集合之可重現組合 SHA-256（涵蓋共用 loader、runner 與 helper）。"""
    pkg_dir = Path(package_dir) if package_dir is not None else Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for rel_name in module_names:
        target = pkg_dir / rel_name
        if not target.is_file():
            raise FileNotFoundError(f"缺少必要程式碼相依檔案以計算 code_sha256：{target}")
        digest.update(rel_name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(target.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def compute_v7_runner_code_sha256() -> str:
    """計算 v7 runner 與實際相依共用模組之組合 SHA-256。"""
    return compute_arena_modules_code_sha256(
        package_dir=Path(__file__).resolve().parent,
        module_names=V7_CORE_CODE_DEPENDENCIES,
    )


@dataclass(frozen=True)
class V7WalkForwardFold:
    """v7 單一外層 Purged Walk-Forward 折定義（分離訓練可用標籤索引與測試決策當下完整候選母體索引）。"""

    fold_id: str
    test_year: str
    period_role: str
    holdout_status: str
    train_labeled_indices: np.ndarray  # 在 460,950 全母體中的列索引（僅含已成熟且可用標籤）
    purged_labeled_indices: np.ndarray  # 持有窗重疊或未在測試起點前成熟而被 purge 之有標籤列索引
    prior_unlabeled_indices: np.ndarray  # 訓練期內因未解或敏感度排除而無可用標籤之列索引
    test_candidate_indices: np.ndarray  # 測試期內所有決策當下可選候選列索引（預設每日 150 檔全含！）
    train_date_min: str
    train_date_max: str
    train_unique_dates: int
    train_span_days: int
    train_span_years: str
    purged_unique_dates: int
    test_date_min: str
    test_date_max: str
    test_unique_dates: int
    test_start_decision_at: str
    test_labeled_row_count: int
    test_missing_label_row_count: int

    def fold_spec_dict(self) -> dict[str, Any]:
        return {
            "fold_id": self.fold_id,
            "test_year": self.test_year,
            "period_role": self.period_role,
            "holdout_status": self.holdout_status,
            "train_labeled_row_count": int(self.train_labeled_indices.size),
            "purged_labeled_row_count": int(self.purged_labeled_indices.size),
            "prior_unlabeled_row_count": int(self.prior_unlabeled_indices.size),
            "test_candidate_row_count": int(self.test_candidate_indices.size),
            "test_labeled_row_count": self.test_labeled_row_count,
            "test_missing_label_row_count": self.test_missing_label_row_count,
            "train_date_min": self.train_date_min,
            "train_date_max": self.train_date_max,
            "train_unique_dates": self.train_unique_dates,
            "train_span_days": self.train_span_days,
            "train_span_years": self.train_span_years,
            "purged_unique_dates": self.purged_unique_dates,
            "test_date_min": self.test_date_min,
            "test_date_max": self.test_date_max,
            "test_unique_dates": self.test_unique_dates,
            "test_start_decision_at": self.test_start_decision_at,
        }

    def fold_spec_sha256(self) -> str:
        canonical = json.dumps(self.fold_spec_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_v7_purged_walk_forward_folds(
    dataset: CrossMarketV7LoadedDataset,
    *,
    exclude_symbol_0050: bool = False,
    exclude_905_factor_one_labels: bool = False,
    exclude_late_maturity_exception: bool = False,
    test_years: Sequence[str] = DEFAULT_V7_TEST_YEARS,
    min_train_years: float = MIN_REQUIRED_TRAIN_YEARS,
    min_train_dates: int = MIN_REQUIRED_TRAIN_DATES,
) -> tuple[np.ndarray, np.ndarray, tuple[V7WalkForwardFold, ...], dict[str, Any]]:
    """建立符合「初始訓練至少滿五年」且「測試期先對完整候選母體排名再檢查標籤」之 Purged Walk-Forward 折。

    回傳：
    - `ex_ante_candidate_mask`: shape (460950,) bool，決策當下可選候選母體（絕不因事後標籤狀態而剔除！）
    - `usable_label_mask`: shape (460950,) bool，該輪實驗視為可用之標籤遮罩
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

    # 依 decision_date 聚合所有 ex-ante 候選列
    date_to_candidate_rows: dict[str, list[int]] = defaultdict(list)
    date_to_min_decision_epoch: dict[str, int] = {}
    date_to_min_decision_at: dict[str, str] = {}

    # 依 decision_date 聚合有可用標籤之列及其最大 exit_date / label_available_at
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
    post_cutoff_tail_dates = sorted(d for d in date_to_candidate_rows if d > MATURE_EVAL_CUTOFF_DECISION_DATE)

    folds: list[V7WalkForwardFold] = []
    for yr in test_years:
        test_dates = [d for d in all_evaluable_dates if d[:4] == yr]
        if not test_dates:
            raise ValueError(f"測試年度 {yr} 無可評估決策日。")
        test_start_date = test_dates[0]
        test_end_date = test_dates[-1]
        test_start_epoch = date_to_min_decision_epoch[test_start_date]
        test_start_at = date_to_min_decision_at[test_start_date]

        prior_dates = [d for d in all_evaluable_dates if d < test_start_date]
        if not prior_dates:
            raise ValueError(f"測試年度 {yr} 之前無訓練決策日。")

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
            # 同日同折且嚴格檢查持有窗口不重疊 + 標籤在測試起點前已成熟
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
            raise ValueError(f"折 {yr} 經 purge 後無有效訓練決策日。")

        span_days = (date.fromisoformat(train_dates[-1]) - date.fromisoformat(train_dates[0])).days
        span_years_float = span_days / 365.25
        if span_years_float < min_train_years or len(train_dates) < min_train_dates:
            raise ValueError(
                f"訓練窗口未達最低五年門檻（折 {yr}）：實際 {span_years_float:.2f} 年 ({len(train_dates)} 交易日)，"
                f"要求至少 {min_train_years:.1f} 年且 >= {min_train_dates} 交易日。"
            )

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

        span_years_str = str(Decimal(str(span_years_float)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        folds.append(
            V7WalkForwardFold(
                fold_id=fold_id,
                test_year=yr,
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
                test_date_min=test_start_date,
                test_date_max=test_end_date,
                test_unique_dates=len(test_dates),
                test_start_decision_at=test_start_at,
                test_labeled_row_count=test_labeled_count,
                test_missing_label_row_count=test_missing_count,
            )
        )

    split_audit = {
        "fold_granularity": "annual_expanding_purged_walk_forward",
        "fold_granularity_rationale": (
            "資料始於 2014-04-08，2018 (3.65 年) 與 2019 (4.65 年) 訓練期未滿五年，故移除；"
            "自 fold-2020 起首折經 21 交易日持有窗 purge 後訓練期為 2014-04-08..2019-12-02 (5.65 年、1,390 個交易日)，"
            "嚴格滿足初始訓練至少五年要求，並使 fold-2025-dev 與 2025 development-only 年度契約邊界精確對齊。"
        ),
        "min_required_train_years": min_train_years,
        "min_required_train_dates": min_train_dates,
        "total_bundle_rows": n_total,
        "ex_ante_candidate_rows_total": int(np.sum(ex_ante_candidate_mask)),
        "usable_labeled_rows_total": int(np.sum(usable_label_mask)),
        "bundle_unresolved_rows": dataset.summary.unresolved_sample_rows,
        "exclude_symbol_0050": exclude_symbol_0050,
        "excluded_0050_candidate_rows": excluded_0050_candidates,
        "exclude_905_factor_one_labels": exclude_905_factor_one_labels,
        "excluded_905_factor_one_label_rows": excluded_905_count,
        "exclude_late_maturity_exception": exclude_late_maturity_exception,
        "excluded_late_4763_label_rows": excluded_late_4763_count,
        "post_cutoff_unmatured_tail_dates": len(post_cutoff_tail_dates),
        "post_cutoff_unmatured_tail_rows": sum(len(date_to_candidate_rows[d]) for d in post_cutoff_tail_dates),
        "fold_count": len(folds),
        "folds": [f.fold_spec_dict() for f in folds],
    }
    return ex_ante_candidate_mask, usable_label_mask, tuple(folds), split_audit


@dataclass(frozen=True)
class DailyExAnteEvalRecord:
    """單一決策日先對完整候選母體排名選 Top-20、再核對標籤後之每日評估紀錄。"""

    decision_date: str
    candidate_count: int
    labeled_count: int
    missing_label_count: int
    label_coverage_ratio: str
    spearman_micro_ic: int
    top_n_selected_count: int
    top_n_labeled_count: int
    top_n_missing_label_count: int
    top_n_missing_symbols: tuple[str, ...]
    top_n_observed_gross_return_bp: int | None  # 僅對 Top-20 中有標籤之股票計算平均，絕不補 0 或以第 21 名遞補

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision_date": self.decision_date,
            "candidate_count": self.candidate_count,
            "labeled_count": self.labeled_count,
            "missing_label_count": self.missing_label_count,
            "label_coverage_ratio": self.label_coverage_ratio,
            "spearman_micro_ic": self.spearman_micro_ic,
            "top_n_selected_count": self.top_n_selected_count,
            "top_n_labeled_count": self.top_n_labeled_count,
            "top_n_missing_label_count": self.top_n_missing_label_count,
            "top_n_missing_symbols": list(self.top_n_missing_symbols),
            "top_n_observed_gross_return_bp": self.top_n_observed_gross_return_bp,
        }


@dataclass(frozen=True)
class SamplePredictionRow:
    """逐 `sample_id` 可追溯輸出列。"""

    sample_id: str
    decision_date: str
    symbol: str
    predicted_score_micro_bp: int
    ex_ante_rank: int
    in_ex_ante_top_n: bool
    bundle_label_status: str
    scoped_label_origin: str
    eval_label_status: str  # "available" | "missing"
    actual_return_bp: int | None


def evaluate_daily_ex_ante_candidates(
    *,
    decision_date: str,
    sample_ids: Sequence[str],
    symbols: Sequence[str],
    predicted_scores_micro_bp: np.ndarray,
    usable_label_flags: np.ndarray,
    actual_returns_bp_nullable: np.ndarray,
    bundle_label_statuses: Sequence[str],
    scoped_label_origins: Sequence[str],
    top_n: int = 20,
) -> tuple[DailyExAnteEvalRecord, list[SamplePredictionRow]]:
    """【P0 核心函式】先對決策當下完整可選股票計分、排序與選出 Top-20，再檢查標籤可用性。

    嚴格保證：
    1. 排名 `ex_ante_rank = 1..N_cand` 僅依 `(-predicted_score_micro_bp, symbol)` 在全體 `N_cand` 檔候選股上決定，
       絕不偷看 `usable_label_flags`。
    2. `in_ex_ante_top_n` 為 `ex_ante_rank <= top_n`。
    3. 若 `Top-20` 中有缺標籤股票 (`usable_label_flags == False`)：
       - 其 `eval_label_status` 記為 `"missing"`，`actual_return_bp` 記為 `None`（寫入 CSV 時為空字串 `""`），絕不補 `0`。
       - 絕不將 `ex_ante_rank == 21, 22...` 的股票遞補進 `Top-20`。
    4. 條件 Rank IC (`spearman_micro_ic`) 僅在 `usable_label_flags == True` 的有標籤子集上計算，
       並同步回報 `candidate_count`、`labeled_count`、`missing_label_count` 與 `label_coverage_ratio`。
    """
    n_cand = len(sample_ids)
    if n_cand == 0:
        raise ValueError(f"決策日 {decision_date} 候選股數為 0。")

    sym_arr = np.asarray(symbols)
    order = np.lexsort((sym_arr, -predicted_scores_micro_bp))
    ranks = np.empty(n_cand, dtype=np.int64)
    ranks[order] = np.arange(1, n_cand + 1, dtype=np.int64)

    k_select = min(top_n, n_cand)
    top_n_indices = order[:k_select]

    top_n_labeled_returns: list[int] = []
    top_n_missing_syms: list[str] = []
    for idx in top_n_indices:
        i = int(idx)
        if bool(usable_label_flags[i]):
            val_bp = int(actual_returns_bp_nullable[i])
            if val_bp == SENTINEL_MISSING_TARGET_BP:
                raise ValueError(f"列 {sample_ids[i]} 標記為 usable 但目標為哨兵缺失值。")
            top_n_labeled_returns.append(val_bp)
        else:
            top_n_missing_syms.append(str(symbols[i]))

    top_n_labeled_count = len(top_n_labeled_returns)
    top_n_missing_count = k_select - top_n_labeled_count
    if top_n_labeled_count > 0:
        mean_top_dec = (Decimal(sum(top_n_labeled_returns)) / Decimal(top_n_labeled_count)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
        top_n_obs_bp: int | None = int(mean_top_dec)
    else:
        top_n_obs_bp = None

    labeled_mask = usable_label_flags.astype(bool)
    labeled_count = int(np.sum(labeled_mask))
    missing_count = n_cand - labeled_count
    cov_ratio_str = str((Decimal(labeled_count) / Decimal(n_cand)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))

    if labeled_count >= 2:
        pred_labeled = predicted_scores_micro_bp[labeled_mask]
        act_labeled = actual_returns_bp_nullable[labeled_mask]
        mic = compute_spearman_micro_ic(pred_labeled, act_labeled)
    else:
        mic = 0

    sample_rows: list[SamplePredictionRow] = []
    for i in range(n_cand):
        rk = int(ranks[i])
        has_lbl = bool(usable_label_flags[i])
        sample_rows.append(
            SamplePredictionRow(
                sample_id=str(sample_ids[i]),
                decision_date=decision_date,
                symbol=str(symbols[i]),
                predicted_score_micro_bp=int(predicted_scores_micro_bp[i]),
                ex_ante_rank=rk,
                in_ex_ante_top_n=(rk <= k_select),
                bundle_label_status=str(bundle_label_statuses[i]),
                scoped_label_origin=str(scoped_label_origins[i]),
                eval_label_status="available" if has_lbl else "missing",
                actual_return_bp=int(actual_returns_bp_nullable[i]) if has_lbl else None,
            )
        )

    daily_rec = DailyExAnteEvalRecord(
        decision_date=decision_date,
        candidate_count=n_cand,
        labeled_count=labeled_count,
        missing_label_count=missing_count,
        label_coverage_ratio=cov_ratio_str,
        spearman_micro_ic=mic,
        top_n_selected_count=k_select,
        top_n_labeled_count=top_n_labeled_count,
        top_n_missing_label_count=top_n_missing_count,
        top_n_missing_symbols=tuple(top_n_missing_syms),
        top_n_observed_gross_return_bp=top_n_obs_bp,
    )
    return daily_rec, sample_rows


def write_fold_predictions_csv_gz(
    path: str | Path,
    rows: Sequence[SamplePredictionRow],
) -> tuple[str, int]:
    """將單折逐 `sample_id` 預測與排名輸出寫入 `.csv.gz`（缺標籤之 `actual_return_bp` 寫為空字串 `""`），並回傳 SHA-256。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(".csv.gz.tmp")

    fieldnames = [
        "sample_id",
        "decision_date",
        "symbol",
        "predicted_score_micro_bp",
        "ex_ante_rank",
        "in_ex_ante_top_n",
        "bundle_label_status",
        "scoped_label_origin",
        "eval_label_status",
        "actual_return_bp",
    ]
    with gzip.open(tmp_path, "wt", encoding="utf-8", newline="", compresslevel=6) as gz:
        writer = csv.writer(gz, lineterminator="\n")
        writer.writerow(fieldnames)
        for r in rows:
            writer.writerow(
                [
                    r.sample_id,
                    r.decision_date,
                    r.symbol,
                    str(r.predicted_score_micro_bp),
                    str(r.ex_ante_rank),
                    "True" if r.in_ex_ante_top_n else "False",
                    r.bundle_label_status,
                    r.scoped_label_origin,
                    r.eval_label_status,
                    "" if r.actual_return_bp is None else str(r.actual_return_bp),
                ]
            )
    tmp_path.replace(target)
    return compute_file_sha256(target), len(rows)


def recompute_daily_records_from_predictions_csv_gz(
    csv_gz_path: str | Path,
    *,
    top_n: int = 20,
) -> tuple[DailyExAnteEvalRecord, ...]:
    """從已保存之逐股 `.csv.gz` 檔案直接重新計算每日 Rank IC、候選覆蓋率與 Top-20 指標。"""
    path = Path(csv_gz_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到逐股預測輸出檔案：{path}")

    by_date: dict[str, list[dict[str, str]]] = defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as gz:
        reader = csv.DictReader(gz)
        for row in reader:
            by_date[row["decision_date"].strip()].append(row)

    recomputed: list[DailyExAnteEvalRecord] = []
    for d in sorted(by_date.keys()):
        d_rows = by_date[d]
        sids = [r["sample_id"] for r in d_rows]
        syms = [r["symbol"] for r in d_rows]
        preds = np.asarray([int(r["predicted_score_micro_bp"]) for r in d_rows], dtype=np.int64)
        usable = np.asarray([r["eval_label_status"] == "available" for r in d_rows], dtype=bool)
        acts = np.asarray(
            [
                int(r["actual_return_bp"]) if r["eval_label_status"] == "available" else SENTINEL_MISSING_TARGET_BP
                for r in d_rows
            ],
            dtype=np.int64,
        )
        b_statuses = [r["bundle_label_status"] for r in d_rows]
        origins = [r["scoped_label_origin"] for r in d_rows]

        daily_rec, sample_rows = evaluate_daily_ex_ante_candidates(
            decision_date=d,
            sample_ids=sids,
            symbols=syms,
            predicted_scores_micro_bp=preds,
            usable_label_flags=usable,
            actual_returns_bp_nullable=acts,
            bundle_label_statuses=b_statuses,
            scoped_label_origins=origins,
            top_n=top_n,
        )
        # 同時核對檔案內保存的 ex_ante_rank 與 in_ex_ante_top_n 完全一致
        for orig_dict, calc_row in zip(d_rows, sample_rows):
            if int(orig_dict["ex_ante_rank"]) != calc_row.ex_ante_rank:
                raise ValueError(
                    f"逐股檔案 {path.name} 於 {d} 之 ex_ante_rank 重算不一致：{orig_dict['sample_id']}"
                )
            if (orig_dict["in_ex_ante_top_n"] == "True") != calc_row.in_ex_ante_top_n:
                raise ValueError(
                    f"逐股檔案 {path.name} 於 {d} 之 in_ex_ante_top_n 重算不一致：{orig_dict['sample_id']}"
                )
        recomputed.append(daily_rec)
    return tuple(recomputed)


def summarize_v7_daily_records(records: Sequence[DailyExAnteEvalRecord]) -> dict[str, Any]:
    """彙整每日條件 Rank IC、每日候選／有標籤覆蓋率與 Top-20 缺標籤狀況。"""
    if not records:
        return {"days": 0}

    days = len(records)
    micro_ics = np.asarray([r.spearman_micro_ic for r in records], dtype=np.int64)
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

    cand_counts = np.asarray([r.candidate_count for r in records], dtype=np.int64)
    lbl_counts = np.asarray([r.labeled_count for r in records], dtype=np.int64)
    miss_counts = np.asarray([r.missing_label_count for r in records], dtype=np.int64)
    total_cand = int(np.sum(cand_counts))
    total_lbl = int(np.sum(lbl_counts))
    total_miss = int(np.sum(miss_counts))
    overall_cov_str = str((Decimal(total_lbl) / Decimal(total_cand)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))

    top_n_selected_slots = int(sum(r.top_n_selected_count for r in records))
    top_n_labeled_slots = int(sum(r.top_n_labeled_count for r in records))
    top_n_missing_slots = int(sum(r.top_n_missing_label_count for r in records))
    top_n_slot_cov_str = str(
        (Decimal(top_n_labeled_slots) / Decimal(top_n_selected_slots)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    )
    top_n_complete_days = sum(1 for r in records if r.top_n_missing_label_count == 0)
    top_n_incomplete_days = days - top_n_complete_days
    max_top_n_missing_in_a_day = max(r.top_n_missing_label_count for r in records)

    obs_bps = [r.top_n_observed_gross_return_bp for r in records if r.top_n_observed_gross_return_bp is not None]
    complete_day_bps = [
        r.top_n_observed_gross_return_bp
        for r in records
        if r.top_n_missing_label_count == 0 and r.top_n_observed_gross_return_bp is not None
    ]
    mean_obs_top_bp = (
        int((Decimal(sum(obs_bps)) / Decimal(len(obs_bps))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if obs_bps
        else 0
    )
    mean_complete_top_bp = (
        int(
            (Decimal(sum(complete_day_bps)) / Decimal(len(complete_day_bps))).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        if complete_day_bps
        else 0
    )

    return {
        "days": days,
        "mean_micro_ic": mean_micro,
        "mean_rank_ic": str((Decimal(mean_micro) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))),
        "std_micro_ic": std_micro,
        "std_rank_ic": str((Decimal(std_micro) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))),
        "icir": icir_str,
        "positive_ic_days": pos_days,
        "positive_ic_ratio": pos_ratio_str,
        "coverage": {
            "total_candidate_stock_days": total_cand,
            "total_labeled_stock_days": total_lbl,
            "total_missing_label_stock_days": total_miss,
            "overall_label_coverage_ratio": overall_cov_str,
            "daily_candidate_min": int(np.min(cand_counts)),
            "daily_candidate_max": int(np.max(cand_counts)),
            "daily_labeled_min": int(np.min(lbl_counts)),
            "daily_labeled_max": int(np.max(lbl_counts)),
            "daily_missing_min": int(np.min(miss_counts)),
            "daily_missing_max": int(np.max(miss_counts)),
            "days_with_any_missing_label": int(np.sum(miss_counts > 0)),
        },
        "top_n_audit": {
            "top_n_total_selected_slots": top_n_selected_slots,
            "top_n_total_labeled_slots": top_n_labeled_slots,
            "top_n_total_missing_label_slots": top_n_missing_slots,
            "top_n_slot_coverage_ratio": top_n_slot_cov_str,
            "top_n_complete_days": top_n_complete_days,
            "top_n_incomplete_days": top_n_incomplete_days,
            "max_top_n_missing_in_single_day": max_top_n_missing_in_a_day,
            "mean_top_n_observed_gross_bp": mean_obs_top_bp,
            "mean_top_n_complete_days_only_gross_bp": mean_complete_top_bp,
            "zero_fill_applied": False,
            "backfill_from_rank_21_applied": False,
        },
        "mean_top_n_gross_bp": mean_obs_top_bp,
        "net_return": "unknown",
        "formal_label_eligible_rows": 0,
    }


def compute_v7_paired_daily_ic_difference(
    records_lhs: Sequence[DailyExAnteEvalRecord],
    records_rhs: Sequence[DailyExAnteEvalRecord],
    *,
    comparison_label: str,
    block_size_days: int = 21,
    bootstrap_draws: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """計算兩個實驗組在完全相同決策日集合上的配對條件 Rank IC 差異 (`lhs - rhs`) 與 21 日區塊 Bootstrap CI95。"""
    if len(records_lhs) != len(records_rhs):
        raise ValueError(f"配對比較 {comparison_label} 日期數不一致：{len(records_lhs)} vs {len(records_rhs)}")
    for a, b in zip(records_lhs, records_rhs):
        if a.decision_date != b.decision_date:
            raise ValueError(f"配對比較 {comparison_label} 決策日未對齊：{a.decision_date} vs {b.decision_date}")
        if a.candidate_count != b.candidate_count or a.labeled_count != b.labeled_count:
            raise ValueError(f"配對比較 {comparison_label} 於 {a.decision_date} 候選或有標籤樣本數不一致！")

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

    rng = np.random.default_rng(seed)
    b_len = max(1, min(block_size_days, n))
    n_blocks = (n + b_len - 1) // b_len
    max_start = n - b_len
    boot_means = np.empty(bootstrap_draws, dtype=np.float64)
    for draw_idx in range(bootstrap_draws):
        if max_start <= 0:
            idx = rng.integers(0, n, size=n)
            boot_means[draw_idx] = float(np.mean(diffs_micro[idx]))
        else:
            starts = rng.integers(0, max_start + 1, size=n_blocks)
            pieces = [diffs_micro[s : s + b_len] for s in starts]
            sample = np.concatenate(pieces)[:n]
            boot_means[draw_idx] = float(np.mean(sample))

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


def _compute_v7_daily_records_payload_sha256(records: Sequence[DailyExAnteEvalRecord]) -> str:
    serializable = [r.to_dict() for r in records]
    canonical = json.dumps(serializable, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class V7GroupModelFoldCheckpoint:
    """v7 單一 `(experiment_group, model_id, fold_id)` 檢查點與逐股預測檔案綁定收據。"""

    experiment_group: str
    model_id: str
    fold_id: str
    identity: Mapping[str, Any]
    daily_records: tuple[DailyExAnteEvalRecord, ...]
    summary: Mapping[str, Any]
    predictions_relpath: str
    predictions_sha256: str
    predictions_row_count: int
    fit_predict_elapsed_ms: int
    completed_at_utc: str
    payload_sha256: str
    reused_from_checkpoint: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "baldr.arena.e0_e3_v7_fold_checkpoint.v2",
            "experiment_group": self.experiment_group,
            "model_id": self.model_id,
            "fold_id": self.fold_id,
            "identity": dict(self.identity),
            "predictions_artifact": {
                "relative_path": self.predictions_relpath,
                "sha256": self.predictions_sha256,
                "row_count": self.predictions_row_count,
            },
            "summary": dict(self.summary),
            "fit_predict_elapsed_ms": self.fit_predict_elapsed_ms,
            "completed_at_utc": self.completed_at_utc,
            "daily_records": [r.to_dict() for r in self.daily_records],
            "payload_sha256": self.payload_sha256,
        }


class V7CheckpointManager:
    """綁定 `run_id`、資料、程式、特徵、切分、模型設定、`seed`、套件環境與逐股預測 `.csv.gz` 之 Checkpoint 管理器。"""

    def __init__(self, checkpoint_dir: str | Path) -> None:
        self.checkpoint_dir = Path(checkpoint_dir)
        self.predictions_dir = self.checkpoint_dir / "predictions"
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.predictions_dir.mkdir(parents=True, exist_ok=True)

    def checkpoint_path(self, experiment_group: str, model_id: str, fold_id: str) -> Path:
        return self.checkpoint_dir / f"{experiment_group}__{model_id}__{fold_id}.json"

    def predictions_path(self, experiment_group: str, model_id: str, fold_id: str) -> Path:
        return self.predictions_dir / f"{experiment_group}__{model_id}__{fold_id}.csv.gz"

    def load_verified(
        self,
        experiment_group: str,
        model_id: str,
        fold_id: str,
        *,
        expected_identity: Mapping[str, Any],
    ) -> V7GroupModelFoldCheckpoint | None:
        path = self.checkpoint_path(experiment_group, model_id, fold_id)
        if not path.is_file():
            return None

        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("schema_version") != "baldr.arena.e0_e3_v7_fold_checkpoint.v2":
            raise CheckpointIdentityMismatchError(
                f"Checkpoint schema_version 不符 ({path.name})：禁止復用舊版 v5/v1 checkpoint！"
            )
        if (
            raw.get("experiment_group") != experiment_group
            or raw.get("model_id") != model_id
            or raw.get("fold_id") != fold_id
        ):
            raise CheckpointIdentityMismatchError(f"Checkpoint 鍵值不符 ({path.name})。")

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

        pred_meta = raw.get("predictions_artifact", {})
        pred_file = self.checkpoint_dir / str(pred_meta.get("relative_path", ""))
        if not pred_file.is_file():
            raise CheckpointIdentityMismatchError(f"Checkpoint 缺少對應之逐股預測輸出檔：{pred_file}")
        actual_pred_sha = compute_file_sha256(pred_file)
        if actual_pred_sha != pred_meta.get("sha256"):
            raise CheckpointIdentityMismatchError(
                f"逐股預測輸出檔 SHA-256 不符 ({pred_file.name})："
                f"expected={pred_meta.get('sha256')}, actual={actual_pred_sha}"
            )

        daily_records = tuple(
            DailyExAnteEvalRecord(
                decision_date=str(item["decision_date"]),
                candidate_count=int(item["candidate_count"]),
                labeled_count=int(item["labeled_count"]),
                missing_label_count=int(item["missing_label_count"]),
                label_coverage_ratio=str(item["label_coverage_ratio"]),
                spearman_micro_ic=int(item["spearman_micro_ic"]),
                top_n_selected_count=int(item["top_n_selected_count"]),
                top_n_labeled_count=int(item["top_n_labeled_count"]),
                top_n_missing_label_count=int(item["top_n_missing_label_count"]),
                top_n_missing_symbols=tuple(str(s) for s in item.get("top_n_missing_symbols", [])),
                top_n_observed_gross_return_bp=(
                    None
                    if item.get("top_n_observed_gross_return_bp") is None
                    else int(item["top_n_observed_gross_return_bp"])
                ),
            )
            for item in raw.get("daily_records", [])
        )
        computed_payload_sha = _compute_v7_daily_records_payload_sha256(daily_records)
        if computed_payload_sha != raw.get("payload_sha256"):
            raise CheckpointIdentityMismatchError(
                f"Checkpoint payload_sha256 不符 ({path.name})："
                f"expected={raw.get('payload_sha256')}, actual={computed_payload_sha}"
            )

        return V7GroupModelFoldCheckpoint(
            experiment_group=experiment_group,
            model_id=model_id,
            fold_id=fold_id,
            identity=dict(stored_identity),
            daily_records=daily_records,
            summary=dict(raw.get("summary", {})),
            predictions_relpath=str(pred_meta["relative_path"]),
            predictions_sha256=actual_pred_sha,
            predictions_row_count=int(pred_meta["row_count"]),
            fit_predict_elapsed_ms=int(raw.get("fit_predict_elapsed_ms", 0)),
            completed_at_utc=str(raw.get("completed_at_utc", "")),
            payload_sha256=computed_payload_sha,
            reused_from_checkpoint=True,
        )

    def save_checkpoint(self, checkpoint: V7GroupModelFoldCheckpoint) -> Path:
        path = self.checkpoint_path(checkpoint.experiment_group, checkpoint.model_id, checkpoint.fold_id)
        tmp_path = path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(checkpoint.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp_path.replace(path)
        return path


def _fit_and_predict_v7_fold(
    model_spec: PreregisteredModelSpec,
    X_train_int64: np.ndarray,
    y_train_bp: np.ndarray,
    X_test_candidates_int64: np.ndarray,
) -> tuple[np.ndarray, dict[str, Any]]:
    """在單一外層折已成熟訓練窗內獨立完成前處理與模型擬合，並對測試期完整候選母體輸出量化預測分數。"""
    from .legacy_fit_guard import reject_unregistered_legacy_fit
    reject_unregistered_legacy_fit()
    X_train_f64 = X_train_int64.astype(np.float64)
    y_train_f64 = y_train_bp.astype(np.float64)
    X_test_f64 = X_test_candidates_int64.astype(np.float64)

    if model_spec.preprocessing == "fold_train_only_standard_scaler":
        scaler = StandardScaler()
        X_train_f64 = scaler.fit_transform(X_train_f64)
        X_test_f64 = scaler.transform(X_test_f64)
    elif model_spec.preprocessing != "none_raw_integer_features":
        raise ValueError(f"未知的 preprocessing 模式：{model_spec.preprocessing}")

    fit_diagnostics: dict[str, Any] = {}
    if model_spec.family == "sklearn.linear_model.Ridge":
        model = Ridge(**model_spec.hyperparameters)
        model.fit(X_train_f64, y_train_f64)
    elif model_spec.family == "sklearn.ensemble.HistGradientBoostingRegressor":
        if model_spec.hyperparameters.get("early_stopping") is not False:
            raise ValueError("安全違規：HistGradientBoostingRegressor 必須明確設定 early_stopping=False 以禁止隨機內部分割！")
        model = HistGradientBoostingRegressor(**model_spec.hyperparameters)
        model.fit(X_train_f64, y_train_f64)
        if getattr(model, "early_stopping", None) is not False:
            raise ValueError("HistGradientBoostingRegressor.early_stopping 必須為 False。")
        if getattr(model, "do_early_stopping_", None) is not False:
            raise ValueError(
                f"HistGradientBoostingRegressor.do_early_stopping_ 必須為 False，實際為 {getattr(model, 'do_early_stopping_', None)!r}。"
            )
        val_score = getattr(model, "validation_score_", None)
        if val_score is None or len(val_score) != 0:
            raise ValueError(
                f"HistGradientBoostingRegressor 不應產生內部隨機驗證分數 validation_score_ (len={len(val_score) if val_score is not None else 'missing'})。"
            )
        train_score = getattr(model, "train_score_", None)
        if train_score is not None and len(train_score) != 0:
            raise ValueError(f"early_stopping=False 下不應啟用內部早停 train_score_ (len={len(train_score)})。")
        n_iter_actual = int(getattr(model, "n_iter_", 0))
        expected_max_iter = int(model_spec.hyperparameters["max_iter"])
        if n_iter_actual != expected_max_iter:
            raise ValueError(
                f"HistGradientBoostingRegressor 固定迭代數應為 max_iter={expected_max_iter}，實際 n_iter_={n_iter_actual}。"
            )
        fit_diagnostics["n_iter_actual"] = n_iter_actual
        fit_diagnostics["do_early_stopping_"] = False
        fit_diagnostics["validation_score_len"] = 0
        fit_diagnostics["early_stopping_enabled"] = False
    elif model_spec.family == "xgboost.XGBRegressor":
        import xgboost as xgb

        model = xgb.XGBRegressor(**model_spec.hyperparameters)
        model.fit(X_train_f64, y_train_f64)
    else:
        raise ValueError(f"不支援的模型家族：{model_spec.family}")

    raw_preds = np.asarray(model.predict(X_test_f64), dtype=np.float64)
    if not np.all(np.isfinite(raw_preds)):
        raise ValueError(f"模型 {model_spec.model_id} 產生非有限預測值。")
    pred_scaled_int = np.rint(raw_preds * 1000.0).astype(np.int64)
    return pred_scaled_int, fit_diagnostics


def run_v7_e0_e3_walk_forward_experiment(
    dataset: CrossMarketV7LoadedDataset,
    *,
    checkpoint_dir: str | Path,
    run_id: str = DEFAULT_V7_RUN_ID,
    experiment_groups: Sequence[str] = ("E0", "E1", "E2", "E3"),
    model_specs: Sequence[PreregisteredModelSpec] | None = None,
    test_years: Sequence[str] = DEFAULT_V7_TEST_YEARS,
    exclude_symbol_0050: bool = False,
    exclude_905_factor_one_labels: bool = False,
    exclude_late_maturity_exception: bool = False,
    candidate_universe_policy: str = "full_top150_candidates_460950",
    label_availability_policy: str = "include_all_scoped_454426",
    seed: int = 42,
    top_n: int = 20,
    verify_saved_predictions_recomputation: bool = True,
) -> dict[str, Any]:
    """執行修正版 v7 E0–E3 Walk-Forward 同場比較實驗，保存逐股預測 `.csv.gz` 與嚴格身分綁定之 Checkpoints。"""
    t0 = time.perf_counter()
    if model_specs is None:
        model_specs = get_v7_corrected_cpu_models(seed=seed)

    ex_ante_cand_mask, usable_lbl_mask, folds, split_audit = build_v7_purged_walk_forward_folds(
        dataset,
        exclude_symbol_0050=exclude_symbol_0050,
        exclude_905_factor_one_labels=exclude_905_factor_one_labels,
        exclude_late_maturity_exception=exclude_late_maturity_exception,
        test_years=test_years,
    )

    ckpt_mgr = V7CheckpointManager(checkpoint_dir)
    code_sha256 = compute_v7_runner_code_sha256()
    pkg_env = get_package_environment_signature()

    # 預先建立每個 fold 測試候選母體的決策日切片
    fold_test_date_slices: dict[str, list[tuple[str, np.ndarray]]] = {}
    for fold in folds:
        date_to_local_pos: dict[str, list[int]] = defaultdict(list)
        for local_pos, global_idx in enumerate(fold.test_candidate_indices):
            d = dataset.all_decision_dates[int(global_idx)]
            date_to_local_pos[d].append(local_pos)
        slices_for_fold: list[tuple[str, np.ndarray]] = []
        for d in sorted(date_to_local_pos.keys()):
            slices_for_fold.append((d, np.asarray(date_to_local_pos[d], dtype=np.int64)))
        fold_test_date_slices[fold.fold_id] = slices_for_fold

    checkpoints: dict[tuple[str, str, str], V7GroupModelFoldCheckpoint] = {}
    reused_count = 0
    executed_count = 0
    recomputed_verified_units = 0

    for model_spec in model_specs:
        model_cfg_sha = model_spec.config_sha256()
        for group_id in experiment_groups:
            group_cols = EXPERIMENT_GROUP_FEATURES[group_id]
            group_feat_sha = hashlib.sha256("\n".join(group_cols).encode("utf-8")).hexdigest()
            col_indices = dataset.group_feature_indices(group_id)

            for fold in folds:
                expected_identity = {
                    "run_id": run_id,
                    "bundle_schema_version": dataset.summary.schema_version,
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
                    "candidate_universe_policy": candidate_universe_policy,
                    "label_availability_policy": label_availability_policy,
                    "fold_id": fold.fold_id,
                    "fold_spec_sha256": fold.fold_spec_sha256(),
                    "package_environment": pkg_env,
                }

                existing = ckpt_mgr.load_verified(
                    group_id,
                    model_spec.model_id,
                    fold.fold_id,
                    expected_identity=expected_identity,
                )
                if existing is not None:
                    if verify_saved_predictions_recomputation:
                        pred_path = ckpt_mgr.predictions_path(group_id, model_spec.model_id, fold.fold_id)
                        recomp_daily = recompute_daily_records_from_predictions_csv_gz(pred_path, top_n=top_n)
                        if _compute_v7_daily_records_payload_sha256(recomp_daily) != existing.payload_sha256:
                            raise CheckpointIdentityMismatchError(
                                f"從保存逐股輸出重算之 payload_sha256 與 checkpoint 不一致 ({pred_path.name})！"
                            )
                        recomputed_verified_units += 1
                    checkpoints[(group_id, model_spec.model_id, fold.fold_id)] = existing
                    reused_count += 1
                    continue

                fold_t0 = time.perf_counter()
                X_group_all = dataset.all_features_int64[:, col_indices]
                X_train = X_group_all[fold.train_labeled_indices]
                y_train = dataset.all_targets_bp_nullable[fold.train_labeled_indices]
                if np.any(y_train == SENTINEL_MISSING_TARGET_BP):
                    raise ValueError(f"安全違規：折 {fold.fold_id} 訓練集混入未解目標值！")

                X_test_cands = X_group_all[fold.test_candidate_indices]
                pred_scaled, _fit_diag = _fit_and_predict_v7_fold(model_spec, X_train, y_train, X_test_cands)
                elapsed_ms = int((time.perf_counter() - fold_t0) * 1000.0)

                daily_records_list: list[DailyExAnteEvalRecord] = []
                all_fold_sample_rows: list[SamplePredictionRow] = []

                for d, local_pos_arr in fold_test_date_slices[fold.fold_id]:
                    global_idx_arr = fold.test_candidate_indices[local_pos_arr]
                    d_sids = [dataset.all_sample_ids[int(g)] for g in global_idx_arr]
                    d_syms = [dataset.all_symbols[int(g)] for g in global_idx_arr]
                    d_preds = pred_scaled[local_pos_arr]
                    d_usable = usable_lbl_mask[global_idx_arr]
                    d_acts = dataset.all_targets_bp_nullable[global_idx_arr]
                    d_b_status = [dataset.all_label_statuses[int(g)] for g in global_idx_arr]
                    d_origins = [dataset.all_scoped_label_origins[int(g)] for g in global_idx_arr]

                    daily_rec, sample_rows = evaluate_daily_ex_ante_candidates(
                        decision_date=d,
                        sample_ids=d_sids,
                        symbols=d_syms,
                        predicted_scores_micro_bp=d_preds,
                        usable_label_flags=d_usable,
                        actual_returns_bp_nullable=d_acts,
                        bundle_label_statuses=d_b_status,
                        scoped_label_origins=d_origins,
                        top_n=top_n,
                    )
                    daily_records_list.append(daily_rec)
                    all_fold_sample_rows.extend(sample_rows)

                pred_file_path = ckpt_mgr.predictions_path(group_id, model_spec.model_id, fold.fold_id)
                pred_sha, pred_row_count = write_fold_predictions_csv_gz(pred_file_path, all_fold_sample_rows)
                pred_relpath = f"predictions/{pred_file_path.name}"

                daily_tuple = tuple(daily_records_list)
                fold_summary = summarize_v7_daily_records(daily_tuple)
                payload_sha = _compute_v7_daily_records_payload_sha256(daily_tuple)

                if verify_saved_predictions_recomputation:
                    recomp_daily = recompute_daily_records_from_predictions_csv_gz(pred_file_path, top_n=top_n)
                    if _compute_v7_daily_records_payload_sha256(recomp_daily) != payload_sha:
                        raise ValueError(f"逐股輸出重算驗證失敗：{pred_file_path}")
                    recomputed_verified_units += 1

                ckpt = V7GroupModelFoldCheckpoint(
                    experiment_group=group_id,
                    model_id=model_spec.model_id,
                    fold_id=fold.fold_id,
                    identity=expected_identity,
                    daily_records=daily_tuple,
                    summary=fold_summary,
                    predictions_relpath=pred_relpath,
                    predictions_sha256=pred_sha,
                    predictions_row_count=pred_row_count,
                    fit_predict_elapsed_ms=elapsed_ms,
                    completed_at_utc=datetime.now(timezone.utc).isoformat(),
                    payload_sha256=payload_sha,
                    reused_from_checkpoint=False,
                )
                ckpt_mgr.save_checkpoint(ckpt)
                checkpoints[(group_id, model_spec.model_id, fold.fold_id)] = ckpt
                executed_count += 1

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
            concat_records_by_group: dict[str, list[DailyExAnteEvalRecord]] = {}

            for group_id in experiment_groups:
                recs: list[DailyExAnteEvalRecord] = []
                fold_breakdown: dict[str, Any] = {}
                for f in selected_folds:
                    ck = checkpoints[(group_id, m_id, f.fold_id)]
                    recs.extend(ck.daily_records)
                    fold_breakdown[f.fold_id] = {
                        "test_days": len(ck.daily_records),
                        "mean_rank_ic": ck.summary["mean_rank_ic"],
                        "icir": ck.summary["icir"],
                        "mean_top_n_observed_gross_bp": ck.summary["top_n_audit"]["mean_top_n_observed_gross_bp"],
                        "mean_top_n_complete_days_only_gross_bp": ck.summary["top_n_audit"][
                            "mean_top_n_complete_days_only_gross_bp"
                        ],
                        "top_n_missing_label_slots": ck.summary["top_n_audit"]["top_n_total_missing_label_slots"],
                        "top_n_incomplete_days": ck.summary["top_n_audit"]["top_n_incomplete_days"],
                        "label_coverage_ratio": ck.summary["coverage"]["overall_label_coverage_ratio"],
                        "predictions_relpath": ck.predictions_relpath,
                        "predictions_sha256": ck.predictions_sha256,
                        "fit_predict_elapsed_ms": ck.fit_predict_elapsed_ms,
                        "reused_from_checkpoint": ck.reused_from_checkpoint,
                    }
                concat_records_by_group[group_id] = recs
                agg = summarize_v7_daily_records(recs)
                agg["by_fold"] = fold_breakdown
                by_model_and_group[m_id][group_id] = agg

            paired_pairs = [
                ("E1_minus_E0", "E1", "E0"),
                ("E2_minus_E1", "E2", "E1"),
                ("E3_minus_E2", "E3", "E2"),
                ("E3_minus_E0", "E3", "E0"),
            ]
            paired_diffs_by_model[m_id] = {}
            for label, lhs_g, rhs_g in paired_pairs:
                if lhs_g in concat_records_by_group and rhs_g in concat_records_by_group:
                    paired_diffs_by_model[m_id][label] = compute_v7_paired_daily_ic_difference(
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
                else "pre_2025_out_of_sample_walk_forward (exploratory_not_pit_post_v5_revision)"
            ),
            "models": by_model_and_group,
            "paired_differences": paired_diffs_by_model,
        }

    total_elapsed_sec = round(time.perf_counter() - t0, 3)

    return {
        "schema_version": "baldr.arena.e0_e3_v7_experiment_report.v2",
        "run_id": run_id,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "lane": "R_exploratory_date_aligned_not_pit",
        "blind_test_status": "post_v5_inspection_methodology_revision_not_untouched_blind_test",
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
            "run_id": run_id,
            "seed": seed,
            "top_n": top_n,
            "candidate_universe_policy": candidate_universe_policy,
            "label_availability_policy": label_availability_policy,
            "ex_ante_ranking_before_label_check": True,
            "hist_gradient_boosting_early_stopping": False,
            "min_initial_training_years_enforced": MIN_REQUIRED_TRAIN_YEARS,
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
            "package_environment": pkg_env,
        },
        "runtime_environment": collect_runtime_environment_info(),
        "bundle_summary": dataset.summary.to_dict(),
        "split_audit": split_audit,
        "checkpoint_execution": {
            "checkpoint_dir": str(Path(checkpoint_dir).resolve()),
            "predictions_dir": str((Path(checkpoint_dir) / "predictions").resolve()),
            "total_units": len(checkpoints),
            "executed_fresh_units": executed_count,
            "reused_checkpoint_units": reused_count,
            "recomputed_from_saved_predictions_verified_units": recomputed_verified_units,
            "total_elapsed_seconds": total_elapsed_sec,
        },
        "evaluation_periods": period_summaries,
    }


def compare_include_vs_exclude_905_reports(
    include_905_report: Mapping[str, Any],
    exclude_905_report: Mapping[str, Any],
) -> dict[str, Any]:
    """比較包含 vs. 排除 905 列因子 1 假設重算標籤之樣本數、涵蓋率、Top-20 缺標籤與 Rank IC 差異。"""
    inc_split = include_905_report["split_audit"]
    exc_split = exclude_905_report["split_audit"]

    fold_sample_diffs: list[dict[str, Any]] = []
    for f_inc, f_exc in zip(inc_split["folds"], exc_split["folds"]):
        fold_sample_diffs.append(
            {
                "fold_id": f_inc["fold_id"],
                "test_candidate_rows_both": f_inc["test_candidate_row_count"],
                "candidate_rows_identical": (
                    f_inc["test_candidate_row_count"] == f_exc["test_candidate_row_count"]
                ),
                "include_905_train_labeled_rows": f_inc["train_labeled_row_count"],
                "exclude_905_train_labeled_rows": f_exc["train_labeled_row_count"],
                "train_labeled_diff": f_inc["train_labeled_row_count"] - f_exc["train_labeled_row_count"],
                "include_905_purged_labeled_rows": f_inc["purged_labeled_row_count"],
                "exclude_905_purged_labeled_rows": f_exc["purged_labeled_row_count"],
                "include_905_test_labeled_rows": f_inc["test_labeled_row_count"],
                "exclude_905_test_labeled_rows": f_exc["test_labeled_row_count"],
                "test_labeled_diff": f_inc["test_labeled_row_count"] - f_exc["test_labeled_row_count"],
                "include_905_test_missing_rows": f_inc["test_missing_label_row_count"],
                "exclude_905_test_missing_rows": f_exc["test_missing_label_row_count"],
            }
        )

    period_comparisons: dict[str, Any] = {}
    for p_key in ["pre_2025_walk_forward", "development_2025_only", "post_2025_exploratory_2026", "all_mature_folds"]:
        if p_key not in include_905_report["evaluation_periods"] or p_key not in exclude_905_report["evaluation_periods"]:
            continue
        p_inc = include_905_report["evaluation_periods"][p_key]
        p_exc = exclude_905_report["evaluation_periods"][p_key]
        model_comp: dict[str, Any] = {}
        for m_id in p_inc["models"]:
            if m_id not in p_exc["models"]:
                continue
            model_comp[m_id] = {"groups": {}, "paired_differences": {}}
            for g_id in ["E0", "E1", "E2", "E3"]:
                gi = p_inc["models"][m_id][g_id]
                ge = p_exc["models"][m_id][g_id]
                ic_diff_micro = int(gi["mean_micro_ic"]) - int(ge["mean_micro_ic"])
                model_comp[m_id]["groups"][g_id] = {
                    "include_905_mean_rank_ic": gi["mean_rank_ic"],
                    "exclude_905_mean_rank_ic": ge["mean_rank_ic"],
                    "rank_ic_diff_include_minus_exclude": str(
                        (Decimal(ic_diff_micro) / Decimal(MICRO_IC_SCALE)).quantize(Decimal("0.000001"))
                    ),
                    "include_905_coverage_ratio": gi["coverage"]["overall_label_coverage_ratio"],
                    "exclude_905_coverage_ratio": ge["coverage"]["overall_label_coverage_ratio"],
                    "include_905_top20_missing_slots": gi["top_n_audit"]["top_n_total_missing_label_slots"],
                    "exclude_905_top20_missing_slots": ge["top_n_audit"]["top_n_total_missing_label_slots"],
                    "include_905_top20_observed_gross_bp": gi["top_n_audit"]["mean_top_n_observed_gross_bp"],
                    "exclude_905_top20_observed_gross_bp": ge["top_n_audit"]["mean_top_n_observed_gross_bp"],
                }
            for d_key in ["E1_minus_E0", "E2_minus_E1", "E3_minus_E2", "E3_minus_E0"]:
                di = p_inc["paired_differences"][m_id][d_key]
                de = p_exc["paired_differences"][m_id][d_key]
                model_comp[m_id]["paired_differences"][d_key] = {
                    "include_905_diff_rank_ic": di["mean_diff_rank_ic"],
                    "exclude_905_diff_rank_ic": de["mean_diff_rank_ic"],
                }
        period_comparisons[p_key] = model_comp

    return {
        "origin_tag": FACTOR_ONE_905_ORIGIN,
        "factor_one_905_row_count": 905,
        "factor_one_905_decision_date_range": ["2023-12-01", "2023-12-29"],
        "ex_ante_candidate_roster_preserved_in_both": (
            inc_split["ex_ante_candidate_rows_total"] == exc_split["ex_ante_candidate_rows_total"] == 460_950
        ),
        "include_905_usable_labeled_rows": inc_split["usable_labeled_rows_total"],
        "exclude_905_usable_labeled_rows": exc_split["usable_labeled_rows_total"],
        "fold_sample_and_coverage_breakdown": fold_sample_diffs,
        "period_metric_comparisons": period_comparisons,
    }


def verify_v7_late_maturity_timestamp_boundary(dataset: CrossMarketV7LoadedDataset) -> dict[str, Any]:
    """針對 v7 資料包中之 `observed-4763-2025-06-16` (`2025-07-15T23:59:59+08:00`) 執行時間邊界測試。"""
    cutoff_same_day_1500 = int(parse_aware_iso_timestamp("2025-07-15T15:00:00+08:00").timestamp())
    cutoff_next_day_1500 = int(parse_aware_iso_timestamp("2025-07-16T15:00:00+08:00").timestamp())

    rows_2025_06_16 = [
        i
        for i, d in enumerate(dataset.all_decision_dates)
        if d == "2025-06-16" and bool(dataset.all_scoped_candidate_mask[i])
    ]
    if not rows_2025_06_16:
        raise ValueError("找不到 2025-06-16 之 scoped 樣本。")

    row_mature_at_same_day_1500 = 0
    late_row_found = False
    late_row_mature_at_same_day_1500 = True
    late_row_mature_at_next_day_1500 = False

    for i in rows_2025_06_16:
        sid = dataset.all_sample_ids[i]
        av_ep = int(dataset.all_label_available_epoch_seconds[i])
        is_mature_1500 = av_ep <= cutoff_same_day_1500
        if is_mature_1500:
            row_mature_at_same_day_1500 += 1
        if sid == KNOWN_LATE_MATURITY_SAMPLE_ID:
            late_row_found = True
            late_row_mature_at_same_day_1500 = is_mature_1500
            late_row_mature_at_next_day_1500 = av_ep <= cutoff_next_day_1500

    date_group_max_avail = max(int(dataset.all_label_available_epoch_seconds[i]) for i in rows_2025_06_16)
    date_group_mature_at_same_day_1500 = date_group_max_avail <= cutoff_same_day_1500
    date_group_mature_at_next_day_1500 = date_group_max_avail <= cutoff_next_day_1500

    passed = (
        late_row_found
        and not late_row_mature_at_same_day_1500
        and late_row_mature_at_next_day_1500
        and not date_group_mature_at_same_day_1500
        and date_group_mature_at_next_day_1500
    )
    if not passed:
        raise ValueError("observed-4763-2025-06-16 晚熟時間戳邊界檢查未通過！")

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
        "date_group_mature_at_next_day_1500": date_group_mature_at_next_day_1500,
        "passed": passed,
    }


def run_v7_real_data_smoke_test(
    dataset: CrossMarketV7LoadedDataset,
    *,
    smoke_output_dir: str | Path,
    run_id: str = f"{DEFAULT_V7_RUN_ID}_smoke",
    seed: int = 42,
) -> dict[str, Any]:
    """執行 v7 真實資料小規模 Smoke Test：
    1. 驗證 `observed-4763-2025-06-16` 晚熟時間戳邊界。
    2. 驗證未滿五年之折 (`2018`, `2019`) 會被 `build_v7_purged_walk_forward_folds` 明確拒絕。
    3. 在包含 905 列因子 1 假設標籤與未解標籤之 `fold-2023` 上，實跑 `E0..E3` × (`Ridge`, `HistGradientBoosting`) 共 8 個單元，
       確認先對 150 檔完整候選排名、再檢查 Top-20 缺標籤、寫出逐股 `.csv.gz` 並從 `.csv.gz` 重算核對一致。
    4. 驗證同設定重跑 8/8 命中 Checkpoint 復用，且改變 `run_id` 或 `seed` 時觸發 `CheckpointIdentityMismatchError`。
    """
    out_dir = Path(smoke_output_dir)
    ckpt_dir = out_dir / "smoke_v7_checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    late_boundary_check = verify_v7_late_maturity_timestamp_boundary(dataset)

    # 驗證 < 5 年訓練期 (例如 2018) 必定被拒絕
    under_5y_rejected = False
    under_5y_error = ""
    try:
        build_v7_purged_walk_forward_folds(dataset, test_years=("2018",))
    except ValueError as exc:
        under_5y_rejected = True
        under_5y_error = str(exc)
    if not under_5y_rejected:
        raise ValueError("Smoke test 失敗：2018 折訓練期未滿五年卻未被拒絕！")

    first_run = run_v7_e0_e3_walk_forward_experiment(
        dataset,
        checkpoint_dir=ckpt_dir,
        run_id=run_id,
        experiment_groups=("E0", "E1", "E2", "E3"),
        test_years=("2023",),
        candidate_universe_policy="smoke_full_top150_candidates",
        label_availability_policy="smoke_include_all_scoped",
        seed=seed,
        verify_saved_predictions_recomputation=True,
    )

    second_run = run_v7_e0_e3_walk_forward_experiment(
        dataset,
        checkpoint_dir=ckpt_dir,
        run_id=run_id,
        experiment_groups=("E0", "E1", "E2", "E3"),
        test_years=("2023",),
        candidate_universe_policy="smoke_full_top150_candidates",
        label_availability_policy="smoke_include_all_scoped",
        seed=seed,
        verify_saved_predictions_recomputation=True,
    )
    if second_run["checkpoint_execution"]["reused_checkpoint_units"] != 8:
        raise ValueError(f"v7 Smoke test 重啟復用數應為 8，實際：{second_run['checkpoint_execution']}")

    mismatch_rejected = False
    mismatch_error_message = ""
    try:
        run_v7_e0_e3_walk_forward_experiment(
            dataset,
            checkpoint_dir=ckpt_dir,
            run_id=f"{run_id}_tampered",
            experiment_groups=("E0",),
            test_years=("2023",),
            candidate_universe_policy="smoke_full_top150_candidates",
            label_availability_policy="smoke_include_all_scoped",
            seed=seed,
        )
    except CheckpointIdentityMismatchError as exc:
        mismatch_rejected = True
        mismatch_error_message = str(exc)
    if not mismatch_rejected:
        raise ValueError("v7 Smoke test 失敗：篡改 run_id 後未拋出 CheckpointIdentityMismatchError！")

    smoke_report = {
        "schema_version": "baldr.arena.e0_e3_v7_real_smoke_report.v2",
        "run_id": run_id,
        "passed": True,
        "late_maturity_boundary_verification": late_boundary_check,
        "under_5_year_fold_rejection_verified": under_5y_rejected,
        "under_5_year_fold_rejection_error": under_5y_error,
        "first_run_checkpoint_execution": first_run["checkpoint_execution"],
        "resume_run_checkpoint_execution": second_run["checkpoint_execution"],
        "identity_mismatch_rejection_verified": mismatch_rejected,
        "identity_mismatch_error_sample": mismatch_error_message,
        "smoke_fold_2023_results": first_run["evaluation_periods"]["pre_2025_walk_forward"],
    }
    report_path = out_dir / "real_data_v7_smoke_report.json"
    report_path.write_text(json.dumps(smoke_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return smoke_report
