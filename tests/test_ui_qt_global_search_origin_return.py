"""ProductShell 一般全域查股應沿目前 route 返回。"""

from __future__ import annotations

import sys
from datetime import date
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from app_module.research_session import ResearchStockContextDTO
from app_module.stock_search_directory import StockSearchEntry
from ui_qt.main_window_coordinator import ROUTE_BY_ID
from ui_qt.main import MainWindow
from ui_qt.v2_shell import ProductShell
from ui_qt.views.stock_lookup_landing import StockLookupLanding


class _Navigation:
    def __init__(self) -> None:
        self.current_key: str | None = None

    def set_current_key(self, key: str) -> None:
        self.current_key = key


class _Portfolio:
    def __init__(self) -> None:
        self.selected_section: str | None = None

    def select_v2_section(self, section: str) -> bool:
        self.selected_section = section
        return True


class _Host(QWidget):
    def __init__(self, origin: str) -> None:
        super().__init__()
        self.left_navigation = _Navigation()
        self.workspace_widgets = {route.workspace: QWidget(self) for route in ROUTE_BY_ID.values()}
        self.workspace_widgets["stock_research"] = QWidget(self)
        self.workspace_stack = SimpleNamespace(currentWidget=lambda: self.current_workspace)
        self.current_workspace = self.workspace_widgets[ROUTE_BY_ID[origin].workspace]
        self.portfolio_view = _Portfolio()
        self.stock_research_workspace = SimpleNamespace(
            is_busy=lambda: False,
            report_view=SimpleNamespace(context=None),
        )
        self.statusBar = lambda: SimpleNamespace(showMessage=lambda *_args, **_kwargs: None)
        self.shell: ProductShell | None = None
        self.workspace_selection_flags: list[tuple[str, bool]] = []

    def _select_main_workspace(self, key: str, *, preserve_view_state: bool = False) -> None:
        self.workspace_selection_flags.append((key, preserve_view_state))
        self.current_workspace = self.workspace_widgets[key]
        if self.shell is not None:
            self.shell.workspace_selected(key)

    def _open_stock_research_context(self, context: ResearchStockContextDTO) -> None:
        self.stock_research_workspace.report_view.context = context
        self._select_main_workspace("stock_research")

    def _return_from_timeline_detail(self) -> bool:
        return False

    def _return_from_stock_research_report(self) -> None:
        raise AssertionError("一般明選個股應由 ProductShell 回到來源 route")


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication(sys.argv)


@pytest.mark.parametrize("origin", ("overview", "paper", "strategies"))
def test_general_global_search_returns_to_exact_origin_route(app: QApplication, origin: str) -> None:
    host = _Host(origin)
    shell = ProductShell(host)
    host.shell = shell
    shell.activate_route(origin)
    original_workspace = host.current_workspace
    original_nav_key = host.left_navigation.current_key

    # 模擬使用者明選搜尋結果所呼叫的既有 ProductShell menu callback。
    shell._open_general_stock("2330")

    context = host.stock_research_workspace.report_view.context
    assert context is not None
    assert context.stock_code == "2330"
    assert context.source_kind == "explicit_latest_stock_research"
    assert context.source_workspace == "stock_lookup"
    assert shell.route_id == origin
    assert shell._detail_origin == origin
    assert host.left_navigation.current_key == original_nav_key
    # 一般個股研究的返回按鈕位於工作區標題，shell 只為舊版時間軸顯示按鈕。
    assert shell.return_button.isHidden()

    shell.return_to_source()

    assert shell.route_id == origin
    assert shell._detail_origin is None
    assert host.current_workspace is original_workspace
    assert host.workspace_selection_flags[-1] == (ROUTE_BY_ID[origin].workspace, True)
    assert host.left_navigation.current_key == original_nav_key
    assert shell.return_button.isHidden()
    if origin == "paper":
        assert host.portfolio_view.selected_section == "paper"

    shell.close()
    host.close()
    shell.deleteLater()
    host.deleteLater()
    app.processEvents()


