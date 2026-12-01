"""月營收圖的逐筆來源、版本與品質比較守衛。"""
from dataclasses import replace
from decimal import Decimal

import pytest

from app_module.stock_research_report_dtos import StockFundamentalObservationDTO
from ui_qt.widgets.stock_research_deep_visuals import extract_monthly_revenue_series


def _observation(period, value, **changes):
    point = StockFundamentalObservationDTO(
        kind="monthly_revenue", label="營收", metric_name="revenue", period=period,
        value=Decimal(value), unit="TWD", source_id="source-a", source_version="v1",
        quality="observed", period_basis="monthly_flow", basis_verified=True, available_at="2026-10-20",
    )
    return replace(point, **changes)


def test_monthly_growth_uses_decimal_for_compatible_observations():
    points, _ = extract_monthly_revenue_series((
        _observation("2025-10", "50"), _observation("2026-09", "100"),
        _observation("2026-10", "200.0001"),
    ), as_of="2026-11-01")
    assert points[-1].mom_pct == Decimal("100.000100")
    assert points[-1].yoy_pct == Decimal("300.000200")
    assert points[-1].source_id == "source-a"


@pytest.mark.parametrize("changes", [
    {"source_id": "source-b"}, {"source_version": "v2"},
    {"source_version": ""}, {"quality": "degraded"}, {"quality": ""},
    {"period_basis": "unknown"}, {"basis_verified": False},
])
def test_monthly_growth_rejects_unverified_comparability(changes):
    points, _ = extract_monthly_revenue_series((
        _observation("2026-09", "100"), _observation("2026-10", "200", **changes),
    ), as_of="2026-11-01")
    assert points[-1].mom_pct is None
    assert points[-1].source_id == changes.get("source_id", "source-a")


def test_candidate_sql_rows_do_not_claim_verified_basis_or_growth():
    points, _ = extract_monthly_revenue_series((), (
        {"period": "2026-09", "revenue": 100, "source": "a", "source_version": "v1", "quality": "observed"},
        {"period": "2026-10", "revenue": 200, "source": "b", "source_version": "v2", "quality": "degraded"},
    ), as_of="2026-11-01")
    assert points == ()


def test_conflicting_same_period_cannot_supply_comparison():
    points, _ = extract_monthly_revenue_series((
        _observation("2026-09", "100"), _observation("2026-09", "101"),
        _observation("2026-10", "200"),
    ), as_of="2026-11-01")
    assert [point.period for point in points] == ["2026-10"]
    assert points[0].mom_pct is None


@pytest.mark.parametrize("changes", [
    {"available_at": ""}, {"available_at": "2026-11-02"},
    {"available_at": "2026-10-20", "observed_at": "2026-11-02T01:00:00+08:00"},
    {"unit": "未知"}, {"quality": "degraded"},
])
def test_latest_unverified_observation_is_not_charted(changes):
    points, _ = extract_monthly_revenue_series((
        _observation("2026-09", "100"), _observation("2026-10", "200", **changes),
    ), as_of="2026-11-01")
    assert [point.period for point in points] == ["2026-09"]


@pytest.mark.parametrize("period", ["2026-00", "2026-13", "2026-aa"])
def test_invalid_month_is_not_displayed(period):
    points, _ = extract_monthly_revenue_series((_observation(period, "200"),), as_of="2026-11-01")
    assert points == ()


def test_same_report_comparators_are_aligned_and_not_overwritten_by_sql():
    source = "official.issuer.quanta.monthly_sales.2382.2026"
    common = {"source_id": source, "unit": "百萬元（TWD）"}
    current = _observation("2026-10", "200", **common)
    previous = _observation("2026-09", "100", metric_name="previous_month_revenue", **common)
    prior_year = _observation("2025-10", "50", metric_name="previous_year_revenue", **common)
    points, _ = extract_monthly_revenue_series((current, previous, prior_year), (
        {"period": "2026-09", "revenue": 999, "source": "other", "quality": "degraded"},
    ), as_of="2026-11-01")
    assert len(points) == 1 and points[0].value == Decimal("200000000")
    assert points[0].mom_pct == Decimal("100") and points[0].yoy_pct == Decimal("300")
    wrong_period = replace(prior_year, period="2025-09")
    points, _ = extract_monthly_revenue_series((current, previous, wrong_period), as_of="2026-11-01")
    assert points[0].yoy_pct is None


