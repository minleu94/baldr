from __future__ import annotations

from datetime import date
from dataclasses import replace
from types import SimpleNamespace
import threading
import time
from unittest.mock import MagicMock

import pandas as pd
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTabWidget, QWidget, QMessageBox

from app_module.dtos.market_loop_dtos import ScreeningResultDTO
from app_module.screening_service import ScreeningService, StrengthBoardSnapshotDTO
from ui_qt.views.market_analysis_workspace import MarketAnalysisWorkspace
from ui_qt.views.market_strength_board_view import MarketStrengthBoardView


@pytest.fixture
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _sample_snapshot(period: str = "day") -> StrengthBoardSnapshotDTO:
    eff = date(2026, 11, 23)
    return StrengthBoardSnapshotDTO(
        period=period,
        top_n=30,
        strong_stocks=ScreeningResultDTO(
            result_kind="stocks",
            direction="strong",
            period=period,
            decision_date=eff,
            effective_date=eff,
            quality="observed",
            eligible_universe_size=1979,
            rows=(
                {"排名": 1, "證券代號": "2330", "證券名稱": "台積電", "收盤價": 1000.0, "漲幅%": 4.2, "成交量變化率%": 120.0, "評分": "Top 99%", "推薦理由": "放量上漲"},
                {"排名": 2, "證券代號": "2454", "證券名稱": "聯發科", "收盤價": 1200.0, "漲幅%": 2.5, "成交量變化率%": 40.0, "評分": "Top 95%", "推薦理由": "均線多頭"},
            ),
        ),
        weak_stocks=ScreeningResultDTO(
            result_kind="stocks",
            direction="weak",
            period=period,
            decision_date=eff,
            effective_date=eff,
            quality="observed",
            eligible_universe_size=1979,
            rows=(
                {"排名": 1, "證券代號": "2317", "證券名稱": "鴻海", "收盤價": 150.0, "漲幅%": -5.4, "成交量變化率%": -20.0, "評分": "Bottom 2%", "推薦理由": "跌破月線"},
            ),
        ),
        strong_industries=ScreeningResultDTO(
            result_kind="industries",
            direction="strong",
            period=period,
            decision_date=eff,
            effective_date=eff,
            quality="degraded",
            eligible_universe_size=30,
            rows=(
                {"排名": 1, "產業名稱": "食品工業", "指數名稱": "食品類指數", "產業層級": "leaf", "5日超額%": "5.94", "20日超額%": "14.30", "5日覆蓋率%": "100.00", "20日覆蓋率%": "100.00", "代表股票代號": "1235, 1232", "代表股票名稱": "興泰, 大統益", "代表股票": "1235 興泰, 1232 大統益"},
            ),
        ),
        weak_industries=ScreeningResultDTO(
            result_kind="industries",
            direction="weak",
            period=period,
            decision_date=eff,
            effective_date=eff,
            quality="degraded",
            eligible_universe_size=30,
            rows=(
                {"排名": 1, "產業名稱": "電子零組件業", "指數名稱": "電子零組件類指數", "產業層級": "leaf", "5日超額%": "-6.53", "20日超額%": "-18.68", "5日覆蓋率%": "100.00", "20日覆蓋率%": "100.00", "代表股票代號": "2355", "代表股票名稱": "敬鵬", "代表股票": "2355 敬鵬"},
            ),
        ),
    )


def test_screening_service_strength_board_reads_stock_and_industry_sources_once() -> None:
    calls = {"stock_frame": 0, "ind_pair": 0}
    stock_df = pd.DataFrame([
        {"日期": "2026-11-23", "證券代號": "2330", "證券名稱": "台積電", "收盤價": 1000.0, "漲幅%": 3.0},
    ])

    class _Screener:
        def _load_sqlite_recent_stock_prices(self, period: str) -> pd.DataFrame:
            calls["stock_frame"] += 1
            return stock_df

        def _build_stock_screen_from_frame(self, df, period, top_n, min_volume, direction):
            return (
                pd.DataFrame([{"排名": 1, "證券代號": "2330", "證券名稱": "台積電", "收盤價": 1000.0, "漲幅%": 3.0 if direction == "strong" else -3.0}]),
                1,
            )

    class _IndStrength:
        def build_screening_pair(self, *, period: str, top_n: int, decision_date=None):
            calls["ind_pair"] += 1
            empty_s = ScreeningResultDTO(result_kind="industries", direction="strong", period=period, quality="observed")
            empty_w = ScreeningResultDTO(result_kind="industries", direction="weak", period=period, quality="observed")
            return empty_s, empty_w

    service = ScreeningService(
        config=SimpleNamespace(),
        industry_mapper=MagicMock(),
        stock_screener=_Screener(),
        industry_strength_service=_IndStrength(),
    )
    snap = service.get_strength_board_snapshot(period="day", top_n=10)
    assert calls["stock_frame"] == 1
    assert calls["ind_pair"] == 1
    assert snap.strong_stocks.direction == "strong"
    assert snap.weak_stocks.direction == "weak"


