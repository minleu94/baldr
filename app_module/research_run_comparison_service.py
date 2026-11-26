"""Research Run Registry 跨 run 比較服務。"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any

import pandas as pd

from app_module.research_run_dtos import ResearchRunMetadataDTO
from app_module.research_run_dated_equity import research_run_dated_equity_copy


class ComparabilityStatus(str, Enum):
    """Research run 直接比較的治理狀態。"""

    COMPARABLE = "Comparable"
    CAUTION = "Caution"
    INCOMPATIBLE = "Incompatible"


@dataclass(frozen=True)
class ComparabilityResult:
    status: ComparabilityStatus
    reasons: list[str] = field(default_factory=list)
    condition_states: tuple[str, ...] = ()
    quality_limited: bool = False
    conditions_incomplete: bool = False
    has_blocking_difference: bool = False

    @property
    def condition_state(self) -> str:
        """保留既有治理狀態，同時揭示原條件三態。"""
        different = "不同" in self.condition_states
        missing = "未核齊" in self.condition_states or self.quality_limited or self.conditions_incomplete
        if different:
            return "不同（另有未核齊）" if missing else "不同"
        if missing or self.status != ComparabilityStatus.COMPARABLE:
            return "未核齊"
        return "相同"


@dataclass(frozen=True)
class NormalizedEquityResult:
    normalized: dict[str, pd.DataFrame]
    date_intersection: list[str]
    excluded_dates: dict[str, list[str]]


COMPARABILITY_REASON_LABELS = {
    "data fingerprint differs": "資料指紋不同",
    "execution price differs": "成交假設不同",
    "sizing mode differs": "部位 sizing 模式不同",
    "universe differs": "Universe 股票池不同",
    "date range differs": "日期區間不同",
    "cost model differs": "交易成本模型不同",
}


@dataclass(frozen=True)
class CostConflict:
    raw: Decimal
    stored: Decimal

    def __str__(self) -> str:
        return f"原值 {self.raw}；保存值 {self.stored}（不一致）"


def _known_condition_values(values: list[Any]) -> list[Any]:
    return [value for value in values if value is not None and not isinstance(value, CostConflict) and not (
        isinstance(value, str) and value.strip().casefold() in {"", "unknown", "未知", "not_provided"}
    ) and value != {} and value != ()]


def condition_has_missing(values: list[Any]) -> bool:
    return len(_known_condition_values(values)) != len(values)


def condition_state(values: list[Any]) -> str:
    """以已知原值判斷相同、不同或未核齊；差異優先。"""
    known = _known_condition_values(values)
    if known and any(value != known[0] for value in known[1:]):
        return "不同"
    return "未核齊" if len(known) != len(values) else "相同"


def _cost_condition_value(run: ResearchRunMetadataDTO, field: str, original: str) -> Decimal | CostConflict | None:
    stored = getattr(run, field)
    raw = run.original_input.get("raw_params")
    if isinstance(raw, dict) and raw.get(original) is not None:
        try:
            value = Decimal(str(raw[original]))
            if not value.is_finite():
                return None
            expected = int((value * Decimal("100")).to_integral_value(rounding=ROUND_HALF_UP))
            if expected != stored:
                return CostConflict(value, Decimal(stored).scaleb(-2))
            return value
        except (ArithmeticError, ValueError):
            return None
    if stored == 0:
        return None
    return Decimal(stored).scaleb(-2)


def known_cost(run: ResearchRunMetadataDTO, field: str, original: str) -> Decimal | None:
    value = _cost_condition_value(run, field, original)
    return value if isinstance(value, Decimal) else None


def comparison_conditions(runs: list[ResearchRunMetadataDTO]) -> list[tuple[str, list[Any]]]:
    """供服務與畫面共用同一批原條件及原值。"""
    rows: list[tuple[str, list[Any]]] = [
        ("start_date", [run.start_date for run in runs]),
        ("end_date", [run.end_date for run in runs]),
        ("universe", [tuple(sorted(str(code) for code in run.universe)) for run in runs]),
        ("data_fingerprint", [run.data_fingerprint for run in runs]),
        ("data_cutoff_date", [run.data_cutoff_date for run in runs]),
        ("execution_price", [run.execution_price for run in runs]),
        ("execution_contract", [run.execution_contract if run.execution_contract != "unversioned" else None for run in runs]),
        ("sizing_mode", [run.sizing_mode for run in runs]),
        ("execution_assumptions", [run.data_manifest.get("execution_assumptions") for run in runs]),
        ("capital", [_cost_condition_value(run, "capital_cents", "capital") for run in runs]),
        ("fee_bps", [_cost_condition_value(run, "fee_bp_x100", "fee_bps") for run in runs]),
        ("slippage_bps", [_cost_condition_value(run, "slippage_bp_x100", "slippage_bps") for run in runs]),
        ("stop_loss_bp", [run.stop_loss_bp if run.stop_loss_bp is not None else "未設定" for run in runs]),
        ("take_profit_bp", [run.take_profit_bp if run.take_profit_bp is not None else "未設定" for run in runs]),
    ]
    for key in ("source_quality", "data_quality", "run_status", "price_input_preparation"):
        rows.append((key, [run.data_manifest.get(key) for run in runs]))
    raw_inputs = [run.original_input.get("raw_params") for run in runs]
    for key in ("fixed_amount", "risk_pct", "max_positions", "position_sizing", "allow_pyramid", "allow_reentry", "reentry_cooldown_days", "enable_limit", "enable_volume", "max_participation", "stop_loss_atr_mult", "take_profit_atr_mult"):
        if any(isinstance(raw, dict) and key in raw for raw in raw_inputs):
            rows.append((key, [raw.get(key) if isinstance(raw, dict) else None for raw in raw_inputs]))

    def flatten(value: dict[str, Any], prefix: str = "") -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in value.items():
            name = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(item, dict):
                result.update(flatten(item, name))
            else:
                result[name] = item
        return result

    assumptions = [flatten(value) if isinstance(value := run.data_manifest.get("execution_assumptions"), dict) else {} for run in runs]
    for key in sorted({key for values in assumptions for key in values}):
        rows.append((f"運算假設 · {key}", [values.get(key) for values in assumptions]))
    for key in sorted({key for run in runs for key in run.normalized_params}):
        rows.append((key, [run.normalized_params.get(key) for run in runs]))
    return rows


class ResearchRunComparisonService:
    """比較已保存 Research Run 的 metadata 與展示用 equity curve。"""

    def evaluate_comparability(
        self, runs: list[ResearchRunMetadataDTO]
    ) -> ComparabilityResult:
        if any(run.run_type == "recommendation_portfolio" for run in runs):
            return ComparabilityResult(
                ComparabilityStatus.INCOMPATIBLE,
                ["推薦回放請選兩筆已保存的原 run，按「比較完整期間」；一般比較無法核定來源、日曆、幣別與成本"],
            )
        if any(run.run_type in {"batch_backtest_stock", "fixed_basket_stock"} for run in runs):
            return ComparabilityResult(
                ComparabilityStatus.INCOMPATIBLE,
                ["批次逐股原 run 目前只有規則與輸入來源核對，尚缺可比較的來源、幣別、成本與歷史 PIT 資格；請從研究歷史分別查看原結果"],
            )
        if any(run.execution_contract not in {
            "next-session-open.v2", "legacy-same-day-close.v1", "unversioned"
        } for run in runs):
            return ComparabilityResult(ComparabilityStatus.INCOMPATIBLE, ["執行契約版本不支援"])
        if any(run.data_manifest.get("run_status", "completed") != "completed"
               or run.metrics.get("status", "completed") != "completed" for run in runs):
            return ComparabilityResult(ComparabilityStatus.INCOMPATIBLE, ["研究未完整完成；不可排名"])
        if len(runs) < 2:
            return ComparabilityResult(ComparabilityStatus.CAUTION, ["至少需要兩筆研究才能核對條件"], ("未核齊",))

        if len({run.run_type for run in runs}) > 1:
            return ComparabilityResult(ComparabilityStatus.INCOMPATIBLE, ["研究類型不同"], ("不同",))

        baseline = runs[0]
        incompatible_reasons = self._incompatible_reasons(baseline, runs[1:])
        for label, identity_values in (
            ("資料指紋不同", [run.data_fingerprint for run in runs]),
            ("成交假設不同", [run.execution_price for run in runs]),
            ("部位 sizing 模式不同", [run.sizing_mode for run in runs]),
        ):
            if condition_state(identity_values) == "不同" and label not in incompatible_reasons:
                incompatible_reasons.append(label)
        caution_reasons = self._caution_reasons(baseline, runs[1:])
        fields: list[tuple[str, list[Any]]] = [
            ("資料指紋", [run.data_fingerprint for run in runs]),
            ("成交假設", [run.execution_price for run in runs]),
            ("部位配置", [run.sizing_mode for run in runs]),
            ("日期區間", [(run.start_date, run.end_date) if run.start_date and run.end_date else None for run in runs]),
            ("股票池", [tuple(sorted(str(item) for item in run.universe)) for run in runs]),
            ("原本金", [known_cost(run, "capital_cents", "capital") for run in runs]),
            ("手續費", [known_cost(run, "fee_bp_x100", "fee_bps") for run in runs]),
            ("滑價", [known_cost(run, "slippage_bp_x100", "slippage_bps") for run in runs]),
            ("來源品質", [run.data_manifest.get("source_quality") for run in runs]),
            ("資料品質", [run.data_manifest.get("data_quality") for run in runs]),
            ("資料截至日", [run.data_cutoff_date for run in runs]),
        ]
        quality_limited = False
        for label, values in fields:
            state = condition_state(values)
            if state == "未核齊":
                caution_reasons.append(f"{label}未核齊")
            elif state == "不同" and label in {"來源品質", "資料品質", "資料截至日"}:
                caution_reasons.append(f"{label}不同")
        for label, values in fields:
            if label not in {"來源品質", "資料品質"}:
                continue
            if any(isinstance(value, str) and value.strip().casefold() in {
                "degraded", "estimated", "missing", "invalid", "failed", "unavailable", "fail"
            } for value in values):
                quality_limited = True
                caution_reasons.append(f"{label}受限")
        conditions = comparison_conditions(runs)
        states = tuple(condition_state(values) for _, values in conditions)
        keyed_states = [(key, state) for (key, _), state in zip(conditions, states)]
        missing = any(condition_has_missing(values) for _, values in conditions)
        difference_groups = (
            ("Universe 股票池不同", ("universe",)),
            ("日期區間不同", ("start_date", "end_date")),
            ("交易成本模型不同", ("capital", "fee_bps", "slippage_bps", "stop_loss_bp", "take_profit_bp", "execution_assumptions")),
        )
        for reason, keys in difference_groups:
            if any(key in keys and state == "不同" for key, state in keyed_states) and reason not in caution_reasons:
                caution_reasons.append(reason)
        blocking_keys = {key for _, keys in difference_groups for key in keys}
        blocking = quality_limited or any(key in blocking_keys | {"source_quality", "data_quality"} and state == "不同" for key, state in keyed_states)
        blocking = blocking or any(key.startswith("運算假設 · ") and state == "不同" for key, state in keyed_states)
        for (key, values), state in zip(conditions, states):
            if state != "相同":
                caution_reasons.append(f"原條件 {key}{state}")
        if incompatible_reasons:
            return ComparabilityResult(ComparabilityStatus.INCOMPATIBLE, incompatible_reasons + caution_reasons, states, quality_limited, missing, blocking)
        if caution_reasons:
            return ComparabilityResult(ComparabilityStatus.CAUTION, caution_reasons, states, quality_limited, missing, blocking)

        return ComparabilityResult(ComparabilityStatus.COMPARABLE, [], states, quality_limited, missing, blocking)

    def build_normalized_equity(
        self, equity_by_run: dict[str, pd.DataFrame], *,
        run_types: dict[str, str] | None = None,
    ) -> NormalizedEquityResult:
        if run_types is not None and set(run_types) != set(equity_by_run):
            raise ValueError("權益曲線與保存 run 類型的身份集合不一致")
        date_sets: dict[str, set[str]] = {}
        prepared: dict[str, pd.DataFrame] = {}
        for run_id, equity in equity_by_run.items():
            frame = self._prepare_equity_frame(
                equity, run_type=run_types.get(run_id) if run_types is not None else None,
            )
            prepared[run_id] = frame
            date_sets[run_id] = set(frame["date"].tolist())

        if not date_sets:
            return NormalizedEquityResult({}, [], {})

        common_dates = sorted(set.intersection(*date_sets.values()))
        normalized: dict[str, pd.DataFrame] = {}
        excluded_dates: dict[str, list[str]] = {}
        for run_id, frame in prepared.items():
            excluded_dates[run_id] = sorted(date_sets[run_id] - set(common_dates))
            intersected = frame[frame["date"].isin(common_dates)].copy()
            intersected = intersected.sort_values("date")
            normalized[run_id] = self._normalize_intersected_equity(intersected)

        return NormalizedEquityResult(normalized, common_dates, excluded_dates)

    def collect_benchmark_attribution(
        self, runs: list[ResearchRunMetadataDTO]
    ) -> dict[str, dict[str, Any]]:
        return {run.run_id: dict(run.benchmark_results) for run in runs}

    def collect_factor_attribution(
        self, runs: list[ResearchRunMetadataDTO]
    ) -> dict[str, dict[str, Any]]:
        return {
            run.run_id: {
                "factor_snapshot": dict(run.factor_snapshot),
                "factor_contributions": dict(run.factor_contributions),
            }
            for run in runs
        }

    def _incompatible_reasons(
        self,
        baseline: ResearchRunMetadataDTO,
        runs: list[ResearchRunMetadataDTO],
    ) -> list[str]:
        checks = [
            (
                "data fingerprint differs",
                lambda run: condition_state([run.data_fingerprint, baseline.data_fingerprint]) == "不同",
            ),
            (
                "execution price differs",
                lambda run: condition_state([run.execution_price, baseline.execution_price]) == "不同"
                or condition_state([run.execution_contract if run.execution_contract != "unversioned" else None,
                                    baseline.execution_contract if baseline.execution_contract != "unversioned" else None]) == "不同",
            ),
            (
                "sizing mode differs",
                lambda run: condition_state([run.sizing_mode, baseline.sizing_mode]) == "不同",
            ),
        ]
        return self._ordered_reasons(runs, checks)

    def _caution_reasons(
        self,
        baseline: ResearchRunMetadataDTO,
        runs: list[ResearchRunMetadataDTO],
    ) -> list[str]:
        baseline_universe = sorted(str(item) for item in baseline.universe)
        checks = [
            (
                "universe differs",
                lambda run: condition_state([tuple(sorted(str(item) for item in run.universe)), tuple(baseline_universe)]) == "不同",
            ),
            (
                "date range differs",
                lambda run: condition_state([(run.start_date, run.end_date) if run.start_date and run.end_date else None,
                                              (baseline.start_date, baseline.end_date) if baseline.start_date and baseline.end_date else None]) == "不同",
            ),
            (
                "cost model differs",
                lambda run: any(condition_state([known_cost(run, field, original), known_cost(baseline, field, original)]) == "不同"
                                for field, original in (("capital_cents", "capital"), ("fee_bp_x100", "fee_bps"), ("slippage_bp_x100", "slippage_bps")))
                or (run.stop_loss_bp, run.take_profit_bp) != (baseline.stop_loss_bp, baseline.take_profit_bp)
                or condition_state([run.data_manifest.get("execution_assumptions"), baseline.data_manifest.get("execution_assumptions")]) == "不同",
            ),
        ]
        return self._ordered_reasons(runs, checks)

    def _ordered_reasons(
        self,
        runs: list[ResearchRunMetadataDTO],
        checks: list[tuple[str, Any]],
    ) -> list[str]:
        reasons: list[str] = []
        for reason, predicate in checks:
            if any(predicate(run) for run in runs):
                reasons.append(COMPARABILITY_REASON_LABELS.get(reason, reason))
        return reasons

    def _prepare_equity_frame(
        self, equity: pd.DataFrame, *, run_type: str | None = None,
    ) -> pd.DataFrame:
        if not isinstance(equity, pd.DataFrame):
            raise ValueError("已保存權益曲線必須是 DataFrame")
        date_column = "日期" if "日期" in equity.columns else "date"
        if date_column not in equity.columns:
            raise ValueError("equity curve 必須包含 date 或 日期 欄位")
        value_column = "portfolio_value"
        # 單股 broker 的原保存格式使用 equity；只在已讀回的 run 類型明確時
        # 投影同一金額欄，不修改 Parquet、不補值或重新計算原 run。
        if run_type == "single_backtest" and "equity" in equity.columns:
            if "portfolio_value" in equity.columns:
                raise ValueError("單股保存曲線含多個權益欄，來源不明確")
            value_column = "equity"
        if value_column not in equity.columns:
            raise ValueError("equity curve 必須包含 portfolio_value 欄位")

        # 原件即使通過檔案 hash，也可能帶重複／倒序日期或無效金額；
        # 在交集與績效展示之前驗證全列，不修補保存結果。
        verified = research_run_dated_equity_copy(equity) if not equity.empty else equity
        frame = verified[[date_column, value_column]].copy()
        frame.columns = ["date", "portfolio_value"]
        frame["date"] = frame["date"].map(str)
        for value in frame["portfolio_value"]:
            try:
                amount = Decimal(str(value))
            except (ArithmeticError, TypeError, ValueError) as exc:
                raise ValueError("已保存權益曲線含無法解析的權益值") from exc
            if not amount.is_finite():
                raise ValueError("已保存權益曲線含非有限權益值")
        return frame

    def _normalize_intersected_equity(self, frame: pd.DataFrame) -> pd.DataFrame:
        if frame.empty:
            return pd.DataFrame(columns=["date", "normalized_value"])

        base_value = Decimal(str(frame.iloc[0]["portfolio_value"]))
        if base_value == 0:
            raise ValueError("equity curve 起始值不可為 0")

        records: list[dict[str, Any]] = []
        for row in frame.itertuples(index=False):
            value = Decimal(str(row.portfolio_value))
            normalized = (value / base_value * Decimal("10000")).to_integral_value(
                rounding=ROUND_HALF_UP
            )
            records.append(
                {
                    "date": str(row.date),
                    "normalized_value": int(normalized),
                }
            )
        return pd.DataFrame(records, columns=["date", "normalized_value"])
