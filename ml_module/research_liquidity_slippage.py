"""以事前成交額計算隔離研究滑價敏感度；非成交預測或容量證明。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
import hashlib
import json
from typing import Callable, Sequence

from ml_module.research_sleeve_backtest import SlippageEstimate

TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class TurnoverEvidence:
    symbol: str
    day: date
    amount_twd: Decimal
    available_at: datetime
    source_ref: str


def estimate_slippage(*, symbol: str, execution_day: date, side: str, decision_at: datetime,
                      sessions: Sequence[date], prior_sessions: Sequence[date], history: Sequence[TurnoverEvidence],
                      order_notional_twd: Decimal, base_bp: int, bp_per_one_percent: int,
                      max_bp: int, policy_id: str,
                      evidence_verified: Callable[[TurnoverEvidence, datetime], bool] | None) -> dict:
    """以前 N 個完整交易日成交額中位數與事前預算估算單邊基點。

    輸出僅供壓力敏感度，不證明報價、成交或市場衝擊；日期與驗證器由呼叫端負責。
    日曆完整性與來源由呼叫端驗證；預算須事前固定，容量仍需另行核對。
    """
    opening = datetime.combine(execution_day, time(9), TAIPEI)
    if (not isinstance(symbol, str) or not symbol.strip() or side not in ('buy', 'sell') or decision_at.utcoffset() is None
            or decision_at > opening or not prior_sessions
            or not sessions or list(sessions) != sorted(set(sessions)) or execution_day not in sessions
            or list(prior_sessions) != sorted(set(prior_sessions))
            or any(day >= execution_day for day in prior_sessions)
            or len(prior_sessions) != len(history)
            or [row.day for row in history] != list(prior_sessions)
            or not isinstance(order_notional_twd, Decimal) or not order_notional_twd.is_finite()
            or order_notional_twd <= 0 or not isinstance(policy_id, str) or not policy_id.strip()
            or any(type(value) is not int for value in (base_bp, bp_per_one_percent, max_bp))
            or min(base_bp, bp_per_one_percent) < 0 or not 0 <= max_bp < 10000):
        raise ValueError('流動性輸入、政策或日期無效')
    position = list(sessions).index(execution_day)
    if position < len(prior_sessions) or list(sessions)[position-len(prior_sessions):position] != list(prior_sessions):
        raise ValueError('成交額窗口不是宣告日曆緊鄰的交易日')
    for row in history:
        if (row.symbol != symbol or not isinstance(row.amount_twd, Decimal) or not row.amount_twd.is_finite()
                or row.amount_twd <= 0 or row.available_at.utcoffset() is None or row.available_at > decision_at
                or row.available_at.astimezone(TAIPEI).date() < row.day
                or not isinstance(row.source_ref, str) or not row.source_ref.strip()
                or evidence_verified is None or evidence_verified(row, decision_at) is not True):
            raise ValueError('成交額來源未驗證、無效或當時不可用')
    ordered = sorted(row.amount_twd for row in history)
    middle = len(ordered) // 2
    median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    participation_percent = order_notional_twd * 100 / median
    impact = (participation_percent * bp_per_one_percent).to_integral_value(rounding=ROUND_CEILING)
    basis_points = base_bp + int(impact)
    if basis_points > max_bp:
        raise ValueError('滑價估計超過政策上限，拒絕靜默截斷')
    payload = {'symbol': symbol, 'execution_day': execution_day.isoformat(), 'side': side,
               'decision_at': decision_at.isoformat(),
               'order_notional_twd': str(order_notional_twd), 'policy_id': policy_id, 'base_bp': base_bp,
               'bp_per_one_percent': bp_per_one_percent, 'max_bp': max_bp,
               'window_sessions': [day.isoformat() for day in prior_sessions],
               'history': [{'day': row.day.isoformat(), 'amount_twd': str(row.amount_twd),
                            'available_at': row.available_at.isoformat(), 'source_ref': row.source_ref} for row in history]}
    identity = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                          separators=(',', ':')).encode('utf8')).hexdigest()
    return {'estimate': SlippageEstimate(basis_points, decision_at, 'sha256:' + identity, order_notional_twd,
                                         symbol, execution_day, side),
            'median_turnover_twd': median, 'participation_percent': participation_percent,
            'policy_id': policy_id, 'order_notional_twd': order_notional_twd,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': '線性衝擊為未校準假設；日曆完整性、成交容量及買賣可行性仍未驗證。'}
