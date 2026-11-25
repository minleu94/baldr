"""已完成組合沿同一真實來源返回原頁、原選股與捲動位置。"""

from __future__ import annotations

from datetime import datetime, timedelta
from contextlib import contextmanager
import sqlite3
import time
from types import SimpleNamespace

import pytest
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
from tests.test_daily_market_technical_universe_v4_query import synthetic_full_store, _make_query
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
        connection.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)")
        connection.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (code, "2026-09", "2026-10-05", "degraded" if code == "2382" else "observed", "100", "mops.monthly_revenue_static_snapshot", "v1")
            for code in _STOCK_CODES
        ])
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
        view.table.selectRow(0)
        view.add_selected_to_comparison()
        assert view._comparison_basket[0].row.stock_code == "2382"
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
        monkeypatch.setattr(view_module, "TWStockConfig", lambda: SimpleNamespace(
            db_file=database, official_calendar_cache_path=tmp_path / "calendar.json"))
        host, workspace, pages = _workspace(Cleanup())
        pages[2].addTab(view, "技術母體")
        host.main_splitter.resize(1000, 700)
        host.main_splitter.show()
        workspace.sync_sources()
        assert workspace.select_widget(view)
        assert view.table.isHidden()
        assert view._worker is None
        assert view.screener_workflow_context_snapshot().query_state == "needs_query"
        assert "決策日：未知" in workspace.context_header.date_label.toolTip()
        assert "來源截止日：2026-10-06" in workspace.context_header.date_label.toolTip()
        view.table.setFixedHeight(64)
        view.table.selectRow(1)
        app.processEvents()
        assert view._selected_row().stock_code == "3008"
        view.open_selected_stock()
        assert view._worker is None
        assert "尚未核對" in view.status.text()
        view.table.verticalScrollBar().setValue(1)
        current_scroll = view.table.verticalScrollBar().value()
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
        assert all(result.revenue_quality_filter_applied for result in batch)
        assert view._comparison_basket[0].row.stock_code == "2382"
        assert not view.bookmark_button.isEnabled()
        view.compare_basket()
        assert "未通過目前月營收品質" in view.status.text()
        assert view._worker is None
        view.clear_comparison_basket()
        assert view.bookmark_button.isEnabled()
        assert "決策日：2026-10-07" in workspace.context_header.date_label.toolTip()
        assert "來源截止日：2026-10-06" in workspace.context_header.date_label.toolTip()
        assert view._selected_row().stock_code == "3008"
        assert view.table.verticalScrollBar().value() == min(current_scroll, view.table.verticalScrollBar().maximum())
        expected = {row.stock_code for result in batch for row in result.candidates if row.truth == "match"}
        projection = workspace._combined_projection
        assert projection is not None
        assert {row.stock_code for row in projection.candidates} == expected
        assert "2382" not in expected
        assert projection.revenue_quality_checked_for_matches
        for row in projection.candidates:
            assert row.hit_count == sum(any(candidate.stock_code == row.stock_code and candidate.truth == "match"
                                            for candidate in result.candidates) for result in batch)
        assert "Owner 核准 T+1" in workspace.combined_panel.status.text()
        assert workspace.combined_panel.model.rowCount() == len(_STOCK_CODES) - 1
        workspace.combined_panel.table.setFixedHeight(64)
        selected_row = workspace.combined_panel.model.rowCount() - 1
        workspace.combined_panel.table.selectRow(selected_row)
        app.processEvents()
        assert "正式月營收期別：2026-09" in workspace.combined_panel.evidence_text.toPlainText()
        assert "可得日：2026-10-05" in workspace.combined_panel.evidence_text.toPlainText()
        combined_bar = workspace.combined_panel.table.verticalScrollBar()
        combined_bar.setValue(combined_bar.maximum())
        combined_position = combined_bar.value()
        assert combined_position > 0
        workspace.combined_panel.lens_buttons.itemAt(0).widget().click()
        assert workspace.result_pages.currentWidget() is workspace.scroll
        assert view.stock_filter.text() == ""
        assert view.screener_lens_cache_identity() is not None
        assert "2382" not in view._selection.stock_codes
        assert view._lens_batch.monthly_quality.identity_sha256 in view.verified_pins.text()
        selected_lens = workspace._lens_selected_key
        view.table.setFixedHeight(64)
        view.table.selectRow(1)
        app.processEvents()
        lens_code = view._selected_row().stock_code
        view.table.verticalScrollBar().setValue(view.table.verticalScrollBar().maximum())
        lens_scroll = view.table.verticalScrollBar().value()
        workspace._select_lens("current")
        assert set(view._selection.stock_codes) == set(_STOCK_CODES) - {"2382"}
        assert "月營收已排除降級與未知" in view.screener_workflow_context_snapshot().quality
        workspace._select_lens(selected_lens)
        app.processEvents()
        assert view._selected_row().stock_code == lens_code
        assert view.table.verticalScrollBar().value() == lens_scroll
        workspace._select_lens("all")
        app.processEvents()
        assert workspace.combined_panel.table.currentIndex().row() == selected_row
        assert workspace.combined_panel.table.verticalScrollBar().value() == combined_position
        workspace.combined_panel.lens_buttons.itemAt(0).widget().click()
        workspace._select_lens("all")
        old_identity = view.screener_lens_cache_identity()
        with sqlite3.connect(database) as connection:
            connection.execute("UPDATE fundamental_monthly_revenues SET quality='degraded' WHERE stock_code='3008'")
        workspace.combined_panel.prepare_button.click()
        _wait(app, lambda: view._worker is None and view.screener_lens_cache_identity() not in (None, old_identity))
        assert workspace._combined_projection is not None
        assert "3008" not in {row.stock_code for row in workspace._combined_projection.candidates}
        assert "3008" not in view._selection.stock_codes
        assert view.stock_filter.text() == ""
        view.apply_query()
        _wait(app, lambda: view._worker is None and view._manual_quality is not None)
        assert view._lens_batch is None
        assert view._selection.stock_codes == ("9999",)
        assert not view.table.isHidden()
        assert view.stock_filter.text() == ""
        assert "月營收已排除降級與未知" in view.screener_workflow_context_snapshot().quality
        view.stock_filter.setText("2382, 9999")
        view.apply_query()
        _wait(app, lambda: view._worker is None and view._manual_quality is not None and not view.workflow_has_unapplied_query_changes())
        assert view._selection.stock_codes == ("9999",)
        assert view.stock_filter.text() == "2382, 9999"
        workspace._select_lens("current")
        view.table.selectRow(0)
        view.table.clicked.emit(view.table.currentIndex())
        _wait(app, lambda: view._worker is None and workspace.native_results.currentIndex() == 1)
        previous_quality = view._manual_quality
        with sqlite3.connect(database) as connection:
            connection.execute("UPDATE fundamental_monthly_revenues SET quality='degraded' WHERE stock_code='9999'")
        view.apply_query()
        _wait(app, lambda: view._worker is None and view._manual_quality is not previous_quality)
        assert view._selection.stock_codes == ()
        assert "查詢完成：符合 0 筆" in view.workflow_results_summary()
        assert workspace.native_results.currentIndex() == 0
        previous_quality = view._manual_quality
        with sqlite3.connect(database) as connection:
            connection.execute("UPDATE fundamental_monthly_revenues SET quality='observed' WHERE stock_code='9999'")
        view.apply_query()
        _wait(app, lambda: view._worker is None and view._manual_quality is not previous_quality)
        assert view._selection.stock_codes == ("9999",)
        prior_session = view._read_session
        view.load_selected()
        _wait(app, lambda: view._worker is None and view._read_session is not prior_session)
        assert view._manual_quality is not None
        assert view._selection.stock_codes == ("9999",)
        previous_quality = view._manual_quality
        previous_selection = view._selection
        missing_database = tmp_path / "missing-formal.sqlite"
        monkeypatch.setattr(view_module, "TWStockConfig", lambda: SimpleNamespace(
            db_file=missing_database, official_calendar_cache_path=tmp_path / "calendar.json"))
        view.apply_query()
        _wait(app, lambda: view._worker is None)
        assert view._manual_quality is previous_quality
        assert view._selection is previous_selection
        assert not missing_database.exists()
        monkeypatch.setattr(view_module, "TWStockConfig", lambda: SimpleNamespace(
            db_file=database, official_calendar_cache_path=tmp_path / "calendar.json"))
        pages[2].removeTab(pages[2].indexOf(view))
        view.setParent(None)
        view.resize(900, 500)
        view.show()
        app.processEvents()
        host.main_splitter.close()
        view.screener_set_quality_required(False)
        view.load_selected()
        _wait(app, lambda: view._worker is None and view.current_query is not None and view._manual_quality is None)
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


