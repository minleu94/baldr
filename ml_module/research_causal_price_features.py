"""隔離研究價量特徵；呼叫端須證明交易日曆、價格及公司行動來源。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Mapping, Sequence


@dataclass(frozen=True)
class PriceBar:
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    amount: Decimal


def build_price_features(sessions: Sequence[str], bars: Mapping[str, PriceBar],
                         action_factors: Mapping[str, Decimal], *, reset_missing: int = 7) -> dict[str, dict]:
    """使用有效觀測生成特徵；連續缺價達門檻後復價時重置。

    少於門檻的缺價以有效觀測計數，不代表連續交易日，也不推斷停牌。
    公司行動係數須為已生效且正確對齊的價格比例；此函式不驗證 PIT。
    """
    if (not sessions or len(set(sessions)) != len(sessions) or list(sessions) != sorted(sessions)
            or type(reset_missing) is not int or reset_missing < 1):
        raise ValueError('交易日曆或重置門檻無效')
    for day in sessions:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError('交易日曆須使用 ISO 日期')
    session_set = set(sessions)
    if set(bars) - session_set or set(action_factors) - session_set:
        raise ValueError('價格或公司行動日期不在交易日曆')
    for factor in action_factors.values():
        if not isinstance(factor, Decimal) or not factor.is_finite() or factor <= 0:
            raise ValueError('公司行動係數無效')
    adjusted: list[Decimal] = []
    returns: list[Decimal] = []
    ranges: list[Decimal] = []
    amounts: list[Decimal] = []
    volumes: list[Decimal] = []
    previous_close: Decimal | None = None
    pending_factor = Decimal(1)
    missing = 0
    output: dict[str, dict] = {}
    with localcontext() as ctx:
        ctx.prec = 34
        for day in sessions:
            day_factor = action_factors.get(day, Decimal(1))
            pending_factor *= day_factor
            if day_factor != 1:
                # 價格係數不區分換股與現金股利，股數單位不明時保守重暖機。
                volumes = []
            bar = bars.get(day)
            if bar is None:
                missing += 1
                continue
            fields = (bar.high, bar.low, bar.close, bar.volume, bar.amount)
            if (any(not isinstance(x, Decimal) or not x.is_finite() or x <= 0 for x in fields)
                    or bar.low > bar.close or bar.close > bar.high):
                raise ValueError(f'無效價格或成交資料: {day}')
            if previous_close is None or missing >= reset_missing:
                adjusted, returns, ranges, amounts, volumes = [], [], [], [], []
                adjusted.append(bar.close)
            else:
                adjusted.append(adjusted[-1] * bar.close / (previous_close * pending_factor))
                returns.append(adjusted[-1] / adjusted[-2] - 1)
            previous_close, pending_factor, missing = bar.close, Decimal(1), 0
            ranges.append((bar.high - bar.low) / bar.close)
            amounts.append(bar.amount)
            volumes.append(bar.volume)
            n = len(adjusted)
            features: dict[str, Decimal] = {}
            for window in (5, 20, 60, 120):
                if n > window:
                    features[f'return_{window}'] = adjusted[-1] / adjusted[-window - 1] - 1
            for window in (20, 60):
                if len(returns) >= window:
                    vals = returns[-window:]
                    mean = sum(vals) / window
                    features[f'vol_{window}'] = (sum((v - mean) ** 2 for v in vals) / window).sqrt()
            if n >= 20:
                features['range_20'] = sum(ranges[-20:]) / 20
                features['dollar_volume_ratio_5_20'] = (sum(amounts[-5:]) / 5) / (sum(amounts[-20:]) / 20)
            if len(volumes) >= 20:
                features['average_volume_20'] = sum(volumes[-20:]) / 20
            if len(returns) >= 20:
                features['amihud_20'] = sum(abs(ret) / (amount / Decimal(100000000))
                                             for ret, amount in zip(returns[-20:], amounts[-20:])) / 20
            if n >= 240:
                features['distance_high_240'] = adjusted[-1] / max(adjusted[-240:]) - 1
            output[day] = {'features': features, 'observations_since_reset': n,
                           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
    return output
