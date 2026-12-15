"""研究持倉退出狀態，缺值與壓力假設保留獨立。"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal


@dataclass(frozen=True)
class Settlement:
    state: Literal["filled", "pending", "corporate_action", "delisted_unknown"]
    proceeds: Decimal | None
    assumptions: dict[str, Decimal]


def settle_exit(*, shares: int, entry_price: Decimal, status: str,
                exit_price: Decimal | None = None, proceeds: Decimal | None = None) -> Settlement:
    """回傳未扣成本的結算金額；缺少真實處置價格時不假裝已成交。"""
    if isinstance(shares, bool) or not isinstance(shares, int) or shares <= 0 or not entry_price.is_finite() or entry_price <= 0:
        raise ValueError("invalid position")
    if status == "filled":
        if exit_price is None or not exit_price.is_finite() or exit_price <= 0:
            raise ValueError("fill requires positive price")
        return Settlement("filled", exit_price * shares, {})
    if status == "pending":
        return Settlement("pending", None, {})
    if status == "corporate_action":
        if proceeds is None or not proceeds.is_finite() or proceeds < 0:
            raise ValueError("corporate action requires actual proceeds")
        return Settlement("corporate_action", proceeds, {})
    if status == "delisted_unknown":
        principal = entry_price * shares
        return Settlement("delisted_unknown", None, {
            "loss_50_pct": principal * Decimal("0.5"),
            "loss_85_pct": principal * Decimal("0.15"),
            "loss_100_pct": Decimal(0),
        })
    raise ValueError("unknown settlement status")