def test_real_lens_batch_fails_closed_for_unknown_and_empty_quality(tmp_path) -> None:
    from app_module.daily_market_technical_universe_v4_catalog import DailyMarketTechnicalUniverseV4Catalog
    from app_module.daily_market_technical_universe_v4_query import open_daily_market_technical_universe_v4_read_session
    from app_module.screener_lens_projection import project_combined_lenses
    from ui_qt.views.daily_market_technical_universe_v4_view import _read_lens_batch

    database = tmp_path / "empty-quality.sqlite"
    _write_synthetic_source(database)
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)")
        connection.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
            ("2382", "2026-09", "2026-10-05", "degraded", "100", "mops.monthly_revenue_static_snapshot", "v1"),
            ("3008", "2026-09", "2026-10-08", "observed", "100", "mops.monthly_revenue_static_snapshot", "v1"),
        ])
    scope = ResearchCaptureWriteScope(tmp_path / "research", database)
    store = scope.root / "technical-universe"
    cohort = DailyMarketTechnicalUniverseV4Cohort.create(
        universe_id="empty-quality", population_version="v1", decision_date=_DECISION_DATE, raw_stock_codes=_STOCK_CODES)
    produced = produce_daily_market_technical_universe_v4(DailyMarketTechnicalUniverseV4ProductionRequest(
        source_database=database, cohort=cohort, decision_cutoff=datetime(2026, 10, 6, 16, tzinfo=_TAIPEI),
        store_output_root=store, research_scope=scope))
    assert produced.status == "complete"
    entry = next(row for row in DailyMarketTechnicalUniverseV4Catalog(store).list_page().rows if row.source_status == "complete")
    session = open_daily_market_technical_universe_v4_read_session(
        store_output_root=store, generation_identity_sha256=entry.generation_identity_sha256,
        plan_identity_sha256=entry.plan_identity_sha256, plan_sha256=entry.plan_bytes_sha256,
        receipt_identity_sha256=entry.receipt_identity_sha256, receipt_sha256=entry.receipt_bytes_sha256)

    class Calendar:
        @contextmanager
        def read_operation(self, *, allow_online_probe):
            yield self

        def is_official_trading_day(self, day):
            return day.weekday() < 5, "fixture"

    before = database.read_bytes()
    batch = _read_lens_batch(session.create_query(), session, None, Calendar(), monthly_quality_database=database)
    assert batch.eligible_stock_codes == ()
    assert batch.current_result.selection.has_explicit_empty_eligibility
    assert all(page.selection.has_explicit_empty_eligibility for page in batch.pages)
    assert all(page.page is None for page in batch.pages)
    assert all(result.expected_match_count == 0 for result in batch.results)
    assert project_combined_lenses(batch.results).candidates == ()
    assert database.read_bytes() == before
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)",
                           ("9999", "2026-09", "2026-10-05", "observed", "100", "mops.monthly_revenue_static_snapshot", "v1"))
    filtered = _read_lens_batch(session.create_query(stock_filter=("2382", "9999")), session, None,
                                Calendar(), monthly_quality_database=database)
    assert filtered.eligible_stock_codes == ("9999",)
    assert all({row.stock_code for row in result.candidates} == {"2382", "9999"} for result in filtered.results)
    assert all(page.query.stock_filter == ("9999",) for page in filtered.pages)
    assert filtered.identity != batch.identity
    with pytest.raises(FileNotFoundError):
        _read_lens_batch(session.create_query(), session, None, Calendar(), monthly_quality_database=tmp_path / "missing.sqlite")


