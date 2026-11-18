"""UX Batch 3 (2026-11-17) regression & behavior tests across ranking, stock research, strategy library, backtest, paper, runtime, storage, and ML views."""
from __future__ import annotations

import os
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QBoxLayout, QGridLayout, QSizePolicy

from app_module.dtos.portfolio_dtos import PortfolioDTO, PositionDTO
from app_module.dtos.runtime_dtos import (
    RuntimeHealthSnapshotDTO,
    RuntimeState,
    RuntimeStateSnapshotDTO,
    ScheduledOperationStatusDTO,
    ScheduledOperationsSnapshotDTO,
)
from app_module.recommendation.personal_h20_research_cohort import (
    PersonalH20ResearchCohort,
    PersonalH20ResearchRow,
)
from app_module.research_session import ResearchStockContextDTO
from app_module.storage_overview import StorageArtifact, StorageLocation, StorageOverview
from data_module.config import TWStockConfig
from decision_module.strategies.registry import StrategyRegistry
from tests.opus_ux_review_fixture import full_research_report
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.backtest_view import BacktestView
from ui_qt.views.portfolio_view import PortfolioView
from ui_qt.views.runtime_view import RuntimeView
from ui_qt.views.stock_lookup_landing import StockLookupLanding
from ui_qt.views.stock_research_report_view import StockResearchReportView
from ui_qt.views.storage_overview_view import StorageOverviewView
from ui_qt.views.strategy_library_view import StrategyLibraryView
from ui_qt.views.strong_industries_view import StrongIndustriesView
from ui_qt.views.strong_stocks_view import StrongStocksView
from ui_qt.views.watchlist_view import WatchlistView
from ui_qt.views.weak_industries_view import WeakIndustriesView
from ui_qt.views.weak_stocks_view import WeakStocksView
from ui_qt.views.workbench_view import UnifiedDecisionWorkbenchView
from ui_qt.widgets.personal_h20_research_widget import PersonalH20ResearchWidget


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_weak_stocks_and_industries_sync_top_bars_on_sort_and_filter() -> None:
    _app()
    weak_s = WeakStocksView(screening_service=MagicMock(), watchlist_service=MagicMock())
    weak_df = pd.DataFrame([
        {"排名": 1, "證券代號": "2618", "證券名稱": "長榮航", "跌幅%": "1.20", "評分": "30"},
        {"排名": 2, "證券代號": "2303", "證券名稱": "聯電", "跌幅%": "5.40", "評分": "20"},
    ])
    weak_s._update_table_with_data(weak_df)
    assert "2618" in weak_s.top_bars_preview_card._row_widgets[0]["name"].text()
    # 依跌幅% 由大到小排序，上方「目前清單前 5 列」必須立即同步成 2303
    pct_col_idx = weak_s.stocks_model._visible_columns.index("跌幅%")
    weak_s.stocks_model.sort(pct_col_idx, Qt.SortOrder.DescendingOrder)
    assert "2303" in weak_s.top_bars_preview_card._row_widgets[0]["name"].text()
    assert "▼ -5.40%" in weak_s.top_bars_preview_card._row_widgets[0]["pct"].text()
    incomplete = pd.DataFrame([{"排名": pd.NA, "證券代號": "2330", "證券名稱": pd.NA, "跌幅%": pd.NA}])
    weak_s.top_bars_preview_card.update_from_dataframe(incomplete)
    missing_slot = weak_s.top_bars_preview_card._row_widgets[0]
    assert missing_slot["name"].text() == "2330"
    assert missing_slot["pct"].text() == "未知"
    assert missing_slot["rank"].text() == "—"
    weak_s.close()

    strong_i = StrongIndustriesView(screening_service=MagicMock())
    weak_i = WeakIndustriesView(screening_service=MagicMock())
    ind_df = pd.DataFrame([
        {"排名": 1, "產業名稱": "光電業", "5日漲幅%": "1.50", "20日漲幅%": "8.90", "5日超額%": "0.50"},
        {"排名": 2, "產業名稱": "半導體業", "5日漲幅%": "3.20", "20日漲幅%": "4.10", "5日超額%": "2.10"},
    ])
    strong_i._update_table_with_data(ind_df)
    assert strong_i.top_bars_preview_card._row_widgets[0]["name"].text() == "光電業"
    col_5d = strong_i.industries_model._visible_columns.index("5日漲幅%")
    strong_i.industries_model.sort(col_5d, Qt.SortOrder.DescendingOrder)
    assert strong_i.top_bars_preview_card._row_widgets[0]["name"].text() == "半導體業"

    weak_ind_df = pd.DataFrame([
        {"排名": 1, "產業名稱": "水泥業", "漲幅%": "-1.10"},
        {"排名": 2, "產業名稱": "鋼鐵業", "漲幅%": "-4.60"},
    ])
    weak_i._update_table_with_data(weak_ind_df)
    weak_col = weak_i.industries_model._visible_columns.index("跌幅%")
    weak_i.industries_model.sort(weak_col, Qt.SortOrder.DescendingOrder)
    assert weak_i.top_bars_preview_card._row_widgets[0]["name"].text() == "鋼鐵業"
    assert "▼ -4.60%" in weak_i.top_bars_preview_card._row_widgets[0]["pct"].text()
    strong_i.close()
    weak_i.close()


