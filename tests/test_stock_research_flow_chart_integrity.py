"""籌碼圖只對完整欄位及連續資料顯示合計和累積值。"""

from decimal import Decimal

from PySide6.QtWidgets import QApplication

from ui_qt.widgets.stock_research_deep_visuals import SynchronizedFlowsChartWidget


def test_institutional_total_and_cumulative_do_not_fill_missing_values() -> None:
    app = QApplication.instance() or QApplication([])
    chart = SynchronizedFlowsChartWidget(
        price_points=(), credit_rows=(),
        inst_rows=(
            {"decision_date": "2026-12-01", "foreign_investor_net": 1000, "investment_trust_net": 2000, "dealer_net": 3000},
            {"decision_date": "2026-12-02", "foreign_investor_net": 1000, "investment_trust_net": 2000, "dealer_net": None},
            {"decision_date": "2026-12-03", "foreign_investor_net": 1000, "investment_trust_net": 2000, "dealer_net": 3000},
        ),
    )
    try:
        assert chart._total_inst_values() == [Decimal("6000"), None, Decimal("6000")]
        chart.set_inst_mode("cumulative")
        assert chart._active_inst_values()[1] == [Decimal("6000"), None, None]
        assert chart._foreign_cum == (Decimal("1000"), Decimal("2000"), Decimal("3000"))
    finally:
        chart.close()
        app.processEvents()
