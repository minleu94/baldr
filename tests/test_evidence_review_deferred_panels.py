"""證據覆盤延後建立時仍保留各分頁及首次顯示內容。"""

from PySide6.QtWidgets import QApplication, QLabel, QTableView, QTabWidget, QVBoxLayout, QWidget
from unittest.mock import MagicMock

from ui_qt.views import evidence_review_view as module


def test_deferred_panel_preserves_result_table_row_sizing(monkeypatch):
    app = QApplication.instance() or QApplication([])
    calls = []
    monkeypatch.setattr(module, "ensure_visible_rows", lambda view, rows: calls.append((view, rows)))
    content = QWidget()
    table = QTableView(content)
    QVBoxLayout(content).addWidget(table)
    panel = module._DeferredEvidencePanel(lambda: content)
    assert calls == []
    panel.show()
    app.processEvents()
    assert calls == [(table, 5)]
    panel.hide()
    panel.show()
    app.processEvents()
    assert calls == [(table, 5)]
    panel.close()


def test_deferred_evidence_panels_load_once_when_visible(monkeypatch):
    app = QApplication.instance() or QApplication([])
    created: list[str] = []

    def factory(name):
        def build(*args, **kwargs):
            created.append(name)
            return QLabel(name)
        return build

    for symbol in (
        "DecisionQualityView", "ScheduledEvidenceStatusView", "SignalDecayView",
        "EvidenceOperationsHistoryView", "LiveResearchGapView",
    ):
        monkeypatch.setattr(module, symbol, factory(symbol))

    view = module.EvidenceReviewView(
        forward_performance_widget=QLabel("forward"),
        live_gap_service=object(),
        signal_decay_service=object(),
        decision_quality_service=object(),
        evidence_history_service=object(),
        scheduled_status_service=object(),
        defer_hidden_panels=True,
    )
    assert created == []
    assert [view.tabs.tabText(i) for i in range(view.tabs.count())] == ["今日決策", "歷史驗證", "資料缺口"]
    today = view.tabs.widget(0).findChild(QTabWidget)
    history = view.tabs.widget(1).findChild(QTabWidget)
    assert today is not None and history is not None
    assert [today.tabText(i) for i in range(today.count())] == ["決策品質", "排程狀態"]
    assert [history.tabText(i) for i in range(history.count())] == ["前瞻證據", "訊號衰退", "覆盤歷史"]

    view.show()
    app.processEvents()
    assert created == ["DecisionQualityView"]
    today.setCurrentIndex(1)
    app.processEvents()
    view.tabs.setCurrentIndex(1)
    app.processEvents()
    history.setCurrentIndex(1)
    app.processEvents()
    history.setCurrentIndex(2)
    app.processEvents()
    view.tabs.setCurrentIndex(2)
    app.processEvents()
    assert created == [
        "DecisionQualityView", "ScheduledEvidenceStatusView", "SignalDecayView",
        "EvidenceOperationsHistoryView", "LiveResearchGapView",
    ]
    view.tabs.setCurrentIndex(0)
    app.processEvents()
    assert len(created) == 5
    view.close()


def test_backtest_product_routes_reach_each_deferred_evidence_panel(monkeypatch):
    from data_module.config import TWStockConfig
    from ui_qt.views.backtest_product_layout import BacktestProductLayout
    from ui_qt.views.backtest_view import BacktestView

    app = QApplication.instance() or QApplication([])
    created: list[str] = []

    def factory(name):
        def build(*args, **kwargs):
            created.append(name)
            return QLabel(name)
        return build

    for symbol in (
        "DecisionQualityView", "ScheduledEvidenceStatusView", "SignalDecayView",
        "EvidenceOperationsHistoryView", "LiveResearchGapView",
    ):
        monkeypatch.setattr(module, symbol, factory(symbol))

    view = BacktestView(MagicMock(), config=TWStockConfig(), defer_initial_history_load=True)
    product = BacktestProductLayout(view)
    assert product.install()
    product.set_workspace_section("backtests")
    view.show()
    app.processEvents()
    assert created == []
    expected = {
        "今日決策/決策品質": "DecisionQualityView",
        "今日決策/排程狀態": "ScheduledEvidenceStatusView",
        "歷史驗證/訊號衰退": "SignalDecayView",
        "歷史驗證/覆盤歷史": "EvidenceOperationsHistoryView",
        "資料缺口": "LiveResearchGapView",
    }
    for suffix, name in expected.items():
        key = f"evidence/{suffix}"
        assert key in product._routes
        assert product.select_result(key)
        app.processEvents()
        assert created.count(name) == 1
        assert product._current_route_key() == key
    assert "evidence/歷史驗證/前瞻證據" in product._routes
    view.begin_shutdown()
    view.close()


def test_backtest_product_routes_build_real_evidence_views():
    from time import monotonic

    from PySide6.QtTest import QTest

    from data_module.config import TWStockConfig
    from ui_qt.views.backtest_product_layout import BacktestProductLayout
    from ui_qt.views.backtest_view import BacktestView

    app = QApplication.instance() or QApplication([])
    view = BacktestView(MagicMock(), config=TWStockConfig(), defer_initial_history_load=True)
    product = BacktestProductLayout(view)
    assert product.install()
    product.set_workspace_section("backtests")
    view.show()
    app.processEvents()

    expected = {
        "今日決策/決策品質": module.DecisionQualityView,
        "今日決策/排程狀態": module.ScheduledEvidenceStatusView,
        "歷史驗證/訊號衰退": module.SignalDecayView,
        "歷史驗證/覆盤歷史": module.EvidenceOperationsHistoryView,
        "資料缺口": module.LiveResearchGapView,
    }
    for suffix, view_type in expected.items():
        key = f"evidence/{suffix}"
        assert product.select_result(key)
        app.processEvents()
        assert view.findChild(view_type) is not None
        assert product._current_route_key() == key

    status_view = view.findChild(module.ScheduledEvidenceStatusView)
    assert status_view is not None
    deadline = monotonic() + 10
    while status_view._worker is not None and monotonic() < deadline:
        QTest.qWait(25)
    assert status_view._worker is None
    view.begin_shutdown()
    view.close()
