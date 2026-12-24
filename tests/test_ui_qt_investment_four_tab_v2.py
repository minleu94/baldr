from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from app_module.dtos.portfolio_dtos import PortfolioDTO, PositionDTO
from app_module.watchlist_review_state import (
    WatchlistReviewSnapshot,
    WatchlistReviewSnapshotRow,
    WatchlistReviewSourceIdentity,
    WatchlistReviewState,
)
from tests.test_ui_qt_portfolio_view import (
    FakeConfig,
    FakePortfolioService,
    app,
    make_portfolio_view,
)
from tests.test_ui_qt_watchlist_layout import _ReviewSnapshotService, _review_snapshot_row
from ui_qt.views.portfolio_view import PortfolioView
from ui_qt.views.watchlist_product_layout import WatchlistProductLayout
from ui_qt.views.watchlist_view import WatchlistView
from ui_qt.widgets.portfolio_bars import PortfolioWeightChart


def _position(code: str, name: str, pnl: Decimal | None) -> PositionDTO:
    return PositionDTO(
        position_id=f"pos-{code}",
        portfolio_id="default",
        stock_code=code,
        stock_name=name,
        quantity=1000,
        average_cost=Decimal("100.00"),
        current_price=None if pnl is None else Decimal("100.00") + (pnl / Decimal("1000")),
        invested_amount=Decimal("100000.00"),
        unrealized_pnl=pnl,
        unrealized_pnl_pct=None if pnl is None else pnl / Decimal("100000.00"),
        realized_pnl=Decimal("0"),
        quote_data_date="2026-11-20" if pnl is not None else None,
        quote_freshness_status="current" if pnl is not None else "missing",
        is_holding=True,
    )


def test_v2_section_tabs_move_stress_to_positions_and_scope_paper_health(tmp_path: Path):
    assert "stress" in PortfolioView._V2_SECTION_TAB_KEYS["positions"]
    assert "stress" not in PortfolioView._V2_SECTION_TAB_KEYS["paper"]

    view = make_portfolio_view(tmp_path)
    view.show()
    view._toggle_advanced_portfolio(True)

    assert view.select_v2_section("positions") is True
    app().processEvents()
    assert view.paper_health_group.isVisible() is False

    assert view.select_v2_section("paper") is True
    app().processEvents()
    assert view.paper_health_group.isVisible() is False
    assert view._set_portfolio_detail_tab("paper_health") is True
    app().processEvents()
    assert view.paper_health_group.isVisible() is True
    view.close()


def test_positions_flat_filter_and_inspector_record_trade_button(tmp_path: Path, monkeypatch):
    service = FakePortfolioService(FakeConfig(tmp_path))
    positions = [
        _position("2330", "台積電", Decimal("10000")),
        _position("2317", "鴻海", Decimal("-5000")),
        _position("2454", "聯發科", Decimal("0")),
        _position("3008", "大立光", None),
        replace(_position("1101", "台泥", Decimal("0")), quote_freshness_status="stale"),
    ]
    service.get_portfolio = lambda _pid="default": PortfolioDTO(
        portfolio_id="default",
        portfolio_name="手動測試帳",
        total_positions=5,
        active_positions=5,
        positions=positions,
        total_invested_amount=500000.0,
        total_realized_pnl=0.0,
    )
    view = make_portfolio_view(tmp_path, portfolio_service=service)
    view.show()
    view._load_positions_table()
    app().processEvents()

    assert "flat" in view._positions_filter_buttons
    assert view.inspector_record_trade_btn.isEnabled() is False

    view._set_positions_filter_mode("flat")
    app().processEvents()
    hidden = [view.positions_table.isRowHidden(r) for r in range(5)]
    assert hidden == [True, True, False, True, True]
    assert "1/5" in view.positions_filter_count_label.text()
    assert view.positions_missing_quote_banner.isVisible() is True
    assert "2 檔" in view.positions_missing_quote_label.text()
    view.positions_missing_quote_btn.click()
    app().processEvents()
    assert [view.positions_table.isRowHidden(r) for r in range(5)] == [True, True, True, False, False]
    view.positions_missing_quote_btn.click()
    app().processEvents()
    assert [view.positions_table.isRowHidden(r) for r in range(5)] == [False, False, False, False, False]
    view._set_positions_filter_mode("unknown")
    assert not view.positions_table.isRowHidden(4)
    view._set_positions_filter_mode("flat")

    view.positions_table.selectRow(2)
    view._on_position_selected(view.positions_model.index(2, 0))
    app().processEvents()
    assert view.selected_stock_code == "2454"
    assert view.inspector_record_trade_btn.isEnabled() is True

    called: list[str] = []

    class PreviewTradeDialog:
        def __init__(self, _service, _parent):
            self.code_input = SimpleNamespace(setText=called.append)

        def _auto_query_stock_name(self):
            return None

        def exec(self):
            return QDialog.Rejected

    monkeypatch.setattr("ui_qt.views.portfolio_view.AddTradeDialog", PreviewTradeDialog)
    view._clear_trade_history_filter()
    assert "2454" in view.inspector_stock_title.text()
    view.inspector_record_trade_btn.click()
    assert called == ["2454"]
    view.selected_stock_code = "2330"
    view.inspector_record_trade_btn.click()
    assert called == ["2454", "2454"]
    view.close()