def test_sorted_selected_rows_drive_actions_and_industry_representatives(app, monkeypatch) -> None:
    snap = _sample_snapshot()
    industries = replace(snap.strong_industries, rows=(
        dict(snap.strong_industries.rows[0]),
        {"排名": 2, "產業名稱": "半導體", "產業層級": "leaf", "代表股票代號": "2330", "代表股票名稱": "台積電"},
    ))
    snap = replace(snap, strong_industries=industries)
    watchlist = MagicMock()
    view = MarketStrengthBoardView(SimpleNamespace(industry_strength_service=object()), watchlist)
    monkeypatch.setattr(QMessageBox, "information", lambda *_args: None)
    view._apply_snapshot(snap)
    model = view._shared_model
    code_col = model.getVisibleColumns().index("證券代號")
    model.sort(code_col, Qt.SortOrder.DescendingOrder)
    view.shared_table.selectRow(0)
    emitted = []
    view.stockResearchRequested.connect(emitted.append)
    view._open_active_row_research()
    view._add_selected_to_watchlist()
    assert emitted[-1].stock_code == "2454"
    watchlist.add_stock.assert_called_once_with("2454", "聯發科")
    view.search_input.setText("2330")
    view._open_active_row_research()
    assert emitted[-1].stock_code == "2330"
    view.search_input.clear()
    view.set_active_board("strong_industries")
    model = view._shared_model
    col = model.getVisibleColumns().index("排名")
    model.sort(col, Qt.SortOrder.DescendingOrder)
    view.shared_table.setCurrentIndex(model.index(0, 0))
    view._open_active_row_research()
    assert emitted[-1].stock_code == "2330"
    view.search_input.setText("半導體")
    assert view._shared_model.getDataFrame().iloc[0]["排名"] == 2
    view.close()


def test_weak_signed_values_and_board_dates(app) -> None:
    snap = _sample_snapshot()
    rows = tuple({"排名": i + 1, "證券代號": str(i), "證券名稱": "測試", "漲幅%": value}
                 for i, value in enumerate((2.5, 0, -2.5, None)))
    snap = replace(snap, weak_stocks=replace(snap.weak_stocks, rows=rows),
                   strong_industries=replace(snap.strong_industries, effective_date=date(2026, 11, 19)),
                   weak_industries=replace(snap.weak_industries, effective_date=None))
    view = MarketStrengthBoardView(SimpleNamespace(industry_strength_service=object()))
    view._apply_snapshot(snap)
    assert [slot["val"].text() for slot in view.podium_cards["weak_stocks"]._slots[:4]] == ["+2.50%", "+0.00%", "-2.50%", "未知"]
    assert "2026-11-19" in view.status_badge.text()
    assert "未核驗" in view.status_badge.text()
    view.set_active_board("strong_industries")
    assert "2026-11-19" in view.shared_table_title.text()
    view.set_active_board("weak_industries")
    assert "未核驗" in view.shared_table_title.text()
    view.close()


def test_cached_period_invalidates_late_success_and_error(app) -> None:
    day, week = _sample_snapshot("day"), _sample_snapshot("week")
    view = MarketStrengthBoardView(SimpleNamespace(industry_strength_service=object()))
    view._cache["day"] = day
    view._period = "week"
    view._request_id = 7
    worker = MagicMock()
    view._on_period_changed("day")
    view._on_loaded(week, 7, worker, "week")
    view._on_error("舊錯誤", 7, worker, "week")
    assert "本日" in view.status_badge.text()
    assert "舊錯誤" not in view.status_badge.text()
    assert view.load_btn.isEnabled()
    view.close()


def test_real_worker_late_week_cannot_replace_cached_day(app) -> None:
    day, week = _sample_snapshot("day"), _sample_snapshot("week")
    started, release = threading.Event(), threading.Event()

    def load(*, period, top_n):
        if period == "week":
            started.set()
            if not release.wait(10):
                raise RuntimeError("測試未釋放週榜")
            return week
        return day

    view = MarketStrengthBoardView(SimpleNamespace(
        industry_strength_service=object(), get_strength_board_snapshot=load,
    ))
    view._cache["day"] = day
    view.load_data_if_needed()
    view.show()
    worker = None
    try:
        view._on_period_changed("week")
        worker = view._worker
        deadline = time.monotonic() + 5
        while not started.is_set() and time.monotonic() < deadline:
            QTest.qWait(10)
        assert started.is_set() and worker is not None and worker.isRunning()
        view._on_period_changed("day")
        assert "本日" in view.status_badge.text()
        import shiboken6

        release.set()
        deadline = time.monotonic() + 5
        while (
            (shiboken6.isValid(worker) and not worker.isFinished())
            or view._worker is worker
        ) and time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(10)
        app.processEvents()
        assert (not shiboken6.isValid(worker) or worker.isFinished()) and worker not in view._retired_workers and view._worker is None
        assert view._period == "day" and view.period_btn_day.isChecked()
        assert "本日" in view.status_badge.text() and "本周" not in view.status_badge.text()
        assert view._current_dtos["strong_stocks"].period == "day"
        assert view.load_btn.isEnabled()
    finally:
        release.set()
        if worker is not None:
            try:
                if worker.isRunning():
                    worker.wait(5000)
            except RuntimeError:
                pass
        view.close()


