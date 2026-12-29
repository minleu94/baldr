"""MainWindow 工作區建構、元件組裝與訊號接線。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ui_qt.main_window_coordinator import PRIMARY_NAVIGATION, WORKSPACE_DEFINITIONS
from ui_qt.main_window_lazy_workspaces import (
    build_backtest_workspace,
    build_portfolio_workspace,
    build_storage_overview_workspace,
    build_strategy_library_workspace,
)


def _build_market_tabs(
    window: Any,
    *,
    main_mod: Any,
    startup_step_fn: Callable[[str], None],
) -> tuple[QTabWidget, Any, Any, Any, Any]:
    """建立市場探索分頁群與每日決策首頁。"""

    print("[MainWindow] 創建市場探索視圖...")
    startup_step_fn("正在建立市場工作區")
    market_tabs = QTabWidget()

    print("[MainWindow] 創建大盤指數視圖...")
    market_regime = main_mod.MarketRegimeView(
        regime_service=window.regime_service, parent=window
    )
    market_tabs.addTab(market_regime, "大盤指數")
    print("[MainWindow] 大盤指數視圖創建成功")

    # 指數原始歷史價格獨立於 Regime 判斷，並由有界唯讀 reader 提供。
    window.taiex_history_view = main_mod.TaiexHistoryView(
        main_mod.TaiexHistoryReader(getattr(window.config, "db_file", None)).read,
        parent=window,
    )
    market_tabs.addTab(window.taiex_history_view, "加權指數走勢")

    window.industry_theme_map_view = main_mod.IndustryThemeMapView(
        parent=window,
        build_latest_snapshot_callback=window._build_latest_theme_research_snapshot,
    )
    window.industry_theme_map_view.stockSelected.connect(window._open_theme_research_stock)
    if hasattr(window.industry_theme_map_view, "snapshotBuilt"):
        window.industry_theme_map_view.snapshotBuilt.connect(window._on_theme_snapshot_built)
    window.theme_note_service = main_mod.ThemeResearchNoteService(window.journal_service)
    window.theme_research_notes_widget = main_mod.ThemeResearchNotesWidget(
        window.theme_note_service,
        parent=window.industry_theme_map_view,
        auto_refresh=False,
    )
    theme_layout = window.industry_theme_map_view.content.layout()
    window.theme_research_notes_panel = main_mod.CollapsibleSectionPanel(
        "研究筆記與已保存內容",
        collapsed=True,
        parent=window.industry_theme_map_view.content,
    )
    window.theme_research_notes_panel.setObjectName("industryThemeNotesDisclosure")
    window.theme_research_notes_panel.toggle_button.setAccessibleName("展開研究筆記與已保存內容")
    window.theme_research_notes_panel.content_layout.addWidget(window.theme_research_notes_widget)
    theme_layout.insertWidget(theme_layout.count() - 1, window.theme_research_notes_panel)
    if hasattr(window.industry_theme_map_view, "register_notes_panel"):
        window.industry_theme_map_view.register_notes_panel(window.theme_research_notes_panel)
    if hasattr(window.industry_theme_map_view, "enable_focus_tabs"):
        window.industry_theme_map_view.enable_focus_tabs("radar")
    window.industry_theme_map_view.snapshotChanged.connect(window.theme_research_notes_widget.set_snapshot)
    window.theme_research_notes_widget.openSnapshotRequested.connect(window._open_theme_note_snapshot)
    window._configure_product_theme_catalog()

    print("[MainWindow] 創建強弱勢排行整合視圖...")
    strength_board = main_mod.MarketStrengthBoardView(
        screening_service=window.screening_service,
        watchlist_service=window.watchlist_service,
        parent=window,
    )
    if hasattr(strength_board, "stockResearchRequested"):
        strength_board.stockResearchRequested.connect(window._open_stock_research_context)
    market_tabs.addTab(strength_board, "強弱勢排行")
    print("[MainWindow] 強弱勢排行整合視圖創建成功")

    print("[MainWindow] 創建主力流向視圖...")
    smart_money_composition = main_mod.build_smart_money_composition(
        config=window.config,
        broker_flow_service=window.broker_flow_service,
        market_frame_loader=getattr(window, "decision_market_frame_loader", None),
        dependencies={
            "DecisionMarketFrameLoader": main_mod.DecisionMarketFrameLoader,
            "SQLiteSmartMoneyPriceProvider": main_mod.SQLiteSmartMoneyPriceProvider,
            "SmartMoneySemanticService": main_mod.SmartMoneySemanticService,
        },
    )
    window.decision_market_frame_loader = smart_money_composition.market_frame_loader
    window.smart_money_semantic_service = smart_money_composition.service
    smart_money_flow = main_mod.SmartMoneyFlowView(
        broker_flow_service=window.broker_flow_service,
        watchlist_service=window.watchlist_service,
        smart_money_semantic_service=window.smart_money_semantic_service,
        parent=window,
    )
    market_tabs.addTab(smart_money_flow, main_mod.BROKER_FLOW_PAGE_LABEL)
    print("[MainWindow] 主力流向視圖創建成功")
    market_tabs.addTab(window.industry_theme_map_view, "產業與題材")
    market_tabs.currentChanged.connect(
        lambda _index: window.theme_research_notes_widget.refresh_notes()
        if market_tabs.currentWidget() is window.industry_theme_map_view
        and window.industry_theme_map_view.snapshot is not None
        else None
    )

    def on_market_tab_changed(index: int) -> None:
        """當市場觀察 tab 被點擊時，檢查是否需要載入數據。"""

        current_widget = market_tabs.widget(index)
        if current_widget is market_regime:
            market_regime.load_data_if_needed()
        elif current_widget is window.taiex_history_view:
            window.taiex_history_view.load_data_if_needed()
        elif current_widget is strength_board:
            strength_board.load_data_if_needed()
        elif current_widget is smart_money_flow:
            smart_money_flow.load_data_if_needed()

    market_tabs.currentChanged.connect(on_market_tab_changed)
    window._on_market_tab_changed = on_market_tab_changed
    print("[MainWindow] 市場探索標籤頁創建成功")

    # 市場總覽是 Decision Desk 的唯一實例，固定置於市場探索首頁。
    print("[MainWindow] 開始建立每日決策來源...")
    startup_step_fn("正在建立每日決策")
    try:
        window.decision_desk_snapshot_repository = main_mod.DecisionDeskSnapshotRepository(
            window.config,
            read_only=True,
        )
        window.decision_desk_builder = window._create_decision_desk_builder()
        decision_desk_view: Any = main_mod.DecisionDeskView(
            decision_desk_builder=window.decision_desk_builder,
            snapshot_repository=window.decision_desk_snapshot_repository,
            navigate_to_smart_money_callback=window.show_smart_money_flow_for_stock,
            capture_snapshot_callback=window._capture_latest_decision_desk_snapshot,
            parent=window,
        )
        window.decision_desk_view = decision_desk_view
        if hasattr(decision_desk_view, "snapshotCaptured"):
            decision_desk_view.snapshotCaptured.connect(window._on_decision_desk_snapshot_captured)
        if hasattr(decision_desk_view, "stockResearchRequested"):
            decision_desk_view.stockResearchRequested.connect(window._open_stock_research_context)
        if hasattr(decision_desk_view, "savedRecommendationRequested"):
            decision_desk_view.savedRecommendationRequested.connect(
                window._open_decision_desk_saved_recommendation
            )
        print("[MainWindow] 每日決策來源建立成功")
    except Exception as e:
        print(f"[MainWindow] 警告：每日決策來源初始化失敗：{e}")
        decision_desk_view = QLabel(f"每日決策初始化失敗，已降級顯示：{e}")
        decision_desk_view.setWordWrap(True)
        window.decision_desk_view = decision_desk_view

    market_tabs.insertTab(0, decision_desk_view, "市場總覽")
    market_tabs.setCurrentIndex(0)
    return market_tabs, market_regime, strength_board, smart_money_flow, decision_desk_view


def _build_workbench_view(
    window: Any,
    *,
    main_mod: Any,
    startup_step_fn: Callable[[str], None],
) -> QWidget:
    """建立統一決策工作台（唯讀 DTO/service 邊界）。"""

    print("[MainWindow] 開始建立決策工作台...")
    startup_step_fn("正在建立決策工作台")
    try:
        window.learning_projection_service = main_mod.RecommendationLearningEvidenceProjectionService(
            window.config,
            cost_lane="banktaiwan_estimated_research",
        )
        window.legacy_learning_projection_service = main_mod.RecommendationLearningEvidenceProjectionService(
            window.config,
            cost_lane="legacy_fixed_bp",
        )
        window.workbench_source_service = main_mod.WorkbenchSourceService(
            window.config,
            learning_evidence_projection_service=window.learning_projection_service,
            journal_paths=window.journal_storage_selection.paths,
            legacy_journal_read_only=window.journal_storage_selection.legacy_read_only,
        )
        window.research_console_source_service = main_mod.ResearchConsoleSourceService(
            projection_path=window._research_console_projection_path(),
            p0_audit_path=window._p0_source_audit_path(),
            p0_license_evidence_path=window._p0_license_evidence_path(),
            p0_decision_path=window._p0_source_decision_path(),
            p0_formal_db_path=getattr(window.config, "db_file", None),
            p0_monthly_revenue_availability_path=getattr(
                window.config, "monthly_revenue_availability_file", None
            ),
        )
        workbench_view: QWidget = main_mod.UnifiedDecisionWorkbenchView(
            source_service=window.workbench_source_service,
            research_console_source_service=window.research_console_source_service,
            learning_projection_service=window.learning_projection_service,
            legacy_learning_projection_service=window.legacy_learning_projection_service,
            replay_summary_json=window._default_workbench_replay_summary_path(),
            evidence_rehearsal_dashboard=window._controlled_rehearsal_dashboard(),
            navigate_to_daily_decision_callback=window._open_workbench_daily_decision,
            navigate_to_market_explore_callback=window._open_workbench_market_explore,
            navigate_to_industry_themes_callback=window._open_workbench_industry_themes,
            navigate_to_evidence_review_callback=window._open_workbench_evidence_review,
            navigate_to_portfolio_callback=window._open_workbench_portfolio,
            navigate_to_portfolio_position_callback=window._open_workbench_position_health,
            navigate_to_watchlist_callback=lambda: window._select_main_workspace("watchlist"),
            navigate_to_stock_research_callback=window._open_stock_research_context,
            navigate_to_update_callback=lambda: window._select_main_workspace("update"),
            navigate_to_recommendation_callback=lambda: window._select_main_workspace("recommendation"),
            navigate_to_backtest_callback=window._open_backtest_for_workbench_advice_contract,
            navigate_to_saved_recommendation_callback=window._open_workbench_saved_recommendation,
            navigate_to_research_history_callback=window._open_workbench_advice_research_history,
            save_advice_research_decision_callback=window._save_workbench_advice_research_decision,
            auto_refresh=True,
            async_refresh=True,
            parent=window,
        )
        window.workbench_view = workbench_view
        window.industry_theme_map_view.snapshotChanged.connect(workbench_view.set_theme_research_snapshot)
        workbench_view.set_theme_research_snapshot(window.industry_theme_map_view.snapshot)
        print("[MainWindow] 決策工作台建立成功")
        return workbench_view
    except Exception as e:
        print(f"[MainWindow] 警告：決策工作台初始化失敗：{e}")
        fallback = QLabel(f"決策工作台初始化失敗，已降級顯示：{e}")
        fallback.setWordWrap(True)
        window.workbench_view = fallback
        return fallback


def _build_recommendation_and_watchlist(
    window: Any,
    market_tabs: QTabWidget,
    *,
    main_mod: Any,
    startup_step_fn: Callable[[str], None],
) -> tuple[Any, QWidget]:
    """建立推薦分析與觀察清單工作區，並完成研究書籤接線。"""

    print("[MainWindow] 創建推薦分析視圖...")
    startup_step_fn("正在建立推薦工作區")
    recommendation = main_mod.RecommendationView(
        recommendation_service=window.recommendation_service,
        daily_market_research_service=window.daily_market_research_screener_service,
        regime_service=window.regime_service,
        watchlist_service=window.watchlist_service,
        config=window.config,
        universe_service=window.universe_service,
        journal_service=window.journal_service,
        personal_policy_path=window.personal_policy_config_path,
        auto_load_daily=False,
        defer_initial_regime_load=True,
        parent=window,
    )
    # 連接一鍵送回測信號（Phase 3.3；透過 lazy property 按需建立回測頁）
    recommendation.sendToBacktestRequested.connect(
        lambda config: window._handle_send_to_backtest(window.backtest_view, config)
    )
    if hasattr(recommendation, "stockResearchRequested"):
        recommendation.stockResearchRequested.connect(window._open_stock_research_context)
    if hasattr(recommendation, "returnToDailyDecisionRequested"):
        recommendation.returnToDailyDecisionRequested.connect(window._return_to_daily_decision_source)
    if hasattr(recommendation, "savedResearchToWorkbenchRequested"):
        recommendation.savedResearchToWorkbenchRequested.connect(
            window._open_manual_saved_research_in_workbench
        )
    window.recommendation_view = recommendation
    daily_price = recommendation.daily_market_research_view
    daily_price.priceStockResearchRequested.connect(window._open_price_stock_research)
    daily_price.price_stock_workspace_available = True
    window._mount_technical_official_research(recommendation)
    window._mount_personal_h20_research(recommendation)
    window._connect_daily_market_cohort_view(recommendation, market_tabs)
    print("[MainWindow] 推薦分析視圖創建成功")

    startup_step_fn("正在建立觀察清單")
    watchlist_widget: QWidget
    if window.watchlist_service is not None:
        try:
            print("[MainWindow] 創建觀察清單視圖...")
            watchlist = main_mod.WatchlistView(
                watchlist_service=window.watchlist_service,
                config=window.config,
                parent=window,
                async_initial_load=True,
            )
            if hasattr(watchlist, "sendToBacktestRequested"):
                watchlist.sendToBacktestRequested.connect(
                    lambda config: window._handle_send_to_backtest(window.backtest_view, config)
                )
            window.watchlist_view = watchlist
            window.watchlist_product_layout = main_mod.WatchlistProductLayout(watchlist)
            if not window.watchlist_product_layout.install():
                raise RuntimeError("無法安裝自選與研究收藏導覽")
            window.watchlist_product_layout.comparisonRequested.connect(
                window._open_composite_research_bookmark
            )
            from scripts.scheduled.personal_h20_bookmark_read_session import (
                read_personal_h20_research_bookmark_with_session,
            )

            h20_market_root, h20_config_path = window._personal_h20_configuration()
            watchlist.configure_personal_h20_bookmarks(
                config_path=h20_config_path,
                market_root=h20_market_root,
                bookmark_state_reader=read_personal_h20_research_bookmark_with_session,
                sqlite_read_root=window._personal_h20_sqlite_read_root(),
                require_sqlite_copy=True,
            )
            watchlist.personalH20BookmarkStateReady.connect(window._open_personal_h20_bookmark_state)
            window._connect_research_bookmark_routes(recommendation, watchlist)
            if hasattr(watchlist, "stockResearchRequested"):
                watchlist.stockResearchRequested.connect(window._open_stock_research_context)
            elif hasattr(watchlist, "stockAnalysisRequested"):
                watchlist.stockAnalysisRequested.connect(window.show_smart_money_flow_for_stock)
            watchlist_widget = watchlist
            print("[MainWindow] 觀察清單視圖創建成功")
        except Exception as e:
            print(f"[MainWindow] 警告：無法創建觀察清單標籤: {e}")
            import traceback

            print(f"[MainWindow] 詳細堆疊追蹤:\n{traceback.format_exc()}")
            watchlist_widget = QLabel(f"觀察清單初始化失敗，已降級顯示：{e}")
            watchlist_widget.setWordWrap(True)
            window.watchlist_view = watchlist_widget
    else:
        print("[MainWindow] 觀察清單服務不可用，跳過觀察清單標籤")
        watchlist_widget = QLabel("觀察清單服務不可用。")
        watchlist_widget.setWordWrap(True)
        window.watchlist_view = watchlist_widget
    return recommendation, watchlist_widget


def _build_runtime_widget(
    window: Any,
    *,
    main_mod: Any,
    startup_step_fn: Callable[[str], None],
) -> QWidget:
    """建立 Runtime Observatory 監控工作區。"""

    startup_step_fn("正在建立執行監控")
    try:
        print("[MainWindow] 初始化 Runtime Observatory...")
        runtime_composition = main_mod.build_runtime_ui_composition(
            project_root=window.application_settings.runtime_state_root,
            parent=window,
            scheduled_output_root=Path(window.config.output_root) / "scheduled",
            dependencies={
                "RuntimeController": main_mod.RuntimeController,
                "QtRuntimeBridge": main_mod.QtRuntimeBridge,
                "RuntimeView": main_mod.RuntimeView,
                "EnvironmentReadinessService": main_mod.EnvironmentReadinessService,
                "QTimer": QTimer,
            },
            environment_roots=(
                Path(window.config.data_root),
                Path(window.config.output_root),
            ),
            defer_until_visible=True,
        )
        window.runtime_controller = runtime_composition.controller
        window.runtime_bridge = runtime_composition.bridge
        window.runtime_view = runtime_composition.view
        window.runtime_timer = runtime_composition.timer
        print("[MainWindow] Runtime Observatory 整合完成")
        return runtime_composition.view
    except Exception as re:
        print(f"[MainWindow] 警告: Runtime Observatory 初始化失敗: {re}")
        runtime_widget = QLabel(f"Runtime 初始化失敗，已降級顯示：{re}")
        runtime_widget.setWordWrap(True)
        return runtime_widget


def _build_stock_research_workspace(
    window: Any,
    recommendation: Any,
    *,
    main_mod: Any,
    startup_step_fn: Callable[[str], None],
) -> None:
    """建立個股研究工作區、研究時間軸服務與綜合選股殼層。"""

    startup_step_fn("正在建立個股研究")
    price_note_service = main_mod.PinnedStockResearchNoteService(window.journal_service)
    report_note_service = main_mod.StockResearchReportNoteService(window.journal_service)
    window.research_timeline_service = main_mod.ResearchTimelineService(
        window.journal_service,
        price_note_service=price_note_service,
        report_note_service=report_note_service,
        theme_note_service=window.theme_note_service,
    )
    window.research_evidence_comparison_service = main_mod.ResearchEvidenceComparisonService(
        window.research_timeline_service,
        window.stock_research_report_service,
    )
    window.stock_research_workspace = main_mod.StockResearchWorkspace(
        window.stock_research_report_service,
        journey_service=window.decision_outcome_journey_service,
        continuity_controller=window.decision_continuity_controller,
        price_note_service=price_note_service,
        report_note_service=report_note_service,
        parent=window,
    )
    # 原入口與筆記共用同服務證明；每個 worker 仍重新核對全部來源原件。
    price_source_scope_factory = price_note_service.source_read_scope
    price_source_readers = (
        getattr(getattr(window, "watchlist_view", None), "price_bookmark_controls", None),
        getattr(
            getattr(getattr(window, "recommendation_view", None), "daily_market_research_view", None),
            "technical_price_view",
            None,
        ),
    )
    for price_source_reader in price_source_readers:
        configure_scope = getattr(price_source_reader, "set_source_read_scope_factory", None)
        if callable(configure_scope):
            configure_scope(price_source_scope_factory)

    ws = window.stock_research_workspace
    ws.returnRequested.connect(window._return_from_stock_research_report)
    ws.priceResearchReturnRequested.connect(window._return_from_price_stock_research)
    ws.priceNoteSourceRequested.connect(window._open_price_bookmark_state)
    ws.favoriteRequested.connect(window._favorite_stock_detail)
    ws.priceComparisonRequested.connect(window._compare_price_stock_detail)
    ws.prepareBacktestRequested.connect(window._prepare_stock_detail_backtest)
    ws.sourceContextShown.connect(
        lambda context: window.research_session_store.set_stock_context(context, source="stock_workspace")
    )
    ws.report_view.createAnalysisRequested.connect(window._prepare_stock_research_analysis)
    ws.report_view.research_bookmark_context_resolver = window._resolve_research_bookmark_stock
    ws.report_view.theme_member_context_resolver = window._resolve_theme_member_stock
    ws.report_view.rankBookmarkRequested.connect(window._save_original_ranking_bookmark)
    ws.latestResearchRequested.connect(window._open_latest_bookmark_research)
    ws.currentQuoteRequested.connect(window._open_current_stock_quote)
    ws.report_view.activeContextChanged.connect(
        lambda context: window.research_session_store.set_stock_context(context, source="stock_research")
    )
    ws.report_view.activeContextChanged.connect(window._clear_stock_chart_markers)
    ws.report_view.reportLoaded.connect(window._load_stock_chart_markers)
    ws.report_view.activeContextChanged.connect(window._handle_personal_h20_context_changed)
    ws.report_view.reportLoaded.connect(window._offer_personal_h20_product)
    ws.report_view.personalH20Requested.connect(window._load_personal_h20_product)
    ws.report_view.reportLoaded.connect(window._record_stock_lookup_recent_report)
    ws.personalH20SavedRecheckRequested.connect(window._recheck_personal_h20_saved_evidence)

    h20_widget = getattr(window, "personal_h20_research_widget", None)
    if h20_widget is not None:
        h20_widget.setProperty("v2_screener_ml_route", True)
    window.unified_screener_workspace = main_mod.UnifiedScreenerWorkspace(
        recommendation,
        daily_list=main_mod.DailyRecommendationList(window.config.output_root),
    )


def _build_realtime_and_timeline_workspaces(
    window: Any,
    workspace_stack: Any,
    add_workspace: Callable[[str, QWidget], int],
    *,
    main_mod: Any,
    project_root: Path,
) -> None:
    """建立即時看盤、個股查詢首頁、延遲工作區佔位頁與研究時間軸。"""

    window.stock_lookup_landing = main_mod.StockLookupLanding(window, embedded_search=False)
    add_workspace("stock_lookup", window.stock_lookup_landing)
    window.realtime_market_view = main_mod.RealtimeMarketView(window.watchlist_service, parent=window)

    def read_live_positions() -> tuple[list[dict[str, str]], str]:
        return [
            {"stock_code": item.stock_code, "stock_name": item.stock_name, "source": "manual"}
            for item in window.portfolio_service.list_positions()
        ], "手動持倉帳本 · 行情由富邦更新"

    def read_live_recommendations() -> tuple[list[dict[str, str]], str]:
        from app_module.scheduled_recommendation_status import read_daily_scheduled_recommendation

        result = read_daily_scheduled_recommendation(window.config.output_root)
        model, pointer = result.read_model, result.pointer
        if model is None or pointer is None:
            return [], "尚無可用的保存推薦名單"
        execution, legacy = model.execution, model.legacy_result
        items = (
            execution.items
            if execution is not None
            else legacy.recommendations
            if legacy is not None
            else ()
        )
        label = (
            "每日推薦"
            if pointer.decision_date == result.today and not result.latest_issue
            else "前次保存推薦"
        )
        return [
            {"stock_code": item.stock_code, "stock_name": item.stock_name, "source": "manual"}
            for item in items
        ], f"{label} · 決策日 {pointer.decision_date.isoformat()}"

    window.realtime_market_view.source_readers.update(
        {
            "我的持倉": read_live_positions,
            "每日推薦": read_live_recommendations,
        }
    )
    add_workspace("realtime_market", window.realtime_market_view)
    report_view = window.stock_research_workspace.report_view
    window.realtime_quote_panel = main_mod.InlineRealtimeQuoteWidget(report_view.identity_quote_row)
    if hasattr(report_view, "attach_realtime_quote_panel"):
        report_view.attach_realtime_quote_panel(window.realtime_quote_panel)
    else:
        report_view.identity_quote_layout.insertWidget(
            1, window.realtime_quote_panel, 0, Qt.AlignmentFlag.AlignVCenter
        )
    window.realtime_market_view.attach_stock_panel(window.realtime_quote_panel)
    workspace_stack.currentChanged.connect(window._sync_realtime_market)
    window.stock_research_workspace.content_stack.currentChanged.connect(window._sync_realtime_market)
    window.stock_research_workspace.report_tabs.currentChanged.connect(window._sync_realtime_market)
    window.stock_research_workspace.report_view.activeContextChanged.connect(window._sync_realtime_market)

    window._lazy_workspace_factories["strategy_library"] = lambda: build_strategy_library_workspace(window)
    strategy_library_placeholder = QWidget(window)
    strategy_library_placeholder.setObjectName("lazyWorkspacePlaceholder_strategy_library")
    add_workspace("strategy_library", strategy_library_placeholder)

    window._lazy_workspace_factories["storage"] = lambda: build_storage_overview_workspace(
        window, project_root=project_root
    )
    storage_placeholder = QWidget(window)
    storage_placeholder.setObjectName("lazyWorkspacePlaceholder_storage")
    add_workspace("storage", storage_placeholder)

    window.research_timeline_view = main_mod.ResearchTimelineView(
        window.research_timeline_service,
        window.decision_outcome_journey_service,
        parent=window,
        auto_refresh=False,
        db_path=window.config.db_file,
    )
    if hasattr(window.workbench_view, "overview_scroll_area"):
        window.recent_research_widget = main_mod.RecentResearchWidget(window.workbench_view)
        window.workbench_view.mount_recent_research_widget(
            window.recent_research_widget, window._open_recent_research
        )
        window.research_timeline_view.resultReady.connect(window.recent_research_widget.set_result)
        window.research_timeline_view.readUnavailable.connect(window.recent_research_widget.set_unavailable)
        window.recent_research_widget.originalRequested.connect(window._open_recent_report_original)
    window.research_timeline_view.refresh()
    window.research_timeline_view.openOriginalRequested.connect(window._open_timeline_original)
    window.research_timeline_view.compareEvidenceRequested.connect(window._compare_timeline_evidence)
    window.research_timeline_view.paperPrerequisitesRequested.connect(
        window._check_timeline_paper_prerequisites
    )
    if hasattr(window.research_timeline_view, "returnRequested"):
        window.research_timeline_view.returnRequested.connect(window._return_from_portfolio_timeline)
    timeline_page = QWidget(window)
    timeline_layout = QVBoxLayout(timeline_page)
    timeline_layout.setContentsMargins(0, 0, 0, 0)
    for label, tab_key in (("手動筆記與編輯 →", "journal"), ("生命週期研究 →", "lifecycle")):
        button = QPushButton(label, window.research_timeline_view)
        button.setObjectName(f"timelineLegacyAction_{tab_key}")
        button.setProperty("variant", "secondary")
        button.clicked.connect(lambda _checked=False, key=tab_key: window._open_timeline_legacy(key))
        window.research_timeline_view.page_header.add_action(button)
    timeline_layout.addWidget(window.research_timeline_view, 1)
    add_workspace("research_timeline", timeline_page)
    workspace_stack.currentChanged.connect(window._timeline_evidence_workspace_changed)


def setup_main_window_ui(
    window: Any,
    *,
    startup_step_fn: Callable[[str], None],
    project_root: Path,
) -> None:
    """建構 MainWindow 全部工作區、殼層導覽與訊號接線。"""

    import ui_qt.main as main_mod

    print("[MainWindow] 開始設置 UI...")
    try:
        shell = QWidget()
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        workspace_stack = main_mod.AdaptiveWorkspaceStack()
        workspace_widgets: dict[str, QWidget] = {}

        def add_workspace(key: str, widget: QWidget) -> int:
            workspace_widgets[key] = widget
            return workspace_stack.addWidget(widget)

        print("[MainWindow] 創建數據更新視圖...")
        startup_step_fn("正在建立更新工作區")
        update_view = main_mod.UpdateView(
            update_service=window.update_service,
            parent=window,
            p0_source_audit_path=window._p0_source_audit_path(),
            p0_license_evidence_path=window._p0_license_evidence_path(),
            p0_source_decision_path=window._p0_source_decision_path(),
            data_update_status_path=window._data_update_status_path(),
            data_update_history_path=window._data_update_history_path(),
            data_freshness_status_path=window._data_freshness_status_path(),
            tpex_status_path=window._tpex_status_path(),
            program_readiness_path=window._program_readiness_path(),
            program_readiness_live_inspection=True,
        )
        window.update_view = update_view
        print("[MainWindow] 數據更新視圖創建成功")

        market_tabs, market_regime, strength_board, smart_money_flow, decision_desk_view = _build_market_tabs(
            window, main_mod=main_mod, startup_step_fn=startup_step_fn
        )
        workbench_view = _build_workbench_view(
            window, main_mod=main_mod, startup_step_fn=startup_step_fn
        )

        # 非首頁重型工作區延遲建構（均在 GUI thread 按需建立、訊號僅接一次）
        window._lazy_workspace_factories = {}
        window._lazy_workspace_built = set()
        window._backtest_view_instance = None
        window._backtest_product_layout_instance = None
        window._portfolio_view_instance = None
        window._strategy_library_view_instance = None
        window._storage_overview_view_instance = None

        window._lazy_workspace_factories["backtest"] = lambda: build_backtest_workspace(window)
        backtest_placeholder = QWidget(window)
        backtest_placeholder.setObjectName("lazyWorkspacePlaceholder_backtest")

        recommendation, watchlist_widget = _build_recommendation_and_watchlist(
            window, market_tabs, main_mod=main_mod, startup_step_fn=startup_step_fn
        )

        window._lazy_workspace_factories["portfolio"] = lambda: build_portfolio_workspace(window)
        portfolio_placeholder = QWidget(window)
        portfolio_placeholder.setObjectName("lazyWorkspacePlaceholder_portfolio")

        window.smart_money_flow = smart_money_flow
        window.market_tabs = market_tabs

        runtime_widget = _build_runtime_widget(
            window, main_mod=main_mod, startup_step_fn=startup_step_fn
        )
        _build_stock_research_workspace(
            window, recommendation, main_mod=main_mod, startup_step_fn=startup_step_fn
        )

        startup_step_fn("正在完成介面配置")
        workspace_instances = {
            "workbench": workbench_view,
            "market_explore": main_mod.MarketAnalysisWorkspace(
                market_tabs,
                {
                    "summary": decision_desk_view,
                    "index": market_regime,
                    "taiex_history": window.taiex_history_view,
                    "strength_board": strength_board,
                    "flow": smart_money_flow,
                    "cohort": window.daily_market_cohort_view,
                },
                parent=window,
            ),
            "recommendation": recommendation,
            "backtest": backtest_placeholder,
            "watchlist": watchlist_widget,
            "stock_research": window.stock_research_workspace,
            "portfolio": portfolio_placeholder,
            "update": update_view,
            "runtime": runtime_widget,
        }
        for definition in WORKSPACE_DEFINITIONS:
            add_workspace(definition.key, workspace_instances[definition.key])

        _build_realtime_and_timeline_workspaces(
            window, workspace_stack, add_workspace, main_mod=main_mod, project_root=project_root
        )

        workspace_items = tuple(
            main_mod.NavigationItem(definition.key, definition.label, icon=definition.icon)
            for definition in PRIMARY_NAVIGATION
        )
        window.left_navigation = main_mod.LeftNavigationWidget(
            workspace_items, parent=window, primary_mode=True
        )
        window.workspace_stack = workspace_stack
        window.workspace_widgets = workspace_widgets
        window.tabs = workspace_stack
        window.product_shell = main_mod.ProductShell(
            window, stock_directory=Path(window.config.meta_data_dir) / "companies.csv"
        )
        window.stock_research_workspace.workspaceReturnRequested.connect(window.product_shell.return_to_source)
        window.stock_research_workspace.report_view.sourceBrokerRequested.connect(
            window._open_report_source_broker
        )
        window.stock_research_workspace.quickStockSelected.connect(window.product_shell._open_general_stock)
        window.stock_research_workspace.quickSearchRequested.connect(window.product_shell.search_query)
        window.stock_lookup_landing.stockSelected.connect(window.product_shell._open_general_stock)
        window.stock_lookup_landing.searchRequested.connect(window.product_shell.search_query)
        window.realtime_market_view.stockResearchRequested.connect(window.product_shell._open_general_stock)
        for source in (window.realtime_market_view, window.industry_theme_map_view, strength_board):
            if hasattr(source, "brokerResearchRequested"):
                source.brokerResearchRequested.connect(window.open_branch_research)
        if hasattr(smart_money_flow, "stockResearchRequested"):
            smart_money_flow.stockResearchRequested.connect(window._open_broker_stock_research)
        smart_money_flow.returnRequested.connect(window._return_from_broker_research)
        workspace_stack.currentChanged.connect(window._invalidate_stale_origins_on_navigation)
        market_tabs.currentChanged.connect(window._invalidate_stale_origins_on_navigation)
        window.realtime_market_view.watchlistChanged.connect(window._on_realtime_watchlist_changed)
        watchlist_widget_ref = getattr(window, "watchlist_view", None)
        if watchlist_widget_ref is not None and hasattr(watchlist_widget_ref, "refresh_from_external"):
            window.realtime_market_view.watchlistGroupChanged.connect(watchlist_widget_ref.refresh_from_external)
        if watchlist_widget_ref is not None and hasattr(watchlist_widget_ref, "watchlistGroupChanged"):
            watchlist_widget_ref.watchlistGroupChanged.connect(window.realtime_market_view.refresh_from_external)
        if watchlist_widget_ref is not None and hasattr(watchlist_widget_ref, "watchlistUpdated"):
            watchlist_widget_ref.watchlistUpdated.connect(
                lambda: window.realtime_market_view.refresh_from_external(
                    getattr(watchlist_widget_ref, "_active_watchlist_id", None)
                )
            )
        window._refresh_stock_lookup_watchlist()
        market_tabs.currentChanged.connect(lambda _index: window.product_shell.market_section_changed())
        recommendation.result_source_tabs.currentChanged.connect(
            lambda _index: window.product_shell.research_section_changed()
        )
        screener_pages = getattr(window.unified_screener_workspace, "result_pages", None)
        if screener_pages is not None:
            screener_pages.currentChanged.connect(
                lambda _index: window.product_shell.research_section_changed()
            )
        window.left_navigation.workspaceSelected.connect(window.product_shell.activate_group)

        content = QWidget(shell)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(window.product_shell)
        content_layout.addWidget(workspace_stack, 1)
        shell_layout.addWidget(window.left_navigation)
        shell_layout.addWidget(content, 1)
        window.left_navigation.set_current_key("workbench")
        window.workspace_stack.setCurrentWidget(workspace_widgets["workbench"])
        if window.width() <= 1260:
            window.left_navigation.set_collapsed(True)
            window._navigation_collapsed_by_window = True

        window.setCentralWidget(shell)
        print("[MainWindow] UI 設置完成")

        main_mod.sanitize_button_texts(window)

        window.statusBar().showMessage("就緒")
        window.session_context_strip = main_mod.SessionContextStrip(
            window.research_session_store, window
        )
        if hasattr(window.session_context_strip, "returnToSourceRequested"):
            window.session_context_strip.returnToSourceRequested.connect(window._return_to_research_source)
        if hasattr(window.session_context_strip, "returnToStockRequested"):
            window.session_context_strip.returnToStockRequested.connect(
                lambda: window._select_main_workspace("stock_research")
            )
        window.statusBar().addPermanentWidget(window.session_context_strip, 1)
    except Exception as e:
        print("[MainWindow] 錯誤：設置 UI 失敗")
        print(f"[MainWindow] 錯誤類型: {type(e).__name__}")
        print(f"[MainWindow] 錯誤訊息: {str(e)}")
        import traceback

        print(f"[MainWindow] 詳細堆疊追蹤:\n{traceback.format_exc()}")
        raise
