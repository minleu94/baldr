"""依已觀測停復牌事件給出保守研究狀態。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True)
class TradingEvent:
    symbol: str
    market: str
    kind: Literal["halt", "resume"]
    effective_at: datetime
    available_at: datetime
    evidence_id: str


def observed_status(symbol: str, market: str, decision: datetime, events: list[TradingEvent]) -> str:
    """僅同市場且在決策前已可得的事件，無證據保持 unknown。"""
    if decision.tzinfo is None or decision.utcoffset() is None:
        raise ValueError("timezone required")
    eligible = []
    for item in events:
        if item.symbol != symbol or item.market != market:
            continue
        if item.kind not in ("halt", "resume") or not item.evidence_id.strip():
            return "unknown"
        if any(value.tzinfo is None or value.utcoffset() is None for value in (item.effective_at, item.available_at)):
            return "unknown"
        if item.effective_at <= decision and item.available_at <= decision:
            eligible.append(item)
    if not eligible:
        return "unknown"
    latest = max(item.effective_at for item in eligible)
    kinds = {item.kind for item in eligible if item.effective_at == latest}
    if len(kinds) != 1:
        return "unknown"
    return "suspended" if kinds == {"halt"} else "unknown"