def test_formal_same_report_prior_year_comparator_has_prior_period():
    current = _observation("2026-10", "200")
    comparator = _observation("2025-10", "100", metric_name="revenue_yoy_comparator")
    points, _ = extract_monthly_revenue_series((current, comparator), as_of="2026-11-01")
    assert len(points) == 1 and points[0].yoy_pct == Decimal("100")
    points, _ = extract_monthly_revenue_series((current, replace(comparator, source_id="other")), as_of="2026-11-01")
    assert points[0].yoy_pct is None


def test_current_observed_timestamp_is_usable_within_report_date():
    points, _ = extract_monthly_revenue_series((
        _observation("2026-09", "100", available_at="", observed_at="2026-10-20T12:00:00+08:00"),
        _observation("2026-10", "200", available_at="", observed_at="2026-10-20T12:00:00+08:00"),
    ), as_of="2026-10-20")
    assert points[-1].mom_pct == Decimal("100")


def test_twelve_observed_months_with_gap_are_not_called_latest_twelve_months():
    from PySide6.QtWidgets import QApplication, QLabel
    from ui_qt.widgets.stock_research_deep_visuals import FundamentalDeepDashboardWidget
    app = QApplication.instance() or QApplication([])
    periods = [f'2025-{month:02d}' for month in range(1, 13) if month != 6] + ['2026-01']
    widget = FundamentalDeepDashboardWidget(
        fundamentals=tuple(_observation(period, '100') for period in periods),
        valuations=(), as_of='2026-11-01',
    )
    try:
        texts = '\n'.join(label.text() for label in widget.findChildren(QLabel))
        assert '已觀測 12 月合計營收' in texts
        assert '近 12 月累計營收' not in texts
    finally:
        widget.close()
        app.processEvents()


def test_degraded_competing_source_cannot_choose_a_single_latest_value():
    points, _ = extract_monthly_revenue_series((
        _observation('2026-10', '100'),
        _observation('2026-10', '200', source_id='other', quality='degraded'),
    ), as_of='2026-11-01')
    assert points == ()


@pytest.mark.parametrize('latest_rows', [
    (_observation('2026-10', '200', quality='degraded'),),
    (_observation('2026-10', '200'), _observation('2026-10', '210', source_id='other')),
])
def test_excluded_later_month_is_explained_in_visible_kpi(latest_rows):
    from PySide6.QtWidgets import QApplication, QLabel
    from ui_qt.widgets.stock_research_deep_visuals import FundamentalDeepDashboardWidget, MonthlyRevenueDualChartWidget
    app = QApplication.instance() or QApplication([])
    widget = FundamentalDeepDashboardWidget(
        fundamentals=(_observation('2026-09', '100'), *latest_rows), valuations=(), as_of='2026-11-01',
    )
    widget.show()
    app.processEvents()
    try:
        text = '\n'.join(label.text() for label in widget.findChildren(QLabel) if label.isVisibleTo(widget))
        assert '最近已核月營收 2026-09' in text
        assert '另有未納入資料' in text and '原表核對' in text
        chart = widget.findChild(MonthlyRevenueDualChartWidget)
        assert [point.period for point in chart._points] == ['2026-09']
    finally:
        widget.close()
        app.processEvents()


