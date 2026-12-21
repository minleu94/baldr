"""
Smart Money Flow - Terminal Style Scanner 主視圖
整合 Summary Strip 與使用 Custom Delegate 的 Scanner Table。
已優化：採用左右分欄、增加股票資訊摘要面板、整合雙向资金長條圖分點明細表、美化控制列與表格樣式。
"""

import inspect
from datetime import date, datetime
from html import escape
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTableView, QMessageBox, QLineEdit,
    QSplitter, QComboBox, QHeaderView, QFrame, QSizePolicy,
    QGridLayout, QPlainTextEdit,
)
from PySide6.QtCore import (
    QEvent, QItemSelectionModel, QModelIndex, QPoint, QSignalBlocker, QSortFilterProxyModel, QTimer, Qt, Signal,
)
from PySide6.QtGui import QColor

from ui_qt.widgets.info_button import InfoButton
from app_module.broker_flow_service import BrokerFlowService
from app_module.broker_flow_dashboard_dtos import BrokerFlowDashboardQuery
from app_module.research_session import ResearchStockContextDTO
from app_module.paper_portfolio_time import taiwan_market_today
from app_module.watchlist_service import WatchlistService
from decision_module.flow_contracts import SmartMoneySummaryDTO
from ui_qt.views.smart_money.summary_strip import SummaryStrip
from ui_qt.views.smart_money.terminal_table_model import (
    ROLE_BADGES,
    TerminalTableModel,
    BranchTrackerTableModel,
    StockBranchDetailTableModel,
)
from ui_qt.views.smart_money.terminal_delegate import TerminalScannerDelegate
from ui_qt.views.smart_money.detail_table_delegate import DetailTableDelegate
from ui_qt.views.smart_money.branch_timeline import BranchTimeline
from ui_qt.workers.task_worker import TaskWorker
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.layout_helpers import (
    CurrentPageSizeTabWidget, create_scroll_area, ensure_visible_rows, set_scroll_content_constraints,
)
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.widgets.theme_widgets import ChevronComboBox, EmptyStatePanel