def test_stock_lookup_landing_shows_real_watchlist_and_recent_queries_honestly() -> None:
    _app()
    landing = StockLookupLanding()
    selected: list[str] = []
    landing.stockSelected.connect(selected.append)
    assert not landing.watchlist_status_label.isHidden()
    assert not landing.recent_status_label.isHidden()

    landing.set_watchlist_entries([
        {"stock_code": "2330", "stock_name": "台積電"},
        {"stock_code": "2454", "stock_name": "聯發科"},
    ])
    assert landing.watchlist_status_label.isHidden()
    wl_buttons = landing._watchlist_buttons_host.findChildren(type(landing.submit_button))
    assert len(wl_buttons) == 2
    wl_buttons[0].click()
    assert selected == ["2330"]

    landing.record_recent_query("2330", "台積電", data_date="2026-10-21")
    rc_buttons = landing._recent_buttons_host.findChildren(type(landing.submit_button))
    assert len(rc_buttons) == 1
    assert "2026-10-21" in rc_buttons[0].text()
    assert "行情日 2026-10-21" in rc_buttons[0].text()
    landing.record_recent_query("2330", "台積電")
    assert landing._recent_buttons_layout.itemAt(0).widget().text().endswith("行情日未知）")

    landing.set_watchlist_entries((), error_message="sqlite timeout")
    assert "無法讀取自選名單" in landing.watchlist_status_label.text()
    assert "sqlite timeout" in landing.watchlist_status_label.toolTip()
    landing.close()


def test_stock_research_product_layout_shows_preview_chart_four_facets_and_honest_scope() -> None:
    from dataclasses import replace

    _app()
    base_report = full_research_report()
    report = replace(
        base_report,
        research_context={"source_kind": "explicit_latest_stock_research"},
        price_points=tuple(
            replace(point, source_snapshot_hash="")
            for point in base_report.price_points
        ),
    )
    view = StockResearchReportView(SimpleNamespace())
    view.enable_product_layout()
    view.resize(1240, 720)
    view.show()
    ctx = ResearchStockContextDTO(stock_code="2330", source_kind="explicit_latest_stock_research")
    view.context = ctx
    view._loaded_request_context = ctx
    view._render_report(report)
    _app().processEvents()

    assert "一般個股查詢" in view.context_scope_badge.text()
    assert "即時" not in view.context_scope_badge.text().replace("非即時報價", "")
    assert "2026-10-21" in view.context_scope_badge.text()
    assert view.overview_price_group.isVisible()
    assert view.overview_chart is not None and view.overview_chart.isVisible()
    assert view.overview_open_chart_button.isVisible()
    assert view._summary_facet_columns == 4

    saved_ctx = ResearchStockContextDTO(
        stock_code="2330",
        decision_date="2026-10-22",
        data_date="2026-10-21",
        result_id="rec-1",
        source_kind="recommendation",
    )
    view.context = saved_ctx
    view._loaded_request_context = saved_ctx
    view._saved_snapshot_only = True
    view._render_report(replace(report, price_points=()))
    assert "已保存報告版本" in view.context_scope_badge.text()
    assert "行情日 未知" in view.context_scope_badge.text()
    view.close()


