"""PFS-08 多天期差距修補（Route B vs H5/10/20/60）與 V27 HGB sklearn 相容規格。

本模組涵蓋三項隔離研究資格橋接契約：
1. ``audit_route_b_vs_pfs08_horizon_gap``：明示 Route B 單一天期與 PFS-08 四天期差距，
   並計算首筆（T+6/11/21/61）與各 20 筆（T+25/30/40/80）之最早可能成熟時點。
2. ``MultiHorizonObservationRecord`` 與 ``evaluate_pfs08_multi_horizon_maturity``：
   多天期 producer/consumer 候選契約，強制雙類別覆蓋、防未到 H 提前成熟、
   防重複決策日、維持 ``formal_credit=False``。
3. ``build_v27_hgb_sklearn_compatibility_spec``：釘選 V27 HGB 封存版 ``1.6.1``、
   固定 26 欄特徵順序、``SimpleImputer`` 相容規則與隔離環境版本鎖定規格。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from importlib import metadata as importlib_metadata
from typing import Any

from ml_module.gate7_frozen_hgb import CUTOFF as V27_HGB_CUTOFF
from ml_module.gate7_frozen_hgb import FEATURES as V27_HGB_FEATURES
from ml_module.gate7_frozen_hgb import MODEL as V27_HGB_MODEL_SHA256


PFS08_REQUIRED_HORIZONS: tuple[int, ...] = (5, 10, 20, 60)
V27_HGB_ARCHIVED_SKLEARN_VERSION = "1.6.1"
V27_HGB_PARITY_ROWS = 512
V27_HGB_PARITY_MAX_ABS_DIFF = 0


class Gate7Pfs08BridgeError(ValueError):
    """PFS-08 多天期橋接或 V27 HGB 相容規格違反契約。"""


def _require_positive_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise Gate7Pfs08BridgeError(f"{field_name} 必須為正整數")
    return value


def _require_non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Gate7Pfs08BridgeError(f"{field_name} 必須為非負整數")
    return value


def _require_sha256(value: object, field_name: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 71
        or not value.startswith("sha256:")
        or any(ch not in "0123456789abcdef" for ch in value[7:])
    ):
        raise Gate7Pfs08BridgeError(f"{field_name} 必須為 sha256:<64 hex>")
    return value


def _validate_horizons(horizons: Sequence[int], field_name: str) -> tuple[int, ...]:
    if not isinstance(horizons, Sequence) or isinstance(horizons, (str, bytes)):
        raise Gate7Pfs08BridgeError(f"{field_name} 必須為整數序列")
    normalized = tuple(sorted({_require_positive_int(h, field_name) for h in horizons}))
    if not normalized:
        raise Gate7Pfs08BridgeError(f"{field_name} 不得為空")
    return normalized


def audit_route_b_vs_pfs08_horizon_gap(
    route_b_horizons: Sequence[int],
    required_horizons: Sequence[int] = PFS08_REQUIRED_HORIZONS,
    *,
    min_mature_per_horizon: int = 20,
    first_decision_date: date | None = None,
    trading_calendar: Sequence[date] | None = None,
) -> dict[str, Any]:
    """稽核 Route B 產出天期與 PFS-08 要求天期之差距並計算最早可能成熟時點。

    交易日偏移計算規則（從首筆合格決策日 T 起算）：
    - 首筆成熟最早：``T + (H + 1)`` 個交易日（H5/10/20/60 分別為 T+6/11/21/61）。
    - 各 20 筆成熟最早：``T + (H + min_mature_per_horizon)`` 個交易日
      （當 ``min_mature_per_horizon=20`` 時分別為 T+25/30/40/80）。
    """
    present = _validate_horizons(route_b_horizons, "route_b_horizons")
    required = _validate_horizons(required_horizons, "required_horizons")
    min_mature = _require_positive_int(min_mature_per_horizon, "min_mature_per_horizon")

    present_set = set(present)
    required_set = set(required)
    missing = tuple(sorted(required_set - present_set))
    extra = tuple(sorted(present_set - required_set))

    calendar_tuple: tuple[date, ...] | None = None
    start_idx: int | None = None
    if trading_calendar is not None:
        if any(not isinstance(d, date) for d in trading_calendar):
            raise Gate7Pfs08BridgeError("trading_calendar 元素必須為 date")
        calendar_tuple = tuple(sorted(set(trading_calendar)))
        if len(calendar_tuple) != len(trading_calendar) or list(calendar_tuple) != list(trading_calendar):
            raise Gate7Pfs08BridgeError("trading_calendar 必須為嚴格遞增且不重複之交易日曆")
        if first_decision_date is not None:
            if first_decision_date not in calendar_tuple:
                raise Gate7Pfs08BridgeError("first_decision_date 不在 trading_calendar 中")
            start_idx = calendar_tuple.index(first_decision_date)

    earliest_schedule: dict[int, dict[str, Any]] = {}
    for horizon in required:
        first_offset = horizon + 1
        batch_offset = horizon + min_mature
        first_date_iso: str | None = None
        batch_date_iso: str | None = None
        if calendar_tuple is not None and start_idx is not None:
            if start_idx + first_offset < len(calendar_tuple):
                first_date_iso = calendar_tuple[start_idx + first_offset].isoformat()
            if start_idx + batch_offset < len(calendar_tuple):
                batch_date_iso = calendar_tuple[start_idx + batch_offset].isoformat()
        earliest_schedule[horizon] = {
            "horizon_trading_days": horizon,
            "covered_by_route_b": horizon in present_set,
            "first_mature_offset_trading_days": first_offset,
            "first_mature_label": f"T+{first_offset}",
            "min_batch_mature_offset_trading_days": batch_offset,
            "min_batch_mature_label": f"T+{batch_offset}",
            "earliest_first_mature_date": first_date_iso,
            "earliest_min_batch_mature_date": batch_date_iso,
        }

    blockers = tuple(f"route_b_missing_horizon:h{h}" for h in missing)
    return {
        "route_b_horizons": present,
        "required_horizons": required,
        "missing_horizons": missing,
        "extra_horizons": extra,
        "has_gap": len(missing) > 0,
        "min_mature_per_horizon": min_mature,
        "earliest_maturity_schedule": earliest_schedule,
        "blockers": blockers,
        "formal_credit": False,
    }


@dataclass(frozen=True)
class HorizonOutcome:
    """單一決策日在特定天期 H 的結算觀測紀錄。"""

    horizon_trading_days: int
    scheduled_mature_date: date
    matured_trading_days_elapsed: int
    is_matured: bool
    outcome_date: date | None = None
    realized_return_bp: int | None = None
    label_class: int | None = None
    outcome_source_hash: str | None = None

    def __post_init__(self) -> None:
        _require_positive_int(self.horizon_trading_days, "horizon_trading_days")
        if not isinstance(self.scheduled_mature_date, date):
            raise Gate7Pfs08BridgeError("scheduled_mature_date 必須為 date")
        _require_non_negative_int(
            self.matured_trading_days_elapsed, "matured_trading_days_elapsed"
        )
        if not isinstance(self.is_matured, bool):
            raise Gate7Pfs08BridgeError("is_matured 必須為布林值")
        if self.realized_return_bp is not None and (
            isinstance(self.realized_return_bp, bool)
            or not isinstance(self.realized_return_bp, int)
        ):
            raise Gate7Pfs08BridgeError("realized_return_bp 必須為整數 bp")
        if self.label_class is not None and (
            isinstance(self.label_class, bool) or self.label_class not in (0, 1)
        ):
            raise Gate7Pfs08BridgeError("label_class 必須為 0 或 1")


@dataclass(frozen=True)
class MultiHorizonObservationRecord:
    """多天期 PFS-08 producer/consumer 候選觀測紀錄。"""

    decision_date: date
    observation_hash: str
    outcomes: tuple[HorizonOutcome, ...]
    replayed: bool = False
    backfilled: bool = False
    synthetic: bool = False
    formal_credit: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.decision_date, date):
            raise Gate7Pfs08BridgeError("decision_date 必須為 date")
        _require_sha256(self.observation_hash, "observation_hash")
        if not isinstance(self.outcomes, tuple):
            raise Gate7Pfs08BridgeError("outcomes 必須為 tuple[HorizonOutcome, ...]")
        if self.replayed or self.backfilled or self.synthetic:
            raise Gate7Pfs08BridgeError("禁止重播、回補或合成觀測進入 PFS-08 成熟度評估")
        if self.formal_credit is not False:
            raise Gate7Pfs08BridgeError("多天期橋接觀測必須維持 formal_credit=False")


def evaluate_pfs08_multi_horizon_maturity(
    records: Sequence[MultiHorizonObservationRecord],
    required_horizons: Sequence[int] = PFS08_REQUIRED_HORIZONS,
    min_days: int = 20,
    min_mature_per_horizon: int = 20,
    *,
    as_of_date: date | None = None,
    official_trading_dates: Sequence[date] | None = None,
) -> dict[str, Any]:
    """評估多天期觀測是否滿足 PFS-08 成熟度與雙類別覆蓋條件。

    強制護欄：
    - 防重複決策日（任何重複立即 fail-closed）。
    - 依交易日清冊核對 T+1 進場及 T+H+1 預定退出。缺清冊或稽核基準日只能產出診斷。
    - 要求每個必要天期皆達 ``min_mature_per_horizon`` 筆且同時具備 0／1 雙類別覆蓋。
    - 全程維持 ``formal_credit=False`` 與 ``promotion_eligible=False``。
    """
    required = _validate_horizons(required_horizons, "required_horizons")
    min_days_val = _require_positive_int(min_days, "min_days")
    min_mature_val = _require_positive_int(min_mature_per_horizon, "min_mature_per_horizon")
    if as_of_date is not None and not isinstance(as_of_date, date):
        raise Gate7Pfs08BridgeError("as_of_date 必須為 date")
    sessions = tuple(official_trading_dates or ())
    if sessions and tuple(sorted(set(sessions))) != sessions:
        raise Gate7Pfs08BridgeError("官方交易日須依日期排序且不可重複")
    session_index = {day: offset for offset, day in enumerate(sessions)}

    seen_dates: set[date] = set()
    ordered_dates: list[str] = []

    horizon_stats: dict[int, dict[str, Any]] = {
        h: {
            "matured_count": 0,
            "pending_count": 0,
            "class_0_count": 0,
            "class_1_count": 0,
            "dual_class_covered": False,
        }
        for h in required
    }

    for record in records:
        if not isinstance(record, MultiHorizonObservationRecord):
            raise Gate7Pfs08BridgeError("records 元素必須為 MultiHorizonObservationRecord")
        if as_of_date is not None and record.decision_date > as_of_date:
            raise Gate7Pfs08BridgeError("decision_date 超過稽核基準日 as_of_date")
        if sessions and record.decision_date not in session_index:
            raise Gate7Pfs08BridgeError("決策日不在已驗交易日清冊")
        if record.decision_date in seen_dates:
            raise Gate7Pfs08BridgeError(
                f"偵測到重複決策日: {record.decision_date.isoformat()}"
            )
        seen_dates.add(record.decision_date)
        ordered_dates.append(record.decision_date.isoformat())

        seen_horizons_in_day: set[int] = set()
        for outcome in record.outcomes:
            h = outcome.horizon_trading_days
            if h in seen_horizons_in_day:
                raise Gate7Pfs08BridgeError(
                    f"決策日 {record.decision_date.isoformat()} 出現重複天期 H{h}"
                )
            seen_horizons_in_day.add(h)
            if h not in horizon_stats:
                continue

            if outcome.is_matured:
                # 嚴防未到 H 提前成熟
                if outcome.matured_trading_days_elapsed < h:
                    raise Gate7Pfs08BridgeError(
                        f"禁止未到 H{h} 提前成熟: elapsed={outcome.matured_trading_days_elapsed}"
                    )
                if outcome.outcome_date is None:
                    raise Gate7Pfs08BridgeError(f"已成熟 H{h} 觀測缺少 outcome_date")
                if outcome.outcome_date <= record.decision_date:
                    raise Gate7Pfs08BridgeError(f"H{h} outcome_date 不得早於或等於 decision_date")
                if outcome.outcome_date < outcome.scheduled_mature_date:
                    raise Gate7Pfs08BridgeError(
                        f"禁止未達預定成熟日提前成熟: H{h} outcome={outcome.outcome_date} < scheduled={outcome.scheduled_mature_date}"
                    )
                if as_of_date is not None and outcome.outcome_date > as_of_date:
                    raise Gate7Pfs08BridgeError(
                        f"H{h} outcome_date 超過稽核基準日 as_of_date: {outcome.outcome_date} > {as_of_date}"
                    )
                if sessions:
                    scheduled_index = session_index[record.decision_date] + h + 1
                    if scheduled_index >= len(sessions) or outcome.scheduled_mature_date != sessions[scheduled_index]:
                        raise Gate7Pfs08BridgeError(f"H{h} 預定退出日未符合 T+1 進場及 T+{h + 1} 契約")
                    outcome_index = session_index.get(outcome.outcome_date)
                    if (
                        outcome_index is None
                        or outcome_index < scheduled_index
                        or outcome.matured_trading_days_elapsed != outcome_index - session_index[record.decision_date] - 1
                    ):
                        raise Gate7Pfs08BridgeError(f"H{h} 結算交易日時鐘不一致")
                if outcome.realized_return_bp is None:
                    raise Gate7Pfs08BridgeError(f"已成熟 H{h} 觀測缺少 realized_return_bp")
                if outcome.label_class not in (0, 1):
                    raise Gate7Pfs08BridgeError(f"已成熟 H{h} 觀測缺少有效二元 label_class")
                _require_sha256(outcome.outcome_source_hash, "outcome_source_hash")

                stat = horizon_stats[h]
                stat["matured_count"] += 1
                if outcome.label_class == 0:
                    stat["class_0_count"] += 1
                else:
                    stat["class_1_count"] += 1
            else:
                horizon_stats[h]["pending_count"] += 1
        for h in horizon_stats.keys() - seen_horizons_in_day:
            horizon_stats[h]["pending_count"] += 1

    blockers: list[str] = []
    if not sessions or as_of_date is None:
        blockers.append("verified_trading_calendar_or_audit_date_missing")
    observed_day_count = len(seen_dates)
    if observed_day_count < min_days_val:
        blockers.append(f"shadow_days_insufficient:{observed_day_count}/{min_days_val}")

    for h in required:
        stat = horizon_stats[h]
        stat["dual_class_covered"] = stat["class_0_count"] > 0 and stat["class_1_count"] > 0
        if stat["matured_count"] < min_mature_val:
            blockers.append(
                f"matured_horizon_insufficient:h{h}:{stat['matured_count']}/{min_mature_val}"
            )
        if not stat["dual_class_covered"]:
            blockers.append(f"dual_class_coverage_missing:h{h}")

    maturity_gate_pass = len(blockers) == 0
    return {
        "status": "maturity_gate_ready_shadow_only" if maturity_gate_pass else "waiting_for_maturity",
        "maturity_gate_pass": maturity_gate_pass,
        "observed_day_count": observed_day_count,
        "min_days": min_days_val,
        "min_mature_per_horizon": min_mature_val,
        "required_horizons": required,
        "observed_decision_dates": tuple(sorted(ordered_dates)),
        "horizon_maturity": horizon_stats,
        "blockers": tuple(blockers),
        "formal_credit": False,
        "promotion_eligible": False,
    }


def _detect_runtime_sklearn_version() -> str:
    try:
        return importlib_metadata.version("scikit-learn")
    except importlib_metadata.PackageNotFoundError:
        return "not_installed"


def build_v27_hgb_sklearn_compatibility_spec(
    *,
    runtime_sklearn_version: str | None = None,
) -> dict[str, Any]:
    """建立 V27 HGB sklearn 1.6.1／本機版本相容驗證與隔離環境鎖定規格。"""
    detected_version = (
        runtime_sklearn_version.strip()
        if isinstance(runtime_sklearn_version, str) and runtime_sklearn_version.strip()
        else _detect_runtime_sklearn_version()
    )
    version_exact_match = detected_version == V27_HGB_ARCHIVED_SKLEARN_VERSION

    return {
        "model_identity": "V27_hgb_attempt_08",
        "model_sha256": f"sha256:{V27_HGB_MODEL_SHA256}",
        "training_cutoff": V27_HGB_CUTOFF,
        "archived_sklearn_version": V27_HGB_ARCHIVED_SKLEARN_VERSION,
        "runtime_sklearn_version": detected_version,
        "version_exact_match": version_exact_match,
        "inconsistent_version_warning_expected": not version_exact_match,
        "parity_contract": {
            "parity_rows": V27_HGB_PARITY_ROWS,
            "max_abs_diff": V27_HGB_PARITY_MAX_ABS_DIFF,
            "require_exact_array_equal": True,
            "require_all_finite": True,
        },
        "feature_contract": {
            "feature_count": len(V27_HGB_FEATURES),
            "feature_order": tuple(V27_HGB_FEATURES),
            "chip_nan_column_slice": (10, 18),
            "raw_market_columns": tuple(V27_HGB_FEATURES[-4:]),
            "transform": "average-rank-minus-one-to-one",
        },
        "simple_imputer_compatibility_rule": {
            "applies_when": "runtime_sklearn_version != archived_sklearn_version",
            "bridge_attribute_rule": "若 pipeline 步驟具 _fit_dtype 但缺 _fill_dtype，僅於記憶體補齊 step._fill_dtype = step._fit_dtype",
            "mutate_archived_joblib": False,
            "mandatory_post_bridge_check": "必須通過 512 列 remote_predictions.npy max_abs_diff == 0 驗證",
        },
        "isolated_environment_lock_spec": {
            "recommended_lock_filename": "requirements-v27-hgb-sklearn161.lock.txt",
            "pinned_packages": ("scikit-learn==1.6.1", "numpy==2.2.6", "scipy==1.16.3", "joblib==1.5.2"),
            "overwrite_primary_venv_allowed": False,
            "purpose": "消除 sklearn 1.6.1 -> 1.8.0 反序列化 InconsistentVersionWarning 並確保零警告重播",
        },
        "formal_credit": False,
        "promotion_eligible": False,
    }
