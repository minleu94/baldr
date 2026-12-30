"""H6d 趨勢回檔低接＋品質動能（研究）策略契約。"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from typing import Any

STRATEGY_ID = "baldr_trend_pullback_h6d_v1"
STRATEGY_VERSION = "1.0.0"
PARAMETER_CONTRACT = "baldr-trend-pullback-h6d.v1"
DIAGNOSTICS_SCHEMA = "baldr-trend-pullback-h6d-diagnostics.v1"

DEFAULT_HOLD_SESSIONS = 20
DEFAULT_MA20_SUPPORT_RATIO = Decimal("0.97")
DEFAULT_MAX_DAILY_PCT_CHANGE = Decimal("0.005")
DEFAULT_MIN_ATR_PCT = Decimal("0.005")
MOMENTUM_LOOKBACK = 60


def rule_definition(params: Any) -> dict[str, Any]:
    if not isinstance(params, dict):
        raise ValueError("H6d 趨勢回檔策略參數必須為 dict")
    allowed = {"hold_sessions"}
    unknown = set(params) - allowed
    if unknown:
        raise ValueError(f"H6d 趨勢回檔策略不支援參數：{sorted(unknown)}")
    hold_sessions = params.get("hold_sessions", DEFAULT_HOLD_SESSIONS)
    if isinstance(hold_sessions, bool) or not isinstance(hold_sessions, int) or hold_sessions < 1 or hold_sessions > 120:
        raise ValueError("hold_sessions 必須為 1 至 120 的整數")
    return {
        "schema": PARAMETER_CONTRACT,
        "strategy_id": STRATEGY_ID,
        "strategy_version": STRATEGY_VERSION,
        "indicator": {
            "implementation": "calculate_causal_indicators",
            "periods": [5, 20, 60],
            "warmup": "60_continuous_valid_ohlc_observations",
        },
        "entry": {
            "trend": "Close > MA60 and MA20 > MA60 and mom_60 > 0",
            "pullback": "Close < MA5 and Close > MA20 * 0.97 and daily_pct_change <= 0.5%",
            "ranking_score": "quality_momentum = mom_60 / (ATR / Close)",
            "cross_sectional_companion": "流動性前 200 普通股（排除 ETF）＋因果月營收 YoY > 0%＋大盤跌破季線縮減至 30% 槽位",
        },
        "exit": {
            "condition": f"持有滿 {hold_sessions} 個交易日於次交易日開盤出場（不設緊貼 MA20 固定停損）",
            "hold_sessions": hold_sessions,
        },
        "execution": "next-session-open.v2",
        "pyramid": False,
        "historical_pit_eligible": False,
        "performance_evaluable": True,
    }


def strategy_metadata() -> dict[str, Any]:
    return deepcopy({
        "strategy_id": STRATEGY_ID,
        "strategy_version": STRATEGY_VERSION,
        "name": "H6d 趨勢回檔低接＋品質動能（研究）",
        "family": "趨勢回檔品質動能研究",
        "description": (
            "多頭排列（收盤>MA60 且 MA20>MA60、60日動能>0）下的短線回檔低接"
            "（收盤<MA5、不破 MA20×0.97、當日漲幅<=0.5%），依品質動能（mom_60/ATR%）排序，"
            "固定持有 20 交易日出場。搭配 H6d 每日選股器可套用流動性前 200、月營收 YoY>0% 與大盤季線降倉。"
        ),
        "entry": "多頭條件（收盤 > MA60、MA20 > MA60、60 日動能 > 0）＋短線回檔（收盤 < MA5、> MA20×0.97、當日漲幅 <= 0.5%）＋ATR% > 0.5%。",
        "exit": "固定持有滿 hold_sessions（預設 20）個交易日後於次交易日開盤出場，不設緊貼 MA20 之固定停損。",
        "regime": ["Trend"],
        "risk_level": "medium",
        "target_type": "stock",
        "risk_description": "中風險趨勢回檔研究策略；固定持有期內不設緊貼均線停損，若趨勢急轉直下可能承受整段持有期回撤。支援單股、批次與參數掃描。",
        "required_features": "日 OHLCV（收盤價、成交股數）、因果 MA5／MA20／MA60、60 日動能與 ATR。",
        "data_assumptions": "無時區唯一遞增日期索引；需 60 列連續有效 OHLC 暖機，缺件不補值；單股執行器不含橫斷面流動性／營收／大盤濾網；未驗歷史 PIT。",
        "params": {
            "hold_sessions": {
                "type": "int",
                "default": DEFAULT_HOLD_SESSIONS,
                "min": 1,
                "max": 120,
                "description": "持有交易日數（滿期後於次日開盤出場）",
            }
        },
    })
