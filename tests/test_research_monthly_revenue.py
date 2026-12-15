from datetime import date, datetime
from decimal import Decimal

import pytest

from ml_module.research_monthly_revenue import RevenueObservation, revenue_features, revenue_features_with_freshness


def obs(period, value, available="2024-12-01T12:00:00+08:00", announced="2024-11-30"):
    return RevenueObservation(period, Decimal(value), date.fromisoformat(announced), datetime.fromisoformat(available), "source")


def test_acceleration_uses_previous_month_yoy_and_year_boundary():
    rows = [obs("2024-01", "120"), obs("2023-12", "80"), obs("2023-01", "100"), obs("2022-12", "100")]
    out = revenue_features(rows, datetime.fromisoformat("2024-12-02T12:00:00+08:00"))
    assert out["revenue_yoy"] == Decimal("0.2")
    assert out["revenue_yoy_acceleration"] == Decimal("0.4")


def test_future_observation_and_same_day_announcement_excluded():
    rows = [obs("2024-01", "100"), obs("2024-02", "110", "2024-12-02T10:00:00+08:00", "2024-12-02")]
    assert revenue_features(rows, datetime.fromisoformat("2024-12-02T12:00:00+08:00")) == {}
    assert revenue_features(rows, datetime.fromisoformat("2024-12-03T12:00:00+08:00"))["revenue_mom"] == Decimal("0.1")
    assert revenue_features(rows, datetime.fromisoformat("2024-11-30T12:00:00+08:00")) == {}


def test_asof_revisions_and_conflicts():
    rows = [obs("2024-01", "100"), obs("2024-02", "110"),
            obs("2024-02", "120", "2024-12-03T12:00:00+08:00")]
    assert revenue_features(rows, datetime.fromisoformat("2024-12-02T12:00:00+08:00"))["revenue_mom"] == Decimal("0.1")
    assert revenue_features(rows, datetime.fromisoformat("2024-12-04T12:00:00+08:00"))["revenue_mom"] == Decimal("0.2")
    rows.append(obs("2024-02", "130", "2024-12-03T12:00:00+08:00"))
    with pytest.raises(ValueError, match="conflicting"):
        revenue_features(rows, datetime.fromisoformat("2024-12-04T12:00:00+08:00"))


def test_freshness_is_explicit_and_future_version_cannot_change_past():
    rows = [obs("2024-01", "100"), obs("2024-02", "110")]
    cutoff = datetime.fromisoformat("2024-12-02T12:00:00+08:00")
    fresh = revenue_features_with_freshness(rows, cutoff, max_age_months=10)
    assert fresh['age_months'] == 10 and fresh['values']['revenue_mom'] == Decimal('0.1')
    stale = revenue_features_with_freshness(rows, cutoff, max_age_months=9)
    assert stale['status'] == 'stale' and stale['values'] == {}
    future = obs("2024-03", "999", "2024-12-03T12:00:00+08:00")
    assert revenue_features_with_freshness(rows + [future], cutoff, max_age_months=10) == fresh
    with pytest.raises(ValueError):
        revenue_features_with_freshness(rows, cutoff, max_age_months=0)
