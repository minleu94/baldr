"""依決策時點來源證據組裝隔離價量特徵；本身不授訓練資格。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Callable, Literal, Mapping, Sequence

from ml_module.research_causal_price_features import PriceBar, build_price_features
from ml_module.research_feature_matrix_qualification import FeatureRow

TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class PriceDayEvidence:
    symbol: str
    day: date
    available_at: datetime
    source_ref: str
    # None 必須由驗證器確認為該來源的明確缺價，不得代表未知。
    bar: PriceBar | None


@dataclass(frozen=True)
class ActionDayEvidence:
    symbol: str
    day: date
    available_at: datetime
    source_ref: str
    kind: Literal['clear', 'action']
    factor: Decimal


def assemble_price_asof(*, symbol: str, sessions: Sequence[date], decision_at: datetime,
                        prices: Mapping[date, PriceDayEvidence], actions: Mapping[date, ActionDayEvidence],
                        price_verified: Callable[[PriceDayEvidence, datetime], bool] | None,
                        action_verified: Callable[[ActionDayEvidence, datetime], bool] | None) -> dict:
    """在單一決策時點重建可驗證窗口；未知來源日使其後窗口重新暖機。

    價格缺列與無公司行動均需明示證據及外部驗證；後到版本不回填。
    驗證器須核實來源版本、單位、證券身分及各日事件完整性；日曆亦由呼叫端證明。
    僅產生候選 FeatureRow，不建立資格帳本或訓練遮罩。
    """
    if (not isinstance(symbol, str) or not symbol.strip() or decision_at.utcoffset() is None
            or not sessions or list(sessions) != sorted(set(sessions))
            or decision_at.astimezone(TAIPEI).date() not in sessions):
        raise ValueError('invalid symbol, decision clock or calendar')
    day = decision_at.astimezone(TAIPEI).date()
    # 決策日之後的資料不參與驗證、窗口或特徵。
    history = [item for item in sessions if item <= day]
    accepted_bars: dict[str, PriceBar] = {}
    accepted_actions: dict[str, Decimal] = {}
    accepted_days: list[str] = []
    breaks = []
    for current in history:
        price, action = prices.get(current), actions.get(current)
        def available(item):
            return (item is not None and item.symbol == symbol and item.day == current
                    and item.available_at.utcoffset() is not None and item.available_at <= decision_at
                    and isinstance(item.source_ref, str) and bool(item.source_ref.strip()))
        close_floor = datetime.combine(current, time(13, 30), TAIPEI)
        price_ok = (available(price) and price.available_at >= close_floor
                    and price_verified is not None and price_verified(price, decision_at) is True)
        action_ok = (available(action) and action.kind in ('clear', 'action')
                     and isinstance(action.factor, Decimal) and action.factor.is_finite() and action.factor > 0
                     and (action.kind != 'clear' or action.factor == 1 and action.available_at >= close_floor)
                     and action_verified is not None and action_verified(action, decision_at) is True)
        if not price_ok or not action_ok:
            accepted_days.clear()
            accepted_bars.clear()
            accepted_actions.clear()
            breaks.append({'day': current, 'price_unverified': not price_ok, 'action_unverified': not action_ok})
            continue
        key = current.isoformat()
        accepted_days.append(key)
        if price.bar is not None:
            accepted_bars[key] = price.bar
        if action.kind == 'action':
            accepted_actions[key] = action.factor
    calculated = build_price_features(accepted_days, accepted_bars, accepted_actions) if accepted_days else {}
    value = calculated.get(day.isoformat())
    return {'feature_row': FeatureRow(day, symbol, value['features'] if value else {}),
            'observations_since_reset': value['observations_since_reset'] if value else 0,
            'unverified_days': breaks, 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False,
            'limitations': '來源完整性、當時證券身分、交易日曆及訓練資格須由呼叫端另行核證'}
