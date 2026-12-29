"""MainWindow 研究來源路由、官方技術研究掛載與跨頁個股研究協調。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app_module.research_session import ResearchStockContextDTO
from ui_qt.main_window_navigation_returns import _BrokerReportReturn
from ui_qt.views.market_analysis_workspace import COHORT_PAGE_LABEL
from ui_qt.views.daily_market_cohort_view import DailyMarketCohortView
from ui_qt.views.theme_member_navigation import ThemeMemberNavigation


def open_broker_stock_research(window: Any, context: ResearchStockContextDTO) -> None:
    """從分點研究開啟個股研究並保存精確分點返回上下文。"""

    flow = window.smart_money_flow
    if (
        not isinstance(context, ResearchStockContextDTO)
        or flow._dashboard_snapshot is None
        or flow._dashboard_as_of_date is None
        or context.stock_code != flow._requested_stock_code
        or context.data_date != flow._dashboard_as_of_date.isoformat()
    ):
        window.statusBar().showMessage("分點來源已改變，未開啟其他股票。", 6000)
        return
    window._broker_report_return = _BrokerReportReturn(
        context.stock_code,
        context.data_date,
        flow._dashboard_period,
        flow._dashboard_scope,
        flow._requested_as_of_date,
        flow._dashboard_snapshot,
        flow.scanner_table.currentIndex().row(),
        flow.page_scroll_area.verticalScrollBar().value(),
    )
    window._open_stock_research_context(context)


def show_smart_money_flow_for_stock(
    window: Any,
    stock_code: str,
    as_of_date: str | None = None,
) -> None:
    """切換至券商分點買賣超，並定位至該個股（優先保留來源日與返回上下文）。"""

    try:
        resolved_date: str | None = as_of_date
        if resolved_date is None:
            market_tabs = getattr(window, "market_tabs", None)
            desk = getattr(window, "decision_desk_view", None)
            if (
                market_tabs is not None
                and desk is not None
                and market_tabs.currentWidget() is desk
            ):
                snapshot = getattr(desk, "_last_snapshot", None)
                snap_date = getattr(snapshot, "as_of_date", None)
                if isinstance(snap_date, date) and not isinstance(snap_date, datetime):
                    resolved_date = snap_date.isoformat()
                elif isinstance(snap_date, str) and snap_date.strip():
                    resolved_date = snap_date.strip()
        opener = getattr(window, "open_branch_research", None)
        flow = getattr(window, "smart_money_flow", None)
        if (
            callable(opener)
            and flow is not None
            and callable(getattr(flow, "open_stock_context", None))
            and opener(stock_code, resolved_date)
        ):
            return
        window._select_main_workspace("market_explore")
        if hasattr(window, "market_tabs") and hasattr(window, "smart_money_flow"):
            for j in range(window.market_tabs.count()):
                if window.market_tabs.widget(j) == window.smart_money_flow:
                    window.market_tabs.setCurrentIndex(j)
                    break
            window.smart_money_flow.select_stock(stock_code)
    except Exception as e:
        import traceback

        QMessageBox.critical(
            window,
            "下鑽錯誤",
            f"無法開啟券商分點買賣超：\n{str(e)}\n\n{traceback.format_exc()}",
        )


def coerce_stock_research_context(value: object) -> ResearchStockContextDTO | None:
    """將頁面 signal 正規化成可放入 session store 的唯讀 DTO。"""

    if isinstance(value, ResearchStockContextDTO):
        return value
    if isinstance(value, Mapping):
        fields = {
            "stock_code",
            "stock_name",
            "decision_date",
            "data_date",
            "result_id",
            "identity_status",
            "source_snapshot_id",
            "source_snapshot_hash",
            "profile_id",
            "profile_version",
            "source_id",
            "source_version",
            "mapping_source_id",
            "mapping_version",
            "mapping_observed_date",
            "source_kind",
            "source_label",
            "source_workspace",
            "ml_scope_mode",
            "daily_snapshot_root",
            "daily_snapshot_cohort_id",
            "daily_snapshot_condition_keys",
            "daily_snapshot_combine_mode",
            "rank_context",
        }
        payload = {key: value.get(key, "") for key in fields}
        # 舊頁面未提供排名來源時，保留 optional DTO 的 None；明示錯誤仍由 DTO 拒絕。
        payload["rank_context"] = value.get("rank_context")
        if not str(payload.get("stock_code") or "").strip():
            return None
        return ResearchStockContextDTO(**payload)
    return None


def prepare_stock_research_analysis(window: Any, code: str) -> None:
    """從個股研究帶入代號至推薦分析範圍欄位。"""

    view = window.workspace_widgets.get("recommendation")
    scope = getattr(view, "research_scope_input", None)
    if scope is None:
        window.statusBar().showMessage("推薦分析入口未就緒，請檢查模組狀態。")
        return
    scope.setText(code)
    window._select_main_workspace("recommendation")
    window.statusBar().showMessage(
        f"已指定研究股票 {code}；檢查策略後執行並保存，再返回個股研究明確選取來源。"
    )


def open_price_stock_research(window: Any, stock: object, selection: object) -> None:
    """同源價格選股下鑽，不使用一般價庫或覆寫研究來源身份。"""

    if getattr(window, "_shutdown_close_requested", False):
        return
    workspace = getattr(window, "stock_research_workspace", None)
    if workspace is None:
        return
    try:
        workspace.show_price_research(stock, selection)
    except (TypeError, ValueError) as exc:
        window.statusBar().showMessage(f"原價格研究來源不一致，未切換個股：{exc}")
        return
    window._historical_research_return = None
    window._select_main_workspace("stock_research")
    pending = getattr(window, "_timeline_pending_price_entry", None)
    window._timeline_pending_price_entry = None
    window._timeline_detail_entry = None
    if pending is not None:
        from app_module.daily_market_technical_universe_price_bookmark_v1 import (
            DailyMarketTechnicalUniversePriceBookmarkV1,
        )

        bookmark = DailyMarketTechnicalUniversePriceBookmarkV1.from_json(
            pending.reference.source.bookmark_json
        )
        if bookmark.selected.to_dict() == selection.to_dict():
            window._timeline_detail_entry = pending
            window.product_shell.set_detail_origin("journal")


def open_theme_research_stock(window: Any, stock_code: str) -> None:
    """題材下鑽沿既有研究 context；保持原頁，不混合兩份行情。"""

    view = getattr(window, "industry_theme_map_view", None)
    snapshot = getattr(view, "snapshot", None)
    if snapshot is None or view.is_busy() or getattr(window, "_shutdown_close_requested", False):
        return
    mapped = [row for row in snapshot.mapping if row.stock_id == stock_code]
    if not mapped:
        return
    navigation = view.capture_selected_member_navigation(expected_stock_code=stock_code)
    if navigation is None or navigation.snapshot_ref is not snapshot:
        window.statusBar().showMessage("請先明選目前題材的成員；未沿用其他題材或版本。")
        return
    context = ResearchStockContextDTO(
        stock_code=stock_code,
        stock_name=dict(navigation.member_names).get(stock_code, ""),
        data_date=snapshot.report.data_date.isoformat(),
        source_snapshot_id=snapshot.identity_sha256,
        source_snapshot_hash=snapshot.identity_sha256,
        source_id="local.theme_research_snapshot",
        source_version=snapshot.identity_sha256,
        mapping_version=snapshot.report.mapping_snapshot_date,
        source_kind="industry_theme_snapshot",
        source_workspace="market_explore",
        source_label="產業與題材／自選本機研究版本",
        ml_scope_mode="current_stock_research",
    )
    window._industry_theme_navigation = navigation
    window._industry_theme_origin = context
    save_scroll = getattr(view, "save_selected_member_scroll_position", None)
    if callable(save_scroll):
        save_scroll()
    window._open_stock_research_context(context)
    window.statusBar().showMessage("已開個股研究；題材版本與一般行情各標日期，不合併資料。")


def open_report_source_broker(window: Any, context: object) -> None:
    """依個股研究報告目前來源脈絡開啟對應分點研究，並保留精確返回上下文。"""

    workspace = getattr(window, "stock_research_workspace", None)
    if (
        not isinstance(context, ResearchStockContextDTO)
        or workspace is None
        or window.workspace_stack.currentWidget() is not workspace
        or workspace.content_stack.currentWidget() is not workspace.general_report_page
        or workspace.report_tabs.currentWidget() is not workspace.report_view
        or workspace.report_view.context != context
    ):
        window.statusBar().showMessage("個股研究來源已改變，未開啟分點。", 6000)
        return
    if context.source_kind == "industry_theme_snapshot":
        window._open_theme_stock_broker(context)
        return
    allowed_kinds = {
        "explicit_latest_stock_research",
        "portfolio",
        "manual",
        "paper_portfolio_snapshot",
        "watchlist",
        "watchlist_current_stock_research",
        "watchlist_latest_request",
        "daily_market_research_snapshot",
    }
    eligible = context.source_kind in allowed_kinds or (
        context.source_kind == "recommendation_result"
        and context.source_workspace == "portfolio"
    )
    if not eligible:
        window.statusBar().showMessage("此研究來源未授權直接切換至分點研究。", 6000)
        return
    raw_date = str(context.data_date or "").strip()
    if not raw_date and context.result_id:
        window.statusBar().showMessage("已鎖定歷史版本未提供有效資料日，不以最新分點替代。", 6000)
        return
    if raw_date:
        try:
            if date.fromisoformat(raw_date).isoformat() != raw_date:
                raise ValueError("invalid date")
        except ValueError:
            window.statusBar().showMessage("研究來源資料日格式無效，未開啟分點。", 6000)
            return
    window.open_branch_research(context.stock_code, raw_date or None)


def open_theme_stock_broker(window: Any, context: object) -> None:
    """保留題材快照身分及資料日，避免用現況分點代替歷史來源。"""

    workspace = window.stock_research_workspace
    if (
        not isinstance(context, ResearchStockContextDTO)
        or window.workspace_stack.currentWidget() is not workspace
        or workspace.content_stack.currentWidget() is not workspace.general_report_page
        or workspace.report_tabs.currentWidget() is not workspace.report_view
        or workspace.report_view.context != context
    ):
        window.statusBar().showMessage("個股研究來源已改變，未開啟分點。", 6000)
        return
    state = window._current_theme_member_navigation(context)
    if (
        state is None
        or context.stock_code not in state[0].member_stock_codes
        or context.data_date != state[0].source_data_date
    ):
        window.statusBar().showMessage("原題材版本、日期或選取無法核驗，未改用最新資料。", 6000)
        return
    window.open_branch_research(context.stock_code, context.data_date)


def current_theme_member_navigation(
    window: Any,
    context: ResearchStockContextDTO,
) -> tuple[ThemeMemberNavigation, ThemeMemberNavigation] | None:
    """只接受原題材版本、篩選與原選列仍未變的成員集合。"""

    view = getattr(window, "industry_theme_map_view", None)
    navigation = getattr(window, "_industry_theme_navigation", None)
    if (
        getattr(window, "_shutdown_close_requested", False)
        or context != getattr(window, "_industry_theme_origin", None)
        or not isinstance(navigation, ThemeMemberNavigation)
        or view is None
        or view.is_busy()
    ):
        return None
    current = view.capture_selected_member_navigation()
    if current is None or not navigation.matches(current):
        return None
    return navigation, current


def resolve_theme_member_stock(
    window: Any,
    context: ResearchStockContextDTO,
    stock_code: str,
) -> ResearchStockContextDTO | None:
    """同題材換股只替換代碼／名稱，來源頁保留最初選列。"""

    workspace = getattr(window, "stock_research_workspace", None)
    if (
        workspace is None
        or workspace.report_view.context != context
        or window.workspace_stack.currentWidget() is not window.workspace_widgets["stock_research"]
        or workspace.content_stack.currentWidget() is not workspace.general_report_page
    ):
        return None
    state = window._current_theme_member_navigation(context)
    if state is None:
        return None
    navigation, current = state
    resolved = navigation.resolve_context(context, stock_code, current)
    if resolved is None:
        return None
    window._industry_theme_origin = resolved
    return resolved


def open_stock_research_context(window: Any, value: object) -> None:
    """接收保存結果／觀察清單的下鑽 context 並開啟單股研究頁。"""

    window._historical_research_return = None
    window._timeline_pending_price_entry = None
    window._timeline_detail_entry = None

    context = window._coerce_stock_research_context(value)
    if context is None or not context.stock_code:
        return
    window._daily_market_cohort_origin = (
        context
        if context.source_kind == "daily_market_research_snapshot"
        and context.source_workspace == "market_explore"
        else None
    )
    if context.source_kind == "paper_portfolio_snapshot" and context.source_workspace == "portfolio":
        portfolio_view = getattr(window, "portfolio_view", None)
        capture_state = getattr(portfolio_view, "capture_origin_state", None)
        window._paper_stock_research_origin = (
            context,
            capture_state() if callable(capture_state) else None,
        )
    else:
        window._paper_stock_research_origin = None
    store = getattr(window, "research_session_store", None)
    if store is not None:
        setter = getattr(store, "set_stock_context", None)
        if callable(setter):
            setter(context, source="stock_drilldown")
        else:
            # 與測試替身／舊 host 相容；正式 store 會走 set_stock_context。
            from app_module.research_session import StockResearchContextChanged

            dispatch = getattr(store, "dispatch", None)
            if callable(dispatch):
                dispatch(
                    StockResearchContextChanged(
                        context=context,
                        stock_code=context.stock_code,
                        stock_name=context.stock_name,
                        decision_date=context.decision_date,
                        data_date=context.data_date,
                        result_id=context.result_id,
                        identity_status=context.identity_status,
                        source_snapshot_id=context.source_snapshot_id,
                        source_snapshot_hash=context.source_snapshot_hash,
                        profile_id=context.profile_id,
                        profile_version=context.profile_version,
                        source_id=context.source_id,
                        source_version=context.source_version,
                        mapping_source_id=context.mapping_source_id,
                        mapping_version=context.mapping_version,
                        mapping_observed_date=context.mapping_observed_date,
                        source_kind=context.source_kind,
                        source_label=context.source_label,
                        source_workspace=context.source_workspace,
                        ml_scope_mode=context.ml_scope_mode,
                        rank_context=context.rank_context,
                        source="stock_drilldown",
                    )
                )
    report_service = getattr(window, "stock_research_report_service", None)
    if report_service is None:
        # 與舊 host／最小測試替身相容；正式 MainWindow 會走共用報告入口。
        legacy_route = getattr(window, "show_smart_money_flow_for_stock", None)
        if callable(legacy_route):
            legacy_route(context.stock_code)
        return

    workspace = getattr(window, "stock_research_workspace", None)
    if workspace is None:
        return
    workspace.set_context(
        context,
        stock_codes=window._stock_codes_for_research_context(context),
    )
    window._select_main_workspace("stock_research")


def mount_technical_official_research(window: Any, recommendation: Any) -> None:
    """官方對照使用獨立來源分頁，未指定來源不自動讀取或建立。"""

    from ui_qt.views.daily_market_technical_official_disposition_view import (
        DailyMarketTechnicalOfficialDispositionView,
    )

    view = DailyMarketTechnicalOfficialDispositionView(
        getattr(window.config, "technical_official_disposition_read_root", None),
        parent=recommendation,
    )
    window.technical_official_research_view = view
    recommendation.result_source_tabs.addTab(view, "官方市場／處置研究")
    view.bookmark_button.setText("收藏原研究")
    view.bookmarkPrepared.connect(window._save_technical_official_bookmark)
    view.comparisonReady.connect(window._show_technical_official_comparison)

    from ui_qt.views.daily_market_technical_official_disposition_ma_view import (
        DailyMarketTechnicalOfficialDispositionMaView,
    )

    ma_view = DailyMarketTechnicalOfficialDispositionMaView(
        getattr(window.config, "technical_official_disposition_read_root", None),
        parent=recommendation,
    )
    window.technical_official_ma_research_view = ma_view
    recommendation.result_source_tabs.addTab(ma_view, "四均線／官方對照研究")
    ma_view.bookmarkPrepared.connect(window._save_technical_official_bookmark)

    from data_module.official_trading_calendar import OfficialTradingCalendar
    from data_module.recommendation_current_fundamental_provider import (
        RecommendationCurrentFundamentalProvider,
    )
    from ui_qt.views.daily_market_technical_official_disposition_revenue_view import (
        DailyMarketTechnicalOfficialDispositionRevenueView,
        DailyRevenueSourceConfigV2,
    )

    calendar_db = Path(window.config.db_file)
    calendar_cache_path = window.config.official_calendar_cache_path

    def owner_calendar_factory() -> OfficialTradingCalendar:
        return OfficialTradingCalendar(db_path=calendar_db, calendar_cache_path=calendar_cache_path)

    provider = getattr(
        getattr(
            getattr(window, "recommendation_service", None),
            "recommendation_input_preparer",
            None,
        ),
        "current_fundamental_provider",
        None,
    )
    daily_reader = getattr(window, "daily_monthly_revenue_research_reader", None)
    daily_factory = getattr(window, "daily_monthly_revenue_research_reader_factory", None)
    daily_config = None
    if type(provider) is RecommendationCurrentFundamentalProvider and (
        daily_reader is not None or daily_factory is not None
    ):
        from app_module.daily_market_technical_official_disposition_revenue_archived_storage_v3 import (
            read_archived_revenue_binding_source_roots_v3,
        )

        frozen_binding_environment = dict(window.application_settings.environment)

        def source_roots_for_archived_research() -> tuple[Path, ...]:
            for path_key, hash_key in (
                ("MONTHLY_REVENUE_COHORT_BINDING_PATH", "MONTHLY_REVENUE_COHORT_BINDING_SHA256"),
                ("MONTHLY_REVENUE_SERIES_BINDING_PATH", "MONTHLY_REVENUE_SERIES_BINDING_SHA256"),
            ):
                if path_key in frozen_binding_environment or hash_key in frozen_binding_environment:
                    if path_key not in frozen_binding_environment or hash_key not in frozen_binding_environment:
                        raise ValueError("月營收來源目錄需要完整固定 binding 與外部 SHA")
                    return read_archived_revenue_binding_source_roots_v3(
                        Path(frozen_binding_environment[path_key]),
                        expected_binding_sha256=frozen_binding_environment[hash_key],
                    )
            raise ValueError("月營收來源目錄沒有明示固定 binding")

        daily_config = DailyRevenueSourceConfigV2(
            provider=provider,
            protected_roots=(Path(window.config.data_root), Path(window.config.output_root)),
            reader=daily_reader,
            reader_factory=daily_factory,
            exact_reader_factory=getattr(
                window, "daily_monthly_revenue_research_exact_reader_factory", None
            ),
            use_archived_sources=True,
            source_roots_provider=source_roots_for_archived_research,
            formal_monthly_quality_database=Path(window.config.db_file),
            owner_calendar_factory=owner_calendar_factory,
        )

    revenue_view = DailyMarketTechnicalOfficialDispositionRevenueView(
        getattr(window.config, "technical_official_disposition_read_root", None),
        parent=recommendation,
        daily_source_config_v2=daily_config,
        formal_monthly_quality_database=Path(window.config.db_file),
        owner_calendar_factory=owner_calendar_factory,
    )
    window.technical_official_revenue_research_view = revenue_view
    recommendation.result_source_tabs.addTab(revenue_view, "均線／月營收／官方對照研究")
    revenue_view.bookmarkPrepared.connect(window._save_technical_official_bookmark)
    revenue_view.stockResearchRequested.connect(window._open_revenue_stock_research)

    from ui_qt.views.daily_market_technical_official_disposition_composite_view import (
        DailyMarketTechnicalOfficialDispositionCompositeView,
    )

    composite_view = DailyMarketTechnicalOfficialDispositionCompositeView(
        getattr(window.config, "technical_official_disposition_read_root", None),
        parent=recommendation,
    )
    window.technical_official_composite_research_view = composite_view
    recommendation.result_source_tabs.addTab(composite_view, "官方市場與技術條件研究")
    composite_view.bookmarkPrepared.connect(window._save_composite_research_bookmark)

    from ui_qt.views.daily_market_technical_official_disposition_composite_view_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewV2,
    )

    composite_price_view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(
        getattr(window.config, "technical_official_disposition_read_root", None),
        parent=recommendation,
    )
    window.technical_official_composite_price_research_view = composite_price_view
    recommendation.result_source_tabs.addTab(composite_price_view, "官方條件與價格研究")
    composite_price_view.bookmarkPrepared.connect(window._save_composite_research_bookmark)
    composite_price_view.stockResearchRequested.connect(window._open_composite_price_stock_research)


def open_composite_price_stock_research(window: Any, value: object) -> None:
    """由同一已核選股列開一般個股研究；行情與來源事實保持分離。"""

    from app_module.daily_market_technical_official_disposition_composite_bookmark_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeSelectionV2,
    )

    view = getattr(window, "technical_official_composite_price_research_view", None)
    if (
        getattr(window, "_shutdown_close_requested", False)
        or type(value) is not DailyMarketTechnicalOfficialDispositionCompositeSelectionV2
        or view is None
        or view.create_stock_research_origin() != value
    ):
        return
    version = view.screener_workflow_snapshot().result_version
    date_label = (version.decision_date if version is not None else None) or "未知"
    context = ResearchStockContextDTO(
        stock_code=value.stock_code,
        result_id=value.selection_identity_sha256,
        source_snapshot_id=value.query_identity_sha256,
        source_snapshot_hash=value.selection_identity_sha256,
        source_id="official_price.saved_selection",
        source_kind="official_price_saved_selection",
        source_label=f"股價條件選股決策日 {date_label}；個股行情另讀，來源可得時間未知",
        source_workspace="recommendation",
        ml_scope_mode="current_stock_research",
    )
    window._official_price_research_origin = (context, value)
    window._open_stock_research_context(context)


def return_to_composite_price_stock_research(
    window: Any, context: ResearchStockContextDTO
) -> bool:
    """返回仍保持同一已核查詢、頁面及列的股價條件檢視。"""

    origin = getattr(window, "_official_price_research_origin", None)
    view = getattr(window, "technical_official_composite_price_research_view", None)
    if (
        origin is None
        or origin[0] != context
        or view is None
        or not view.restore_stock_research_origin(origin[1])
    ):
        window.statusBar().showMessage("原股價條件來源、查詢或選取已改變；未以同股其他結果替代。")
        return False
    window._select_main_workspace("recommendation")
    tabs = window.recommendation_view.result_source_tabs
    with QSignalBlocker(tabs):
        tabs.setCurrentWidget(view)
    return True


def open_revenue_stock_research(window: Any, value: object) -> None:
    """由明選的月營收原結果開一般個股報告；不搬入財務值或行情。"""

    from ui_qt.views.revenue_stock_research_origin import RevenueStockResearchOrigin

    view = getattr(window, "technical_official_revenue_research_view", None)
    if (
        getattr(window, "_shutdown_close_requested", False)
        or type(value) is not RevenueStockResearchOrigin
        or view is None
        or view.create_stock_research_origin() != value
    ):
        return
    decision_date = view.stock_research_origin_decision_date(value) or "未知"
    context = ResearchStockContextDTO(
        stock_code=value.stock_code,
        result_id=value.origin_sha256,
        source_snapshot_id=value.query_identity_sha256,
        source_snapshot_hash=value.origin_sha256,
        source_id="official_monthly_revenue.saved_selection",
        source_kind="official_revenue_saved_selection",
        source_label=f"月營收選股決策日 {decision_date}；個股行情另讀，來源可得時間未知",
        source_workspace="recommendation",
        ml_scope_mode="current_stock_research",
    )
    window._official_revenue_research_origin = (context, value)
    window._open_stock_research_context(context)


def return_to_revenue_stock_research(
    window: Any, context: ResearchStockContextDTO
) -> bool:
    """只返回仍保持同一已核查詢、頁面及列的營收檢視。"""

    origin = getattr(window, "_official_revenue_research_origin", None)
    view = getattr(window, "technical_official_revenue_research_view", None)
    if (
        origin is None
        or origin[0] != context
        or view is None
        or not view.restore_stock_research_origin(origin[1])
    ):
        window.statusBar().showMessage("原月營收來源、查詢或選取已改變；未以同股其他結果替代。")
        return False
    window._select_main_workspace("recommendation")
    tabs = window.recommendation_view.result_source_tabs
    with QSignalBlocker(tabs):
        tabs.setCurrentWidget(view)
    return True


def show_technical_official_comparison(window: Any, value: object) -> None:
    """並列同來源已核事實，保留原結果頁與各股獨立捲動。"""

    from ui_qt.views.daily_market_technical_official_disposition_view import (
        DailyMarketTechnicalOfficialDispositionComparisonV1,
        format_technical_official_research_row_v1,
    )

    if type(value) is not DailyMarketTechnicalOfficialDispositionComparisonV1:
        return
    view = getattr(window, "technical_official_research_view", None)
    result = getattr(view, "current_result", None)
    if result is None or result.query.query_identity_sha256 != value.query_identity_sha256:
        return
    if getattr(window, "_shutdown_close_requested", False):
        return
    previous = getattr(window, "_technical_official_comparison_dialog", None)
    if previous is not None:
        previous.close()
    dialog = QDialog(window)
    dialog.setWindowTitle("原研究股票比較")
    layout = QVBoxLayout(dialog)
    hint = QLabel("比較沿用同一份已核來源與條件；未知資料保持未知，不產生推薦或買賣指令。")
    hint.setWordWrap(True)
    layout.addWidget(hint)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    columns = QWidget()
    column_layout = QHBoxLayout(columns)
    for selection in value.items:
        group = QGroupBox(selection.stock_code)
        group.setMinimumWidth(220)
        content = QVBoxLayout(group)
        facts = QTextEdit()
        facts.setReadOnly(True)
        facts.setPlainText(format_technical_official_research_row_v1(selection.row))
        content.addWidget(facts)
        column_layout.addWidget(group)
    scroll.setWidget(columns)
    layout.addWidget(scroll, 1)
    close = QPushButton("關閉比較，返回原研究")
    close.clicked.connect(dialog.close)
    layout.addWidget(close)
    dialog.resize(1100, 700)
    window._technical_official_comparison_dialog = dialog
    dialog.show()


def connect_daily_market_cohort_view(window: Any, recommendation: Any, market_tabs: Any) -> None:
    """盤勢讀名單的同一 verified snapshot，不另啟日期不同的計算。"""

    daily = recommendation.daily_market_research_view

    def open_list() -> None:
        daily.research_sections.setCurrentWidget(daily.snapshot_page)
        window._select_main_workspace("recommendation")
        recommendation.result_source_tabs.setCurrentWidget(daily)
        workspace = getattr(window, "unified_screener_workspace", None)
        if workspace is not None:
            workspace.select_widget(daily.snapshot_page)

    shared_consumers = []
    for index in range(market_tabs.count()):
        consumer = market_tabs.widget(index)
        bind_source = getattr(consumer, "set_shared_research_source", None)
        if callable(bind_source):
            bind_source(daily)
            shared_consumers.append(consumer)
    window.shared_market_consumers = tuple(shared_consumers)

    cohort_view = DailyMarketCohortView(daily, open_list, parent=window)
    cohort_view.stockResearchRequested.connect(window._open_stock_research_context)
    window.daily_market_cohort_view = cohort_view
    market_tabs.addTab(cohort_view, COHORT_PAGE_LABEL)
    market_tabs.currentChanged.connect(
        lambda index: cohort_view.on_first_open()
        if market_tabs.widget(index) is cohort_view
        else None
    )


def stock_codes_for_research_context(
    window: Any,
    context: ResearchStockContextDTO,
) -> tuple[str, ...]:
    """只從來源頁現有 model 取代碼，供研究頁上一檔／下一檔。"""

    if context.source_kind == "industry_theme_snapshot":
        state = window._current_theme_member_navigation(context)
        return state[0].member_stock_codes if state is not None else ()

    if (
        context.source_workspace == "recommendation"
        and context.source_kind == "original_stock_ranking"
        and context.rank_context is not None
    ):
        return context.rank_context.eligible_stock_codes
    if (
        context.source_workspace == "recommendation"
        and context.source_kind == "daily_market_research_snapshot"
    ):
        view = getattr(window, "recommendation_view", None)
        getter = getattr(view, "research_snapshot_stock_codes", None)
        return tuple(getter()) if callable(getter) else ()
    if (
        context.source_workspace == "watchlist"
        and context.source_kind
        in {
            "daily_market_research_snapshot",
            "original_stock_ranking_bookmark",
        }
    ):
        view = getattr(window, "watchlist_view", None)
        getter = getattr(view, "research_bookmark_stock_codes", None)
        return tuple(getter(context)) if callable(getter) else ()
    if context.source_workspace == "watchlist":
        view = getattr(window, "watchlist_view", None)
        model = getattr(view, "stocks_model", None)
    elif context.source_workspace == "portfolio":
        view = getattr(window, "portfolio_view", None)
        model = getattr(view, "positions_model", None)
    else:
        model = None
    getter = getattr(model, "getDataFrame", None)
    if not callable(getter):
        return ()
    try:
        frame = getter()
        values = frame.get("證券代號", ())
        return tuple(
            dict.fromkeys(
                str(value).strip()
                for value in values
                if str(value).strip() and str(value).strip() != "-"
            )
        )
    except Exception:
        return ()
