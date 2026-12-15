"""P0-B 共用工作區單一意圖切換與回退開關回歸測試。"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Signal
from PySide6.QtWidgets import QApplication, QMainWindow, QTabWidget, QVBoxLayout, QWidget

from ui_qt.main import MainWindow
from ui_qt.main_window_coordinator import PRIMARY_NAVIGATION
from ui_qt.v2_shell import ProductShell
from ui_qt.widgets.adaptive_workspace_stack import AdaptiveWorkspaceStack
from ui_qt.widgets.left_navigation import LeftNavigationWidget, NavigationItem


@pytest.fixture
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


class _TabProbe(QWidget):
    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.name = name
        self.loads = 0
        self.snapshot = None

    def load_data_if_needed(self) -> None:
        self.loads += 1


class _PortfolioProbe(QWidget):
    v2SectionChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_v2_section = "positions"
        self._visible_secondary_tab: str | None = None
        self._v2_section_transition = False
        self._defer_show_sync_until_refresh = False
        self.synced_tabs: list[str] = []
        self.cancelled_old = 0
        self.section_tab_map = {"positions": "transactions", "paper": "paper"}

    def showEvent(self, event: QEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if self._defer_show_sync_until_refresh:
            self._defer_show_sync_until_refresh = False
            return
        self._sync_secondary_tab()

    def _sync_secondary_tab(self) -> None:
        if self._v2_section_transition:
            return
        tab = self.section_tab_map[self._current_v2_section]
        if tab == self._visible_secondary_tab:
            return
        if self._visible_secondary_tab is not None:
            self.cancelled_old += 1
        self._visible_secondary_tab = tab
        self.synced_tabs.append(tab)

    def refresh_all(self) -> None:
        self._defer_show_sync_until_refresh = False
        self._visible_secondary_tab = None
        self._sync_secondary_tab()

    def select_v2_section(self, section: str, *, defer_sync: bool = False) -> bool:
        if section not in self.section_tab_map:
            return False
        self._v2_section_transition = True
        try:
            self._current_v2_section = section
            self.v2SectionChanged.emit(section)
            return True
        finally:
            self._v2_section_transition = False
            if not defer_sync:
                self._sync_secondary_tab()


class _SharedHost(QMainWindow):
    _prepare_shared_workspace_section = MainWindow._prepare_shared_workspace_section
    _select_main_workspace = MainWindow._select_main_workspace
    _on_workspace_selected = MainWindow._on_workspace_selected

    def __init__(self, tmp_path: Path) -> None:
        super().__init__()
        central = QWidget(self)
        layout = QVBoxLayout(central)
        self.setCentralWidget(central)

        self.left_navigation = LeftNavigationWidget(
            tuple(NavigationItem(i.key, i.label, i.icon) for i in PRIMARY_NAVIGATION),
            parent=central,
        )
        self.workspace_stack = AdaptiveWorkspaceStack(central)
        self.workbench_view = QWidget(self.workspace_stack)

        self.market_tabs = QTabWidget(self.workspace_stack)
        self.decision_desk_view = _TabProbe("decision_desk", self.market_tabs)
        self.strength_board_view = _TabProbe("strength_board", self.market_tabs)
        self.industry_theme_map_view = _TabProbe("themes", self.market_tabs)
        self.market_tabs.addTab(self.decision_desk_view, "市場總覽")
        self.market_tabs.addTab(self.strength_board_view, "強弱排行")
        self.market_tabs.addTab(self.industry_theme_map_view, "產業與題材")

        self.cross_page_signals: list[str] = []

        def _on_market_tab_changed(index: int) -> None:
            widget = self.market_tabs.widget(index)
            if isinstance(widget, _TabProbe):
                widget.load_data_if_needed()

        self.market_tabs.currentChanged.connect(_on_market_tab_changed)
        self.market_tabs.currentChanged.connect(
            lambda idx: self.cross_page_signals.append(
                getattr(self.market_tabs.widget(idx), "name", "")
            )
        )
        self._on_market_tab_changed = _on_market_tab_changed

        self.portfolio_view = _PortfolioProbe(self.workspace_stack)
        self.workspace_widgets = {
            "workbench": self.workbench_view,
            "market_explore": self.market_tabs,
            "portfolio": self.portfolio_view,
        }
        for widget in self.workspace_widgets.values():
            self.workspace_stack.addWidget(widget)

        self.product_shell = ProductShell(self, stock_directory=tmp_path / "missing.json")
        layout.addWidget(self.product_shell)
        layout.addWidget(self.workspace_stack, 1)


def test_backtest_selects_section_once_before_show(qapp: QApplication, tmp_path: Path) -> None:
    from types import SimpleNamespace

    host = _SharedHost(tmp_path)
    page = QWidget()
    host.workspace_stack.addWidget(page)
    host.workspace_widgets["backtest"] = page
    calls = []
    host.backtest_product_layout = SimpleNamespace(
        _installed=True,
        set_workspace_section=lambda section: calls.append((section, page.isVisible())),
    )
    host.show()
    qapp.processEvents()
    host.product_shell.activate_route("performance")
    assert calls == [("performance", False)]
    assert page.isVisible()
    host.product_shell.activate_route("backtests")
    assert calls[-1] == ("backtests", True)
    assert len(calls) == 2
    host.close()


def test_market_to_themes_skips_old_tab_and_preserves_current_changed(
    qapp: QApplication, tmp_path: Path
) -> None:
    host = _SharedHost(tmp_path)
    host.show()
    qapp.processEvents()

    host.market_tabs.setCurrentWidget(host.strength_board_view)
    host.strength_board_view.loads = 0
    host.industry_theme_map_view.loads = 0
    host.cross_page_signals.clear()

    host.product_shell.activate_route("themes")
    qapp.processEvents()

    assert host.market_tabs.currentWidget() is host.industry_theme_map_view
    assert host.strength_board_view.loads == 0
    assert host.industry_theme_map_view.loads == 1
    assert host.cross_page_signals == ["themes"]
    host.close()


def test_positions_to_paper_syncs_target_section_once(
    qapp: QApplication, tmp_path: Path
) -> None:
    host = _SharedHost(tmp_path)
    host.show()
    qapp.processEvents()

    host.portfolio_view._current_v2_section = "positions"
    host.portfolio_view._visible_secondary_tab = None
    host.portfolio_view.synced_tabs.clear()
    host.portfolio_view.cancelled_old = 0

    host.product_shell.activate_route("paper")
    qapp.processEvents()

    assert host.portfolio_view._current_v2_section == "paper"
    assert host.portfolio_view.synced_tabs == ["paper"]
    assert host.portfolio_view.cancelled_old == 0
    host.close()


def test_legacy_dispatch_rollback_env_restores_old_order(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BALDR_SHELL_LEGACY_DISPATCH", "1")
    host = _SharedHost(tmp_path)
    assert host.product_shell._preselect_section_before_workspace_switch is False
    host.close()
