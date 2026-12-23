"""主程式內的個股研究工作區，共用報告與決策結果讀取元件。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QSize, Signal, Qt, QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QBoxLayout, QButtonGroup, QComboBox, QFileDialog, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
    QStyle, QStyledItemDelegate, QTabWidget, QVBoxLayout, QWidget,
)

from app_module.decision_continuity_controller import DecisionContinuityController
from app_module.decision_outcome_journey import DecisionOutcomeJourneyService
from app_module.research_session import ResearchStockContextDTO
from app_module.pinned_stock_research_notes import PinnedStockResearchNoteService
from app_module.stock_research_report_notes import StockResearchReportNoteService
from app_module.stock_research_report_snapshot_codec import (
    StockResearchReportProjectionSnapshot,
    read_stock_research_report_projection_snapshot,
)
from app_module.stock_research_report_service import StockResearchReportReadService
from app_module.daily_market_technical_universe_price_comparison_v1 import (
    DailyMarketTechnicalUniversePriceSelectionV1,
)
from ui_qt.views.stock_research_report_view import StockResearchReportView
from ui_qt.theme.tokens import MIDNIGHT_ANALYST
from ui_qt.widgets.decision_outcome_journey_widget import DecisionOutcomeJourneyWidget
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.pinned_stock_research_notes_widget import PinnedStockResearchNotesWidget
from ui_qt.widgets.stock_research_report_notes_widget import StockResearchReportNotesWidget


class _StockRailDelegate(QStyledItemDelegate):
    """只繪製可見列，將股票名稱和資料日分開排版。"""

    def sizeHint(self, option, index):
        height = option.fontMetrics.height()
        return QSize(0, height * (2 if "\n" in index.data() else 1) + 20)

    def paint(self, painter, option, index):
        palette = MIDNIGHT_ANALYST
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.save()
        rect = option.rect.adjusted(0, 1, -1, -1)
        if selected or hover:
            painter.setBrush(QColor(palette.surface_3))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 6, 6)
        if selected:
            painter.fillRect(rect.adjusted(0, 6, 3 - rect.width(), -6), QColor(palette.accent))
        lines = index.data().split("\n")
        body = rect.adjusted(10, 7, -6, -7)
        height = body.height() // len(lines)
        for i, line in enumerate(lines):
            font = option.font
            font.setBold(selected and not i)
            painter.setFont(font)
            painter.setPen(QColor(palette.text_secondary if i else palette.text_primary))
            label = painter.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, body.width())
            painter.drawText(body.x(), body.y() + i * height, body.width(), height,
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
        painter.restore()


@dataclass(frozen=True)
class HistoricalResearchViewToken:
    """保留可精確返回的保存報告或價格原來源元件。"""

    saved_snapshot: StockResearchReportProjectionSnapshot | None = None
    price_selection: DailyMarketTechnicalUniversePriceSelectionV1 | None = None
    saved_report_view: QWidget | None = None
    price_page: QWidget | None = None
    price_view: QWidget | None = None
    price_context: ResearchStockContextDTO | None = None


class StockResearchWorkspace(QWidget):
    """切離頁面保留研究內容；僅主程式關閉時取消背景讀取。"""

    returnRequested = Signal()
    workspaceReturnRequested = Signal()
    personalH20SavedRecheckRequested = Signal()
    priceResearchReturnRequested = Signal(object)
    sourceContextShown = Signal(object)
    priceNoteSourceRequested = Signal(object)
    favoriteRequested = Signal(object)
    priceComparisonRequested = Signal(object)
    prepareBacktestRequested = Signal(object)
    latestResearchRequested = Signal(object)
    currentQuoteRequested = Signal(object)
    quickStockSelected = Signal(str)
    quickSearchRequested = Signal(str)

    def __init__(
        self,
        service: StockResearchReportReadService,
        *,
        journey_service: DecisionOutcomeJourneyService | None = None,
        continuity_controller: DecisionContinuityController | None = None,
        price_note_service: PinnedStockResearchNoteService | None = None,
        report_note_service: StockResearchReportNoteService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("stockResearchWorkspace")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.workspace_header = QWidget(self)
        self.workspace_header.setObjectName("stockResearchWorkspaceHeader")
        self.workspace_header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.workspace_header_layout = QBoxLayout(
            QBoxLayout.Direction.LeftToRight, self.workspace_header
        )
        self.workspace_header_layout.setContentsMargins(0, 0, 0, 0)
        self.workspace_header_layout.setSpacing(4)
        title_layout = QHBoxLayout()
        title_layout.setSpacing(4)
        self.workspace_return_button = QPushButton("返回原頁", self)
        self.workspace_return_button.setObjectName("stockResearchWorkspaceReturn")
        self.workspace_return_button.setAccessibleName("返回來源頁面與原選列")
        self.workspace_return_button.setStyleSheet("QPushButton { padding: 1px 6px; font-size: 8.5pt; }")
        self.workspace_return_button.clicked.connect(self.workspaceReturnRequested.emit)
        title_layout.addWidget(self.workspace_return_button)
        self.rail_toggle_button = QPushButton("◀ 收合清單", self)
        self.rail_toggle_button.setObjectName("stockResearchRailToggle")
        self.rail_toggle_button.setAccessibleName("展開或收合左側標的快切清單")
        self.rail_toggle_button.setCheckable(True)
        self.rail_toggle_button.setChecked(True)
        self.rail_toggle_button.setToolTip("收合左側標的清單，加大右側個股研究與圖表寬度")
        self.rail_toggle_button.setStyleSheet(
            f"QPushButton {{ padding: 1px 8px; font-size: 8.5pt; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.accent}; border-radius: 5px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {MIDNIGHT_ANALYST.surface_3}; }}"
            f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; font-weight: 600; }}"
            f"QPushButton:checked:hover {{ color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; }}"
        )
        self.rail_toggle_button.toggled.connect(self._on_rail_toggle)
        title_layout.addWidget(self.rail_toggle_button)
        self.workspace_title = QLabel("個股研究")
        title_layout.addWidget(self.workspace_title)
        self.context_identity_label = QLabel("尚未選取研究標的", self)
        self.context_identity_label.setObjectName("stockResearchContextIdentity")
        self.context_identity_label.setTextFormat(Qt.TextFormat.PlainText)
        self.context_identity_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;"
        )
        self.context_identity_label.setWordWrap(False)
        self.context_identity_label.setMinimumWidth(0)
        self.context_identity_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_layout.addWidget(self.context_identity_label, 1)
        self.general_lookup_button = QPushButton("改用一般個股查詢", self)
        self.general_lookup_button.setObjectName("stockResearchGeneralLookupButton")
        self.general_lookup_button.setToolTip("離開原選股來源，使用一般個股頁已配置的價庫；不會把兩份資料合併。")
        self.general_lookup_button.clicked.connect(self._open_general_lookup)
        self.general_lookup_button.hide()
        self.current_quote_button = QPushButton("查看目前盤口", self)
        self.current_quote_button.setObjectName("stockResearchCurrentQuoteButton")
        self.current_quote_button.setToolTip("另開目前的一般個股頁，並保留返回原研究的路徑。")
        self.current_quote_button.clicked.connect(self._open_current_quote)
        self.current_quote_button.hide()
        title_layout.addWidget(InfoButton("stock_research", self))

        self.product_action_row = QWidget(self)
        self.product_action_row.setObjectName("stockResearchWorkspaceActionRow")
        self.product_action_row.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.product_action_row.setStyleSheet(
            f"QPushButton {{ padding: 2px 7px; min-height: 20px; font-size: 8.5pt; color: {MIDNIGHT_ANALYST.text_secondary}; }}"
            f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.surface_3}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.accent}; font-weight: 600; }}"
        )
        product_action_layout = QBoxLayout(
            QBoxLayout.Direction.LeftToRight, self.product_action_row
        )
        product_action_layout.setContentsMargins(0, 0, 0, 0)
        product_action_layout.setSpacing(4)

        navigation_group = QWidget(self.product_action_row)
        navigation_group.setObjectName("stockResearchNavigationGroup")
        navigation_group.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        navigation_layout = QHBoxLayout(navigation_group)
        navigation_layout.setContentsMargins(0, 0, 0, 0)
        navigation_layout.setSpacing(3)
        self._navigation_prefix_label = QLabel("研究區段", navigation_group)
        self._navigation_prefix_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 600;")
        navigation_layout.addWidget(self._navigation_prefix_label)

        self.favorite_action = QPushButton("加入自選", self.product_action_row)
        self.favorite_action.setObjectName("stockResearchFavoriteAction")
        self.favorite_action.setAccessibleName("加入純自選")
        self.favorite_action.setToolTip("只以股票代號與名稱加入純自選，不保存原選股 Query。")
        self.favorite_action.clicked.connect(self._emit_favorite_request)
        self.price_comparison_action = QPushButton("加入比較", self.product_action_row)
        self.price_comparison_action.setObjectName("stockResearchPriceComparisonAction")
        self.price_comparison_action.setAccessibleName("加入來源內比較")
        self.price_comparison_action.setToolTip("只有母體價量原來源可加入同來源比較；其他來源請回來源頁建立比較。")
        self.price_comparison_action.clicked.connect(self._emit_price_comparison_request)
        self.prepare_backtest_action = QPushButton("準備回測", self.product_action_row)
        self.prepare_backtest_action.setObjectName("stockResearchPrepareBacktestAction")
        self.prepare_backtest_action.setAccessibleName("以目前一般個股報告準備回測")
        self.prepare_backtest_action.setToolTip("只為已載入的一般最新可用個股報告預填，不會執行回測。")
        self.prepare_backtest_action.clicked.connect(self._emit_prepare_backtest_request)
        self.export_markdown_action = QPushButton("匯出 Markdown", self.product_action_row)
        self.export_markdown_action.setObjectName("stockResearchExportMarkdownAction")
        self.export_markdown_action.setAccessibleName("匯出目前個股研究報告為 Markdown")
        self.export_markdown_action.setToolTip("將目前載入的個股研究報告（含來源、日期、快照身分與資料限制）匯出至本機 Markdown 檔。")
        self.export_markdown_action.clicked.connect(self._export_markdown_report)

        operations_group = QWidget(self.product_action_row)
        operations_group.setObjectName("stockResearchOperationsGroup")
        operations_group.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        operations_layout = QHBoxLayout(operations_group)
        operations_layout.setContentsMargins(0, 0, 0, 0)
        operations_layout.setSpacing(3)
        self._operations_prefix_label = QLabel("這檔操作", operations_group)
        self._operations_prefix_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 600;")
        operations_layout.addWidget(self._operations_prefix_label)
        self.general_lookup_button.setParent(operations_group)
        operations_layout.addWidget(self.general_lookup_button)
        self.current_quote_button.setParent(operations_group)
        operations_layout.addWidget(self.current_quote_button)
        self.favorite_action.setParent(operations_group)
        operations_layout.addWidget(self.favorite_action)
        self.price_comparison_action.setParent(operations_group)
        operations_layout.addWidget(self.price_comparison_action)
        self.prepare_backtest_action.setParent(operations_group)
        operations_layout.addWidget(self.prepare_backtest_action)
        self.export_markdown_action.setParent(operations_group)
        operations_layout.addWidget(self.export_markdown_action)
        for btn in (
            self.general_lookup_button,
            self.current_quote_button,
            self.favorite_action,
            self.price_comparison_action,
            self.prepare_backtest_action,
            self.export_markdown_action,
        ):
            btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            btn.setStyleSheet("QPushButton { padding: 2px 7px; min-height: 20px; font-size: 8.5pt; }")
        self.favorite_action.show()
        self.price_comparison_action.show()
        self.prepare_backtest_action.show()
        self.export_markdown_action.show()

        self._product_action_group = QButtonGroup(self)
        self._product_action_group.setExclusive(True)
        self.research_content_action = QPushButton("研究內容", navigation_group)
        self.research_content_action.setObjectName("stockResearchContentAction")
        self.research_content_action.setAccessibleName("切換到研究內容")
        self.save_judgment_action = QPushButton("保存判斷", navigation_group)
        self.save_judgment_action.setObjectName("stockResearchJudgmentAction")
        self.save_judgment_action.setAccessibleName("切換到保存判斷")
        self.outcome_tracking_action = QPushButton("成果追蹤", navigation_group)
        self.outcome_tracking_action.setObjectName("stockResearchOutcomeAction")
        self.outcome_tracking_action.setAccessibleName("切換到成果追蹤")
        for key, button in (
            ("content", self.research_content_action),
            ("judgment", self.save_judgment_action),
            ("outcomes", self.outcome_tracking_action),
        ):
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            button.clicked.connect(
                lambda _checked=False, action=key: self._activate_product_action(action)
            )
            self._product_action_group.addButton(button)
            navigation_layout.addWidget(button)
        self.prev_chapter_action = QPushButton("上一章", navigation_group)
        self.prev_chapter_action.setObjectName("stockResearchPrevChapterAction")
        self.prev_chapter_action.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.prev_chapter_action.clicked.connect(lambda: self._step_report_chapter(-1))
        self.next_chapter_action = QPushButton("下一章", navigation_group)
        self.next_chapter_action.setObjectName("stockResearchNextChapterAction")
        self.next_chapter_action.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.next_chapter_action.clicked.connect(lambda: self._step_report_chapter(1))
        navigation_layout.addWidget(self.prev_chapter_action)
        navigation_layout.addWidget(self.next_chapter_action)
        action_divider = QFrame(self.product_action_row)
        action_divider.setFrameShape(QFrame.Shape.VLine)
        action_divider.setFrameShadow(QFrame.Shadow.Plain)
        action_divider.setFixedWidth(1)
        action_divider.setStyleSheet(f"background: {MIDNIGHT_ANALYST.border_subtle}; margin: 2px 4px;")
        product_action_layout.addWidget(navigation_group, 0)
        product_action_layout.addWidget(action_divider, 0)
        product_action_layout.addWidget(operations_group, 0)
        self.workspace_header_layout.addLayout(title_layout, 1)
        self.workspace_header_layout.addWidget(self.product_action_row, 0)
        layout.addWidget(self.workspace_header)

        # 保留舊 quick_switch_bar 物件參考以相容呼叫端，視覺改由左側可收合標的 Rail 承接
        self.quick_switch_bar = QFrame(self)
        self.quick_switch_bar.setObjectName("stockResearchQuickSwitchBar")
        self.quick_switch_bar.hide()
        self._quick_switch_chips_host = QWidget(self.quick_switch_bar)
        self._quick_switch_chips_layout = QHBoxLayout(self._quick_switch_chips_host)
        self._quick_switch_chips_layout.setContentsMargins(0, 0, 0, 0)

        # 主體容器：左側可收合標的 Rail + 右側研究內容區
        self._rail_user_collapsed = False
        self._rail_active_group = "recent"
        self._rail_group_user_selected = False
        self._rail_recent_entries: list[tuple[str, str, str]] = []
        self._rail_watchlist_entries: list[tuple[str, str]] = []
        self._rail_active_stock_code = ""
        self._rail_common_entries: tuple[tuple[str, str], ...] = (
            ("2330", "台積電"),
            ("0050", "元大台灣50"),
            ("2317", "鴻海"),
            ("2454", "聯發科"),
            ("2881", "富邦金"),
            ("2382", "廣達"),
            ("2308", "台達電"),
            ("2603", "長榮"),
        )

        self.workspace_body = QWidget(self)
        self.workspace_body.setObjectName("stockResearchWorkspaceBody")
        body_layout = QHBoxLayout(self.workspace_body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(6)

        self.stock_rail_panel = QFrame(self.workspace_body)
        self.stock_rail_panel.setObjectName("stockResearchStockRail")
        self.stock_rail_panel.setAccessibleName("個股快速切換側欄")
        self.stock_rail_panel.setFixedWidth(200)
        self.stock_rail_panel.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.stock_rail_panel.setStyleSheet(
            f"QFrame#stockResearchStockRail {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
        )
        rail_layout = QVBoxLayout(self.stock_rail_panel)
        rail_layout.setContentsMargins(8, 8, 8, 8)
        rail_layout.setSpacing(6)

        rail_header_row = QHBoxLayout()
        rail_header_row.setContentsMargins(2, 0, 0, 2)
        rail_header_row.setSpacing(4)
        self._rail_title_label = QLabel("標的快切清單", self.stock_rail_panel)
        self._rail_title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9pt; font-weight: 700; border: none;"
        )
        self.rail_collapse_button = QPushButton("◀ 收合", self.stock_rail_panel)
        self.rail_collapse_button.setObjectName("stockResearchRailCollapseButton")
        self.rail_collapse_button.setAccessibleName("收合左側標的快切清單")
        self.rail_collapse_button.setToolTip("收合左側標的清單（可由上方「▶ 展開清單」再次開啟）")
        self.rail_collapse_button.setStyleSheet(
            f"QPushButton {{ padding: 1px 7px; font-size: 8pt; border-radius: 5px; "
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
            f"QPushButton:hover {{ color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; }}"
        )
        self.rail_collapse_button.clicked.connect(lambda: self.rail_toggle_button.setChecked(False))
        rail_header_row.addWidget(self._rail_title_label, 1)
        rail_header_row.addWidget(self.rail_collapse_button, 0)
        rail_layout.addLayout(rail_header_row)

        self.quick_switch_input = QLineEdit(self.stock_rail_panel)
        self.quick_switch_input.setObjectName("stockResearchQuickSwitchInput")
        self.quick_switch_input.setAccessibleName("輸入代號或名稱篩選並快速切換個股")
        self.quick_switch_input.setPlaceholderText("搜尋代號或名稱")
        self.quick_switch_input.setClearButtonEnabled(True)
        self.quick_switch_input.setStyleSheet(
            f"QLineEdit {{ padding: 4px 8px; font-size: 8.5pt; border-radius: 6px; "
            f"background: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"color: {MIDNIGHT_ANALYST.text_primary}; }}"
            f"QLineEdit:focus {{ border-color: {MIDNIGHT_ANALYST.accent}; }}"
        )
        self.quick_switch_input.installEventFilter(self)
        self.quick_switch_input.returnPressed.connect(self._on_quick_switch_submit)
        self.quick_switch_input.textChanged.connect(self._render_rail_list)
        rail_layout.addWidget(self.quick_switch_input)

        rail_tabs_row = QHBoxLayout()
        rail_tabs_row.setContentsMargins(0, 0, 0, 0)
        rail_tabs_row.setSpacing(4)
        self._rail_group_buttons = QButtonGroup(self.stock_rail_panel)
        self._rail_group_buttons.setExclusive(True)
        self._rail_tab_map: dict[str, QPushButton] = {}
        rail_tab_style = (
            f"QPushButton {{ padding: 3px 6px; font-size: 8.2pt; border-radius: 5px; "
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
            f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; "
            f"color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
        )
        for group_key, group_label in (("recent", "最近"), ("watchlist", "自選"), ("common", "常用")):
            tab_btn = QPushButton(group_label, self.stock_rail_panel)
            tab_btn.setObjectName(f"stockResearchRailTab_{group_key}")
            tab_btn.setCheckable(True)
            tab_btn.setStyleSheet(rail_tab_style)
            tab_btn.clicked.connect(lambda _checked=False, k=group_key: self._set_rail_group(k))
            self._rail_group_buttons.addButton(tab_btn)
            self._rail_tab_map[group_key] = tab_btn
            rail_tabs_row.addWidget(tab_btn, 1)
        self._rail_tab_map["recent"].setChecked(True)
        rail_layout.addLayout(rail_tabs_row)

        self.stock_rail_list = QListWidget(self.stock_rail_panel)
        self.stock_rail_list.setObjectName("stockResearchStockRailList")
        self.stock_rail_list.setAccessibleName("可點選切換之個股清單")
        self.stock_rail_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stock_rail_list.setStyleSheet("QListWidget { background: transparent; border: none; }")
        self.stock_rail_list.setItemDelegate(_StockRailDelegate(self.stock_rail_list))
        self.stock_rail_list.itemClicked.connect(self._on_rail_item_activated)
        self.stock_rail_list.itemActivated.connect(self._on_rail_item_activated)
        rail_layout.addWidget(self.stock_rail_list, 1)

        self._rail_footer_label = QLabel("↑ ↓ 選擇   Enter 開啟", self.stock_rail_panel)
        self._rail_footer_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 7.8pt; border: none;"
        )
        rail_layout.addWidget(self._rail_footer_label)

        body_layout.addWidget(self.stock_rail_panel, 0)
        self.content_stack = QStackedWidget(self.workspace_body)
        body_layout.addWidget(self.content_stack, 1)
        layout.addWidget(self.workspace_body, 1)
        self.content_stack.currentChanged.connect(self._sync_product_action_state)
        self.general_report_page = QWidget(self.content_stack)
        general_layout = QVBoxLayout(self.general_report_page)
        general_layout.setContentsMargins(0, 0, 0, 0)
        self.personal_h20_saved_group = QGroupBox("保存的個人 H20 研究預測", self)
        self.personal_h20_saved_group.setObjectName("stockResearchSavedH20Summary")
        self.personal_h20_saved_group.setAccessibleName("已保存個人 H20 預測摘要")
        saved_h20_layout = QVBoxLayout(self.personal_h20_saved_group)
        self.personal_h20_saved_summary = QLabel(
            "尚未選取已保存的個人 H20 來源。", self.personal_h20_saved_group
        )
        self.personal_h20_saved_summary.setObjectName("stockResearchSavedH20SummaryText")
        self.personal_h20_saved_summary.setAccessibleName("已保存個人 H20 預測與日期")
        self.personal_h20_saved_summary.setWordWrap(True)
        self.personal_h20_saved_summary.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        saved_h20_layout.addWidget(self.personal_h20_saved_summary)
        self.personal_h20_saved_recheck_button = QPushButton("重新核驗保存預測", self.personal_h20_saved_group)
        self.personal_h20_saved_recheck_button.setObjectName("stockResearchSavedH20Recheck")
        self.personal_h20_saved_recheck_button.setAccessibleName("重新核驗目前選取的保存 H20 預測")
        self.personal_h20_saved_recheck_button.setToolTip(
            "只重讀目前精確選取的保存來源與原 pins，不改讀最新預測。"
        )
        self.personal_h20_saved_recheck_button.clicked.connect(
            self.personalH20SavedRecheckRequested.emit
        )
        saved_h20_layout.addWidget(self.personal_h20_saved_recheck_button)
        self.personal_h20_saved_evidence = None
        self.personal_h20_saved_busy = False
        self.personal_h20_saved_retry_allowed = False
        self.personal_h20_saved_group.setVisible(False)
        general_layout.addWidget(self.personal_h20_saved_group)
        self.report_tabs = QTabWidget(self)
        self.report_tabs.setDocumentMode(True)
        self.report_view = StockResearchReportView(service, parent=self)
        self.report_view.latestResearchRequested.connect(self.latestResearchRequested.emit)
        self.report_view.activeContextChanged.connect(self._sync_general_lookup_action)
        self.report_view.returnRequested.connect(self.returnRequested.emit)
        self.report_tabs.addTab(self.report_view, "個股研究報告")
        self.report_notes_widget: StockResearchReportNotesWidget | None = None
        self.report_notes_page: QScrollArea | None = None
        self.saved_report_view: StockResearchReportView | None = None
        if report_note_service is not None:
            self.report_notes_widget = StockResearchReportNotesWidget(report_note_service, self)
            self.report_notes_page = QScrollArea(self)
            self.report_notes_page.setWidgetResizable(True)
            self.report_notes_page.setWidget(self.report_notes_widget)
            self.report_tabs.addTab(self.report_notes_page, "我的判斷")
            self.report_notes_widget.openSnapshotRequested.connect(self.show_saved_report_snapshot)
            self.report_view.activeContextChanged.connect(self._invalidate_report_snapshot)
            self.report_view.reportLoaded.connect(self._capture_report_snapshot)
            self.report_view.reportFailed.connect(self._invalidate_report_snapshot)
        self.report_tabs.currentChanged.connect(self._on_report_notes_tab_changed)
        self.report_view.activeContextChanged.connect(self._sync_product_action_state)
        self.report_view.activeStockChanged.connect(self.set_active_stock_code)
        self.report_view.reportLoaded.connect(self._sync_product_action_state)
        self.report_view.tabs.currentChanged.connect(self._sync_product_action_state)
        self.report_view.reportFailed.connect(self._sync_product_action_state)
        self.journey_view: DecisionOutcomeJourneyWidget | None = None
        if journey_service is not None:
            self.journey_view = DecisionOutcomeJourneyWidget(
                journey_service,
                continuity_controller=continuity_controller,
                parent=self,
            )
            self.report_view.activeContextChanged.connect(self.journey_view.set_context)
            self.report_tabs.addTab(self.journey_view, "決策 → 結果")
        general_layout.addWidget(self.report_tabs, 1)
        self.content_stack.addWidget(self.general_report_page)
        self.price_research_view = None
        self.price_research_page: QWidget | None = None
        self.price_source_header: QLabel | None = None
        self.price_section_selector: QComboBox | None = None
        self.price_research_context: ResearchStockContextDTO | None = None
        self.price_notes_widget: PinnedStockResearchNotesWidget | None = None
        self.price_notes_page: QScrollArea | None = None
        if price_note_service is not None:
            self.price_notes_widget = PinnedStockResearchNotesWidget(price_note_service, self)
            self.price_notes_widget.open_source_requested.connect(self.priceNoteSourceRequested.emit)
            self.price_notes_page = QScrollArea(self)
            self.price_notes_page.setWidgetResizable(True)
            self.price_notes_page.setWidget(self.price_notes_widget)
            self.price_notes_page.hide()
        self.set_quick_switch_entries((), ())
        self.enable_product_layout()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_product_action_state()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        width = event.size().width()
        if hasattr(self, "_navigation_prefix_label") and hasattr(self, "_operations_prefix_label"):
            show_prefixes = width >= 1560
            self._navigation_prefix_label.setVisible(show_prefixes)
            self._operations_prefix_label.setVisible(show_prefixes)
        header_direction = (
            QBoxLayout.Direction.LeftToRight
            if width >= 900
            else QBoxLayout.Direction.TopToBottom
        )
        if self.workspace_header_layout.direction() != header_direction:
            self.workspace_header_layout.setDirection(header_direction)
        if hasattr(self, "stock_rail_panel"):
            auto_hide = width < 960
            should_show = not auto_hide and not self._rail_user_collapsed
            self.stock_rail_panel.setVisible(should_show)
            self._sync_rail_toggle_visual(should_show)
        action_layout = self.product_action_row.layout()
        if isinstance(action_layout, QBoxLayout):
            action_direction = (
                QBoxLayout.Direction.LeftToRight
                if width >= 880
                else QBoxLayout.Direction.TopToBottom
            )
            if action_layout.direction() != action_direction:
                action_layout.setDirection(action_direction)

    def _invalidate_report_snapshot(self, _context: object = None) -> None:
        if getattr(self, "_product_content_report", self.report_view) is not self.report_view:
            return
        if self.report_notes_widget is not None:
            self.report_notes_widget.set_snapshot(None, stock_code=self.report_view.stock_search.text().strip())

    def _on_report_notes_tab_changed(self, _index: int) -> None:
        current = self.report_tabs.currentWidget()
        if isinstance(current, StockResearchReportView):
            self._product_content_report = current
            if getattr(self, "journey_view", None) is not None:
                self.journey_view.set_context(current.context)
        if (
            self.report_notes_widget is not None
            and self.report_tabs.currentWidget() is self.report_notes_page
        ):
            self.report_notes_widget.refresh_notes()
        self._sync_product_action_state()

    def enable_product_layout(self) -> None:
        """以工作區動作列與章節選擇器呈現既有研究頁面。"""

        self.report_tabs.tabBar().hide()
        self.report_view.enable_product_layout()
        if self.saved_report_view is not None:
            self.saved_report_view.enable_product_layout()
        if self.price_research_view is not None:
            self.price_research_view.detail_tabs.tabBar().hide()
        self.product_action_row.show()
        self._sync_product_action_state()

    def focus_section(self, key: str, *, detail_tab: str | None = None) -> bool:
        """提供主殼層可呼叫的研究章節定位入口。"""

        if self._is_price_research_active():
            candidate = self.price_research_view
            if candidate is None:
                return False
            if key in ("price", "main_chart", "price_chart"):
                candidate.detail_tabs.setCurrentIndex(0)
                return True
            if key in ("rules", "price_rules", "evidence"):
                candidate.detail_tabs.setCurrentIndex(1)
                return True
            if key in ("judgment", "notes") and self.price_notes_page is not None:
                index = candidate.detail_tabs.indexOf(self.price_notes_page)
                if index >= 0:
                    candidate.detail_tabs.setCurrentIndex(index)
                    return True
            return False
        report_target = self.report_tabs.currentWidget()
        if not isinstance(report_target, StockResearchReportView):
            report_target = getattr(self, "_product_content_report", self.report_view)
            if self.report_tabs.currentWidget() in (self.report_notes_page, self.journey_view):
                self.report_tabs.setCurrentWidget(report_target)
                self._sync_product_action_state()
        if detail_tab is not None:
            try:
                return report_target.focus_section(key, detail_tab=detail_tab)
            except TypeError:
                return report_target.focus_section(key)
        return report_target.focus_section(key)

    def _step_report_chapter(self, delta: int) -> None:
        if self._is_price_research_active():
            candidate = self.price_research_view
            if candidate is None or candidate.detail_tabs.count() <= 1:
                return
            next_idx = max(0, min(candidate.detail_tabs.count() - 1, candidate.detail_tabs.currentIndex() + delta))
            candidate.detail_tabs.setCurrentIndex(next_idx)
            self._sync_product_action_state()
            return
        report_target = getattr(self, "_product_content_report", self.report_view)
        if self.report_tabs.currentWidget() is not report_target:
            self.report_tabs.setCurrentWidget(report_target)
        tabs = getattr(report_target, "tabs", None)
        if tabs is not None and tabs.count() > 0:
            next_idx = max(0, min(tabs.count() - 1, tabs.currentIndex() + delta))
            tabs.setCurrentIndex(next_idx)
        self._sync_product_action_state()

    def _activate_product_action(self, action: str) -> None:
        if self._is_price_research_active():
            candidate = self.price_research_view
            if candidate is None:
                return
            if action == "content":
                candidate.detail_tabs.setCurrentIndex(0)
            elif action == "judgment" and self.price_notes_page is not None:
                index = candidate.detail_tabs.indexOf(self.price_notes_page)
                if index >= 0:
                    candidate.detail_tabs.setCurrentIndex(index)
        elif action == "content":
            self.report_tabs.setCurrentWidget(getattr(self, "_product_content_report", self.report_view))
        elif action == "judgment" and self.report_notes_page is not None:
            self.report_tabs.setCurrentWidget(self.report_notes_page)
        elif action == "outcomes" and self.journey_view is not None:
            self.report_tabs.setCurrentWidget(self.journey_view)
        self._sync_product_action_state()

    def _is_price_research_active(self) -> bool:
        price_page = getattr(self, "price_research_page", None)
        return (
            price_page is not None
            and self.content_stack.currentWidget() is price_page
        )

    def _active_detail_context(self) -> ResearchStockContextDTO | None:
        """回傳目前可見且股票代號一致的原始研究脈絡。"""
        if self._is_price_research_active():
            view = self.price_research_view
            context = self.price_research_context
            selection = getattr(view, "origin_selection", None)
            if (
                type(selection) is DailyMarketTechnicalUniversePriceSelectionV1
                and isinstance(context, ResearchStockContextDTO)
                and selection.stock_code == context.stock_code
            ):
                return context
            return None

        report_page = self._active_report_view()
        identity = report_page.loaded_report_identity() if report_page is not None else None
        if identity is None:
            return None
        code, context = identity
        return context if context is not None and context.stock_code == code else None

    def _active_report_view(self) -> StockResearchReportView | None:
        if self.content_stack.currentWidget() is not self.general_report_page:
            return None
        current = self.report_tabs.currentWidget()
        if isinstance(current, StockResearchReportView):
            return current
        report = getattr(self, "_product_content_report", self.report_view)
        return report if isinstance(report, StockResearchReportView) else None

    def capture_historical_view(self) -> HistoricalResearchViewToken | None:
        """記錄目前可見的固定報告或原價格詳情，以供 host 重核後返回。"""
        if self._is_price_research_active():
            view = self.price_research_view
            page = self.price_research_page
            context = self.price_research_context
            selection = getattr(view, "origin_selection", None)
            if (
                view is not None
                and page is not None
                and type(selection) is DailyMarketTechnicalUniversePriceSelectionV1
                and isinstance(context, ResearchStockContextDTO)
                and context.stock_code == selection.stock_code
                and self.content_stack.indexOf(page) >= 0
            ):
                return HistoricalResearchViewToken(
                    price_selection=selection,
                    price_page=page,
                    price_view=view,
                    price_context=context,
                )
            return None

        if (
            self.content_stack.currentWidget() is not self.general_report_page
            or self.saved_report_view is None
            or self.report_tabs.currentWidget() is not self.saved_report_view
        ):
            return None
        try:
            snapshot = self.saved_report_view.get_loaded_report_snapshot()
        except (AttributeError, ValueError):
            return None
        if type(snapshot) is not StockResearchReportProjectionSnapshot:
            return None
        return HistoricalResearchViewToken(
            saved_snapshot=snapshot,
            saved_report_view=self.saved_report_view,
        )

    def restore_historical_view(self, token: HistoricalResearchViewToken) -> bool:
        """只還原同一個仍保留的歷史元件；不把舊 context 當成新查詢。"""
        if type(token) is not HistoricalResearchViewToken:
            return False
        if token.saved_snapshot is not None:
            if type(token.saved_snapshot) is not StockResearchReportProjectionSnapshot:
                return False
            view = token.saved_report_view
            if view is None or view is not self.saved_report_view:
                return False
            current = getattr(view, "_saved_projection_snapshot", None)
            if (
                type(current) is not StockResearchReportProjectionSnapshot
                or current.canonical_json != token.saved_snapshot.canonical_json
                or current.identity_sha256 != token.saved_snapshot.identity_sha256
            ):
                return False
            try:
                verified = read_stock_research_report_projection_snapshot(
                    current.canonical_json,
                    expected_identity_sha256=current.identity_sha256,
                )
            except (TypeError, ValueError):
                return False
            if verified.canonical_json != token.saved_snapshot.canonical_json:
                return False
            self._show_general_report()
            self.report_tabs.setCurrentWidget(view)
            self._sync_product_action_state()
            return self.report_tabs.currentWidget() is view

        selection = token.price_selection
        page = token.price_page
        view = token.price_view
        context = token.price_context
        if (
            type(selection) is not DailyMarketTechnicalUniversePriceSelectionV1
            or page is None
            or view is None
            or not isinstance(context, ResearchStockContextDTO)
            or self.price_research_view is not view
            or self.price_research_page is not page
            or self.price_research_context != context
            or getattr(view, "origin_selection", None) is not selection
            or self.content_stack.indexOf(page) < 0
        ):
            return False
        self.content_stack.setCurrentWidget(page)
        self.workspace_title.setText("個股研究｜價格選股原來源")
        self.general_lookup_button.show()
        self._sync_general_lookup_action()
        self._sync_product_action_state()
        return self.content_stack.currentWidget() is page

    def _live_general_backtest_context(self) -> ResearchStockContextDTO | None:
        """只讓明選的一般最新報告進入單股回測預填。"""
        if (
            self._is_price_research_active()
            or self.content_stack.currentWidget() is not self.general_report_page
            or self.report_tabs.currentWidget() is not self.report_view
        ):
            return None
        identity = self.report_view.loaded_report_identity()
        if identity is None:
            return None
        code, context = identity
        if (
            context is None
            or context.source_kind != "explicit_latest_stock_research"
            or code != context.stock_code
        ):
            return None
        return context

    def _emit_favorite_request(self) -> None:
        context = self._active_detail_context()
        if context is not None:
            self.favoriteRequested.emit(context)

    def _emit_price_comparison_request(self) -> None:
        if not self._is_price_research_active():
            return
        view = self.price_research_view
        selection = getattr(view, "origin_selection", None)
        context = self.price_research_context
        if (
            type(selection) is DailyMarketTechnicalUniversePriceSelectionV1
            and isinstance(context, ResearchStockContextDTO)
            and selection.stock_code == context.stock_code
        ):
            self.priceComparisonRequested.emit(selection)

    def _emit_prepare_backtest_request(self) -> None:
        context = self._live_general_backtest_context()
        if context is not None:
            self.prepareBacktestRequested.emit(context)

    def _sync_product_action_state(self, _index: int = -1) -> None:
        if not hasattr(self, "research_content_action"):
            return
        price_active = self._is_price_research_active()
        report_current = self.report_tabs.currentWidget()
        price_view = getattr(self, "price_research_view", None)
        price_notes_page = getattr(self, "price_notes_page", None)
        report_notes_page = getattr(self, "report_notes_page", None)
        journey_view = getattr(self, "journey_view", None)
        if price_active:
            price_notes_active = bool(
                price_view is not None
                and price_notes_page is not None
                and price_view.detail_tabs.currentWidget() is price_notes_page
            )
            current_action = "judgment" if price_notes_active else "content"
        elif report_current is report_notes_page:
            current_action = "judgment"
        elif journey_view is not None and report_current is journey_view:
            current_action = "outcomes"
        else:
            current_action = "content"

        self.research_content_action.setChecked(current_action == "content")
        self.save_judgment_action.setChecked(current_action == "judgment")
        self.outcome_tracking_action.setChecked(current_action == "outcomes")
        has_notes = report_notes_page is not None or price_notes_page is not None
        self.save_judgment_action.setVisible(has_notes)
        self.save_judgment_action.setEnabled(
            price_notes_page is not None
            if price_active
            else report_notes_page is not None
        )
        self.outcome_tracking_action.setVisible(journey_view is not None)
        self.outcome_tracking_action.setEnabled(
            journey_view is not None and not price_active
        )
        active_context = self._active_detail_context()
        quote_context = self._current_quote_context()
        self.current_quote_button.setVisible(bool(
            quote_context is not None and (
                price_active or report_current is self.saved_report_view
                or quote_context.source_kind not in {"explicit_latest_stock_research", "watchlist_current_stock_research"}
            )
        ))
        if hasattr(self, "context_identity_label"):
            report_widget = (
                price_view
                if price_active and price_view is not None
                else self._active_report_view()
            )
            loaded_report = getattr(report_widget, "_loaded_report", None)
            if active_context is not None:
                stock_text = active_context.stock_code
                resolver = getattr(report_widget, "_resolve_display_stock_name", None)
                resolved_name = (
                    resolver(loaded_report, active_context.stock_code)
                    if callable(resolver)
                    else ""
                )
                stock_name = active_context.stock_name or getattr(loaded_report, "stock_name", None) or resolved_name
                if stock_name:
                    stock_text += f" {stock_name}"
                source_kind = active_context.source_label or active_context.source_kind or "未知"
                decision_date = active_context.decision_date
                data_date = active_context.data_date
                if not data_date and loaded_report is not None:
                    price_points = getattr(loaded_report, "price_points", ()) or ()
                    if price_points:
                        data_date = getattr(price_points[-1], "data_date", None)
                date_str = str(data_date or "未知")
                if active_context.source_kind in {"explicit_latest_stock_research", "watchlist_current_stock_research"}:
                    self.context_identity_label.setText(
                        f"標的：{stock_text}｜一般個股研究（最新可用資料，非歷史快照）｜資料截至：{date_str}"
                    )
                else:
                    self.context_identity_label.setText(
                        f"標的：{stock_text}｜來源：{source_kind}｜決策日：{decision_date or '未知'}｜資料截至日：{date_str}"
                    )
            else:
                identity = report_widget.loaded_report_identity() if isinstance(report_widget, StockResearchReportView) else None
                loaded_code = identity[0] if identity is not None else ""
                if loaded_code:
                    loaded_name = str(getattr(loaded_report, "stock_name", "") or "").strip()
                    stock_text = f"{loaded_code} {loaded_name}".strip()
                    as_of_str = str(getattr(loaded_report, "as_of", "") or "未知")
                    self.context_identity_label.setText(
                        f"標的：{stock_text}｜一般個股研究（最新可用資料，非歷史快照）｜資料截至：{as_of_str}"
                    )
                else:
                    self.context_identity_label.setText("尚未選取研究標的")
        if hasattr(self, "_navigation_prefix_label") and hasattr(self, "_operations_prefix_label"):
            show_prefixes = self.width() >= 1560
            self._navigation_prefix_label.setVisible(show_prefixes)
            self._operations_prefix_label.setVisible(show_prefixes)
        if hasattr(self, "prev_chapter_action") and hasattr(self, "next_chapter_action"):
            if price_active and price_view is not None:
                tabs_count = price_view.detail_tabs.count()
                tabs_index = price_view.detail_tabs.currentIndex()
            else:
                report_target = getattr(self, "_product_content_report", self.report_view)
                tabs_obj = getattr(report_target, "tabs", None)
                tabs_count = tabs_obj.count() if tabs_obj is not None else 0
                tabs_index = tabs_obj.currentIndex() if tabs_obj is not None else -1
            self.prev_chapter_action.setEnabled(tabs_count > 1 and tabs_index > 0)
            self.next_chapter_action.setEnabled(tabs_count > 1 and 0 <= tabs_index < tabs_count - 1)
        self.favorite_action.setEnabled(active_context is not None)
        self.price_comparison_action.setEnabled(
            price_active
            and active_context is not None
            and type(getattr(price_view, "origin_selection", None))
            is DailyMarketTechnicalUniversePriceSelectionV1
        )
        backtest_context = self._live_general_backtest_context()
        self.prepare_backtest_action.setEnabled(backtest_context is not None)
        if hasattr(self, "export_markdown_action"):
            report_target = self._active_report_view()
            self.export_markdown_action.setEnabled(
                report_target is not None and report_target.loaded_report_identity() is not None
            )
        if price_active:
            self.price_comparison_action.setToolTip(
                "加入目前已核驗的母體價量原來源比較清單。"
                if self.price_comparison_action.isEnabled()
                else "原選取身份無法核驗；請回來源頁建立同源比較。"
            )
            self.prepare_backtest_action.setToolTip(
                "原來源已釘定；不能套用一般最新價庫。請先明選一般個股查詢。"
            )
        else:
            self.price_comparison_action.setToolTip(
                "此來源沒有同源比較資格；請回來源頁建立比較。"
            )
            displayed_context = active_context
            if displayed_context is not None and (
                displayed_context.source_kind != "explicit_latest_stock_research"
                or self.report_tabs.currentWidget() is self.saved_report_view
            ):
                self.prepare_backtest_action.setToolTip(
                    "此報告來自保存或釘定來源；不能套用一般最新價庫。"
                )
            else:
                self.prepare_backtest_action.setToolTip(
                    "準備回測僅適用於已載入的一般最新可用個股報告；不會執行回測。"
                )

    def _export_markdown_report(self) -> None:
        """將目前載入的個股研究報告匯出為使用者指定的本機 Markdown 檔。"""
        from pathlib import Path
        from app_module.stock_research_markdown_export import write_stock_research_report_markdown

        report_target = self._active_report_view()
        try:
            snapshot = report_target.get_loaded_report_snapshot() if report_target is not None else None
        except ValueError as exc:
            QMessageBox.warning(self, "匯出失敗", f"無法核對目前的報告：{exc}")
            return
        if snapshot is None:
            QMessageBox.information(self, "匯出 Markdown", "目前尚未載入可匯出的個股研究報告。")
            return
        code = snapshot.stock_code
        as_of = (snapshot.report.as_of or "latest").replace("/", "-")
        default_name = f"{code}_research_{as_of}.md"
        selected_path, _ = QFileDialog.getSaveFileName(
            self,
            "匯出個股研究報告（Markdown）",
            default_name,
            "Markdown 檔案 (*.md);;所有檔案 (*.*)",
        )
        if not selected_path:
            return
        try:
            write_stock_research_report_markdown(Path(selected_path), snapshot.report, context=snapshot.context)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "匯出失敗", f"無法寫入 Markdown 檔案：{exc}")
            return
        QMessageBox.information(self, "匯出完成", f"已將個股研究報告匯出至：\n{selected_path}")

    def _sync_price_section_selector(self, candidate: QWidget, index: int) -> None:
        if (
            candidate is not self.price_research_view
            or self.price_section_selector is None
            or index < 0
        ):
            return
        blocker = QSignalBlocker(self.price_section_selector)
        self.price_section_selector.setCurrentIndex(
            self.price_section_selector.findData(index, Qt.ItemDataRole.UserRole)
        )
        del blocker
        self._sync_product_action_state()

    def _select_price_section(self, index: int) -> None:
        candidate = self.price_research_view
        if candidate is None or self.price_section_selector is None:
            return
        tab_index = self.price_section_selector.itemData(
            index, Qt.ItemDataRole.UserRole
        )
        if isinstance(tab_index, int) and 0 <= tab_index < candidate.detail_tabs.count():
            candidate.detail_tabs.setCurrentIndex(tab_index)

    def _capture_report_snapshot(self, _report: object) -> None:
        if getattr(self, "_product_content_report", self.report_view) is not self.report_view:
            return
        notes = self.report_notes_widget
        if notes is None:
            return
        try:
            snapshot = self.report_view.get_loaded_report_snapshot()
        except ValueError as exc:
            self._invalidate_report_snapshot()
            notes.source_label.setText(f"本次報告無法保存：{exc}；仍可讀取已保存判斷。")
            return
        notes.set_snapshot(
            snapshot,
            stock_code=snapshot.stock_code if snapshot is not None else self.report_view.stock_search.text().strip(),
        )

    def show_saved_report_snapshot(self, snapshot: StockResearchReportProjectionSnapshot) -> None:
        """獨立只讀報告頁不接 Main 的即時資料 providers，也不替換一般報告。"""
        if self.saved_report_view is None:
            self.saved_report_view = StockResearchReportView(
                self.report_view.service, parent=self, saved_snapshot_only=True,
            )
            self.saved_report_view.returnRequested.connect(self._return_to_report_notes)
            self.saved_report_view.latestResearchRequested.connect(self.latestResearchRequested.emit)
            self.saved_report_view.tabs.currentChanged.connect(self._sync_product_action_state)
            self.report_tabs.addTab(self.saved_report_view, "保存時報告")
        self.saved_report_view.enable_product_layout()
        self.saved_report_view.show_saved_report_snapshot(snapshot)
        self._show_general_report()
        self.report_tabs.setCurrentWidget(self.saved_report_view)
        if self.report_notes_widget is not None:
            self.report_notes_widget.set_snapshot(snapshot, stock_code=snapshot.stock_code)

    def _return_to_report_notes(self) -> None:
        if self.report_notes_page is not None:
            self.report_tabs.setCurrentWidget(self.report_notes_page)
        self._sync_product_action_state()

    def show_price_research(self, stock: object, selection: object) -> None:
        """原 reader 發出的同源選取在正常工作區顯示，不轉一般報告 context。"""
        from ui_qt.views.daily_market_technical_price_stock_v1_view import DailyMarketTechnicalPriceStockV1View

        candidate = DailyMarketTechnicalPriceStockV1View(self)
        try:
            candidate.show_stock(stock, selection)
        except (TypeError, ValueError):
            candidate.deleteLater()
            raise
        candidate.returnRequested.connect(self.priceResearchReturnRequested.emit)
        candidate.latestResearchRequested.connect(
            lambda current=candidate: self._request_latest_research_from_price(current)
        )
        previous = self.price_research_view
        previous_page = self.price_research_page
        if self.price_notes_widget is not None and self.price_notes_page is not None:
            from app_module.daily_market_technical_universe_price_bookmark_v1 import (
                DailyMarketTechnicalUniversePriceBookmarkV1,
            )

            # 原 selection 已由同源頁交叉核對；後台保存仍會 fresh exact 重驗。
            bookmark = DailyMarketTechnicalUniversePriceBookmarkV1.create(
                selected=selection, scroll_position=0,
            )
            if previous is not None:
                tab_index = previous.detail_tabs.indexOf(self.price_notes_page)
                if tab_index >= 0:
                    previous.detail_tabs.removeTab(tab_index)
            candidate.detail_tabs.addTab(self.price_notes_page, "我的判斷")
            self.price_notes_widget.set_source(bookmark)

        price_page = QWidget(self.content_stack)
        price_layout = QVBoxLayout(price_page)
        price_layout.setContentsMargins(0, 0, 0, 0)
        self.price_source_header = QLabel(price_page)
        self.price_source_header.setObjectName("stockResearchPriceSourceHeader")
        self.price_source_header.setAccessibleName("價格研究來源與資料日期")
        self.price_source_header.setWordWrap(True)
        price_layout.addWidget(self.price_source_header)
        section_row = QHBoxLayout()
        section_row.addWidget(QLabel("研究情境", price_page))
        self.price_section_selector = QComboBox(price_page)
        self.price_section_selector.setObjectName("stockResearchPriceSectionSelector")
        self.price_section_selector.setAccessibleName("價格研究章節選擇")
        for index in range(candidate.detail_tabs.count()):
            self.price_section_selector.addItem(
                candidate.detail_tabs.tabText(index), index
            )
        self.price_section_selector.currentIndexChanged.connect(
            self._select_price_section
        )
        section_row.addWidget(self.price_section_selector, 1)
        price_layout.addLayout(section_row)
        candidate.detail_tabs.tabBar().hide()
        price_layout.addWidget(candidate, 1)
        self.content_stack.addWidget(price_page)
        self.price_research_view = candidate
        self.price_research_page = price_page
        candidate.detail_tabs.currentChanged.connect(
            lambda index, current=candidate: self._sync_price_section_selector(
                current, index
            )
        )
        self.content_stack.setCurrentWidget(price_page)
        self.workspace_title.setText("個股研究｜價格選股原來源")
        self.general_lookup_button.show()
        self.clear_personal_h20_saved_summary()
        source = selection.query.source
        self.price_research_context = ResearchStockContextDTO(
            stock_code=stock.stock_code,
            decision_date=source.decision_date.isoformat(),
            data_date=selection.observation_date or "",
            result_id=selection.result_identity_sha256,
            identity_status="exact_saved_selection",
            source_snapshot_id=stock.snapshot.snapshot_identity_sha256,
            source_snapshot_hash=stock.snapshot.snapshot_identity_sha256,
            source_id=stock.snapshot.source_id,
            source_version=source.source_identity_sha256,
            source_kind="technical_price_saved_source",
            source_label="價格選股原來源（可得時間未知）",
            source_workspace="recommendation",
        )
        self.price_source_header.setText(
            f"{self.price_research_context.source_label}｜{stock.stock_code}｜"
            f"決策日 {self.price_research_context.decision_date or '未知'}｜"
            f"資料日 {self.price_research_context.data_date or '未知'}"
        )
        self.sourceContextShown.emit(self.price_research_context)
        if previous_page is not None:
            self.content_stack.removeWidget(previous_page)
            previous_page.deleteLater()
        self._sync_general_lookup_action()
        self._sync_product_action_state()

    def _request_latest_research_from_price(self, view: QWidget) -> None:
        """把原價格 context 交給 Main；由 Main 建立乾淨的目前資料 context。"""
        selection = getattr(view, "origin_selection", None)
        context = self.price_research_context
        if (
            not self._is_price_research_active()
            or view is not self.price_research_view
            or type(selection) is not DailyMarketTechnicalUniversePriceSelectionV1
            or not isinstance(context, ResearchStockContextDTO)
            or context.stock_code != selection.stock_code
        ):
            return
        self.latestResearchRequested.emit(context)

    def _show_general_report(self) -> None:
        self.content_stack.setCurrentWidget(self.general_report_page)
        self.workspace_title.setText("個股研究")
        self._sync_general_lookup_action()
        self._sync_product_action_state()

    def _sync_general_lookup_action(self, _context: object = None) -> None:
        context = self.report_view.context
        bound_source = bool(
            self._is_price_research_active()
            or context is not None and context.source_kind
            and context.source_kind != "explicit_latest_stock_research"
        )
        self.general_lookup_button.setVisible(bound_source)
        self.report_view.load_button.setText("重讀原來源報告" if bound_source else "載入個股報告")
        self.general_lookup_button.setToolTip(
            "使用目前輸入的代號另開一般價庫查詢；原保存來源不會獲得另一份行情或名稱資格。"
        )

    def _open_general_lookup(self) -> None:
        if self.is_busy():
            self.report_view._set_status("請等目前讀取或筆記保存完成，再另開一般個股查詢。", "warning")
            return
        context = self.price_research_context if self._is_price_research_active() else None
        code = context.stock_code if context is not None else self.report_view.stock_search.text().strip()
        if not code:
            self.report_view.stock_search.setFocus()
            return
        self._show_general_report()
        self.clear_personal_h20_saved_summary()
        self.report_tabs.setCurrentWidget(self.report_view)
        independent = ResearchStockContextDTO(
            stock_code=code,
            source_kind="explicit_latest_stock_research",
            source_label="使用者明選的一般個股查詢（獨立現況）",
            source_workspace="stock_research",
            ml_scope_mode="current_stock_research",
        )
        self.report_view.set_context(independent)
        self.sourceContextShown.emit(independent)

    def _open_current_quote(self) -> None:
        context = self._current_quote_context()
        if context is not None:
            self.currentQuoteRequested.emit(context)

    def _current_quote_context(self) -> ResearchStockContextDTO | None:
        context = self._active_detail_context()
        if context is not None:
            return context
        saved = self.saved_report_view
        if saved is None or self.report_tabs.currentWidget() is not saved:
            return None
        identity = saved.loaded_report_identity()
        if identity is None or not identity[0]:
            return None
        return ResearchStockContextDTO(stock_code=identity[0], source_kind="saved_stock_report")

    def clear_personal_h20_saved_summary(self) -> None:
        self.personal_h20_saved_evidence = None
        self.personal_h20_saved_busy = False
        self.personal_h20_saved_retry_allowed = False
        for name in ("sourceStockCode", "decisionDate", "sourceDate", "featureDate"):
            self.personal_h20_saved_summary.setProperty(name, "")
        self.personal_h20_saved_summary.setText("尚未選取已保存的個人 H20 來源。")
        self.personal_h20_saved_summary.setToolTip("")
        self.personal_h20_saved_recheck_button.setEnabled(False)
        self.personal_h20_saved_group.setVisible(False)

    def show_personal_h20_saved_loading(self, context: object, *, feature_date: str = "") -> None:
        stock_code = str(getattr(context, "stock_code", "") or "未知股票")
        decision_date = str(getattr(context, "decision_date", "") or "待來源核驗")
        source_date = str(getattr(context, "data_date", "") or "待來源核驗")
        feature_text = feature_date or "待來源核驗"
        self.personal_h20_saved_summary.setProperty("sourceStockCode", stock_code)
        self.personal_h20_saved_summary.setProperty("decisionDate", decision_date)
        self.personal_h20_saved_summary.setProperty("sourceDate", source_date)
        self.personal_h20_saved_summary.setProperty("featureDate", feature_date)
        self.personal_h20_saved_summary.setText(
            f"{stock_code}｜正在核驗原保存的 H20 預測…\n"
            f"預測日 {decision_date}｜來源日 {source_date}｜特徵截至 {feature_text}\n"
            "實際結果：尚無已核驗結果。"
        )
        self.personal_h20_saved_summary.setToolTip("正在重新核對已選取的 manifest、預測與來源 pins。")
        self.personal_h20_saved_retry_allowed = True
        self.personal_h20_saved_recheck_button.setEnabled(False)
        self.personal_h20_saved_group.setVisible(True)

    def set_personal_h20_saved_busy(self, busy: bool) -> None:
        self.personal_h20_saved_busy = bool(busy)
        self.personal_h20_saved_recheck_button.setEnabled(
            not self.personal_h20_saved_group.isHidden()
            and self.personal_h20_saved_retry_allowed
            and not self.personal_h20_saved_busy
        )

    def set_personal_h20_saved_evidence(
        self, evidence: object, *, context: object = None, retry_allowed: bool = True
    ) -> None:
        """呈現保存 H20 證據；技術識別碼只放在提示中。"""

        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductEvidence,
            personal_h20_product_text,
        )

        if not isinstance(evidence, PersonalH20ProductEvidence):
            self.clear_personal_h20_saved_summary()
            return
        self.personal_h20_saved_evidence = evidence
        stock_code = evidence.stock_code
        decision_date = str(
            evidence.decision_date or getattr(context, "decision_date", "") or "待來源核驗"
        )
        source_date = str(
            evidence.source_date or getattr(context, "data_date", "") or "待來源核驗"
        )
        feature_date = str(
            evidence.feature_date
            or self.personal_h20_saved_summary.property("featureDate")
            or "待來源核驗"
        )
        self.personal_h20_saved_summary.setProperty("sourceStockCode", stock_code)
        self.personal_h20_saved_summary.setProperty("decisionDate", decision_date)
        self.personal_h20_saved_summary.setProperty("sourceDate", source_date)
        self.personal_h20_saved_summary.setProperty(
            "featureDate", "" if feature_date == "待來源核驗" else feature_date
        )
        if evidence.status == "available" and evidence.gross_return_bp is not None:
            magnitude = abs(evidence.gross_return_bp)
            sign = "-" if evidence.gross_return_bp < 0 else "+"
            percent = f"{sign}{magnitude // 100}.{magnitude % 100:02d}%"
            text = (
                f"{stock_code}｜保存的個人 H20 研究預測（未扣成本）：{percent}\n"
                f"預測日 {decision_date}｜來源日 {source_date}｜特徵截至 {feature_date}\n"
                "實際結果：目前尚無已核驗結果；預測不等於實際報酬。"
            )
        elif evidence.status == "pending":
            text = (
                f"{stock_code}｜保存的 H20 預測目前尚無可讀證據。\n"
                f"預測日 {decision_date}｜來源日 {source_date}｜特徵截至 {feature_date}\n"
                "實際結果：尚無已核驗結果；未使用其他日期或來源。"
            )
        elif evidence.status == "disabled":
            text = f"{stock_code}｜保存的個人 H20 模型目前停用；未使用替代預測。"
        else:
            reason = str(evidence.reason or "")
            lowered = reason.casefold()
            if "selection_reference_pin_mismatch" in lowered:
                reason_text = "保存來源與目前選取不一致，未顯示預測"
            elif "activation" in lowered or "啟用" in reason:
                reason_text = "啟用設定無法核驗"
            elif any(token in lowered for token in ("identity", "candidate", "stock", "prediction")):
                reason_text = "選取的模型或預測身份不一致"
            elif any(token in lowered for token in ("manifest", "receipt", "capture", "pin", "hash", "reference")):
                reason_text = "保存來源或版本校驗未通過"
            elif "changed" in lowered or "變動" in reason:
                reason_text = "保存來源已變動，請重新讀取名單"
            elif any(token in lowered for token in ("missing", "not found", "no such file")):
                reason_text = "保存來源檔案缺漏"
            else:
                reason_text = "保存來源讀取失敗，請查看診斷提示"
            text = (
                f"{stock_code}｜{reason_text}。\n"
                f"預測日 {decision_date}｜來源日 {source_date}｜特徵截至 {feature_date}\n"
                "實際結果：尚無已核驗結果；未使用其他日期或來源。"
            )
        self.personal_h20_saved_summary.setText(text)
        self.personal_h20_saved_summary.setToolTip(personal_h20_product_text(evidence))
        self.personal_h20_saved_retry_allowed = retry_allowed
        self.personal_h20_saved_group.setVisible(True)
        self.set_personal_h20_saved_busy(self.personal_h20_saved_busy)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(320, 0)

    def set_context(
        self,
        context: ResearchStockContextDTO,
        *,
        stock_codes: Sequence[str] = (),
    ) -> None:
        self.report_view.set_stock_codes(stock_codes)
        self._show_general_report()
        self.report_tabs.setCurrentWidget(self.report_view)
        self.report_view.set_context(context)
        if getattr(context, "source_kind", None) == "broker_flow_dashboard":
            self.focus_section("flows", detail_tab="分點明細")

    def is_busy(self) -> bool:
        return self.personal_h20_saved_busy or self.report_view.is_busy() or bool(
            self.journey_view is not None and self.journey_view.is_busy()
        ) or bool(
            self.price_notes_widget is not None and self.price_notes_widget.is_busy()
        ) or bool(
            self.report_notes_widget is not None and self.report_notes_widget.is_busy()
        )

    def general_lookup_blocked(self) -> bool:
        """背景報告可由下一次查詢取消，讓保存中的原筆記完成後才切股。"""
        return any(
            notes is not None and notes.has_pending_write()
            for notes in (self.price_notes_widget, self.report_notes_widget)
        )

    def request_close(self) -> bool:
        """兩個讀取元件均須收到取消，不使用短路運算漏掉 Journey。"""

        report_ready = self.report_view.request_close()
        journey_ready = self.journey_view is None or self.journey_view.request_close()
        notes_ready = True
        price_notes = getattr(self, "price_notes_widget", None)
        if price_notes is not None:
            price_notes.shutdown()
            notes_ready = not price_notes.is_busy()
        if self.report_notes_widget is not None:
            self.report_notes_widget.shutdown()
            notes_ready = notes_ready and not self.report_notes_widget.is_busy()
        return report_ready and journey_ready and notes_ready

    def _sync_rail_toggle_visual(self, is_visible: bool) -> None:
        blocker = QSignalBlocker(self.rail_toggle_button)
        self.rail_toggle_button.setChecked(is_visible)
        del blocker
        if is_visible:
            self.rail_toggle_button.setText("◀ 收合清單")
            self.rail_toggle_button.setToolTip("收合左側標的清單，加大右側個股研究與圖表寬度")
        else:
            self.rail_toggle_button.setText("▶ 展開清單")
            self.rail_toggle_button.setToolTip("展開左側標的清單（最近／自選／常用快切）")

    def _on_rail_toggle(self, checked: bool) -> None:
        self._rail_user_collapsed = not checked
        self.stock_rail_panel.setVisible(checked)
        self._sync_rail_toggle_visual(checked)

    def _set_rail_group(self, group_key: str) -> None:
        if group_key not in self._rail_tab_map:
            return
        self._rail_group_user_selected = True
        self._rail_active_group = group_key
        with QSignalBlocker(self.quick_switch_input):
            self.quick_switch_input.clear()
        blocker = QSignalBlocker(self._rail_tab_map[group_key])
        self._rail_tab_map[group_key].setChecked(True)
        del blocker
        self._render_rail_list()

    def set_active_stock_code(self, stock_code: str) -> None:
        code = str(stock_code or "").strip()
        if code == self._rail_active_stock_code:
            return
        self._rail_active_stock_code = code
        self._sync_rail_selection()

    def _sync_rail_selection(self) -> None:
        if not hasattr(self, "stock_rail_list"):
            return
        blocker = QSignalBlocker(self.stock_rail_list)
        matched = False
        for idx in range(self.stock_rail_list.count()):
            item = self.stock_rail_list.item(idx)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == self._rail_active_stock_code:
                self.stock_rail_list.setCurrentRow(idx)
                matched = True
                break
        if not matched:
            self.stock_rail_list.setCurrentRow(-1)
        del blocker

    def eventFilter(self, watched, event) -> bool:
        if watched is getattr(self, "quick_switch_input", None) and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Escape and self.quick_switch_input.text():
                self.quick_switch_input.clear()
                return True
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                row = 0 if key == Qt.Key.Key_Down else self.stock_rail_list.count() - 1
                item = self.stock_rail_list.item(row)
                if item is not None and item.data(Qt.ItemDataRole.UserRole):
                    self.stock_rail_list.setFocus()
                    self.stock_rail_list.setCurrentRow(row)
                return True
        return super().eventFilter(watched, event)

    def _render_rail_list(self) -> None:
        if not hasattr(self, "stock_rail_list"):
            return
        query = self.quick_switch_input.text().strip().casefold()
        entries: list[tuple[str, str, str]] = []
        if query:
            seen: set[str] = set()
            for code, name, meta in self._rail_recent_entries:
                if code not in seen:
                    seen.add(code)
                    entries.append((code, name, meta or "最近"))
            for code, name in self._rail_watchlist_entries:
                if code not in seen:
                    seen.add(code)
                    entries.append((code, name, "自選"))
            for code, name in self._rail_common_entries:
                if code not in seen:
                    seen.add(code)
                    entries.append((code, name, "常用"))
            entries = [
                item for item in entries
                if query in item[0].casefold() or query in item[1].casefold()
            ]
        elif self._rail_active_group == "recent":
            entries = list(self._rail_recent_entries)
        elif self._rail_active_group == "watchlist":
            entries = [(code, name, "自選") for code, name in self._rail_watchlist_entries]
        else:
            entries = [(code, name, "常用") for code, name in self._rail_common_entries]

        self._rail_footer_label.setText(f"{len(entries)} 檔   ·   ↑ ↓ 選擇   Enter 開啟")
        if entries == getattr(self, "_displayed_rail_entries", None) and entries:
            self._sync_rail_selection()
            return
        self._displayed_rail_entries = entries
        blocker = QSignalBlocker(self.stock_rail_list)
        self.stock_rail_list.clear()
        if not entries:
            empty_msg = (
                "無符合標的\nEnter 全域查找"
                if query
                else ("尚無最近查詢紀錄" if self._rail_active_group == "recent" else "尚未加入自選標的")
            )
            empty_item = QListWidgetItem(empty_msg)
            empty_item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.stock_rail_list.addItem(empty_item)
        else:
            for code, name, meta in entries:
                title = f"{code} {name}".strip() if name and name != code else code
                display = f"{title}\n資料日  {meta}" if meta and meta not in ("最近", "自選", "常用") else title
                if query and meta in ("最近", "自選", "常用"):
                    display = f"{title}  ·  {meta}"
                item = QListWidgetItem(display)
                item.setData(Qt.ItemDataRole.UserRole, code)
                item.setToolTip(display)
                self.stock_rail_list.addItem(item)
        del blocker
        self._sync_rail_selection()

    def _on_rail_item_activated(self, item: QListWidgetItem) -> None:
        code = str(item.data(Qt.ItemDataRole.UserRole) or "").strip()
        if code:
            self.quickStockSelected.emit(code)

    def set_quick_switch_entries(
        self,
        recent_entries: Sequence[tuple[str, str, str] | tuple[str, str]],
        watchlist_entries: Sequence[tuple[str, str]],
    ) -> None:
        """更新左側標的快切 Rail 的最近查詢與自選清單（避免同步重建大量頂部膠囊）。"""
        parsed_recent: list[tuple[str, str, str]] = []
        seen_recent: set[str] = set()
        for entry in recent_entries:
            code = str(entry[0]).strip() if len(entry) > 0 else ""
            name = str(entry[1]).strip() if len(entry) > 1 else ""
            meta = str(entry[2]).strip() if len(entry) > 2 else ""
            if code and code not in seen_recent:
                seen_recent.add(code)
                parsed_recent.append((code, name, meta))

        parsed_watchlist: list[tuple[str, str]] = []
        seen_wl: set[str] = set()
        for code, name in watchlist_entries:
            c = str(code).strip()
            n = str(name).strip()
            if c and c not in seen_wl:
                seen_wl.add(c)
                parsed_watchlist.append((c, n))

        self._rail_recent_entries = parsed_recent
        self._rail_watchlist_entries = parsed_watchlist
        # 若使用者尚未手動切換分頁，自動選擇最相關的有資料分頁（最近 → 自選 → 常用）
        if not self._rail_group_user_selected:
            target_group = (
                "recent" if parsed_recent else ("watchlist" if parsed_watchlist else "common")
            )
            self._rail_active_group = target_group
            blocker = QSignalBlocker(self._rail_tab_map[target_group])
            self._rail_tab_map[target_group].setChecked(True)
            del blocker
        self._render_rail_list()

    def _on_quick_switch_submit(self) -> None:
        text = self.quick_switch_input.text().strip()
        if not text:
            return
        first = self.stock_rail_list.item(0)
        match = first.data(Qt.ItemDataRole.UserRole) if first and self.stock_rail_list.count() == 1 else None
        self.quick_switch_input.clear()
        if text.isascii() and text.isdigit() and 4 <= len(text) <= 6:
            self.quickStockSelected.emit(text)
        elif match:
            self.quickStockSelected.emit(str(match))
        else:
            self.quickSearchRequested.emit(text)
