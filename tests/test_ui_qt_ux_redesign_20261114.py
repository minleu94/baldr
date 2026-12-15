"""2026-11-14 全五頁（六狀態）UI/UX 改版整合與誠實資料顯示測試。"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app_module.decision_desk_dtos import (
    DecisionDeskActionSummary,
    DecisionDeskQuality,
    DecisionDeskRiskPromptSummary,
    DecisionDeskSectorCard,
    DecisionDeskSectorFocus,
    DecisionDeskSnapshot,
    DecisionDeskStockCard,
    DecisionDeskStockFocus,
    MarketBreadthSummary,
    MarketRegimeSummary,
    PortfolioAlertSummary,
    RelativeStrengthLiquiditySummary,
    SectorRotationSummary,
    WatchlistTriggerSummary,
)
from app_module.theme_daily_service import (
    ThemeDailyReport,
    ThemeDailyRow,
    ThemeMetricCoverage,
)
from app_module.theme_research_snapshot import ThemeResearchSnapshot
from app_module.watchlist_service import WatchlistService
from app_module.workbench_dtos import (
    WorkbenchAccessBoundary,
    WorkbenchDailyEvidence,
    WorkbenchDashboardDTO,
    WorkbenchLearningReceipt,
)
from decision_module.industry_theme_map import ThemeMappingRow
from ui_qt.views.daily_market_technical_official_disposition_composite_view_v2 import (
    DailyMarketTechnicalOfficialDispositionCompositeViewV2,
)
from ui_qt.views.daily_market_technical_official_disposition_revenue_view import (
    DailyMarketTechnicalOfficialDispositionRevenueView,
)
from ui_qt.views.daily_market_technical_universe_price_view_v1 import (
    DailyMarketTechnicalUniversePriceV1View,
)
from ui_qt.views.decision_desk_view import DecisionDeskView
from ui_qt.views.industry_theme_map_view import IndustryThemeMapView
from ui_qt.views.unified_screener_workspace import UnifiedScreenerWorkspace
from ui_qt.views.watchlist_view import WatchlistView
from ui_qt.views.workbench_view import UnifiedDecisionWorkbenchView


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _cleanup_qt_widgets():
    app = _app()
    before = set(app.topLevelWidgets())
    yield
    after = [w for w in app.topLevelWidgets() if w not in before]
    for w in after:
        shutdown = getattr(w, "begin_shutdown", None)
        if callable(shutdown):
            shutdown()
    app.processEvents()
    for w in after:
        w.close()
        w.deleteLater()
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _sample_workbench_dashboard(*, with_breadth: bool) -> WorkbenchDashboardDTO:
    daily = WorkbenchDailyEvidence(
        status="waiting_for_time",
        decision_date="2026-11-04",
        data_as_of_date="2026-11-04",
        headline="2026-11-04：市場均值回歸（歷史保存快照）；無交易建議。",
        next_action="先檢視市場與廣度結構，再決定是否深入研究。",
        market_summary="市場：均值回歸｜快照日 2026-11-04｜品質 degraded",
        industry_summary="產業：缺完整比較基準，暫不判強弱",
        stock_summary="個股研究候選：2330 台積電",
        watchlist_summary="觀察清單：待查看 2 筆",
        portfolio_summary="持倉：無即時警示",
        candidate_symbols=("2330",),
        candidate_count=1,
        candidate_status="candidate_degraded",
        candidate_result_id="rec-sample-1",
        candidate_source_id="rec-sample-1",
        candidate_source_snapshot_id="snap-1",
        candidate_data_date="2026-11-04",
        candidate_quality="degraded",
        learning=WorkbenchLearningReceipt(
            schema_version="daily-recommendation-learning-cli-result.v3",
            status="completed",
            decision_date="2026-11-04",
            checked_at="2026-11-04T15:00:00+08:00",
            decision="retain_current",
            decision_reason="waiting_for_natural_evidence",
            candidate_id="cand-1",
            candidate_status="challenger_candidate",
            active_pointer_status="rule_only",
            natural_matured_sample_count=0,
            candidate_natural_matured_sample_count=0,
            active_natural_matured_sample_count=0,
            decision_receipt_id="rcpt-1",
            decision_receipt_hash="sha256:rcpt-1",
        ),
    )
    market_context: dict[str, object] = {"source_status": "ready"}
    if with_breadth:
        market_context["market_breadth"] = {
            "advancing": 836,
            "declining": 970,
            "unchanged": 168,
            "quality": "observed",
        }
    return WorkbenchDashboardDTO(
        as_of_date=date(2026, 11, 4),
        generated_at=datetime(2026, 11, 4, 15, 0, 0),
        source_mode="read_only_sources",
        snapshot_date=date(2026, 11, 4),
        access_boundary=WorkbenchAccessBoundary(),
        status_strip=(),
        review_items=(),
        evidence_summary=(),
        market_context=market_context,
        portfolio_watchlist_summary={},
        daily_checklist=(),
        daily_evidence=daily,
    )


def _sample_decision_snapshot(*, as_of: date = date(2026, 11, 4)) -> DecisionDeskSnapshot:
    return DecisionDeskSnapshot(
        as_of_date=as_of,
        generated_at=datetime(2026, 11, 4, 14, 0, 0),
        schema_version=1,
        overall_quality=DecisionDeskQuality.DEGRADED,
        market_regime=MarketRegimeSummary(
            as_of_date=as_of,
            quality=DecisionDeskQuality.OBSERVED,
            warnings=(),
            regime_label="均值回歸",
            regime_score=48,
            regime_confidence=7200,
        ),
        market_breadth=MarketBreadthSummary(
            as_of_date=as_of,
            quality=DecisionDeskQuality.OBSERVED,
            warnings=(),
            breadth_ratio_bp=4629,
            advancing=836,
            declining=970,
            unchanged=168,
            meta={},
        ),
        sector_rotation=SectorRotationSummary(
            as_of_date=as_of,
            quality=DecisionDeskQuality.MISSING,
            warnings=("industry_comparison_missing",),
            leading_sector=None,
            trailing_sector=None,
            rotation_intensity_bp=None,
        ),
        relative_strength_liquidity=RelativeStrengthLiquiditySummary(
            as_of_date=as_of,
            quality=DecisionDeskQuality.MISSING,
            warnings=(),
            top_strength_codes=(),
            weak_strength_codes=(),
            low_liquidity_codes=(),
        ),
        watchlist_triggers=WatchlistTriggerSummary(
            as_of_date=as_of,
            quality=DecisionDeskQuality.MISSING,
            warnings=(),
            trigger_count=0,
            triggered_codes=(),
            top_signal=None,
        ),
        portfolio_alerts=PortfolioAlertSummary(
            as_of_date=as_of,
            quality=DecisionDeskQuality.MISSING,
            warnings=(),
            alert_count=0,
            alert_codes=(),
            alert_level=None,
        ),
        risk_prompts=DecisionDeskRiskPromptSummary(
            as_of_date=as_of,
            quality=DecisionDeskQuality.OBSERVED,
            warnings=(),
            prompts=(),
        ),
        action_summary=DecisionDeskActionSummary(
            action_level="保守觀察",
            headline="保守觀察（歷史保存快照，非今日交易指令）",
            research_mode_note="研究模式：以下為市場與廣度輔助判讀，不是交易建議。",
            reasons=("上漲 836 家／下跌 970 家／平盤 168 家",),
        ),
        sector_focus=DecisionDeskSectorFocus(priority_sectors=(), risk_sectors=()),
        stock_focus=DecisionDeskStockFocus(priority_stocks=(), risk_stocks=()),
        warnings=("sector_rotation_missing",),
    )


def _daily_row(
    chain: str,
    theme: str,
    stock_ids: tuple[str, ...],
    *,
    returns: Decimal | None,
    turnover: Decimal | None,
    flow_shares: int | None,
    coverage: ThemeMetricCoverage,
) -> ThemeDailyRow:
    return ThemeDailyRow(
        chain_name=chain,
        theme_name=theme,
        stock_ids=stock_ids,
        mean_return_pct=returns,
        turnover_twd=turnover,
        volume_multiple_5d=None,
        institutional_net_shares=flow_shares,
        institutional_net_turnover_twd=None,
        up_count=1 if returns is not None and returns > 0 else 0,
        down_count=1 if returns is not None and returns < 0 else 0,
        flat_count=0,
        institutional_buy_count=1 if flow_shares is not None and flow_shares > 0 else 0,
        institutional_sell_count=1 if flow_shares is not None and flow_shares < 0 else 0,
        institutional_flat_count=0,
        advancing_ratio=Decimal("0.5") if returns is not None and returns > 0 else None,
        institutional_buy_ratio=(
            Decimal("1") if flow_shares is not None and flow_shares > 0 else None
        ),
        coverage=coverage,
        source_ids=("local-test-source",),
    )


def _sample_theme_snapshot() -> ThemeResearchSnapshot:
    rows = (
        _daily_row(
            "半導體供應鏈",
            "CoWoS 先進封裝",
            ("2330", "3711"),
            returns=Decimal("2.45"),
            turnover=Decimal("18500.00"),
            flow_shares=12500,
            coverage=ThemeMetricCoverage(2, 2, 2, 0, 2, 0),
        ),
        _daily_row(
            "通訊與網通",
            "光通訊",
            ("2345",),
            returns=None,
            turnover=None,
            flow_shares=None,
            coverage=ThemeMetricCoverage(1, 0, 0, 0, 0, 0),
        ),
    )
    report = ThemeDailyReport(
        data_date=date(2026, 10, 16),
        known_at=datetime(2026, 10, 17, 2, 0, tzinfo=timezone.utc),
        mapping_snapshot_date="2026-10-15",
        mapping_available_date="2026-10-15",
        status="current_research",
        rows=rows,
        warnings=(),
    )
    mapping = (
        ThemeMappingRow(
            snapshot_date="2026-10-15",
            available_date="2026-10-15",
            stock_id="2330",
            stock_name="台積電",
            market_type="上市",
            l1_industry_category="半導體業",
            chain_name="半導體供應鏈",
            theme_name="CoWoS 先進封裝",
            chain_tier="核心製程",
            is_primary=True,
            assignment_method="公司主業",
            source_name="本機分類",
            source_tier="一級",
            pit_mode="as_of_snapshot",
            evidence_note="測試資料",
        ),
        ThemeMappingRow(
            snapshot_date="2026-10-15",
            available_date="2026-10-15",
            stock_id="3711",
            stock_name="日月光投控",
            market_type="上市",
            l1_industry_category="半導體業",
            chain_name="半導體供應鏈",
            theme_name="CoWoS 先進封裝",
            chain_tier="封測",
            is_primary=False,
            assignment_method="公司主業",
            source_name="本機分類",
            source_tier="一級",
            pit_mode="as_of_snapshot",
            evidence_note="測試資料",
        ),
        ThemeMappingRow(
            snapshot_date="2026-10-15",
            available_date="2026-10-15",
            stock_id="2345",
            stock_name="智邦",
            market_type="上市",
            l1_industry_category="通信網路業",
            chain_name="通訊與網通",
            theme_name="光通訊",
            chain_tier="交換器",
            is_primary=True,
            assignment_method="公司主業",
            source_name="本機分類",
            source_tier="一級",
            pit_mode="as_of_snapshot",
            evidence_note="缺日行情不補零",
        ),
    )
    return ThemeResearchSnapshot("f" * 64, report, mapping)


def test_page1_workbench_mockup1_chrome_and_honest_unknown_breadth() -> None:
    app = _app()
    unknown_view = UnifiedDecisionWorkbenchView(
        dashboard=_sample_workbench_dashboard(with_breadth=False),
        auto_refresh=False,
    )
    unknown_view.show()
    app.processEvents()

    assert unknown_view.findChild(QWidget, "homeTopStatusStrip") is not None
    assert unknown_view.findChild(QFrame, "homeMarketConclusionHero") is not None
    assert unknown_view.findChild(QFrame, "homeWatchlistSummaryCard") is not None
    assert unknown_view.findChild(QFrame, "homeThemeHighlightCard") is not None
    assert not unknown_view.home_breadth_unknown_label.isHidden()
    assert "未知" in unknown_view.home_breadth_up_legend.text()
    assert "未知" in unknown_view.home_breadth_down_legend.text()
    assert "0%" not in unknown_view.home_breadth_up_legend.text()

    populated_view = UnifiedDecisionWorkbenchView(
        dashboard=_sample_workbench_dashboard(with_breadth=True),
        auto_refresh=False,
    )
    populated_view.resize(1180, 700)
    populated_view.show()
    app.processEvents()
    viewport = populated_view.overview_scroll_area.viewport()
    donut = populated_view.home_breadth_donut
    assert donut.isVisible()
    assert viewport.rect().contains(donut.mapTo(viewport, donut.rect().bottomRight()))
    assert populated_view.home_bottom_trio_widget.isVisible()
    populated_view.home_secondary_panel.toggle_button.click()
    assert not populated_view.home_bottom_trio_widget.isVisible()
    populated_view.home_secondary_panel.toggle_button.click()
    assert populated_view.home_bottom_trio_widget.isVisible()
    assert populated_view.home_breadth_unknown_label.isHidden()
    assert "836" in populated_view.home_breadth_up_legend.text()
    assert "970" in populated_view.home_breadth_down_legend.text()
    assert "168" in populated_view.home_breadth_flat_legend.text()

    # 有市場數字但沒有保存版身份時，不得把它當作共用快照顯示。
    from dataclasses import replace

    no_snapshot = replace(_sample_workbench_dashboard(with_breadth=True), snapshot_date=None)
    unbound_view = UnifiedDecisionWorkbenchView(dashboard=no_snapshot, auto_refresh=False)
    unbound_view.show()
    app.processEvents()
    assert not unbound_view.home_breadth_unknown_label.isHidden()
    assert "未知" in unbound_view.home_breadth_up_legend.text()


def test_page2_decision_desk_mockup2_stale_badge_and_empty_industry_callout() -> None:
    app = _app()

    class _Builder:
        def build_snapshot(self, _as_of_date: date) -> DecisionDeskSnapshot:
            return _sample_decision_snapshot(as_of=date(2026, 11, 4))

    view = DecisionDeskView(
        _Builder(),
        as_of_date=date(2026, 11, 13),
        auto_refresh=False,
        async_refresh=False,
    )
    view.refresh_snapshot()
    view.show()
    app.processEvents()

    assert view.findChild(QFrame, "decisionDeskConclusionMetaStrip") is not None
    assert view.findChild(QWidget, "decisionDeskBreadthVisualContainer") is not None
    assert view.decision_limits_header_button is not None
    assert "已過期" in view.snapshot_staleness_badge.text()
    callout = view.findChild(QFrame, "decisionDeskIndustryStrengthEmptyCallout")
    assert callout is not None
    assert callout.isVisible()


def test_page3_industry_theme_data_driven_without_decorative_images() -> None:
    app = _app()
    view = IndustryThemeMapView()
    try:
        view.resize(1280, 720)
        view.show()
        view.set_snapshot(_sample_theme_snapshot())
        app.processEvents()

        explorer = view.findChild(QFrame, "industryThemeVisualExplorer")
        assert explorer is not None and explorer.isVisible()
        assert view.findChild(QFrame, "industryThemeContextGuideCard") is not None
        assert view.findChild(QWidget, "themeSnapshotBottomPreviewRow") is not None
        assert view.findChild(QFrame, "industryThemeBottomLeadersPreview") is not None
        assert view.findChild(QFrame, "industryThemeBottomCoveragePreview") is not None
        # No decorative bitmap illustrations; purely data-driven chain cards
        pixmap_labels = [
            lbl for lbl in explorer.findChildren(QLabel)
            if not lbl.pixmap().isNull()
        ]
        assert pixmap_labels == []
        chain_cards = explorer.findChildren(QFrame, "industryThemeChainVisualCard")
        assert len(chain_cards) >= 2
    finally:
        view.shutdown()
        view.close()
        app.processEvents()


def test_page4_and_5_screener_welcome_hero_and_honest_empty_cta(tmp_path: Path) -> None:
    app = _app()
    splitter = QSplitter(Qt.Orientation.Horizontal)
    config = QWidget()
    splitter.addWidget(config)
    tabs = QTabWidget()
    saved = QWidget()
    saved.setObjectName("savedStrategySource")

    daily = QWidget()
    daily.setObjectName("dailyMarketResearch")
    daily_layout = QVBoxLayout(daily)
    nested = QTabWidget(daily)
    nested.setObjectName("dailyMarketResearchSections")
    daily_layout.addWidget(nested, 1)
    daily.research_sections = nested
    price_view = DailyMarketTechnicalUniversePriceV1View(tmp_path / "price_store")
    price_view.setObjectName("priceSource")
    nested.addTab(price_view, "價格選股")

    revenue_view = DailyMarketTechnicalOfficialDispositionRevenueView()
    revenue_view.setObjectName("officialSource")
    composite_view = DailyMarketTechnicalOfficialDispositionCompositeViewV2()
    composite_view.setObjectName("compositeV2Source")

    tabs.addTab(saved, "已保存推薦")
    tabs.addTab(daily, "每日研究條件")
    tabs.addTab(revenue_view, "官方市場／處置與營收研究")
    tabs.addTab(composite_view, "官方條件與價格研究")

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(tabs)
    splitter.addWidget(scroll)

    host = SimpleNamespace(
        main_splitter=splitter,
        result_scroll=scroll,
        result_source_tabs=tabs,
        result_panel=saved,
        config_scroll=config,
    )
    workspace = UnifiedScreenerWorkspace(host)
    splitter.resize(1280, 720)
    splitter.show()
    app.processEvents()

    assert splitter.findChild(QFrame, "unifiedScreenerStepProgressHeader") is not None
    welcome = splitter.findChild(QFrame, "unifiedScreenerWelcomeHero")
    assert workspace.select_widget(saved)
    workspace.context_header.source_button.click()
    app.processEvents()
    assert welcome is not None and welcome.isVisible()

    # Empty state panel on revenue view (before source verification/query)
    assert workspace.select_recipe("official_technical_revenue")
    app.processEvents()
    rev_host = revenue_view.findChild(QWidget, "screenerRevenueEmptyStateHost")
    assert rev_host is not None and rev_host.isVisible()
    assert not welcome.isVisible()
    # Must NOT auto-verify or auto-query (including after CTA click)
    assert revenue_view._source is None
    assert not hasattr(revenue_view, "_query") or revenue_view._query is None
    revenue_view._empty_state_widgets.cta_button.click()
    app.processEvents()
    assert revenue_view._source is None
    assert not hasattr(revenue_view, "_query") or revenue_view._query is None

    # Composite empty state panel visible
    assert workspace.select_widget(composite_view)
    app.processEvents()
    comp_host = composite_view.findChild(QWidget, "screenerCompositeEmptyStateHost")
    assert comp_host is not None and comp_host.isVisible()
    assert composite_view._source is None
    assert composite_view._result is None

    # Price empty state visible inside workspace, hidden when standalone
    assert workspace.select_widget(price_view)
    app.processEvents()
    price_host = price_view.findChild(QWidget, "screenerPriceEmptyStateHost")
    assert price_host is not None and price_host.isVisible()

    standalone_price = DailyMarketTechnicalUniversePriceV1View(tmp_path / "standalone_price")
    standalone_price.resize(520, 170)
    standalone_price.show()
    app.processEvents()
    standalone_host = standalone_price.findChild(QWidget, "screenerPriceEmptyStateHost")
    assert standalone_host is not None and not standalone_host.isVisible()


def test_page6_watchlist_mockup6_3pane_preview_and_honest_unknown(tmp_path: Path, monkeypatch) -> None:
    app = _app()
    monkeypatch.setattr(
        "ui_qt.views.watchlist_view.UniverseService",
        lambda _cfg: SimpleNamespace(list_watchlists=lambda: []),
    )
    service = WatchlistService(
        SimpleNamespace(
            output_root=tmp_path / "output",
            resolve_output_path=lambda name: tmp_path / "output" / name,
        )
    )
    view = WatchlistView(service, config=None)
    view.resize(1280, 720)
    view.show()
    app.processEvents()

    assert view.findChild(QLabel, "watchlistSubtitleBadge") is None
    assert view.page_details_drawer.isHidden()
    assert view.upgrade_storage_btn.isVisible()

    view.page_details_toggle_btn.click()
    app.processEvents()
    assert not view.page_details_drawer.isHidden()

    assert view.main_splitter.count() == 3
    preview_card = view.findChild(QFrame, "watchlistSelectedStockPreviewCard")
    assert preview_card is not None and preview_card.isVisible()

    # Load synthetic rows safely via mock/service data frame refresh check
    mock_service = MagicMock()
    mock_service.get_stocks.return_value = [
        {
            "stock_code": "2330",
            "stock_name": "台積電",
            "added_at": "2026-11-12 09:00:00",
            "source": "manual",
            "notes": "晶圓代工龍頭觀察",
        },
        {
            "stock_code": "2317",
            "stock_name": "鴻海",
            "added_at": "2026-11-12 09:05:00",
            "source": "manual",
            "notes": "",
        },
    ]
    view.watchlist_service = mock_service
    view._load_watchlist()
    app.processEvents()
    view.stocks_table.selectRow(0)
    app.processEvents()

    assert "2330" in view.preview_stock_title.text()
    assert "台積電" in view.preview_stock_title.text()
    assert "未知" in view.preview_price_label.text()
    assert "未知" in view.preview_change_label.text()
    assert "不虛構" in view.preview_chart_notice.text()
    assert view.preview_open_research_btn.isEnabled()

    # Honest saved snapshot close price when analysis_service returns saved
    saved_result = SimpleNamespace(
        stock_code="2330",
        status="saved",
        decision_date="2026-10-15",
        analysis_date="2026-10-15",
        data_date="2026-10-14",
        close_price=1025.0,
        score=82.5,
        reasons="營收年增動能",
        message="保存快照測試",
        result_id="res-2330-1",
        source_id="src-1",
    )
    view._show_selected_analysis(view._analysis_request_id, saved_result)
    app.processEvents()
    assert "保存當時收盤：1025.0" in view.preview_price_label.text()
    assert "2026-10-14" in view.preview_date_label.text()
    assert "2026-10-15" in view.preview_date_label.text()
