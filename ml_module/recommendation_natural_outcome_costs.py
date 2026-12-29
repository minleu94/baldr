"""自然結果的數值解析及個人化成本標籤。"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Mapping
from ml_module.recommendation_calibration_evidence import MaturedRecommendationOutcome
from ml_module.recommendation_cost_scenario import RecommendationCostScenario


def _decimal_or_none(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _estimated_personal_cost_is_complete(
    outcome: MaturedRecommendationOutcome,
    scenario: RecommendationCostScenario,
) -> bool:
    """Apply the existing estimated fees/tax boundary without inventing liquidity."""

    if (
        outcome.cost_estimate_status != "estimated"
        or outcome.estimated_round_trip_cost_bp is None
        or outcome.cost_scenario_hash != scenario.scenario_hash
    ):
        return False
    gross_buy = _decimal_or_none(outcome.gross_buy_amount_twd)
    gross_sell = _decimal_or_none(outcome.gross_sell_amount_twd)
    buy_cost = _decimal_or_none(outcome.estimated_buy_cost_twd)
    sell_cost = _decimal_or_none(outcome.estimated_sell_cost_twd)
    round_trip = _decimal_or_none(outcome.estimated_round_trip_cost_twd)
    net_profit = _decimal_or_none(outcome.net_profit_twd)
    if any(value is None for value in (gross_buy, gross_sell, buy_cost, sell_cost, round_trip, net_profit)):
        return False
    assert gross_buy is not None
    assert gross_sell is not None
    assert buy_cost is not None
    assert sell_cost is not None
    assert round_trip is not None
    assert net_profit is not None
    if gross_buy <= 0 or gross_sell <= 0 or buy_cost < 0 or sell_cost < 0:
        return False
    if round_trip != buy_cost + sell_cost:
        raise ValueError("personal estimated round-trip cost does not match side costs")
    if net_profit != gross_sell - gross_buy - buy_cost - sell_cost:
        raise ValueError("personal estimated exact net profit does not match cost components")
    return True


def _personal_after_cost_fields(
    outcome: MaturedRecommendationOutcome,
    scenario: RecommendationCostScenario,
) -> dict[str, int | str | None]:
    """Return after-cost label and only the metrics supported by this cost lane."""

    if scenario.is_estimated:
        net_profit = _decimal_or_none(outcome.net_profit_twd)
        if net_profit is None or not _estimated_personal_cost_is_complete(outcome, scenario):
            return {
                "after_cost_profit_label": None,
                "after_cost_profit_bp": None,
                "after_cost_profit_twd": None,
                "after_cost_status": "unknown_estimated_cost_inputs",
            }
        return {
            "after_cost_profit_label": int(net_profit > 0),
            "after_cost_profit_bp": None,
            "after_cost_profit_twd": str(net_profit),
            "after_cost_status": "estimated_fees_tax_only",
        }

    fixed_cost_bp = scenario.fixed_round_trip_cost_bp
    liquidity_cost_bp = outcome.observed_liquidity_cost_bp
    liquidity_source = outcome.observed_liquidity_cost_source
    if (
        isinstance(fixed_cost_bp, bool)
        or type(fixed_cost_bp) is not int
        or fixed_cost_bp < 0
        or isinstance(liquidity_cost_bp, bool)
        or type(liquidity_cost_bp) is not int
        or liquidity_cost_bp < 0
        or type(liquidity_source) is not str
        or not liquidity_source.strip()
    ):
        return {
            "after_cost_profit_label": None,
            "after_cost_profit_bp": None,
            "after_cost_profit_twd": None,
            "after_cost_status": "unknown_missing_liquidity_cost",
        }
    profit_bp = outcome.stock_return_bp - fixed_cost_bp - liquidity_cost_bp
    return {
        "after_cost_profit_label": int(profit_bp > 0),
        "after_cost_profit_bp": profit_bp,
        "after_cost_profit_twd": None,
        "after_cost_status": "fixed_plus_observed_liquidity",
    }


def _personal_after_cost_status(rows: list[Mapping[str, Any]]) -> str:
    if any(row.get("after_cost_profit_label") is None for row in rows):
        return "pending_cost_or_liquidity_evidence"
    if any(row.get("after_cost_profit_probability_bp") is None for row in rows):
        return "label_matured_probability_unavailable"
    return "matured_with_after_cost_probability"


def _return_bp(start: Any, end: Any) -> int:
    from decimal import Decimal, ROUND_HALF_EVEN

    start_decimal = start if isinstance(start, Decimal) else Decimal(str(start))
    end_decimal = end if isinstance(end, Decimal) else Decimal(str(end))
    return int(((end_decimal / start_decimal - Decimal(1)) * Decimal(10_000)).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
