"""僅供隔離研究的證據綁定行情 prefix；不變更產品推薦或正式行情。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Mapping
from zoneinfo import ZoneInfo

import pandas as pd

from data_module.odd_lot_structural_evidence import SourceCapture, assess_odd_lot_only_gap
from data_module.market_session_policy import resolve_project_market_session_boundary
from app_module.recommendation_portfolio_dates import parse_stock_dates


@dataclass(frozen=True)
class CandidateHistory:
    frame: pd.DataFrame
    excluded_sessions: tuple[str, ...]
    method: str = 'odd_lot_evidence_excluded_observation_bars_v1'
    historical_pit_eligible: bool = False
    production_bound: bool = False


def build_candidate_history(
    *, frame: pd.DataFrame, symbol: str, decision_at: datetime, expected_market_date: date,
    source_evidence: Mapping[date, Mapping[str, SourceCapture]],
) -> CandidateHistory:
    """僅略過與同次來源完整一致的缺價列；其他異常直接拒絕。"""
    columns = ('日期', '證券代號', '開盤價', '最高價', '最低價', '收盤價', '成交股數', '成交筆數', '成交金額')
    if not isinstance(frame, pd.DataFrame) or frame.empty or not frame.index.is_unique or any(name not in frame.columns for name in columns):
        raise ValueError('candidate_history_missing_fields')
    if not isinstance(decision_at, datetime) or decision_at.tzinfo is None or decision_at.utcoffset() is None:
        raise ValueError('candidate_history_decision_time_invalid')
    if frame['證券代號'].isna().any() or set(frame['證券代號'].astype(str)) != {symbol}:
        raise ValueError('candidate_history_symbol_mismatch')
    dates = parse_stock_dates(frame['日期'])
    if dates.isna().any() or dates.duplicated().any() or not dates.is_monotonic_increasing:
        raise ValueError('candidate_history_dates_invalid')
    if not isinstance(expected_market_date, date) or isinstance(expected_market_date, datetime):
        raise ValueError('candidate_history_expected_market_date_invalid')
    if dates.dt.date.max() != expected_market_date:
        raise ValueError('candidate_history_market_date_mismatch')
    if dates.dt.date.max() > decision_at.astimezone(ZoneInfo('Asia/Taipei')).date():
        raise ValueError('candidate_history_future_data')
    if expected_market_date > resolve_project_market_session_boundary(decision_at).calendar_end_date:
        raise ValueError('candidate_history_before_market_publication_cutoff')
    selected = []
    excluded = []
    for index, row in frame.iterrows():
        day = dates.loc[index].date()
        prices = [row[name] for name in columns[2:6]]
        missing = [bool(pd.isna(value)) for value in prices]
        if any(missing):
            if not all(missing) or day not in source_evidence:
                raise ValueError('candidate_history_unverified_gap')
            sources = source_evidence[day]
            if set(sources) != {'daily', 'intraday', 'afterhours'}:
                raise ValueError('candidate_history_source_set_invalid')
            assessment = assess_odd_lot_only_gap(symbol=symbol, session=day, decision_at=decision_at, **sources)
            if assessment.status != 'candidate_odd_lot_only' or assessment.daily_totals is None:
                raise ValueError('candidate_history_gap_unverified:' + assessment.reason)
            if tuple(_integer(row[name]) for name in columns[6:9]) != assessment.daily_totals:
                raise ValueError('candidate_history_source_row_mismatch')
            excluded.append(day.isoformat())
            continue
        values = [_price(value) for value in prices]
        if min(values) <= 0 or values[2] > min(values[0], values[3]) or values[1] < max(values[0], values[3]):
            raise ValueError('candidate_history_invalid_ohlc')
        selected.append(index)
    if not selected or selected[-1] != frame.index[-1]:
        raise ValueError('candidate_history_latest_price_missing')
    return CandidateHistory(frame.loc[selected].copy(), tuple(excluded))


def _price(value: object) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError('candidate_history_invalid_ohlc') from error
    if not result.is_finite():
        raise ValueError('candidate_history_invalid_ohlc')
    return result


def _integer(value: object) -> int:
    number = _price(value)
    if number < 0 or number != number.to_integral_value():
        raise ValueError('candidate_history_invalid_total')
    return int(number)
