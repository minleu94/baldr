from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QWidget,
)

from ui_qt.main_window_coordinator import (
    LEGACY_DEFAULT_ROUTES,
    PRIMARY_NAVIGATION,
    ROUTE_BY_ID,
    WORKSPACE_DEFINITIONS,
)
from ui_qt.views.daily_market_technical_price_stock_v1_view import DailyMarketTechnicalPriceStockV1View
from ui_qt.views.stock_lookup_landing import StockLookupLanding
from ui_qt.views.stock_research_report_view import StockResearchReportView
from ui_qt.v2_shell import ProductShell
from ui_qt.widgets.left_navigation import LeftNavigationWidget, NavigationItem


@pytest.fixture
def app() -> QApplication:
    instance = QApplication.instance()
    application = instance if instance is not None else QApplication(sys.argv)
    hosts: list[_MinimalHost] = []
    _fixture_hosts.append(hosts)
    try:
        yield application
    finally:
        _fixture_hosts.remove(hosts)
        for host in hosts:
            if not isValid(host):
                continue
            shell = host.shell
            worker = shell._stock_directory_worker if shell is not None else None
            if worker is not None and isValid(worker):
                assert not worker.isRunning(), "測試 host 仍有執行中的名錄讀取"
            menu = getattr(shell, "_search_menu", None)
            if menu is not None and isValid(menu):
                menu.close()
            host.close()
            host.deleteLater()
        application.processEvents()
        for host in hosts:
            if isValid(host):
                QCoreApplication.sendPostedEvents(host, QEvent.Type.DeferredDelete)
        application.processEvents()


_fixture_hosts: list[list[_MinimalHost]] = []


@dataclass(frozen=True)
class _MappingRow:
    stock_id: str
    stock_name: str
    chain_name: str
    theme_name: str


@dataclass(frozen=True)
class _ThemeSnapshot:
    identity_sha256: str
    mapping: tuple[_MappingRow, ...]


class _WorkspaceStack:
    def __init__(self, widgets: dict[str, QWidget]) -> None:
        self.widgets = widgets
        self.current_key = "workbench"

    def setCurrentWidget(self, widget: QWidget) -> None:  # noqa: N802 - Qt-like stub
        self.current_key = next(key for key, value in self.widgets.items() if value is widget)

    def currentWidget(self) -> QWidget:  # noqa: N802 - Qt-like stub
        return self.widgets[self.current_key]


class _MarketTabs:
    def __init__(self) -> None:
        self.current_widget = None

    def setCurrentWidget(self, widget) -> None:  # noqa: N802 - Qt-like stub
        self.current_widget = widget

    def currentWidget(self):  # noqa: N802 - Qt-like stub
        return self.current_widget


class _RecommendationTabs:
    def __init__(self) -> None:
        self.widgets: list[object] = []
        self.current_widget = None

    def count(self) -> int:
        return len(self.widgets)

    def setTabVisible(self, _index: int, _visible: bool) -> None:  # noqa: N802 - Qt-like stub
        return None

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 - Qt-like stub
        self.current_widget = self.widgets[index]

    def setCurrentWidget(self, widget) -> None:  # noqa: N802 - Qt-like stub
        self.current_widget = widget

    def currentWidget(self):  # noqa: N802 - Qt-like stub
        return self.current_widget

    def widget(self, index: int):
        return self.widgets[index]


class _ThemeView:
    def __init__(self) -> None:
        self.snapshot: _ThemeSnapshot | None = None
        self.chain_filter = QComboBox()
        self.theme_filter = QComboBox()
        self._busy = False

    def is_busy(self) -> bool:
        return self._busy


class _StatusBar:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def showMessage(self, message: str) -> None:  # noqa: N802 - Qt-like stub
        self.messages.append(message)


class _StockStepper:
    def __init__(self) -> None:
        self.stock_codes = ("2330", "2317", "2454")
        self._active_code = "2330"
        self.stock_search = QLineEdit()
        self.loaded_codes: list[str] = []
        self.previous_button = QPushButton("上一檔")
        self.next_button = QPushButton("下一檔")
        self.previous_button.clicked.connect(
            lambda _checked=False: StockResearchReportView._step_stock(self, -1)
        )
        self.next_button.clicked.connect(
            lambda _checked=False: StockResearchReportView._step_stock(self, 1)
        )

    def _load_stock(self, stock_code: str) -> None:
        self._active_code = stock_code
        self.loaded_codes.append(stock_code)


