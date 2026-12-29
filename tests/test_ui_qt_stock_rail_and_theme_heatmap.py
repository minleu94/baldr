"""個股研究入口（方案 A：左側標的 Rail 與效能快取）與產業與題材（方案 1：熱力主場與右側抽屜）回歸測試。"""

from __future__ import annotations

import os
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO
from tests.test_ui_qt_industry_theme_map_view import _snapshot, _snapshot_with_directional_rankings
from tests.test_ui_qt_v2_product_shell import _MinimalHost
from ui_qt.views.industry_theme_map_view import IndustryThemeMapView
from ui_qt.views.stock_research_report_view import StockResearchReportView
from ui_qt.views.stock_research_workspace import StockResearchWorkspace


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _wait_idle(app: QApplication, view: StockResearchReportView) -> None:
    deadline = time.monotonic() + 3.0
    while view.is_busy() and time.monotonic() < deadline:
        app.processEvents()
        QTest.qWait(10)
    app.processEvents()
    assert not view.is_busy()


def test_stock_research_left_rail_replaces_top_bar_and_filters_stocks() -> None:
    app = _app()
    service = SimpleNamespace(read_report=lambda code, **_kwargs: StockResearchReportDTO(stock_code=code))
    workspace = StockResearchWorkspace(service)
    workspace.resize(1280, 760)
    workspace.show()
    app.processEvents()
    try:
        assert workspace.quick_switch_bar.isHidden()
        assert workspace.stock_rail_panel.isVisible()
        assert workspace.rail_toggle_button.isChecked()
        assert "收合" in workspace.rail_toggle_button.text()
        assert workspace.rail_collapse_button.isVisible()

        # 側欄內收合鈕可收合並更新上方按鈕為「展開清單」
        workspace.rail_collapse_button.click()
        app.processEvents()
        assert workspace.stock_rail_panel.isHidden()
        assert not workspace.rail_toggle_button.isChecked()
        assert "展開" in workspace.rail_toggle_button.text()

        # 上方展開鈕可重新展開側欄
        workspace.rail_toggle_button.click()
        app.processEvents()
        assert workspace.stock_rail_panel.isVisible()
        assert "收合" in workspace.rail_toggle_button.text()

        workspace.set_quick_switch_entries(
            (("2330", "台積電", "2026-12-11"),),
            (("2382", "廣達"), ("1477", "聚陽")),
        )
        assert workspace.stock_rail_list.count() == 1
        assert "2330 台積電" in workspace.stock_rail_list.item(0).text()

        # 切換到自選分頁並點擊發射 quickStockSelected
        workspace._set_rail_group("watchlist")
        assert workspace.stock_rail_list.count() == 2
        selected: list[str] = []
        workspace.quickStockSelected.connect(selected.append)
        workspace.stock_rail_list.itemClicked.emit(workspace.stock_rail_list.item(0))
        assert selected == ["2382"]

        # 即時文字篩選可跨分組搜尋
        workspace.quick_switch_input.setText("台積")
        assert workspace.stock_rail_list.count() == 1
        assert workspace.stock_rail_list.item(0).data(Qt.ItemDataRole.UserRole) == "2330"

        # 窄窗自動收合左側 Rail，不壓縮報告區
        workspace.resize(820, 700)
        app.processEvents()
        assert workspace.stock_rail_panel.isHidden()
        assert not workspace.rail_toggle_button.isChecked()
        assert "展開" in workspace.rail_toggle_button.text()
    finally:
        workspace.request_close()
        workspace.close()


def test_identity_label_never_crushed_when_rail_and_realtime_quote_both_visible() -> None:
    app = _app()
    service = SimpleNamespace(read_report=lambda code, **_kwargs: StockResearchReportDTO(stock_code=code))
    workspace = StockResearchWorkspace(service)
    view = workspace.report_view
    # 模擬富邦即時盤口寬卡片掛載於個股頁
    realtime_stub = QWidget(view.identity_quote_row)
    realtime_stub.setMinimumWidth(340)
    realtime_stub.setFixedHeight(32)
    view.attach_realtime_quote_panel(realtime_stub)
    realtime_stub.show()

    from tests.opus_ux_review_fixture import full_research_report

    view._active_code = "2330"
    view._render_report(full_research_report())
    # 模擬 1280px 螢幕扣除主左側導覽列後之 1140px 工作區，且左側標的清單 Rail 全開
    workspace.resize(1140, 760)
    workspace.show()
    app.processEvents()
    try:
        assert workspace.stock_rail_panel.isVisible()
        assert view._identity_secondary_row.isVisible()
        assert realtime_stub.parent() is view._identity_secondary_row
        # 股票名稱必須維持充裕單行寬度，絕不被壓縮成垂直斷行
        assert view.identity_label.width() >= 240
        assert not view.identity_label.wordWrap()
    finally:
        workspace.request_close()
        workspace.close()


