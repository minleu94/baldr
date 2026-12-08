"""從名單已驗證快照呈現具名研究母體盤勢。"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QDate, QEvent, QPoint, QRect, QSignalBlocker, QTime, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDateEdit, QDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QStyle,
    QStyledItemDelegate, QStyleOptionViewItem, QTimeEdit,
    QTableWidget, QTabWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app_module.daily_market_cohort_projection import (
    DailyMarketCohortMethodCount,
    DailyMarketCohortMember,
    DailyMarketCohortProjection,
)
from app_module.daily_market_research_capabilities import project_daily_market_research_capabilities
from app_module.daily_market_research_screener import DailyMarketResearchScreenRow
from app_module.daily_market_snapshot_repository import VerifiedDailyMarketSnapshot
from app_module.research_session import ResearchStockContextDTO
from ui_qt.original_ranking_presentation import (
    original_rank_cell,
    original_rank_row_tooltip,
    ranking_audit_tooltip,
    ranking_matches_snapshot,
    ranking_rows_by_code,
    ranking_summary_text,
)
from ui_qt.research_universe_presentation import research_universe_text
from ui_qt.views.daily_market_research_view import DailyMarketResearchView
from ui_qt.views.market_analysis_workspace import COHORT_PAGE_LABEL
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.layout_helpers import CurrentPageSizeTabWidget, create_scroll_area
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.widgets.theme_widgets import ChevronComboBox, EmptyStatePanel
from ui_qt.widgets.info_button import InfoButton


_METHOD_LABELS = {
    "close_above_ma20": "收盤價高於 MA20",
    "close_above_ma60": "收盤價高於 MA60",
    "close_above_bbands30_upper": "收盤價高於布林上軌（30 日）",
}
_CONDITION_COLUMNS = {
    3: ("close_above_ma20", "站上 MA20"),
    4: ("close_above_ma60", "站上 MA60"),
    6: ("close_above_bbands30_upper", "站上布林上軌"),
}
_STATE_LABELS = {"match": "符合", "no_match": "不符合", "unknown": "未知"}


class _CohortConditionDelegate(QStyledItemDelegate):
    """在數字下方繪製由快照條件狀態決定的文字標記。"""

    _FOREGROUND = {"match": "#70d1f6", "no_match": "#c1cddb", "unknown": "#f4ce8b"}

    def paint(self, painter, option, index) -> None:
        state = index.data(Qt.ItemDataRole.UserRole)
        if state not in _STATE_LABELS:
            super().paint(painter, option, index)
            return

        panel = QStyleOptionViewItem(option)
        self.initStyleOption(panel, index)
        panel.text = ""
        style = panel.widget.style() if panel.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, panel, painter, panel.widget)

        painter.save()
        painter.setClipRect(option.rect)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(panel.font)
        metrics = panel.fontMetrics
        text_height = metrics.height()
        content = option.rect.adjusted(8, 0, -8, 0)
        value = metrics.elidedText(str(index.data()), Qt.TextElideMode.ElideRight, content.width())
        label = _STATE_LABELS[state]
        top = content.top() + (content.height() - 2 * text_height - 4) // 2
        alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(QRect(content.left(), top, content.width(), text_height), alignment, value)

        color = QColor(self._FOREGROUND[state])
        chip_width = metrics.horizontalAdvance(label) + 12
        chip = QRect(content.right() - chip_width + 1, top + text_height + 2, chip_width, text_height + 2)
        fill = QColor(color)
        fill.setAlpha(43)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(chip, 4, 4)
        painter.setPen(color)
        painter.drawText(chip, Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()


class _CohortStateDistributionTrack(QWidget):
    """以既有整數人數繪出具名母體的三態比例條。"""

    STATE_COLORS = (QColor(MIDNIGHT_ANALYST.accent), QColor("#7587a0"), QColor("#e5bc78"))

    def __init__(
        self,
        match_count: int,
        no_match_count: int,
        unknown_count: int,
        denominator: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.counts = (match_count, no_match_count, unknown_count)
        self.denominator = denominator
        self.renderable = (
            type(denominator) is int
            and denominator > 0
            and all(type(count) is int and count >= 0 for count in self.counts)
            and sum(self.counts) == denominator
        )
        self.setObjectName("marketCohortStateDistributionTrack")
        self.setAccessibleName("研究母體條件符合、不符合與未知人數分布條")
        description = (
            "符合、不符合及未知的段長只依原快照整數人數與具名母體分母呈現。"
            if self.renderable else "分母或三態人數不可繪製；沒有比例條。"
        )
        self.setAccessibleDescription(description)
        self.setToolTip(description)
        self.setMinimumHeight(10)
        self.setMaximumHeight(10)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt event override
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(MIDNIGHT_ANALYST.surface_3))
        x = 0
        for next_x, color in zip(
            self.segment_endpoints(self.width()), self.STATE_COLORS,
        ):
            if next_x > x:
                painter.fillRect(x, 0, next_x - x, self.height(), color)
            x = next_x
        painter.end()

    def segment_endpoints(self, width: int) -> tuple[int, ...]:
        """回傳各三態區段的右界，使用整數分配像素寬度。"""

        if not self.renderable or width <= 0:
            return ()
        cumulative = 0
        endpoints: list[int] = []
        for count in self.counts:
            cumulative += count
            endpoints.append(width * cumulative // self.denominator)
        return tuple(endpoints)


class _CohortStateDistribution(QWidget):
    """在三態圖條旁保留 DTO 精確人數與固定母體分母。"""

    def __init__(
        self,
        match_count: int,
        no_match_count: int,
        unknown_count: int,
        denominator: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("marketCohortStateDistribution")
        self.setAccessibleName("研究母體三態人數分布")
        self.counts = (match_count, no_match_count, unknown_count)
        self.denominator = denominator
        self.track = _CohortStateDistributionTrack(
            match_count, no_match_count, unknown_count, denominator, self,
        )
        self.summary_text = (
            f"符合 {match_count}｜不符合 {no_match_count}｜未知 {unknown_count}"
            f"｜母體 {denominator}"
        )
        match_color, no_match_color, unknown_color = (
            color.name() for color in self.track.STATE_COLORS
        )
        self.counts_label = QLabel(self)
        self.counts_label.setTextFormat(Qt.TextFormat.RichText)
        self.counts_label.setText(
            f'<span style="color:{match_color}">■ 符合 {match_count}</span>｜'
            f'<span style="color:{no_match_color}">■ 不符合 {no_match_count}</span>｜'
            f'<span style="color:{unknown_color}">■ 未知 {unknown_count}</span>｜'
            f"母體 {denominator}"
        )
        self.counts_label.setObjectName("marketCohortStateDistributionCounts")
        self.counts_label.setAccessibleName("符合、不符合、未知及固定母體的精確人數")
        self.counts_label.setAccessibleDescription(self.summary_text)
        self.counts_label.setToolTip(self.summary_text)
        self.counts_label.setWordWrap(True)
        self.counts_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.match_rate_label = QLabel(self)
        self.match_rate_label.setObjectName("marketCohortMatchRate")
        if self.track.renderable:
            tenths = (match_count * 1000 + denominator // 2) // denominator
            self.match_rate_label.setText(
                f"站上 {tenths // 10}.{tenths % 10}%（{match_count}／{denominator} 檔）"
            )
        else:
            self.match_rate_label.setText("站上比例：無法判定")
        self.match_rate_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;"
        )
        self.match_rate_label.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(3, 2, 3, 2)
        layout.setSpacing(3)
        layout.addWidget(self.match_rate_label)
        layout.addWidget(self.track)
        layout.addWidget(self.counts_label)
        self.setToolTip(self.summary_text)


class DailyMarketCohortView(QWidget):
    """盤勢與名單共享同一個讀取流程；本頁不讀資料庫或重算方法。"""

    stockResearchRequested = Signal(object)

    def __init__(
        self,
        source_view: DailyMarketResearchView,
        open_list: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.source_view = source_view
        self.projection: DailyMarketCohortProjection | None = None
        self._snapshot: object | None = None
        self._screen_rows_by_code: dict[str, DailyMarketResearchScreenRow] = {}
        self.original_ranking: object | None = None
        self._capability_dialog: QDialog | None = None
        self._capability_text: QPlainTextEdit | None = None
        self._capability_table: QTableWidget | None = None
        self._capability_report: object | None = None
        self._method_cards: list[QFrame] = []
        self._method_distributions: list[_CohortStateDistribution] = []
        self._method_columns = 0
        self._visible_member_count = 0
        self._actions_in_results = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        title_layout = QHBoxLayout()
        title = QLabel(COHORT_PAGE_LABEL)
        title.setWordWrap(True)
        title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; font-size: 16pt;")
        title_layout.addWidget(title)
        title_layout.addStretch()
        self._title_actions = QHBoxLayout()
        title_layout.addLayout(self._title_actions)
        self.reload_button = QPushButton("讀取最新快照")
        self.reload_button.setProperty("variant", "primary")
        self.reload_button.clicked.connect(self._reload_snapshot)
        self.open_list_button = QPushButton("前往研究名單")
        self.open_list_button.clicked.connect(open_list)
        title_layout.addWidget(InfoButton("daily_market_cohort", self))
        layout.addLayout(title_layout)
        description = QLabel(
            "比較這份名單有多少股票站上月線（MA20）與季線（MA60），"
            "再用下方名單查看個股。統計只涵蓋所選名單，不是全市場。"
        )
        description.setWordWrap(True)
        description.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        layout.addWidget(description)
        self.source_section_button = QPushButton("選擇或建立研究名單（收合）")
        self.source_section_button.setCheckable(True)
        self.source_section_button.setChecked(True)
        self.source_section_button.setAccessibleName("展開或收合研究名單來源與建立方式")
        layout.addWidget(self.source_section_button)
        self.source_panel = self._build_source_panel()
        self.source_section_button.toggled.connect(self._set_source_panel_visible)
        layout.addWidget(self.source_panel)
        self.empty_state = EmptyStatePanel(
            "尚未讀取研究快照", "在上方選擇已保存名單，或建立一份研究快照。"
        )
        self.empty_state.body_label.setTextFormat(Qt.TextFormat.PlainText)
        empty_action_bar = QWidget(self.empty_state)
        self._empty_actions = QHBoxLayout(empty_action_bar)
        self._empty_actions.setContentsMargins(0, 4, 0, 0)
        self._empty_actions.addWidget(self.reload_button)
        self._empty_actions.addWidget(self.open_list_button)
        self._empty_actions.addStretch(1)
        self.empty_state.layout().addWidget(empty_action_bar)
        layout.addWidget(self.empty_state)

        self.results = QWidget()
        result_layout = QVBoxLayout(self.results)
        result_layout.setContentsMargins(0, 0, 0, 0)
        result_layout.setSpacing(8)
        layout.addWidget(self.results)
        self.scope_label = QLabel()
        self.identity_label = QLabel()
        for label in (self.scope_label, self.identity_label):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
            result_layout.addWidget(label)
        self._method_grid = QGridLayout()
        self._method_grid.setSpacing(8)
        result_layout.addLayout(self._method_grid)

        filters = QHBoxLayout()
        self.member_search = QLineEdit()
        self.member_search.setPlaceholderText("搜尋代號或名稱")
        self.member_search.setAccessibleName("搜尋研究名單股票代號或名稱")
        self.member_search.setClearButtonEnabled(True)
        self.member_search.setMaximumWidth(420)
        self.member_search.textChanged.connect(self._apply_member_filters)
        filters.addWidget(self.member_search, 1)
        self.condition_filter = ChevronComboBox()
        self.condition_filter.setAccessibleName("篩選研究名單條件狀態")
        self.condition_filter.setToolTip("只篩選下方名單，分布卡仍統計整份快照。")
        self.condition_filter.currentIndexChanged.connect(self._apply_member_filters)
        filters.addWidget(self.condition_filter)
        filters.addStretch(1)
        self.member_count_label = QLabel()
        self.member_count_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        filters.addWidget(self.member_count_label)
        result_layout.addLayout(filters)

        self.members_table = QTableWidget(0, 7)
        self.members_table.setHorizontalHeaderLabels(
            ["股票", "行情資料日", "收盤價", "MA20", "MA60", "原始名次", "布林上軌"]
        )
        self.members_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.members_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.members_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        apply_financial_table_style(self.members_table, minimum_visible_rows=1)
        self.members_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.members_table.verticalHeader().hide()
        header = self.members_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column in (2, 3, 4, 5, 6):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        condition_delegate = _CohortConditionDelegate(self.members_table)
        for column in _CONDITION_COLUMNS:
            self.members_table.setItemDelegateForColumn(column, condition_delegate)
        result_layout.addWidget(self.members_table)
        self.filtered_empty_label = QLabel("沒有符合條件的股票。可清除搜尋或切回全部狀態。")
        self.filtered_empty_label.setWordWrap(True)
        self.filtered_empty_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; padding: 10px;")
        self.filtered_empty_label.hide()
        result_layout.addWidget(self.filtered_empty_label)

        self.selected_member_detail_group = QFrame()
        self.selected_member_detail_group.setObjectName("marketCohortMemberDetail")
        self.selected_member_detail_group.setStyleSheet(
            f"QFrame#marketCohortMemberDetail {{ background: {MIDNIGHT_ANALYST.surface_1};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
        )
        detail_layout = QVBoxLayout(self.selected_member_detail_group)
        detail_layout.setContentsMargins(12, 6, 12, 6)
        detail_layout.setSpacing(3)
        detail_heading = QHBoxLayout()
        detail_title = QLabel("個股條件")
        detail_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;")
        detail_heading.addWidget(detail_title)
        detail_heading.addStretch(1)
        detail_layout.addLayout(detail_heading)
        self.selected_member_detail_label = QLabel("選取一列以查看條件與原因。")
        self.selected_member_detail_label.setObjectName("marketCohortSelectedMemberConditions")
        self.selected_member_detail_label.setAccessibleName("所選母體成員的固定條件觀察")
        self.selected_member_detail_label.setTextFormat(Qt.TextFormat.PlainText)
        self.selected_member_detail_label.setWordWrap(True)
        self.selected_member_detail_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        detail_layout.addWidget(self.selected_member_detail_label)
        self.members_table.itemSelectionChanged.connect(
            self._sync_research_selected_button
        )
        self.ranking_label = QLabel(ranking_summary_text(None))
        self.ranking_label.setWordWrap(True)
        self.ranking_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        result_layout.addWidget(self.ranking_label)
        self.research_selected_button = QPushButton("開啟個股研究")
        self.research_selected_button.setObjectName("marketCohortResearchSelectedMember")
        self.research_selected_button.setAccessibleName("開啟所選研究母體成員的個股研究")
        self.research_selected_button.setEnabled(False)
        self.research_selected_button.clicked.connect(self.open_selected_member_research)
        self.research_selected_button.setStyleSheet("padding: 3px 9px;")
        detail_heading.addWidget(self.research_selected_button)
        self._loaded_actions = QHBoxLayout()
        self.capability_button = QPushButton("快照與來源明細")
        self.capability_button.hide()
        self.capability_button.setEnabled(False)
        self.capability_button.clicked.connect(self._show_capability_audit)
        self._loaded_actions.addWidget(self.capability_button)
        self._loaded_actions.addStretch(1)
        result_layout.addLayout(self._loaded_actions)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        layout.addWidget(self.status_label)
        layout.addStretch(1)
        self.results.hide()
        self.status_label.hide()
        self.page_scroll_area = create_scroll_area(content, object_name="dailyMarketCohortScrollArea")
        outer.setSpacing(4)
        outer.addWidget(self.page_scroll_area, 1)
        outer.addWidget(self.selected_member_detail_group)
        self.selected_member_detail_group.hide()
        self._apply_responsive_layout()
        source_view.snapshotAccepted.connect(self.accept_snapshot)
        source_view.snapshotCleared.connect(self.clear_snapshot)
        source_view.snapshotReadStateChanged.connect(self._on_snapshot_read_state)
        source_view.originalRankingAccepted.connect(self.accept_original_ranking)
        source_view.originalRankingCleared.connect(self.clear_original_ranking)

    def _build_source_panel(self) -> QTabWidget:
        """在本頁操作原來源選擇器及其既有的快照工作。"""

        tabs = CurrentPageSizeTabWidget(self)
        tabs.setObjectName("marketCohortSourcePanel")
        saved = QWidget(tabs)
        saved_layout = QVBoxLayout(saved)
        saved_layout.setContentsMargins(8, 8, 8, 8)
        saved_layout.setSpacing(6)
        selector = getattr(self.source_view, "source_selector", None)
        self._source_selector = selector
        if selector is None:
            saved_layout.addWidget(QLabel("目前來源未提供已保存名單選擇器。"))
        else:
            self.source_catalog_combo = ChevronComboBox(saved)
            self.source_catalog_combo.setAccessibleName("選擇已保存的研究名單")
            self.source_catalog_combo.setModel(selector.sources.model())
            self.source_catalog_combo.setCurrentIndex(selector.sources.currentIndex())
            self.source_catalog_combo.currentIndexChanged.connect(selector.sources.setCurrentIndex)
            selector.sources.currentIndexChanged.connect(self.source_catalog_combo.setCurrentIndex)
            saved_layout.addWidget(self.source_catalog_combo)
            actions = QGridLayout()
            self.source_catalog_refresh = QPushButton("查詢已保存名單")
            self.source_catalog_browse = QPushButton("選擇保存的 manifest")
            self.source_catalog_open = QPushButton("讀取所選名單")
            self.source_catalog_cancel = QPushButton("取消來源讀取")
            for index, button in enumerate((
                self.source_catalog_refresh, self.source_catalog_browse,
                self.source_catalog_open, self.source_catalog_cancel,
            )):
                actions.addWidget(button, index // 2, index % 2)
            saved_layout.addLayout(actions)
            self.source_catalog_status = QLabel(selector.status.text())
            self.source_catalog_status.setWordWrap(True)
            self.source_catalog_status.setTextFormat(Qt.TextFormat.PlainText)
            saved_layout.addWidget(self.source_catalog_status)
            self.source_catalog_refresh.clicked.connect(selector.refresh_sources)
            self.source_catalog_browse.clicked.connect(selector.browse_source)
            self.source_catalog_open.clicked.connect(selector.open_selected)
            self.source_catalog_cancel.clicked.connect(selector.cancel)
            selector.stateChanged.connect(self._sync_source_catalog_actions)
            selector.statusChanged.connect(self.source_catalog_status.setText)
            self._sync_source_catalog_actions()
        tabs.addTab(saved, "選擇已保存名單")

        create = QWidget(tabs)
        form = QFormLayout(create)
        form.setContentsMargins(8, 8, 8, 8)
        form.setSpacing(6)
        source = self.source_view
        self.create_stock_codes = QLineEdit(getattr(getattr(source, "stock_codes_input", None), "text", lambda: "")())
        self.create_stock_codes.setPlaceholderText("以逗號分隔，最多 16 檔")
        self.create_stock_codes.setMaxLength(256)
        self.create_stock_codes.setAccessibleName("建立研究快照的股票代碼")
        form.addRow("股票代碼", self.create_stock_codes)
        self.create_cohort_id = QLineEdit(getattr(getattr(source, "cohort_id_input", None), "text", lambda: "")())
        self.create_cohort_id.setMaxLength(160)
        self.create_cohort_id.setAccessibleName("建立研究快照的名單名稱")
        form.addRow("名單識別", self.create_cohort_id)
        date_row = QHBoxLayout()
        source_date = getattr(source, "decision_date_edit", None)
        source_time = getattr(source, "decision_time_edit", None)
        self.create_date = QDateEdit(source_date.date() if source_date is not None else QDate.currentDate())
        self.create_date.setCalendarPopup(True)
        self.create_date.setDisplayFormat("yyyy-MM-dd")
        self.create_date.setMinimumDate(QDate(1990, 1, 1))
        self.create_date.setMaximumDate(source_date.maximumDate() if source_date is not None else QDate.currentDate())
        self.create_date.setAccessibleName("研究快照基準日期")
        self.create_time = QTimeEdit(source_time.time() if source_time is not None else QTime.currentTime())
        self.create_time.setDisplayFormat("HH:mm:ss")
        self.create_time.setAccessibleName("研究快照台北截止時間")
        date_row.addWidget(self.create_date)
        date_row.addWidget(self.create_time)
        date_row.addWidget(QLabel("台北時間"))
        form.addRow("研究基準", date_row)
        self.create_bbands = QCheckBox("同時保存布林上軌（30 日）")
        form.addRow("觀察條件", self.create_bbands)
        self.create_snapshot_button = QPushButton("建立／更新研究快照")
        self.create_snapshot_button.setProperty("variant", "primary")
        self.create_snapshot_button.clicked.connect(self._create_snapshot)
        self.cancel_update_button = QPushButton("取消快照工作")
        self.cancel_update_button.clicked.connect(self._cancel_snapshot_operation)
        self.cancel_update_button.setEnabled(False)
        update_actions = QHBoxLayout()
        update_actions.addWidget(self.create_snapshot_button)
        update_actions.addWidget(self.cancel_update_button)
        update_actions.addStretch(1)
        form.addRow(update_actions)
        self.create_status = QLabel(
            "只在按下按鈕後產生研究快照並核驗讀回；不會更新正式行情資料。"
        )
        self.create_status.setTextFormat(Qt.TextFormat.PlainText)
        self.create_status.setWordWrap(True)
        form.addRow(self.create_status)
        available = all(hasattr(source, name) for name in (
            "start_snapshot_update", "stock_codes_input", "cohort_id_input",
            "decision_date_edit", "decision_time_edit", "ma20_checkbox", "ma60_checkbox",
            "bbands30_upper_checkbox",
        ))
        if not available:
            create.setEnabled(False)
            self.create_status.setText("目前研究服務不支援建立快照。")
        tabs.addTab(create, "建立研究快照")
        return tabs

    def _set_source_panel_visible(self, visible: bool) -> None:
        self.source_panel.setVisible(visible)
        self.source_section_button.setText(
            "選擇或建立研究名單（收合）" if visible else "選擇或建立研究名單（展開）"
        )

    def _sync_source_catalog_actions(self) -> None:
        selector = self._source_selector
        if selector is None:
            return
        self.source_catalog_refresh.setEnabled(selector.refresh_button.isEnabled())
        self.source_catalog_browse.setEnabled(selector.browse_button.isEnabled())
        self.source_catalog_open.setEnabled(selector.open_button.isEnabled())
        self.source_catalog_combo.setEnabled(selector.open_button.isEnabled())
        self.source_catalog_cancel.setEnabled(selector._worker is not None and not selector._closing)
        busy = selector._worker is not None or selector._external_busy or selector._closing
        self.reload_button.setEnabled(not busy)
        if hasattr(self, "create_snapshot_button"):
            self.create_snapshot_button.setEnabled(not busy)

    def _create_snapshot(self) -> None:
        source = self.source_view
        selector = self._source_selector
        if getattr(source, "_worker", None) is not None or (
            selector is not None and selector._worker is not None
        ):
            self.create_status.setText("目前已有來源工作進行中，請等待或先取消。")
            return
        inputs = (
            source.stock_codes_input, source.cohort_id_input, source.decision_date_edit,
            source.decision_time_edit, source.ma20_checkbox, source.ma60_checkbox,
            source.bbands30_upper_checkbox,
        )
        original = (
            inputs[0].text(), inputs[1].text(), inputs[2].date(), inputs[3].time(),
            inputs[4].isChecked(), inputs[5].isChecked(), inputs[6].isChecked(),
        )
        inputs[0].setText(self.create_stock_codes.text())
        inputs[1].setText(self.create_cohort_id.text())
        inputs[2].setDate(self.create_date.date())
        inputs[3].setTime(self.create_time.time())
        inputs[4].setChecked(True)
        inputs[5].setChecked(True)
        inputs[6].setChecked(self.create_bbands.isChecked())
        source.start_snapshot_update()
        if getattr(source, "_worker", None) is None:
            inputs[0].setText(original[0])
            inputs[1].setText(original[1])
            inputs[2].setDate(original[2])
            inputs[3].setTime(original[3])
            inputs[4].setChecked(original[4])
            inputs[5].setChecked(original[5])
            inputs[6].setChecked(original[6])
            self.create_status.setText(source.status_label.text() or "無法開始快照工作。")

    def _cancel_snapshot_operation(self) -> None:
        cancel = getattr(self.source_view, "cancel_active_operation", None)
        if callable(cancel):
            cancel()
            self.create_status.setText("已要求取消，等待目前工作安全結束。")

    def on_first_open(self) -> None:
        self.source_view.on_first_open()

    def _place_snapshot_actions(self, *, loaded: bool) -> None:
        if self._actions_in_results == loaded:
            return
        self._actions_in_results = loaded
        if loaded:
            self._empty_actions.removeWidget(self.reload_button)
            self._empty_actions.removeWidget(self.open_list_button)
            self._title_actions.addWidget(self.reload_button)
            self._loaded_actions.insertWidget(1, self.open_list_button)
        else:
            self._title_actions.removeWidget(self.reload_button)
            self._loaded_actions.removeWidget(self.open_list_button)
            self._empty_actions.insertWidget(0, self.reload_button)
            self._empty_actions.insertWidget(1, self.open_list_button)
        self.reload_button.show()
        self.open_list_button.show()

    def _reload_snapshot(self) -> None:
        if self._source_selector is not None and self._source_selector._worker is not None:
            self.create_status.setText("目前正在核對保存來源，請等待或先取消來源讀取。")
            return
        if self.projection is None:
            self.source_view.read_latest_published_snapshot()
        else:
            self.source_view.reload_published_snapshot()

    def _on_snapshot_read_state(self, busy: bool, message: str) -> None:
        self.reload_button.setEnabled(not busy)
        self.create_snapshot_button.setEnabled(not busy)
        self.cancel_update_button.setEnabled(busy)
        for widget in (
            self.create_stock_codes, self.create_cohort_id, self.create_date,
            self.create_time, self.create_bbands,
        ):
            widget.setEnabled(not busy)
        if message:
            self.create_status.setText(message)
        if not message:
            return
        if self.projection is None:
            self.empty_state.title_label.setText(
                "正在讀取研究快照" if busy else "尚未取得研究快照"
            )
            self.empty_state.body_label.setText(message)
        else:
            self.status_label.setText(message)
            self.status_label.show()

    def accept_snapshot(self, snapshot: object) -> None:
        source = self.source_view
        projection = source._cohort_projection
        if (
            not isinstance(snapshot, VerifiedDailyMarketSnapshot)
            or source._snapshot is not snapshot
            or not isinstance(projection, DailyMarketCohortProjection)
            or projection.source_snapshot_hash != snapshot.manifest_sha256
        ):
            self.clear_snapshot()
            if isinstance(snapshot, VerifiedDailyMarketSnapshot):
                self.empty_state.body_label.setText(
                    "快照的名單或條件未通過核對。請在上方重新選擇來源。"
                )
                self.empty_state.body_label.setToolTip(source.cohort_identity_label.toolTip())
            return
        self.members_table.clearSelection()
        self._snapshot = snapshot
        self.projection = projection
        self.original_ranking = projection.original_ranking
        self._screen_rows_by_code = {
            row.stock_code: row
            for row in source._cohort_full_rows
            if type(row) is DailyMarketResearchScreenRow
        }
        self._capability_report = None
        self.capability_button.setEnabled(True)
        self.capability_button.show()
        self.reload_button.setText("重讀此快照")
        self._place_snapshot_actions(loaded=True)
        self._refresh_capability_audit()
        declared_count = len(projection.declared_stock_codes)
        self.scope_label.setText(
            f"名單 {projection.cohort_id}  ·  已發布 {projection.published_count}／{declared_count} 檔"
            + (f"  ·  缺件 {len(projection.missing_stock_codes)} 檔" if projection.missing_stock_codes else "")
        )
        self.identity_label.setText(
            f"研究決策日 {projection.decision_date}  ·  已核驗發布快照"
        )
        self.identity_label.setToolTip(
            f"來源 {projection.source_snapshot_id}\nmanifest {projection.source_snapshot_hash}\n"
            f"方法契約 {projection.method_contracts_sha256}"
        )
        _, universe_detail = research_universe_text(
            projection.research_universe, published_count=projection.published_count,
            declared_count=declared_count,
            original_rank_available=self.original_ranking is not None,
        )
        self.scope_label.setToolTip(
            f"名單：{', '.join(projection.declared_stock_codes)}\n"
            f"缺件：{', '.join(projection.missing_stock_codes) or '無'}\n{universe_detail}"
        )
        self.create_cohort_id.setText(projection.cohort_id)
        self.create_stock_codes.setText(
            ",".join(projection.declared_stock_codes)
            if len(projection.declared_stock_codes) <= 16 else ""
        )
        source_date = getattr(source, "decision_date_edit", None)
        source_time = getattr(source, "decision_time_edit", None)
        if source_date is not None:
            self.create_date.setDate(source_date.date())
        if source_time is not None:
            self.create_time.setTime(source_time.time())
        self.create_bbands.setChecked(any(
            count.key == "close_above_bbands30_upper" for count in projection.method_counts
        ))
        self._render_method_counts(projection.method_counts)
        self._render_members_table()
        self.ranking_label.setText(ranking_summary_text(self.original_ranking))
        self.ranking_label.setToolTip(ranking_audit_tooltip(self.original_ranking))
        self.status_label.hide()
        self.empty_state.hide()
        self.results.show()
        self.source_section_button.setChecked(False)

    def _render_method_counts(
        self, method_counts: Sequence[DailyMarketCohortMethodCount],
    ) -> None:
        for previous in self._method_cards:
            self._method_grid.removeWidget(previous)
            previous.hide()
            previous.deleteLater()
        self._method_cards.clear()
        self._method_distributions.clear()
        for counts in method_counts:
            card = QFrame(self.results)
            card.setObjectName("marketCohortMethodCard")
            card.setStyleSheet(
                f"QFrame#marketCohortMethodCard {{ background: {MIDNIGHT_ANALYST.surface_1};"
                f" border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
            )
            card.setToolTip(
                f"{counts.method_id}  ·  v{counts.version}\n家族：{counts.family}\n"
                f"固定參數：{dict(counts.parameters)}\n名單分母：{counts.denominator}"
            )
            layout = QVBoxLayout(card)
            layout.setContentsMargins(12, 9, 12, 9)
            layout.setSpacing(3)
            title = QLabel(_METHOD_LABELS.get(counts.key, counts.key))
            title.setWordWrap(True)
            title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;")
            layout.addWidget(title)
            distribution = _CohortStateDistribution(
                counts.match_count, counts.no_match_count, counts.unknown_count,
                counts.denominator, card,
            )
            layout.addWidget(distribution)
            self._method_cards.append(card)
            self._method_distributions.append(distribution)
        self._method_columns = -1
        self._apply_responsive_layout()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        width = self.width()
        columns = min(len(self._method_cards), 3 if width >= 1100 else 2 if width >= 650 else 1)
        if columns != self._method_columns:
            self._method_columns = columns
            for column in range(3):
                self._method_grid.setColumnStretch(column, int(column < columns))
            for index, card in enumerate(self._method_cards):
                self._method_grid.removeWidget(card)
                self._method_grid.addWidget(card, index // columns, index % columns)

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().changeEvent(event)
        if event.type() in {QEvent.Type.FontChange, QEvent.Type.StyleChange} and hasattr(self, "members_table"):
            self._fit_members_table_height()

    def _render_members_table(self) -> None:
        projection = self.projection
        if projection is None:
            self.members_table.setRowCount(0)
            self._apply_member_filters()
            return
        rows_by_code = ranking_rows_by_code(self.original_ranking) or {}
        members = projection.members
        has_bbands = any(count.key == "close_above_bbands30_upper" for count in projection.method_counts)
        self.members_table.setColumnHidden(5, self.original_ranking is None)
        self.members_table.setColumnHidden(6, not has_bbands)
        current_filter = self.condition_filter.currentData()
        with QSignalBlocker(self.condition_filter):
            self.condition_filter.clear()
            self.condition_filter.addItem("全部狀態", "all")
            for column, (key, label) in _CONDITION_COLUMNS.items():
                if not self.members_table.isColumnHidden(column):
                    self.condition_filter.addItem(label, key)
                    self.condition_filter.addItem(label.replace("站上", "未站上"), f"{key}:no_match")
                    self.condition_filter.addItem(label.replace("站上", "資料未知："), f"{key}:unknown")
            if all(not self.members_table.isColumnHidden(column) for column in (3, 4)):
                self.condition_filter.addItem("同時站上 MA20 和 MA60", "both_ma")
            self.condition_filter.addItem("含未知", "unknown")
            self.condition_filter.setCurrentIndex(max(0, self.condition_filter.findData(current_filter)))

        snapshot = self._snapshot
        payloads = snapshot.stock_snapshots if isinstance(snapshot, VerifiedDailyMarketSnapshot) else {}
        with QSignalBlocker(self.members_table):
            self.members_table.setRowCount(len(members))
            for index, member in enumerate(members):
                code = member.stock_code
                raw_name = payloads.get(code, {}).get("stock_name")
                name = raw_name.strip() if isinstance(raw_name, str) else ""
                stock_label = f"{code}  {name}" if name else code
                states = {condition.key: condition.state for condition in member.conditions}
                values = (
                    stock_label, member.data_date,
                    member.close, member.ma20, member.ma60,
                    original_rank_cell(self.original_ranking, code), member.bbands30_upper,
                )
                evidence = f"來源欄位：{dict(member.source_refs)}"
                if member.snapshot_missing:
                    evidence = "快照缺少這檔股票。"
                for column, value in enumerate(values):
                    item = QTableWidgetItem("未知" if value is None else str(value))
                    if column >= 2:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    item.setToolTip(
                        original_rank_row_tooltip(self.original_ranking, rows_by_code.get(code))
                        if column == 5 else evidence
                    )
                    if column == 0:
                        item.setData(Qt.ItemDataRole.UserRole, code)
                        item.setToolTip(f"{stock_label}\n{evidence}")
                    elif column in _CONDITION_COLUMNS and not self.members_table.isColumnHidden(column):
                        key = _CONDITION_COLUMNS[column][0]
                        state = states.get(key, "unknown")
                        state = state if state in _STATE_LABELS else "unknown"
                        item.setData(Qt.ItemDataRole.UserRole, state)
                        accessible = f"{item.text()}，{_STATE_LABELS[state]}"
                        item.setData(Qt.ItemDataRole.AccessibleTextRole, accessible)
                        item.setToolTip(f"{_METHOD_LABELS[key]}｜{accessible}\n{evidence}")
                    self.members_table.setItem(index, column, item)
            for column in (0, 1):
                self.members_table.resizeColumnToContents(column)
            self.members_table.setColumnWidth(0, min(230, self.members_table.columnWidth(0)))
        self._apply_member_filters()

    def _apply_member_filters(self) -> None:
        table = self.members_table
        query = self.member_search.text().strip().casefold()
        condition = self.condition_filter.currentData() or "all"
        columns = {
            key: column for column, (key, _) in _CONDITION_COLUMNS.items()
            if not table.isColumnHidden(column)
        }
        visible_count = 0
        with QSignalBlocker(table):
            for row in range(table.rowCount()):
                stock = table.item(row, 0)
                matches_text = stock is not None and query in stock.text().casefold()
                matches_condition = True
                if condition == "unknown":
                    matches_condition = any(
                        table.item(row, column).data(Qt.ItemDataRole.UserRole) == "unknown"
                        for column in columns.values()
                    )
                elif condition == "both_ma":
                    matches_condition = all(
                        table.item(row, columns[key]).data(Qt.ItemDataRole.UserRole) == "match"
                        for key in ("close_above_ma20", "close_above_ma60")
                        if key in columns
                    ) and all(key in columns for key in ("close_above_ma20", "close_above_ma60"))
                elif isinstance(condition, str) and condition.partition(":")[0] in columns:
                    key, _, state = condition.partition(":")
                    matches_condition = (
                        table.item(row, columns[key]).data(Qt.ItemDataRole.UserRole) == (state or "match")
                    )
                hide_row = not (matches_text and matches_condition)
                if table.isRowHidden(row) != hide_row:
                    table.setRowHidden(row, hide_row)
                visible_count += int(not hide_row)
            if any(table.isRowHidden(index.row()) for index in table.selectionModel().selectedRows()):
                table.clearSelection()
        self.member_count_label.setText(f"顯示 {visible_count}／{table.rowCount()} 檔")
        self._visible_member_count = visible_count
        table.setVisible(visible_count > 0)
        self.filtered_empty_label.setVisible(visible_count == 0 and self.projection is not None)
        self._fit_members_table_height()
        self._sync_research_selected_button()

    def _fit_members_table_height(self) -> None:
        table = self.members_table
        row_height = max(38, table.fontMetrics().height() * 2 + 8)
        table.verticalHeader().setDefaultSectionSize(row_height)
        if self._visible_member_count:
            height = (
                table.horizontalHeader().sizeHint().height()
                + self._visible_member_count * row_height
                + table.frameWidth() * 2
                + table.horizontalScrollBar().sizeHint().height()
            )
            table.setFixedHeight(height)

    def _research_context_for_member(
        self, stock_code: str,
    ) -> ResearchStockContextDTO | None:
        """Build a source-pinned context only from the current verified cohort row."""

        snapshot = self._snapshot
        projection = self.projection
        source_view = self.source_view
        if (
            type(snapshot) is not VerifiedDailyMarketSnapshot
            or type(projection) is not DailyMarketCohortProjection
            or source_view._snapshot is not snapshot
            or source_view._shutting_down
            or projection.source_snapshot_hash != snapshot.manifest_sha256
            or projection.source_snapshot_id != snapshot.manifest_identity_sha256
            or projection.cohort_id != snapshot.cohort_id
            or projection.decision_date != snapshot.decision_date.isoformat()
            or source_view._manifest_sha256 != snapshot.manifest_sha256
            or source_view._manifest_identity_sha256 != snapshot.manifest_identity_sha256
            or source_view._loaded_decision_date != snapshot.decision_date.isoformat()
        ):
            return None
        code = str(stock_code or "").strip()
        row = self._screen_rows_by_code.get(code)
        condition_keys = tuple(count.key for count in projection.method_counts)
        if (
            not code
            or code not in snapshot.stock_snapshots
            or code not in projection.published_stock_codes
            or row is None
            or row.stock_code != code
            or row.cohort_id != projection.cohort_id
            or row.decision_date != projection.decision_date
            or row.source_snapshot_id != projection.source_snapshot_id
            or row.source_snapshot_hash != projection.source_snapshot_hash
            or row.condition_keys != condition_keys
            or row.combine_mode != "AND"
        ):
            return None
        member = next(
            (candidate for candidate in projection.members if candidate.stock_code == code),
            None,
        )
        if member is None or (member.data_date or "") != row.data_date:
            return None
        context_builder = getattr(source_view.service, "context_for_stock", None)
        if not callable(context_builder):
            return None
        try:
            context = context_builder(row, stock_name="")
        except Exception:
            return None
        if (
            type(context) is not ResearchStockContextDTO
            or context.stock_code != code
            or context.decision_date != row.decision_date
            or context.data_date != row.data_date
            or context.source_snapshot_id != projection.source_snapshot_id
            or context.source_snapshot_hash != projection.source_snapshot_hash
            or context.source_kind != "daily_market_research_snapshot"
            or context.daily_snapshot_cohort_id != projection.cohort_id
            or context.daily_snapshot_condition_keys != ",".join(condition_keys)
            or context.daily_snapshot_combine_mode != "AND"
            or not context.daily_snapshot_root
        ):
            return None
        try:
            expected_root = Path(source_view.service.snapshot_root).expanduser().resolve()
            if (
                Path(row.snapshot_root).expanduser().resolve() != expected_root
                or Path(context.daily_snapshot_root).expanduser().resolve() != expected_root
            ):
                return None
        except (AttributeError, OSError, TypeError, ValueError):
            return None
        return replace(
            context,
            source_label="市場探索／研究母體盤勢成員",
            source_workspace="market_explore",
        )

    def _selected_member_code(self) -> str:
        selected = self.members_table.selectionModel().selectedRows()
        if len(selected) != 1:
            return ""
        row = selected[0].row()
        item = self.members_table.item(row, 0)
        if item is None or self.members_table.isRowHidden(row):
            return ""
        return str(item.data(Qt.ItemDataRole.UserRole) or "")

    def _sync_research_selected_button(self) -> None:
        button = getattr(self, "research_selected_button", None)
        if button is None:
            return
        code = self._selected_member_code()
        button.setEnabled(self._research_context_for_member(code) is not None)
        self._render_selected_member_detail()
        self.selected_member_detail_group.setVisible(bool(code) and self.projection is not None)

    def _render_selected_member_detail(self) -> None:
        """顯示目前成員在同一快照保存的條件原值。"""

        projection = self.projection
        code = self._selected_member_code()
        self.selected_member_detail_label.setToolTip("")
        if type(projection) is not DailyMarketCohortProjection or not code:
            self.selected_member_detail_label.setText("選取一列以查看條件與原因。")
            return
        member = next(
            (
                candidate for candidate in projection.members
                if candidate.stock_code == code
            ),
            None,
        )
        if type(member) is not DailyMarketCohortMember:
            self.selected_member_detail_label.setText(
                "所選列不在目前已驗證的母體快照；固定條件觀察未知。"
            )
            return

        relations = {
            "above": "高於",
            "below": "低於",
            "equal": "相等",
            "unknown": "未知",
        }
        conditions = {condition.key: condition for condition in member.conditions}
        lines = [f"{member.stock_code}  ·  行情日 {member.data_date or '未知'}"]
        provenance = []
        for key, label in _METHOD_LABELS.items():
            if key == "close_above_bbands30_upper" and key not in conditions:
                continue
            condition = conditions.get(key)
            if condition is None:
                lines.append(f"{label}  ·  未知")
                continue
            state = str(condition.state or "unknown")
            relation = str(condition.relation or "unknown")
            state_label = _STATE_LABELS.get(state, "未知")
            relation_label = relations.get(relation, "未知")
            reason = str(condition.reason or "").strip()
            result = f"{label}  ·  {state_label}"
            if state == "no_match" and relation in {"below", "equal"}:
                result += f"（收盤價{relation_label}門檻）"
            lines.append(result)
            if reason:
                lines.append(reason)
            elif state == "unknown":
                lines.append("此條件缺少可判定資料。")
            unknown_reason = str(condition.unknown_reason or "").strip()
            provenance.append(f"{condition.method_id}｜{state}｜{relation}")
            if unknown_reason:
                provenance.append(f"未知原因：{unknown_reason}")
        self.selected_member_detail_label.setText("\n".join(lines))
        self.selected_member_detail_label.setToolTip("\n".join(provenance))

    def open_selected_member_research(self) -> bool:
        """Open the selected published member using its exact source row."""

        context = self._research_context_for_member(self._selected_member_code())
        if context is None:
            self.status_label.setText(
                "所選成員不屬於目前已驗證快照，或來源已變動；未開啟個股研究。"
            )
            self.status_label.show()
            self._sync_research_selected_button()
            return False
        self.stockResearchRequested.emit(context)
        self.status_label.setText(
            f"已開啟 {context.stock_code} 個股研究；來源固定於目前研究母體快照。"
        )
        self.status_label.show()
        return True

    def restore_member_selection(self, context: object) -> bool:
        """Restore a member only while its entire source context still matches."""

        if type(context) is not ResearchStockContextDTO:
            return False
        expected = self._research_context_for_member(context.stock_code)
        if expected != context:
            return False
        for row in range(self.members_table.rowCount()):
            item = self.members_table.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == context.stock_code:
                if self.members_table.isRowHidden(row):
                    with QSignalBlocker(self.member_search), QSignalBlocker(self.condition_filter):
                        self.member_search.clear()
                        self.condition_filter.setCurrentIndex(self.condition_filter.findData("all"))
                    self._apply_member_filters()
                self.members_table.selectRow(row)
                rect = self.members_table.visualItemRect(item)
                content = self.page_scroll_area.widget()
                y = self.members_table.viewport().mapTo(content, QPoint(0, rect.center().y())).y()
                self.page_scroll_area.ensureVisible(0, y, 0, rect.height() // 2 + 6)
                return True
        return False

    def accept_original_ranking(self, ranking: object) -> None:
        snapshot = self._snapshot
        if snapshot is None or not ranking_matches_snapshot(
            snapshot,
            ranking,
            period=str(self.source_view.original_rank_period_combo.currentData() or "day"),
            direction=str(self.source_view.original_rank_direction_combo.currentData() or "strong"),
        ):
            self.clear_original_ranking()
            return
        projection = self.source_view._cohort_projection
        if (
            not isinstance(projection, DailyMarketCohortProjection)
            or projection.original_ranking is not ranking
        ):
            self.clear_original_ranking()
            return
        self.original_ranking = ranking
        self.projection = projection
        self.ranking_label.setText(ranking_summary_text(ranking))
        self.ranking_label.setToolTip(ranking_audit_tooltip(ranking))
        self._render_members_table()

    def clear_original_ranking(self) -> None:
        self.original_ranking = None
        projection = self.source_view._cohort_projection
        if (
            self._snapshot is not None
            and self._snapshot is self.source_view._snapshot
            and isinstance(projection, DailyMarketCohortProjection)
            and projection.original_ranking is None
        ):
            self.projection = projection
        self.ranking_label.setText(ranking_summary_text(None))
        self.ranking_label.setToolTip(
            self.source_view.original_ranking_label.toolTip()
            or self.source_view.original_ranking_label.text()
        )
        self._render_members_table()

    def clear_snapshot(self) -> None:
        self.projection = None
        self._snapshot = None
        self._screen_rows_by_code = {}
        self.original_ranking = None
        self._capability_report = None
        self.capability_button.setEnabled(False)
        self.capability_button.hide()
        self._refresh_capability_audit()
        self._render_method_counts(())
        self._render_members_table()
        self.scope_label.clear()
        self.scope_label.setToolTip("")
        self.identity_label.clear()
        self.identity_label.setToolTip("")
        self.reload_button.setText("讀取最新快照")
        self._place_snapshot_actions(loaded=False)
        self.results.hide()
        self.status_label.hide()
        self.empty_state.title_label.setText("目前沒有可顯示的研究快照")
        reason = (
            self.source_view.status_label.toolTip() or self.source_view.status_label.text()
        ).splitlines()
        self.empty_state.body_label.setText(
            "目前無法核驗此名單的已發布快照。請在上方選擇保存來源，或建立研究快照。\n"
            + (f"原因：{reason[0]}" if reason else "")
        )
        self.empty_state.body_label.setToolTip(
            self.source_view.status_label.toolTip() or self.source_view.status_label.text()
        )
        self.empty_state.show()
        self.source_section_button.setChecked(True)

    def _show_capability_audit(self) -> None:
        """明示查看同一 immutable 來源的已開能力；不重算或開新方法。"""

        snapshot = self._snapshot
        if not isinstance(snapshot, VerifiedDailyMarketSnapshot) or self.projection is None:
            return
        if self._capability_report is None:
            try:
                self._capability_report = project_daily_market_research_capabilities(
                    snapshot, tuple(self._screen_rows_by_code.values()),
                    expected_snapshot_root=getattr(self.source_view.service, "snapshot_root", None),
                )
            except Exception as exc:
                self.status_label.setText(f"快照明細無法顯示：{exc}")
                self.status_label.show()
                return
        if self._capability_dialog is None:
            dialog = QDialog(self)
            dialog.setWindowTitle("已開能力與來源核對")
            dialog.resize(900, 650)
            layout = QVBoxLayout(dialog)
            label = QLabel(
                "此處列出快照保存的條件、名單範圍及資料來源。"
                "請依明細中的可得時間與成本欄位判讀。"
            )
            label.setWordWrap(True)
            layout.addWidget(label)
            tabs = QTabWidget(dialog)
            self._capability_table = QTableWidget(0, 7, tabs)
            self._capability_table.setHorizontalHeaderLabels(
                ["已開項目", "字段／單位", "暖機", "缺值", "可得性", "版本", "成本／來源"]
            )
            self._capability_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            apply_financial_table_style(self._capability_table)
            tabs.addTab(self._capability_table, "已開能力矩陣")
            self._capability_text = QPlainTextEdit(dialog)
            self._capability_text.setReadOnly(True)
            tabs.addTab(self._capability_text, "逐股與完整來源明細")
            layout.addWidget(tabs)
            self._capability_dialog = dialog
        self._refresh_capability_audit()
        self._capability_dialog.show()

    def _refresh_capability_audit(self) -> None:
        if self._capability_text is None:
            return
        report = self._capability_report
        to_dict = getattr(report, "to_dict", None)
        if not callable(to_dict):
            self._capability_text.setPlainText("來源已失效；請重新核對同一研究來源。")
            if self._capability_table is not None:
                self._capability_table.setRowCount(0)
            return
        payload = to_dict()
        self._capability_text.setPlainText(json.dumps(payload, ensure_ascii=False, indent=2))
        table = self._capability_table
        if table is None:
            return
        catalog = payload.get("catalog", {})
        entries = tuple(catalog.get("features", ())) + tuple(catalog.get("methods", ()))
        table.setRowCount(len(entries))
        for index, entry in enumerate(entries):
            field = entry.get("field", "未知")
            fields = ", ".join(field) if isinstance(field, list) else str(field)
            warmup = entry.get("warmup", {})
            count = warmup.get("required_observation_count")
            warmup_text = (
                "不需暖機" if warmup.get("state") == "not_required"
                else f"{count} 筆；依保存前綴" if count is not None
                else "沿輸入欄位暖機"
            )
            source = entry.get("source", {})
            source_text = str(source.get("source_table") or ", ".join(source.get("input_fields", ())) or "詳見來源明細")
            values = (
                str(entry.get("key", "未知")), f"{fields}\n{entry.get('unit', '未知')}",
                warmup_text, "未知；不補值", "官方時點未知", str(entry.get("version", "未知")),
                f"量測成本未知\n{source_text}",
            )
            detail = json.dumps(entry, ensure_ascii=False, indent=2)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(detail)
                table.setItem(index, column, item)
        table.resizeColumnsToContents()
        table.resizeRowsToContents()