def test_older_conflict_does_not_hide_later_nonconflicting_data():
    points, _ = extract_monthly_revenue_series((
        _observation('2026-08', '50'), _observation('2026-08', '51'),
        _observation('2026-09', '100'), _observation('2026-10', '200'),
    ), as_of='2026-11-01')
    assert [point.period for point in points] == ['2026-09', '2026-10']
    assert points[0].mom_pct is None and points[1].mom_pct == Decimal('100')


@pytest.mark.parametrize('changes', [
    {'source_id': ''}, {'source_id': '  '}, {'source_version': ''}, {'source_version': '  '},
])
def test_single_month_without_identifiable_source_or_version_is_not_verified(changes):
    points, _ = extract_monthly_revenue_series(
        (_observation('2026-10', '200', **changes),), as_of='2026-11-01'
    )
    assert points == ()


def test_future_competing_revision_does_not_change_as_of_chart_or_warning():
    from PySide6.QtWidgets import QApplication, QLabel
    from ui_qt.widgets.stock_research_deep_visuals import FundamentalDeepDashboardWidget

    app = QApplication.instance() or QApplication([])
    original = _observation('2026-10', '100')
    later = _observation('2026-10', '200', source_id='other', quality='degraded',
                         available_at='2026-11-02')
    expected, _ = extract_monthly_revenue_series((original,), as_of='2026-11-01')
    actual, _ = extract_monthly_revenue_series((original, later), as_of='2026-11-01')
    assert actual == expected and actual[0].value == Decimal('100')
    widget = FundamentalDeepDashboardWidget(fundamentals=(original, later), valuations=(), as_of='2026-11-01')
    try:
        labels = '\n'.join(label.text() for label in widget.findChildren(QLabel))
        assert '最近已核月營收 2026-10' in labels
        assert '另有未納入資料' not in labels
    finally:
        widget.close()
        app.processEvents()


def test_within_cutoff_degraded_conflict_still_vetoes_and_warns():
    from PySide6.QtWidgets import QApplication, QLabel
    from ui_qt.widgets.stock_research_deep_visuals import FundamentalDeepDashboardWidget

    app = QApplication.instance() or QApplication([])
    rows = (_observation('2026-10', '100'),
            _observation('2026-10', '200', source_id='other', quality='degraded'))
    assert extract_monthly_revenue_series(rows, as_of='2026-11-01')[0] == ()
    widget = FundamentalDeepDashboardWidget(fundamentals=rows, valuations=(), as_of='2026-11-01')
    try:
        labels = '\n'.join(label.text() for label in widget.findChildren(QLabel))
        assert '資料衝突' in labels and '另有未納入資料' in labels
    finally:
        widget.close()
        app.processEvents()


def test_revenue_lines_require_consecutive_months_and_compatible_provenance():
    from ui_qt.widgets.stock_research_deep_visuals import MonthlyRevenuePoint, _revenue_points_connectable

    first = MonthlyRevenuePoint('2026-09', Decimal('100'), 'TWD', '', 'official', None, Decimal('10'),
                                'v1', 'observed', 'monthly_flow', True)
    next_month = replace(first, period='2026-10')
    assert _revenue_points_connectable(first, next_month)
    assert not _revenue_points_connectable(first, replace(next_month, period='2026-11'))
    assert not _revenue_points_connectable(first, replace(next_month, source_id='other'))
    assert not _revenue_points_connectable(first, replace(next_month, source_version='v2'))
    assert not _revenue_points_connectable(first, replace(next_month, quality='degraded'))