def test_general_report_lru_cache_hits_and_manual_reload_evicts() -> None:
    app = _app()
    calls: list[str] = []

    class _CountingService:
        def read_report(self, stock_code: str, **_kwargs):
            calls.append(stock_code)
            return StockResearchReportDTO(stock_code=stock_code, stock_name=f"股{stock_code}")

    view = StockResearchReportView(_CountingService())
    try:
        ctx_2330 = ResearchStockContextDTO(
            stock_code="2330",
            source_kind="explicit_latest_stock_research",
            source_workspace="stock_lookup",
            ml_scope_mode="current_stock_research",
        )
        ctx_2382 = ResearchStockContextDTO(
            stock_code="2382",
            source_kind="explicit_latest_stock_research",
            source_workspace="stock_lookup",
            ml_scope_mode="current_stock_research",
        )
        view.set_context(ctx_2330)
        _wait_idle(app, view)
        assert calls == ["2330"]

        read_at = next(iter(view._general_report_cache.values()))[0]
        view.set_context(ctx_2382)
        _wait_idle(app, view)
        assert calls == ["2330", "2382"]

        # 切回 2330 應直接命中記憶體 LRU 快取，不再重查 service
        view.set_context(ctx_2330)
        app.processEvents()
        assert calls == ["2330", "2382"]
        assert view._loaded_report is not None
        assert view._loaded_report.stock_code == "2330"
        assert list(view._general_report_cache.values())[-1][0] == read_at
        view.set_shell_duplicate_nav_suppressed(True)
        assert view._navigation_row_widget.isHidden()
        assert view.reload_button.parent() is view.identity_quote_row
        view.set_shell_duplicate_nav_suppressed(False)
        assert view.reload_button.parent() is view._navigation_row_widget

        # 手動按「重新載入」必須清掉快取並真正重讀
        view._reload()
        _wait_idle(app, view)
        assert calls == ["2330", "2382", "2330"]
    finally:
        view.request_close()
        view.close()


def test_lookup_subnav_resumes_loaded_general_research_without_reloading() -> None:
    app = _app()
    host = _MinimalHost()
    shell = host.attach_shell()
    try:
        general_ctx = ResearchStockContextDTO(
            stock_code="2330",
            source_kind="explicit_latest_stock_research",
            source_workspace="stock_lookup",
        )
        host.stock_research_workspace = SimpleNamespace(
            report_view=SimpleNamespace(
                context=general_ctx,
                _loaded_report=StockResearchReportDTO(stock_code="2330"),
            ),
            is_busy=lambda: False,
            _is_price_research_active=lambda: False,
        )
        host._select_main_workspace("workbench")
        shell._on_subnav_route_selected("lookup")
        assert host.selected_workspace == "stock_research"
        assert host.opened_contexts == []
        host.stock_research_workspace.report_view._loaded_report = None
        host.stock_research_workspace.report_view._active_worker = object()
        host._select_main_workspace("workbench")
        shell._on_subnav_route_selected("lookup")
        assert host.selected_workspace == "stock_research"
        assert host.opened_contexts == []
    finally:
        host.close()
        app.processEvents()


