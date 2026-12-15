"""重用既有市場分析頁的單頁工作區。"""

from __future__ import annotations

from collections.abc import Mapping

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from app_module.regime_service import RegimeService
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.market_regime_view import MarketRegimeView
from ui_qt.views.taiex_history_view import TaiexHistoryView


COHORT_PAGE_LABEL = "研究名單均線分布"
BROKER_FLOW_PAGE_LABEL = "券商分點買賣超"

_BASE_REQUIRED_KEYS = frozenset({"summary", "index", "flow"})
_LEGACY_STRENGTH_KEYS = frozenset(
    {"strong_stocks", "weak_stocks", "strong_industries", "weak_industries"}
)
_ALLOWED_WIDGET_KEYS = (
    _BASE_REQUIRED_KEYS | _LEGACY_STRENGTH_KEYS | {"strength_board", "cohort", "taiex_history"}
)
_CATEGORY_BY_KEY = {
    "summary": "overview",
    "index": "overview",
    "taiex_history": "overview",
    "cohort": "overview",
    "strength_board": "strength_board",
    "strong_stocks": "stocks",
    "weak_stocks": "stocks",
    "strong_industries": "industries",
    "weak_industries": "industries",
    "flow": "flow",
}


class MarketIndexPage(QWidget):
    """加權走勢與手動狀態檢測並列，各自揭露資料日期。"""

    def __init__(self, history: QWidget, regime: QWidget) -> None:
        super().__init__()
        self.setObjectName("MarketIndexPage")
        self.history = history
        self._chart_date = ""
        self._regime_date = ""
        self._selected_chart_date = ""
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        # 固定頂部兩側資料日期比較條：窄視窗轉上下排列時不需捲動即可對照兩側日期
        self.date_comparison_strip = QFrame(self)
        self.date_comparison_strip.setObjectName("marketIndexDateComparisonStrip")
        self.date_comparison_strip.setStyleSheet(
            f"QFrame#marketIndexDateComparisonStrip {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        strip_layout = QHBoxLayout(self.date_comparison_strip)
        strip_layout.setContentsMargins(10, 5, 10, 5)
        strip_layout.setSpacing(10)
        self.history_date_badge = QLabel("走勢資料日：尚未載入", self.date_comparison_strip)
        self.history_date_badge.setObjectName("marketIndexHistoryDateBadge")
        self.history_date_badge.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9pt; font-weight: 700; border: none;"
        )
        self.regime_date_badge = QLabel("狀態檢測日：尚未檢測", self.date_comparison_strip)
        self.regime_date_badge.setObjectName("marketIndexRegimeDateBadge")
        self.regime_date_badge.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9pt; font-weight: 700; border: none;"
        )
        self.date_sync_badge = QLabel("待兩側載入", self.date_comparison_strip)
        self.date_sync_badge.setObjectName("marketIndexDateSyncBadge")
        self.date_sync_badge.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_muted}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; "
            "padding: 2px 8px; font-size: 8.5pt; font-weight: 700;"
        )
        strip_layout.addWidget(self.history_date_badge)
        strip_layout.addWidget(QLabel("｜", self.date_comparison_strip))
        strip_layout.addWidget(self.regime_date_badge)
        strip_layout.addStretch(1)
        strip_layout.addWidget(self.date_sync_badge)
        root.addWidget(self.date_comparison_strip)

        self.date_note = QLabel(self)
        self.date_note.setWordWrap(True)
        self.date_note.setStyleSheet(f"color: {MIDNIGHT_ANALYST.warning}; padding: 2px 8px;")
        root.addWidget(self.date_note)
        self.date_note.hide()
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        content = QWidget()
        self.panels = QBoxLayout(QBoxLayout.Direction.LeftToRight, content)
        self.panels.setContentsMargins(0, 0, 0, 0)
        self.panels.setSpacing(8)
        self.panels.addWidget(history, 3)
        self.panels.addWidget(regime, 2)
        regime.setMinimumHeight(480)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)
        # QTabWidget 移除非當前分頁時，子頁會保留顯式隱藏狀態。
        history.show()
        regime.show()
        if isinstance(history, TaiexHistoryView):
            history.effectiveDateChanged.connect(self._history_date_changed)
            history.chart.dateSelected.connect(self._chart_selection_changed)
        if isinstance(regime, MarketRegimeView):
            if isinstance(regime.regime_service, RegimeService):
                regime.regime_service = regime.regime_service.for_taiex_research()
            regime.effectiveDateChanged.connect(self._regime_date_changed)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt 覆寫
        super().showEvent(event)
        if isinstance(self.history, TaiexHistoryView):
            self.history.load_data_if_needed()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt 覆寫
        super().resizeEvent(event)
        direction = (
            QBoxLayout.Direction.TopToBottom
            if event.size().width() < 1000
            else QBoxLayout.Direction.LeftToRight
        )
        self.panels.setDirection(direction)

    def _history_date_changed(self, value: str) -> None:
        self._chart_date = value
        self._update_date_note()

    def _regime_date_changed(self, value: str) -> None:
        self._regime_date = value
        self._update_date_note()

    def _chart_selection_changed(self, value: str) -> None:
        self._selected_chart_date = value
        self._update_date_note()

    def _update_date_note(self) -> None:
        chart_date = self._selected_chart_date or self._chart_date
        if hasattr(self, "history_date_badge"):
            if self._selected_chart_date:
                base = f"（走勢截至 {self._chart_date}）" if self._chart_date else ""
                self.history_date_badge.setText(f"圖表選取日：{self._selected_chart_date}{base}")
            else:
                self.history_date_badge.setText(f"走勢資料日：{self._chart_date or '尚未載入'}")
            self.regime_date_badge.setText(f"狀態檢測日：{self._regime_date or '尚未檢測'}")
            if not chart_date or not self._regime_date:
                self.date_sync_badge.setText("待兩側載入")
                self.date_sync_badge.setStyleSheet(
                    f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_muted}; "
                    f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; "
                    "padding: 2px 8px; font-size: 8.5pt; font-weight: 700;"
                )
            elif chart_date == self._regime_date:
                self.date_sync_badge.setText(f"兩側同日（{chart_date}）")
                self.date_sync_badge.setStyleSheet(
                    f"background: #0b2624; color: {MIDNIGHT_ANALYST.status_success}; "
                    f"border: 1px solid #17665e; border-radius: 4px; "
                    "padding: 2px 8px; font-size: 8.5pt; font-weight: 700;"
                )
            else:
                self.date_sync_badge.setText("兩側日期不同")
                self.date_sync_badge.setStyleSheet(
                    f"background: #221a10; color: {MIDNIGHT_ANALYST.status_warning}; "
                    f"border: 1px solid #92400e; border-radius: 4px; "
                    "padding: 2px 8px; font-size: 8.5pt; font-weight: 700;"
                )
        if self._regime_date and chart_date != self._regime_date:
            chart = chart_date or "未確認"
            chart_label = "圖表選取日" if self._selected_chart_date else "走勢資料日"
            guidance = (
                "右側狀態不是所選歷史日的判讀。"
                if self._selected_chart_date else "如需核對，請重新整理走勢或重新檢測。"
            )
            self.date_note.setText(
                f"請分開判讀｜{chart_label} {chart}，狀態檢測資料日 {self._regime_date}。"
                + guidance
            )
            self.date_note.show()
        else:
            self.date_note.hide()


