"""獨立驗證 ui_qt.views.stock_research.flows_tab。"""

from __future__ import annotations

import ast
from pathlib import Path

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from app_module.stock_research_report_dtos import (
    StockFlowObservationDTO,
    StockMetricDTO,
    StockResearchReportDTO,
)
from ui_qt.views.stock_research.flows_tab import (
    flow_dates,
    render_flows_tab,
    render_metric_group,
    render_shareholding_group,
)


def test_flows_tab_does_not_reverse_import_report_view() -> None:
    source = Path("ui_qt/views/stock_research/flows_tab.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert "stock_research_report_view" not in node.module
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "stock_research_report_view" not in alias.name


def test_flow_dates_pairs_latest_date_with_matching_available_at() -> None:
    rows = (
        StockFlowObservationDTO(
            data_date="2026-04-10",
            branch_name="分點甲",
            buy_shares=1000,
            sell_shares=500,
            net_shares=500,
            net_amount_thousand="10.0",
            trade_type="一般",
            quality="available",
            available_at="2026-04-10T18:00:00+08:00",
        ),
        StockFlowObservationDTO(
            data_date="2026-04-09",
            branch_name="分點乙",
            buy_shares=2000,
            sell_shares=1000,
            net_shares=1000,
            net_amount_thousand="20.0",
            trade_type="一般",
            quality="available",
            available_at=None,
        ),
    )
    assert flow_dates(rows) == "資料日 2026-04-10　可得 2026-04-10T18:00:00+08:00"
    assert flow_dates(()) == "無資料"


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


def test_render_flows_tab_standalone_and_lazy_detail_toggle() -> None:
    _ensure_app()
    host = QWidget()
    layout = QVBoxLayout(host)

    metric = StockMetricDTO(
        key="foreign_net",
        label="外資買賣超",
        value_text="1234",
        data_as_of="2026-04-10",
        available_at="2026-04-10T18:00:00+08:00",
        quality="available",
    )
    report = StockResearchReportDTO(
        stock_code="2330",
        stock_name="台積電",
        as_of="2026-04-10",
        institutional=(metric,),
        credit=(),
        shareholding=(),
        flows=(),
        events=(),
    )
    event_calls: list[int] = []

    result = render_flows_tab(
        layout,
        report,
        section_heading=QLabel("籌碼資料與產業事件"),
        parent=host,
        scroll_area=None,
        saved_snapshot_only=True,
        saved_projection_snapshot=None,
        flows_reader=None,
        add_event_table_fn=lambda _layout, events: event_calls.append(len(events)),
    )

    assert result.detail_tabs.count() == 5
    assert not result.flow_details_toggle.isChecked()

    result.flow_details_toggle.setChecked(True)
    result.detail_tabs.setCurrentIndex(4)
    assert event_calls == [0]

    metric_group = render_metric_group("法人資料", (metric,), missing_text="缺資料")
    assert metric_group.title() == "法人資料"

    shareholding_group = render_shareholding_group(())
    assert shareholding_group.title() == "集保股權分散"

    host.close()
    metric_group.close()
    shareholding_group.close()