def test_partial_verified_source_allows_guarded_current_but_not_combined(synthetic_full_store, tmp_path) -> None:
    from ui_qt.views.daily_market_technical_universe_v4_view import _read_lens_batch, _read_quality_query_page

    app = QApplication.instance() or QApplication([])
    fixture = synthetic_full_store
    pin = fixture["partial_pin"]
    query = _make_query(fixture, receipt_identity_sha256=pin["receipt_identity_sha256"],
                        receipt_sha256=pin["receipt_sha256"], stock_filter=("S0000", "S0001", "S0256"))
    database = tmp_path / "partial-monthly.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)")
        connection.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (code, "2026-09", "2026-10-05", quality, "100", "mops.monthly_revenue_static_snapshot", "v1")
            for code, quality in (("S0000", "degraded"), ("S0001", "observed"), ("S0256", "observed"))
        ])

    class Calendar:
        @contextmanager
        def read_operation(self, *, allow_online_probe):
            yield self

        def is_official_trading_day(self, day):
            return day.weekday() < 5, "fixture"

    result = _read_quality_query_page(
        query, rule_state_filters=query.rule_state_filters, combine_mode=query.combine_mode,
        stock_filter=query.stock_filter, sort_key=query.sort_key, descending=query.descending,
        page_size=query.page_size, monthly_quality_database=database, calendar=Calendar(),
        read_session=None, source_clock=None,
    )
    assert result.result.query.receipt_status == "partial"
    assert result.result.read_session.source_counts.pending_count == 1
    assert result.result.selection.stock_codes == ("S0001",)
    assert {fact.stock_code for fact in result.monthly_quality.facts} == {"S0000", "S0001"}
    with pytest.raises(ValueError, match="組合來源未完成核驗"):
        _read_lens_batch(query, result.result.read_session, None, Calendar(), monthly_quality_database=database)
    view = DailyMarketTechnicalUniverseV4View(fixture["store_output_root"])
    try:
        view.screener_set_quality_required(True)
        assert view._apply_quality_result(result)
        assert view.screener_workflow_context_snapshot().source_state == "degraded"
        assert view.screener_workflow_candidate_count() == 1
        assert not view.screener_lens_prepare()
        assert view._worker is None
        assert "尚未完整處理" in view.status.text()
    finally:
        view.begin_shutdown()
        view.close()
        app.processEvents()
