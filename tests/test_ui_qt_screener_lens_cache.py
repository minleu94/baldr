"""已完成組合沿同一真實來源返回原頁、原選股與捲動位置。"""

from __future__ import annotations

from datetime import datetime, timedelta
import sqlite3
import time

from PySide6.QtWidgets import QApplication

from app_module.daily_market_technical_universe_v4_producer import (
    DailyMarketTechnicalUniverseV4ProductionRequest,
    produce_daily_market_technical_universe_v4,
)
from app_module.daily_market_technical_universe_v4_store import DailyMarketTechnicalUniverseV4Cohort
from app_module.rule_research_sample_capture import ResearchCaptureWriteScope
from tests.test_daily_market_technical_universe_v4_bookmark import (
    _DECISION_DATE, _STOCK_CODES, _TAIPEI, _write_synthetic_source,
)
from ui_qt.views.daily_market_technical_universe_v4_view import DailyMarketTechnicalUniverseV4View


def _wait(app: QApplication, predicate) -> None:
    deadline = time.monotonic() + 90
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    assert predicate()
    app.processEvents()


def test_real_same_source_lens_cache_restores_selection_and_scroll(tmp_path, monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    database = tmp_path / "prices.sqlite"
    _write_synthetic_source(database)
    with sqlite3.connect(database) as connection:
        for day_offset in range(1, 6):
            day = (_DECISION_DATE - timedelta(days=day_offset)).isoformat()
            connection.execute(
                'UPDATE daily_prices SET 開盤價=?, 最高價=?, 最低價=?, 收盤價=? WHERE 日期=?',
                ("80", "81", "79", "80", day),
            )
        connection.execute(
            'UPDATE daily_prices SET 開盤價=?, 最高價=?, 最低價=?, 收盤價=? WHERE 日期=?',
            ("400", "401", "399", "400", _DECISION_DATE.isoformat()),
        )
    scope = ResearchCaptureWriteScope(tmp_path / "research", database)
    store_root = scope.root / "technical-universe"
    cohort = DailyMarketTechnicalUniverseV4Cohort.create(
        universe_id="lens-cache-fixture", population_version="v1",
        decision_date=_DECISION_DATE, raw_stock_codes=_STOCK_CODES,
    )
    produced = produce_daily_market_technical_universe_v4(
        DailyMarketTechnicalUniverseV4ProductionRequest(
            source_database=database, cohort=cohort,
            decision_cutoff=datetime(2026, 10, 6, 16, 0, tzinfo=_TAIPEI),
            store_output_root=store_root, research_scope=scope,
        )
    )
    assert produced.status == "complete"
    view = DailyMarketTechnicalUniverseV4View(store_root)
    view.resize(900, 500)
    view.show()
    try:
        view.refresh_sources()
        _wait(app, lambda: view._worker is None)
        index = next(i for i in range(view.sources.count())
                     if getattr(view.sources.itemData(i), "source_status", None) == "complete")
        view.sources.setCurrentIndex(index)
        view.load_selected()
        _wait(app, lambda: view._worker is None and view.current_query is not None)
        from tests.test_ui_qt_unified_screener_workspace import _workspace
        import ui_qt.views.daily_market_technical_universe_v4_view as view_module

        class Calendar:
            def __init__(self, **_kwargs):
                pass

            def read_operation(self, **_kwargs):
                return self

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def is_official_trading_day(self, day):
                return day.weekday() < 5, "fixture_calendar"

        class Cleanup:
            def addWidget(self, _widget):
                pass

        monkeypatch.setattr(view_module, "OfficialTradingCalendar", Calendar)
        host, workspace, pages = _workspace(Cleanup())
        pages[2].addTab(view, "技術母體")
        host.main_splitter.resize(1000, 700)
        host.main_splitter.show()
        workspace.sync_sources()
        assert workspace.select_widget(view)
        workspace._select_lens("all")
        assert workspace.combined_panel.prepare_button.isVisible()
        real_policy = view_module.owner_t_plus_one_cutoff
        def missing_calendar(*_args, **_kwargs):
            raise ValueError("owner_t_plus_one_calendar_unknown")
        monkeypatch.setattr(view_module, "owner_t_plus_one_cutoff", missing_calendar)
        workspace.combined_panel.prepare_button.click()
        _wait(app, lambda: view._worker is None and workspace.combined_panel.prepare_button.isEnabled())
        assert workspace.combined_panel.model.rowCount() == 0
        assert "無法核對下一交易日" in workspace.combined_panel.status.text()
        monkeypatch.setattr(view_module, "owner_t_plus_one_cutoff", real_policy)
        workspace.combined_panel.prepare_button.click()
        _wait(app, lambda: view._worker is None and workspace._combined_projection is not None)
        batch = view.screener_lens_cached_results()
        assert batch is not None and len(batch) == 3
        assert batch[0].source.availability_basis == "owner_t_plus_one"
        assert batch[0].source.decision_date == "2026-10-07"
        expected = {row.stock_code for result in batch for row in result.candidates if row.truth == "match"}
        projection = workspace._combined_projection
        assert projection is not None
        assert {row.stock_code for row in projection.candidates} == expected
        for row in projection.candidates:
            assert row.hit_count == sum(any(candidate.stock_code == row.stock_code and candidate.truth == "match"
                                            for candidate in result.candidates) for result in batch)
        assert "Owner 核准 T+1" in workspace.combined_panel.status.text()
        assert workspace.combined_panel.model.rowCount() == len(_STOCK_CODES)
        workspace.combined_panel.table.setFixedHeight(64)
        selected_row = workspace.combined_panel.model.rowCount() - 1
        workspace.combined_panel.table.selectRow(selected_row)
        app.processEvents()
        combined_bar = workspace.combined_panel.table.verticalScrollBar()
        combined_bar.setValue(combined_bar.maximum())
        combined_position = combined_bar.value()
        assert combined_position > 0
        workspace.combined_panel.lens_buttons.itemAt(0).widget().click()
        assert workspace.result_pages.currentWidget() is workspace.scroll
        workspace._select_lens("all")
        app.processEvents()
        assert workspace.combined_panel.table.currentIndex().row() == selected_row
        assert workspace.combined_panel.table.verticalScrollBar().value() == combined_position
        pages[2].removeTab(pages[2].indexOf(view))
        view.setParent(None)
        view.resize(900, 500)
        view.show()
        app.processEvents()
        host.main_splitter.close()
        assert view.apply_condition_recipe("ma5_20_golden_cross")
        view.apply_query()
        _wait(app, lambda: view._worker is None and not view._condition_recipe_dirty)
        assert view.screener_workflow_lens_count("ma5_20_golden_cross") == len(_STOCK_CODES)
        original_page = view.current_page
        original_query = view.current_query
        view.table.setFixedHeight(64)
        view.table.selectRow(2)
        app.processEvents()
        assert view._selected_row().stock_code == _STOCK_CODES[2]
        bar = view.table.verticalScrollBar()
        bar.setValue(bar.maximum())
        position = bar.value()
        assert position > 0
        assert view.apply_condition_recipe("kd_golden_cross")
        view.apply_query()
        _wait(app, lambda: view._worker is None and not view._condition_recipe_dirty)
        monkeypatch.setattr(view, "_start", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("不應查詢")))
        assert view.screener_workflow_select_cached_lens("ma5_20_golden_cross")
        app.processEvents()
        assert view.current_query == original_query
        assert view.current_page is original_page
        assert view._selected_row().stock_code == _STOCK_CODES[2]
        assert view.table.verticalScrollBar().value() == position
    finally:
        view.begin_shutdown()
        view.close()
        app.processEvents()
