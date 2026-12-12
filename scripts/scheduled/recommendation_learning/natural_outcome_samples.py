"""將經核驗的自然結果轉為研究樣本，並判定跨 Capture 樣本衝突。"""

from __future__ import annotations

from datetime import date, datetime, tzinfo
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Mapping, Protocol, cast

from ml_module.recommendation_calibration_training import RecommendationCalibrationSample as _CalibrationSample
from ml_module.recommendation_cost_scenario import RecommendationCostScenario


_ReplaceSample = Callable[..., _CalibrationSample]


class _NormalizeCostScenario(Protocol):
    def __call__(
        self, scenario: Mapping[str, Any], /, *, fixed_round_trip_cost_bp: int | None,
    ) -> RecommendationCostScenario: ...


def _current_observed_outcome_samples(
    *,
    capture: Mapping[str, Any],
    outcome: Mapping[str, Any],
    training_as_of: date,
    feature_count: int,
    _assert_current_capture_precedes_same_day_close: Callable[[Mapping[str, Any]], None],
    normalize_cost_scenario: _NormalizeCostScenario,
    date: type[date],
    datetime: type[datetime],
    TAIPEI: tzinfo,
    Decimal: type[Decimal],
    InvalidOperation: type[InvalidOperation],
    RecommendationCalibrationSample: type[_CalibrationSample],
    NULL_BENCHMARK_PROBABILITY_BP: int,
    NULL_BENCHMARK_BASELINE_ID: str,
    replace: _ReplaceSample,
) -> tuple[_CalibrationSample, ...]:
    """Convert only independently verified mature current-observed rows to research samples."""

    if (
        outcome.get("verification_status") != "verified"
        or outcome.get("status") not in {"matured", "partial"}
        or outcome.get("current_restated") is not True
        or outcome.get("historical_pit_eligible") is not False
        or outcome.get("formal_training_allowed") is not False
        or outcome.get("research_only") is not True
        or outcome.get("natural_outcome_only") is not True
        or outcome.get("promotion_credit_created") is not False
        or outcome.get("historical_replay_is_natural_evidence") is not False
        or outcome.get("capture_id") != capture.get("capture_id")
        or outcome.get("capture_sha256") != capture.get("capture_sha256")
    ):
        raise ValueError("current-observed outcome/capture identity or qualification differs")
    _assert_current_capture_precedes_same_day_close(capture)
    raw_outcomes = outcome.get("outcomes")
    capture_rows_raw = capture.get("rows")
    if not isinstance(raw_outcomes, list) or not isinstance(capture_rows_raw, list):
        raise ValueError("current-observed outcome or capture rows are malformed")
    if type(outcome.get("matured_sample_count")) is not int or outcome["matured_sample_count"] != len(raw_outcomes):
        raise ValueError("current-observed matured row count differs from verified rows")
    rows_by_id = {
        str(row.get("row_id") or ""): row
        for row in capture_rows_raw
        if isinstance(row, Mapping) and str(row.get("row_id") or "")
    }
    if len(rows_by_id) != len(capture_rows_raw):
        raise ValueError("current-observed capture has duplicate or missing row identities")
    fixed_cost = capture.get("fixed_round_trip_cost_bp")
    if fixed_cost is not None and (type(fixed_cost) is not int or fixed_cost < 0):
        raise ValueError("current-observed capture fixed cost is invalid")
    scenario_value = capture.get("cost_scenario")
    if not isinstance(scenario_value, Mapping):
        raise ValueError("current-observed capture cost scenario metadata is missing")
    scenario = normalize_cost_scenario(
        scenario_value,
        fixed_round_trip_cost_bp=fixed_cost,
    )
    if (
        capture.get("cost_status") != "verified"
        or capture.get("cost_scenario_id") != scenario.scenario_id
        or capture.get("cost_scenario_version") != scenario.scenario_version
        or capture.get("cost_scenario_hash") != scenario.scenario_hash
        or capture.get("cost_basis") != scenario.cost_basis
    ):
        raise ValueError("current-observed capture cost scenario identity differs")

    samples: list[_CalibrationSample] = []
    seen: set[tuple[str, str, str]] = set()
    for raw_row in raw_outcomes:
        if not isinstance(raw_row, Mapping):
            raise ValueError("current-observed mature row is not an object")
        row = dict(raw_row)
        capture_row_id = row.get("capture_row_id")
        capture_row = rows_by_id.get(str(capture_row_id or ""))
        if capture_row is None:
            raise ValueError("current-observed mature row has no exact capture feature row")
        symbol = row.get("symbol")
        decision_text = row.get("capture_decision_date")
        feature_as_of = row.get("feature_as_of_date")
        feature_available = row.get("feature_available_date")
        label_end = row.get("label_end_date")
        label_available = row.get("label_available_date")
        values = row.get("feature_values")
        stock_return = row.get("stock_return_bp")
        benchmark_return = row.get("benchmark_return_bp")
        upside_label = row.get("upside_label")
        if (
            not isinstance(symbol, str)
            or not symbol.strip()
            or decision_text != capture.get("decision_date")
            or decision_text != capture_row.get("decision_date")
            or feature_as_of != capture_row.get("feature_as_of_date")
            or feature_available != capture_row.get("feature_available_date")
            or row.get("feature_row_sha256") != capture_row.get("feature_row_sha256")
            or values != capture_row.get("feature_values")
            or not isinstance(values, list)
            or len(values) != feature_count
            or any(value is not None and type(value) is not int for value in values)
            or type(stock_return) is not int
            or type(benchmark_return) is not int
            or type(upside_label) is not int
            or upside_label not in (0, 1)
            or upside_label != int(stock_return > 0)
            or type(decision_text) is not str
            or type(feature_as_of) is not str
            or type(feature_available) is not str
            or type(label_end) is not str
            or type(label_available) is not str
            or row.get("source_available_at") is not None
            or row.get("current_restated") is not True
            or row.get("historical_pit_eligible") is not False
            or row.get("formal_training_allowed") is not False
            or row.get("research_only") is not True
            or row.get("cost_scenario_hash") != scenario.scenario_hash
            or row.get("cost_scenario_id") != scenario.scenario_id
            or row.get("cost_scenario_version") != scenario.scenario_version
            or row.get("cost_basis") != scenario.cost_basis
        ):
            raise ValueError("current-observed mature row differs from its frozen capture identity")
        decision_day = date.fromisoformat(decision_text)
        feature_day = date.fromisoformat(feature_as_of)
        feature_available_day = date.fromisoformat(feature_available)
        label_end_day = date.fromisoformat(label_end)
        label_available_day = date.fromisoformat(label_available)
        if (
            feature_day >= decision_day
            or feature_available_day > decision_day
            or label_end_day < decision_day
            or label_available_day < label_end_day
            or label_available_day > training_as_of
        ):
            raise ValueError("current-observed mature row violates feature or label cutoff")
        observed_at_value = row.get("label_observed_at")
        if type(observed_at_value) is not str or not observed_at_value.strip():
            raise ValueError("current-observed label observation clock is missing")
        try:
            observed_at = datetime.fromisoformat(observed_at_value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("current-observed label observation clock is invalid") from exc
        if observed_at.tzinfo is None or observed_at.utcoffset() is None:
            raise ValueError("current-observed label observation clock must be aware")
        if observed_at.astimezone(TAIPEI).date() != label_available_day:
            raise ValueError("current-observed label date differs from its local observation clock")

        estimated_cost_values: dict[str, str | int | None] = {}
        estimated_cost_bp = row.get("estimated_round_trip_cost_bp")
        if estimated_cost_bp is not None and (type(estimated_cost_bp) is not int or estimated_cost_bp < 0):
            raise ValueError("current-observed estimated round-trip cost bp is invalid")
        for field_name in (
            "estimated_buy_cost_twd",
            "estimated_sell_cost_twd",
            "estimated_round_trip_cost_twd",
            "gross_buy_amount_twd",
            "gross_sell_amount_twd",
            "net_profit_twd",
        ):
            raw_value = row.get(field_name)
            if raw_value is not None:
                if type(raw_value) is not str or not raw_value.strip():
                    raise ValueError(f"current-observed {field_name} must be exact decimal text or null")
                try:
                    parsed_value = Decimal(raw_value)
                except InvalidOperation as exc:
                    raise ValueError(f"current-observed {field_name} is not decimal text") from exc
                if not parsed_value.is_finite():
                    raise ValueError(f"current-observed {field_name} must be finite")
                if field_name != "net_profit_twd" and parsed_value < 0:
                    raise ValueError(f"current-observed {field_name} cannot be negative")
                estimated_cost_values[field_name] = raw_value
            else:
                estimated_cost_values[field_name] = None
        if scenario.is_estimated:
            cost_estimate_status = row.get("cost_estimate_status")
            if cost_estimate_status not in {"estimated", "unavailable"}:
                raise ValueError("current-observed estimated cost status is missing or unsupported")

        identity = (symbol, decision_text, scenario.scenario_hash)
        if identity in seen:
            raise ValueError("current-observed outcome contains duplicate symbol/date/cost rows")
        seen.add(identity)
        row_id = f"current-observed-natural:{capture.get('capture_id')}:{capture_row_id}"
        sample = RecommendationCalibrationSample.from_forward_return(
            row_id=row_id,
            symbol=symbol,
            decision_date=decision_text,
            feature_as_of_date=feature_as_of,
            feature_available_date=feature_available,
            label_end_date=label_end,
            label_available_date=label_available,
            feature_values=tuple(values),
            stock_return_bp=stock_return,
            benchmark_return_bp=benchmark_return,
            fixed_round_trip_cost_bp=None if scenario.is_estimated else fixed_cost,
            observed_liquidity_cost_bp=None,
            rule_probability_bp=NULL_BENCHMARK_PROBABILITY_BP,
            rule_baseline_id=NULL_BENCHMARK_BASELINE_ID,
            source_quality="current_observed_natural_research",
            cost_scenario=scenario if scenario.is_estimated else None,
            cost_estimate=(
                {
                    **estimated_cost_values,
                    "estimated_round_trip_cost_bp": estimated_cost_bp,
                    "market_replay_date": decision_text,
                }
                if scenario.is_estimated
                else None
            ),
            estimated_round_trip_cost_bp=(estimated_cost_bp if scenario.is_estimated else None),
            estimated_round_trip_cost_twd=(
                cast(str | None, estimated_cost_values["estimated_round_trip_cost_twd"])
                if scenario.is_estimated
                else None
            ),
            estimated_buy_cost_twd=(
                cast(str | None, estimated_cost_values["estimated_buy_cost_twd"])
                if scenario.is_estimated
                else None
            ),
            estimated_sell_cost_twd=(
                cast(str | None, estimated_cost_values["estimated_sell_cost_twd"])
                if scenario.is_estimated
                else None
            ),
            net_profit_twd=(
                cast(str | None, estimated_cost_values["net_profit_twd"])
                if scenario.is_estimated
                else None
            ),
            market_replay_date=decision_text if scenario.is_estimated else None,
        )
        # 此流程沒有模型預測。已核驗收據可保有費稅後標籤，研究樣本僅保留
        # 毛報酬上漲標籤及具名空基準。清除工廠推斷的成本後相容欄位，避免當成預測。
        if (
            sample.after_cost_profit_label is not None
            or sample.rule_after_cost_probability_bp is not None
            or sample.rule_after_cost_baseline_id is not None
        ):
            sample = replace(
                sample,
                after_cost_profit_label=None,
                rule_after_cost_probability_bp=None,
                rule_after_cost_baseline_id=None,
            )
        if (
            sample.rule_after_cost_probability_bp is not None
            or sample.rule_after_cost_baseline_id is not None
            or sample.after_cost_profit_label is not None
        ):
            raise ValueError("current-observed no-model sample contains an after-cost prediction")
        samples.append(sample)
    return tuple(samples)


def _deduplicate_current_observed_samples(
    samples: list[tuple[_CalibrationSample, str]],
    *,
    _is_sha256_text: Callable[[object], bool],
    replace: _ReplaceSample,
) -> tuple[_CalibrationSample, ...]:
    """Reuse identical verified captures, but block any source or label conflict."""

    unique_samples: dict[
        tuple[str, str, str], tuple[_CalibrationSample, str]
    ] = {}
    for sample, semantic_hash in samples:
        if not _is_sha256_text(semantic_hash):
            raise ValueError("current-observed semantic identity hash is invalid")
        key = (sample.symbol, sample.decision_date, sample.cost_scenario_hash)
        prior = unique_samples.get(key)
        if prior is not None and (
            prior[1] != semantic_hash
            or replace(prior[0], row_id="semantic-identity-comparison")
            != replace(sample, row_id="semantic-identity-comparison")
        ):
            raise ValueError("conflicting immutable current-observed rows")
        if prior is None:
            stable_row_id = (
                "current-observed-natural-semantic:"
                f"{semantic_hash.removeprefix('sha256:')[:32]}"
            )
            unique_samples[key] = (replace(sample, row_id=stable_row_id), semantic_hash)
    return tuple(
        sorted(
            (item[0] for item in unique_samples.values()),
            key=lambda row: (row.decision_date, row.symbol, row.row_id),
        )
    )
