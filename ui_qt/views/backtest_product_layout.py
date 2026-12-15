"""將既有回測工作區攤平成單層結果導航；只讀取目前頁面與結果欄位。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QTabWidget,
    QWidget,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.models.research_table_sort import ResearchSortItem


def _text(value: Any) -> str:
    if value is None or value == "":
        return "未提供"
    return str(value)


def _qualification_text(value: Any) -> str:
    """將已知展示代碼翻成日常用語。"""
    if value == "research_only":
        return "僅供研究"
    return _text(value)


def _details(report: Any) -> Mapping[str, Any]:
    value = report.get("details", {}) if isinstance(report, Mapping) else getattr(report, "details", {})
    return value if isinstance(value, Mapping) else {}


def _visible_tab(tabs: QTabWidget, index: int) -> bool:
    if not tabs.isTabEnabled(index):
        return False
    checker = getattr(tabs.tabBar(), "isTabVisible", None)
    return bool(checker(index)) if callable(checker) else True


def _slug(value: str) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip())
    return text.replace("/", "／") or "未命名頁面"


@dataclass(frozen=True)
class _ResultRoute:
    key: str
    label: str
    kind: str
    outer_index: int | None = None
    tab_steps: tuple[tuple[QTabWidget, int], ...] = ()
    page: QWidget | None = None


class BacktestProductLayout:
    """保留既有回測元件，以單層路徑選單呈現結果與原始觀測。"""

    def __init__(self, backtest_view: QWidget) -> None:
        self.backtest_view = backtest_view
        self._installed = False
        self._transitioning = False
        self._routes: dict[str, _ResultRoute] = {}
        self._connected_nested_tabs: set[int] = set()
        self._last_report: Any = None
        self._last_params: Mapping[str, Any] = {}
        self._presented_snapshot_exists = False
        self._presented_source = ""
        self._snapshot_params_by_report: dict[int, tuple[Any, Mapping[str, Any]]] = {}
        self._workspace_section: str | None = None
        self._analysis_route: str | None = None
        self._analysis_config_collapsed = False
        self._draft_changed = False
        self._last_executed_summary = ""
        self._last_executed_snapshot: dict[str, str] = {}

    def install(self) -> bool:
        """安裝單層 leaf selector，並保留原始 QTabWidget 與 callbacks。"""
        if self._installed:
            return True
        panel = getattr(self.backtest_view, "result_panel", None)
        tabs = getattr(panel, "result_tabs", None)
        layout = panel.layout() if panel is not None else None
        if not isinstance(panel, QWidget) or not isinstance(tabs, QTabWidget) or layout is None:
            return False

        self.result_panel = panel
        self.result_tabs = tabs
        self.navigator = QComboBox(panel)
        self.navigator.setObjectName("backtestProductLeafSelector")
        self.navigator.setAccessibleName("回測結果頁面")
        self.navigator.setToolTip("平面選取結果、診斷、圖表與比較內容；原始頁面和 callback 保留。")
        self.assumption_banner = QLabel(panel)
        self.assumption_banner.setObjectName("backtestRunAssumptionsBanner")
        self.assumption_banner.setAccessibleName("目前回測運算假設")
        self.assumption_banner.setWordWrap(True)
        self.assumption_banner.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.draft_status = QLabel(panel)
        self.draft_status.setObjectName("backtestDraftAssumptionStatus")
        self.draft_status.setWordWrap(True)
        self.draft_status.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.status_warning}; background: rgba(246, 180, 75, 0.10); "
            f"border: 1px solid {MIDNIGHT_ANALYST.status_warning}; border-radius: 5px; "
            f"padding: 4px 8px; font-size: 11px; font-weight: 600;"
        )
        self.draft_status.setVisible(False)
        from ui_qt.widgets.backtest_outcome_summary import BacktestOutcomeSummary
        self.outcome_summary = BacktestOutcomeSummary(panel)
        self.summary_actions = QWidget(self.outcome_summary)
        self.summary_actions.setObjectName("backtestSummaryActions")
        summary_actions_layout = QHBoxLayout(self.summary_actions)
        summary_actions_layout.setContentsMargins(0, 2, 0, 0)
        summary_actions_layout.setSpacing(8)
        self._summary_action_buttons: dict[str, QPushButton] = {}
        for category, label, tip in (
            ("charts", "查看完整曲線", "查看此研究模式可用的原始結果圖表"),
            ("trades", "核對交易明細", "查看此研究模式可用的交易與未平倉內容"),
            ("diagnostics", "分析風險", "查看此研究模式可用的風險與診斷內容"),
        ):
            button = QPushButton(label, self.summary_actions)
            button.setObjectName(f"backtestSummaryAction_{category}")
            button.setProperty("variant", "secondary")
            button.setToolTip(tip)
            button.clicked.connect(lambda _checked=False, key=category: self._select_quick_category(key))
            summary_actions_layout.addWidget(button)
            self._summary_action_buttons[category] = button
        summary_actions_layout.addStretch(1)
        summary_layout_root = self.outcome_summary.layout()
        if isinstance(summary_layout_root, QVBoxLayout):
            summary_layout_root.addWidget(self.summary_actions)
        summary_page = getattr(panel, "_result_tab_content_widgets", {}).get("summary")
        if summary_page is None:
            summary_page = getattr(panel, "_result_tab_widgets", {}).get("summary")
        if isinstance(summary_page, QWidget):
            summary_layout = summary_page.layout()
            if summary_layout is None:
                summary_layout = QVBoxLayout(summary_page)
            if isinstance(summary_layout, QVBoxLayout):
                summary_layout.insertWidget(0, self.outcome_summary)
                pair_return = getattr(panel, "return_basic_pair_button", None)
                if isinstance(pair_return, QPushButton):
                    original_parent = pair_return.parentWidget()
                    original_layout = original_parent.layout() if original_parent is not None else None
                    if original_layout is not None:
                        original_layout.removeWidget(pair_return)
                    summary_layout.insertWidget(0, pair_return)
                interpretation = getattr(panel, "result_interpretation_label", None)
                if isinstance(interpretation, QWidget):
                    summary_layout.removeWidget(interpretation)
                    summary_layout.insertWidget(0, interpretation)
        self.assumption_details_button = QPushButton("來源與假設", panel)
        self.assumption_details_button.setObjectName("backtestAssumptionDetailsToggle")
        self.assumption_details_button.setCheckable(True)
        self.assumption_details_button.setProperty("variant", "secondary")
        self.assumption_details_button.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.assumption_details_button.setMinimumHeight(28)
        self.assumption_details_button.setAccessibleName("切換完整來源與運算假設")
        self.assumption_details_button.setToolTip("展開本次結果的原始來源與運算假設")
        self.assumption_details_button.toggled.connect(lambda _checked: self._update_assumptions_scope())
        self.assumption_banner.hide()

        self.result_toolbar = QWidget(panel)
        self.result_toolbar.setObjectName("backtestResultNavigationToolbar")
        result_toolbar_outer = QVBoxLayout(self.result_toolbar)
        result_toolbar_outer.setContentsMargins(0, 0, 0, 0)
        result_toolbar_outer.setSpacing(6)

        self.quick_category_bar = QWidget(self.result_toolbar)
        self.quick_category_bar.setObjectName("backtestQuickCategoryBar")
        quick_bar_layout = QHBoxLayout(self.quick_category_bar)
        quick_bar_layout.setContentsMargins(0, 0, 0, 0)
        quick_bar_layout.setSpacing(6)
        self._quick_category_group = QButtonGroup(self.quick_category_bar)
        self._quick_category_group.setExclusive(True)
        self._quick_category_buttons: dict[str, QToolButton] = {}
        for ckey, clabel in (
            ("summary", "實驗摘要"),
            ("charts", "權益與圖表"),
            ("trades", "交易明細"),
            ("diagnostics", "風險與診斷"),
            ("history", "研究歷史"),
        ):
            btn = QToolButton(self.quick_category_bar)
            btn.setObjectName(f"backtestQuickCategoryBtn_{ckey}")
            btn.setText(clabel)
            btn.setCheckable(True)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            btn.setStyleSheet(
                f"QToolButton {{ padding: 5px 10px; border-radius: 7px;"
                f" background-color: {MIDNIGHT_ANALYST.surface_1};"
                f" border: 1px solid transparent;"
                f" color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 600; }}"
                f"QToolButton:hover {{ color: {MIDNIGHT_ANALYST.text_primary};"
                f" border-color: {MIDNIGHT_ANALYST.accent}; }}"
                f"QToolButton:checked {{ background-color: {MIDNIGHT_ANALYST.table_selected};"
                f" border-color: {MIDNIGHT_ANALYST.border}; color: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
            )
            btn.clicked.connect(
                lambda _checked=False, category=ckey: self._select_quick_category(category)
            )
            self._quick_category_group.addButton(btn)
            self._quick_category_buttons[ckey] = btn
            quick_bar_layout.addWidget(btn)
        quick_bar_layout.addStretch(1)
        top_bar_row = QHBoxLayout()
        top_bar_row.setContentsMargins(0, 0, 0, 0)
        top_bar_row.setSpacing(8)
        top_bar_row.addWidget(self.quick_category_bar, 1)
        top_bar_row.addWidget(self.assumption_details_button)
        result_toolbar_outer.addLayout(top_bar_row)

        result_toolbar_layout = QHBoxLayout()
        self._result_toolbar_layout = result_toolbar_layout
        result_toolbar_layout.setContentsMargins(0, 0, 0, 0)
        result_toolbar_layout.setSpacing(8)
        result_toolbar_layout.addWidget(self.navigator, 1)
        result_toolbar_outer.addLayout(result_toolbar_layout)

        self.stack = QStackedWidget(panel)
        self.stack.setObjectName("backtestProductResultStack")
        original_index = layout.indexOf(tabs)
        if original_index < 0:
            return False
        layout.removeWidget(tabs)
        self.stack.addWidget(tabs)
        layout.insertWidget(original_index, self.stack, 1)
        layout.insertWidget(1, self.result_toolbar)
        layout.insertWidget(2, self.assumption_banner)
        layout.insertWidget(3, self.draft_status)

        self.open_positions_page, self.open_positions_table, self.open_positions_status = self._make_table_page(
            "backtestOpenPositionsPage", "期末未平倉：只顯示本次結果原始期末欄位。"
        )
        self.daily_signals_page, self.daily_signals_table, self.daily_signals_status = self._make_table_page(
            "backtestDailySignalsPage", "逐日訊號：只顯示結果已附的原始觀測，不推算缺失日。"
        )
        self.daily_signals_table.horizontalHeader().setSectionsClickable(True)
        self.daily_signals_table.horizontalHeader().sectionClicked.connect(self._sort_signal_column)
        self.stack.addWidget(self.open_positions_page)
        self.stack.addWidget(self.daily_signals_page)
        self._custom_routes = (
            _ResultRoute("open_positions", "期末未平倉", "custom", page=self.open_positions_page),
            _ResultRoute("daily_signals", "逐日訊號", "custom", page=self.daily_signals_page),
        )

        self.navigator.currentIndexChanged.connect(self._on_route_selected)
        self.result_tabs.currentChanged.connect(self._on_outer_tab_changed)
        self._hide_tab_bars()
        self.refresh_routes()
        self.refresh_assumptions()
        self._connect_draft_controls()
        execution_started = getattr(self.backtest_view, "executionStarted", None)
        if execution_started is not None:
            execution_started.connect(self._on_execution_started)
        compact_results = getattr(self.backtest_view, "compactResultsChanged", None)
        if compact_results is not None:
            compact_results.connect(self._set_compact_results)
        mode_combo = getattr(self.backtest_view, "research_lab_mode_combo", None)
        if mode_combo is not None and hasattr(mode_combo, "currentIndexChanged"):
            mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self._installed = True
        return True

    def _make_table_page(self, object_name: str, description: str):
        page = QWidget(self.result_panel)
        page.setObjectName(object_name)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(6, 6, 6, 6)
        status = QLabel(description, page)
        status.setWordWrap(True)
        layout.addWidget(status)
        table = QTableWidget(page)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.setSortingEnabled(False)
        layout.addWidget(table, 1)
        return page, table, status

    def _hide_tab_bars(self) -> None:
        self.result_tabs.tabBar().hide()
        for tabs in self.result_panel.findChildren(QTabWidget):
            if tabs is not self.result_tabs:
                tabs.tabBar().hide()

    def _direct_nested_tabs(self, container: QWidget) -> list[QTabWidget]:
        found: list[QTabWidget] = []

        def visit(parent: QWidget) -> None:
            for child in parent.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
                if isinstance(child, QTabWidget):
                    found.append(child)
                else:
                    visit(child)

        visit(container)
        return found

    def _unique_key(self, base: str, used: set[str]) -> str:
        if base not in used:
            used.add(base)
            return base
        suffix = 2
        while f"{base}~{suffix}" in used:
            suffix += 1
        key = f"{base}~{suffix}"
        used.add(key)
        return key

    def _walk_nested_routes(
        self,
        *,
        outer_key: str,
        outer_title: str,
        outer_index: int,
        tabs: QTabWidget,
        prefix_steps: tuple[tuple[QTabWidget, int], ...],
        crumbs: tuple[str, ...],
        used: set[str],
    ) -> list[_ResultRoute]:
        routes: list[_ResultRoute] = []
        tab_id = id(tabs)
        if tab_id not in self._connected_nested_tabs:
            tabs.currentChanged.connect(self._on_nested_tab_changed)
            self._connected_nested_tabs.add(tab_id)
        self._hide_one_tab_bar(tabs)
        for index in range(tabs.count()):
            if not _visible_tab(tabs, index):
                continue
            title = _slug(tabs.tabText(index))
            steps = prefix_steps + ((tabs, index),)
            path = crumbs + (title,)
            page = tabs.widget(index)
            nested = self._direct_nested_tabs(page) if page is not None else []
            if nested:
                for child_tabs in nested:
                    routes.extend(self._walk_nested_routes(
                        outer_key=outer_key,
                        outer_title=outer_title,
                        outer_index=outer_index,
                        tabs=child_tabs,
                        prefix_steps=steps,
                        crumbs=path,
                        used=used,
                    ))
                continue
            key = self._unique_key("/".join((outer_key, *path)), used)
            routes.append(_ResultRoute(key, " › ".join((outer_title, *path)), "tabs", outer_index, steps))
        return routes

    def _hide_one_tab_bar(self, tabs: QTabWidget) -> None:
        tabs.tabBar().hide()

    def refresh_routes(self, *_args) -> None:
        """重建目前模式可用的路徑；被模式隱藏的頁面不加入選單。"""
        self._rebuild_routes(prefer_current=False)

    def set_workspace_section(self, section: str) -> None:
        """策略實驗室外層決定可見的結果路由，各頁保留自己的位置。"""
        if not self._installed or self._workspace_section == section:
            return
        view: Any = self.backtest_view
        if self._workspace_section is None:
            view.layout().insertWidget(view.layout().count() - 1, self.draft_status)
            self._result_toolbar_layout.addWidget(self.result_panel.research_history_button)
            self._result_toolbar_layout.addWidget(self.result_panel.lookup_more_button)
            summary = self.outcome_summary.parentWidget()
            if summary is not None:
                summary_layout = summary.layout()
                summary_layout.insertWidget(
                    summary_layout.indexOf(self.outcome_summary) + 1,
                    self.result_panel.result_interpretation_label,
                )
        performance = section == "performance"
        if performance:
            current = self._current_route_key()
            self._analysis_route = current if current and current != "registry" else None
            self._analysis_config_collapsed = view._config_panel_collapsed
        self._workspace_section = section
        view.set_product_section(section, config_collapsed=performance or self._analysis_config_collapsed)
        self.result_toolbar.setVisible(not performance)
        self.result_panel.set_strategy_lab_comparison_layout()
        self.result_panel.set_strategy_lab_section(section)
        self.result_panel.result_interpretation_label.setVisible(
            not performance and bool(self.result_panel.result_interpretation_label.text())
        )
        if performance:
            if not self.select_result("registry"):
                if not hasattr(self, "_registry_unavailable"):
                    self._registry_unavailable = QLabel("保存的回測 Registry 目前不可用。", self.stack)
                    self._registry_unavailable.setAlignment(Qt.AlignmentFlag.AlignTop)
                    self.stack.addWidget(self._registry_unavailable)
                self.stack.setCurrentWidget(self._registry_unavailable)
        else:
            if self._analysis_route is not None:
                # select_result rebuilds the available routes before lookup.
                self.select_result(self._analysis_route)
            else:
                self.refresh_routes()
        self._update_assumptions_scope()

    def _set_compact_results(self, compact: bool) -> None:
        self.quick_category_bar.setVisible(not compact and self._workspace_section != "performance")
        self.outcome_summary.identity_bar.setVisible(not compact)
        self.outcome_summary.context.setToolTip(self.outcome_summary.identity_status_label.text())

    def _rebuild_routes(self, *, prefer_current: bool) -> None:
        if not hasattr(self, "result_tabs"):
            return
        previous = self.navigator.currentData() if self.navigator.count() else None
        used: set[str] = set()
        routes: list[_ResultRoute] = []
        key_for_index = {
            self.result_tabs.indexOf(widget): key
            for key, widget in getattr(self.result_panel, "_result_tab_widgets", {}).items()
        }
        for outer_index in range(self.result_tabs.count()):
            if not _visible_tab(self.result_tabs, outer_index):
                continue
            outer_key = key_for_index.get(outer_index)
            if not isinstance(outer_key, str) or not outer_key:
                continue
            if self._workspace_section == "performance" and outer_key != "registry":
                continue
            if self._workspace_section == "backtests" and outer_key == "registry":
                continue
            outer_title = _slug(self.result_tabs.tabText(outer_index))
            page = self.result_panel.result_tab_content_widget(outer_key)
            if page is None:
                page = self.result_tabs.widget(outer_index)
            nested = self._direct_nested_tabs(page) if page is not None else []
            if nested:
                for child_tabs in nested:
                    routes.extend(self._walk_nested_routes(
                        outer_key=outer_key,
                        outer_title=outer_title,
                        outer_index=outer_index,
                        tabs=child_tabs,
                        prefix_steps=(),
                        crumbs=(),
                        used=used,
                    ))
            else:
                key = self._unique_key(outer_key, used)
                # 導覽只顯示使用者可辨認的頁面名稱；route key 是內部識別，
                # 把它拼到標籤會造成「實驗摘要 › summary」這類重複文字。
                routes.append(_ResultRoute(key, outer_title, "tabs", outer_index))

        if self._workspace_section != "performance" and self._active_mode() == "single_stock":
            routes.extend(self._custom_routes)
        self._routes = {route.key: route for route in routes}
        self._transitioning = True
        self.navigator.blockSignals(True)
        self.navigator.clear()
        for route in routes:
            self.navigator.addItem(route.label, route.key)
        self.navigator.blockSignals(False)
        current = self._current_route_key()
        if prefer_current:
            target = current if isinstance(current, str) and current in self._routes else None
        else:
            target = previous if isinstance(previous, str) and previous in self._routes else None
            if target is None and isinstance(current, str) and current in self._routes:
                target = current
        if target not in self._routes and routes:
            target = routes[0].key
        index = self.navigator.findData(target) if target is not None else -1
        self.navigator.setCurrentIndex(index)
        if index >= 0 and target in self._routes:
            self._apply_route(self._routes[target])
        self._sync_quick_category_buttons(target if isinstance(target, str) else None)
        self._transitioning = False

    def _category_for_route_key(self, route_key: str | None) -> str | None:
        if not route_key:
            return None
        for prefix in ("summary", "charts", "trades", "diagnostics", "history"):
            if route_key == prefix or route_key.startswith(f"{prefix}/"):
                return prefix
        if route_key in {"open_positions", "daily_signals"}:
            return "trades"
        return None

    def _select_quick_category(self, category: str) -> None:
        if not self._routes:
            return
        matching = next(
            (key for key in self._routes if self._category_for_route_key(key) == category),
            None,
        )
        if matching is not None:
            self.select_result(matching)
        self._sync_quick_category_buttons(matching or self.navigator.currentData())

    def _sync_quick_category_buttons(self, route_key: str | None) -> None:
        buttons = getattr(self, "_quick_category_buttons", None)
        if not buttons:
            return
        active_cat = self._category_for_route_key(route_key)
        available = {
            cat
            for key in self._routes
            if (cat := self._category_for_route_key(key)) is not None
        }
        for cat, button in self._summary_action_buttons.items():
            button.setVisible(cat in available)
            button.setEnabled(cat in available)
        group = getattr(self, "_quick_category_group", None)
        if group is not None:
            group.setExclusive(False)
        for cat, btn in buttons.items():
            btn.setVisible(cat in available or cat == active_cat)
            btn.setChecked(cat == active_cat)
        if group is not None:
            group.setExclusive(True)
        if active_cat is not None:
            cat_count = sum(
                1 for key in self._routes if self._category_for_route_key(key) == active_cat
            )
            self.navigator.setVisible(cat_count > 1)

    def _current_route_key(self) -> str | None:
        if self.stack.currentWidget() is self.open_positions_page:
            return "open_positions"
        if self.stack.currentWidget() is self.daily_signals_page:
            return "daily_signals"
        outer_index = self.result_tabs.currentIndex()
        for route in self._routes.values():
            if route.kind != "tabs" or route.outer_index != outer_index:
                continue
            if all(tabs.currentIndex() == index for tabs, index in route.tab_steps):
                return route.key
        return None

    def select_result(self, path_key: str) -> bool:
        """切換到可見的結果 leaf；隱藏模式或未知路徑一律拒絕。"""
        if not self._installed and not hasattr(self, "_custom_routes"):
            return False
        self.refresh_routes()
        route = self._routes.get(path_key)
        if route is None:
            return False
        self._transitioning = True
        applied = self._apply_route(route)
        index = self.navigator.findData(path_key)
        self.navigator.blockSignals(True)
        self.navigator.setCurrentIndex(index)
        self.navigator.blockSignals(False)
        self._sync_quick_category_buttons(path_key)
        self._transitioning = False
        return applied and index >= 0

    def _apply_route(self, route: _ResultRoute) -> bool:
        if route.kind == "custom":
            if route.page is None:
                return False
            self.stack.setCurrentWidget(route.page)
        else:
            if route.outer_index is None or not _visible_tab(self.result_tabs, route.outer_index):
                return False
            self.stack.setCurrentWidget(self.result_tabs)
            self.result_tabs.setCurrentIndex(route.outer_index)
            for tabs, index in route.tab_steps:
                if index >= tabs.count() or not _visible_tab(tabs, index):
                    return False
                tabs.setCurrentIndex(index)
        self._update_assumptions_scope()
        return True

    def _assumptions_in_scope(self) -> bool:
        if self._workspace_section == "performance":
            return False
        if self.stack.currentWidget() is not self.result_tabs:
            return True
        pages = getattr(self.result_panel, "_result_tab_widgets", {})
        return self.result_tabs.currentWidget() in [pages.get(key) for key in ("summary", "diagnostics", "charts")]

    def _update_assumptions_scope(self) -> None:
        own_result = self._assumptions_in_scope()
        self.assumption_details_button.setText(
            "收合來源與假設"
            if self.assumption_details_button.isChecked()
            else "來源與假設"
        )
        self.assumption_details_button.setVisible(own_result)
        self.assumption_banner.setVisible(own_result and self.assumption_details_button.isChecked())
        self.draft_status.setVisible(
            self._draft_changed and (
                self._workspace_section == "backtests" or
                (self._workspace_section is None and own_result)
            )
        )

    def _on_route_selected(self, index: int) -> None:
        if self._transitioning or index < 0:
            return
        key = self.navigator.itemData(index)
        if isinstance(key, str):
            self.select_result(key)

    def _on_outer_tab_changed(self, _index: int) -> None:
        if not self._transitioning:
            self.stack.setCurrentWidget(self.result_tabs)
            self._rebuild_routes(prefer_current=True)

    def _on_nested_tab_changed(self, _index: int) -> None:
        if not self._transitioning:
            self.stack.setCurrentWidget(self.result_tabs)
            self._rebuild_routes(prefer_current=True)

    def _active_mode(self) -> str:
        pinned = getattr(self.backtest_view, "_shown_result_mode", None)
        if self._workspace_section is not None and pinned:
            return str(pinned)
        combo = getattr(self.backtest_view, "research_lab_mode_combo", None)
        value = combo.currentData() if combo is not None and hasattr(combo, "currentData") else None
        return str(value or "single_stock")

    def _active_mode_label(self) -> str:
        combo = getattr(self.backtest_view, "research_lab_mode_combo", None)
        index = combo.findData(self._active_mode()) if combo is not None else -1
        label = combo.itemText(index).strip() if index >= 0 else ""
        return label or self._active_mode()

    def _on_mode_changed(self, *_args) -> None:
        if self._workspace_section is not None and self._has_retained_result():
            self._on_draft_changed()
            return
        self._presented_snapshot_exists = False
        self._last_report = None
        self._last_params = {}
        self._presented_source = ""
        self.refresh_routes()
        self.refresh_assumptions()

    def _connect_draft_controls(self) -> None:
        panel = getattr(self.backtest_view, "config_panel", None)
        controls = (
            "start_date", "end_date", "capital_input", "fee_bps_input",
            "slippage_bps_input", "execution_price_combo", "stock_code_input",
            "stock_mode_combo", "watchlist_combo", "preset_combo", "strategy_combo",
            "stop_profit_mode_combo", "stop_loss_input", "take_profit_input",
            "stop_loss_atr_input", "take_profit_atr_input", "sizing_mode_combo",
            "fixed_amount_input", "risk_pct_input", "max_positions_input",
            "position_sizing_combo", "allow_pyramid_checkbox", "allow_reentry_checkbox",
            "reentry_cooldown_input", "enable_limit_checkbox", "enable_volume_checkbox",
            "max_participation_input", "optimization_group", "objective_combo",
            "wf_group", "wf_mode_combo", "wf_train_ratio", "wf_train_months",
            "wf_test_months", "wf_step_months", "recommendation_portfolio_top_n",
            "recommendation_portfolio_max_stocks", "recommendation_portfolio_holding_days",
            "recommendation_portfolio_rebalance", "recommendation_portfolio_allocation",
        )
        for name in controls:
            control = getattr(panel, name, None)
            if control is None:
                continue
            for name in ("valueChanged", "currentIndexChanged", "dateChanged", "textChanged", "toggled"):
                signal = getattr(control, name, None)
                if signal is not None:
                    signal.connect(self._on_draft_changed)
                    break
        strategy_changed = getattr(self.backtest_view, "strategyDraftChanged", None)
        if strategy_changed is not None:
            strategy_changed.connect(self._on_draft_changed)

    def _has_retained_result(self) -> bool:
        return bool(
            self._last_report is not None
            or getattr(self.backtest_view, "current_run_id", None)
            or getattr(self.backtest_view, "_shown_result_mode", None)
        )

    def _on_execution_started(self) -> None:
        self._last_report = None
        self._last_params = {}
        self._presented_source = ""
        self._presented_snapshot_exists = False
        self._draft_changed = False
        self._last_executed_summary = ""
        self._last_executed_snapshot = {}
        self.refresh_routes()
        self.refresh_assumptions()

    def _current_draft_snapshot(self) -> dict[str, str]:
        panel = getattr(self.backtest_view, "config_panel", None)
        if panel is None:
            return {}
        mode = ""
        mode_combo = getattr(panel, "research_lab_mode_combo", None)
        if mode_combo is not None and hasattr(mode_combo, "currentText"):
            mode = mode_combo.currentText().strip()
        stock_mode = ""
        sm_combo = getattr(panel, "stock_mode_combo", None)
        if sm_combo is not None and hasattr(sm_combo, "currentText"):
            stock_mode = sm_combo.currentText().strip()
        if stock_mode == "單一股票":
            code_edit = getattr(panel, "stock_code_input", None)
            code = code_edit.text().strip() if code_edit is not None and hasattr(code_edit, "text") else ""
            target = f"單股 {code}" if code else "單股（未填代號）"
        else:
            wl_combo = getattr(panel, "watchlist_combo", None)
            wl = wl_combo.currentText().strip() if wl_combo is not None and hasattr(wl_combo, "currentText") else ""
            target = f"清單「{wl or '未選'}」"
        s_ctl = getattr(panel, "start_date", None)
        e_ctl = getattr(panel, "end_date", None)
        start_s = s_ctl.date().toString("yyyy-MM-dd") if s_ctl is not None and hasattr(s_ctl, "date") else "未知"
        end_s = e_ctl.date().toString("yyyy-MM-dd") if e_ctl is not None and hasattr(e_ctl, "date") else "未知"
        strat_combo = getattr(panel, "strategy_combo", None)
        strategy = strat_combo.currentText().strip() if strat_combo is not None and hasattr(strat_combo, "currentText") else "未選擇"
        cap_ctl = getattr(panel, "capital_input", None)
        fee_ctl = getattr(panel, "fee_bps_input", None)
        slip_ctl = getattr(panel, "slippage_bps_input", None)
        exec_ctl = getattr(panel, "execution_price_combo", None)
        capital = f"{cap_ctl.value():,.0f}" if cap_ctl is not None and hasattr(cap_ctl, "value") else "未知"
        fee = f"{fee_ctl.value():g}" if fee_ctl is not None and hasattr(fee_ctl, "value") else "未知"
        slip = f"{slip_ctl.value():g}" if slip_ctl is not None and hasattr(slip_ctl, "value") else "未知"
        execution = exec_ctl.currentText().strip() if exec_ctl is not None and hasattr(exec_ctl, "currentText") else "未知"
        return {
            "模式": mode or "未選擇",
            "標的": target,
            "區間": f"{start_s}～{end_s}",
            "策略": strategy,
            "資金": capital,
            "手續費": f"{fee} bps",
            "滑價": f"{slip} bps",
            "撮合": execution,
        }

    def _compute_draft_diffs(self) -> list[str]:
        if not self._last_executed_snapshot:
            return []
        current = self._current_draft_snapshot()
        diffs: list[str] = []
        for field in ("模式", "標的", "區間", "策略", "資金", "手續費", "滑價", "撮合"):
            old_val = self._last_executed_snapshot.get(field)
            new_val = current.get(field)
            if old_val and new_val and old_val != new_val:
                diffs.append(f"{field}（{old_val} → {new_val}）")
        return diffs

    def _sync_draft_vs_executed_banner(self) -> None:
        draft = self._current_draft_snapshot()
        diffs = self._compute_draft_diffs()
        run_status = getattr(self.backtest_view, "product_run_status", None)
        if self._has_retained_result() and self._last_executed_summary:
            if diffs:
                diff_text = "、".join(diffs[:4]) + (" 等" if len(diffs) > 4 else "")
                msg = (
                    f"最近一次執行：{self._last_executed_summary}｜"
                    f"草稿差異：{diff_text}（下方仍顯示原結果，重跑後套用）"
                )
            elif self._draft_changed:
                msg = (
                    f"最近一次執行：{self._last_executed_summary}｜"
                    "草稿差異：進階或風控參數已變更（下方仍顯示原結果，重跑後套用）"
                )
            else:
                msg = (
                    f"最近一次執行：{self._last_executed_summary}｜"
                    "目前設定草稿與最近一次執行一致"
                )
            if self._draft_changed:
                self.draft_status.setText(msg)
            if run_status is not None and hasattr(run_status, "setText"):
                run_status.setText(msg)
        else:
            if run_status is not None and hasattr(run_status, "setText"):
                draft_summary = (
                    f"{draft.get('模式', '未選擇')}・{draft.get('標的', '')}・"
                    f"{draft.get('區間', '')}・手續費 {draft.get('手續費', '')}"
                )
                run_status.setText(
                    f"最近一次執行：尚未執行｜目前設定草稿：{draft_summary}"
                )

    def _on_draft_changed(self, *_args) -> None:
        if self._has_retained_result():
            self._draft_changed = True
            self._sync_draft_vs_executed_banner()
            self._update_assumptions_scope()
        else:
            self.refresh_assumptions()
            self._sync_draft_vs_executed_banner()

    def refresh_assumptions(self, report: Any = None) -> bool:
        """只呈現明確結果事件或歷史 payload；None 不會重新綁定可變的 live state。"""
        mode = self._active_mode()
        if mode != "single_stock":
            self.outcome_summary.clear()
            mode_label = self._active_mode_label()
            self._last_report = None
            self._last_params = {}
            message = (
                f"目前研究模式：{mode_label}。此投影未提供本模式的原結果假設、期末持倉或逐日訊號；"
                "請核對原結果頁。資格未提供。"
            )
            self.assumption_banner.setText(message)
            self._clear_projected_results(message)
            self._update_assumptions_scope()
            return True

        target = report if report is not None else self._last_report
        history_payload = isinstance(target, Mapping) and isinstance(target.get("details"), Mapping)
        if history_payload:
            details = _details(target)
            params = {
                key: details[key]
                for key in (
                    "start_date", "end_date", "capital", "fee_bps", "slippage_bps",
                    "execution_price", "execution_contract", "data_manifest",
                )
                if key in details
            }
            if "capital" not in params and "initial_capital" in details:
                params["capital"] = details["initial_capital"]
            self._last_report = target
            self._last_params = params
            self._presented_snapshot_exists = True
            self._presented_source = "已保存 run 原始資料"
            source_label = self._presented_source
        elif report is not None:
            details = _details(report)
            if report is getattr(self.backtest_view, "current_report", None):
                saved = self._snapshot_params_by_report.get(id(report))
                params = saved[1] if saved is not None and saved[0] is report else None
                if params is None:
                    live = getattr(self.backtest_view, "current_run_params", None)
                    params = dict(live) if isinstance(live, Mapping) else {}
                    self._snapshot_params_by_report[id(report)] = (report, params)
                self._last_report = report
                self._last_params = params
                self._presented_snapshot_exists = True
                self._presented_source = "當次結果原始參數"
                source_label = self._presented_source
            else:
                # 陌生 report 僅能使用其自身 details；不得借用目前可變的 run 參數。
                self._last_report = report
                self._last_params = {}
                self._presented_snapshot_exists = True
                self._presented_source = "結果原始欄位（參數未提供）"
                params = {}
                source_label = self._presented_source
        elif self._presented_snapshot_exists and self._last_report is not None:
            target = self._last_report
            details = _details(target)
            params = self._last_params
            source_label = self._presented_source or "已呈現結果快照"
        else:
            self._last_report = None
            details = {}
            live = getattr(self.backtest_view, "current_run_params", None)
            live = live if isinstance(live, Mapping) else {}
            if getattr(self.backtest_view, "_execution_worker_pending", False) and live:
                params = dict(live)
                source_label = "本次執行輸入（尚未完成）"
            else:
                params = self._draft_params()
                source_label = "設定草稿（適用下次執行）"
            self._last_params = params
        period_start = details.get("start_date") or params.get("start_date")
        period_end = details.get("end_date") or params.get("end_date")
        execution = details.get("execution_price") or params.get("execution_price")
        if execution is None:
            execution = params.get("execution_contract") or details.get("execution_contract")
        capital = params.get("capital")
        if capital is None:
            capital = details.get("capital", details.get("initial_capital"))
        fee = params.get("fee_bps")
        if fee is None:
            fee = details.get("fee_bps")
        slippage = params.get("slippage_bps")
        if slippage is None:
            slippage = details.get("slippage_bps")
        source_identity = details.get("source_identity")
        if source_identity is None:
            manifest = details.get("data_manifest")
            if isinstance(manifest, Mapping):
                source_identity = manifest.get("source_identity")
        qualification = details.get("source_qualification")
        if qualification is None:
            qualification = details.get("qualification")
        self.assumption_banner.setText(
            f"{source_label}｜期間 {_text(period_start)}～{_text(period_end)}｜"
            f"撮合 {_text(execution)}｜資金 {_text(capital)}｜"
            f"手續費 {_text(fee)} bps｜滑價 {_text(slippage)} bps｜"
            f"來源身份 {_text(source_identity)}｜來源資格 {_qualification_text(qualification)}"
        )
        self.assumption_banner.setToolTip(
            f"來源資格原碼：{qualification}"
            if qualification == "research_only" else ""
        )
        if history_payload or (report is not None and self._workspace_section is None):
            self._draft_changed = False
        if self._presented_snapshot_exists and target is not None:
            stock_val = details.get("stock_code") or params.get("stock_code") or ""
            draft_now = self._current_draft_snapshot()
            cap_str = f"{float(capital):,.0f}" if isinstance(capital, (int, float)) else _text(capital)
            fee_str = f"{float(fee):g} bps" if isinstance(fee, (int, float)) else f"{_text(fee)} bps"
            slip_str = f"{float(slippage):g} bps" if isinstance(slippage, (int, float)) else f"{_text(slippage)} bps"
            self._last_executed_snapshot = {
                "模式": self._active_mode_label(),
                "標的": f"單股 {stock_val}" if stock_val else draft_now.get("標的", "未提供"),
                "區間": f"{_text(period_start)}～{_text(period_end)}",
                "策略": draft_now.get("策略", "未提供"),
                "資金": cap_str,
                "手續費": fee_str,
                "滑價": slip_str,
                "撮合": _text(execution),
            }
            self._last_executed_summary = (
                f"{source_label}（{self._last_executed_snapshot['標的']}，"
                f"{_text(period_start)}～{_text(period_end)}）"
            )
        self.outcome_summary.present(target if self._presented_snapshot_exists else None, params, source_label)
        self._refresh_open_positions(target)
        self._refresh_daily_signals(target)
        self._sync_draft_vs_executed_banner()
        self._update_assumptions_scope()
        return True

    def _clear_projected_results(self, message: str) -> None:
        self._set_key_value_table(self.open_positions_table, [], ("欄位", "原始值", "來源"))
        self.open_positions_status.setText(message)
        self.daily_signals_table.clear()
        self.daily_signals_table.setRowCount(0)
        self.daily_signals_status.setText(message)

    def _draft_params(self) -> dict[str, Any]:
        panel = getattr(self.backtest_view, "config_panel", None)
        if panel is None:
            return {}

        def value(name: str) -> Any:
            control = getattr(panel, name, None)
            if control is None:
                return None
            if name in {"start_date", "end_date"} and hasattr(control, "date"):
                date_value = control.date()
                return date_value.toString("yyyy-MM-dd") if hasattr(date_value, "toString") else None
            if name == "execution_price_combo" and hasattr(control, "currentText"):
                return control.currentText()
            getter = getattr(control, "value", None)
            return getter() if callable(getter) else None

        return {
            "start_date": value("start_date"),
            "end_date": value("end_date"),
            "capital": value("capital_input"),
            "fee_bps": value("fee_bps_input"),
            "slippage_bps": value("slippage_bps_input"),
            "execution_price": value("execution_price_combo"),
        }

    def _refresh_open_positions(self, report: Any) -> None:
        if self._active_mode() != "single_stock":
            mode_label = self._active_mode_label()
            self._clear_projected_results(
                f"目前研究模式：{mode_label}。此投影未提供本模式期末持倉；請核對原結果頁。資格未提供。"
            )
            return
        details = _details(report) if report is not None else {}
        rows: list[tuple[str, Any, str]] = []
        terminal = details.get("terminal_position")
        if type(terminal) is int and terminal >= 0:
            rows.append(("期末持股", terminal, "report.details.terminal_position"))
        else:
            rows.append(("期末持股", None, "report.details.terminal_position"))
        curve = details.get("equity_curve")
        columns = getattr(curve, "columns", ())
        if (curve is not None and hasattr(curve, "iloc") and hasattr(curve, "index")
                and hasattr(curve, "__len__") and len(curve) > 0):
            try:
                last = curve.iloc[-1]
                rows.append(("期末觀測日期", curve.index[-1], "report.details.equity_curve.index[-1]"))
                for key in ("position", "position_value", "price", "cash", "equity"):
                    if key in columns:
                        rows.append((key, last[key], f"report.details.equity_curve.iloc[-1][{key!r}]"))
            except (IndexError, KeyError, TypeError):
                rows.append(("期末觀測", None, "原始 equity_curve 最後一列不可讀"))
        self._set_key_value_table(
            self.open_positions_table,
            rows,
            ("欄位", "原始值", "來源"),
        )
        if report is None:
            self.open_positions_status.setText("未提供：目前沒有可投影的單股回測結果。")
        elif len(rows) == 1 and rows[0][1] is None:
            self.open_positions_status.setText("未提供：結果未附期末持股或期末權益曲線原始列。")
        else:
            self.open_positions_status.setText("期末持倉只投影原始報告欄位；不補估值、不視為已實現配對。")

    def _refresh_daily_signals(self, report: Any) -> None:
        if self._active_mode() != "single_stock":
            mode_label = self._active_mode_label()
            self.daily_signals_table.clear()
            self.daily_signals_table.setRowCount(0)
            self.daily_signals_status.setText(
                f"目前研究模式：{mode_label}。此投影未提供本模式逐日訊號；請核對原結果頁。資格未提供。"
            )
            return
        details = _details(report) if report is not None else {}
        observations: list[tuple[str, Mapping[str, Any]]] = []
        for key, label in (
            ("rule_signal_observations", "規則逐日訊號原始觀測"),
            ("score_signal_observations", "分數逐日訊號原始觀測"),
        ):
            raw = details.get(key)
            if isinstance(raw, (list, tuple)):
                observations.extend(
                    (label, row) for row in raw if isinstance(row, Mapping)
                )
            elif isinstance(raw, Mapping):
                # 單筆觀測用欄位名識別；否則僅接受「鍵 -> 觀測 mapping」集合。
                if any(field in raw for field in ("date", "signal", "score", "symbol")):
                    observations.append((label, raw))
                elif raw and all(isinstance(row, Mapping) for row in raw.values()):
                    observations.extend(
                        (label, {"觀測鍵": observation_key, **row})
                        for observation_key, row in raw.items()
                    )
        keys: list[str] = []
        for _source, row in observations:
            for key in row:
                if isinstance(key, str) and key not in keys:
                    keys.append(key)
        headers = ["觀測來源", *keys]
        table = self.daily_signals_table
        table.clear()
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(observations))
        for row_index, (source, observation) in enumerate(observations):
            self._set_cell(table, row_index, 0, source)
            for column_index, key in enumerate(keys, start=1):
                self._set_cell(table, row_index, column_index, observation.get(key))
        table.resizeColumnsToContents()
        if report is None:
            self.daily_signals_status.setText("未提供：目前沒有可投影的回測結果。")
        elif not observations:
            self.daily_signals_status.setText("未提供：此結果沒有保存逐日訊號觀測；不從圖表或交易表反推。")
        else:
            self.daily_signals_status.setText(
                f"共 {len(observations)} 筆原始逐日觀測；各來源分開保留，沒有合併或推算。"
            )

    @staticmethod
    def _set_cell(table: QTableWidget, row: int, column: int, value: Any) -> None:
        header = table.horizontalHeaderItem(column)
        item = ResearchSortItem(_text(value), value, column=header.text() if header is not None else "")
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        table.setItem(row, column, item)

    def _sort_signal_column(self, column: int) -> None:
        table = self.daily_signals_table
        header = table.horizontalHeader()
        descending = (
            header.isSortIndicatorShown() and header.sortIndicatorSection() == column
            and header.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder
        )
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        header.setSortIndicator(column, order)
        header.setSortIndicatorShown(True)
        table.sortItems(column, order)

    def _set_key_value_table(
        self,
        table: QTableWidget,
        rows: list[tuple[str, Any, str]],
        headers: tuple[str, ...],
    ) -> None:
        table.clear()
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(list(headers))
        table.setRowCount(len(rows))
        for row_index, values in enumerate(rows):
            for column_index, value in enumerate(values):
                self._set_cell(table, row_index, column_index, value)
        table.resizeColumnsToContents()