def test_workbench_watchlist_strategy_and_backtest_improvements(tmp_path: Path) -> None:
    _app()
    # Workbench heading deduplication
    wb = UnifiedDecisionWorkbenchView(dashboard=None, auto_refresh=False)
    labels = [w.text() for w in wb.home_data_readiness_panel.findChildren(type(wb.home_data_state_label))]
    assert any("資料可用與決策就緒度" in text for text in labels)
    wb.close()

    # Watchlist friendly storage error
    wl_svc = MagicMock()
    wl_svc.get_stocks.return_value = []
    wl_svc.get_storage_status.side_effect = AttributeError("missing_attr")
    wv = WatchlistView(wl_svc, config=None)
    assert "AttributeError" not in wv.storage_status_label.text()
    assert "AttributeError" in wv.storage_status_label.toolTip()
    wv.begin_shutdown()
    wv.close()

    # StrategyLibrary two-line items & completeness summary
    sv = StrategyLibraryView(StrategyRegistry, version_service=None)
    sv.resize(1100, 680)
    sv.show()
    _app().processEvents()
    assert sv.strategy_list.count() > 0
    assert "\n" in sv.strategy_list.item(0).text()
    assert "影響回測／資格判讀之缺漏" in sv.completeness_summary_label.text()
    assert not sv.show_missing_fields_toggle.isChecked()
    sv.show_missing_fields_toggle.setChecked(True)
    assert sv.detail_labels["cost"].isVisible()
    sv.close()

    # Backtest desktop docks execution group cleanly below config_scroll
    cfg = TWStockConfig(data_root=tmp_path / "data", output_root=tmp_path / "output")
    bv = BacktestView(backtest_service=MagicMock(), config=cfg, batch_backtest_service=MagicMock())
    bv.resize(1280, 720)
    bv.show()
    _app().processEvents()
    assert bv.config_panel.execution_group.parentWidget() is bv.execution_dock
    assert bv.execution_dock.isVisible()
    assert not bv.config_scroll.isAncestorOf(bv.config_panel.execution_group)
    bv.resize(600, 720)
    _app().processEvents()
    assert bv.config_scroll.isAncestorOf(bv.config_panel.execution_group)
    assert bv.config_panel.execution_group.isVisible()
    bv.resize(1280, 720)
    _app().processEvents()
    assert bv.config_panel.execution_group.isVisible()
    bv._set_config_panel_collapsed(True)
    assert not bv.execution_dock.isVisible()
    bv.close()


