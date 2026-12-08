"""以隔離資料核對 H6d 的 Decimal 績效與不可比較情境。"""
from __future__ import annotations

from decimal import Decimal

import pytest

from colab_distribution.h6d_weekly_metrics import (
    DailyReturn,
    Trade,
    calculate_oos_metrics,
    classify_regime,
    compare_oos,
    screen_numeric_thresholds,
)


D = Decimal


def _daily() -> list[DailyReturn]:
    return [
        DailyReturn("2026-01-01", D("0.1"), D("0")),
        DailyReturn("2026-01-02", D("-0.1"), D("0")),
        DailyReturn("2026-01-03", D("0"), D("0")),
    ]


def _trades() -> list[Trade]:
    return [
        Trade("2330", "2026-01-01", "2026-01-02", D("0.1"), D("0"), "BULL"),
        Trade("2317", "2026-01-02", "2026-01-03", D("-0.1"), D("0"), "BEAR"),
    ]


def test_net_trade_stats_drawdown_regimes_and_sensitivity() -> None:
    report = calculate_oos_metrics(_daily(), _trades(), max_slots=2)

    assert report["cost_round_trip_bp"] == 60
    assert report["net_expectancy"] == D("-0.006")
    assert report["net_median"] == D("-0.006")
    assert abs(report["profit_factor"] - D(47) / D(53)) < D("0.000000000000000000000000001")
    assert report["mdd"] == D("-0.1")
    assert report["max_underwater_sessions"] == 2
    assert report["annualized_net_excess"] < D("0")
    assert report["information_ratio"] < D("0")
    assert report["regimes"]["BULL"]["trade_count"] == 1
    assert report["regimes"]["SIDEWAYS"]["net_expectancy"] is None
    trimmed = report["trade_only_sensitivity_ranked_by_unweighted_return_sum"]["1"]
    assert trimmed["excluded_symbols"] == ["2330"]
    assert trimmed["net_expectancy"] == D("-0.106")


def test_undefined_ratios_remain_none_and_are_not_zero() -> None:
    daily = [DailyReturn("2026-01-01", D("0"), D("0")), DailyReturn("2026-01-02", D("0"), D("0"))]
    report = calculate_oos_metrics(daily, [], max_slots=1)

    assert report["information_ratio"] is None
    assert report["sortino"] is None
    assert report["calmar"] is None
    assert report["profit_factor"] is None
    assert report["profit_factor_status"] == "undefined"


def test_comparison_requires_same_benchmark_and_dates() -> None:
    baseline = _daily()
    baseline[0] = DailyReturn("2026-01-01", D("0.1"), D("0.01"))
    with pytest.raises(ValueError, match="benchmark"):
        compare_oos(_daily(), _trades(), baseline, _trades(), max_slots=2)


def test_overlap_capacity_and_float_are_rejected() -> None:
    with pytest.raises(ValueError, match="capacity"):
        calculate_oos_metrics(_daily(), _trades(), max_slots=1)
    overlapping = [_trades()[0], Trade("2330", "2026-01-02", "2026-01-03", D("0"), D("0"), "BULL")]
    with pytest.raises(ValueError, match="overlapping"):
        calculate_oos_metrics(_daily(), overlapping, max_slots=2)
    invalid = [DailyReturn("2026-01-01", 0.1, D("0")), _daily()[1]]  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Decimal"):
        calculate_oos_metrics(invalid, [], max_slots=1)


def test_regime_is_three_way() -> None:
    assert classify_regime(D("105"), D("100"), D("0.03")) == "BULL"
    assert classify_regime(D("100"), D("100"), D("0.1")) == "BEAR"
    assert classify_regime(D("105"), D("100"), D("0.02")) == "SIDEWAYS"


def test_numeric_screen_rejects_missing_values_and_requires_all_thresholds() -> None:
    baseline = {"annualized_net_excess": D("0.02")}
    metrics = {"information_ratio": D("0.5"), "profit_factor": D("1.2"), "annualized_net_excess": D("0.03")}
    assert screen_numeric_thresholds(metrics, baseline)["numeric_thresholds_passed"] is True
    assert screen_numeric_thresholds({**metrics, "profit_factor": D("1")}, baseline)["numeric_thresholds_passed"] is False
    assert screen_numeric_thresholds({**metrics, "information_ratio": None}, baseline)["status"] == "incomplete"
    assert screen_numeric_thresholds({**metrics, "annualized_net_excess": 0.03}, baseline)["status"] == "incomplete"
