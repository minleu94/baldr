"""自選、每日名單及研究時間軸的選取脈絡。"""
from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import QApplication, QWidget

from ui_qt.views.daily_recommendation_list import DailyRecommendationList
from ui_qt.views.watchlist_view import WatchlistView
from ui_qt.views.watchlist_product_layout import WatchlistProductLayout
from ui_qt.views.research_timeline_view import ResearchTimelineView
from tests.test_ui_qt_watchlist_pilot1 import _MutableWatchlistService, _sample_rows


class _Preview(QWidget):
    researchRequested = Signal(str)

    def __init__(self, _config=None, parent=None):
        super().__init__(parent)
        self.codes = []
        self.closed = False

    def set_stock(self, code):
        self.codes.append(code)

    def begin_shutdown(self):
        self.closed = True


def test_watchlist_preview_tracks_real_row_and_clear():
    app = QApplication.instance() or QApplication([])
    view = WatchlistView(_MutableWatchlistService(_sample_rows(2)), config=None)
    preview = _Preview()
    view.current_stock_preview = preview
    view._current_stock_preview_code = ""
    try:
        view.stocks_table.selectRow(0)
        app.processEvents()
        first = str(view.stocks_model.getDataFrame().iloc[0]["證券代號"])
        assert preview.codes[-1] == first
        calls = len(preview.codes)
        view._update_selected_stock_preview(view.stocks_model.getDataFrame().iloc[0])
        assert len(preview.codes) == calls
        view.stocks_table.clearSelection()
        app.processEvents()
        assert preview.codes[-1] == ""
    finally:
        view.begin_shutdown()
        assert preview.closed
        view.close()


def test_all_sources_visible_and_manual_filter_is_reversible():
    app = QApplication.instance() or QApplication([])
    view = WatchlistView(_MutableWatchlistService(_sample_rows(4)), config=None)
    adapter = WatchlistProductLayout(view)
    try:
        assert adapter.install()
        assert adapter._active_section == "pure_self"
        assert adapter.select_section("all")
        assert all(not view.stocks_table.isRowHidden(i) for i in range(4))
        assert adapter.select_section("pure_self")
        frame = view.stocks_model.getDataFrame()
        visible_codes = {
            str(frame.iloc[i]["證券代號"])
            for i in range(len(frame))
            if not view.stocks_table.isRowHidden(i)
        }
        assert visible_codes == {"2300", "2302"}
        assert adapter.select_section("all")
        assert all(not view.stocks_table.isRowHidden(i) for i in range(4))
        assert view.stocks_model.rowCount() == 4
    finally:
        view.begin_shutdown()
        view.close()
        app.processEvents()


def test_group_change_keeps_filter_sort_and_never_restores_other_group():
    class Groups(_MutableWatchlistService):
        def list_watchlists(self):
            return [
                {"watchlist_id": "default", "name": "預設", "item_count": 1},
                {"watchlist_id": "g2", "name": "第二組", "item_count": 1},
            ]

        def get_stocks(self, watchlist_id="default", **_kwargs):
            code = "2330" if watchlist_id == "default" else "2331"
            return [{"stock_code": code, "stock_name": "測試", "source": "manual"}]

    app = QApplication.instance() or QApplication([])
    view = WatchlistView(Groups([]), config=None)
    adapter = WatchlistProductLayout(view)
    try:
        assert adapter.install()
        assert adapter.select_section("all")
        view.candidate_search_input.setText("233")
        view.stocks_table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        view.stocks_table.selectRow(0)
        view._on_group_sidebar_changed(1)
        app.processEvents()
        assert view._active_watchlist_id == "g2"
        assert adapter._active_section == "all"
        assert view.candidate_search_input.text() == "233"
        assert view.stocks_table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.DescendingOrder
        assert str(view.stocks_model.getDataFrame().iloc[0]["證券代號"]) == "2331"
        assert not view.stocks_table.selectionModel().selectedRows()
    finally:
        view.begin_shutdown()
        view.close()


def test_daily_preview_respects_sort_filter_and_keeps_original_result(tmp_path, monkeypatch):
    import ui_qt.widgets.research_digest as digest

    monkeypatch.setattr(digest, "StockPreview", _Preview)
    app = QApplication.instance() or QApplication([])
    view = DailyRecommendationList(tmp_path)
    view._result_id = "saved-result-1"
    original = []
    view.openResultRequested.connect(original.append)
    view._populate_table_rows([
        {"證券代號": "2330", "證券名稱": "甲", "收盤價": 5, "總分": 1, "推薦理由": "甲"},
        {"證券代號": "1101", "證券名稱": "乙", "收盤價": 6, "總分": 2, "推薦理由": "乙"},
    ])
    try:
        view.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        view.table.setCurrentIndex(view.table.model().index(0, 0))
        app.processEvents()
        assert view.stock_preview.codes[-1] == "1101"
        view._open_result()
        assert original == ["saved-result-1"]
        view._apply_filter("不符合")
        app.processEvents()
        assert view.stock_preview.codes[-1] == ""
    finally:
        view.close()


def test_timeline_next_previous_keeps_selected_original_identity():
    app = QApplication.instance() or QApplication([])
    view = ResearchTimelineView(SimpleNamespace(), auto_refresh=False)
    from app_module.research_timeline_dtos import ResearchTimelineEntry
    entries = tuple(ResearchTimelineEntry(
        kind="manual", record_id=str(i), recorded_at="2026-01-01T12:00:00",
        text="筆記", reference=SimpleNamespace(), stock_code="2330",
    ) for i in range(3))
    try:
        view._entries = entries
        view._render_entries()
        view.next_entry_button.click()
        assert view.selected_entry is entries[1]
        view.previous_entry_button.click()
        assert view.selected_entry is entries[0]
        view.same_stock_button.click()
        assert view.stock_filter.text() == "2330"
        assert all(e.stock_code == "2330" for e in view._filtered_entries())
    finally:
        view.request_close()
        view.close()
        app.processEvents()


def test_position_trade_shortcut_rejects_stale_selection():
    from ui_qt.views.portfolio_view import PortfolioView

    calls = []
    host = SimpleNamespace(
        selected_stock_code="2330",
        _selected_position_for_current_row=lambda: SimpleNamespace(stock_code="2317"),
        _v2_workspace_mounted=True,
        trade_filter_input=SimpleNamespace(setText=lambda code: calls.append(("filter", code))),
        _apply_trade_history_filter=lambda: calls.append(("load",)),
        _set_portfolio_detail_tab=lambda name: calls.append(("tab", name)),
    )
    PortfolioView._show_selected_stock_trades(host)
    assert calls == []
    host._selected_position_for_current_row = lambda: SimpleNamespace(stock_code="2330")
    PortfolioView._show_selected_stock_trades(host)
    assert calls == [("filter", "2330"), ("load",), ("tab", "transactions")]
