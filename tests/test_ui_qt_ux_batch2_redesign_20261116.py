"""第二批 UI／UX 改版整合測試：資料更新、持倉管理、策略回測、研究紀錄與市場分析子頁。"""
from __future__ import annotations

import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QTabWidget, QWidget

from app_module.decision_desk_dtos import (
    DecisionDeskActionSummary,
    DecisionDeskQuality,
    DecisionDeskRiskPromptSummary,
    DecisionDeskSectorFocus,
    DecisionDeskSnapshot,
    DecisionDeskStockFocus,
    MarketBreadthSummary,
    MarketRegimeSummary,
    PortfolioAlertSummary,
    RelativeStrengthLiquiditySummary,
    SectorRotationSummary,
    WatchlistTriggerSummary,
)
from app_module.dtos import RegimeResultDTO
from app_module.dtos.portfolio_dtos import (
    JournalEntryDTO,
    PortfolioDTO,
    PositionDTO,
    TradeDTO,
)
from app_module.dtos.runtime_dtos import (
    EnvironmentPathReadinessDTO,
    EnvironmentReadinessSnapshotDTO,
    RuntimeHealthSnapshotDTO,
    RuntimeState,
    ScheduledOperationStatusDTO,
    ScheduledOperationsSnapshotDTO,
)
from app_module.research_timeline_dtos import (
    ResearchTimelineEntry,
    ResearchTimelineReadResult,
)
from app_module.taiex_history_presentation import TaiexHistoryBarDTO, TaiexHistoryDTO
from data_module.config import TWStockConfig
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.backtest_product_layout import BacktestProductLayout
from ui_qt.views.backtest_view import BacktestView
from ui_qt.views.decision_desk_view import DecisionDeskView
from ui_qt.views.market_analysis_workspace import MarketAnalysisWorkspace
from ui_qt.views.market_regime_view import MarketRegimeView
from ui_qt.views.portfolio_view import PortfolioView
from ui_qt.views.research_timeline_view import ResearchTimelineView
from ui_qt.views.runtime_view import RuntimeView
from ui_qt.views.strong_industries_view import StrongIndustriesView
from ui_qt.views.strong_stocks_view import StrongStocksView
from ui_qt.views.taiex_history_view import TaiexHistoryView
from ui_qt.views.update_view import UpdateView
from ui_qt.views.weak_industries_view import WeakIndustriesView
from ui_qt.views.weak_stocks_view import WeakStocksView
from ui_qt.widgets.backtest_outcome_summary import BacktestOutcomeSummary


@pytest.fixture
def app() -> QApplication:
    return QApplication.instance() or QApplication(sys.argv)


def _iso_config(tmp_path: Path) -> TWStockConfig:
    return TWStockConfig(
        data_root=tmp_path / "data",
        output_root=tmp_path / "output",
        profile="test",
    )