class MarketAnalysisWorkspace(QWidget):
    """以單一選擇列呈現原有市場分析 widgets，不複製資料或頁面。"""

    _PRIMARY_VIEWS = (
        ("overview", "市場概況"),
        ("stocks", "股票排行"),
        ("industries", "產業排行"),
        ("flow", BROKER_FLOW_PAGE_LABEL),
    )
    _OVERVIEW_KEYS = ("summary", "index", "cohort")

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt 覆寫
        """原頁面由其表格／捲動區承接高度，不讓隱藏分頁撐大桌面視窗。"""
        return QSize(0, 0)

    def __init__(
        self,
        legacy_tabs: QTabWidget,
        widgets: Mapping[str, QWidget],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(legacy_tabs, QTabWidget):
            raise TypeError("legacy_tabs 必須是既有 QTabWidget")
        if not isinstance(widgets, Mapping):
            raise TypeError("widgets 必須是 key 到 QWidget 的 mapping")

        unknown_keys = set(widgets) - _ALLOWED_WIDGET_KEYS
        if unknown_keys:
            raise ValueError(f"不支援的市場分析 widget key：{sorted(unknown_keys)}")
        if "strength_board" in widgets:
            missing_keys = _BASE_REQUIRED_KEYS - set(widgets)
        else:
            missing_keys = (_BASE_REQUIRED_KEYS | _LEGACY_STRENGTH_KEYS) - set(widgets)
        if missing_keys:
            raise ValueError(f"缺少必要的市場分析 widget：{sorted(missing_keys)}")

        self.legacy_tabs = legacy_tabs
        self._widgets = dict(widgets)
        self._has_unified_strength = "strength_board" in self._widgets
        self._key_by_widget: dict[QWidget, str] = {}
        for key, widget in self._widgets.items():
            if not isinstance(widget, QWidget):
                raise TypeError(f"市場分析 widget {key!r} 必須是 QWidget")
            if legacy_tabs.indexOf(widget) < 0:
                raise ValueError(f"市場分析 widget {key!r} 不在 legacy_tabs 中")
            if widget in self._key_by_widget:
                raise ValueError("每個市場分析 widget 只能對應一個 key")
            self._key_by_widget[widget] = key

        history = self._widgets.pop("taiex_history", None)
        self._has_combined_index = history is not None
        if history is not None:
            regime = self._widgets["index"]
            active = legacy_tabs.currentWidget()
            position = min(legacy_tabs.indexOf(history), legacy_tabs.indexOf(regime))
            for pane in (history, regime):
                legacy_tabs.removeTab(legacy_tabs.indexOf(pane))
                self._key_by_widget[pane] = "index"
            page = MarketIndexPage(history, regime)
            legacy_tabs.insertTab(position, page, "大盤走勢與狀態")
            self._widgets["index"] = page
            self._key_by_widget[page] = "index"
            if active is history or active is regime:
                legacy_tabs.setCurrentWidget(page)
            elif active is not None:
                legacy_tabs.setCurrentWidget(active)

        self.setObjectName("MarketAnalysisWorkspace")
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        self.primary_view_selector = QComboBox(self)
        self.primary_view_selector.setObjectName("MarketAnalysisPrimaryView")
        self.primary_view_selector.setAccessibleName("市場分析主視角")
        for view_key, label in (
            (
                ("overview", "市場概況"),
                ("strength_board", "強弱勢排行"),
                ("flow", BROKER_FLOW_PAGE_LABEL),
            )
            if self._has_unified_strength
            else self._PRIMARY_VIEWS
        ):
            self.primary_view_selector.addItem(label, view_key)

        self.overview_selector = QComboBox(self)
        self.overview_selector.setObjectName("MarketAnalysisOverviewView")
        self.overview_selector.setAccessibleName("市場概況內容")
        for key in self._OVERVIEW_KEYS:
            if key in self._widgets:
                self.overview_selector.addItem(self._label_for_key(key), key)

        self._direction_group = QButtonGroup(self)
        self._direction_group.setExclusive(True)
        self.direction_buttons: dict[str, QToolButton] = {}
        for direction, label in (("strong", "強勢"), ("weak", "弱勢")):
            button = QToolButton(self)
            button.setObjectName(f"MarketAnalysisDirection_{direction}")
            button.setText(label)
            button.setAccessibleName(label)
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.clicked.connect(
                lambda _checked=False, selected=direction: self._select_direction(
                    selected
                )
            )
            self._direction_group.addButton(button)
            self.direction_buttons[direction] = button

        self.controls_bar = QWidget(self)
        self.controls_bar.setObjectName("MarketAnalysisControls")
        controls_outer = QVBoxLayout(self.controls_bar)
        controls_outer.setContentsMargins(0, 0, 0, 0)
        controls_outer.setSpacing(6)

        self.controls_row_widget = QWidget(self.controls_bar)
        controls = QHBoxLayout(self.controls_row_widget)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        controls.addWidget(self.primary_view_selector)
        controls.addWidget(self.overview_selector)
        controls.addWidget(self.direction_buttons["strong"])
        controls.addWidget(self.direction_buttons["weak"])
        controls.addStretch(1)
        if self._has_unified_strength:
            self.controls_row_widget.hide()
        controls_outer.addWidget(self.controls_row_widget)

        self.subpage_role_bar = QFrame(self.controls_bar)
        self.subpage_role_bar.setObjectName("marketAnalysisSubpageRoleBar")
        self.subpage_role_bar.setStyleSheet(
            f"QFrame#marketAnalysisSubpageRoleBar {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        role_bar_layout = QVBoxLayout(self.subpage_role_bar)
        role_bar_layout.setContentsMargins(8, 4, 8, 4) if self._has_unified_strength else role_bar_layout.setContentsMargins(10, 6, 10, 6)
        role_bar_layout.setSpacing(4)

        pills_row = QGridLayout()
        pills_row.setContentsMargins(0, 0, 0, 0)
        pills_row.setHorizontalSpacing(6)
        pills_row.setVerticalSpacing(4)
        self._quick_nav_group = QButtonGroup(self.subpage_role_bar)
        self._quick_nav_group.setExclusive(True)
        self._quick_nav_buttons: dict[str, QToolButton] = {}
        quick_order = (
            ("summary", "市場總覽"),
            ("index", "大盤走勢與狀態" if history is not None else "大盤狀態"),
            ("strength_board", "強弱勢排行"),
            ("cohort", COHORT_PAGE_LABEL),
            ("strong_stocks", "強勢個股"),
            ("weak_stocks", "弱勢個股"),
            ("strong_industries", "強勢產業"),
            ("weak_industries", "弱勢產業"),
            ("flow", BROKER_FLOW_PAGE_LABEL),
        )
        for qkey, qlabel in quick_order:
            if qkey not in self._widgets:
                continue
            qbtn = QToolButton(self.subpage_role_bar)
            qbtn.setObjectName(f"marketAnalysisQuickPill_{qkey}")
            qbtn.setText(qlabel)
            qbtn.setAccessibleName(qlabel)
            qbtn.setToolTip(self._role_description_for_key(qkey))
            qbtn.setCheckable(True)
            qbtn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            qbtn.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            qbtn.setMinimumWidth(0)
            qbtn.setStyleSheet(
                f"QToolButton {{ padding: 5px 10px; border-radius: 7px;"
                f" background-color: {MIDNIGHT_ANALYST.surface_1};"
                f" border: 1px solid transparent;"
                f" color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 600; font-size: 13px; }}"
                f"QToolButton:hover {{ color: {MIDNIGHT_ANALYST.text_primary};"
                f" border-color: {MIDNIGHT_ANALYST.accent}; }}"
                f"QToolButton:checked {{ background-color: {MIDNIGHT_ANALYST.table_selected};"
                f" border-color: {MIDNIGHT_ANALYST.border}; color: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
            )
            qbtn.clicked.connect(
                lambda _checked=False, target=qkey: self.select_view(target)
            )
            self._quick_nav_group.addButton(qbtn)
            self._quick_nav_buttons[qkey] = qbtn
        self._quick_nav_layout = pills_row
        self._quick_nav_columns = 0
        pills_row.setColumnStretch(len(quick_order), 1)
        role_bar_layout.addLayout(pills_row)

        self.subpage_role_label = QLabel("", self.subpage_role_bar)
        self.subpage_role_label.setObjectName("marketAnalysisSubpageRoleLabel")
        self.subpage_role_label.setWordWrap(True)
        self.subpage_role_label.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        # 保留 subpage_role_label 文字供無障礙與既有合約查詢，視覺上維持單一清晰的狀態列。
        self.subpage_role_label.hide()
        role_bar_layout.addWidget(self.subpage_role_label)
        self.comparison_context_label = QLabel("", self.subpage_role_bar)
        self.comparison_context_label.setObjectName("marketAnalysisComparisonContextLabel")
        self.comparison_context_label.setWordWrap(True)
        self.comparison_context_label.setStyleSheet(
            f"font-size: 11.5px; font-weight: 600; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        role_bar_layout.addWidget(self.comparison_context_label)
        controls_outer.addWidget(self.subpage_role_bar)

        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.controls_bar)
        # QTabWidget 仍是唯一內容 stack；原表格高度與水平捲軸不受外層捲動區影響。
        layout.addWidget(self.legacy_tabs, 1)
        self.legacy_tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.legacy_tabs.tabBar().hide()

        self.primary_view_selector.currentIndexChanged.connect(
            self._on_primary_view_changed
        )
        self.overview_selector.currentIndexChanged.connect(
            self._on_overview_view_changed
        )
        self.legacy_tabs.currentChanged.connect(self._sync_controls_from_tabs)
        for child_widget in self._widgets.values():
            eff_sig = getattr(child_widget, "effectiveDateChanged", None)
            if eff_sig is not None and hasattr(eff_sig, "connect"):
                eff_sig.connect(self._refresh_active_selection_indicator)
            cap_sig = getattr(child_widget, "snapshotCaptured", None)
            if cap_sig is not None and hasattr(cap_sig, "connect"):
                cap_sig.connect(self._refresh_active_selection_indicator)
        if history is not None:
            for sig in (
                getattr(history, "effectiveDateChanged", None),
                getattr(getattr(history, "chart", None), "dateSelected", None),
            ):
                if sig is not None and hasattr(sig, "connect"):
                    sig.connect(self._refresh_active_selection_indicator)
            index_page = self._widgets.get("index")
            if isinstance(index_page, MarketIndexPage):
                for child_panel in index_page.findChildren(MarketRegimeView):
                    child_panel.effectiveDateChanged.connect(
                        self._refresh_active_selection_indicator
                    )

        self._last_overview_key = "summary"
        self._last_stock_key = "strong_stocks"
        self._last_industry_key = "strong_industries"
        current_key = self._key_by_widget.get(self.legacy_tabs.currentWidget())
        if current_key is None:
            self.controls_bar.hide()
        else:
            self._sync_controls_for_key(current_key)
        self._relayout_quick_nav()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt 覆寫
        super().resizeEvent(event)
        self._relayout_quick_nav()
        # 父層 layout 可能在此事件之後才把新幾何傳到子容器；再於事件佇列
        # 末端讀一次 workspace 實際寬度，確保首個 show/resize 不停在舊欄數。
        QTimer.singleShot(0, self._relayout_quick_nav)

    def _relayout_quick_nav(self) -> None:
        """依按鈕自然寬度換行，避免窄視窗把入口裁出可視區。"""
        layout = getattr(self, "_quick_nav_layout", None)
        buttons = list(getattr(self, "_quick_nav_buttons", {}).values())
        if layout is None or not buttons:
            return
        # 取目前 workspace 寬度；resizeEvent 發生時子容器的 layout 幾何可能尚未更新。
        available = max(1, self.contentsRect().width() - 20)
        spacing = layout.horizontalSpacing()
        chosen = 1
        for columns in range(len(buttons), 0, -1):
            widths = [0] * columns
            for index, button in enumerate(buttons):
                column = index % columns
                widths[column] = max(widths[column], button.sizeHint().width())
            if sum(widths) + spacing * (columns - 1) <= available:
                chosen = columns
                break
        if chosen == self._quick_nav_columns:
            return
        while layout.count():
            layout.takeAt(0)
        for col in range(len(buttons) + 1):
            layout.setColumnStretch(col, 0)
        for index, button in enumerate(buttons):
            layout.addWidget(button, index // chosen, index % chosen)
        layout.setColumnStretch(chosen, 1)
        self._quick_nav_columns = chosen

    @staticmethod
    def _label_for_key(key: str) -> str:
        return {
            "summary": "市場總覽",
            "index": "大盤走勢與狀態",
            "cohort": COHORT_PAGE_LABEL,
        }[key]

    def _available_overview_key(self) -> str:
        if self._last_overview_key in self._widgets:
            return self._last_overview_key
        return next(key for key in self._OVERVIEW_KEYS if key in self._widgets)

    def _select_direction(self, direction: str) -> bool:
        category_index = self.primary_view_selector.currentData()
        if category_index == "industries":
            key = f"{direction}_industries"
        else:
            key = f"{direction}_stocks"
        return self.select_view(key)

    def _refresh_active_selection_indicator(self, *_args) -> None:
        key = self._key_by_widget.get(self.legacy_tabs.currentWidget())
        if key is None:
            return
        context_label = getattr(self, "comparison_context_label", None)
        if context_label is not None:
            context_label.setText(self._format_active_selection_indicator(key))

    def _on_primary_view_changed(self, _index: int) -> None:
        view_key = self.primary_view_selector.currentData()
        if view_key == "overview":
            self.select_view(self._available_overview_key())
        elif view_key == "stocks":
            key = self._last_stock_key
            self.select_view(key if key in self._widgets else "strong_stocks")
        elif view_key == "industries":
            key = self._last_industry_key
            self.select_view(key if key in self._widgets else "strong_industries")
        elif view_key == "strength_board":
            self.select_view("strength_board")
        elif view_key == "flow":
            self.select_view("flow")

    def _on_overview_view_changed(self, _index: int) -> None:
        key = self.overview_selector.currentData()
        if isinstance(key, str):
            self.select_view(key)

    def _sync_controls_from_tabs(self, _index: int) -> None:
        key = self._key_by_widget.get(self.legacy_tabs.currentWidget())
        if key is None:
            # 題材頁由獨立 route 負責；舊 tab 仍留在 stack 並由外部導航使用。
            self.controls_bar.hide()
            return
        self.controls_bar.show()
        self._sync_controls_for_key(key)

    def _sync_controls_for_key(self, key: str) -> None:
        category = _CATEGORY_BY_KEY[key]
        if category == "overview":
            self._last_overview_key = key
        elif category == "stocks":
            self._last_stock_key = key
        elif category == "industries":
            self._last_industry_key = key

        self._set_combo_data(self.primary_view_selector, category)
        self._set_combo_data(
            self.overview_selector,
            key if category == "overview" else None,
        )
        self.overview_selector.setVisible(category == "overview")
        show_direction = category in {"stocks", "industries"}
        self.direction_buttons["strong"].setVisible(show_direction)
        self.direction_buttons["weak"].setVisible(show_direction)
        if show_direction:
            direction = "strong" if key.startswith("strong_") else "weak"
            self.direction_buttons[direction].setChecked(True)
        nav_group = getattr(self, "_quick_nav_group", None)
        nav_buttons = getattr(self, "_quick_nav_buttons", {})
        if nav_group is not None and nav_buttons:
            nav_group.setExclusive(False)
            for bkey, btn in nav_buttons.items():
                btn.setChecked(bkey == key)
            nav_group.setExclusive(True)
        role_label = getattr(self, "subpage_role_label", None)
        if role_label is not None:
            role_label.setText(self._role_description_for_key(key))
        context_label = getattr(self, "comparison_context_label", None)
        if context_label is not None:
            context_label.setText(self._format_active_selection_indicator(key))

    def _active_observation_date_text(self, key: str) -> str:
        widget = self._widgets.get(key)
        if widget is None:
            return "未提供"
        if key == "index" and isinstance(widget, MarketIndexPage):
            h_date = getattr(widget, "_selected_chart_date", "") or getattr(widget, "_chart_date", "")
            r_date = getattr(widget, "_regime_date", "")
            if h_date and r_date:
                return f"走勢 {h_date} / 狀態 {r_date}"
            return h_date or r_date or "尚未載入"
        snap = getattr(widget, "_last_snapshot", None)
        snap_date = getattr(snap, "as_of_date", None) if snap is not None else None
        if snap_date is not None and hasattr(snap_date, "isoformat"):
            return snap_date.isoformat()
        flow_date = getattr(widget, "_dashboard_as_of_date", None)
        if flow_date is not None and hasattr(flow_date, "isoformat"):
            return flow_date.isoformat()
        as_of = getattr(widget, "as_of_date", None)
        if as_of is not None and hasattr(as_of, "isoformat"):
            return f"{as_of.isoformat()}（評估日）"
        return "依目前來源標示"

    def _format_active_selection_indicator(self, key: str) -> str:
        title_map = {
            "summary": "市場總覽",
            "index": "大盤走勢與狀態" if self._has_combined_index else "大盤狀態",
            "strength_board": "強弱勢排行",
            "cohort": COHORT_PAGE_LABEL,
            "strong_stocks": "強勢個股",
            "weak_stocks": "弱勢個股",
            "strong_industries": "強勢產業",
            "weak_industries": "弱勢產業",
            "flow": BROKER_FLOW_PAGE_LABEL,
            "taiex_history": "加權指數歷史走勢",
        }
        page_title = title_map.get(key, key)
        obs_date = self._active_observation_date_text(key)
        return (
            f"目前頁面：{page_title}｜市場：台股（TWSE／TPEx）｜觀測日：{obs_date}"
            f"｜{self._comparison_context_for_key(key)}"
        )

    @staticmethod
    def _comparison_context_for_key(key: str) -> str:
        contexts = {
            "summary": "比較口徑：每日決策快照｜市場廣度與產業比較｜截至日與品質以本頁卡片為準",
            "index": "比較口徑：台股加權指數｜圖表與規則判讀各自標示資料截至日",
            "strength_board": "比較口徑：個股與產業各自排行｜依所選期間查詢，各榜分開判讀",
            "cohort": "比較口徑：已發布研究名單｜站上均線三態（通過／未通過／未知）",
            "strong_stocks": "比較口徑：本機強勢個股篩選｜依所選期間與不完整欄位標記",
            "weak_stocks": "比較口徑：本機弱勢個股篩選｜依所選期間與不完整欄位標記",
            "strong_industries": "比較口徑：強勢產業指數｜非固定研究 cohort",
            "weak_industries": "比較口徑：弱勢產業指數｜非固定研究 cohort",
            "flow": "比較口徑：券商分點買賣超｜TWSE／TPEx 依所選股票或分點區間呈現",
            "taiex_history": "比較口徑：加權指數歷史走勢｜依圖表標示的日期範圍與來源判讀",
        }
        return contexts.get(key, "比較口徑：依目前來源日期與樣本範圍獨立呈現")

    @staticmethod
    def _role_description_for_key(key: str) -> str:
        descriptions = {
            "summary": "市場總覽（每日決策）：顯示已保存的決策快照、市場廣度、產業比較與研究名單；與即時盤中分開判讀。",
            "index": "查看台股加權指數日線，並按「檢測市場狀態」查看技術規則判讀。請核對兩區各自的資料日。",
            "strength_board": "強弱勢排行總覽：以單次查詢同時對照強／弱勢個股與強／弱勢產業排行，支援即時篩選與下鑽。",
            "cohort": "查看已發布快照中有多少名單股票站上均線。統計範圍限該名單。",
            "strong_stocks": "強勢個股：依選取時間範圍呈現本機篩選結果前段班，須手動點擊『載入數據』。",
            "weak_stocks": "弱勢個股：依選取時間範圍呈現本機篩選跌幅前段班，須手動點擊『載入數據』。",
            "strong_industries": "強勢產業：檢視產業指數與成分表現排名（非固定研究 cohort），不含未來績效預測。",
            "weak_industries": "弱勢產業：檢視相對落後之產業指數表現，須手動點擊『載入數據』。",
            "flow": "查看已追蹤券商分點的買賣超，依個股查分點或依分點查股票。",
        }
        return descriptions.get(key, "市場分析子頁：依各自資料來源獨立呈現，不混用快照日期。")

    @staticmethod
    def _set_combo_data(combo: QComboBox, value: str | None) -> None:
        old_block = combo.blockSignals(True)
        try:
            index = combo.findData(value) if value is not None else -1
            if index >= 0:
                combo.setCurrentIndex(index)
        finally:
            combo.blockSignals(old_block)

    def select_widget(self, widget: QWidget) -> bool:
        """依 widget 身分切換，未知或未映射的元件回傳 False。"""

        key = self._key_by_widget.get(widget)
        return self.select_view(key) if key is not None else False

    def select_view(self, key: str) -> bool:
        """切換至既有 view；未映射的 key 不改變目前頁面。"""

        if key == "taiex_history" and self._has_combined_index:
            key = "index"
        if key in _LEGACY_STRENGTH_KEYS and self._has_unified_strength:
            board = self._widgets["strength_board"]
            self.legacy_tabs.setCurrentWidget(board)
            focus_fn = getattr(board, "focus_section", None)
            if callable(focus_fn):
                focus_fn(key)
            return self.legacy_tabs.currentWidget() is board
        widget = self._widgets.get(key)
        if widget is None:
            return False
        self.legacy_tabs.setCurrentWidget(widget)
        return self.legacy_tabs.currentWidget() is widget
