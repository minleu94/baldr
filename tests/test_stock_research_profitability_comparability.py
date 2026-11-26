from dataclasses import replace
from decimal import Decimal

import pytest

from app_module.stock_research_report_dtos import StockFundamentalObservationDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO
from ui_qt.widgets.stock_research_deep_visuals import (
    extract_profitability_series, _profitability_axis_range, _profitability_points_connectable,
)


def _item(name, raw_value, **changes):
    row = StockFundamentalObservationDTO(
        kind="statement_item", label=name, metric_name="income_statement:年初累計:" + name,
        period="2026-Q2", value=Decimal(raw_value), unit="TWD", source_id="official",
        source_version="v1", quality="observed", period_basis="year_to_date_cumulative",
        basis_verified=True, available_at="2026-08-14T09:00:00+08:00",
    )
    return replace(row, **changes)


def test_compatible_statement_metrics_preserve_decimal_and_units():
    rows = (_item("營業收入", "100000"), _item("營業毛利", "25", unit="千元"),
            _item("基本每股盈餘", "2.125", unit="TWD/share"))
    result = extract_profitability_series(rows, as_of="2026-08-15")
    assert len(result) == 1
    assert result[0].gross_margin == Decimal("25")
    assert result[0].eps == Decimal("2.125")
    assert result[0].basis_label == "年初累計"


@pytest.mark.parametrize("changes", [
    {"quality": "degraded"}, {"source_id": "other"}, {"source_version": "v2"},
    {"unit": "unknown"}, {"basis_verified": False}, {"period_basis": "unknown"},
    {"available_at": ""}, {"available_at": "2026-08-16"},
    {"available_at": "2026-08-15T18:00:00+00:00"},
    {"available_at": "2026-08-15T09:00:00"},
    {"available_at": "2026-06-29"},
    {"period": "2026-Q4"},
    {"observed_at": "2026-08-16T09:00:00+08:00"}, {"value": Decimal("NaN")},
])
def test_incompatible_statement_values_do_not_produce_margin(changes):
    rows = (_item("營業收入", "100"), _item("營業毛利", "25", **changes))
    result = extract_profitability_series(rows, as_of="2026-08-15")
    assert not result or result[0].gross_margin is None


def test_unknown_sql_and_conflicting_duplicates_never_supply_ratios():
    raw = ({"period": "2026-Q2", "item_name": "營業收入", "value": 100},
           {"period": "2026-Q2", "item_name": "營業毛利", "value": 25})
    assert extract_profitability_series((), raw, as_of="2026-08-15") == ()
    rows = (_item("營業收入", "100"), _item("營業毛利", "25"), _item("營業毛利", "50"))
    assert extract_profitability_series(rows, as_of="2026-08-15") == ()
    assert extract_profitability_series(rows, as_of="") == ()


@pytest.mark.parametrize("basis", ["quarterly", "single_quarter"])
def test_verified_single_quarter_bases_remain_usable(basis):
    rows = (_item("營業收入", "100", metric_name="營業收入", period_basis=basis),
            _item("營業毛利", "30", metric_name="營業毛利", period_basis=basis),
            _item("基本每股盈餘", "1.25", metric_name="基本每股盈餘", period_basis=basis, unit="元/股"))
    result = extract_profitability_series(rows, as_of="2026-08-15")
    assert len(result) == 1 and result[0].gross_margin == Decimal("30")
    assert result[0].eps == Decimal("1.25")


def test_period_end_and_cross_period_version_do_not_join_chart():
    earlier = (_item("營業收入", "100", period="2026-Q1"),
               _item("營業毛利", "20", period="2026-Q1"))
    later = (_item("營業收入", "200", source_version="v2"),
             _item("營業毛利", "60", source_version="v2"))
    result = extract_profitability_series(earlier + later, as_of="2026-08-15")
    assert [point.period for point in result] == ["2026-Q1", "2026-Q2"]
    assert [point.source_version for point in result] == ["v1", "v2"]
    assert not _profitability_points_connectable(*result)
    assert _profitability_points_connectable(result[0], replace(result[1], source_version="v1"))
    assert extract_profitability_series(tuple(replace(item, period_basis="period_end") for item in later), as_of="2026-08-15") == ()


def test_latest_verified_period_remains_in_dashboard_kpi():
    from PySide6.QtWidgets import QApplication, QFrame, QLabel
    from ui_qt.widgets.stock_research_deep_visuals import FundamentalDeepDashboardWidget, ProfitabilityChartWidget

    app = QApplication.instance() or QApplication([])
    rows = (_item("營業收入", "100", period="2026-Q1"),
            _item("營業毛利", "20", period="2026-Q1"),
            _item("營業收入", "200", source_version="v2"),
            _item("營業毛利", "60", source_version="v2"))
    widget = FundamentalDeepDashboardWidget(fundamentals=rows, valuations=(), as_of="2026-08-15")
    card = widget.findChild(QFrame, "fundamentalKpiMargin")
    assert "30.0%" in [label.text() for label in card.findChildren(QLabel)]
    chart = widget.findChild(ProfitabilityChartWidget)
    assert len(chart._points) == 2
    assert "v1" in chart.toolTip() and "v2" in chart.toolTip()
    widget.close()