class _MinimalHost(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.workspace_widgets = {
            definition.key: QWidget(self) for definition in WORKSPACE_DEFINITIONS
        }
        self.stock_lookup_landing = StockLookupLanding(self)
        self.workspace_widgets["stock_lookup"] = self.stock_lookup_landing
        for route in ROUTE_BY_ID.values():
            self.workspace_widgets.setdefault(route.workspace, QWidget(self))
        self.workspace_stack = _WorkspaceStack(self.workspace_widgets)
        self.selected_workspace = "workbench"
        self.left_navigation = LeftNavigationWidget(
            tuple(
                NavigationItem(item.key, item.label, icon=item.icon)
                for item in PRIMARY_NAVIGATION
            ),
            parent=self,
            primary_mode=True,
        )
        self.industry_theme_map_view = _ThemeView()
        self.decision_desk_view = QWidget(self)
        self.market_tabs = _MarketTabs()
        self.portfolio_view = SimpleNamespace(selected_sections=[])
        self.portfolio_view.select_v2_section = self.portfolio_view.selected_sections.append
        self.backtest_view = SimpleNamespace(result_panel=None)
        self.recommendation_view = SimpleNamespace(result_source_tabs=_RecommendationTabs())
        self.stock_research_workspace = SimpleNamespace(
            report_view=SimpleNamespace(stock_search=QLineEdit(), context=None),
            is_busy=lambda: False,
            content_stack=SimpleNamespace(currentWidget=lambda: None),
            price_research_view=SimpleNamespace(returnRequested=SimpleNamespace(emit=lambda: None)),
        )
        self.opened_contexts: list[object] = []
        self.report_return_count = 0
        self.status_bar = _StatusBar()
        self.shell: ProductShell | None = None
        layout = QHBoxLayout(self)
        layout.addWidget(self.left_navigation)

    def attach_shell(self) -> ProductShell:
        self.shell = ProductShell(self)
        self.stock_lookup_landing.searchRequested.connect(self.shell.search_query)
        self.layout().addWidget(self.shell, 1)
        return self.shell

    def _select_main_workspace(self, key: str, *, preserve_view_state: bool = False) -> None:
        widget = self.workspace_widgets.get(key)
        if widget is None:
            return
        self.workspace_stack.setCurrentWidget(widget)
        self.selected_workspace = key
        self.left_navigation.set_current_key(key)
        if self.shell is not None:
            self.shell.workspace_selected(key)

    def _open_stock_research_context(self, context: object) -> None:
        self.opened_contexts.append(context)
        self.stock_research_workspace.report_view.context = context
        self._select_main_workspace("stock_research")

    def _open_theme_research_stock(self, stock_code: str) -> None:
        self.opened_contexts.append(stock_code)
        self._select_main_workspace("stock_research")

    def _return_from_stock_research_report(self) -> None:
        self.report_return_count += 1

    def statusBar(self) -> _StatusBar:  # noqa: N802 - Qt-like host API
        return self.status_bar


def _make_host(app: QApplication) -> tuple[_MinimalHost, ProductShell]:
    host = _MinimalHost()
    _fixture_hosts[-1].append(host)
    shell = host.attach_shell()
    return host, shell


@pytest.mark.parametrize("via_button", [True, False])
def test_timeline_legacy_returns_to_existing_selection_and_focus(app, via_button) -> None:
    host, shell = _make_host(app)
    focus = QLineEdit(host)
    selected = object()
    host.research_timeline_view = SimpleNamespace(entries_table=focus, selected=selected)
    shell.activate_route("journal")
    host._select_main_workspace("portfolio")
    shell.portfolio_section_changed("journal")
    shell._timeline_legacy_open = True
    shell._timeline_return_focus = focus
    shell._refresh_navigation()
    assert not shell.return_button.isHidden()
    if via_button:
        shell.return_button.click()
    else:
        shell.subnav._buttons["journal"].click()
    assert host.selected_workspace == "research_timeline"
    assert host.research_timeline_view.selected is selected
    assert not shell._timeline_legacy_open
    assert shell.route_id == "journal"
    host.close()


def _attach_price_detail(host: _MinimalHost) -> DailyMarketTechnicalPriceStockV1View:
    detail = DailyMarketTechnicalPriceStockV1View(host)
    host.stock_research_workspace = SimpleNamespace(
        report_view=SimpleNamespace(context=None),
        price_research_context=object(),
        _is_price_research_active=lambda: True,
        content_stack=SimpleNamespace(currentWidget=lambda: detail),
        price_research_view=detail,
    )
    return detail


def test_price_detail_return_uses_typed_button_signal_and_preserves_exact_selection(
    app: QApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    host, shell = _make_host(app)
    detail = _attach_price_detail(host)
    stock_token, selection_token = object(), object()
    detail._stock = stock_token
    detail._origin_selection = selection_token
    detail.return_button.setEnabled(True)
    host.stock_research_workspace.report_view.context = SimpleNamespace(
        source_kind="explicit_latest_stock_research", source_workspace="stock_lookup",
    )
    call_order: list[object] = []

    def validate(stock: object, selection: object) -> None:
        call_order.append(("guard", stock, selection))

    monkeypatch.setattr(
        "ui_qt.views.daily_market_technical_price_stock_v1_view._validate_origin_pair", validate,
    )
    restored: list[object] = []
    detail.returnRequested.connect(
        lambda selection: (call_order.append(("signal", selection)), restored.append(selection))
    )
    shell._detail_origin = "screener"

    shell.return_to_source()

    assert restored == [selection_token]
    assert restored[0] is selection_token
    assert call_order == [("guard", stock_token, selection_token), ("signal", selection_token)]


def test_price_detail_return_button_disabled_does_not_emit(
    app: QApplication,
) -> None:
    host, shell = _make_host(app)
    detail = _attach_price_detail(host)
    detail._stock = object()
    detail._origin_selection = object()
    returned: list[object] = []
    detail.returnRequested.connect(returned.append)
    detail.return_button.setEnabled(False)
    shell._detail_origin = "screener"

    shell.return_to_source()

    assert returned == []


def test_primary_routes_and_legacy_workspace_callbacks_reach_the_existing_views(app: QApplication) -> None:
    host, shell = _make_host(app)

    primary_route_ids = ("overview", "market", "lists", "strategies")
    for route_id in primary_route_ids:
        route = ROUTE_BY_ID[route_id]
        shell.activate_route(route_id)
        assert host.selected_workspace == route.workspace
        assert host.workspace_stack.current_key == route.workspace
        assert host.left_navigation.current_key() == route.group
        assert shell.route_id == route_id

    for legacy_key, route_id in LEGACY_DEFAULT_ROUTES.items():
        if legacy_key == "stock_research":
            continue
        host._select_main_workspace(legacy_key)
        route = ROUTE_BY_ID[route_id]
        assert host.selected_workspace == legacy_key
        assert shell.route_id == route_id
        assert host.left_navigation.current_key() == route.group

    shell.activate_route("themes")
    host._select_main_workspace("stock_research")
    assert shell.route_id == "themes"
    assert shell._detail_origin == "themes"
    assert host.left_navigation.current_key() == "explore"


def test_system_navigation_has_one_runtime_route_and_preserves_legacy_entry_points(
    app: QApplication,
) -> None:
    host, shell = _make_host(app)

    system_routes = tuple(
        route for route in ROUTE_BY_ID.values() if route.group == "systems"
    )
    runtime_routes = tuple(route for route in system_routes if route.workspace == "runtime")
    assert [(route.route_id, route.label) for route in runtime_routes] == [
        ("operations", "系統狀態與診斷")
    ]
    assert {route.route_id for route in system_routes} == {"data", "operations", "storage"}

    host._select_main_workspace("runtime")
    assert host.selected_workspace == "runtime"
    assert shell.route_id == "operations"
    assert shell.subnav.current_route == "operations"
    assert [(route_id, button.text()) for route_id, button in shell.subnav._buttons.items()] == [
        ("data", "資料與更新"),
        ("operations", "系統狀態與診斷"),
        ("storage", "儲存維護"),
    ]

    shell.activate_route("data")
    assert host.selected_workspace == "update"
    assert shell.route_id == "data"
    assert shell.subnav.current_route == "data"

    shell.activate_route("diagnostics")
    assert host.selected_workspace == "runtime"
    assert shell.route_id == "operations"
    assert shell.subnav.current_route == "operations"

    shell.activate_route("storage")
    assert host.selected_workspace == "storage"
    assert shell.route_id == "storage"
    assert shell.subnav.current_route == "storage"


def test_detail_keeps_primary_highlight_and_return_uses_source_guard(app: QApplication) -> None:
    host, shell = _make_host(app)
    shell.activate_route("themes")
    host._select_main_workspace("stock_research")
    host.show()
    app.processEvents()
    host.stock_research_workspace.report_view.context = SimpleNamespace(
        source_kind="explicit_latest_stock_research",
        source_workspace="stock_research",
    )

    assert shell.return_button.isVisible() is False
    assert shell.subnav.isVisible() is False
    assert host.left_navigation.current_key() == "explore"
    assert shell._detail_origin == "themes"

    shell.return_to_source()

    assert shell.route_id == "themes"
    assert host.selected_workspace == "market_explore"
    assert host.left_navigation.current_key() == "explore"
    assert shell.return_button.isVisible() is False
    assert host.report_return_count == 0

    host._select_main_workspace("stock_research")
    host.stock_research_workspace.report_view.context = SimpleNamespace(
        source_kind="industry_theme_snapshot",
        source_workspace="market_explore",
        source_version="changed-source",
    )
    shell.return_to_source()

    assert host.report_return_count == 1
    assert shell.route_id == "themes"


def test_stock_context_changes_keep_one_original_route_origin(app: QApplication) -> None:
    host, shell = _make_host(app)
    shell.activate_route("themes")
    host._select_main_workspace("stock_research")
    stepper = _StockStepper()
    stepper.next_button.click()
    stepper.next_button.click()
    stepper.previous_button.click()

    assert stepper.loaded_codes == ["2317", "2454", "2317"]
    assert shell.route_id == "themes"
    assert shell._detail_origin == "themes"
    assert host.left_navigation.current_key() == "explore"


def test_global_search_waits_for_explicit_selection_and_shows_disabled_empty_state(app: QApplication) -> None:
    host, shell = _make_host(app)
    host.industry_theme_map_view.snapshot = _ThemeSnapshot(
        "theme-v1", (_MappingRow("2330", "台積電", "半導體", "晶圓代工"),)
    )
    shell.search.search_edit.setText("2330")
    shell.search.search_button.click()

    menu = shell._search_menu
    general_action = next(
        action for action in menu.actions()
        if action.text().startswith("開啟一般個股研究：2330")
    )
    assert host.opened_contexts == []
    general_action.trigger()
    assert len(host.opened_contexts) == 1
    assert getattr(host.opened_contexts[0], "stock_code", None) == "2330"
    assert getattr(host.opened_contexts[0], "source_kind", None) == "explicit_latest_stock_research"
    assert shell._detail_origin == "overview"
    shell.return_to_source()
    assert shell.route_id == "overview"
    assert host.report_return_count == 0

    shell.activate_route("overview")
    host.industry_theme_map_view.snapshot = None
    shell.search.search_edit.setText("無此題材")
    shell.search.search_button.click()
    empty_menu = shell._search_menu
    assert any(
        action.text().startswith("無可用結果") and not action.isEnabled()
        for action in empty_menu.actions()
    )
    assert any(
        action.text().startswith("前往產業與題材載入版本") and action.isEnabled()
        for action in empty_menu.actions()
    )
    assert shell.route_id == "overview"


def test_global_search_2330_groups_current_research_and_saved_theme_version(app: QApplication) -> None:
    host, shell = _make_host(app)
    host.industry_theme_map_view.snapshot = _ThemeSnapshot(
        "theme-v1", (_MappingRow("2330", "台積電", "半導體", "晶圓代工"),)
    )
    host.industry_theme_map_view._rows_by_theme = {
        ("半導體", "晶圓代工"): SimpleNamespace(stock_ids=("2330",))
    }
    shell.search.search_edit.setText("2330")
    shell.search.search_button.click()

    menu = shell._search_menu
    general = next(
        action for action in menu.actions()
        if action.text().startswith("開啟一般個股研究：2330")
    )
    theme_menu = next(
        action.menu() for action in menu.actions()
        if action.menu() is not None and action.text().startswith("另看保存題材版本")
    )
    theme_member = next(
        action for action in theme_menu.actions()
        if action.text().startswith("2330 台積電｜半導體／晶圓代工")
    )
    assert theme_member.isEnabled()
    assert any(
        action.isSeparator() and "一般個股研究" in action.text()
        for action in menu.actions()
    )
    assert any(
        action.isSeparator() and "保存題材版本" in action.text()
        for action in menu.actions()
    )
    assert "不沿用保存題材版本" in general.toolTip()
    assert "明選題材" in theme_menu.toolTip()
    assert "返回可回到原搜尋頁面" in theme_menu.toolTip()
    assert host.opened_contexts == []

    general.trigger()
    assert getattr(host.opened_contexts[0], "source_kind", None) == "explicit_latest_stock_research"


def test_global_search_always_offers_saved_theme_version_entry_without_snapshot(app: QApplication) -> None:
    _host, shell = _make_host(app)
    shell.search.search_edit.setText("晶圓代工")
    shell.search.search_button.click()

    menu = shell._search_menu
    theme_entry = next(
        action for action in menu.actions()
        if action.text().startswith("前往產業與題材載入版本")
    )
    assert theme_entry.isEnabled()
    assert "先到產業與題材載入版本" in theme_entry.toolTip()


def test_lookup_landing_hides_old_pinned_report_and_returns_after_new_search(
    app: QApplication,
) -> None:
    host, shell = _make_host(app)
    assert shell._stock_directory_worker is None
    stale_context = SimpleNamespace(
        source_kind="pinned_stock_research",
        source_workspace="stock_research",
        stock_code="2317",
    )
    host.stock_research_workspace.report_view.context = stale_context
    host.show()
    app.processEvents()

    shell.activate_route("lookup")
    app.processEvents()
    assert host.selected_workspace == "stock_lookup"
    assert host.workspace_stack.current_key == "stock_lookup"
    assert host.workspace_stack.widgets["stock_lookup"] is host.stock_lookup_landing
    assert host.workspace_stack.widgets["stock_research"] is not host.stock_lookup_landing
    assert host.stock_research_workspace.report_view.context is stale_context

    host.stock_lookup_landing.query_edit.setText("2330")
    host.stock_lookup_landing.submit_button.click()
    menu = shell._search_menu
    general_action = next(
        action for action in menu.actions()
        if action.text().startswith("開啟一般個股研究：2330")
    )
    general_action.trigger()

    context = host.stock_research_workspace.report_view.context
    assert getattr(context, "stock_code", None) == "2330"
    assert getattr(context, "source_workspace", None) == "stock_lookup"
    assert host.selected_workspace == "stock_research"
    assert shell._detail_origin == "lookup"

    shell.return_to_source()

    assert shell.route_id == "lookup"
    assert host.selected_workspace == "stock_lookup"
    assert host.workspace_stack.current_key == "stock_lookup"
    assert host.report_return_count == 0


@pytest.mark.parametrize("query, action_prefix", [("晶圓代工", "半導體／晶圓代工"), ("2330", "2330 台積電")])
def test_search_action_is_rejected_after_theme_snapshot_identity_changes(
    app: QApplication, query: str, action_prefix: str
) -> None:
    host, shell = _make_host(app)
    host.industry_theme_map_view.snapshot = _ThemeSnapshot(
        "theme-v1", (_MappingRow("2330", "台積電", "半導體", "晶圓代工"),)
    )
    host.industry_theme_map_view._rows_by_theme = {
        ("半導體", "晶圓代工"): SimpleNamespace(stock_ids=("2330",))
    }
    shell.search.search_edit.setText(query)
    shell.search.search_button.click()
    menu = shell._search_menu
    all_actions = list(menu.actions())
    all_actions.extend(
        child for action in menu.actions() if action.menu()
        for child in action.menu().actions()
    )
    stale_action = next(action for action in all_actions if action.text().startswith(action_prefix))

    host.industry_theme_map_view.snapshot = _ThemeSnapshot(
        "theme-v2", (_MappingRow("2330", "台積電", "半導體", "晶圓代工"),)
    )
    stale_action.trigger()

    assert shell.route_id == "overview"
    assert host.opened_contexts == []
    assert host.status_bar.messages


def test_compact_shell_keeps_search_and_context_navigation_available(app: QApplication) -> None:
    host, shell = _make_host(app)
    host.resize(1280, 760)
    host.left_navigation.set_collapsed(True)
    shell.activate_route("market")
    host.show()
    app.processEvents()

    assert host.left_navigation.is_collapsed()
    assert shell.search.isVisible()
    assert shell.search.search_edit.isVisible()
    assert shell.search.search_button.isVisible()
    assert shell.search.context_label.isVisible()
    assert shell.search.context_label.width() >= 180
    assert shell.subnav.isVisible()
    assert shell.subnav.current_route == "market"


def test_detail_uses_compact_source_breadcrumb_and_keeps_global_search_reachable(
    app: QApplication,
) -> None:
    host, shell = _make_host(app)
    shell.set_detail_origin("market")
    host.show()
    app.processEvents()

    assert shell.search.isVisible() is False
    assert shell.breadcrumb_row.isVisible()
    assert shell.breadcrumb_row.maximumHeight() <= 30
    assert shell.breadcrumb_label.text() == "個股研究  /  市場分析"
    assert shell.return_button.isVisible() is False
    assert shell.return_button.accessibleName() == "返回原研究來源"
    assert shell.return_button.toolTip() == "返回原研究來源：市場分析"
    assert shell.global_search_button.isVisible()
    for button in (shell.global_search_button,):
        assert button.focusPolicy() != Qt.FocusPolicy.NoFocus
        assert "min-height: 0px" in button.styleSheet()
        assert "max-height: 22px" in button.styleSheet()
        button_rect = button.geometry()
        assert button_rect.top() >= 0
        assert button_rect.bottom() < shell.breadcrumb_row.height()
        metrics = button.fontMetrics()
        assert button.height() >= metrics.height() + 4  # text + vertical padding + border
        assert button.width() >= metrics.horizontalAdvance(button.text()) + 14  # horizontal padding + border

    search = shell.search
    shell.global_search_button.click()
    assert shell.search is search
    assert shell.search.isVisible()
    assert not shell.global_search_button.isVisible()


def test_external_market_tab_selection_syncs_theme_route_only_in_foreground(app: QApplication) -> None:
    host, shell = _make_host(app)
    shell.activate_route("market")

    host.market_tabs.setCurrentWidget(host.industry_theme_map_view)
    host._select_main_workspace("market_explore")

    assert shell.route_id == "themes"
    assert shell.subnav.current_route == "themes"

    shell.activate_route("overview")
    host.market_tabs.setCurrentWidget(host.industry_theme_map_view)
    shell.market_section_changed()

    assert shell.route_id == "overview"


def test_external_h20_tab_selection_syncs_ml_route_only_in_foreground(app: QApplication) -> None:
    host, shell = _make_host(app)
    tabs = host.recommendation_view.result_source_tabs
    screener = QWidget(host)
    ml = QWidget(host)
    tabs.widgets = [screener, ml]
    host.personal_h20_research_widget = ml
    tabs.setCurrentWidget(ml)

    host._select_main_workspace("recommendation")

    assert shell.route_id == "ml"
    assert shell.subnav.current_route == "ml"

    shell.activate_route("overview")
    shell.research_section_changed()

    assert shell.route_id == "overview"


def test_portfolio_section_sync_is_guarded_by_foreground_workspace(app: QApplication) -> None:
    host, shell = _make_host(app)
    host._select_main_workspace("portfolio")

    shell.portfolio_section_changed("paper")

    assert shell.route_id == "paper"
    assert shell.subnav.current_route == "paper"

    shell.activate_route("overview")
    shell.portfolio_section_changed("journal")

    assert shell.route_id == "overview"