def test_industry_theme_option1_kpi_heatmap_and_right_inspector_drawer() -> None:
    app = _app()
    view = IndustryThemeMapView()
    view.resize(1280, 820)
    view.show()
    try:
        snapshot = _snapshot_with_directional_rankings()
        view.set_snapshot(snapshot)
        app.processEvents()

        # 首屏 4 格 KPI 帶與熱力主場預設可見
        assert view.theme_kpi_strip.isVisible()
        assert len(view._kpi_strip_buttons) == 4
        assert view.visual_heatmap_host.isVisible()
        assert view.visual_chain_grid_host.isHidden()
        assert len(view._visual_heatmap_buttons) > 0

        # 點擊熱力色塊可原地切換右側抽屜的指標與成分股清單
        target_tile = next(
            btn for btn in view._visual_heatmap_buttons
            if btn.property("themeChainName") == "鏈G" and btn.property("themeName") == "題材G"
        )
        target_tile.click()
        app.processEvents()
        assert "題材G" in view.context_guide_title.text()
        buttons = tuple(view._visual_heatmap_buttons)
        tile_a = next(
            btn for btn in buttons
            if btn.property("themeChainName") == "鏈A" and btn.property("themeName") == "題材A"
        )
        tile_a.click()
        assert "題材A" in view.context_guide_title.text()
        assert view.chain_filter.currentData() is None
        assert tuple(view._visual_heatmap_buttons) == buttons
        target_tile.click()
        assert view.inspector_metrics_host.isVisible()
        assert view.inspector_members_host.isVisible()
        assert view.inspector_overlap_host.isVisible()

        # 模式切換：熱力色塊 <-> 產業鏈卡片
        view.visual_mode_chains_button.click()
        app.processEvents()
        assert view.visual_chain_grid_host.isVisible()
        assert view.visual_heatmap_host.isHidden()

        # 使用含四碼台股代號的快照驗證右側抽屜點選成分股直達個股研究
        view.set_snapshot(_snapshot())
        app.processEvents()
        ai_tile = next(
            btn for btn in view._visual_heatmap_buttons
            if btn.property("themeChainName") == "科技鏈" and btn.property("themeName") == "AI"
        )
        ai_tile.click()
        app.processEvents()
        member_buttons = view.inspector_members_host.findChildren(
            QPushButton, "industryThemeInspectorMemberButton"
        )
        assert len(member_buttons) >= 1
        branches = view.inspector_members_host.findChildren(
            QPushButton, "industryThemeInspectorBrokerButton"
        )
        assert len(branches) == len(member_buttons)
        requests: list[tuple[str, str]] = []
        view.brokerResearchRequested.connect(lambda code, day: requests.append((code, day)))
        scroll = view.scroll_area.verticalScrollBar()
        scroll.setValue(0)
        branches[0].click()
        assert scroll.value() == 0
        assert requests == [("2330", "2026-10-16")]
        assert view.capture_selected_member_navigation().origin_stock_code == "2330"
        view._open_inspector_member("2330", "expired", ("科技鏈", "AI"), broker=True)
        view._open_inspector_member("2330", view._snapshot.identity_sha256, ("科技鏈", "其他"), broker=True)
        assert len(requests) == 1
        emitted: list[str] = []
        view.stockSelected.connect(emitted.append)
        member_buttons[0].click()
        app.processEvents()
        assert scroll.value() == 0
        assert emitted == ["2330"]
    finally:
        view.shutdown()
        view.close()
        app.processEvents()


def test_industry_theme_mode_a_four_perspectives_unified_search_and_three_metrics() -> None:
    app = _app()
    view = IndustryThemeMapView()
    view.resize(1280, 820)
    view.show()
    try:
        view.enable_focus_tabs("radar")
        view.set_snapshot(_snapshot())
        app.processEvents()

        # ① 盤面熱力：只顯示 KPI 帶與熱力主場，隱藏重複預覽與步驟 2/3
        assert view.theme_kpi_strip.isVisible()
        assert view.theme_exploration_split.isVisible()
        assert view.theme_snapshot_bottom_preview.isHidden()
        assert view.theme_detail_splitter.isHidden()
        assert view.observations_group.isHidden()
        assert view.ranking_group.isHidden()
        assert view.filter_group.isHidden()
        assert "非 PIT" in view.quality_boundary_badge.text()

        # 熱力主場 3 維度切換（依漲幅 -> 依成交額 -> 依法人淨流）
        view._heatmap_metric_buttons["turnover"].click()
        app.processEvents()
        assert view._heatmap_metric == "turnover"
        assert "成交金額" in view.visual_explorer_subtitle.text()
        assert len(view._visual_heatmap_buttons) >= 1

        view._heatmap_metric_buttons["institutional"].click()
        app.processEvents()
        assert view._heatmap_metric == "institutional"
        assert "法人" in view.visual_explorer_subtitle.text()

        view._heatmap_metric_buttons["return"].click()
        app.processEvents()
        assert view._heatmap_metric == "return"

        # 單一萬用反查框輸入 4 碼代號，點擊結果直接進入 ② 題材深挖並顯示連貫麵包屑
        view.unified_search_input.setText("2330")
        app.processEvents()
        assert view.unified_search_results_bar.isVisible()
        assert len(view._unified_search_buttons) >= 1
        assert "2330" in view._unified_search_buttons[0].text()
        view._unified_search_buttons[0].click()
        app.processEvents()

        assert view._focus_mode == "detail"
        assert view.detail_focus_breadcrumb_bar.isVisible()
        assert "AI" in view.detail_breadcrumb_title.text()
        assert view.theme_detail_splitter.isVisible()
        assert view.theme_exploration_split.isHidden()

        # 一鍵返回 ① 盤面熱力
        view.detail_back_to_radar_button.click()
        app.processEvents()
        assert view._focus_mode == "radar"
        assert view.theme_exploration_split.isVisible()
        assert view.detail_focus_breadcrumb_bar.isHidden()

        # ③ 輪動與排行
        view.quick_nav_ranking_button.click()
        app.processEvents()
        assert view._focus_mode == "rotation"
        assert view.ranking_group.isVisible()
        assert view.observations_group.isVisible()
        assert view.theme_exploration_split.isHidden()

        # ④ 比較與稽核
        view.quick_nav_audit_button.click()
        app.processEvents()
        assert view._focus_mode == "audit"
        assert view.comparison_toggle.isVisible()
        assert view.source_details_button.isVisible()
        assert view.overview_toggle.isVisible()
        assert view.filter_group.isVisible()
        assert view.ranking_group.isHidden()
    finally:
        view.shutdown()
        view.close()
        app.processEvents()


