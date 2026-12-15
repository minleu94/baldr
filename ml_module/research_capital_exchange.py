"""隔離研究：以可驗事件處理換股股數及尚未支付的現金權益。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Callable


@dataclass(frozen=True)
class CapitalExchange:
    symbol: str
    effective_at: datetime
    available_at: datetime
    cash_payable_at: datetime | None
    new_shares_numerator: int
    old_shares_denominator: int
    net_cash_per_old_share: Decimal
    source_ref: str
    new_symbol: str | None = None


def apply_capital_exchange(shares: int, event: CapitalExchange, *, asof: datetime,
                           evidence_verified: Callable[[CapitalExchange, datetime], bool] | None = None) -> dict:
    """僅處理可整股換發且現金可精確計分的情況；零股處置未知時拒絕。

    現金在支付時點前為不可投入的應收權益。來源與同版條件須由外部驗證，
    不以此函式推定停止交易區間、交割時程、稅費或證券身分。
    """
    if (type(shares) is not int or shares <= 0 or not event.symbol.strip() or not event.source_ref.strip()
            or (event.new_symbol is not None and
                (not isinstance(event.new_symbol, str) or not event.new_symbol.strip()))
            or type(event.new_shares_numerator) is not int or event.new_shares_numerator <= 0
            or type(event.old_shares_denominator) is not int or event.old_shares_denominator <= 0
            or not isinstance(event.net_cash_per_old_share, Decimal)
            or not event.net_cash_per_old_share.is_finite() or event.net_cash_per_old_share < 0
            or any(value.utcoffset() is None for value in (asof, event.effective_at, event.available_at))
            or (event.cash_payable_at is None and event.net_cash_per_old_share != 0)
            or (event.cash_payable_at is not None and
                (event.cash_payable_at.utcoffset() is None or event.cash_payable_at < event.effective_at))):
        raise ValueError('invalid capital exchange')
    if event.available_at > asof or event.effective_at > asof:
        raise ValueError('event not available or effective')
    if evidence_verified is None or evidence_verified(event, asof) is not True:
        raise ValueError('unverified capital exchange')
    numerator = shares * event.new_shares_numerator
    new_shares, fractional = divmod(numerator, event.old_shares_denominator)
    if fractional or new_shares <= 0:
        raise ValueError('fractional share settlement unresolved')
    entitlement = event.net_cash_per_old_share * shares
    if entitlement != entitlement.quantize(Decimal('0.01')):
        raise ValueError('fractional cash settlement unresolved')
    paid = event.cash_payable_at is not None and asof >= event.cash_payable_at
    return {'symbol': event.symbol, 'new_symbol': event.new_symbol or event.symbol,
            'old_shares': shares, 'new_shares': new_shares,
            'cash_entitlement': entitlement, 'receivable': Decimal(0) if paid else entitlement,
            'cash_paid': entitlement if paid else Decimal(0), 'cash_payable_at': event.cash_payable_at,
            'event_source_ref': event.source_ref, 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False,
            'limitations': '僅計算單筆權益；未接袖子、未驗證來源、停買賣或實際支付'}