def test_strength_board_view_renders_filters_and_routes_research(app: QApplication) -> None:
    snap = _sample_snapshot("day")
    screening = SimpleNamespace(
        industry_strength_service=object(),
        get_strength_board_snapshot=lambda **_kwargs: snap,
    )
    view = MarketStrengthBoardView(screening_service=screening)
    view._apply_snapshot(snap)
    view.resize(1280, 800)
    view.show()
    app.processEvents()

    assert "1979" in view.status_badge.text()
    assert "2330 台積電" in view.podium_cards["strong_stocks"]._slots[0]["name"].text()
    assert "2317 鴻海" in view.podium_cards["weak_stocks"]._slots[0]["name"].text()
    assert "食品" in view.podium_cards["strong_industries"]._slots[0]["name"].text()
    assert "電子零組件" in view.podium_cards["weak_industries"]._slots[0]["name"].text()

    # 搜尋篩選同步套用到四張領航卡與共用明細表
    view.search_input.setText("2454")
    assert len(view._display_frames["strong_stocks"]) == 1
    assert len(view._display_frames["weak_stocks"]) == 0
    view.search_input.clear()

    # 點選／切換象限後，共用明細表切換至對應資料集並顯示對應代表股控制項
    view.focus_section("weak_industries")
    assert view._active_board == "weak_industries"
    assert view._board_switch_buttons["weak_industries"].isChecked()
    assert not view.shared_rep_combo.isHidden()

    view.focus_section("strong_stocks")
    assert view._active_board == "strong_stocks"
    assert view._board_switch_buttons["strong_stocks"].isChecked()
    assert view.shared_rep_combo.isHidden()

    emitted = []
    view.stockResearchRequested.connect(emitted.append)
    view._open_active_row_research()
    assert len(emitted) == 1
    assert emitted[0].stock_code == "2330"

    view.set_active_board("strong_industries")
    view._open_active_row_research()
    assert len(emitted) == 2
    assert emitted[1].stock_code == "1235"
    view.close()


def test_market_analysis_workspace_unified_five_pills_and_legacy_route_redirect(app: QApplication) -> None:
    tabs = QTabWidget()
    snap = _sample_snapshot("day")
    board = MarketStrengthBoardView(
        screening_service=SimpleNamespace(
            industry_strength_service=None,
            get_strength_board_snapshot=lambda **_kwargs: snap,
        )
    )
    pages = {
        "summary": QWidget(),
        "index": QWidget(),
        "strength_board": board,
        "cohort": QWidget(),
        "flow": QWidget(),
    }
    for k, w in pages.items():
        tabs.addTab(w, k)
    ws = MarketAnalysisWorkspace(tabs, pages)
    assert list(ws._quick_nav_buttons.keys()) == [
        "summary",
        "index",
        "strength_board",
        "cohort",
        "flow",
    ]
    assert ws.controls_row_widget.isHidden()
    assert ws.subpage_role_label.isHidden()

    assert ws.select_view("weak_industries")
    assert tabs.currentWidget() is board
    assert board._active_board == "weak_industries"
    assert board._board_switch_buttons["weak_industries"].isChecked()


def test_strength_podium_card_supports_keyboard_activation(app: QApplication) -> None:
    from ui_qt.views.market_strength_board_view import _TopFivePodiumCard

    card = _TopFivePodiumCard(
        board_key="strong_stocks",
        title="強勢個股",
        direction="strong",
        entity_kind="stock",
    )
    activated: list[str] = []
    card.activated.connect(activated.append)
    try:
        assert card.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert "強勢個股" in card.accessibleName()
        assert "Enter" in card.accessibleDescription()
        assert ":focus" in card.styleSheet()
        QTest.keyClick(card, Qt.Key.Key_Return)
        QTest.keyClick(card, Qt.Key.Key_Enter)
        QTest.keyClick(card, Qt.Key.Key_Space)
        assert activated == ["strong_stocks", "strong_stocks", "strong_stocks"]
    finally:
        card.close()