def test_update_and_runtime_views_show_core_domain_overview_and_honest_boundaries(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _iso_config(tmp_path)
    monkeypatch.setattr("ui_qt.views.update_view.QMessageBox.critical", lambda *a, **kw: None)

    class _FakeUpdateSvc:
        def __init__(self, c: TWStockConfig) -> None:
            self.config = c
            self.scripts_dir = Path("scripts")

        def check_data_overview(self) -> dict:
            return {
                "daily_data": {"latest_date": "2026-11-13", "total_records": 1950, "status": "ok"},
                "market_index": {"latest_date": "2026-11-13", "total_records": 240, "status": "ok"},
                "industry_index": {"latest_date": "2026-11-13", "total_records": 32, "status": "ok"},
                "technical_indicators": {"latest_date": "2026-11-13", "total_records": 1950, "status": "ok"},
                "broker_branch": {"latest_date": "2026-11-12", "total_records": 1800, "status": "stale"},
                "monthly_revenue": {"latest_date": "2026-10", "total_records": 1820, "status": "ok"},
                "data_update_timeline": {"status": "failed", "last_success_at": "2026-11-13T05:00:00"},
            }

        def check_data_status(self) -> dict:
            return self.check_data_overview()

    class _SafeUpdateView(UpdateView):
        def _check_data_status(self) -> None:
            return None

    uview = _SafeUpdateView(_FakeUpdateSvc(cfg), program_readiness_live_inspection=False)
    assert hasattr(uview, "_core_domain_cards")
    assert set(uview._core_domain_cards) == {"market", "industry", "decision", "theme"}
    assert uview.domain_overview_table.rowCount() == 4
    assert "30 天更新成功矩陣" in uview.domain_honest_history_note.text()
    assert "不會自動重算每日決策快照" in uview.findChild(QWidget, "updateNextStepActionCard").findChildren(QLabel)[-1].text()

    uview._on_status_checked(_FakeUpdateSvc(cfg).check_data_overview())
    assert "2026-11-13" in uview._core_domain_cards["market"]["date"].text()
    assert "2026-11-13" in uview._core_domain_cards["industry"]["date"].text()
    assert "尚未" not in uview._core_domain_cards["market"]["badge"].text()
    assert uview.domain_overview_table.item(0, 1).text() == "2026-11-13"
    assert "2026-11-13" in uview._step_chain_labels["step1"].text()

    stale = _FakeUpdateSvc(cfg).check_data_overview()
    stale["daily_data"]["freshness_status"] = "stale"
    uview._sync_update_overview_dashboard(stale)
    assert "落後" in uview._core_domain_cards["market"]["badge"].text()

    cfg.db_file.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(cfg.db_file) as conn:
        conn.execute("CREATE TABLE decision_desk_snapshots (decision_date TEXT, snapshot_status TEXT)")
        conn.executemany("INSERT INTO decision_desk_snapshots VALUES (?, ?)", [
            ("2000-01-01", "active"), ("2001-01-01", "archived"), ("2999-01-01", "active"),
        ])
    saved = uview._read_decision_and_theme_readonly_summary()
    assert saved["decision_date"] == "2000-01-01"
    assert saved["decision_rows"] == 1

    uview.overview_jump_scheduler_btn.click()
    current_row = uview.nav_list.currentRow()
    assert uview._nav_items[current_row][0] == "scheduler_status"

    uview._on_status_error("db connection failed")
    assert "失敗" in uview._core_domain_cards["market"]["date"].text()
    assert uview._core_domain_cards["market"]["badge"].text() == "異常"

    # RuntimeView 三域健康度總覽卡
    rview = RuntimeView()
    assert set(rview._runtime_domain_widgets) == {"schedule", "storage", "governance"}
    ops = ScheduledOperationsSnapshotDTO(
        overall_state="attention",
        observed_at=datetime(2026, 11, 16, 5, 0, tzinfo=timezone.utc),
        core_ready_count=1,
        core_job_count=3,
        operations=(
            ScheduledOperationStatusDTO(
                job_id="data_update_quick",
                label="快速資料更新",
                state="attention",
                raw_status="failed",
                lane="core",
                updated_at=datetime(2026, 11, 16, 4, 20, tzinfo=timezone.utc),
                read_state="observed",
                observed_at_source="json",
                source_path="status.json",
                diagnostic="calendar_expired",
            ),
        ),
    )
    rview.on_scheduled_operations_updated(ops)
    assert "需要注意" in rview._runtime_domain_widgets["schedule"]["value"].text()
    env = EnvironmentReadinessSnapshotDTO(
        overall_state="ready",
        observed_at=datetime(2026, 11, 16, 5, 0, tzinfo=timezone.utc),
        data_root=str(tmp_path / "data"),
        output_root=str(tmp_path / "output"),
        log_root=str(tmp_path / "logs"),
        research_registry=str(tmp_path / "output" / "research_runs.db"),
        paths=(
            EnvironmentPathReadinessDTO(
                key="data_root", label="資料根", path=str(tmp_path), kind="dir",
                status="ready", exists=True, parent_exists=True,
                readable=True, writable=False, requires_write=False, diagnostic="",
            ),
        ),
        diagnostics=(),
        write_probe="readonly",
    )
    rview.on_environment_readiness_updated(env)
    assert "可用" in rview._runtime_domain_widgets["storage"]["value"].text()
    rview.on_health_updated(
        RuntimeHealthSnapshotDTO(
            is_healthy=True,
            current_state=RuntimeState.IDLE,
            rejection_rate=0.0,
            rejection_rate_trend="FLAT",
            consecutive_failures=0,
        )
    )
    assert rview._runtime_domain_widgets["governance"]["value"].text() != "尚未讀取"
    rview.close()
    uview.close()


def test_portfolio_view_filter_and_selected_stock_inspector_preserve_invariants(
    app: QApplication, tmp_path: Path
) -> None:
    @dataclass
    class _Cfg:
        output_root: Path

        @property
        def broker_branch_registry_file(self) -> Path:
            return self.output_root / "missing.csv"

        @property
        def data_dir(self) -> Path:
            return self.output_root

        def resolve_output_path(self, rel: str) -> Path:
            return self.output_root / rel

    positions = [
        PositionDTO(
            position_id="default:2330", portfolio_id="default",
            stock_code="2330", stock_name="台積電",
            quantity=1000, average_cost=1000.0, invested_amount=1000000.0,
            current_price=1080.0, unrealized_pnl=80000.0, unrealized_pnl_pct=0.08,
            quote_data_date="2026-11-13", quote_freshness_status="current",
            source_type="manual", source_id="m-1",
        ),
        PositionDTO(
            position_id="default:2454", portfolio_id="default",
            stock_code="2454", stock_name="聯發科",
            quantity=1000, average_cost=1280.0, invested_amount=1280000.0,
            current_price=1200.0, unrealized_pnl=-80000.0, unrealized_pnl_pct=-0.0625,
            quote_data_date="2026-11-13", quote_freshness_status="current",
            source_type="manual", source_id="m-2",
        ),
        PositionDTO(
            position_id="default:2317", portfolio_id="default",
            stock_code="2317", stock_name="鴻海",
            quantity=1000, average_cost=180.0, invested_amount=180000.0,
            current_price=None, unrealized_pnl=None, unrealized_pnl_pct=None,
            source_type="manual", source_id="m-3",
        ),
    ]
    trades = [
        TradeDTO("t1", "default", "2330", "台積電", "buy", 1000, 1000.0, "2026-10-01"),
        TradeDTO("t2", "default", "2454", "聯發科", "buy", 1000, 1280.0, "2026-10-02"),
        TradeDTO("t3", "default", "2317", "鴻海", "buy", 1000, 180.0, "2026-10-03"),
    ]

    class _PSvc:
        def __init__(self, cfg: _Cfg) -> None:
            self.config = cfg

        def get_portfolio(self) -> PortfolioDTO:
            return PortfolioDTO("default", "Default", 3, 3, positions, 2460000.0, 0.0)

        def list_positions(self) -> list[PositionDTO]:
            return positions

        def list_trades(self) -> list[TradeDTO]:
            return trades

        def get_current_price(self, code: str):
            return next((p.current_price for p in positions if p.stock_code == code), None)

    class _JSvc:
        def list_journal_entries(self, stock_code: str = "") -> list:
            return []

    class _Cond:
        def evaluate(self, _p, _s):
            return SimpleNamespace(
                status="valid", label="假設成立", reasons=[], source_label="手動建立",
                entry_total_score="-", current_total_score="-", details={},
            )

    view = PortfolioView(
        portfolio_service=_PSvc(_Cfg(tmp_path)),
        journal_service=_JSvc(),
        condition_monitor=_Cond(),
        async_refresh=False,
    )
    # 日常操作與選中個股優先，其後才是較長的整體摘要。
    scroll_layout = view.portfolio_advanced_scroll.widget().layout()
    pos_idx = scroll_layout.indexOf(view.manual_account_panel)
    active_idx = scroll_layout.indexOf(view.active_positions_summary_label)
    dist_idx = scroll_layout.indexOf(view.floating_pnl_distribution_group)
    assert pos_idx < active_idx < dist_idx
    daily_layout = view.manual_positions_list_panel.layout()
    assert daily_layout.indexOf(view.position_focus_label) < daily_layout.indexOf(view.positions_table)

    # 測試快篩按鈕與搜尋框
    assert view.positions_filter_count_label.text() == "顯示 3/3 檔"
    view._positions_filter_buttons["profit"].click()
    assert view.positions_filter_count_label.text() == "顯示 1/3 檔"
    assert not view.positions_table.isRowHidden(0)
    assert view.positions_table.isRowHidden(1)
    view._positions_filter_buttons["unknown"].click()
    assert view.positions_filter_count_label.text() == "顯示 1/3 檔"
    assert not view.positions_table.isRowHidden(2)
    view._positions_filter_buttons["all"].click()
    view.positions_filter_input.setText("2454")
    assert view.positions_filter_count_label.text() == "顯示 1/3 檔"
    assert not view.positions_table.isRowHidden(1)
    view.positions_filter_input.clear()

    # 選取獲利股 (2330) -> 台股紅與報價日
    view.positions_table.selectRow(0)
    assert "2330 台積電" in view.inspector_stock_title.text()
    assert "▲" in view.inspector_pnl_value.text()
    assert MIDNIGHT_ANALYST.market_up in view.inspector_pnl_value.styleSheet()
    assert view.inspector_open_research_btn.isEnabled()

    # 選取缺價股 (2317) -> 誠實未知不補零
    view.positions_table.selectRow(2)
    assert "未知（無報價不補 0）" in view.inspector_price_value.text()
    assert "未知（缺現價）" in view.inspector_pnl_value.text()
    # 篩選後再排序時，隱藏的是不符合的股票，而非排序前的列號。
    view.positions_filter_input.setText("2454")
    view.positions_model.sort(0, Qt.SortOrder.DescendingOrder)
    frame = view.positions_model.getDataFrame()
    visible = [str(frame.iloc[i]["證券代號"]) for i in range(len(frame))
               if not view.positions_table.isRowHidden(i)]
    assert visible == ["2454"]
    view.close()


def test_backtest_layout_quick_context_category_pills_and_outcome_summary(
    app: QApplication, tmp_path: Path
) -> None:
    cfg = _iso_config(tmp_path)
    view = BacktestView(
        backtest_service=MagicMock(),
        config=cfg,
        batch_backtest_service=MagicMock(),
    )
    layout = BacktestProductLayout(view)
    assert layout.install()

    assert hasattr(view.config_panel, "config_quick_context_label")
    view.config_panel.stock_code_input.setText("2330")
    assert "單股 2330" in view.config_panel.config_quick_context_label.text()

    assert hasattr(layout, "_quick_category_buttons")
    assert "charts" in layout._quick_category_buttons
    layout._quick_category_buttons["charts"].click()
    assert layout.navigator.currentData() is not None
    assert str(layout.navigator.currentData()).startswith("charts")

    summary: BacktestOutcomeSummary = layout.outcome_summary
    assert "未載入同期間大盤基準時不虛構比較線" in summary.identity_status_label.text()
    report = SimpleNamespace(
        total_return=Decimal("0.15"),
        max_drawdown=Decimal("-0.05"),
        total_trades=12,
        details={"stock_code": "2330", "start_date": "2026-01-01", "end_date": "2026-11-01"},
    )
    summary.present(report, {"fee_bps": "14.25", "slippage_bps": "5"}, "當次回測")
    assert "font-size: 20px" in summary.values["return"].styleSheet()
    assert "font-weight: 700" in summary.values["drawdown"].styleSheet()
    assert "font-size: 15px" in summary.values["cost"].styleSheet()
    view.close()


def test_research_timeline_detail_header_and_followup_summary_cards(app: QApplication) -> None:
    report_entry = ResearchTimelineEntry(
        kind="report", record_id="rep-1", recorded_at="2026-11-12T10:00:00+08:00",
        text="研究標題第一行\n依據說明第二行",
        reference=JournalEntryDTO("rep-1", "default", "報告", "2330", "2026-11-12T10:00:00+08:00", revision_id="rep-1"),
        stock_code="2330", data_date="2026-11-11", source_identity="snap-1", result_id="res-1", revision_of="r0",
    )
    manual_entry = ResearchTimelineEntry(
        kind="manual", record_id="man-1", recorded_at="2026-11-10T09:00:00+08:00",
        text="手動筆記標題",
        reference=JournalEntryDTO("man-1", "default", "筆記", "2454", "2026-11-10T09:00:00+08:00", revision_id="man-1"),
        stock_code="2454", data_date="", source_identity="manual", result_id="", revision_of="",
    )

    class _Reader:
        def read(self, cancel_callback=None, *, search_query=""):
            return ResearchTimelineReadResult((report_entry, manual_entry), ())

    view = ResearchTimelineView(_Reader(), auto_refresh=False)
    view._entries = (report_entry, manual_entry)
    view.last_result = ResearchTimelineReadResult((report_entry, manual_entry), ())
    view._render_entries()

    assert view.detail_stock_badge.text() == "2330"
    assert view.detail_source_badge.text() == "報告判斷"
    assert "研究標題第一行" in view.detail_headline_label.text()
    assert "後續結果待核對" in view.follow_up_journey_status_label.text()
    assert "可回訪原版本" in view.follow_up_link_status_label.text()
    assert view.open_original_button.isEnabled()

    view.entries_table.selectRow(1)
    assert view.detail_stock_badge.text() == "2454"
    assert view.detail_source_badge.text() == "手動筆記"
    assert "後續結果狀態未知" in view.follow_up_journey_status_label.text()
    assert "無獨立原版本頁面" in view.follow_up_link_status_label.text()
    assert not view.open_original_button.isEnabled()
    view.close()


def test_market_analysis_subpages_and_top_bars_cards(app: QApplication) -> None:
    tabs = QTabWidget()
    as_of = date(2026, 11, 4)
    snap = DecisionDeskSnapshot(
        as_of_date=as_of, generated_at=datetime(2026, 11, 4, 14, 0, 0), schema_version=1,
        overall_quality=DecisionDeskQuality.OBSERVED,
        market_regime=MarketRegimeSummary(as_of, DecisionDeskQuality.OBSERVED, (), "趨勢", 70, 8000),
        market_breadth=MarketBreadthSummary(as_of, DecisionDeskQuality.OBSERVED, (), 5500, 900, 700, 100, {}),
        sector_rotation=SectorRotationSummary(as_of, DecisionDeskQuality.MISSING, (), None, None, None),
        relative_strength_liquidity=RelativeStrengthLiquiditySummary(as_of, DecisionDeskQuality.MISSING, (), (), (), ()),
        watchlist_triggers=WatchlistTriggerSummary(as_of, DecisionDeskQuality.MISSING, (), 0, (), None),
        portfolio_alerts=PortfolioAlertSummary(as_of, DecisionDeskQuality.MISSING, (), 0, (), None),
        risk_prompts=DecisionDeskRiskPromptSummary(as_of, DecisionDeskQuality.OBSERVED, (), ()),
        action_summary=DecisionDeskActionSummary("保守觀察", "測試", "非指令", ("觀察",)),
        sector_focus=DecisionDeskSectorFocus((), ()), stock_focus=DecisionDeskStockFocus((), ()), warnings=(),
    )

    class _Builder:
        def build_snapshot(self, _d):
            return snap

    summary_v = DecisionDeskView(_Builder(), as_of_date=date(2026, 11, 13), auto_refresh=False, async_refresh=False)
    regime_v = MarketRegimeView(regime_service=MagicMock())
    bars = (
        TaiexHistoryBarDTO(date(2026, 11, 12), Decimal("22500"), Decimal("22600"), Decimal("22400"), Decimal("22550"), 1000),
        TaiexHistoryBarDTO(date(2026, 11, 13), Decimal("22550"), Decimal("22700"), Decimal("22500"), Decimal("22680"), 1200),
    )
    taiex_v = TaiexHistoryView(lambda d, *, max_sessions=60: TaiexHistoryDTO(d, bars[-1].trade_date, bars, "complete", ()))
    strong_s = StrongStocksView(screening_service=MagicMock(), watchlist_service=MagicMock())
    weak_s = WeakStocksView(screening_service=MagicMock(), watchlist_service=MagicMock())
    strong_i = StrongIndustriesView(screening_service=MagicMock())
    weak_i = WeakIndustriesView(screening_service=MagicMock())
    flow_v = QWidget()

    pages = {
        "summary": summary_v, "index": regime_v, "taiex_history": taiex_v,
        "strong_stocks": strong_s, "weak_stocks": weak_s,
        "strong_industries": strong_i, "weak_industries": weak_i, "flow": flow_v,
    }
    for k, w in pages.items():
        tabs.addTab(w, k)
    ws = MarketAnalysisWorkspace(tabs, pages)

    changes: list[int] = []
    tabs.currentChanged.connect(changes.append)
    history_date = QSignalSpy(taiex_v.effectiveDateChanged)
    ws.resize(1180, 700)
    ws.show()
    assert ws.select_view("taiex_history")
    assert len(changes) == 1
    assert "台股加權指數" in ws.subpage_role_label.text()
    assert ws._quick_nav_buttons["index"].isChecked()

    assert taiex_v.isVisible()
    assert regime_v.isVisible()
    assert history_date.count() >= 2 or history_date.wait(3000)
    assert "22680 (2026-11-13)" in taiex_v._hero_values["close"].text()
    assert "▲" in taiex_v._hero_values["change"].text()
    assert "信心" not in taiex_v.metadata_label.text() and "報酬" not in taiex_v.metadata_label.text()
    regime_v.effectiveDateChanged.emit("2026-11-12")
    date_note = tabs.currentWidget().findChildren(QLabel)
    assert any("走勢資料日 2026-11-13，狀態檢測資料日 2026-11-12" in label.text()
               for label in date_note)

    # MarketRegimeView 摘要橫幅更新
    regime_v._render_regime_detection(
        RegimeResultDTO(
            regime="Trend", regime_name_cn="趨勢市場", confidence=0.82,
            details={"date": "2026-11-13", "close": 22680.0, "ma20": 22300.0, "ma60": 21900.0, "adx": 31.5, "rsi": 62.1},
        ),
        {},
    )
    assert regime_v._regime_metric_labels["date"].text() == "2026-11-13"
    assert "22,680.00" in regime_v._regime_metric_labels["close"].text()
    assert "31.50／62.10" == regime_v._regime_metric_labels["adx_rsi"].text()
    ws.hide()

    # 強弱勢個股與產業視覺排行預覽卡
    stock_df = pd.DataFrame([
        {"排名": 1, "證券代號": "2330", "證券名稱": "台積電", "漲幅%": "3.45", "評分": "92"},
        {"排名": 2, "證券代號": "2454", "證券名稱": "聯發科", "漲幅%": "2.10", "評分": "85"},
    ])
    strong_s.top_bars_preview_card.update_from_dataframe(stock_df)
    assert strong_s.top_bars_preview_card._rows_container.isVisible() or not strong_s.top_bars_preview_card.empty_label.isVisible()
    assert "2330 台積電" in strong_s.top_bars_preview_card._row_widgets[0]["name"].text()
    assert "▲ +3.45%" in strong_s.top_bars_preview_card._row_widgets[0]["pct"].text()

    # 搜尋只影響目前清單，但圖表也必須反映同一批可見股票。
    strong_s._update_table_with_data(stock_df)
    strong_s.stocks_search_input.setText("2454")
    assert "2454" in strong_s.top_bars_preview_card._row_widgets[0]["name"].text()
    assert "符合 1 檔" in strong_s.top_bars_preview_card.meta_badge.text()
    strong_s.stocks_search_input.setText("不存在")
    assert "沒有符合" in strong_s.top_bars_preview_card.empty_label.text()
    strong_s.stocks_search_input.clear()

    strong_s.top_bars_preview_card.update_from_dataframe(pd.DataFrame([
        {"排名": 1, "證券代號": "2330", "漲幅%": -2, "評分": 0},
        {"排名": 2, "證券代號": "2454", "漲幅%": 0, "評分": 0},
        {"排名": 3, "證券代號": "2317", "漲幅%": float("inf")},
    ]))
    slots = strong_s.top_bars_preview_card._row_widgets
    assert "▼ -2.00%" in slots[0]["pct"].text()
    assert MIDNIGHT_ANALYST.market_down in slots[0]["pct"].styleSheet()
    assert slots[1]["bar"].value() == 0
    assert slots[2]["pct"].text() == "未知"
    assert "評分 0" in slots[0]["score"].text()

    weak_df = pd.DataFrame([
        {"排名": 1, "證券代號": "2618", "證券名稱": "長榮航", "跌幅%": "4.20", "評分": "35"},
    ])
    weak_s.top_bars_preview_card.update_from_dataframe(weak_df)
    assert "▼ -4.20%" in weak_s.top_bars_preview_card._row_widgets[0]["pct"].text()

    ind_df = pd.DataFrame([
        {"排名": 1, "產業名稱": "半導體", "5日漲幅%": "4.10", "5日超額%": "2.50"},
    ])
    strong_i.top_bars_preview_card.update_from_dataframe(ind_df)
    assert strong_i.top_bars_preview_card._row_widgets[0]["name"].text() == "半導體"
    weak_i.top_bars_preview_card.set_empty()
    assert not weak_i.top_bars_preview_card.empty_label.isHidden() or weak_i.top_bars_preview_card.meta_badge.text() == "尚未載入"
    ws.close()