def test_holding_click_keeps_preview_wide_and_returns_to_narrow_list(tmp_path):
    config = FakeConfig(tmp_path)
    config.db_file = tmp_path / "market.db"
    view = make_portfolio_view(tmp_path, portfolio_service=FakePortfolioService(config))
    preview = view.holding_market_preview
    assert preview is not None
    try:
        view.resize(1150, 800)
        view.select_v2_section("positions")
        view.show()
        view._load_positions_table()
        app().processEvents()

        def click_position(row: int) -> None:
            index = view.positions_model.index(row, 0)
            table = view.positions_table
            table.scrollTo(index)
            QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=table.visualRect(index).center())
            app().processEvents()

        overview_width = view.portfolio_visual_strip.width()
        click_position(0)
        assert "2330" in view.inspector_stock_title.text()
        assert view.manual_positions_list_panel.isVisible()
        assert abs(view.portfolio_visual_strip.width() - overview_width) <= 24
        assert view.selected_stock_inspector_card.width() >= 390
        assert preview.width() >= 320
        assert view._inspector_metric_values["shares"].mapTo(
            view.selected_stock_inspector_card, view._inspector_metric_values["shares"].rect().bottomLeft()
        ).y() < preview.mapTo(view.selected_stock_inspector_card, preview.rect().topLeft()).y()
        click_position(1)
        assert "2317" in view.inspector_stock_title.text()

        view.resize(780, 760)
        app().processEvents()
        assert view._holding_back_button.isVisible()
        view._holding_back_button.click()
        app().processEvents()
        assert view.positions_table.isVisible()
        assert not view.selected_stock_inspector_card.isVisible()
        click_position(1)
        assert view._holding_back_button.isVisible()
        assert preview.width() >= 320
    finally:
        view.close()


def test_watchlist_pending_observation_button_saves_pending_state(tmp_path: Path):
    _app = QApplication.instance() or app()
    identity = WatchlistReviewSourceIdentity(stock_code="2330", item_sha256="a" * 64)
    snapshot_row = WatchlistReviewSnapshotRow(
        position=0,
        stock_code="2330",
        stock_name="台積電",
        added_at="2026-11-20T09:00:00+08:00",
        source="recommendation",
        notes="測試理由",
        tags=(),
        source_id="rec-1",
        decision_identity=None,
        research_bookmark=None,
        source_identity=identity,
        review_status="confirmed",
    )
    snapshot = WatchlistReviewSnapshot(status="ready", rows=(snapshot_row,), revision=3)
    review_state = WatchlistReviewState(
        source_identity=identity,
        state="confirmed",
        reason="測試理由",
        revision=3,
        writable=True,
    )
    saved_calls = []

    service = MagicMock()
    service.get_stocks.return_value = [
        {
            "證券代號": "2330",
            "證券名稱": "台積電",
            "加入時間": "2026-11-20 09:00:00",
            "source": "recommendation",
            "source_id": "rec-1",
            "備註": "測試理由",
            "review_source_identity": identity,
        }
    ]
    service.get_review_snapshot.return_value = snapshot
    service.get_review_state.return_value = review_state
    service.save_review_state.side_effect = (
        lambda code, *, sourcepins, state, reason, expected_revision: (
            saved_calls.append((code, state, reason, expected_revision))
            or WatchlistReviewState(
                source_identity=sourcepins,
                state=state,
                reason=reason,
                revision=4,
                writable=True,
            )
        )
    )

    view = WatchlistView(service, config=SimpleNamespace(output_root=tmp_path))
    view._review_snapshot = snapshot
    row_data = service.get_stocks.return_value[0]
    view._selected_watchlist_row = lambda: (row_data, "2330")
    view._render_observation(row_data)

    assert view.pending_observation_button.isEnabled() is True
    assert view.confirm_observation_button.isChecked() is True
    assert view.pending_observation_button.isChecked() is False

    successful_save = service.save_review_state.side_effect
    service.save_review_state.side_effect = RuntimeError("revision changed")
    view.pending_observation_button.click()
    assert view.confirm_observation_button.isChecked()
    assert not view.pending_observation_button.isChecked()
    service.save_review_state.side_effect = successful_save

    view.pending_observation_button.click()
    assert saved_calls == [("2330", "pending", "測試理由", 3)]
    view.close()