def test_phase5_paper_runtime_storage_and_h20_improvements(tmp_path: Path) -> None:
    _app()
    # Portfolio Paper card status distinction + quote status width
    cfg = SimpleNamespace(
        output_root=tmp_path,
        broker_branch_registry_file=tmp_path / "missing.csv",
        data_dir=tmp_path,
        resolve_output_path=lambda rel: tmp_path / rel,
    )
    pos = PositionDTO(
        "default:2330", "default", "2330", "台積電", 1000, 1000.0, 1000000.0,
        current_price=1050.0, unrealized_pnl=50000.0, unrealized_pnl_pct=0.05,
        quote_data_date="2026-11-13", quote_freshness_status="current",
    )
    p_svc = SimpleNamespace(
        config=cfg,
        get_portfolio=lambda: PortfolioDTO("default", "預設", 1, 1, [pos], 1000000.0, 0.0),
        list_positions=lambda: [pos],
        list_trades=lambda: [],
        get_current_price=lambda _c: 1050.0,
    )
    j_svc = SimpleNamespace(list_journal_entries=lambda stock_code="": [])
    c_mon = SimpleNamespace(
        evaluate=lambda _p, _s: SimpleNamespace(
            status="valid", label="ok", reasons=[], source_label="manual",
            entry_total_score="-", current_total_score="-", details={},
        )
    )
    pv = PortfolioView(portfolio_service=p_svc, journal_service=j_svc, condition_monitor=c_mon, async_refresh=False)
    pv._update_lifecycle_review = lambda *_a, **_kw: None
    pv._load_positions_table()
    col_idx = pv.positions_model._visible_columns.index("行情日期狀態")
    assert pv.positions_table.columnWidth(col_idx) >= 220

    # Simulate unconfigured Paper state -> card MUST NOT claim 0 holdings
    pv._render_paper_readiness(SimpleNamespace(
        status="not_configured", freshness_status="unverified",
        mark_data_freshness_status="unverified", mark_price_reconciliation_status="unverified",
        cost_ledger_status="missing", weekly_report_status="not_computable",
        latest_total_value=None, latest_cash=None, benchmark_observation_count=0,
        benchmark_first_date=None, benchmark_latest_date=None,
        first_snapshot_date=None, latest_snapshot_date=None,
        cost_ledger_first_date=None, cost_ledger_latest_date=None,
        cost_record_count=0, snapshot_count=0, latest_position_count=0,
        latest_snapshot_id=None, freshness_expected_date=None, latest_status=None,
        state_db_path="missing", status_path="missing", benchmark_db_path=None,
        cost_ledger_db_path=None, cost_total_cost=None, filled_event_count=0,
        partial_fill_event_count=0, rejected_event_count=0, override_event_count=0,
        missing_execution_gap_count=0, missing_turnover_count=0, future_dated_event_count=0,
        freshness_diagnostics=(), mark_data_freshness_diagnostics=(),
        mark_price_reconciliation_diagnostics=(), blockers=(), warnings=(),
        latest_positions=(),
    ))
    assert "不推定為持倉 0 檔" in pv._paper_card_labels["state"].text()
    pv.close()

    # PersonalH20ResearchWidget
    h20 = PersonalH20ResearchWidget()
    assert h20.scope_section.is_collapsed()
    cohort = PersonalH20ResearchCohort(
        manifest_path="m", manifest_sha256="a" * 64, candidate_id="cand",
        contract_hash="b" * 64, cycle_id="c1", decision_date="2026-11-13",
        symbols=("2317", "2330"),
        rows=(
            PersonalH20ResearchRow("2330", "available", "ok", 425, "2026-11-13", "2026-11-13", "2026-11-13", "s1", "p1", "c1", "c" * 64),
            PersonalH20ResearchRow("2317", "unknown", "缺月營收", None, "2026-11-13", "2026-11-12", None, "s2", "p2", "c2", "d" * 64),
        ),
    )
    h20.set_cohort(cohort)
    assert h20.table.item(0, 1).text() == "425"
    assert "+4.25%" in h20.table.item(0, 2).text()
    assert h20.table.item(1, 2).text() == "未知（不補0）"
    assert "不是勝率或機率" in h20.limit_label.text()
    assert "也不是實際報酬" in h20.limit_label.text()
    h20.close()

    # RuntimeView & StorageOverviewView
    rv = RuntimeView()
    assert rv.impact_disclosure.is_collapsed()
    assert not rv.operations_empty_label.isHidden()
    rv.close()

    sv = StorageOverviewView({"Output": tmp_path})
    sv._apply(StorageOverview(
        (StorageLocation("Output", str(tmp_path), 100 * 1024 * 1024, 40 * 1024 * 1024, "可讀"),),
        (StorageArtifact("cache", 5 * 1024 * 1024, True, "已量測"),),
        False, str(tmp_path), "完成", True,
    ))
    assert not sv.disk_bars_container.isHidden()
    sv.close()