class SmartMoneyScannerProxyModel(QSortFilterProxyModel):
    """在目前 scanner model 範圍內篩選代號／名稱，並沿用原始排序語意。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._search_text = ""
        self.setDynamicSortFilter(True)

    def set_search_text(self, value: str) -> None:
        normalized = str(value or "").strip().casefold()
        if normalized == self._search_text:
            return
        self.beginFilterChange()
        self._search_text = normalized
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def matches_signal(self, signal) -> bool:
        if not self._search_text:
            return True
        stock_code = str(getattr(signal, "stock_code", "") or "").casefold()
        stock_name = str(getattr(signal, "stock_name", "") or "").casefold()
        return self._search_text in stock_code or self._search_text in stock_name

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        if column in {0, 1, 2, 3, 4}:
            super().sort(column, order)

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:  # noqa: N802
        source_model = self.sourceModel()
        if not isinstance(source_model, TerminalTableModel):
            return True
        return self.matches_signal(source_model.get_signal_at(source_row))

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:  # noqa: N802
        source_model = self.sourceModel()
        if not isinstance(source_model, TerminalTableModel):
            return super().lessThan(left, right)
        left_signal = source_model.get_signal_at(left.row())
        right_signal = source_model.get_signal_at(right.row())
        if left_signal is None or right_signal is None:
            return super().lessThan(left, right)

        column = left.column()
        if column == 0:
            return left_signal.smart_money_score < right_signal.smart_money_score
        if column == 1:
            return (left_signal.stock_code, left_signal.stock_name) < (
                right_signal.stock_code,
                right_signal.stock_name,
            )
        if column == 2:
            return left_signal.aggregation.total_net_qty < right_signal.aggregation.total_net_qty
        if column == 3:
            return left_signal.branch_concentration < right_signal.branch_concentration
        if column == 4:
            left_semantic = source_model.semantics_by_code.get(left_signal.stock_code)
            right_semantic = source_model.semantics_by_code.get(right_signal.stock_code)
            return str(getattr(left_semantic, "primary_state", "")) < str(
                getattr(right_semantic, "primary_state", "")
            )
        return False

    def get_signal_at(self, row: int):
        if not (0 <= row < self.rowCount()):
            return None
        source_model = self.sourceModel()
        if not isinstance(source_model, TerminalTableModel):
            return None
        source_index = self.mapToSource(self.index(row, 0))
        return source_model.get_signal_at(source_index.row())


class SmartMoneyFlowView(QWidget):
    """Terminal Style Smart Money Scanner 主視圖"""

    RESPONSIVE_BREAKPOINT = 1120
    stockResearchRequested = Signal(object)
    returnRequested = Signal()

    def __init__(
        self,
        broker_flow_service: BrokerFlowService,
        watchlist_service: WatchlistService = None,
        smart_money_semantic_service=None,
        parent=None,
        task_worker_factory=TaskWorker,
    ):
        super().__init__(parent)
        self.flow_service = broker_flow_service
        self.watchlist_service = watchlist_service
        self.smart_money_semantic_service = smart_money_semantic_service
        self._data_loaded = False
        self._all_scanner_signals = []
        self._task_worker_factory = task_worker_factory
        self._request_ids = {"dashboard": 0, "detail": 0, "branch": 0}
        self._workers = {}
        self._retired_workers = []
        # Details must share the dashboard's verified Taiwan-market cutoff.
        # Until the first snapshot arrives, there is no safe as-of date to use.
        self._dashboard_as_of_date: date | None = None
        self._dashboard_snapshot = None
        self._dashboard_period: str | None = None
        self._dashboard_scope: str | None = None
        self._requested_as_of_date: date | None = None
        self._dashboard_requested_as_of: date | None = None
        self._branch_request_context: tuple[str, str, date] | None = None
        self._branch_selection_key: str | None = None
        self._requested_stock_code: str | None = None
        self._scanner_source_model: TerminalTableModel | None = None
        self._scanner_has_result = False
        self._scanner_width_cache_model: object | None = None
        self._scanner_width_cache_font_signature: tuple[str, float, int, int] | None = None
        self._scanner_width_cache: tuple[int, int, int, int] | None = None
        self._smart_money_narrow: bool | None = None
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self._fit_table_layouts)
        self._detail_reveal_timer = QTimer(self)
        self._detail_reveal_timer.setSingleShot(True)
        self._detail_reveal_timer.timeout.connect(self._reveal_narrow_detail_rows)
        self._detail_scroll_pending = False

        # 色彩設定 (更為精緻的深藍黑背景)
        palette = self.palette()
        palette.setColor(self.backgroundRole(), QColor(MIDNIGHT_ANALYST.app_bg))
        self.setPalette(palette)
        self.setAutoFillBackground(True)

        # 設置全域控制元件樣式
        self.setStyleSheet(f"""
            QComboBox {{
                background-color: {MIDNIGHT_ANALYST.surface_2};
                color: {MIDNIGHT_ANALYST.text_primary};
                border: 1px solid {MIDNIGHT_ANALYST.border};
                border-radius: 6px;
                padding: 5px 23px 5px 10px;
            }}
            QComboBox::drop-down {{
                border: none;
                width: 20px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {MIDNIGHT_ANALYST.surface_2};
                color: {MIDNIGHT_ANALYST.text_primary};
                selection-background-color: {MIDNIGHT_ANALYST.table_selected};
                border: 1px solid {MIDNIGHT_ANALYST.border};
            }}
            QLineEdit {{
                background-color: {MIDNIGHT_ANALYST.surface_2};
                color: {MIDNIGHT_ANALYST.text_primary};
                border: 1px solid {MIDNIGHT_ANALYST.border};
                border-radius: 6px;
                padding: 5px 10px;
            }}
        """)

        self._setup_ui()

    def _setup_ui(self):
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        page_content = QWidget()
        main_layout = QVBoxLayout(page_content)
        main_layout.setSpacing(5)
        main_layout.setContentsMargins(8, 6, 8, 8)

        # --- Top: Summary Strip ---
        self.summary_strip = SummaryStrip(self)

        # --- Controls Bar ---
        control_widget = QWidget()
        self.control_widget = control_widget
        control_widget.setObjectName("brokerFlowControls")
        control_widget.setStyleSheet(
            f"QWidget#brokerFlowControls {{ background: {MIDNIGHT_ANALYST.surface_1};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
        )
        control_layout = QVBoxLayout(control_widget)
        control_layout.setContentsMargins(10, 6, 10, 8)
        control_layout.setSpacing(6)
        self.control_layout = QGridLayout()
        control_layout.addLayout(self.control_layout)
        self.control_layout.setHorizontalSpacing(8)
        self.control_layout.setVerticalSpacing(5)

        self.control_title_label = QLabel("券商分點買賣超")
        self.control_title_label.setWordWrap(True)
        self.control_title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; font-size: 14pt;"
        )
        self.scope_explanation = QLabel(
            "先選股票看分點，再雙擊分點查看其交易股票。歷史查詢按交易日截取，"
            "資料發布時間與完整涵蓋未必可驗證，不能推定當時已可取得。"
        )
        self.scope_explanation.setWordWrap(True)
        self.scope_explanation.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        control_layout.addWidget(self.scope_explanation)

        self.control_info_button = InfoButton("smart_money_flow", self)

        self.period_label = QLabel("週期")
        self.period_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: bold;")
        self.period_combo = ChevronComboBox()
        self.period_combo.addItems(["日線 (DAY)", "週線 (WEEK)", "月線 (MONTH)"])
        self.period_combo.setCurrentIndex(1)
        self.period_combo.currentIndexChanged.connect(self._on_period_changed)
        self.scope_label = QLabel("範圍")
        self.scope_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: bold;")
        self.scope_combo = ChevronComboBox()
        self.scope_combo.addItem("Top / Bottom 50", "top_bottom_50")
        self.scope_combo.addItem("Top 50 買超", "top50")
        self.scope_combo.addItem("Bottom 50 賣超", "bottom50")
        self.scope_combo.addItem("全部", "all")
        self.scope_combo.setToolTip("主表預設顯示買超前 50 與賣超前 50。摘要涵蓋本次掃描的分點樣本。")
        self.scope_combo.currentIndexChanged.connect(lambda _idx=False: self._on_scope_changed())
        self.search_label = QLabel("搜尋")
        self.search_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: bold;")
        self.scanner_search_input = QLineEdit()
        self.scanner_search_input.setPlaceholderText("代號或名稱")
        self.scanner_search_input.setAccessibleName("搜尋目前主表")
        self.scanner_search_input.setAccessibleDescription(
            "只搜尋目前已載入的 Top／Bottom／All 主表範圍，不擴大市場範圍，也不重新查詢資料。"
        )
        self.scanner_search_input.setToolTip(
            "只搜尋目前主表範圍內的股票代號或名稱；不會搜尋全市場或重新讀取資料。"
        )
        self.scanner_search_input.setClearButtonEnabled(True)
        self.scanner_search_input.textChanged.connect(self._on_scanner_search_changed)
        self.scanner_row_count_label = QLabel("尚未載入")
        self.scanner_row_count_label.setAccessibleName("主表顯示筆數")
        self.scanner_row_count_label.setAccessibleDescription(
            "計算目前所選主表範圍與搜尋條件的符合列，不代表市場完整母體。"
        )
        self.scanner_row_count_label.setToolTip(
            "只計算目前所選主表範圍與搜尋條件的符合列，不代表市場完整母體。"
        )
        self.scanner_row_count_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; margin-left: 4px;")
        self.scanner_quality_label = QLabel("品質：尚未載入")
        self.scanner_quality_label.setAccessibleName("主表顯示列品質分類筆數")
        self.scanner_quality_label.setAccessibleDescription(
            "統計目前主表顯示列中含估算事件、張數未知事件及事件分類未知的股票列數；"
            "不代表市場完整母體。"
        )
        self.scanner_quality_label.setToolTip(
            "統計目前主表顯示列。含估算事件或張數未知事件的列，只要至少有一筆相應事件便計一檔。"
            "張數未知表示無法折算，不代表沒有交易或 0 張。事件分類計數合計為 0 時，品質按未知顯示。"
            "這些數字不代表市場完整母體。"
        )
        self.scanner_quality_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; margin-left: 6px;")
        self.scanner_quality_label.setWordWrap(True)
        self.scanner_row_count_label.setWordWrap(True)

        self.chart_label = QLabel("趨勢圖")
        self.chart_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: bold;")
        self.chart_combo = ChevronComboBox()
        self.chart_combo.addItem("柱狀", "bar")
        self.chart_combo.addItem("折線", "line")
        self.chart_combo.addItem("面積", "area")
        self.chart_combo.setCurrentIndex(0)
        self.chart_combo.currentIndexChanged.connect(self._on_chart_changed)
        self.density_label = QLabel("版面")
        self.density_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 700;")
        self.density_combo = ChevronComboBox()
        self.density_combo.addItem("自動", "auto")
        self.density_combo.addItem("精簡", "compact")
        self.density_combo.addItem("完整", "full")
        self.density_combo.setAccessibleName("分點表格版面")
        self.density_combo.setToolTip("自動依表格寬度顯示欄位。精簡顯示主要欄位，完整可水平捲動查看所有欄位。")
        self.density_combo.currentIndexChanged.connect(self._apply_table_density)
        # 按鈕美化：所有操作按鈕維持緊湊 Maximum 寬度，置於頂部單一動作列避免佔滿整列
        self.refresh_btn = QPushButton("開始掃描")
        self.refresh_btn.setProperty("variant", "primary")
        self.refresh_btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.refresh_btn.clicked.connect(self._refresh_data)
        self.refresh_btn.setAccessibleName("依目前週期與範圍開始掃描")
        self.latest_btn = QPushButton("回到最新")
        self.latest_btn.setProperty("variant", "secondary")
        self.latest_btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.latest_btn.setToolTip("解除明選日期，以台灣當日重新讀取。")
        self.latest_btn.clicked.connect(self._return_to_latest)
        self.latest_btn.hide()
        self.return_source_button = QPushButton("← 返回來源")
        self.return_source_button.setProperty("variant", "secondary")
        self.return_source_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.return_source_button.setAccessibleName("返回開啟分點研究的原頁")
        self.return_source_button.setToolTip("核對原頁的選取與來源後返回。")
        self.return_source_button.clicked.connect(lambda _checked=False: self.returnRequested.emit())
        self.return_source_button.hide()

        self.load_status_label = QLabel("就緒")
        self.load_status_label.setAccessibleName("主力掃描狀態")
        self.load_status_label.setAccessibleDescription(
            "顯示主力主表最近一次載入或刷新狀態。"
        )
        self.load_status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.load_status_label.setWordWrap(True)
        self.load_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")

        if self.watchlist_service:
            self.add_watchlist_btn = QPushButton("+ 觀察清單")
            self.add_watchlist_btn.setProperty("variant", "secondary")
            self.add_watchlist_btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            self.add_watchlist_btn.clicked.connect(self._add_to_watchlist)
        self.top_action_bar = QWidget(control_widget)
        self.top_action_bar.setObjectName("brokerFlowTopActionBar")
        self._top_actions_layout = QGridLayout(self.top_action_bar)
        self._top_actions_layout.setContentsMargins(0, 0, 0, 0)
        self._top_actions_layout.setSpacing(6)
        self._top_action_buttons = [self.refresh_btn, self.latest_btn, self.return_source_button]
        if self.watchlist_service:
            self._top_action_buttons.append(self.add_watchlist_btn)
        self._filter_grid = QGridLayout()
        self._filter_grid.setSpacing(6)
        control_layout.addLayout(self._filter_grid)
        self._filter_groups = []
        for label, control in (
            (self.period_label, self.period_combo),
            (self.scope_label, self.scope_combo),
            (self.search_label, self.scanner_search_input),
            (self.chart_label, self.chart_combo),
            (self.density_label, self.density_combo),
        ):
            group = QWidget(control_widget)
            pair = QHBoxLayout(group)
            pair.setContentsMargins(0, 0, 0, 0)
            pair.setSpacing(4)
            label.setBuddy(control)
            if isinstance(control, QComboBox):
                control.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                control.setMinimumContentsLength(3)
            pair.addWidget(label)
            pair.addWidget(control, 1)
            self._filter_groups.append(group)
        self._control_layout_widgets = [
            self.control_title_label, self.control_info_button, self.top_action_bar, *self._filter_groups,
        ]
        self._control_layout_mode: tuple[int, bool, int] | None = None
        self._apply_control_layout(force=True)
        main_layout.addWidget(control_widget)
        main_layout.addWidget(self.summary_strip)
        self._status_grid = QGridLayout()
        self._status_grid.setContentsMargins(8, 0, 8, 0)
        self._status_grid.setSpacing(4)
        self._status_grid.setColumnStretch(0, 1)
        self._scanner_status = QWidget()
        scanner_status_layout = QHBoxLayout(self._scanner_status)
        scanner_status_layout.setContentsMargins(0, 0, 0, 0)
        scanner_status_layout.setSpacing(4)
        scanner_status_layout.addWidget(self.scanner_row_count_label)
        scanner_status_layout.addWidget(self.scanner_quality_label)
        self._status_grid.addWidget(self.load_status_label, 0, 0)
        self._status_grid.addWidget(self._scanner_status, 0, 1)
        self._status_is_stacked = False
        self._scanner_status.hide()
        main_layout.addLayout(self._status_grid)
        self.coverage_details = QPlainTextEdit()
        self.coverage_details.setReadOnly(True)
        self.coverage_details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.coverage_details.setAccessibleName("掃描資料範圍與來源警示")
        self.coverage_details.setMinimumHeight(88)
        self.coverage_details.setMaximumHeight(124)
        self.coverage_details.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border};"
            "border-radius: 8px; padding: 6px;"
        )
        self.coverage_details.hide()
        main_layout.addWidget(self.coverage_details)

        # --- Body: Tabs ---
        self.tab_widget = CurrentPageSizeTabWidget()
        self.coverage_toggle = QPushButton("查看資料範圍")
        self.coverage_toggle.setCheckable(True)
        self.coverage_toggle.setEnabled(False)
        self.coverage_toggle.toggled.connect(self._toggle_coverage)
        self.tab_widget.setCornerWidget(self.coverage_toggle)
        self.tab_widget.setStyleSheet(f"""
            QTabWidget::pane {{ border: 1px solid {MIDNIGHT_ANALYST.surface_2}; background-color: {MIDNIGHT_ANALYST.app_bg}; }}
            QTabBar::tab {{ background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary}; padding: 6px 12px; font-weight: bold; border-right: 1px solid {MIDNIGHT_ANALYST.border}; }}
            QTabBar::tab:selected {{ background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.accent}; border-bottom: 2px solid {MIDNIGHT_ANALYST.accent}; }}
        """)
        main_layout.addWidget(self.tab_widget, 1)

        # === Tab 1: Stock Overview ===
        tab1 = QWidget()
        tab1_layout = QVBoxLayout(tab1)
        tab1_layout.setContentsMargins(10, 10, 10, 10)

        # 改為左右分欄 (Qt.Horizontal)
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(6)
        self.splitter.setStyleSheet(f"QSplitter::handle {{ background: {MIDNIGHT_ANALYST.border}; }}")

        scanner_pane = QWidget()
        scanner_layout = QVBoxLayout(scanner_pane)
        scanner_layout.setContentsMargins(0, 0, 0, 0)
        self.scanner_empty_state = EmptyStatePanel("尚未掃描分點資料", "按「開始掃描」載入目前週期的買賣超。")
        scanner_layout.addWidget(self.scanner_empty_state)

        # Master: Terminal Scanner Table
        self.scanner_table = QTableView()
        self.scanner_table.setSelectionBehavior(QTableView.SelectRows)
        self.scanner_table.setFocusPolicy(Qt.StrongFocus)
        self.scanner_table.setTabKeyNavigation(True)
        self.scanner_table.setAccessibleName("主力資金流向掃描結果")
        self.scanner_table.setAccessibleDescription(
            "使用方向鍵或 Tab 瀏覽股票；信號與近期趨勢提供文字數值替代。"
        )
        self._scanner_proxy_model = SmartMoneyScannerProxyModel(self)
        self.scanner_table.setModel(self._scanner_proxy_model)
        self.scanner_table.selectionModel().selectionChanged.connect(
            self._on_scanner_selection_changed
        )
        self.scanner_table.setSortingEnabled(True)
        self.scanner_table.setMinimumWidth(0)
        self.scanner_table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        apply_financial_table_style(self.scanner_table)
        self.scanner_table.horizontalHeader().setStretchLastSection(False)
        self.scanner_table.horizontalHeader().setMinimumSectionSize(48)
        self.scanner_table.verticalHeader().setVisible(False)
        self.scanner_table.setShowGrid(False)

        # 套用自定義委派
        self.delegate = TerminalScannerDelegate(self.scanner_table)
        self.scanner_table.setItemDelegate(self.delegate)
        # 增加 Row Height 以容納 Badges 與 Sparklines
        scanner_layout.addWidget(self.scanner_table, 1)
        scanner_layout.addStretch(0)
        self.scanner_table.hide()
        self.splitter.addWidget(scanner_pane)

        # Detail: Drill-down Card Panel (高質感卡片化與左右排版)
        detail_widget = QFrame()
        detail_widget.setObjectName("DetailCardFrame")
        detail_widget.setMinimumWidth(0)
        detail_widget.setStyleSheet(f"""
            QFrame#DetailCardFrame {{
                background-color: {MIDNIGHT_ANALYST.surface_1};
                border: 1px solid {MIDNIGHT_ANALYST.surface_2};
                border-radius: 8px;
            }}
        """)
        detail_layout = QVBoxLayout(detail_widget)
        self._detail_panel_layout = detail_layout
        self._detail_panel = detail_widget
        detail_widget.installEventFilter(self)

        # 1. 股票摘要與雷達訊號原因卡片
        self.detail_sub_card = QFrame()
        self.detail_sub_card.setStyleSheet(f"""
            QFrame {{
                background-color: {MIDNIGHT_ANALYST.surface_2};
                border: 1px solid {MIDNIGHT_ANALYST.border};
                border-radius: 6px;
            }}
            QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        sub_card_layout = QVBoxLayout(self.detail_sub_card)
        self._stock_summary_layout = sub_card_layout

        self.sub_card_title = QLabel("未選取股票")
        self.sub_card_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14px; font-weight: bold;")

        self.sub_card_stats = QLabel("選取股票後查看分點買賣與訊號原因。")
        self.sub_card_stats.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; line-height: 1.5;")
        self.sub_card_stats.setWordWrap(True)

        sub_card_layout.addWidget(self.sub_card_title)
        sub_card_layout.addWidget(self.sub_card_stats)
        self.research_button = QPushButton("開啟這檔個股研究")
        self.research_button.setProperty("variant", "secondary")
        self.research_button.setEnabled(False)
        self.research_button.clicked.connect(self._request_stock_research)
        sub_card_layout.addWidget(self.research_button)
        detail_layout.addWidget(self.detail_sub_card)

        self.branch_leaders = QFrame(detail_widget)
        self.branch_leaders.setObjectName("brokerBranchLeaders")
        self.branch_leaders.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        leaders_layout = QVBoxLayout(self.branch_leaders)
        leaders_layout.setContentsMargins(9, 6, 9, 6)
        leaders_layout.setSpacing(3)
        leaders_title = QLabel("買賣分點重點")
        leaders_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; border: none;")
        leaders_layout.addWidget(leaders_title)
        self.branch_leaders_text = QLabel("選取股票後顯示本次明細中買賣超最大的分點。")
        self.branch_leaders_text.setTextFormat(Qt.TextFormat.PlainText)
        self.branch_leaders_text.setWordWrap(True)
        self.branch_leaders_text.setMinimumWidth(0)
        self.branch_leaders_text.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
        leaders_layout.addWidget(self.branch_leaders_text)
        self.branch_leaders.setStyleSheet(
            f"QFrame#brokerBranchLeaders {{ background: {MIDNIGHT_ANALYST.surface_1};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
        )
        detail_layout.addWidget(self.branch_leaders)

        # 分點明細表標題
        self.detail_label = QLabel("分點買賣明細")
        self.detail_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; font-weight: bold; letter-spacing: 0.5px;")
        detail_layout.addWidget(self.detail_label)

        self.detail_status_label = QLabel()
        self.detail_status_label.setAccessibleName("個股分點明細狀態")
        self.detail_status_label.setAccessibleDescription(
            "顯示目前選取股票、資料日，以及分點明細的載入或結果狀態。"
        )
        self.detail_status_label.setWordWrap(True)
        self.detail_status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;")
        detail_layout.addWidget(self.detail_status_label)

        # 3. 分點明細表格 (套用雙向水平長條圖 Delegate)
        self.detail_table = QTableView()
        self.detail_table.setSelectionBehavior(QTableView.SelectRows)
        self.detail_table.setFocusPolicy(Qt.StrongFocus)
        self.detail_table.setTabKeyNavigation(True)
        self.detail_table.setAccessibleName("個股分點明細")
        self.detail_table.setAccessibleDescription("使用方向鍵或 Tab 瀏覽分點買賣明細。")
        apply_financial_table_style(self.detail_table)
        self.detail_table.setVerticalScrollMode(QTableView.ScrollMode.ScrollPerItem)
        self.detail_table.setShowGrid(False)
        self.detail_table.horizontalHeader().setStretchLastSection(False)
        self.detail_table.horizontalHeader().setMinimumSectionSize(48)
        self.detail_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.detail_table.verticalHeader().setVisible(False)

        self.detail_delegate = DetailTableDelegate(self.detail_table)
        self.detail_table.setItemDelegate(self.detail_delegate)
        self.detail_table.doubleClicked.connect(self._drill_down_branch_from_detail)
        self._detail_model = StockBranchDetailTableModel(self.detail_table)
        self.detail_table.setModel(self._detail_model)
        self.detail_table.selectionModel().currentRowChanged.connect(self._on_branch_detail_selected)
        self.detail_table.horizontalHeader().setSortIndicator(3, Qt.SortOrder.DescendingOrder)
        self.detail_table.setSortingEnabled(True)
        self.detail_table.hide()
        self.detail_label.hide()
        self.detail_status_label.hide()

        detail_layout.addWidget(self.detail_table, 1)
        self.branch_timeline_label = QPushButton("展開分點近期每日淨買賣超")
        self.branch_timeline_label.setCheckable(True)
        self.branch_timeline_label.setAccessibleName("展開或收合所選分點近期每日淨買賣超")
        detail_layout.addWidget(self.branch_timeline_label)
        self.branch_timeline = BranchTimeline(detail_widget)
        detail_layout.addWidget(self.branch_timeline)
        self.branch_timeline_caption = QLabel("選取分點後顯示最近 5 筆有值交易日；缺日不視為零。")
        self.branch_timeline_caption.setWordWrap(True)
        self.branch_timeline_caption.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        detail_layout.addWidget(self.branch_timeline_caption)
        self.branch_timeline.hide()
        self.branch_timeline_caption.hide()
        self.branch_timeline_label.toggled.connect(self._toggle_branch_timeline)
        self.splitter.addWidget(detail_widget)

        # 設定比例：主表依內容貼合寬度，右側明細保留較大的預設閱讀空間。
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        tab1_layout.addWidget(self.splitter)
        set_scroll_content_constraints(tab1)
        self.tab_widget.addTab(tab1, "依個股查分點")

        # === Tab 2: Branch Tracker ===
        tab2 = QWidget()
        tab2_layout = QVBoxLayout(tab2)
        tab2_layout.setContentsMargins(10, 10, 10, 10)

        b_control_widget = QWidget()
        b_control_widget.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_1}; border-radius: 8px; margin-bottom: 8px;")
        b_control_layout = QHBoxLayout(b_control_widget)
        b_control_layout.setContentsMargins(15, 10, 15, 10)
        branch_label = QLabel("券商分點", styleSheet=f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: bold;")
        b_control_layout.addWidget(branch_label)

        self.branch_combo = ChevronComboBox()
        self.branch_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.branch_combo.setMinimumContentsLength(7)
        self.branch_combo.setAccessibleName("選擇券商分點")
        branch_label.setBuddy(self.branch_combo)
        self.branch_combo.currentIndexChanged.connect(self._on_branch_changed)
        b_control_layout.addWidget(self.branch_combo, 1)
        b_control_layout.addStretch()
        tab2_layout.addWidget(b_control_widget)

        self.branch_status_label = QLabel("尚未載入分點追蹤資料。")
        self.branch_status_label.setAccessibleName("分點追蹤載入狀態")
        self.branch_status_label.setAccessibleDescription(
            "顯示分點追蹤目前選取的分點、資料日與載入結果。"
        )
        self.branch_status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.branch_status_label.setWordWrap(True)
        self.branch_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        tab2_layout.addWidget(self.branch_status_label)

        self.branch_table = QTableView()
        self.branch_table.setSelectionBehavior(QTableView.SelectRows)
        self.branch_table.setFocusPolicy(Qt.StrongFocus)
        self.branch_table.setTabKeyNavigation(True)
        self.branch_table.setAccessibleName("分點追蹤結果")
        self.branch_table.setAccessibleDescription(
            "使用方向鍵或 Tab 瀏覽股票；信號與近期趨勢提供文字數值替代。"
        )
        apply_financial_table_style(self.branch_table)
        self.branch_table.horizontalHeader().setStretchLastSection(False)
        self.branch_table.horizontalHeader().setMinimumSectionSize(48)
        self.branch_table.verticalHeader().setVisible(False)
        self.branch_table.setShowGrid(False)
        self.branch_table.setSortingEnabled(True)
        self.branch_table.horizontalHeader().setSortIndicator(0, Qt.SortOrder.DescendingOrder)
        self.branch_delegate = TerminalScannerDelegate(
            self.branch_table, badges_column=4, trend_column=5, net_column=0,
        )
        self.branch_table.setItemDelegate(self.branch_delegate)
        self.branch_table.doubleClicked.connect(self._open_branch_stock)
        self.branch_table.setToolTip("雙擊股票可回到同一資料日的個股分點明細。")
        self.branch_table.hide()
        tab2_layout.addWidget(self.branch_table, 1)
        tab2_layout.addStretch(0)

        self.tab_widget.addTab(tab2, "依分點查股票")
        self.tab_widget.currentChanged.connect(self._on_result_tab_changed)
        for table in (self.scanner_table, self.detail_table, self.branch_table):
            table.viewport().installEventFilter(self)
            table.installEventFilter(self)

        self._on_chart_changed()
        self._apply_table_density()
        self._apply_responsive_layout(force=True)
        self.page_scroll_area = create_scroll_area(
            page_content, object_name="smartMoneyPageScrollArea"
        )
        self.page_scroll_area.verticalScrollBar().rangeChanged.connect(self._scroll_to_narrow_detail_rows)
        page_layout.addWidget(self.page_scroll_area)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_responsive_layout()
        self._queue_table_fit()

    def eventFilter(self, watched, event):  # noqa: N802 - Qt override
        if watched is getattr(self, "_detail_panel", None):
            if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
                self._queue_table_fit()
        elif event.type() == QEvent.Type.Resize:
            self._queue_table_fit()
        elif event.type() == QEvent.Type.FontChange:
            self._apply_table_density()
        return super().eventFilter(watched, event)

    def _apply_responsive_layout(self, *, force: bool = False) -> None:
        self._apply_control_layout()
        self._layout_status_summary()
        narrow = self.width() < self.RESPONSIVE_BREAKPOINT
        if not force and narrow == self._smart_money_narrow:
            return
        self._smart_money_narrow = narrow
        self.splitter.setOrientation(Qt.Orientation.Vertical if narrow else Qt.Orientation.Horizontal)
        padding = 6 if narrow else 10
        self._detail_panel_layout.setContentsMargins(padding, padding, padding, padding)
        self._detail_panel_layout.setSpacing(4 if narrow else 6)
        card_padding = 6 if narrow else 8
        self._stock_summary_layout.setContentsMargins(10, card_padding, 10, card_padding)
        self._stock_summary_layout.setSpacing(3 if narrow else 4)
        selection = self.scanner_table.selectionModel().selectedRows()
        if selection:
            signal = self._scanner_proxy_model.get_signal_at(selection[0].row())
            if signal is not None:
                self._render_stock_summary(signal)
        self.splitter.setStretchFactor(0, 0 if narrow else 1)
        self.splitter.setStretchFactor(1, 1 if narrow else 0)
        if narrow:
            if self._detail_model.rowCount():
                self._detail_reveal_timer.start(0)
            else:
                detail_pane = self.splitter.widget(1)
                self.splitter.setSizes([self.height(), detail_pane.minimumSizeHint().height()])
        else:
            self._detail_scroll_pending = False
            self.splitter.setMinimumHeight(0)
            self.splitter.setSizes([max(600, self.width() - 476), 450])

    def _reveal_narrow_detail_rows(self) -> None:
        if not self._smart_money_narrow or not self.detail_table.isVisible() or not self._detail_model.rowCount():
            return
        content = self.page_scroll_area.widget()
        scanner_pane = self.splitter.widget(0)
        detail_pane = self.splitter.widget(1)
        scanner_height = scanner_pane.minimumSizeHint().height()
        detail_minimum = max(
            detail_pane.minimumSizeHint().height(),
            detail_pane.layout().totalHeightForWidth(detail_pane.width()),
        )
        handle = self.splitter.handleWidth()
        self.splitter.setMinimumHeight(scanner_height + handle + detail_minimum)
        detail_height = max(detail_minimum, self.splitter.height() - scanner_height - handle)
        self.splitter.setSizes([scanner_height, detail_height])
        content.layout().activate()
        page = self.tab_widget.currentWidget()
        page.layout().activate()
        detail_pane.layout().activate()
        # 若這次配置讓頁面變高，捲軸範圍更新後會再試一次。
        self._detail_scroll_pending = True
        QTimer.singleShot(0, self, self._scroll_to_narrow_detail_rows)

    def _scroll_to_narrow_detail_rows(self) -> None:
        if not self._detail_scroll_pending or not self.detail_table.isVisible():
            return
        table = self.detail_table
        last_row = min(3, self._detail_model.rowCount()) - 1
        first = table.visualRect(self._detail_model.index(0, 0))
        last = table.visualRect(self._detail_model.index(last_row, 0))
        area = self.page_scroll_area
        content = area.widget()
        top = table.viewport().mapTo(content, first.topLeft()).y()
        bottom = table.viewport().mapTo(content, last.bottomLeft()).y()
        scroll_bar = area.verticalScrollBar()
        min_scroll = max(0, bottom + 1 - area.viewport().height())
        max_scroll = max(0, top - 6)
        if min_scroll <= scroll_bar.value() <= max_scroll:
            self._detail_scroll_pending = False
            return
        scroll_bar.setValue(min(max(scroll_bar.value(), min_scroll + 6), max_scroll))
        self._detail_scroll_pending = scroll_bar.value() < min_scroll

    def _layout_status_summary(self) -> None:
        metrics = self.load_status_label.fontMetrics()
        labels_width = sum(
            metrics.horizontalAdvance(label.text())
            for label in (self.load_status_label, self.scanner_row_count_label, self.scanner_quality_label)
        )
        stacked = not self._scanner_status.isHidden() and labels_width + 44 > self.width()
        self.scanner_row_count_label.setWordWrap(stacked)
        self.scanner_quality_label.setWordWrap(stacked)
        if stacked == self._status_is_stacked:
            return
        self._status_is_stacked = stacked
        self._status_grid.removeWidget(self.load_status_label)
        self._status_grid.removeWidget(self._scanner_status)
        if stacked:
            self._status_grid.addWidget(self.load_status_label, 0, 0, 1, 2)
            self._status_grid.addWidget(self._scanner_status, 1, 0, 1, 2, Qt.AlignmentFlag.AlignLeft)
        else:
            self._status_grid.addWidget(self.load_status_label, 0, 0)
            self._status_grid.addWidget(self._scanner_status, 0, 1)

    def _apply_control_layout(self, *, force: bool = False) -> None:
        width = self.width()
        columns = 5 if width >= 1200 else 3 if width >= 750 else 2 if width >= 475 else 1
        stacked_actions = width < 760
        action_columns = 2 if width < 475 else len(self._top_action_buttons)
        mode = (columns, stacked_actions, action_columns)
        if not force and mode == self._control_layout_mode:
            return
        self._control_layout_mode = mode
        for index, button in enumerate(self._top_action_buttons):
            self._top_actions_layout.removeWidget(button)
            self._top_actions_layout.addWidget(button, index // action_columns, index % action_columns)
        for w in (self.control_title_label, self.control_info_button, self.top_action_bar):
            self.control_layout.removeWidget(w)
        while self.control_layout.count():
            item = self.control_layout.takeAt(0)
            del item
        self.control_layout.addWidget(self.control_title_label, 0, 0)
        self.control_layout.addWidget(self.control_info_button, 0, 1)
        self.control_layout.setColumnStretch(0, 0)
        self.control_layout.setColumnStretch(1, 0)
        self.control_layout.setColumnStretch(2, 1)
        self.control_layout.setColumnStretch(3, 0)
        if stacked_actions:
            self.control_layout.addWidget(
                self.top_action_bar, 1, 0, 1, 4, Qt.AlignmentFlag.AlignLeft
            )
        else:
            self.control_layout.addWidget(
                self.top_action_bar, 0, 3, 1, 1, Qt.AlignmentFlag.AlignRight
            )
        for column in range(len(self._filter_groups)):
            self._filter_grid.setColumnStretch(column, int(column < columns))
        for index, group in enumerate(self._filter_groups):
            self._filter_grid.removeWidget(group)
            self._filter_grid.addWidget(group, index // columns, index % columns)

    def _queue_table_fit(self) -> None:
        if not self._fit_timer.isActive():
            self._fit_timer.start(0)

    def _fit_table_layouts(self) -> None:
        detail = self._detail_panel
        minimum = 0
        if not self._smart_money_narrow and self.detail_table.isVisible():
            # 左右分割時 QSplitter 不會按右欄寬度預留換行文字的高度。
            layout = self._detail_panel_layout
            minimum = max(layout.minimumSize().height(),
                          layout.totalHeightForWidth(detail.contentsRect().width())) + 2 * detail.frameWidth()
        if detail.minimumHeight() != minimum:
            detail.setMinimumHeight(minimum)
            self.tab_widget.updateGeometry()
        self._fit_scanner_diagnostic_column()
        self._fit_detail_table_columns()
        self._fit_branch_table_columns()

    def _apply_table_density(self) -> None:
        compact = self.density_combo.currentData() == "compact"
        for table in (self.scanner_table, self.detail_table, self.branch_table):
            height = max(28 if compact else 36, table.fontMetrics().height() + (12 if compact else 18))
            table.verticalHeader().setDefaultSectionSize(height)
            ensure_visible_rows(table, rows=5)
        self._queue_table_fit()

    def _on_result_tab_changed(self, index: int) -> None:
        scanning = index == 0
        self.scope_combo.setEnabled(scanning and "dashboard" not in self._workers)
        self.scanner_search_input.setEnabled(scanning)
        self._scanner_status.setVisible(scanning and self._scanner_has_result)
        self._layout_status_summary()
        watchlist = getattr(self, "add_watchlist_btn", None)
        if watchlist is not None:
            watchlist.setEnabled(scanning)
        if not scanning:
            self._detail_scroll_pending = False
            self._on_branch_changed()
        self._queue_table_fit()

    def _get_current_period_val(self) -> str:
        return ("day", "week", "month")[self.period_combo.currentIndex()]

    def _on_period_changed(self):
        self._refresh_data()

    def _on_chart_changed(self):
        chart_type = self.chart_combo.currentData()
        self.delegate.chart_type = chart_type
        self.branch_delegate.chart_type = chart_type
        current_table = self.scanner_table if self.tab_widget.currentIndex() == 0 else self.branch_table
        current_table.viewport().update()

    def _on_scope_changed(self):
        if self._data_loaded or self._all_scanner_signals:
            self._refresh_data()

    def _filter_scanner_signals(self, signals):
        mode = self.scope_combo.currentData() if hasattr(self, "scope_combo") else "top_bottom_50"
        signals = list(signals or [])
        if mode == "all":
            return signals

        positive = [s for s in signals if s.aggregation.total_net_qty > 0]
        negative = [s for s in signals if s.aggregation.total_net_qty < 0]

        top = sorted(positive, key=lambda s: s.smart_money_score, reverse=True)[:50]
        bottom = sorted(negative, key=lambda s: s.aggregation.total_net_qty)[:50]

        if mode == "top50":
            return top
        if mode == "bottom50":
            return bottom

        filtered = []
        seen_codes = set()
        for signal in [*top, *bottom]:
            if signal.stock_code in seen_codes:
                continue
            filtered.append(signal)
            seen_codes.add(signal.stock_code)
        return filtered

    def _apply_scanner_signals(self, signals, *, semantics_by_code=None):
        filtered_signals = self._filter_scanner_signals(signals)
        semantics_by_code = semantics_by_code or {}
        old_model = self._scanner_source_model
        self._scanner_source_model = TerminalTableModel(
            filtered_signals, parent=self, semantics_by_code=semantics_by_code,
        )
        self._scanner_proxy_model.setSourceModel(self._scanner_source_model)
        if old_model is not None:
            old_model.deleteLater()
        self._scanner_proxy_model.set_search_text(self.scanner_search_input.text())
        self.scanner_model = self._scanner_proxy_model
        self._scanner_has_result = True
        self._scanner_width_cache_model = None
        self._scanner_width_cache_font_signature = None
        self._scanner_width_cache = None
        self.scanner_table.clearSelection()
        self._update_scanner_search_summary()

        scanner_header = self.scanner_table.horizontalHeader()
        scanner_header.setSectionResizeMode(QHeaderView.Interactive)
        self._fit_scanner_diagnostic_column()

        self._cancel_request("detail")
        self._clear_stock_detail()
        self.sub_card_title.setText("未選取股票")
        self.sub_card_stats.setText("選取股票後查看分點買賣與訊號原因。")
        self.detail_label.hide()
        self.detail_status_label.hide()

    def _update_scanner_search_summary(self) -> None:
        source_model = self._scanner_source_model
        if not self._scanner_has_result or source_model is None:
            self.scanner_row_count_label.setText("尚未載入")
            self.scanner_quality_label.setText("品質：尚未載入")
            return

        scope_count = source_model.rowCount()
        matching_count = self._scanner_proxy_model.rowCount()
        query = self.scanner_search_input.text().strip()
        if scope_count == 0:
            count_text = "顯示 0 檔"
        elif query and matching_count == 0:
            count_text = f"此範圍無符合標的（0／{scope_count}）"
        elif query:
            count_text = f"符合 {matching_count}／範圍 {scope_count} 檔"
        else:
            count_text = f"顯示 {scope_count} 檔"
        self.scanner_row_count_label.setText(count_text)
        scanning = self.tab_widget.currentIndex() == 0
        self._scanner_status.setVisible(scanning)
        self.scanner_table.setVisible(matching_count > 0)
        self.scanner_empty_state.setVisible(matching_count == 0)
        if matching_count == 0:
            self.scanner_empty_state.title_label.setText(
                "目前範圍沒有符合的股票" if query else "此範圍沒有可顯示的股票"
            )
            self.scanner_empty_state.body_label.setText(
                "修改搜尋文字，或切換掃描範圍。" if query else "可調整週期或掃描範圍後重試。"
            )

        estimated_rows = 0
        unavailable_rows = 0
        unclassified_rows = 0
        for row in range(matching_count):
            signal = self._scanner_proxy_model.get_signal_at(row)
            if signal is None:
                continue
            try:
                observed_count = int(
                    getattr(signal, "observed_event_count", 0) or 0
                )
                estimated_count = int(
                    getattr(signal, "estimated_event_count", 0) or 0
                )
                unavailable_count = int(
                    getattr(signal, "unavailable_event_count", 0) or 0
                )
            except (TypeError, ValueError):
                unclassified_rows += 1
                continue
            if min(observed_count, estimated_count, unavailable_count) < 0:
                unclassified_rows += 1
                continue
            if observed_count + estimated_count + unavailable_count <= 0:
                unclassified_rows += 1
                continue
            if estimated_count > 0:
                estimated_rows += 1
            if unavailable_count > 0:
                unavailable_rows += 1
        self.scanner_quality_label.setText(
            f"品質：估算 {estimated_rows}／張數未知 {unavailable_rows}／"
            f"未分類 {unclassified_rows}"
        )
        self._layout_status_summary()

    def _on_scanner_search_changed(self, text: str) -> None:
        selection = self.scanner_table.selectionModel().selectedRows()
        selected_signal = (
            self._scanner_proxy_model.get_signal_at(selection[0].row())
            if selection and self._scanner_source_model is not None
            else None
        )
        self._scanner_proxy_model.set_search_text(text)
        self._update_scanner_search_summary()
        if selected_signal is not None and not self._scanner_proxy_model.matches_signal(selected_signal):
            self.scanner_table.clearSelection()
            self._clear_hidden_scanner_selection(selected_signal)

    def _clear_hidden_scanner_selection(self, signal) -> None:
        self._requested_stock_code = None
        self._cancel_request("detail")
        self._clear_stock_detail()
        self.detail_label.hide()
        self.detail_status_label.setText(
            f"搜尋已隱藏 {signal.stock_name}（{signal.stock_code}）；調整搜尋或重新選股以查看分點資料。"
        )
        self.detail_status_label.setToolTip("")
        self.detail_status_label.show()
        self.sub_card_title.setText("未選取股票")
        self.sub_card_stats.setText("選取股票後查看分點買賣與訊號原因。")

    def _fit_scanner_diagnostic_column(self):
        model = self.scanner_table.model()
        content_model = self._scanner_source_model
        if model is None or content_model is None:
            self._scanner_width_cache_model = None
            self._scanner_width_cache_font_signature = None
            self._scanner_width_cache = None
            return

        font_metrics = self.scanner_table.fontMetrics()
        (
            concentration_width,
            semantic_width,
            badges_width,
            diagnostic_content_width,
        ) = self._scanner_column_content_widths(content_model, font_metrics)
        h0 = str(content_model.headerData(0, Qt.Horizontal) or "分數")
        h1 = str(content_model.headerData(1, Qt.Horizontal) or "股票")
        h2 = str(content_model.headerData(2, Qt.Horizontal) or "淨買賣超")
        h7 = str(content_model.headerData(7, Qt.Horizontal) or "趨勢")
        widths = (
            max(56, font_metrics.horizontalAdvance(h0) + 20, font_metrics.horizontalAdvance("100.0*") + 20),
            max(122, font_metrics.horizontalAdvance(h1) + 24, font_metrics.horizontalAdvance("2330 台積電") + 24),
            max(104, font_metrics.horizontalAdvance(h2) + 26),
            concentration_width, semantic_width, diagnostic_content_width, badges_width,
            max(120, font_metrics.horizontalAdvance(h7) + 24),
        )
        self._fit_result_columns(
            self.scanner_table, widths, core=(0, 1, 2), optional=(3, 4, 7, 6, 5), compact_columns=(3, 4),
        )

    def _fit_branch_table_columns(self) -> None:
        if self.branch_table.isHidden() or self.branch_table.model() is None:
            return
        metrics = self.branch_table.fontMetrics()
        lot_width = max(88, metrics.horizontalAdvance("買進張數") + 22)
        widths = (max(106, lot_width), max(150, metrics.horizontalAdvance("2330 台積電") + 24),
                  lot_width, lot_width, 150, 150)
        self._fit_result_columns(
            self.branch_table, widths, core=(0, 1, 2, 3), optional=(5, 4),
            grow=(2, 4, 1, 1, 1, 2),
        )

    def _fit_result_columns(self, table, widths, *, core, optional, compact_columns=(), grow=None) -> None:
        mode = self.density_combo.currentData()
        available = max(0, table.viewport().width() - 2)
        visible = set(core)
        used = sum(widths[col] for col in core)
        candidates = compact_columns if mode == "compact" else optional
        for col in candidates:
            if mode == "full" or used + widths[col] <= available:
                visible.add(col)
                used += widths[col]
        grow = grow or tuple(int(col == 1) for col in range(len(widths)))
        weight = sum(grow[col] for col in visible)
        extra = max(available - used, 0)
        for col, base in enumerate(widths):
            hidden = col not in visible
            if table.isColumnHidden(col) != hidden:
                table.setColumnHidden(col, hidden)
            if not hidden:
                width = base + extra * grow[col] // weight
                if table.columnWidth(col) != width:
                    table.setColumnWidth(col, width)

    def _scanner_column_content_widths(
        self, model, font_metrics
    ) -> tuple[int, int, int, int]:
        font_signature = (
            self.scanner_table.font().toString(),
            self.scanner_table.devicePixelRatioF(),
            font_metrics.height(),
            font_metrics.horizontalAdvance("MW測試"),
        )
        if (
            self._scanner_width_cache_model is not model
            or self._scanner_width_cache_font_signature != font_signature
            or self._scanner_width_cache is None
        ):
            self._scanner_width_cache = (
                self._fit_text_column_width(
                    model, 3, minimum=54, maximum=70, padding=18
                ),
                self._fit_text_column_width(
                    model, 4, minimum=80, maximum=132, padding=24
                ),
                self._fit_badges_column_width(model, 6, font_metrics),
                self._fit_text_column_width(
                    model, 5, minimum=250, maximum=420, padding=34
                ),
            )
            self._scanner_width_cache_model = model
            self._scanner_width_cache_font_signature = font_signature
        return self._scanner_width_cache

    def _fit_text_column_width(self, model, column: int, minimum: int, maximum: int, padding: int) -> int:
        font_metrics = self.scanner_table.fontMetrics()
        header_text = str(model.headerData(column, Qt.Horizontal) or "")
        content_width = font_metrics.horizontalAdvance(header_text) + padding
        row_count = model.rowCount()
        for row in range(0, row_count, max(1, (row_count + 95) // 96)):
            text = str(model.data(model.index(row, column), Qt.DisplayRole) or "")
            content_width = max(content_width, font_metrics.horizontalAdvance(text) + padding)
        return min(max(content_width, minimum), maximum)

    def _fit_badges_column_width(self, model, column: int, font_metrics) -> int:
        header_text = str(model.headerData(column, Qt.Horizontal) or "")
        content_width = font_metrics.horizontalAdvance(header_text) + 24
        row_count = model.rowCount()
        for row in range(0, row_count, max(1, (row_count + 95) // 96)):
            badges = model.data(model.index(row, column), ROLE_BADGES) or []
            if not badges:
                continue
            badge_width = 20
            for badge in badges:
                badge_width += font_metrics.horizontalAdvance(str(badge)) + 22
            badge_width += max(0, len(badges) - 1) * 4
            content_width = max(content_width, badge_width)
        return min(max(content_width, 128), 280)

    def _drill_down_branch_from_detail(self, index):
        branch = self._detail_model.get_row(index)
        if branch is None:
            return

        match_idx = self.branch_combo.findData(branch.branch_system_key)
        if match_idx < 0:
            # 此項只存在於本次畫面，並不修改使用者的追蹤清單。
            with QSignalBlocker(self.branch_combo):
                self.branch_combo.addItem(f"{branch.branch_display_name}（本次查看）", branch.branch_system_key)
                match_idx = self.branch_combo.count() - 1

        self.branch_combo.setCurrentIndex(match_idx)
        self.tab_widget.setCurrentIndex(1)

    def _period_display_label(self, period):
        return {
            "day": "日線 (DAY)",
            "week": "週線 (WEEK)",
            "month": "月線 (MONTH)",
        }.get(str(period), str(period))

    def _scope_display_label(self, scope):
        index = self.scope_combo.findData(scope)
        return self.scope_combo.itemText(index) if index >= 0 else "範圍未知"

    def _dashboard_query_label(self, period, scope):
        return (
            f"{self._period_display_label(period)}／"
            f"{self._scope_display_label(scope)}"
        )

    def _current_dashboard_query_label(self):
        return self._dashboard_query_label(
            self._get_current_period_val(), self.scope_combo.currentData()
        )

    @staticmethod
    def _coerce_snapshot_date(value) -> date | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            try:
                return date.fromisoformat(text)
            except ValueError:
                return None
        return None

    @staticmethod
    def _normalized_selected_dates(snapshot) -> tuple[date, ...]:
        raw_dates = getattr(snapshot, "selected_trading_dates", None)
        if not raw_dates or isinstance(raw_dates, (str, bytes)):
            return ()
        try:
            items = tuple(raw_dates)
        except TypeError:
            return ()
        normalized = []
        for item in items:
            parsed = SmartMoneyFlowView._coerce_snapshot_date(item)
            if parsed is not None:
                normalized.append(parsed)
        return tuple(normalized)

    @staticmethod
    def _normalized_warnings(snapshot) -> tuple[str, ...]:
        raw_warnings = getattr(snapshot, "warnings", None)
        if not raw_warnings:
            return ()
        if isinstance(raw_warnings, str):
            return (raw_warnings,)
        try:
            return tuple(str(item) for item in raw_warnings if item is not None)
        except TypeError:
            return (str(raw_warnings),)

    @staticmethod
    def _snapshot_quality(snapshot) -> str:
        raw_quality = getattr(snapshot, "quality", None)
        if raw_quality is None:
            return "unknown"
        text = str(raw_quality).strip()
        return text or "unknown"

    @staticmethod
    def _is_populated_legacy_snapshot(snapshot) -> bool:
        """判斷是否為缺交易日清單但含有效訊號的舊格式快照。"""
        if snapshot is None:
            return False
        if SmartMoneyFlowView._snapshot_quality(snapshot) in {"missing", "unavailable"}:
            return False
        if SmartMoneyFlowView._normalized_selected_dates(snapshot):
            return False
        top_signals = getattr(snapshot, "top_signals", None) or ()
        bottom_signals = getattr(snapshot, "bottom_signals", None) or ()
        return bool(top_signals or bottom_signals)

    @staticmethod
    def _is_unverified_legacy_zero_counts(snapshot) -> bool:
        """舊版有訊號快照未填覆蓋明細時，預設 0 計數不得誤判為實測母體。"""
        if not SmartMoneyFlowView._is_populated_legacy_snapshot(snapshot):
            return False
        if getattr(snapshot, "source_fingerprint", ""):
            return False
        return all(
            getattr(snapshot, name, None) in (None, 0)
            for name in (
                "source_event_row_count",
                "source_stock_count",
                "source_branch_count",
            )
        )

    @staticmethod
    def _dashboard_data_date(snapshot) -> str:
        if snapshot is None:
            return "無可用資料日"
        if SmartMoneyFlowView._snapshot_quality(snapshot) in {"missing", "unavailable"}:
            return "無可用資料日"
        selected_dates = SmartMoneyFlowView._normalized_selected_dates(snapshot)
        if selected_dates:
            return selected_dates[-1].isoformat()
        top_signals = getattr(snapshot, "top_signals", None) or ()
        bottom_signals = getattr(snapshot, "bottom_signals", None) or ()
        if not top_signals and not bottom_signals:
            return "無可用資料日"
        as_of_date = SmartMoneyFlowView._coerce_snapshot_date(
            getattr(snapshot, "as_of_date", None)
        )
        return as_of_date.isoformat() if as_of_date is not None else "無可用資料日"

    def _retained_dashboard_notice(self):
        snapshot = self._dashboard_snapshot
        if snapshot is None:
            return ""
        previous_query = self._dashboard_query_label(
            self._dashboard_period, self._dashboard_scope
        )
        data_date = self._dashboard_data_date(snapshot)
        return (
            f"畫面仍顯示前次成功結果「{previous_query}」"
            f"（資料日：{data_date}）"
        )

    @staticmethod
    def _source_count(snapshot, field: str) -> str:
        if not hasattr(snapshot, field):
            return "未知"
        count = getattr(snapshot, field, None)
        if count is None:
            return "未知"
        if SmartMoneyFlowView._is_unverified_legacy_zero_counts(snapshot):
            return "未知"
        return str(count)

    def _toggle_coverage(self, expanded: bool) -> None:
        self.coverage_details.setVisible(expanded)
        self.coverage_toggle.setText("收合資料範圍" if expanded else "查看資料範圍")

    def _set_dashboard_status(self, message: str, error: str = "", *, complete: bool = False) -> None:
        snapshot = self._dashboard_snapshot
        headline = message
        diagnostic = f"{message}：{error}" if error else message
        warnings: tuple[str, ...] = ()
        if snapshot is not None:
            brief, evidence = self._dashboard_coverage_summary(snapshot)
            if complete:
                query = self._dashboard_query_label(self._dashboard_period, self._dashboard_scope)
                headline = brief
                diagnostic = f"{diagnostic}｜{query}｜{evidence}"
            else:
                headline = f"{message}｜保留前次｜{brief}"
                diagnostic = (
                    f"{diagnostic}｜目前選擇「{self._current_dashboard_query_label()}」；"
                    f"{self._retained_dashboard_notice()}\n{evidence}"
                )
            warnings = self._normalized_warnings(snapshot)
            if warnings:
                diagnostic += "\n" + "\n".join(warnings)
        explanation = ""
        if snapshot is not None:
            dates = self._normalized_selected_dates(snapshot)
            quality_key = self._snapshot_quality(snapshot)
            if dates and quality_key not in {"missing", "unavailable"}:
                days = "、".join(day.isoformat() for day in dates)
            elif self._is_populated_legacy_snapshot(snapshot):
                days = f"未提供（資料日 {self._dashboard_data_date(snapshot)}）"
            else:
                days = "沒有可用交易日"
            explanation = (
                f"實際交易日　{days}\n"
                f"掃描來源　{self._source_count(snapshot, 'source_stock_count')} 檔股票、"
                f"{self._source_count(snapshot, 'source_branch_count')} 個分點、"
                f"{self._source_count(snapshot, 'source_event_row_count')} 筆紀錄。交易日齊全仍無法確認全市場覆蓋率。\n"
                "排名限制　張數未知代表無法折算，不能當成零。含未知張數的分點不列入個股買賣超前三名。\n"
            )
            if any(w.startswith("quantity_unavailable_excluded:") for w in warnings):
                explanation += "集中度　部分股票的計算分母已排除無法折算張數的紀錄，跨股票比較時請留意。\n"
            explanation += "\n原始查詢與來源警示\n"
        self.coverage_details.setPlainText(explanation + diagnostic)
        self.coverage_toggle.setEnabled(True)
        self.load_status_label.setText(headline)
        self.load_status_label.setToolTip(diagnostic)
        self.load_status_label.setAccessibleDescription(diagnostic)
        self._layout_status_summary()

    def _refresh_data(self):
        try:
            requested_as_of_date = self._requested_as_of_date or taiwan_market_today()
        except Exception as exc:
            # Do not start a request with the workstation's local date. Keep an
            # already-rendered snapshot intact, but make the failed refresh clear.
            self._cancel_request("dashboard")
            self.refresh_btn.setEnabled(True)
            self.period_combo.setEnabled(True)
            self.scope_combo.setEnabled(self.tab_widget.currentIndex() == 0)
            detail = str(exc).strip().splitlines()
            self._set_dashboard_status("主力資料日期無法取得", detail[0] if detail else type(exc).__name__)
            return

        query = BrokerFlowDashboardQuery(
            period=self._get_current_period_val(),
            scope=str(self.scope_combo.currentData()),
            requested_as_of_date=requested_as_of_date,
            limit_per_side=50,
        )
        self.refresh_btn.setEnabled(False)
        self.period_combo.setEnabled(False)
        self.scope_combo.setEnabled(False)
        self._set_dashboard_status(
            "主力資料更新中…" if self._dashboard_snapshot is not None else "主力資料載入中…"
        )
        if not self._scanner_has_result:
            self.scanner_empty_state.title_label.setText("正在掃描分點資料")
            self.scanner_empty_state.body_label.setText("完成後即可搜尋股票並查看分點明細。")
        self._start_request(
            "dashboard",
            lambda: self.flow_service.load_dashboard_snapshot(query),
            lambda snapshot, requested_scope=query.scope, cutoff=query.requested_as_of_date: self._apply_dashboard_snapshot(
                snapshot, scope=requested_scope, requested_as_of=cutoff
            ),
        )

    def _cancel_request(self, kind) -> None:
        self._request_ids[kind] += 1
        previous = self._workers.pop(kind, None)
        if previous is not None:
            self._retired_workers.append(previous)
            previous.cancel(cooperative=True, wait=False)

    def _start_request(self, kind, task, on_success):
        self._cancel_request(kind)
        request_id = self._request_ids[kind]
        worker = self._task_worker_factory(task)
        self._workers[kind] = worker
        worker.finished.connect(
            lambda result, k=kind, rid=request_id: self._finish_request(
                k, rid, lambda: on_success(result)
            )
        )
        worker.error.connect(
            lambda message, k=kind, rid=request_id: self._finish_request(
                k, rid, lambda: self._show_request_error(k, message)
            )
        )
        worker.cancelled.connect(
            lambda k=kind, rid=request_id: self._finish_request(k, rid, lambda: None)
        )
        worker.finished.connect(lambda _result, item=worker: self._release_worker(item))
        worker.error.connect(lambda _message, item=worker: self._release_worker(item))
        worker.cancelled.connect(lambda item=worker: self._release_worker(item))
        worker.start()

    def _release_worker(self, worker):
        if worker in self._retired_workers:
            self._retired_workers.remove(worker)

    def _finish_request(self, kind, request_id, callback):
        if request_id != self._request_ids[kind]:
            return
        self._workers.pop(kind, None)
        callback()
        if kind == "dashboard":
            self.refresh_btn.setEnabled(True)
            self.period_combo.setEnabled(True)
            self.scope_combo.setEnabled(self.tab_widget.currentIndex() == 0)

    def _show_request_error(self, kind, message):
        error_lines = str(message).strip().splitlines()
        error_summary = error_lines[0] if error_lines else "未知錯誤"
        if kind == "dashboard":
            action = "更新" if self._dashboard_snapshot is not None else "載入"
            self._set_dashboard_status(f"主力資料{action}失敗", error_summary)
            if not self._scanner_has_result:
                self.scanner_empty_state.title_label.setText("分點資料暫時無法載入")
                self.scanner_empty_state.body_label.setText("可按「開始掃描」重試。")
            return
        if kind == "branch":
            self._branch_selection_key = None
            context = self._branch_request_context
            if context is None:
                prefix = "分點追蹤"
            else:
                branch_name, period, as_of_date = context
                prefix = (
                    f"{branch_name}｜{self._period_display_label(period)}｜"
                    f"資料日 {as_of_date.isoformat()}｜分點追蹤"
                )
            self.branch_status_label.setText(f"{prefix}載入失敗：{error_summary}")
            self.branch_status_label.setToolTip(str(message).strip())
            return
        if kind == "detail":
            self._clear_stock_detail()
            self.detail_label.setText("分點買賣明細")
            stock_code = self._requested_stock_code or "目前選取股票"
            as_of_date = (
                self._dashboard_as_of_date.isoformat()
                if self._dashboard_as_of_date is not None
                else "日期未知"
            )
            self.detail_status_label.setText(
                f"{stock_code}｜資料日 {as_of_date}｜分點明細載入失敗，請重新選取或刷新"
            )
            self.detail_status_label.setToolTip(str(message).strip())
            return
        self._set_dashboard_status("載入失敗", error_summary)

    def _apply_dashboard_snapshot(self, snapshot, *, scope=None, requested_as_of=None):
        as_of_date = self._coerce_snapshot_date(getattr(snapshot, "as_of_date", None))
        if requested_as_of is not None and as_of_date is not None and as_of_date > requested_as_of:
            self._show_request_error("dashboard", "分點資料日超過選定日期，已拒絕套用。")
            return
        self._dashboard_snapshot = snapshot
        self._dashboard_requested_as_of = requested_as_of
        current_scope = self.scope_combo.currentData() if scope is None else scope
        self._dashboard_scope = str(current_scope) if current_scope is not None else None
        self._dashboard_period = str(
            getattr(snapshot, "period", None) or self._get_current_period_val()
        )
        self._dashboard_as_of_date = as_of_date
        top_signals = tuple(getattr(snapshot, "top_signals", ()) or ())
        bottom_signals = tuple(getattr(snapshot, "bottom_signals", ()) or ())
        self._all_scanner_signals = list((*top_signals, *bottom_signals))
        summary = getattr(snapshot, "summary", None) or SmartMoneySummaryDTO()
        self.summary_strip.update_summary(summary)
        semantics_by_code = getattr(snapshot, "semantics_by_code", None) or {}
        self._apply_scanner_signals(
            self._all_scanner_signals,
            semantics_by_code=semantics_by_code,
        )
        tracked_branches = tuple(getattr(snapshot, "tracked_branches", ()) or ())
        current_branch = self.branch_combo.currentData()
        with QSignalBlocker(self.branch_combo):
            self.branch_combo.clear()
            selected_index = 0
            for index, branch in enumerate(tracked_branches):
                if isinstance(branch, dict):
                    system_key = branch.get("system_key", "")
                    display_name = branch.get("display_name", str(system_key))
                else:
                    system_key, display_name = branch
                self.branch_combo.addItem(display_name, system_key)
                if system_key == current_branch:
                    selected_index = index
            if tracked_branches:
                self.branch_combo.setCurrentIndex(selected_index)
        self._data_loaded = True
        self._set_dashboard_status("主力資料完成", complete=True)
        self._reset_branch_tracker()
        self._on_branch_changed()

        if self._requested_stock_code:
            self.select_stock(self._requested_stock_code)

    @staticmethod
    def _dashboard_coverage_summary(snapshot) -> tuple[str, str]:
        expected_dates = {"day": 1, "week": 5, "month": 20}.get(
            str(getattr(snapshot, "period", "") or "")
        )
        selected_dates = SmartMoneyFlowView._normalized_selected_dates(snapshot)
        expected_label = str(expected_dates) if expected_dates is not None else "未知"
        quality_key = SmartMoneyFlowView._snapshot_quality(snapshot)
        data_date = SmartMoneyFlowView._dashboard_data_date(snapshot)
        if quality_key in {"missing", "unavailable"}:
            covered_label = "0"
        elif SmartMoneyFlowView._is_populated_legacy_snapshot(snapshot):
            covered_label = "未提供"
        else:
            covered_label = str(len(selected_dates))
        coverage = f"資料日 {data_date}｜交易日涵蓋 {covered_label}/{expected_label}"
        quality = {
            "degraded": "來源有警示", "observed": "已有觀測資料",
            "missing": "缺少資料", "unavailable": "來源不可用",
        }.get(quality_key, "來源品質未知")
        brief = f"{coverage}｜{quality}｜全市場覆蓋率未知"
        if selected_dates and quality_key not in {"missing", "unavailable"}:
            coverage += (
                f"（{selected_dates[0].isoformat()} 至 "
                f"{selected_dates[-1].isoformat()}）"
            )
        count = SmartMoneyFlowView._source_count
        evidence = (
            f"{coverage}｜來源列 {count(snapshot, 'source_event_row_count')}"
            f"／證券 {count(snapshot, 'source_stock_count')}"
            f"／分點 {count(snapshot, 'source_branch_count')}；"
            f"市場完整證券與分點分母未知｜來源品質 {quality_key}"
        )
        return brief, evidence

    def _on_scanner_selection_changed(self):
        if self._dashboard_as_of_date is None:
            return
        selection = self.scanner_table.selectionModel().selectedRows()
        if not selection:
            return

        row = selection[0].row()
        signal = self.scanner_model.get_signal_at(row)
        if not signal:
            return
        self._requested_stock_code = signal.stock_code
        self.research_button.setEnabled(True)
        self._render_stock_summary(signal)
        self._load_stock_detail(signal.stock_code)

    def _render_stock_summary(self, signal) -> None:
        self.sub_card_title.setText(f"{signal.stock_name} ({signal.stock_code})")

        warning_html = ""
        if getattr(signal, 'has_estimated_lots', False):
            warning_html = f"<div style='color:{MIDNIGHT_ANALYST.warning}; font-weight:bold; margin-bottom:6px;'>注意：本訊號包含歷史金額與股價折算之估計張數資料</div>"

        stats_html = warning_html + (
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>主力分數：</span><b><font color='{MIDNIGHT_ANALYST.text_primary}'>{signal.smart_money_score:.1f}</font></b>"
            f" &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>籌碼集中度：</span><b><font color='{MIDNIGHT_ANALYST.text_primary}'>{signal.branch_concentration:.0%}</font></b>"
        )
        if signal.explainable_reasons:
            reasons = [escape(str(reason)) for reason in signal.explainable_reasons]
            heading = f"<b><span style='color:{MIDNIGHT_ANALYST.accent_hover};'>訊號原因</span></b>"
            if self._smart_money_narrow:
                stats_html += f"<br/>{heading}　" + " · ".join(reasons)
            else:
                stats_html += f"<br/><br/>{heading}<br/>" + "<br/>".join(f"• {reason}" for reason in reasons)
        self.sub_card_stats.setText(stats_html)

    def _load_stock_detail(self, stock_code: str) -> None:
        as_of_date = self._dashboard_as_of_date
        if as_of_date is None:
            return
        period = self._dashboard_period or self._get_current_period_val()
        self._clear_stock_detail()
        self.detail_label.setText("分點買賣明細｜載入中…")
        self.detail_label.show()
        self.detail_status_label.setText(
            f"{stock_code}｜資料日 {as_of_date.isoformat()}｜分點明細載入中…"
        )
        self.detail_status_label.setToolTip("")
        self.detail_status_label.show()
        self._start_request(
            "detail",
            self._stock_detail_task(stock_code, period, as_of_date, self._dashboard_snapshot),
            self._apply_stock_detail,
        )

    def _stock_detail_task(self, stock_code, period, as_of_date, dashboard_snapshot):
        loader = self.flow_service.load_stock_branch_detail
        if dashboard_snapshot is not None:
            try:
                inspect.signature(loader).bind(
                    stock_code,
                    period,
                    as_of_date,
                    dashboard_snapshot=dashboard_snapshot,
                )
            except (TypeError, ValueError):
                pass
            else:
                return lambda: loader(
                    stock_code,
                    period,
                    as_of_date,
                    dashboard_snapshot=dashboard_snapshot,
                )
        return lambda: loader(stock_code, period, as_of_date)

    def _apply_stock_detail(self, snapshot):
        self.detail_label.setText("分點買賣明細")
        details = tuple(getattr(snapshot, "rows", ()) or ())
        self._detail_model.set_rows(details)
        self.detail_table.setVisible(bool(details))
        self._fit_detail_table_columns()
        stock_code = str(getattr(snapshot, "stock_code", None) or self._requested_stock_code or "")
        as_of_date = (
            self._coerce_snapshot_date(getattr(snapshot, "as_of_date", None))
            or self._dashboard_as_of_date
        )
        as_of_label = as_of_date.isoformat() if as_of_date is not None else "無可用資料日"
        period = getattr(snapshot, "period", None) or self._dashboard_period or self._get_current_period_val()
        quality = self._snapshot_quality(snapshot)
        warnings = self._normalized_warnings(snapshot)
        status_prefix = (
            f"{stock_code}｜資料日 {as_of_label}｜品質 {quality}"
        )
        self.detail_status_label.setToolTip("\n".join(warnings))
        usable = [
            row for row in details
            if getattr(row, "lots_available", True)
            and not getattr(row, "unavailable_event_count", 0)
        ]
        buyers = sorted((row for row in usable if getattr(row, "total_net_qty", 0) > 0),
                        key=lambda row: getattr(row, "total_net_qty", 0), reverse=True)[:3]
        sellers = sorted((row for row in usable if getattr(row, "total_net_qty", 0) < 0),
                         key=lambda row: getattr(row, "total_net_qty", 0))[:3]

        def describe(rows):
            return "、".join(
                f"{getattr(row, 'branch_display_name', '')} {getattr(row, 'total_net_qty', 0):+,} 張"
                + ("（含估算）" if getattr(row, "has_estimated_lots", False) else "")
                for row in rows
            ) or "無可比較資料"

        self.branch_leaders_text.setText(
            f"資料日 {as_of_label}｜{self._period_display_label(period)}\n"
            f"買超前 3　{describe(buyers)}\n賣超前 3　{describe(sellers)}\n"
            f"本次 {len(details)} 個分點中，{len(usable)} 個可比較，"
            f"{len(details) - len(usable)} 個張數不完整未納入。排名僅限本次明細。"
        )
        if details:
            self.detail_status_label.setText(f"{status_prefix}｜{len(details)} 個分點")
            if self._smart_money_narrow:
                self._detail_reveal_timer.start(0)
        elif quality in {"missing", "unavailable"}:
            self.detail_status_label.setText(
                f"{status_prefix}｜來源資料不可用，無法確認是否有分點交易"
            )
        elif quality == "degraded":
            self.detail_status_label.setText(
                f"{status_prefix}｜沒有可呈現的分點資料；請檢查來源警示"
            )
        else:
            self.detail_status_label.setText(f"{status_prefix}｜本次沒有可呈現的分點資料")

    def _clear_stock_detail(self):
        self._detail_reveal_timer.stop()
        self._detail_scroll_pending = False
        if self.splitter.minimumHeight():
            self.splitter.setMinimumHeight(0)
        self._detail_model.set_rows(())
        self.detail_table.hide()
        self.branch_leaders_text.setText("選取股票後顯示本次明細中買賣超最大的分點。")
        self.branch_timeline.clear()
        self.branch_timeline_caption.setText("選取分點後顯示最近 5 筆有值交易日；缺日不視為零。")
        self.branch_timeline_caption.setToolTip("")

    def _on_branch_detail_selected(self, current: QModelIndex, _previous: QModelIndex) -> None:
        row = self._detail_model.get_row(current)
        if row is None:
            self.branch_timeline.clear()
            self.branch_timeline_caption.setText("選取分點後顯示最近 5 筆有值交易日；缺日不視為零。")
            self.branch_timeline_caption.setToolTip("")
            return
        self.branch_timeline.set_branch(row)
        self.branch_timeline_caption.setText("最近 5 筆有值交易日；缺日不視為零。完整數值請查看圖表提示。")
        self.branch_timeline_caption.setToolTip(self.branch_timeline.accessibleDescription())

    def _toggle_branch_timeline(self, expanded: bool) -> None:
        self.branch_timeline_label.setText(
            "收合分點近期每日淨買賣超" if expanded else "展開分點近期每日淨買賣超"
        )
        self.branch_timeline.setVisible(expanded)
        self.branch_timeline_caption.setVisible(expanded)
        if self._smart_money_narrow and self._detail_model.rowCount():
            self._detail_reveal_timer.start(0)

    def _fit_detail_table_columns(self):
        if self.detail_table.isHidden():
            return
        viewport_width = max(0, self.detail_table.viewport().width() - 2)
        metrics = self.detail_table.fontMetrics()
        base_widths = (96, 76, 76, 128)
        widths = [
            max(base, metrics.horizontalAdvance(header) + 22)
            for base, header in zip(base_widths, self._detail_model.HEADERS)
        ]
        extra = max(0, viewport_width - sum(widths))
        widths[0] += extra * 2 // 3
        widths[3] += extra - extra * 2 // 3
        changed = False
        for column, width in enumerate(widths):
            if self.detail_table.columnWidth(column) != width:
                self.detail_table.setColumnWidth(column, width)
                changed = True
        if changed:
            self.detail_table.updateGeometries()

    def _set_branch_model(self, rows) -> None:
        previous = self.branch_table.model()
        model = BranchTrackerTableModel(list(rows), self.branch_table)
        self.branch_table.setModel(model)
        if previous is not None:
            previous.deleteLater()
        self.branch_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.branch_table.setVisible(bool(rows))
        self._fit_branch_table_columns()

    def _reset_branch_tracker(self) -> None:
        self._cancel_request("branch")
        self._branch_selection_key = None
        self._branch_request_context = None
        self._set_branch_model(())
        self.branch_status_label.setToolTip("")
        self.branch_status_label.setText(
            "選取分點後可查看其買賣超股票。"
            if self.branch_combo.count() else "此快照未提供可追蹤分點。"
        )

    def _on_branch_changed(self):
        branch_key = self.branch_combo.currentData()
        if (
            self.tab_widget.currentIndex() != 1
            or not branch_key
            or self._dashboard_as_of_date is None
            or branch_key == self._branch_selection_key
        ):
            return

        period = self._dashboard_period or self._get_current_period_val()
        as_of_date = self._dashboard_as_of_date
        branch_name = self.branch_combo.currentText()
        self._branch_selection_key = branch_key
        self._branch_request_context = (branch_name, period, as_of_date)
        self._set_branch_model(())
        self.branch_status_label.setToolTip("")
        self.branch_status_label.setText(
            f"{branch_name}｜{self._period_display_label(period)}｜"
            f"資料日 {as_of_date.isoformat()}｜分點追蹤載入中…"
        )
        self._start_request(
            "branch",
            lambda: self.flow_service.load_branch_tracker(branch_key, period, as_of_date),
            self._apply_branch_tracker,
        )

    def _apply_branch_tracker(self, snapshot):
        branch_flows = tuple(getattr(snapshot, "rows", ()) or ())
        self._set_branch_model(branch_flows)
        warnings = self._normalized_warnings(snapshot)
        period = getattr(snapshot, "period", None) or self._dashboard_period or self._get_current_period_val()
        as_of_date = (
            self._coerce_snapshot_date(getattr(snapshot, "as_of_date", None))
            or self._dashboard_as_of_date
        )
        as_of_label = as_of_date.isoformat() if as_of_date is not None else "無可用資料日"
        quality = self._snapshot_quality(snapshot)
        branch_label = self.branch_combo.currentText() or str(
            getattr(snapshot, "branch_system_key", "") or ""
        )
        self.branch_status_label.setToolTip("\n".join(warnings))
        self.branch_status_label.setText(
            f"{branch_label}｜{self._period_display_label(period)}｜"
            f"資料日 {as_of_label}｜{quality}｜"
            + (f"{len(branch_flows)} 檔" if branch_flows else "沒有可顯示的股票資料")
        )

    def _add_to_watchlist(self):
        if not self.watchlist_service:
            return

        selection = self.scanner_table.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "提示", "請先選擇要加入觀察清單的股票")
            return

        stocks_to_add = []
        for index in selection:
            signal = self.scanner_model.get_signal_at(index.row())
            if signal:
                stocks_to_add.append({
                    'stock_code': signal.stock_code,
                    'stock_name': signal.stock_name
                })

        if stocks_to_add:
            try:
                added_count = self.watchlist_service.add_stocks(stocks_to_add, source='smart_money')
                if added_count > 0:
                    QMessageBox.information(self, "成功", f"已將 {added_count} 檔股票加入觀察清單")
                else:
                    QMessageBox.warning(self, "提示", "選中的股票已在觀察清單中")
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"加入觀察清單失敗：\n{str(e)}")

    def load_data_if_needed(self):
        if not self._data_loaded and "dashboard" not in self._workers:
            self._refresh_data()

    @staticmethod
    def _worker_is_running(worker) -> bool:
        """回報 worker 是否仍在執行；未知實作一律保守視為執行中。"""
        is_running = getattr(worker, "isRunning", None)
        if callable(is_running):
            return bool(is_running())
        # 測試替身或外部注入 worker 若不提供生命週期查詢，不能假設它已安全停止。
        return True

    def closeEvent(self, event):
        workers = (*tuple(self._workers.values()), *tuple(self._retired_workers))
        for worker in workers:
            if self._worker_is_running(worker):
                worker.cancel(cooperative=True, wait=False)
        if any(self._worker_is_running(worker) for worker in workers):
            event.ignore()
            return
        self._workers.clear()
        super().closeEvent(event)

    def select_stock(self, stock_code: str):
        """開啟指定個股；未入掃描榜仍可查分點，初次載入後重套選取。"""
        stock_code = str(stock_code).strip()
        if not stock_code:
            return
        self.tab_widget.setCurrentIndex(0)
        self._requested_stock_code = stock_code
        self.research_button.setEnabled(True)
        self.load_data_if_needed()
        if self._dashboard_as_of_date is None:
            return
        source_model = self._scanner_source_model
        if source_model is None:
            return

        row_idx = -1
        for r in range(source_model.rowCount()):
            sig = source_model.get_signal_at(r)
            if sig and sig.stock_code == stock_code:
                row_idx = r
                break

        if row_idx != -1:
            view_index = self._scanner_proxy_model.mapFromSource(
                source_model.index(row_idx, 0)
            )
            if not view_index.isValid():
                self.scanner_search_input.clear()
                view_index = self._scanner_proxy_model.mapFromSource(
                    source_model.index(row_idx, 0)
                )
            selection_model = self.scanner_table.selectionModel()
            if selection_model and view_index.isValid():
                with QSignalBlocker(selection_model):
                    selection_model.setCurrentIndex(
                        view_index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
                    )
                self.scanner_table.scrollTo(view_index)
                self._on_scanner_selection_changed()
        else:
            self.scanner_table.clearSelection()
            self.sub_card_title.setText(stock_code)
            self.sub_card_stats.setText("此股票在目前榜單範圍外，可查看分點明細。")
            self._load_stock_detail(stock_code)

    def _return_to_latest(self) -> None:
        self._requested_as_of_date = None
        self.latest_btn.hide()
        self._dashboard_as_of_date = None
        self._cancel_request("detail")
        self._cancel_request("branch")
        self._clear_stock_detail()
        self.detail_status_label.setText("正在讀取最新資料，請稍候。")
        self.detail_status_label.show()
        self._refresh_data()

    def set_return_available(self, available: bool, source: str = "") -> None:
        label = source if available and source else "來源"
        button = self.return_source_button
        button.setAccessibleName(f"返回{label}")
        button.setToolTip(f"核對原頁選取後返回{label}")
        button.setText("← 返回" + button.fontMetrics().elidedText(
            label, Qt.TextElideMode.ElideMiddle, 220
        ).replace("&", "&&"))
        self.return_source_button.setVisible(available)

    def open_stock_context(self, stock_code: str, as_of_date: date | str | None = None) -> bool:
        """從其他工作區開啟個股分點。日期為 date 或 ISO YYYY-MM-DD。"""
        code = str(stock_code or "").strip().upper()
        if not (4 <= len(code) <= 10 and code.isascii() and code.isalnum()):
            return False
        if isinstance(as_of_date, datetime):
            return False
        if isinstance(as_of_date, str):
            try:
                parsed = date.fromisoformat(as_of_date)
            except ValueError:
                return False
            if parsed.isoformat() != as_of_date:
                return False
            as_of_date = parsed
        if as_of_date is not None and not isinstance(as_of_date, date):
            return False
        self._requested_stock_code = code
        self._requested_as_of_date = as_of_date
        self.latest_btn.setVisible(as_of_date is not None)
        self.research_button.setEnabled(True)
        self.tab_widget.setCurrentIndex(0)
        self._cancel_request("detail")
        self._cancel_request("branch")
        self._dashboard_as_of_date = None
        self._clear_stock_detail()
        self._set_branch_model(())
        self._branch_selection_key = None
        self.scanner_table.clearSelection()
        self.sub_card_title.setText(code)
        self.sub_card_stats.setText("正在依選定日期讀取分點；資料可用日可能早於選定日期。")
        self.detail_label.setText("分點買賣明細｜載入中…")
        self.detail_label.show()
        self.detail_status_label.setText(f"{code}｜正在讀取選定日期的分點資料")
        self.detail_status_label.show()
        self._refresh_data()
        return True

    def _open_branch_stock(self, index: QModelIndex) -> None:
        model = self.branch_table.model()
        if not isinstance(model, BranchTrackerTableModel) or not index.isValid():
            return
        if not 0 <= index.row() < len(model.aggregations):
            return
        code = model.aggregations[index.row()].stock_code
        self.select_stock(code)

    def _request_stock_research(self) -> None:
        code = self._requested_stock_code
        if not code or self._dashboard_as_of_date is None:
            return
        self.stockResearchRequested.emit(ResearchStockContextDTO(
            stock_code=code,
            decision_date=self._dashboard_as_of_date.isoformat(),
            data_date=self._dashboard_as_of_date.isoformat(),
            source_kind="broker_flow_dashboard",
            source_label="券商分點研究截止日（非已保存決策；依來源品質判讀）",
            source_workspace="market_explore",
        ))
