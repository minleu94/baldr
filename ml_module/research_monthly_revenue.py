"""Monthly revenue features from caller-supplied, as-of observations.

This module checks clocks and arithmetic, not provenance or formal PIT qualification.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class RevenueObservation:
    period: str
    value: Decimal
    announced_date: date
    available_at: datetime
    source_ref: str


def _period(year: int, month: int, offset: int) -> str:
    ordinal = year * 12 + month - 1 - offset
    y, m = divmod(ordinal, 12)
    return f"{y:04d}-{m + 1:02d}"


def revenue_features(observations: list[RevenueObservation], decision_at: datetime) -> dict[str, Decimal]:
    """Compute only complete factors; use next-day announcement policy and observed versions.

    source_ref is an identifier, not proof of the correctness of a timestamp or value.
    Latest-period freshness and universe membership are caller responsibilities.
    """
    if decision_at.utcoffset() is None:
        raise ValueError("decision timestamp must be timezone aware")
    local_day = decision_at.astimezone(TAIPEI).date()
    series: dict[str, RevenueObservation] = {}
    for row in observations:
        try:
            period_date = date.fromisoformat(row.period + "-01")
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid revenue period") from exc
        if row.period != period_date.strftime("%Y-%m") or not row.source_ref.strip():
            raise ValueError("invalid period or source reference")
        if not isinstance(row.value, Decimal) or not row.value.is_finite() or row.value <= 0:
            raise ValueError("revenue must be a positive finite Decimal")
        if row.available_at.utcoffset() is None:
            raise ValueError("observation timestamp must be timezone aware")
        next_period = date(period_date.year + int(period_date.month == 12), period_date.month % 12 + 1, 1)
        if row.announced_date < next_period or row.available_at.astimezone(TAIPEI).date() < row.announced_date:
            raise ValueError("invalid announcement or observation timing")
        if row.announced_date >= local_day or row.available_at > decision_at:
            continue
        prev = series.get(row.period)
        if prev is None or row.available_at > prev.available_at:
            series[row.period] = row
        elif row.available_at == prev.available_at and row.value != prev.value:
            raise ValueError("conflicting observations at same time")
    if not series:
        return {}
    latest = max(series)
    year, month = map(int, latest.split("-"))
    def val(offset: int) -> Decimal | None:
        row = series.get(_period(year, month, offset))
        return row.value if row else None
    current, prior, year_ago, previous_year_ago = (val(i) for i in (0, 1, 12, 13))
    assert current is not None
    result: dict[str, Decimal] = {}
    if prior is not None:
        result["revenue_mom"] = current / prior - 1
    if year_ago is not None:
        result["revenue_yoy"] = current / year_ago - 1
        if prior is not None and previous_year_ago is not None:
            result["revenue_yoy_acceleration"] = result["revenue_yoy"] - (prior / previous_year_ago - 1)
    history = [val(i) for i in range(12)]
    if all(v is not None for v in history):
        numbers = [v for v in history if v is not None]
        result["revenue_avg3_vs_avg12"] = (sum(numbers[:3]) / 3) / (sum(numbers) / 12) - 1
    return result


def revenue_features_with_freshness(observations: list[RevenueObservation], decision_at: datetime, *,
                                    max_age_months: int) -> dict:
    """以決策年月減資料月份計齡；上限由研究事前設定，不推定來源資格。"""
    if type(max_age_months) is not int or max_age_months < 1:
        raise ValueError("max_age_months must be a positive integer")
    values = revenue_features(observations, decision_at)
    local_day = decision_at.astimezone(TAIPEI).date()
    periods = [row.period for row in observations
               if row.announced_date < local_day and row.available_at <= decision_at]
    if not periods:
        return {'values': {}, 'latest_period': None, 'age_months': None, 'status': 'no_available_observation',
                'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
    latest = max(periods)
    year, month = map(int, latest.split('-'))
    age = (local_day.year - year) * 12 + local_day.month - month
    if age < 1:
        raise ValueError('latest period is not before decision month')
    stale = age > max_age_months
    return {'values': {} if stale else values, 'latest_period': latest, 'age_months': age,
            'status': 'stale' if stale else 'eligible_values' if values else 'missing_factor_inputs',
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
