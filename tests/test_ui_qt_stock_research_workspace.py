"""個股研究內嵌、頁面重用、返回與合作式關閉的回歸。"""

from __future__ import annotations

import time
from types import SimpleNamespace

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget, QWidget

from app_module.research_session import ResearchSessionStore, ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO
from ui_qt.main import MainWindow
from ui_qt.views.stock_research_workspace import StockResearchWorkspace


class _ReadService:
    def read_report(self, stock_code, **_kwargs):
        return StockResearchReportDTO(stock_code=stock_code)


def _wait_idle(app, workspace):
    deadline = time.monotonic() + 3
    while workspace.is_busy() and time.monotonic() < deadline:
        app.processEvents()
        QTest.qWait(10)
    app.processEvents()
    assert not workspace.is_busy()


def test_report_tab_switch_does_not_serialize_report(monkeypatch):
    app = QApplication.instance() or QApplication([])
    workspace = StockResearchWorkspace(_ReadService())
    report_view = workspace.report_view
    context = ResearchStockContextDTO(
        stock_code="2330", source_kind="explicit_latest_stock_research",
    )
    workspace.content_stack.setCurrentWidget(workspace.general_report_page)
    workspace.report_tabs.setCurrentWidget(report_view)
    report_view.context = context
    report_view._active_code = context.stock_code
    report_view._loaded_report = StockResearchReportDTO(stock_code=context.stock_code)
    report_view._loaded_context_identity = report_view._context_identity(context, context.stock_code)
    report_view._completed_report_request_id = report_view._request_id

    def unexpected_snapshot():
        raise AssertionError("切換分頁不應封裝整份報告")

    monkeypatch.setattr(report_view, "get_loaded_report_snapshot", unexpected_snapshot)
    workspace._sync_product_action_state()
    for index in (1, 3, 0):
        report_view.tabs.setCurrentIndex(index)
    assert workspace.favorite_action.isEnabled()
    assert workspace.prepare_backtest_action.isEnabled()
    workspace.close()
    assert app is not None


def test_main_route_reuses_embedded_page_and_returns_current_stock():
    app = QApplication.instance() or QApplication([])

    class Harness(MainWindow):
        def __init__(self):
            QMainWindow.__init__(self)

    window = Harness()
    window.stock_research_report_service = _ReadService()
    window.research_session_store = ResearchSessionStore()
    workspace = StockResearchWorkspace(window.stock_research_report_service)
    window.stock_research_workspace = workspace
    source = QWidget()
    stack = QStackedWidget(window)
    stack.addWidget(source)
    stack.addWidget(workspace)
    window.setCentralWidget(stack)
    window.workspace_stack = stack
    window.workspace_widgets = {"stock_research": workspace, "watchlist": source}
    selected = []
    window.watchlist_view = SimpleNamespace(select_stock=lambda code, _result: selected.append(code))
    workspace.returnRequested.connect(window._return_from_stock_research_report)
    window.show()
    context = ResearchStockContextDTO(stock_code="2330", source_workspace="watchlist")
    window._open_stock_research_context(context)
    _wait_idle(app, workspace)
    assert stack.currentWidget() is workspace
    assert workspace.window() is window
    assert not workspace.isWindow()
    workspace.report_view.set_stock_codes(("2330", "1101"))
    workspace.report_view._step_stock(1)
    _wait_idle(app, workspace)
    workspace.report_view.return_button.click()
    assert stack.currentWidget() is source
    assert selected == ["1101"]
    assert not workspace.report_view._closing
    window._open_stock_research_context(context)
    _wait_idle(app, workspace)
    assert window.stock_research_workspace is workspace
    assert workspace.report_view._loaded_report.stock_code == "2330"
    assert stack.count() == 2
    workspace.request_close()
    window.hide()
    window.deleteLater()
    app.processEvents()


def test_embedded_shutdown_cancels_report_and_journey_even_when_report_busy():
    calls = []
    workspace = SimpleNamespace(
        report_view=SimpleNamespace(request_close=lambda: calls.append("report") or False),
        journey_view=SimpleNamespace(request_close=lambda: calls.append("journey") or True),
        report_notes_widget=None,
    )
    assert StockResearchWorkspace.request_close(workspace) is False
    assert calls == ["report", "journey"]


def test_status_strip_returns_only_the_exact_saved_price_context():
    context = ResearchStockContextDTO(
        stock_code="8933", source_kind="technical_price_saved_source",
        source_workspace="recommendation", source_snapshot_hash="a" * 64,
    )
    origin = object()
    returned = []
    messages = []
    host = SimpleNamespace(
        _coerce_stock_research_context=lambda value: value,
        stock_research_workspace=SimpleNamespace(
            price_research_context=context,
            price_research_view=SimpleNamespace(_origin_selection=origin),
        ),
        _return_from_price_stock_research=returned.append,
        statusBar=lambda: SimpleNamespace(showMessage=messages.append),
    )
    MainWindow._return_to_research_source(host, context)
    assert returned == [origin] and not messages
    stale = ResearchStockContextDTO(
        stock_code="8933", source_kind="technical_price_saved_source",
        source_workspace="recommendation", source_snapshot_hash="b" * 64,
    )
    MainWindow._return_to_research_source(host, stale)
    assert returned == [origin] and "原價格來源身份不可用" in messages[-1]


def test_workspace_actions_use_clear_labels_with_accessible_names():
    app = QApplication.instance() or QApplication([])
    workspace = StockResearchWorkspace(_ReadService())
    assert workspace.favorite_action.text() == "加入自選"
    assert workspace.favorite_action.accessibleName() == "加入純自選"
    assert workspace.price_comparison_action.text() == "加入比較"
    assert workspace.price_comparison_action.accessibleName() == "加入來源內比較"
    assert workspace.prepare_backtest_action.text() == "準備回測"
    assert workspace.prepare_backtest_action.accessibleName() == "以目前一般個股報告準備回測"
    workspace.deleteLater()
    app.processEvents()