@pytest.mark.parametrize('amount,yoy', [
    (Decimal('1e1000'), Decimal('10')),
    (Decimal('100'), Decimal('1e1000')),
    (Decimal('100'), Decimal('-1e308')),
])
def test_revenue_extreme_values_render_safely_without_changing_decimal(amount, yoy):
    from PySide6.QtWidgets import QApplication
    from ui_qt.widgets.stock_research_deep_visuals import MonthlyRevenuePoint, MonthlyRevenueDualChartWidget, _revenue_chart_values

    app = QApplication.instance() or QApplication([])
    first = MonthlyRevenuePoint('2026-09', amount, 'TWD', '', 'official', None, yoy,
                                'v1', 'observed', 'monthly_flow', True)
    second = replace(first, period='2026-10', yoy_pct=Decimal('1e308'))
    points = (first, second)
    assert _revenue_chart_values(points) is None
    chart = MonthlyRevenueDualChartWidget(points)
    chart.resize(450, 220)
    chart.show()
    app.processEvents()
    assert not chart.grab().isNull()
    assert chart._points == points and chart._points[0].value == amount and chart._points[0].yoy_pct == yoy
    chart.close()


def test_mops_normalizer_v2_monthly_and_same_report_yoy_comparator_are_comparable():
    from PySide6.QtWidgets import QApplication, QFrame, QLabel
    from ui_qt.widgets.stock_research_deep_visuals import FundamentalDeepDashboardWidget

    h = "a" * 64
    raw_09 = f"mops-static-snapshot.v2:twse:2026-09:body_completed_at:2026-10-28T23:14:26+00:00:sha256:{h}"
    raw_10 = f"mops-static-snapshot.v2:twse:2026-10:body_completed_at:2026-11-30T02:04:42+00:00:sha256:{h}"
    ver_09 = f"mops-current-revenue-normalizer.v2:twse:2026-09:raw:{raw_09}:derived:sha256:{h}"
    ver_10 = f"mops-current-revenue-normalizer.v2:twse:2026-10:raw:{raw_10}:derived:sha256:{h}"
    yoy_10 = f"mops-current-revenue-yoy-comparator.v1:twse:2025-10:from:2026-10:raw:{raw_10}:derived:sha256:{h}"

    rows = (
        _observation("2026-09", "100", source_id="sqlite.fundamental_current_observations", source_version=ver_09),
        _observation("2026-10", "200", source_id="sqlite.fundamental_current_observations", source_version=ver_10),
        _observation(
            "2025-10", "50", metric_name="revenue_yoy_comparator",
            source_id="sqlite.fundamental_current_observations", source_version=yoy_10,
        ),
    )
    points, _ = extract_monthly_revenue_series(rows, as_of="2026-12-01")
    assert len(points) == 2
    assert points[1].mom_pct == Decimal("100")
    assert points[1].yoy_pct == Decimal("300")

    # 來源期間不符時，不可使用該同比對照列
    wrong_from = replace(
        rows[2],
        source_version=f"mops-current-revenue-yoy-comparator.v1:twse:2025-10:from:2026-09:raw:{raw_10}:derived:sha256:{h}",
    )
    bad_pts, _ = extract_monthly_revenue_series((rows[0], rows[1], wrong_from), as_of="2026-12-01")
    assert bad_pts[1].yoy_pct is None

    csv_comparator = replace(rows[2], source_version=f"{yoy_10}:verified-csv-sha256:{h}")
    csv_pts, _ = extract_monthly_revenue_series((*rows[:2], csv_comparator), as_of="2026-12-01")
    assert csv_pts[1].yoy_pct == Decimal("300")

    wrong_raw_period = replace(rows[1], source_version=ver_10.replace(raw_10, raw_09))
    wrong_pts, _ = extract_monthly_revenue_series((rows[0], wrong_raw_period), as_of="2026-12-01")
    assert wrong_pts[1].mom_pct is None

    app = QApplication.instance() or QApplication([])
    widget = FundamentalDeepDashboardWidget(fundamentals=rows, valuations=(), as_of="2026-12-01")
    c2 = widget.findChild(QFrame, "fundamentalKpiCumRev")
    texts = "\n".join(lbl.text() for lbl in c2.findChildren(QLabel))
    assert "已觀測 2 月合計營收" in texts
    assert "未提供" not in texts
    widget.close()
    app.processEvents()
