"""H6d 趨勢回檔低接＋品質動能策略執行器（嚴格因果與 Decimal 比較）。"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, DecimalException
from typing import Any

import pandas as pd

from analysis_module.technical_analysis.technical_date_support import safe_convert_technical_dates
from analysis_module.technical_analysis.technical_indicators import calculate_causal_indicators
from decision_module.strategies.baldr_trend_pullback_contract import (
    DEFAULT_MA20_SUPPORT_RATIO,
    DEFAULT_MAX_DAILY_PCT_CHANGE,
    DEFAULT_MIN_ATR_PCT,
    DIAGNOSTICS_SCHEMA,
    MOMENTUM_LOOKBACK,
    STRATEGY_ID,
    STRATEGY_VERSION,
    rule_definition,
    strategy_metadata,
)
from decision_module.strategies.contracts import StrategySpec


def _positive_decimal(value: Any) -> Decimal | None:
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and number > 0 else None
    except (DecimalException, TypeError, ValueError):
        return None


class BaldrTrendPullbackExecutor:
    """H6d 單股訊號執行器（對應 2014–2026 驗證通過之趨勢回檔規則）。"""

    @staticmethod
    def get_meta() -> dict[str, Any]:
        return strategy_metadata()

    def __init__(self, spec: StrategySpec) -> None:
        if (spec.strategy_id, spec.strategy_version) != (STRATEGY_ID, STRATEGY_VERSION):
            raise ValueError("H6d 趨勢回檔策略版本不符")
        self.spec = deepcopy(spec)
        self.rules = rule_definition(spec.config.get("params", {}))
        self.hold_sessions = int(self.rules["exit"]["hold_sessions"])

    def generate_signals(
        self,
        df: pd.DataFrame,
        spec: StrategySpec,
        execution_start_date: str | None = None,
    ) -> pd.DataFrame:
        if spec.to_dict() != self.spec.to_dict():
            raise ValueError("H6d 趨勢回檔執行規格已變動")
        source = df.copy()
        if "日期" in source:
            source.index = pd.DatetimeIndex(safe_convert_technical_dates(source["日期"]))
            source = source.drop(columns=["日期"])
        if (
            not isinstance(source.index, pd.DatetimeIndex)
            or source.index.hasnans
            or source.index.tz is not None
            or not source.index.is_monotonic_increasing
            or source.index.has_duplicates
            or not source.index.equals(source.index.normalize())
        ):
            raise ValueError("H6d 策略須為無時區、唯一且依日遞增的日期索引")
        # SQLite 舊 schema 可能保留全空的日期別名；日期已由索引核驗。
        # 部分缺值的別名仍交由因果指標檢查，不得掩蓋實際的無效日期。
        empty_date_aliases = [
            key for key in ("Date", "date", "trade_date", "trading_date")
            if key in source and source[key].isna().all()
        ]
        if empty_date_aliases:
            source = source.drop(columns=empty_date_aliases)
        if not any(key in source for key in ("成交股數", "Volume", "volume")):
            raise ValueError("H6d 策略缺少原成交股數，不可假定成交可行")

        result = calculate_causal_indicators(source)
        close_key = next((key for key in ("收盤價", "Close", "close") if key in result), None)
        if close_key is None:
            raise ValueError("缺少收盤價")

        start = pd.Timestamp(execution_start_date) if execution_start_date is not None else None
        signals: list[int] = []
        ready_flags: list[bool] = []
        entry_flags: list[bool] = []
        exit_flags: list[bool] = []
        quality_scores: list[Decimal | None] = []
        reasons: list[str] = []

        close_history: list[Decimal | None] = []
        holding_days: int | None = None

        for when, row in result.iterrows():
            close_val = _positive_decimal(row.get(close_key))
            ma5 = _positive_decimal(row.get("MA5"))
            ma20 = _positive_decimal(row.get("MA20"))
            ma60 = _positive_decimal(row.get("MA60"))
            atr = _positive_decimal(row.get("ATR"))

            prev_close = close_history[-1] if close_history else None
            close_60 = (
                close_history[-MOMENTUM_LOOKBACK]
                if len(close_history) >= MOMENTUM_LOOKBACK
                else None
            )
            close_history.append(close_val)

            valid = (
                close_val is not None
                and prev_close is not None
                and close_60 is not None
                and ma5 is not None
                and ma20 is not None
                and ma60 is not None
                and atr is not None
            )
            entry = False
            exit_match = False
            q_score: Decimal | None = None
            reason = "warming_or_missing_ohlc"

            if valid:
                assert close_val is not None and prev_close is not None and close_60 is not None
                assert ma5 is not None and ma20 is not None and ma60 is not None and atr is not None
                pct_chg = (close_val / prev_close) - Decimal("1")
                mom_60 = (close_val / close_60) - Decimal("1")
                atr_pct = atr / close_val
                if atr_pct > DEFAULT_MIN_ATR_PCT:
                    q_score = (mom_60 / atr_pct).quantize(Decimal("0.0001"))

                if start is not None and when < start:
                    reason = "context_only_no_order"
                else:
                    if holding_days is not None:
                        holding_days += 1
                        if holding_days >= self.hold_sessions:
                            exit_match = True
                            holding_days = None
                            reason = "holding_period_complete_exit_intent"
                        else:
                            reason = "holding_within_window"
                    else:
                        trend_ok = close_val > ma60 and ma20 > ma60 and mom_60 > Decimal("0")
                        pullback_ok = (
                            close_val < ma5
                            and close_val > (ma20 * DEFAULT_MA20_SUPPORT_RATIO)
                            and pct_chg <= DEFAULT_MAX_DAILY_PCT_CHANGE
                        )
                        vol_ok = atr_pct > DEFAULT_MIN_ATR_PCT
                        if trend_ok and pullback_ok and vol_ok:
                            entry = True
                            holding_days = 0
                            reason = "trend_pullback_quality_momentum_entry_intent"
                        else:
                            reason = "entry_conditions_not_met"

            signals.append(-1 if exit_match else 1 if entry else 0)
            ready_flags.append(valid)
            entry_flags.append(entry)
            exit_flags.append(exit_match)
            quality_scores.append(q_score)
            reasons.append(reason)

        result["signal"] = signals
        result["rule_observation_ready"] = ready_flags
        result["entry_rule_match"] = entry_flags
        result["exit_rule_match"] = exit_flags
        result["quality_momentum_score"] = pd.Series(quality_scores, index=result.index, dtype=object)
        result["reason_tags"] = reasons
        result["regime_match"] = True
        result.attrs["rule_diagnostics"] = {
            "schema": DIAGNOSTICS_SCHEMA,
            "strategy_id": STRATEGY_ID,
            "strategy_version": STRATEGY_VERSION,
            "total_sessions": len(result),
            "ready_sessions": sum(ready_flags),
            "unavailable_sessions": len(result) - sum(ready_flags),
            "entry_signal_sessions": sum(entry_flags),
            "exit_condition_sessions": sum(exit_flags),
            "hold_sessions": self.hold_sessions,
        }
        return result