def test_lookup_card_starts_general_report_and_returns_to_lookup_while_prior_read_is_busy(app: QApplication) -> None:
    host = _Host("lookup")
    shell = ProductShell(host)
    host.shell = shell
    host.stock_research_workspace.is_busy = lambda: True
    host.stock_research_workspace.general_lookup_blocked = lambda: False
    landing = StockLookupLanding(embedded_search=False)
    landing.record_recent_query("2382", "廣達")
    landing.stockSelected.connect(shell._open_general_stock)
    shell.activate_route("lookup")

    recent = next(button for button in landing.recent_card.findChildren(QPushButton) if "2382" in button.text())
    recent.click()

    assert host.current_workspace is host.workspace_widgets["stock_research"]
    assert host.stock_research_workspace.report_view.context.stock_code == "2382"
    shell.return_to_source()
    assert shell.route_id == "lookup"
    assert host.current_workspace is host.workspace_widgets["stock_lookup"]
    landing.close()
    host.close()


def test_global_search_merges_exact_code_and_directory_and_labels_loaded_theme_version(
    app: QApplication,
) -> None:
    host = _Host("overview")
    identity = "a" * 64
    mapping = (
        SimpleNamespace(stock_id="2330", stock_name="台積電", chain_name="半導體", theme_name="晶圓代工"),
        SimpleNamespace(stock_id="2330", stock_name="台積電", chain_name="半導體", theme_name="先進封裝"),
    )
    host.industry_theme_map_view = SimpleNamespace(
        snapshot=SimpleNamespace(
            identity_sha256=identity, mapping=mapping,
            report=SimpleNamespace(data_date=date(2026, 10, 16)),
        ),
        _rows_by_theme={
            ("半導體", "晶圓代工"): SimpleNamespace(stock_ids=("2330",)),
            ("半導體", "先進封裝"): SimpleNamespace(stock_ids=("2330",)),
        },
    )
    shell = ProductShell(host)
    shell._stock_directory_entries = (StockSearchEntry("2330", "台積電", "上市"),)

    shell.search_query("2330")

    labels = [action.text() for action in shell._search_menu.actions()]
    general = [label for label in labels if label.startswith("開啟一般個股研究")]
    theme = [label for label in labels if label.startswith("另看保存題材版本")]
    assert len(general) == 1
    assert "2330 台積電（上市）" in general[0]
    general_action = next(action for action in shell._search_menu.actions()
                          if action.text().startswith("開啟一般個股研究"))
    assert "建議先選這個入口" in general_action.toolTip()
    assert len(theme) == 1
    theme_menu_action = next(action for action in shell._search_menu.actions()
                             if action.text().startswith("另看保存題材版本"))
    assert "題材資料日 2026-10-16" in theme_menu_action.toolTip()
    assert {action.text() for action in theme_menu_action.menu().actions()} == {
        "2330 台積電｜半導體／晶圓代工", "2330 台積電｜半導體／先進封裝",
    }
    shell.search_query("2330")
    app.processEvents()
    repeated_action = next(action for action in shell._search_menu.actions()
                           if action.text().startswith("另看保存題材版本"))
    assert len(repeated_action.menu().actions()) == 2

    shell._search_menu.close()
    shell.close()
    host.close()
    shell.deleteLater()
    host.deleteLater()
    app.processEvents()


