"""驗證 price_tab.py 可不依賴 StockResearchReportView 獨立渲染價格與技術分頁。"""

from __future__ import annotations

from decimal import Decimal
import subprocess
import sys

from PySide6.QtWidgets import QApplication, QLabel, QTableView, QVBoxLayout, QWidget

from app_module.chart_viewport_state import ChartViewportState
from app_module.stock_research_report_dtos import (
    StockPricePointDTO,
    StockResearchReportDTO,
)
from ui_qt.widgets.stock_price_chart import StockPriceChartWidget


def _app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    assert isinstance(instance, QApplication)
    return instance


def test_price_tab_has_no_reverse_view_import() -> None:
    code = (
        "import sys; "
        "import ui_qt.views.stock_research.price_tab as mod; "
        "assert 'ui_qt.views.stock_research_report_view' not in sys.modules; "
        "assert hasattr(mod, 'render_price_tab')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_render_price_tab_standalone() -> None:
    _app()
    from ui_qt.views.stock_research.price_tab import render_price_tab

    host = QWidget()
    layout = QVBoxLayout(host)
    report = StockResearchReportDTO(
        stock_code="2330",
        as_of="2026-09-04",
        price_points=(
            StockPricePointDTO(
                data_date="2026-09-03",
                open_price=Decimal("100"),
                high_price=Decimal("102"),
                low_price=Decimal("99"),
                close_price=Decimal("101"),
                volume=1000,
                source_id="sqlite.daily_prices",
                quality="observed",
            ),
            StockPricePointDTO(
                data_date="2026-09-04",
                open_price=Decimal("101"),
                high_price=Decimal("103"),
                low_price=Decimal("100"),
                close_price=Decimal("102"),
                change=Decimal("1"),
                volume=1200,
                source_id="sqlite.daily_prices",
                quality="observed",
            ),
        ),
    )
    vp = ChartViewportState()
    result = render_price_tab(
        layout,
        report,
        chart_parent=host,
        host_width=900,
        heading_widget=QLabel("價格與技術指標"),
        expected_stock_code="2330",
        cutoff_date="2026-09-04",
        expected_source_context=None,
        marker_candidates=(),
        marker_identities=(),
        extension=None,
        chart_history_error="",
        chart_history_worker_active=False,
        selected_price_window="6M",
        viewport=vp,
        render_serial=1,
        chart_widget_cls=StockPriceChartWidget,
        is_current_chart=lambda c: True,
        is_closing=lambda: False,
        is_external_link_current=lambda _s, _c: True,
        on_chart_created=lambda _c: None,
        on_chart_invalidated=lambda: None,
        on_select_window=lambda _w: None,
        on_start_history_read=lambda _r, _d: None,
        on_sync_date=lambda _c, _d: None,
        on_open_expanded_window=lambda *_args: None,
    )
    assert isinstance(result.chart_widget, StockPriceChartWidget)
    assert host.findChild(QTableView, "stockResearchPriceHistoryTable") is not None
