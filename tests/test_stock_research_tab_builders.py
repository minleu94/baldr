"""驗證個股研究報告分頁建構器可不依賴 StockResearchReportView 獨立渲染。"""

from __future__ import annotations

from decimal import Decimal
import subprocess
import sys

from PySide6.QtWidgets import QApplication, QLabel, QTableView, QVBoxLayout, QWidget

from app_module.stock_research_report_dtos import (
    StockFundamentalObservationDTO,
    StockPositionSnapshotDTO,
    StockResearchReportDTO,
)


def _app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    assert isinstance(instance, QApplication)
    return instance


def test_tab_builders_have_no_reverse_view_import() -> None:
    code = (
        "import sys; "
        "import ui_qt.views.stock_research.tab_primitives; "
        "import ui_qt.views.stock_research.position_tab; "
        "import ui_qt.views.stock_research.fundamental_tab; "
        "assert 'ui_qt.views.stock_research_report_view' not in sys.modules"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_render_position_tab_standalone_with_holding_and_missing() -> None:
    _app()
    from ui_qt.views.stock_research.position_tab import render_position_tab

    host_empty = QWidget()
    layout_empty = QVBoxLayout(host_empty)
    render_position_tab(layout_empty, None)
    assert layout_empty.count() >= 2

    host_pos = QWidget()
    layout_pos = QVBoxLayout(host_pos)
    pos = StockPositionSnapshotDTO(
        is_holding=True,
        position_as_of="2026-09-04",
        quantity=Decimal("1000"),
        average_cost=Decimal("500"),
        current_price=Decimal("550"),
        unrealized_pnl=Decimal("50000"),
        unrealized_pnl_pct=Decimal("0.10"),
        health_status="healthy",
        exit_status="available",
    )
    render_position_tab(layout_pos, pos)
    pnl_label = host_pos.findChild(QLabel, "stockPositionSummaryValue_pnl")
    assert pnl_label is not None
    assert "50,000.00" in pnl_label.text()


def test_render_fundamental_tab_standalone() -> None:
    _app()
    from ui_qt.views.stock_research.fundamental_tab import render_fundamental_tab

    host = QWidget()
    layout = QVBoxLayout(host)
    report = StockResearchReportDTO(
        stock_code="2330",
        as_of="2026-09-04",
        fundamentals=(
            StockFundamentalObservationDTO(
                kind="monthly_revenue",
                label="月營收",
                period="2026-08",
                as_of_date="2026-08-31",
                announced_date="2026-09-10",
                available_at="2026-09-10",
                value=Decimal("250000"),
                unit="千元",
                quality="observed",
            ),
        ),
    )
    render_fundamental_tab(
        layout,
        report,
        parent=host,
        saved_snapshot_only=True,
        saved_projection_snapshot=None,
        service=None,
    )
    assert host.findChild(QTableView, "fundamentalMonthlyRevenueTable") is not None
