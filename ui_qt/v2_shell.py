"""V2 導覽適配器；只組織既有畫面，不持有金融計算或保存契約。"""

from __future__ import annotations

import os
from pathlib import Path
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app_module.research_session import ResearchStockContextDTO
from ui_qt.main_window_coordinator import (
    LEGACY_DEFAULT_ROUTES, ROUTE_BY_ID, routes_for_group,
)
from ui_qt.widgets.global_search_bar import GlobalSearchBar
from ui_qt.widgets.page_finder import PageFinder, GUIDES
from ui_qt.widgets.workspace_subnav import WorkspaceSubnav
from app_module.stock_search_directory import StockSearchEntry, read_stock_search_directory
from ui_qt import perf_trace
from ui_qt.workers.task_worker import TaskWorker


def _is_legacy_dispatch_enabled() -> bool:
    """回退開關：設 BALDR_SHELL_LEGACY_DISPATCH=1 時切回先切工作區、後切區段的舊流程。"""
    raw = str(os.environ.get("BALDR_SHELL_LEGACY_DISPATCH", "")).strip().lower()
    return raw in {"1", "true", "yes", "on"}


class ProductShell(QWidget):
    """統一主頁／子頁與詳情返回；保留原服務的來源驗證。"""

    def __init__(self, host, *, stock_directory: Path | None = None) -> None:
        super().__init__(host)
        self.host = host
        self.route_id = "overview"
        self._last_routes: dict[str, str] = {}
        self._activating = False
        self._detail_origin: str | None = None
        self._timeline_legacy_open = False
        self._timeline_return_focus = None
        self._preselect_section_before_workspace_switch = not _is_legacy_dispatch_enabled()
        self._global_search_expanded = False
        self._theme_auto_requested = False
        self._stock_directory_entries: tuple[StockSearchEntry, ...] = ()
        self._stock_directory_worker: TaskWorker | None = None
        self.setObjectName("baldrProductShell")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 4)
        layout.setSpacing(5)
        self.search = GlobalSearchBar(self)
        self.search.searchRequested.connect(self.search_query)
        self.finder = PageFinder(self)
        related = getattr(host.left_navigation, "relatedRequested", None)
        if related is not None:
            related.connect(self.activate_route)
        self.tools = QHBoxLayout()
        self.tools.addWidget(self.search, 1)
        self.tools.addWidget(self.finder)
        layout.addLayout(self.tools)
        self.breadcrumb_row = QWidget(self)
        self.breadcrumb_row.setObjectName("productDetailBreadcrumb")
        self.breadcrumb_row.setMaximumHeight(30)
        breadcrumb_layout = QHBoxLayout(self.breadcrumb_row)
        breadcrumb_layout.setContentsMargins(0, 0, 0, 0)
        breadcrumb_layout.setSpacing(6)
        self.breadcrumb_label = QLabel(self.breadcrumb_row)
        self.breadcrumb_label.setObjectName("productDetailBreadcrumbLabel")
        self.breadcrumb_label.setAccessibleName("個股研究原返回來源")
        breadcrumb_layout.addWidget(self.breadcrumb_label, 1)
        self.global_search_button = QPushButton("全域查找", self.breadcrumb_row)
        self.global_search_button.setObjectName("productGlobalSearchEntry")
        self.global_search_button.setAccessibleName("展開全域查找")
        self.global_search_button.setStyleSheet(
            "QPushButton#productGlobalSearchEntry { min-height: 0px; max-height: 22px; "
            "padding: 1px 6px; }"
        )
        self.global_search_button.clicked.connect(self._show_global_search)
        breadcrumb_layout.addWidget(self.global_search_button)
        self.subnav = WorkspaceSubnav(self)
        self.subnav.set_tab_predecessor(self.search.search_button)
        self.subnav.routeSelected.connect(self._on_subnav_route_selected)
        self.subnav.routeReselected.connect(self._on_route_reselected)
        layout.addWidget(self.subnav)
        self.return_button = QPushButton(self)
        self.return_button.setObjectName("productReturnToSource")
        self.return_button.setAccessibleName("返回原研究來源")
        self.return_button.setText("← 返回原來源")
        self.return_button.setProperty("variant", "secondary")
        self.return_button.setStyleSheet(
            "QPushButton#productReturnToSource { min-height: 0px; max-height: 22px; "
            "padding: 1px 6px; }"
        )
        self.return_button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.return_button.clicked.connect(self.return_to_source)
        breadcrumb_layout.addWidget(self.return_button)
        self.breadcrumb_row.hide()
        layout.addWidget(self.breadcrumb_row)
        self.route_hint = QLabel(self)
        self.route_hint.setObjectName("productRouteHint")
        self.route_hint.setWordWrap(True)
        self.route_hint.hide()
        layout.addWidget(self.route_hint)
        self.search_shortcut = QShortcut(QKeySequence("Ctrl+K"), host)
        self.search_shortcut.activated.connect(self._show_global_search)
        self.return_shortcut = QShortcut(QKeySequence("Alt+Left"), host)
        self.return_shortcut.activated.connect(self.return_to_source)
        self._refresh_navigation()
        if stock_directory is not None:
            self._load_stock_directory(stock_directory)

    def _load_stock_directory(self, path: Path) -> None:
        worker = TaskWorker(read_stock_search_directory, path)
        self._stock_directory_worker = worker
        worker.finished.connect(self._receive_stock_directory)
        worker.error.connect(lambda _error: self.search.set_context_label("名錄不可讀；各域日期依頁面標示"))

        def cleanup() -> None:
            if self._stock_directory_worker is worker:
                self._stock_directory_worker = None
            worker.deleteLater()

        worker.native_thread_finished.connect(cleanup)
        worker.start()

    def _receive_stock_directory(self, value: object) -> None:
        if getattr(self.host, "_shutdown_close_requested", False):
            return
        if isinstance(value, tuple) and all(isinstance(entry, StockSearchEntry) for entry in value):
            self._stock_directory_entries = tuple(entry for entry in value if isinstance(entry, StockSearchEntry))
            refresh = getattr(self.host, "_refresh_stock_lookup_watchlist", None)
            if callable(refresh):
                refresh()

    def _maybe_load_theme_catalog(self) -> None:
        view = self.host.industry_theme_map_view
        load = getattr(view, "load_latest_snapshot", None)
        if not self._theme_auto_requested and view.snapshot is None and callable(load):
            if load() is True:
                self._theme_auto_requested = True

    def market_section_changed(self) -> None:
        """舊首頁捷徑與返回 callback 仍能同步目前真正可見的市場／題材路由。"""
        if self._activating or self._detail_origin is not None:
            return
        if self.host.workspace_stack.currentWidget() is not self.host.workspace_widgets.get("market_explore"):
            return
        self.route_id = "themes" if self.host.market_tabs.currentWidget() is self.host.industry_theme_map_view else "market"
        self._last_routes["explore"] = self.route_id
        self._refresh_navigation()
        if self.route_id == "themes":
            self._maybe_load_theme_catalog()

    def research_section_changed(self) -> None:
        if self._activating or self._detail_origin is not None:
            return
        if self.host.workspace_stack.currentWidget() is not self.host.workspace_widgets.get("recommendation"):
            return
        adapter = getattr(self.host, "unified_screener_workspace", None)
        observation_active = getattr(adapter, "is_ml_observation_active", None)
        if callable(observation_active):
            # 「綜合選股」內的 ML 頁仍屬目前工作區。由實驗室進入者才高亮 ML 研究。
            if self.route_id == "ml" and observation_active():
                return
            self.route_id = "screener"
        else:
            current = self.host.recommendation_view.result_source_tabs.currentWidget()
            self.route_id = "ml" if current is not None and current is self._h20_source_panel() else "screener"
        self._last_routes[ROUTE_BY_ID[self.route_id].group] = self.route_id
        self._refresh_navigation()

    def portfolio_section_changed(self, section: str) -> None:
        if self._activating or self._detail_origin is not None or section not in {"positions", "paper", "journal"}:
            return
        if self.host.workspace_stack.currentWidget() is not self.host.workspace_widgets.get("portfolio"):
            return
        self.route_id = section
        self._last_routes["investment"] = section
        self._refresh_navigation()

    def activate_group(self, group: str) -> None:
        routes = routes_for_group(group)
        if routes:
            self.activate_route(self._last_routes.get(group, routes[0].route_id))

    def _on_subnav_route_selected(self, route_id: str) -> None:
        """使用者點擊子導覽分頁；點擊『個股查詢』時 續看現有報告或直達個股研究工作區。"""
        if route_id == "lookup":
            landing = getattr(self.host, "stock_lookup_landing", None)
            workspace = getattr(self.host, "stock_research_workspace", None)
            open_ctx = getattr(self.host, "_open_stock_research_context", None)
            default_code_fn = getattr(landing, "preferred_default_stock_code", None)
            if (
                landing is not None
                and workspace is not None
                and callable(open_ctx)
                and callable(default_code_fn)
            ):
                # 僅在自選清單有異動時刷新（dirty-flag 快取），避免切頁同步讀 SQLite
                refresh_lookup = getattr(self.host, "_refresh_stock_lookup_watchlist", None)
                if callable(refresh_lookup):
                    try:
                        refresh_lookup(force=False)
                    except TypeError:
                        refresh_lookup()
                report_view = getattr(workspace, "report_view", None)
                loaded_report = getattr(report_view, "_loaded_report", None)
                loaded_ctx = getattr(report_view, "context", None)
                is_price_active = bool(
                    callable(getattr(workspace, "_is_price_research_active", None))
                    and workspace._is_price_research_active()
                )
                # 若已載入一般個股研究報告且不在鎖定原來源頁，直接切回原畫面，不重跑查詢
                if (
                    (loaded_report is not None or getattr(report_view, "_active_worker", None) is not None)
                    and getattr(workspace, "_product_content_report", report_view) is report_view
                    and not is_price_active
                    and loaded_ctx is not None
                    and getattr(loaded_ctx, "source_kind", None) == "explicit_latest_stock_research"
                ):
                    self.route_id = "lookup"
                    self._last_routes[ROUTE_BY_ID["lookup"].group] = "lookup"
                    self._detail_origin = "lookup"
                    self._global_search_expanded = False
                    intent_id = perf_trace.begin_intent(self.route_id, "lookup_resume", preserve_view_state=True)
                    try:
                        self.host._select_main_workspace("stock_research", preserve_view_state=True)
                        perf_trace.mark("workspace_switched", intent_id=intent_id)
                        self._refresh_navigation()
                        perf_trace.mark("navigation_refreshed", intent_id=intent_id)
                    finally:
                        perf_trace.end_intent(intent_id)
                    return
                blocked = getattr(workspace, "general_lookup_blocked", workspace.is_busy)
                if not blocked():
                    default_code = str(default_code_fn() or "2330").strip()
                    if default_code:
                        self.route_id = "lookup"
                        self._last_routes[ROUTE_BY_ID["lookup"].group] = "lookup"
                        self._detail_origin = "lookup"
                        self._global_search_expanded = False
                        self._open_general_stock(default_code)
                        self._refresh_navigation()
                        return
        self.activate_route(route_id)

    def _on_route_reselected(self, route_id: str) -> None:
        if route_id == "journal" and self._timeline_legacy_open:
            self.activate_route("journal", preserve_view_state=True)

    def activate_route(self, route_id: str, *, preserve_view_state: bool = False) -> None:
        canonical_route_id = "operations" if route_id == "diagnostics" else route_id
        route = ROUTE_BY_ID.get(canonical_route_id)
        if route is None:
            return
        returning_timeline = self._timeline_legacy_open and canonical_route_id == "journal"
        self._timeline_legacy_open = False
        self.host._timeline_pending_price_entry = None
        self.host._timeline_detail_entry = None
        self.host._historical_research_return = None
        self._activating = True
        previous_route = self.route_id
        intent_id = perf_trace.begin_intent(
            previous_route,
            canonical_route_id,
            preserve_view_state=preserve_view_state,
        )
        try:
            self.route_id = canonical_route_id
            self._last_routes[route.group] = canonical_route_id
            self._detail_origin = None
            self._global_search_expanded = False
            perf_trace.mark("route_resolved", intent_id=intent_id, tag=route.workspace)
            # Resolve the hidden row before showing a large destination workspace.
            prepared_nav = self.subnav.isHidden() and route.group != "workbench"
            if prepared_nav:
                self._sync_subnav(route.group)
            should_select_section = (
                not preserve_view_state or canonical_route_id in {"backtests", "performance"}
            )
            section_prepared = False
            if self._preselect_section_before_workspace_switch and should_select_section:
                try:
                    prepared = self.host._select_main_workspace(
                        route.workspace,
                        preserve_view_state=preserve_view_state,
                        target_route_id=canonical_route_id,
                    )
                    section_prepared = bool(prepared)
                except TypeError:
                    if preserve_view_state:
                        self.host._select_main_workspace(route.workspace, preserve_view_state=True)
                    else:
                        self.host._select_main_workspace(route.workspace)
            elif preserve_view_state:
                self.host._select_main_workspace(route.workspace, preserve_view_state=True)
            else:
                self.host._select_main_workspace(route.workspace)
            perf_trace.mark("workspace_switched", intent_id=intent_id)
            if should_select_section:
                if section_prepared:
                    if canonical_route_id == "themes":
                        self._maybe_load_theme_catalog()
                else:
                    self._select_existing_section(canonical_route_id)
            perf_trace.mark("section_selected", intent_id=intent_id)
            self._refresh_navigation(subnav_prepared=prepared_nav)
            perf_trace.mark("navigation_refreshed", intent_id=intent_id)
        finally:
            self._activating = False
            perf_trace.end_intent(intent_id)
        if returning_timeline:
            focus = self._timeline_return_focus or self.host.research_timeline_view.entries_table
            if not self.host.isActiveWindow():
                self.host.activateWindow()
            focus.setFocus()
            self._timeline_return_focus = None

    def workspace_selected(self, key: str) -> None:
        """舊 callback 可沿原工作區 key 操作；詳情不改主頁高亮。"""
        if self._activating:
            return
        if key != "portfolio":
            self._timeline_legacy_open = False
        if key == "stock_research":
            if self._detail_origin is None:
                self._detail_origin = self.route_id
            self._global_search_expanded = False
            self._refresh_navigation()
            return
        self.host._historical_research_return = None
        route_id = LEGACY_DEFAULT_ROUTES.get(key)
        if route_id is None:
            return
        # 原 view 保留 Query、排序、選列與捲動；不重建或序列化來源。
        current = ROUTE_BY_ID[self.route_id]
        if current.workspace != key or self._detail_origin is not None:
            origin = ROUTE_BY_ID.get(self._detail_origin or "")
            self.route_id = origin.route_id if origin and origin.workspace == key else route_id
        self._detail_origin = None
        self._last_routes[ROUTE_BY_ID[self.route_id].group] = self.route_id
        self._refresh_navigation()
        if key == "recommendation":
            self.research_section_changed()
        elif key == "market_explore":
            self.market_section_changed()
        elif key == "backtest":
            self._select_existing_section(self.route_id)

    def _h20_source_panel(self) -> QWidget | None:
        panel = getattr(self.host, "personal_h20_research_panel", None)
        return panel if panel is not None else getattr(self.host, "personal_h20_research_widget", None)

    def _sync_subnav(self, group: str) -> None:
        self.subnav.set_routes(tuple((r.route_id, r.label) for r in routes_for_group(group)))
        self.subnav.set_current_route(self.route_id)
        self.subnav.setVisible(self._detail_origin is None and group not in {"workbench", "realtime"})

    def _refresh_navigation(self, *, subnav_prepared: bool = False) -> None:
        route = ROUTE_BY_ID[self.route_id]
        in_detail = self._detail_origin is not None
        self.host.left_navigation.set_current_key(route.group)
        if not subnav_prepared or self.subnav.current_route != self.route_id:
            self._sync_subnav(route.group)
        self.search.setVisible(not in_detail or self._global_search_expanded)
        guide, first, second = GUIDES["research" if in_detail else self.route_id]
        self.finder.setToolTip(guide)
        describe = getattr(self.host.left_navigation, "describe_route", None)
        if callable(describe):
            describe("個股研究" if in_detail else route.label, guide,
                     tuple((key, ROUTE_BY_ID[key].label) for key in (first, second)))
        self.finder.setVisible(not in_detail or self._global_search_expanded)
        timeline_legacy = self._timeline_legacy_open and not in_detail
        self.breadcrumb_row.setVisible(in_detail or timeline_legacy)
        self.global_search_button.setVisible(in_detail and not self._global_search_expanded)
        self.return_button.setVisible(timeline_legacy)
        workspace = getattr(self.host, "stock_research_workspace", None)
        report = getattr(workspace, "report_view", None)
        suppress = getattr(report, "set_shell_duplicate_nav_suppressed", None)
        if callable(suppress):
            suppress(in_detail)
        context_strip = getattr(self.host, "session_context_strip", None)
        if context_strip is not None:
            set_stock_page = getattr(context_strip, "set_on_stock_page", None)
            if callable(set_stock_page):
                set_stock_page(in_detail)
            suppress_strip = getattr(context_strip, "set_suppress_return_button", None)
            if callable(suppress_strip):
                suppress_strip(in_detail or timeline_legacy)
        if timeline_legacy:
            self.breadcrumb_label.setText("研究紀錄與覆盤 / 筆記與生命週期")
            self.return_button.setToolTip("返回原研究時間軸")
        if self._detail_origin is not None:
            origin_label = ROUTE_BY_ID[self._detail_origin].label
            self.breadcrumb_label.setText(f"個股研究  /  {origin_label}")
            self.return_button.setToolTip(f"返回原研究來源：{origin_label}")
        hint = (
            "模型研究專區：未取得正式決策資格，預測不等於實際成果。"
            if self.route_id == "ml" and self._detail_origin is None and self._h20_source_panel() is None
            else ""
        )
        self.route_hint.setText(hint)
        self.route_hint.setVisible(bool(hint))

    def _show_global_search(self) -> None:
        """詳情頁以明確入口展開同一個全域搜尋欄。"""

        if self._detail_origin is not None:
            self._global_search_expanded = True
            self._refresh_navigation()
        self.search.setVisible(True)
        self.search.focus_search()

    def _select_existing_section(self, route_id: str) -> None:
        host = self.host
        if route_id in {"market", "themes"}:
            target = host.industry_theme_map_view if route_id == "themes" else host.decision_desk_view
            host.market_tabs.setCurrentWidget(target)
            if route_id == "themes":
                self._maybe_load_theme_catalog()
        elif route_id in {"positions", "paper"}:
            select = getattr(host.portfolio_view, "select_v2_section", None)
            if callable(select):
                select(route_id)
        elif route_id in {"backtests", "performance"}:
            layout = getattr(host, "backtest_product_layout", None)
            if layout is not None:
                layout.set_workspace_section(route_id)
                return
            bv = getattr(host, "backtest_view", None)
            panel = getattr(bv, "result_panel", None)
            set_collapsed = getattr(bv, "_set_config_panel_collapsed", None)
            if route_id == "performance":
                if callable(set_collapsed):
                    set_collapsed(True)
                if panel is not None:
                    panel.focus_result_tab("registry")
            elif route_id == "backtests":
                if callable(set_collapsed):
                    set_collapsed(False)
        elif route_id == "storage":
            view = getattr(host, "storage_overview_view", None)
            if view is not None:
                view.refresh_if_needed()
        elif route_id in {"screener", "ml"}:
            adapter = getattr(host, "unified_screener_workspace", None)
            if adapter is not None:
                adapter.set_ml_mode(route_id == "ml")
                return
            view = host.recommendation_view
            tabs = view.result_source_tabs
            ml = self._h20_source_panel()
            for index in range(tabs.count()):
                tabs.setTabVisible(index, route_id == "ml" if tabs.widget(index) is ml else route_id != "ml")
            if route_id == "ml" and ml is not None:
                tabs.setCurrentWidget(ml)
            elif route_id == "screener":
                tabs.setCurrentIndex(0)
        elif route_id == "lookup":
            landing = getattr(host, "stock_lookup_landing", None)
            if landing is not None:
                refresh_lookup = getattr(host, "_refresh_stock_lookup_watchlist", None)
                if callable(refresh_lookup):
                    try:
                        refresh_lookup(force=False)
                    except TypeError:
                        refresh_lookup()

    def return_to_source(self) -> None:
        if self._timeline_legacy_open:
            self.activate_route("journal", preserve_view_state=True)
            return
        if self._detail_origin is None:
            return
        historical_return = getattr(self.host, "_return_from_latest_historical_research", None)
        if callable(historical_return) and historical_return():
            return
        timeline_return = getattr(self.host, "_return_from_timeline_detail", None)
        if callable(timeline_return) and timeline_return():
            return
        workspace = self.host.stock_research_workspace
        price = getattr(workspace, "price_research_context", None)
        is_price = getattr(workspace, "_is_price_research_active", None)
        if price is not None and (
            is_price() if callable(is_price)
            else workspace.content_stack.currentWidget() is workspace.price_research_view
        ):
            # 經過詳情按鈕既有的來源配對驗證，再由它發出原 typed selection。
            workspace.price_research_view.return_button.click()
            return
        context = getattr(workspace.report_view, "context", None)
        if (context is not None and context.source_kind == "explicit_latest_stock_research"
                and context.source_workspace in {"stock_research", "stock_lookup"}):
            self.activate_route(self._detail_origin, preserve_view_state=True)
            return
        self.host._return_from_stock_research_report()

    def set_detail_origin(self, route_id: str) -> None:
        """原件驗證完成後，由 Main 明確指定跨域回訪的原頁。"""
        if route_id not in ROUTE_BY_ID:
            raise ValueError("未知的返回來源")
        self.route_id = route_id
        self._detail_origin = route_id
        self._refresh_navigation()

    def search_query(self, query: str) -> None:
        """只搜尋已載入的題材映射；一般查股另由既有報告 reader 決定資格。"""
        query = query.strip()
        if not query:
            return
        previous_menu = getattr(self, "_search_menu", None)
        if previous_menu is not None:
            previous_menu.close()
            previous_menu.deleteLater()
        menu = QMenu(self.search)
        menu.setObjectName("globalSearchResults")
        general_entries: dict[str, StockSearchEntry | None] = {
            entry.code: entry for entry in self._stock_directory_entries
            if query.casefold() in entry.name.casefold() or query == entry.code
        }
        if query.isascii() and query.isdigit() and 4 <= len(query) <= 6:
            # 代碼直查不依賴名錄；有名錄時與名稱結果合併成同一個一般查詢入口。
            general_entries.setdefault(query, None)
        if general_entries:
            menu.addSection("一般個股研究｜目前可用資料｜建議先選")
        general_matches = sorted(general_entries.items())
        for code, entry in general_matches[:20]:
            description = f"{code} {entry.name}（{entry.market_label}）" if entry else code
            action = menu.addAction(f"開啟一般個股研究：{description}")
            action.setToolTip(
                "建議先選這個入口：開啟一般個股研究，使用目前可讀來源；"
                "各資料日期與限制會在研究頁標示。"
                "此入口不沿用保存題材版本，返回按鈕會回到原搜尋頁面。"
            )
            action.triggered.connect(lambda _checked=False, code=code: self._open_general_stock(code))
        if len(general_matches) > 20:
            omitted = menu.addAction(
                f"一般個股僅顯示前 20 筆，共 {len(general_matches)} 筆；請縮小搜尋範圍。"
            )
            omitted.setEnabled(False)
        view = self.host.industry_theme_map_view
        snapshot = view.snapshot
        matches: set[tuple[str, str]] = set()
        stocks: dict[tuple[str, str], set[tuple[str, str]]] = {}
        if snapshot is not None:
            identity = snapshot.identity_sha256
            for row in snapshot.mapping:
                if query.casefold() in (row.chain_name + " " + row.theme_name).casefold():
                    matches.add((row.chain_name, row.theme_name))
                if query == row.stock_id or query.casefold() in row.stock_name.casefold():
                    stocks.setdefault((row.stock_id, row.stock_name), set()).add(
                        (row.chain_name, row.theme_name)
                    )
            report = getattr(snapshot, "report", None)
            data_date = getattr(report, "data_date", None)
            date_label = data_date.isoformat() if hasattr(data_date, "isoformat") else "未知"
            version_label = f"題材資料日 {date_label}"
            theme_options = None
            if stocks or matches:
                menu.addSection(f"保存題材版本｜需明選題材（{version_label}）")
                theme_options = menu.addMenu(
                    f"另看保存題材版本（{len(stocks)} 檔股票／{len(matches)} 個題材）"
                )
                theme_options.setToolTip(
                    f"這是已載入的保存快照（{version_label}），與一般個股研究分開。"
                    "請明選題材後才會開啟該版本的研究；返回可回到原搜尋頁面。"
                )
                theme_options.menuAction().setToolTip(theme_options.toolTip())
            stock_matches = sorted(stocks)
            for code, name in stock_matches[:15]:
                assert theme_options is not None
                available_rows = getattr(view, "_rows_by_theme", {})
                member_themes = sorted(stocks[(code, name)])
                for chain, theme in member_themes[:30]:
                    row = available_rows.get((chain, theme))
                    available = row is not None and code in row.stock_ids
                    action = theme_options.addAction(
                        f"{code} {name}｜{chain}／{theme}"
                        + ("" if available else "（成員資料不可用）")
                    )
                    action.setToolTip("請明選這檔股票所屬的題材，再開啟同版本個股研究。")
                    action.setEnabled(available)
                    action.setToolTip(f"題材資料日 {date_label}；版本識別 {identity}")
                    action.triggered.connect(
                        lambda _checked=False, code=code, chain=chain, theme=theme, identity=identity:
                        self._open_theme_stock(code, chain, theme, identity)
                    )
                if len(member_themes) > 30:
                    omitted = theme_options.addAction(
                        f"{code} 尚有 {len(member_themes) - 30} 個題材未列出；前往產業與題材完整查看。"
                    )
                    omitted.triggered.connect(
                        lambda _checked=False: self.activate_route("themes")
                    )
            if len(stock_matches) > 15:
                omitted = theme_options.addAction(
                    f"另有 {len(stock_matches) - 15} 檔股票未列出；前往產業與題材完整查看。"
                )
                omitted.triggered.connect(
                    lambda _checked=False: self.activate_route("themes")
                )
            for chain, theme in sorted(matches)[:20]:
                assert theme_options is not None
                action = theme_options.addAction(f"{chain}／{theme}")
                action.setToolTip(f"保留已載入的題材研究版本；版本識別 {identity}")
                action.triggered.connect(lambda _checked=False, chain=chain, theme=theme, identity=identity:
                                         self._open_theme(chain, theme, identity))
            if len(matches) > 20:
                omitted = theme_options.addAction(
                    f"另有 {len(matches) - 20} 個題材未列出；前往產業與題材完整查看。"
                )
                omitted.triggered.connect(
                    lambda _checked=False: self.activate_route("themes")
                )
        else:
            if not general_entries:
                unavailable = menu.addAction(
                    "無可用結果：此搜尋沒有一般個股命中。"
                )
                unavailable.setEnabled(False)
            menu.addSection("保存題材版本｜需先載入並明選")
            action = menu.addAction("前往產業與題材載入版本，再搜尋題材／成員…")
            action.setToolTip(
                "題材搜尋使用已保存版本。先到產業與題材載入版本，再回來搜尋並明選題材或成員；"
                "這不會改變一般個股研究的來源。"
            )
            action.triggered.connect(lambda _checked=False: self.activate_route("themes"))
        if not menu.actions():
            action = menu.addAction("無可用結果；可輸入股票代號，或先在產業與題材載入合法版本。")
            action.setEnabled(False)
        # 由使用者明選才切換；保留 menu 物件直到 popup 關閉。
        self._search_menu = menu
        menu.popup(self.search.mapToGlobal(self.search.rect().bottomLeft()))

    def _open_general_stock(self, code: str) -> None:
        workspace = self.host.stock_research_workspace
        blocked = getattr(workspace, "general_lookup_blocked", workspace.is_busy)
        if blocked():
            self.host.statusBar().showMessage("請等目前讀取或保存完成，再另開一般查詢。")
            return
        self.host._open_stock_research_context(ResearchStockContextDTO(
            stock_code=code, source_kind="explicit_latest_stock_research",
            source_label="使用者明選的一般個股查詢（獨立現況）",
            source_workspace="stock_lookup", ml_scope_mode="current_stock_research",
        ))

    def _theme_identity_is_current(self, identity: str) -> bool:
        view = self.host.industry_theme_map_view
        snapshot = view.snapshot
        if view.is_busy() or snapshot is None or snapshot.identity_sha256 != identity:
            self.host.statusBar().showMessage("搜尋來源版本已變動或尚忙，請重新搜尋後明選。")
            return False
        return True

    def _open_theme_stock(self, code: str, chain: str, theme: str, identity: str) -> None:
        if not self._theme_identity_is_current(identity):
            return
        self.activate_route("themes")
        if not self.host.industry_theme_map_view.select_global_search_member(chain, theme, code, identity):
            self.host.statusBar().showMessage("無法核對所選題材與股票；請重新搜尋或在題材頁明選。")
            return
        self.host._open_theme_research_stock(code)

    def _open_theme(self, chain: str, theme: str, identity: str) -> None:
        if not self._theme_identity_is_current(identity):
            return
        view = self.host.industry_theme_map_view
        self.activate_route("themes")
        view.chain_filter.setCurrentText(chain)
        view.theme_filter.setCurrentText(theme)