def test_global_search_caps_large_theme_lists_without_breaking_menu(app: QApplication) -> None:
    host = _Host("overview")
    mapping = tuple(
        SimpleNamespace(
            stock_id="2330", stock_name="台積電", chain_name="半導體",
            theme_name=f"題材 {index:02d}",
        )
        for index in range(31)
    )
    host.industry_theme_map_view = SimpleNamespace(
        snapshot=SimpleNamespace(
            identity_sha256="a" * 64, mapping=mapping,
            report=SimpleNamespace(data_date=date(2026, 10, 16)),
        ),
        _rows_by_theme={},
    )
    shell = ProductShell(host)
    try:
        shell.search_query("2330")

        theme_action = next(
            action for action in shell._search_menu.actions()
            if action.text().startswith("另看保存題材版本")
        )
        theme_labels = [action.text() for action in theme_action.menu().actions()]
        assert len(theme_labels) == 31
        assert theme_labels[-1].startswith("2330 尚有 1 個題材未列出")
        assert theme_action.menu().actions()[-1].isEnabled()
    finally:
        shell._search_menu.close()
        shell.close()
        host.close()
        app.processEvents()


def test_global_search_keeps_exact_code_available_without_directory(app: QApplication) -> None:
    host = _Host("overview")
    host.industry_theme_map_view = SimpleNamespace(snapshot=None)
    shell = ProductShell(host)

    shell.search_query("2330")

    labels = [action.text() for action in shell._search_menu.actions()]
    assert labels == [
        "一般個股研究｜目前可用資料｜建議先選",
        "開啟一般個股研究：2330",
        "保存題材版本｜需先載入並明選",
        "前往產業與題材載入版本，再搜尋題材／成員…",
    ]
    assert shell._search_menu.actions()[1].isEnabled()
    assert shell._search_menu.actions()[3].isEnabled()
    shell._search_menu.close()
    shell.close()
    host.close()
    shell.deleteLater()
    host.deleteLater()
    app.processEvents()


def test_theme_stock_search_selects_explicit_theme_and_member_before_opening(app: QApplication) -> None:
    from tests.test_ui_qt_industry_theme_map_view import _snapshot
    from ui_qt.views.industry_theme_map_view import IndustryThemeMapView

    host = _Host("overview")
    view = IndustryThemeMapView()
    view.set_snapshot(_snapshot())
    host.industry_theme_map_view = view
    host._open_theme_research_stock = lambda code: MainWindow._open_theme_research_stock(host, code)
    shell = ProductShell(host)
    shell.activate_route = lambda _route: None
    try:
        shell.search_query("2330")
        theme_action = next(action for action in shell._search_menu.actions()
                            if action.text().startswith("另看保存題材版本"))
        choices = theme_action.menu().actions()
        choice = next(action for action in choices if action.text().endswith("科技鏈／AI"))
        assert choice.isEnabled()
        assert view.capture_selected_member_navigation("2330") is None
        choice.trigger()
        opened = host.stock_research_workspace.report_view.context
        assert opened is not None and opened.source_kind == "industry_theme_snapshot"
        assert opened.stock_code == "2330" and opened.source_snapshot_id == "a" * 64
        assert host._industry_theme_navigation.theme_key == ("科技鏈", "AI")
        assert host._industry_theme_navigation.origin_stock_code == "2330"

        view.set_snapshot(_snapshot("b" * 64))
        choice.trigger()
        assert host.stock_research_workspace.report_view.context is opened
    finally:
        shell.close()
        view.shutdown()
        view.close()
        host.close()
        app.processEvents()


def test_main_workspace_refresh_is_skipped_only_for_preserved_return() -> None:
    calls: list[str] = []
    host = SimpleNamespace(
        watchlist_view=SimpleNamespace(refresh_all=lambda: calls.append("watchlist.refresh")),
        watchlist_product_layout=SimpleNamespace(sync_rows=lambda: calls.append("watchlist.sync")),
        portfolio_view=SimpleNamespace(refresh_all=lambda: calls.append("portfolio.refresh")),
    )

    MainWindow._on_workspace_selected(host, "portfolio", preserve_view_state=True)
    MainWindow._on_workspace_selected(host, "watchlist", preserve_view_state=True)
    assert calls == []

    MainWindow._on_workspace_selected(host, "portfolio")
    MainWindow._on_workspace_selected(host, "watchlist")
    assert calls == ["portfolio.refresh", "watchlist.refresh", "watchlist.sync"]