def test_full_watchlist_keyboard_and_unique_match():
    from ui_qt.views.stock_lookup_landing import StockLookupLanding

    app = _app()
    landing = StockLookupLanding(embedded_search=False)
    workspace = StockResearchWorkspace(SimpleNamespace())
    try:
        landing.set_watchlist_entries([(str(7000 + i), f"自選股{i}") for i in range(40)])
        assert len(landing._watchlist_buttons) == 15
        workspace.set_quick_switch_entries((), landing._watchlist_entries)
        workspace.resize(1180, 740)
        workspace.show()
        app.processEvents()
        assert workspace.stock_rail_list.count() == 40
        selected = []
        workspace.quickStockSelected.connect(selected.append)
        field = workspace.quick_switch_input
        field.setText("自選股39")
        QTest.keyClick(field, Qt.Key.Key_Return)
        assert selected == ["7039"]
        field.setText("自選股3")
        QTest.keyClick(field, Qt.Key.Key_Down)
        QTest.keyClick(workspace.stock_rail_list, Qt.Key.Key_Down)
        QTest.keyClick(workspace.stock_rail_list, Qt.Key.Key_Return)
        assert selected == ["7039", "7030"]
        workspace._set_rail_group("recent")
        assert not field.text()
    finally:
        workspace.request_close()
        workspace.close()
        landing.close()


def test_heatmap_pages_include_all_chains_and_missing_values():
    from tests.test_ui_qt_industry_theme_map_view import _snapshot_with_large_theme_search_catalog

    app = _app()
    view = IndustryThemeMapView()
    try:
        snapshot = _snapshot_with_large_theme_search_catalog()
        view.resize(1180, 740)
        view.show()
        view.set_snapshot(snapshot)
        app.processEvents()
        keys = []
        assert len(view._visual_chain_filter_buttons) > 80
        assert view.chain_scroll.horizontalScrollBar().maximum() > 0
        for _ in range(20):
            keys.extend((b.property("themeChainName"), b.property("themeName"))
                        for b in view._visual_heatmap_buttons)
            if not view.heatmap_next.isEnabled():
                break
            view.heatmap_next.click()
        assert len(set(keys)) == len(keys) == len(snapshot.report.rows)
        view._visual_chain_filter_buttons[-1].click()
        assert view._heatmap_page == 0
        assert view.heatmap_pager.isHidden()
    finally:
        view.shutdown()
        view.close()
        app.processEvents()


def test_pending_quote_clears_previous_price_before_subscription():
    from tests.test_ui_qt_realtime_market import _Market, _IndexRef
    from ui_qt.views.realtime_market_view import RealtimeMarketView, InlineRealtimeQuoteWidget

    app = _app()
    market = _Market()
    view = RealtimeMarketView(None, market_service=market, index_service=_IndexRef())
    panel = InlineRealtimeQuoteWidget()
    try:
        view.attach_stock_panel(panel)
        view.show_stock("2330")
        panel.price_label.setText("123")
        view.prepare_stock("2317")
        view._update()
        assert not panel.isHidden()
        assert panel.price_label.text() == "—"
        assert not view.timer.isActive()
        assert market.calls[-1] == (["2330"], "2330")
        view.prepare_stock("2603")
        view.show_stock("2603")
        assert market.calls[-1] == (["2603"], "2603")
        assert view.timer.isActive()
    finally:
        view.shutdown()
        view.close()
        app.processEvents()
        panel.close()
        app.processEvents()