def test_portfolio_weight_chart_shows_largest_gap_insight():
    _app = QApplication.instance() or app()
    chart = PortfolioWeightChart("實際與參考權重", "橫條為實際，短線為參考目標")
    chart.set_rows(
        [
            ("杉禾電子", 3800, 3500),
            ("青港材料", 2400, 3000),
            ("遠岫工業", 1800, None),
        ]
    )
    assert chart.weight_axis.isHidden() is False
    assert "0%、50%、100%" in chart.weight_axis.accessibleName()
    assert chart.insight_label.isHidden() is False
    assert "青港材料" in chart.insight_label.text()
    assert "6.00 個百分點" in chart.insight_label.text()

    chart.set_rows([("遠岫工業", 1800, None)])
    assert chart.insight_label.isHidden() is True
    chart.close()


def test_product_watchlist_combines_section_search_and_same_snapshot_status(tmp_path, monkeypatch):
    application = app()
    monkeypatch.setattr(
        "ui_qt.views.watchlist_view.UniverseService",
        lambda _config: SimpleNamespace(list_watchlists=lambda: []),
    )
    monkeypatch.setattr("ui_qt.widgets.portfolio_visual_strip.WatchlistVisualStrip.update_from_stocks", MagicMock())
    rows = (
        _review_snapshot_row(0, "2330", "result-a", "confirmed", "a"),
        _review_snapshot_row(1, "2330", "result-b", "pending", "b"),
        _review_snapshot_row(2, "2454", "", "pending", "c"),
    )
    service = _ReviewSnapshotService(WatchlistReviewSnapshot(status="loaded", rows=rows, revision=5))
    view = WatchlistView(service, config=SimpleNamespace(output_root=tmp_path))
    adapter = WatchlistProductLayout(view)
    try:
        assert adapter.install()
        view.show()
        assert adapter.select_section("candidates")
        application.processEvents()
        assert [adapter.section_tabs.tabText(i) for i in range(adapter.section_tabs.count())] == [
            "全部股票", "純自選", "候選池", "代碼清單", "研究收藏",
        ]
        assert not view.selected_stock_preview_card.isVisible()
        # 此案例驗證選列與私人狀態；保存摘要 worker 由分析導覽測試覆蓋。
        monkeypatch.setattr(view, "_request_stock_summary", MagicMock())
        view.analysis_service.list_saved_sources = MagicMock()
        service.get_review_state.reset_mock()
        frame = view.stocks_model.getDataFrame()
        legacy_row = next(i for i, row in frame.iterrows() if row["證券代號"] == "2454")
        pending_row = next(i for i, row in frame.iterrows() if row["source_id"] == "result-b")
        view.stocks_table.selectRow(int(legacy_row))
        view.stocks_table.selectRow(int(pending_row))
        application.processEvents()
        view.analysis_service.list_saved_sources.assert_not_called()
        service.get_review_state.assert_not_called()
        assert view.selected_stock_preview_card.isVisible()
        assert not view.saved_codes_panel.isVisible()
        observation_button = view.selected_stock_preview_card.findChild(QPushButton, "watchlistOpenObservationButton")
        assert observation_button is not None and observation_button.isVisible()
        observation_button.click()
        service.get_review_state.assert_called_once_with("2330", rows[1].source_identity)
        observation_dialog = view.findChild(QDialog, "watchlistObservationDialog")
        assert observation_dialog is not None and observation_dialog.isVisible()
        assert observation_dialog.isAncestorOf(view.observation_group)
        observation_dialog.close()
        assert "整份觀察清單保存為選股清單" in [
            action.text() for action in view.candidate_ops_button.menu().actions()
        ]
        view.candidate_search_input.setText("2330")
        view.review_filter_buttons["pending"].click()
        frame = view.stocks_model.getDataFrame()
        assert [
            row["source_id"] for i, row in frame.iterrows() if not view.stocks_table.isRowHidden(int(i))
        ] == ["result-b"]
        assert "3 筆名單列／2 檔不同代號" in view.stats_label.text()
        assert view.candidate_counts_label.text() == "本頁總數 3／目前可見 1／已選 1"
        assert adapter.select_section("saved_codes")
        assert not view.selected_stock_preview_card.isVisible()
        assert view.saved_codes_panel.isVisible()
    finally:
        view.close()
