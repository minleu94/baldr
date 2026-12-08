"""H6d 研究用 Decimal 績效計算；輸入來源及交易路徑須由呼叫端先核驗。

所有報酬值是小數比例；每日投組淨報酬須已反映每筆雙邊 60bp 成本。
此模組不建立投組曲線、不驗證資料來源，也不提供投組歸因。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
import heapq
from typing import Mapping, Sequence


ZERO = Decimal("0")
ONE = Decimal("1")
TRADING_DAYS = Decimal("252")
ROUND_TRIP_COST = Decimal("60") / Decimal("10000")
REGIMES = ("BULL", "BEAR", "SIDEWAYS")


@dataclass(frozen=True)
class DailyReturn:
    session: str
    portfolio_net: Decimal
    benchmark: Decimal


@dataclass(frozen=True)
class Trade:
    symbol: str
    entry: str
    exit: str
    gross_return: Decimal
    benchmark_return: Decimal
    regime: str


def _require_decimal(value: Decimal, field: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{field} must be a finite Decimal")


def classify_regime(close: Decimal, ma60: Decimal, return20: Decimal) -> str:
    """以決策時可得的大盤資料分類；資料可得性由呼叫端先核驗。"""
    for name, value in (("close", close), ("ma60", ma60), ("return20", return20)):
        _require_decimal(value, name)
    if close <= ZERO or ma60 <= ZERO:
        raise ValueError("market prices must be positive")
    if close <= ma60:
        return "BEAR"
    return "BULL" if return20 >= Decimal("0.03") else "SIDEWAYS"


def _mean(values: Sequence[Decimal]) -> Decimal | None:
    return sum(values, ZERO) / Decimal(len(values)) if values else None


def _median(values: Sequence[Decimal]) -> Decimal | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / Decimal("2")


def _profit_factor(values: Sequence[Decimal]) -> tuple[Decimal | None, str]:
    gains = sum((value for value in values if value > ZERO), ZERO)
    losses = -sum((value for value in values if value < ZERO), ZERO)
    if losses:
        return gains / losses, "observed"
    return None, "unbounded_no_loss" if gains else "undefined"


def _trade_summary(trades: Sequence[Trade]) -> dict[str, object]:
    net = [trade.gross_return - ROUND_TRIP_COST for trade in trades]
    excess = [value - trade.benchmark_return for value, trade in zip(net, trades)]
    factor, status = _profit_factor(net)
    return {
        "trade_count": len(trades),
        "net_expectancy": _mean(net),
        "net_median": _median(net),
        "mean_excess": _mean(excess),
        "profit_factor": factor,
        "profit_factor_status": status,
    }


def _validate_trades(trades: Sequence[Trade], max_slots: int) -> None:
    if max_slots < 1:
        raise ValueError("max_slots must be positive")
    intervals: list[tuple[date, date, str]] = []
    for trade in trades:
        entry, exit_day = date.fromisoformat(trade.entry), date.fromisoformat(trade.exit)
        if not trade.symbol or exit_day <= entry or trade.regime not in REGIMES:
            raise ValueError("invalid trade identity, interval or regime")
        _require_decimal(trade.gross_return, "gross_return")
        _require_decimal(trade.benchmark_return, "benchmark_return")
        if trade.gross_return <= -ONE or trade.benchmark_return <= -ONE:
            raise ValueError("returns must exceed -100 percent")
        intervals.append((entry, exit_day, trade.symbol))
    last_exit: dict[str, date] = {}
    active: list[date] = []
    for entry, exit_day, symbol in sorted(intervals):
        if symbol in last_exit and entry <= last_exit[symbol]:
            raise ValueError("overlapping positions for the same symbol")
        last_exit[symbol] = exit_day
        # 出場日與進場日同日視為同時占用，避免假設盤中可重用槽位。
        while active and active[0] < entry:
            heapq.heappop(active)
        heapq.heappush(active, exit_day)
        if len(active) > max_slots:
            raise ValueError("fixed slot capacity exceeded")


def calculate_oos_metrics(
    daily: Sequence[DailyReturn], trades: Sequence[Trade], *, max_slots: int
) -> dict[str, object]:
    """計算 §16.5 數值；每日曲線須已逐日扣除同一套 60bp 成本。"""
    if len(daily) < 2:
        raise ValueError("at least two daily observations are required")
    _validate_trades(trades, max_slots)
    days = [date.fromisoformat(row.session) for row in daily]
    if days != sorted(set(days)):
        raise ValueError("daily sessions must be unique and increasing")
    for row in daily:
        _require_decimal(row.portfolio_net, "portfolio_net")
        _require_decimal(row.benchmark, "benchmark")
        if row.portfolio_net <= -ONE or row.benchmark <= -ONE:
            raise ValueError("daily returns must exceed -100 percent")
    day_set = set(days)
    if any(date.fromisoformat(trade.entry) not in day_set or date.fromisoformat(trade.exit) not in day_set for trade in trades):
        raise ValueError("trade entry or exit is absent from the daily curve")

    with localcontext() as context:
        context.prec = 40
        wealth, benchmark_wealth, peak = ONE, ONE, ONE
        mdd, underwater, max_underwater = ZERO, 0, 0
        for row in daily:
            wealth *= ONE + row.portfolio_net
            benchmark_wealth *= ONE + row.benchmark
            if wealth >= peak:
                peak, underwater = wealth, 0
            else:
                underwater += 1
                max_underwater = max(max_underwater, underwater)
                mdd = min(mdd, wealth / peak - ONE)
        exponent = TRADING_DAYS / Decimal(len(daily))
        annual_return = context.power(wealth, exponent) - ONE
        benchmark_annual = context.power(benchmark_wealth, exponent) - ONE
        excess = [row.portfolio_net - row.benchmark for row in daily]
        mean_excess = sum(excess, ZERO) / Decimal(len(excess))
        variance = sum(((value - mean_excess) ** 2 for value in excess), ZERO) / Decimal(len(excess) - 1)
        tracking_error = variance.sqrt() * TRADING_DAYS.sqrt()
        downside = (sum((min(row.portfolio_net, ZERO) ** 2 for row in daily), ZERO) / Decimal(len(daily))).sqrt() * TRADING_DAYS.sqrt()
        trade_stats = _trade_summary(trades)
        by_symbol: dict[str, Decimal] = {}
        for trade in trades:
            by_symbol[trade.symbol] = by_symbol.get(trade.symbol, ZERO) + trade.gross_return - ROUND_TRIP_COST
        ranked_symbols = sorted(by_symbol, key=lambda symbol: (-by_symbol[symbol], symbol))
        sensitivity = {}
        for count in (1, 2):
            removed = ranked_symbols[:count]
            sensitivity[str(count)] = {
                "excluded_symbols": removed,
                **_trade_summary([trade for trade in trades if trade.symbol not in removed]),
            }
        return {
            "cost_round_trip_bp": 60,
            "session_count": len(daily),
            "annualized_net_return": annual_return,
            "benchmark_annualized_return": benchmark_annual,
            "annualized_net_excess": annual_return - benchmark_annual,
            "tracking_error": tracking_error,
            "information_ratio": (annual_return - benchmark_annual) / tracking_error if tracking_error else None,
            "sortino": annual_return / downside if downside else None,
            "calmar": annual_return / -mdd if mdd else None,
            "mdd": mdd,
            "max_underwater_sessions": max_underwater,
            **trade_stats,
            "regimes": {name: _trade_summary([trade for trade in trades if trade.regime == name]) for name in REGIMES},
            "trade_only_sensitivity_ranked_by_unweighted_return_sum": sensitivity,
        }


def compare_oos(
    strategy_daily: Sequence[DailyReturn], strategy_trades: Sequence[Trade],
    baseline_daily: Sequence[DailyReturn], baseline_trades: Sequence[Trade], *, max_slots: int,
) -> dict[str, object]:
    """在相同日期和基準下並列模型與 H6d 規則的數值。"""
    if [(row.session, row.benchmark) for row in strategy_daily] != [
        (row.session, row.benchmark) for row in baseline_daily
    ]:
        raise ValueError("strategy and baseline benchmark dates or returns differ")
    return {
        "strategy": calculate_oos_metrics(strategy_daily, strategy_trades, max_slots=max_slots),
        "h6d_baseline": calculate_oos_metrics(baseline_daily, baseline_trades, max_slots=max_slots),
    }


def screen_numeric_thresholds(strategy: Mapping[str, object], baseline: Mapping[str, object]) -> dict[str, object]:
    """只比較數字；此結果不驗證輸入、模型、時間或 shadow 保存資格。"""
    ir = strategy.get("information_ratio")
    factor = strategy.get("profit_factor")
    excess = strategy.get("annualized_net_excess")
    baseline_excess = baseline.get("annualized_net_excess")
    values = (ir, factor, excess, baseline_excess)
    if not all(isinstance(value, Decimal) and value.is_finite() for value in values):
        return {"numeric_thresholds_passed": False, "status": "incomplete"}
    assert isinstance(ir, Decimal) and isinstance(factor, Decimal)
    assert isinstance(excess, Decimal) and isinstance(baseline_excess, Decimal)
    checks = {
        "information_ratio_at_least_0_5": ir >= Decimal("0.5"),
        "profit_factor_above_1": factor > ONE,
        "net_excess_above_h6d": excess > baseline_excess,
    }
    return {
        "numeric_thresholds_passed": all(checks.values()),
        "status": "pass" if all(checks.values()) else "fail",
        "checks": checks,
    }