@pytest.mark.parametrize("values,expected", [
    ([-30.0, -10.0], (-35.0, 0.0)),
    ([-20.0, 30.0], (-25.0, 35.0)),
    ([10.0, 20.0], (0.0, 25.0)),
])
def test_profitability_axis_covers_positive_and_negative_values(values, expected):
    assert _profitability_axis_range(values) == expected


def test_extreme_finite_profitability_does_not_render_an_invalid_axis():
    from PySide6.QtWidgets import QApplication
    from ui_qt.widgets.stock_research_deep_visuals import ProfitabilityChartWidget, ProfitabilityPoint

    app = QApplication.instance() or QApplication([])
    assert _profitability_axis_range([-1e308, 1e308]) is None
    points = (
        ProfitabilityPoint("2026-Q1", "歷季財報", Decimal("-1e308"), None, None, None),
        ProfitabilityPoint("2026-Q2", "歷季財報", Decimal("1e308"), None, None, None),
    )
    chart = ProfitabilityChartWidget(points)
    chart.resize(400, 180)
    chart.show()
    app.processEvents()
    assert not chart.grab().isNull()
    assert chart._points == points
    chart.set_points((replace(points[0], gross_margin=Decimal("1e1000")),))
    app.processEvents()
    assert not chart.grab().isNull()
    chart.close()


def test_dashboard_switches_verified_bases_and_retains_latest_kpi():
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton
    from ui_qt.widgets.stock_research_deep_visuals import FundamentalDeepDashboardWidget, ProfitabilityChartWidget

    app = QApplication.instance() or QApplication([])
    ytd = (_item("營業收入", "100"), _item("營業毛利", "20"))
    quarter = (_item("營業收入", "100", metric_name="營業收入", period_basis="single_quarter"),
               _item("營業毛利", "30", metric_name="營業毛利", period_basis="single_quarter"))
    widget = FundamentalDeepDashboardWidget(fundamentals=ytd + quarter, valuations=(), as_of="2026-08-15")
    toggle = widget.findChild(QPushButton, "fundamentalProfitabilityBasisToggle")
    chart = widget.findChild(ProfitabilityChartWidget)
    assert not toggle.isHidden()
    assert chart._points[0].gross_margin == Decimal("30")
    toggle.click()
    assert chart._points[0].gross_margin == Decimal("20")
    labels = [label.text() for label in widget.findChildren(QLabel)]
    assert any("2026-Q2" in text and ("年初累計" in text or "歷季財報" in text) for text in labels)
    widget.close()

    single = FundamentalDeepDashboardWidget(fundamentals=ytd, valuations=(), as_of="2026-08-15")
    assert single.findChild(QPushButton, "fundamentalProfitabilityBasisToggle").isHidden()
    assert single.findChild(ProfitabilityChartWidget)._points[0].basis_label == "年初累計"
    single.close()


def test_report_passes_its_as_of_to_dashboard(monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QWidget
    from ui_qt.views.stock_research_report_view import StockResearchReportView

    app = QApplication.instance() or QApplication([])
    captured = []

    def dashboard(**kwargs):
        captured.append(kwargs["as_of"])
        return QWidget()

    monkeypatch.setattr("ui_qt.views.stock_research_report_view.FundamentalDeepDashboardWidget", dashboard)
    view = StockResearchReportView(SimpleNamespace())
    view._render_fundamental(StockResearchReportDTO(
        stock_code="2330", as_of="2026-08-15", fundamentals=(_item("營業收入", "100"),),
    ))
    assert captured == ["2026-08-15"]
    view.close()


def test_live_statement_candidates_remain_inspectable_as_unverified_raw_values():
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QLabel, QTableView
    from ui_qt.views.stock_research_report_view import StockResearchReportView

    app = QApplication.instance() or QApplication([])
    candidate = {"period": "2026-Q2", "item_name": "營業收入", "value": 123,
                 "source": "candidate-a", "quality": "degraded", "available_date": "2026-08-14"}
    service = SimpleNamespace(_read_fundamentals_history_candidate_unqualified=lambda *_args, **_kwargs: {
        "statement_items": (candidate,), "monthly_revenues": (),
    })
    view = StockResearchReportView(service)
    view._render_fundamental(StockResearchReportDTO(stock_code="2330", as_of="2026-08-15"))
    table = view.findChild(QTableView, "fundamentalCandidateStatementTable")
    assert table is not None and table.model().rowCount() == 1
    values = [str(table.model().index(0, col).data()) for col in range(6)]
    assert values == ["2026-Q2", "營業收入", "123", "candidate-a", "degraded", "2026-08-14"]
    assert any("來源單位與期間基礎未由此查詢核實" in label.text() for label in view.findChildren(QLabel))
    view.close()
