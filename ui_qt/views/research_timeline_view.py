"""顯示既有研究原文與精確連結的 Forward 成熟度。"""

from __future__ import annotations

from ui_qt.research_display import research_saved_time

from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Protocol

from PySide6.QtCore import QModelIndex, QRect, QSignalBlocker, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from ui_qt.theme import MIDNIGHT_ANALYST

from app_module.dtos.decision_continuity_dtos import DecisionContinuityRevision
from app_module.research_session.session_dtos import ResearchStockContextDTO
from app_module.research_evidence_comparison_dtos import ResearchEvidenceComparison
from app_module.research_timeline_dtos import ResearchTimelineEntry, ResearchTimelineReadResult
from ui_qt.widgets.decision_outcome_journey_widget import (
    DecisionOutcomeJourneyReadPort,
    DecisionOutcomeJourneyWidget,
)
from ui_qt.widgets.empty_state_card import EmptyStateCard
from ui_qt.widgets.layout_helpers import (
    bind_scroll_area_viewport_width,
    create_more_actions_button,
    create_scroll_area,
)
from ui_qt.widgets.page_header import PageHeader
from ui_qt.widgets.outcomes_stats_panel import OutcomesStatsPanel
from ui_qt.widgets.research_evidence_comparison_widget import ResearchEvidenceComparisonWidget
from ui_qt.workers.task_worker import TaskWorker


_KIND_LABELS = {
    "manual": "手動筆記",
    "decision": "研究決定",
    "price": "價格研究",
    "report": "報告判斷",
    "theme": "題材研究",
}


class _TimelineEntryDelegate(QStyledItemDelegate):
    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        if index.column() == 2 and option.text.endswith("（台北）"):
            option.text = option.text[11:16]

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        table = self.parent()
        assert isinstance(table, _DateGroupedTimeline)
        entry_option = QStyleOptionViewItem(option)
        head = table.group_height if index.row() in table.group_days else 0
        tail = table.summary_height if table.isColumnHidden(3) else 0
        entry_option.rect = option.rect.adjusted(0, head, 0, -tail)
        super().paint(painter, entry_option, index)


class _DateGroupedTimeline(QTableWidget):
    """日期分組是一個視覺標頭，原列索引與選取身份保持一對一。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(0, 4, parent)
        self.group_days: dict[int, str] = {}
        self.setItemDelegate(_TimelineEntryDelegate(self))
        self.setShowGrid(False)

    @property
    def group_height(self) -> int:
        return self.fontMetrics().height() + 9

    @property
    def summary_height(self) -> int:
        return self.fontMetrics().height() + 5

    def set_date_groups(self, groups: dict[int, str]) -> None:
        self.group_days = groups
        self._resize_grouped_rows()

    def _resize_grouped_rows(self) -> None:
        for row in range(self.rowCount()):
            height = max(34, self.fontMetrics().height() + 12)
            if row in self.group_days:
                height += self.group_height
            if self.isColumnHidden(3):
                height += self.summary_height
            self.setRowHeight(row, height)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 覆寫
        super().paintEvent(event)
        first = self.rowAt(max(0, event.rect().top()))
        if first < 0:
            return
        painter = QPainter(self.viewport())
        try:
            painter.setClipRect(event.rect())
            width = self.viewport().width()
            for row in range(first, self.rowCount()):
                top = self.rowViewportPosition(row)
                if top > event.rect().bottom():
                    break
                day = self.group_days.get(row)
                if day is not None:
                    painter.save()
                    band = QRect(0, top, width, self.group_height)
                    painter.fillRect(band, QColor(MIDNIGHT_ANALYST.surface_3))
                    painter.fillRect(QRect(0, top, 3, self.group_height), QColor(MIDNIGHT_ANALYST.accent))
                    painter.setPen(QColor(MIDNIGHT_ANALYST.border))
                    painter.drawLine(0, top + self.group_height - 1, width, top + self.group_height - 1)
                    day_font = QFont(painter.font())
                    day_font.setBold(True)
                    painter.setFont(day_font)
                    painter.setPen(QColor(MIDNIGHT_ANALYST.accent))
                    painter.drawText(band.adjusted(10, 0, -8, 0), Qt.AlignVCenter, day)
                    painter.restore()
                summary = self.item(row, 3)
                if self.isColumnHidden(3) and summary is not None:
                    band = QRect(0, top + self.rowHeight(row) - self.summary_height, width, self.summary_height)
                    selected = self.selectionModel()
                    if selected is not None and selected.isRowSelected(row, QModelIndex()):
                        painter.fillRect(band, self.palette().highlight())
                        painter.setPen(self.palette().highlightedText().color())
                    else:
                        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
                    title = self.fontMetrics().elidedText(summary.text(), Qt.ElideRight, max(0, width - 20))
                    painter.drawText(band.adjusted(10, 0, -8, 1), Qt.AlignVCenter, title)
        finally:
            painter.end()


class ResearchTimelineReadPort(Protocol):
    def read(
        self,
        cancel_callback: Callable[[], bool] | None = None,
        *,
        search_query: str = "",
    ) -> ResearchTimelineReadResult: ...


class ResearchTimelineView(QWidget):
    """把原始筆記、保存版本資訊與受限 Forward 旅程放在同一頁。"""

    openOriginalRequested = Signal(object)
    readyToClose = Signal()
    resultReady = Signal(object)
    readUnavailable = Signal(str)
    compareEvidenceRequested = Signal(object)
    paperPrerequisitesRequested = Signal(object)
    returnRequested = Signal()

    def __init__(
        self,
        timeline_service: ResearchTimelineReadPort,
        journey_service: DecisionOutcomeJourneyReadPort | None = None,
        parent: QWidget | None = None,
        *,
        auto_refresh: bool = True,
        db_path: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.timeline_service = timeline_service
        self._generation = 0
        self._entries: tuple[ResearchTimelineEntry, ...] = ()
        self._selected: ResearchTimelineEntry | None = None
        self._selected_identity: tuple[str, str] | None = None
        self._workers: dict[TaskWorker, int] = {}
        self._active_worker: TaskWorker | None = None
        self._closing = False
        self._comparison_loading = False
        self._evidence_comparison_revision = 0
        self.last_result: ResearchTimelineReadResult | None = None
        self._full_history_limited = False
        self._pending_search_query = ""
        self._timeline_layout_mode: tuple[bool, bool, bool, bool] | None = None
        self._db_path = db_path
        self._setup_ui(journey_service)
        if auto_refresh:
            self.refresh()

    def _setup_ui(
        self,
        journey_service: DecisionOutcomeJourneyReadPort | None,
    ) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 3, 8, 3)
        root.setSpacing(4)

        self.page_header = PageHeader(
            "研究紀錄與覆盤",
            "先選來源或輸入股票代號，再選一筆紀錄查看原始判斷與後續結果。",
            info_topic="research_timeline",
            parent=self,
        )
        self.return_button = QPushButton("← 返回來源", self)
        self.return_button.setObjectName("researchTimelineReturnButton")
        self.return_button.setAccessibleName("返回來源工作區")
        self.return_button.setVisible(False)
        self.return_button.clicked.connect(self.returnRequested.emit)
        self.page_header.add_action(self.return_button)
        root.addWidget(self.page_header)

        controls_group = QGroupBox("查找已保存研究紀錄", self)
        controls_group.setObjectName("researchTimelineSearchControls")
        controls = QGridLayout(controls_group)
        controls.setContentsMargins(10, 7, 10, 7)
        controls.setSpacing(6)
        self.source_filter = QComboBox(self)
        self.source_filter.setObjectName("researchTimelineSourceFilter")
        self.source_filter.setAccessibleName("研究時間軸來源篩選")
        self.source_filter.addItem("所有來源", "all")
        for kind, label in _KIND_LABELS.items():
            self.source_filter.addItem(label, kind)
        self.source_filter_label = QLabel("來源", controls_group)
        controls.addWidget(self.source_filter_label, 0, 0)
        controls.addWidget(self.source_filter, 0, 1)
        self.stock_filter = QLineEdit(self)
        self.stock_filter.setClearButtonEnabled(True)
        self.stock_filter.setObjectName("researchTimelineStockFilter")
        self.stock_filter.setPlaceholderText("股票代號或完整 result ID")
        self.stock_filter.setAccessibleName("依股票代號或 result ID 篩選研究紀錄")
        self.stock_filter_label = QLabel("股票／結果 ID", controls_group)
        controls.addWidget(self.stock_filter_label, 0, 2)
        controls.addWidget(self.stock_filter, 0, 3)
        self.refresh_button = QPushButton("重新讀取", self)
        self.refresh_button.setObjectName("researchTimelineRefresh")
        self.refresh_button.setAccessibleName("重新讀取研究時間軸")
        controls.addWidget(self.refresh_button, 0, 4)

        self.search_hint_label = QLabel(
            "研究決定會保留在 Journal，不依賴今日 Advice 清單；貼上完整 result ID 可找回同一筆。",
            self,
        )
        self.search_hint_label.setObjectName("researchTimelineSearchHint")
        self.search_hint_label.setWordWrap(True)
        self.search_hint_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.search_more_button = create_more_actions_button(
            "展開查找說明",
            targets=[self.search_hint_label],
            expanded=False,
            tooltip_collapsed="展開查找說明",
            tooltip_expanded="收合查找說明",
            object_name="researchTimelineSearchMoreButton",
            accessible_name="展開或收合研究時間軸查找說明",
            parent=controls_group,
        )
        controls.addWidget(self.search_more_button, 0, 5)
        self.search_controls_layout = controls
        root.addWidget(controls_group)
        root.addWidget(self.search_hint_label)

        self.status_label = QLabel("正在讀取原始研究紀錄…", self)
        self.status_label.setObjectName("researchTimelineStatus")
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.outcomes_stats_panel = OutcomesStatsPanel(self, db_path=self._db_path)
        root.addWidget(self.outcomes_stats_panel)

        self.splitter = QSplitter(Qt.Horizontal, self)
        self.splitter.setObjectName("researchTimelineSplitter")
        entries_panel = QWidget(self.splitter)
        entries_panel.setMinimumWidth(260)
        entries_layout = QVBoxLayout(entries_panel)
        entries_layout.setContentsMargins(0, 0, 0, 0)
        entries_title = self.entries_heading = QLabel("研究紀錄清單", entries_panel)
        entries_title.setObjectName("researchTimelineEntriesHeading")
        entries_title.setProperty("role", "section-title")
        entries_header = QHBoxLayout()
        entries_header.setContentsMargins(0, 0, 0, 0)
        entries_header.setSpacing(6)
        entries_header.addWidget(entries_title, 0)
        entries_header.addStretch(1)
        self.previous_entry_button = QPushButton("← 上一筆", entries_panel)
        self.previous_entry_button.setObjectName("researchTimelinePrevious")
        self.previous_entry_button.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.previous_entry_button.setMinimumWidth(0)
        self.previous_entry_button.setEnabled(False)
        self.previous_entry_button.setVisible(False)
        self.previous_entry_button.setToolTip("依目前篩選結果移動，不更改研究紀錄。")
        self.previous_entry_button.clicked.connect(lambda: self._step_entry(-1))
        entries_header.addWidget(self.previous_entry_button)
        self.next_entry_button = QPushButton("下一筆 →", entries_panel)
        self.next_entry_button.setObjectName("researchTimelineNext")
        self.next_entry_button.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.next_entry_button.setMinimumWidth(0)
        self.next_entry_button.setEnabled(False)
        self.next_entry_button.setVisible(False)
        self.next_entry_button.setToolTip("依目前篩選結果移動，不更改研究紀錄。")
        self.next_entry_button.clicked.connect(lambda: self._step_entry(1))
        entries_header.addWidget(self.next_entry_button)
        entries_layout.addLayout(entries_header)
        self.entries_table = _DateGroupedTimeline(entries_panel)
        self.entries_table.setObjectName("researchTimelineEntries")
        self.entries_table.setHorizontalHeaderLabels(("來源", "股票", "保存時間", "原文摘要"))
        self.entries_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.entries_table.setSelectionMode(QTableWidget.SingleSelection)
        self.entries_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.entries_table.setAlternatingRowColors(True)
        self.entries_table.setShowGrid(False)
        self.entries_table.verticalHeader().setDefaultSectionSize(40)
        self.entries_table.setAccessibleName("研究紀錄時間軸")
        self.entries_table.verticalHeader().setVisible(False)
        header = self.entries_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.entries_table.setColumnWidth(2, 92)
        header.setStretchLastSection(True)
        entries_layout.addWidget(self.entries_table, 1)
        self.empty_state_card = EmptyStateCard(
            "尚無符合的研究紀錄",
            "請調整上方來源或股票篩選條件，或先於選股／回測頁保存研究結論。",
            action_text="重新讀取",
            parent=entries_panel,
        )
        if self.empty_state_card.action_button is not None:
            self.empty_state_card.action_button.clicked.connect(self._recover_empty_list)
        self.empty_state_card.hide()
        entries_layout.addWidget(self.empty_state_card)
        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(6, 0, 0, 0)
        detail_title = QLabel("所選紀錄與延伸操作", detail)
        detail_title.setObjectName("researchTimelineDetailHeading")
        detail_title.setProperty("role", "section-title")
        detail_layout.addWidget(detail_title)

        # 結構化紀錄標頭主卡（代號徽章 + 來源類型 + 首行結論 + 回訪原版本主按鈕）
        self.detail_header_card = QFrame(detail)
        self.detail_header_card.setObjectName("researchTimelineDetailHeaderCard")
        self.detail_header_card.setStyleSheet(
            f"QFrame#researchTimelineDetailHeaderCard {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        header_vbox = QVBoxLayout(self.detail_header_card)
        header_vbox.setContentsMargins(10, 8, 10, 8)
        header_vbox.setSpacing(6)

        header_top = QHBoxLayout()
        header_top.setSpacing(8)
        self.detail_stock_badge = QLabel("未選取", self.detail_header_card)
        self.detail_stock_badge.setObjectName("researchTimelineDetailStockBadge")
        self.detail_stock_badge.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        header_top.addWidget(self.detail_stock_badge)

        self.detail_source_badge = QLabel("研究紀錄", self.detail_header_card)
        self.detail_source_badge.setObjectName("researchTimelineDetailSourceBadge")
        self.detail_source_badge.setStyleSheet(
            f"font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px;"
            f" border: 1px solid {MIDNIGHT_ANALYST.accent};"
            f" background-color: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.accent};"
        )
        header_top.addWidget(self.detail_source_badge)

        self.detail_headline_label = QLabel("請先從左側研究紀錄清單選取一筆紀錄", self.detail_header_card)
        self.detail_headline_label.setObjectName("researchTimelineDetailHeadline")
        self.detail_headline_label.setWordWrap(True)
        self.detail_headline_label.setStyleSheet(
            f"font-size: 12px; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        header_top.addWidget(self.detail_headline_label, 1)

        self.open_original_button = QPushButton("回訪原版本", self.detail_header_card)
        self.open_original_button.setObjectName("researchTimelineOpenOriginal")
        self.open_original_button.setProperty("variant", "primary")
        self.open_original_button.setAccessibleName("回訪所選筆記保存時的原版本")
        self.open_original_button.setEnabled(False)
        header_top.addWidget(self.open_original_button)
        self.same_stock_button = QPushButton("查同股紀錄", self.detail_header_card)
        self.same_stock_button.setObjectName("researchTimelineSameStock")
        self.same_stock_button.setToolTip("以此股票代號搜尋研究紀錄；保留各筆原始來源。")
        self.same_stock_button.setEnabled(False)
        self.same_stock_button.clicked.connect(self._filter_selected_stock)
        header_vbox.addLayout(header_top)
        same_stock_row = QHBoxLayout()
        same_stock_row.addWidget(self.same_stock_button)
        same_stock_row.addStretch(1)
        header_vbox.addLayout(same_stock_row)

        self.dual_date_row_widget = QWidget(self.detail_header_card)
        self.dual_date_row_widget.setObjectName("researchTimelineDualDateRow")
        self._dual_date_layout = QBoxLayout(QBoxLayout.LeftToRight, self.dual_date_row_widget)
        self._dual_date_layout.setContentsMargins(0, 0, 0, 0)
        self._dual_date_layout.setSpacing(8)
        self.saved_time_badge = QLabel("保存時間：—", self.dual_date_row_widget)
        self.saved_time_badge.setObjectName("researchTimelineSavedTimeBadge")
        self.saved_time_badge.setWordWrap(True)
        self.saved_time_badge.setMinimumWidth(0)
        self.saved_time_badge.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.saved_time_badge.setStyleSheet(
            f"font-size: 11px; font-weight: 600; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background-color: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: 4px; padding: 3px 8px;"
        )
        self.decision_date_badge = QLabel("原決策資料日：—", self.dual_date_row_widget)
        self.decision_date_badge.setObjectName("researchTimelineDecisionDateBadge")
        self.decision_date_badge.setWordWrap(True)
        self.decision_date_badge.setMinimumWidth(0)
        self.decision_date_badge.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.decision_date_badge.setStyleSheet(
            f"font-size: 11px; font-weight: 600; color: {MIDNIGHT_ANALYST.accent}; "
            f"background-color: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: 4px; padding: 3px 8px;"
        )
        self._dual_date_layout.addWidget(self.saved_time_badge, 1)
        self._dual_date_layout.addWidget(self.decision_date_badge, 1)
        header_vbox.addWidget(self.dual_date_row_widget)

        self.detail_label = QLabel("選取一筆研究紀錄", self.detail_header_card)
        self.detail_label.setObjectName("researchTimelineDetailMetadata")
        self.detail_label.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_label.setWordWrap(True)
        self.detail_label.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        header_vbox.addWidget(self.detail_label)

        self.detail_boundary_note = QLabel(
            "歷史保存紀錄｜原文與快照日獨立保存，不自動混入目前即時股價；需對照目前資料請展開下方延伸核對。",
            self.detail_header_card,
        )
        self.detail_boundary_note.setObjectName("researchTimelineBoundaryNote")
        self.detail_boundary_note.setWordWrap(True)
        self.detail_boundary_note.setStyleSheet(
            f"font-size: 10px; color: {MIDNIGHT_ANALYST.text_muted};"
        )
        header_vbox.addWidget(self.detail_boundary_note)
        detail_layout.addWidget(self.detail_header_card)

        content_heading = QLabel("原研究內容與來源依據", detail)
        content_heading.setObjectName("researchTimelineContentHeading")
        content_heading.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        detail_layout.addWidget(content_heading)

        self.original_text = QTextEdit(detail)
        self.original_text.setObjectName("researchTimelineOriginalText")
        self.original_text.setReadOnly(True)
        self.original_text.setMinimumHeight(140)
        self.original_text.setAccessibleName("所選研究紀錄內容（唯讀）")
        detail_layout.addWidget(self.original_text, 1)

        # 後續追蹤與原版本連結雙卡摘要（不展開折疊區即可一目了然）
        self.follow_up_summary_card = QFrame(detail)
        self.follow_up_summary_card.setObjectName("researchTimelineFollowUpSummaryCard")
        self.follow_up_summary_card.setStyleSheet(
            f"QFrame#researchTimelineFollowUpSummaryCard {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        fu_grid = QGridLayout(self.follow_up_summary_card)
        fu_grid.setContentsMargins(10, 6, 10, 6)
        fu_grid.setHorizontalSpacing(12)
        fu_grid.setVerticalSpacing(2)
        fu_t1 = QLabel("後續追蹤狀態（Forward Journey）", self.follow_up_summary_card)
        fu_t1.setStyleSheet(f"font-size: 10px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_muted};")
        self.follow_up_journey_status_label = QLabel("未連結／待選取", self.follow_up_summary_card)
        self.follow_up_journey_status_label.setObjectName("researchTimelineFollowUpJourneyStatus")
        self.follow_up_journey_status_label.setWordWrap(True)
        self.follow_up_journey_status_label.setStyleSheet(f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_primary};")
        fu_t2 = QLabel("原版本與延伸核對關聯", self.follow_up_summary_card)
        fu_t2.setStyleSheet(f"font-size: 10px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_muted};")
        self.follow_up_link_status_label = QLabel("待選取紀錄", self.follow_up_summary_card)
        self.follow_up_link_status_label.setObjectName("researchTimelineFollowUpLinkStatus")
        self.follow_up_link_status_label.setWordWrap(True)
        self.follow_up_link_status_label.setStyleSheet(f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_primary};")
        fu_grid.addWidget(fu_t1, 0, 0)
        fu_grid.addWidget(fu_t2, 0, 1)
        fu_grid.addWidget(self.follow_up_journey_status_label, 1, 0)
        fu_grid.addWidget(self.follow_up_link_status_label, 1, 1)
        fu_grid.setColumnStretch(0, 1)
        fu_grid.setColumnStretch(1, 1)
        # 追蹤摘要固定留在原文上方，長筆記不會把來源與回訪狀態推到視線之外。
        detail_layout.insertWidget(2, self.follow_up_summary_card)
        self.follow_up_toggle = QToolButton(detail)
        self.follow_up_toggle.setObjectName("researchTimelineFollowUpToggle")
        self.follow_up_toggle.setText("展開延伸核對與後續結果")
        self.follow_up_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.follow_up_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.follow_up_toggle.setCheckable(True)
        self.follow_up_toggle.setChecked(False)
        self.follow_up_toggle.setAccessibleName("展開延伸核對與後續結果")
        self.follow_up_toggle.setToolTip(
            "對照目前資料、檢查 Paper 條件或查看已連結的後續結果；不影響原始研究紀錄。"
        )
        detail_layout.addWidget(self.follow_up_toggle)
        self.follow_up_content = QWidget(detail)
        self.follow_up_content.setObjectName("researchTimelineFollowUpContent")
        follow_up_layout = QVBoxLayout(self.follow_up_content)
        follow_up_layout.setContentsMargins(0, 0, 0, 0)
        follow_up_layout.setSpacing(6)
        self.compare_evidence_button = QPushButton("對照目前可讀資料", detail)
        self.compare_evidence_button.setObjectName("researchTimelineCompareEvidence")
        self.compare_evidence_button.setAccessibleName("對照所選紀錄的固定證據與目前可讀資料")
        self.compare_evidence_button.setEnabled(False)
        self.paper_prerequisites_button = QPushButton("檢查 Paper 條件", detail)
        self.paper_prerequisites_button.setObjectName("researchTimelinePaperPrerequisites")
        self.paper_prerequisites_button.setAccessibleName("檢查所選研究紀錄的 Paper 條件")
        self.paper_prerequisites_button.setEnabled(False)
        self.evidence_actions_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self.evidence_actions_layout.addWidget(self.compare_evidence_button)
        self.evidence_actions_layout.addWidget(self.paper_prerequisites_button)
        follow_up_layout.addLayout(self.evidence_actions_layout)
        self.evidence_comparison_widget = ResearchEvidenceComparisonWidget(detail)
        self.evidence_comparison_widget.setMinimumHeight(150)
        follow_up_layout.addWidget(self.evidence_comparison_widget, 1)
        if journey_service is None:
            self.journey_widget = None
            self.journey_placeholder = QLabel("Forward 成熟度需提供既有唯讀 journey reader。", detail)
            self.journey_placeholder.setObjectName("researchTimelineJourneyUnavailable")
            self.journey_placeholder.setWordWrap(True)
            follow_up_layout.addWidget(self.journey_placeholder)
        else:
            self.journey_placeholder = QLabel("選取研究紀錄後可查看已連結的後續結果。", detail)
            self.journey_placeholder.setWordWrap(True)
            follow_up_layout.addWidget(self.journey_placeholder)
            self.journey_widget = DecisionOutcomeJourneyWidget(
                journey_service,
                continuity_controller=None,
                parent=detail,
            )
            self.journey_widget.readyToClose.connect(self._journey_ready_to_close)
            follow_up_layout.addWidget(self.journey_widget, 1)
            self.journey_widget.hide()
        detail_layout.addWidget(self.follow_up_content)
        self.follow_up_content.hide()
        self.splitter.addWidget(entries_panel)
        self.detail_scroll = create_scroll_area(detail, object_name="researchTimelineDetailScroll")
        bind_scroll_area_viewport_width(self.detail_scroll, detail)
        self.detail_scroll.setMinimumWidth(340)
        self.detail_scroll.hide()
        self.splitter.addWidget(self.detail_scroll)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setSizes([380, 620])
        root.addWidget(self.splitter, 1)

        self.source_filter.currentIndexChanged.connect(self._apply_filters)
        self.stock_filter.textChanged.connect(self._stock_filter_changed)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self._search_full_history)
        self.refresh_button.clicked.connect(self.refresh)
        self.entries_table.itemSelectionChanged.connect(self._selection_changed)
        self.open_original_button.clicked.connect(self._open_original)
        self.compare_evidence_button.clicked.connect(self._request_evidence_comparison)
        self.paper_prerequisites_button.clicked.connect(self._request_paper_prerequisites)
        self.follow_up_toggle.toggled.connect(self._set_follow_up_expanded)
        self._apply_responsive_layout()

    def _set_follow_up_expanded(self, expanded: bool) -> None:
        self.follow_up_content.setVisible(expanded)
        self.follow_up_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.follow_up_toggle.setText(
            "收合延伸核對與後續結果" if expanded else "展開延伸核對與後續結果"
        )

    def _apply_responsive_layout(self) -> None:
        narrow_controls = self.width() < 760
        stacked_panels = self.width() < 900
        stacked_actions = self.width() < 600
        compact_list = self.width() < 1120
        mode = (narrow_controls, stacked_panels, stacked_actions, compact_list)
        if self._timeline_layout_mode == mode:
            return
        for widget in (
            self.source_filter_label,
            self.source_filter,
            self.stock_filter_label,
            self.stock_filter,
            self.refresh_button,
            self.search_more_button,
        ):
            self.search_controls_layout.removeWidget(widget)
        for column in range(6):
            self.search_controls_layout.setColumnStretch(column, 0)
        if narrow_controls:
            self.search_controls_layout.addWidget(self.source_filter_label, 0, 0)
            self.search_controls_layout.addWidget(self.source_filter, 0, 1, 1, 3)
            self.search_controls_layout.addWidget(self.stock_filter_label, 1, 0)
            self.search_controls_layout.addWidget(self.stock_filter, 1, 1, 1, 2)
            self.search_controls_layout.addWidget(self.refresh_button, 1, 3)
            self.search_controls_layout.addWidget(self.search_more_button, 0, 4)
            self.search_controls_layout.setColumnStretch(1, 1)
            self.search_controls_layout.setColumnStretch(2, 1)
        else:
            self.search_controls_layout.addWidget(self.source_filter_label, 0, 0)
            self.search_controls_layout.addWidget(self.source_filter, 0, 1)
            self.search_controls_layout.addWidget(self.stock_filter_label, 0, 2)
            self.search_controls_layout.addWidget(self.stock_filter, 0, 3)
            self.search_controls_layout.addWidget(self.refresh_button, 0, 4)
            self.search_controls_layout.addWidget(self.search_more_button, 0, 5)
            self.search_controls_layout.setColumnStretch(3, 1)
        self.splitter.setOrientation(
            Qt.Orientation.Vertical if stacked_panels else Qt.Orientation.Horizontal
        )
        self.evidence_actions_layout.setDirection(
            QBoxLayout.TopToBottom
            if stacked_actions
            else QBoxLayout.LeftToRight
        )
        if hasattr(self, "_dual_date_layout"):
            self._dual_date_layout.setDirection(
                QBoxLayout.TopToBottom if stacked_actions else QBoxLayout.LeftToRight
            )
        if not stacked_panels and self.width() > 0:
            avail = max(self.width(), 900)
            left_w = max(290, min(440, int(avail * 0.38)))
            self.splitter.setSizes([left_w, max(420, avail - left_w)])
        # 詳情面板已完整顯示所選原文；中窄清單保留來源、股票與保存時間，
        # 不讓摘要欄把表格撐出水平捲軸。
        self.entries_table.setColumnHidden(3, compact_list)
        self.entries_table.setColumnWidth(2, 96 if compact_list else 155)
        self.entries_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            if compact_list
            else Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.entries_table._resize_grouped_rows()
        self._timeline_layout_mode = mode

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt覆寫方法
        super().resizeEvent(event)
        self._apply_responsive_layout()

    def refresh(self, *, search_query: str | None = None) -> None:
        if self._closing:
            return
        query = (
            self.stock_filter.text().strip()
            if search_query is None and self._full_history_limited
            else str(search_query or "").strip()
        )
        self._pending_search_query = query
        self._clear_evidence_comparison("重新讀取後需重新選取並對照資料。")
        self.compare_evidence_button.setEnabled(False)
        self.paper_prerequisites_button.setEnabled(False)
        self._generation += 1
        generation = self._generation
        previous = self._active_worker
        if previous is not None and previous.isRunning():
            previous.cancel(cooperative=True, wait=False)
        worker = (
            TaskWorker(self.timeline_service.read, search_query=query)
            if query
            else TaskWorker(self.timeline_service.read)
        )
        self._workers[worker] = generation
        self._active_worker = worker
        self.status_label.setText(
            "正在完整 Journal 歷史中搜尋…" if query else "正在背景讀取既有研究紀錄…"
        )
        # Qt owns these receiver connections and drops queued calls when the view dies.
        queued = Qt.ConnectionType.QueuedConnection
        worker.finished.connect(self._read_completed, queued)
        worker.error.connect(self._read_failed, queued)
        worker.cancelled.connect(self._read_cancelled, queued)
        worker.native_thread_finished.connect(self._worker_finished, queued)
        worker.start()

    @Slot(object)
    def _read_completed(self, result: object) -> None:
        worker = self.sender()
        if isinstance(worker, TaskWorker) and worker in self._workers:
            self._receive(self._workers[worker], result)

    @Slot(str)
    def _read_failed(self, message: str) -> None:
        worker = self.sender()
        if isinstance(worker, TaskWorker) and worker in self._workers:
            self._receive_error(self._workers[worker], message)

    @Slot()
    def _read_cancelled(self) -> None:
        worker = self.sender()
        if isinstance(worker, TaskWorker) and worker in self._workers:
            self._receive_cancelled(self._workers[worker])

    def set_return_available(self, available: bool, label: str = "") -> None:
        """僅在從其他工作區連動進入時顯示返回按鈕；預設隱藏，不干擾一般 journal 使用。"""
        text = str(label or "").strip()
        if available and text:
            elided = self.return_button.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideMiddle, 220
            )
            self.return_button.setText(f"← 返回 {elided}".replace("&", "&&"))
            self.return_button.setToolTip(f"返回：{text}")
        else:
            self.return_button.setText("← 返回來源")
            self.return_button.setToolTip("返回來源頁面與原選取狀態")
        self.return_button.setVisible(bool(available))

    def open_for_stock(self, stock_code: str) -> bool:
        """從其他工作區連動進入時，立即設定股票篩選並套用，不依賴手動 Enter 或防抖延遲。"""
        code = str(stock_code or "").strip().upper()
        if self._closing or not code:
            return False
        self._search_timer.stop()
        all_index = self.source_filter.findData("all")
        with QSignalBlocker(self.source_filter), QSignalBlocker(self.stock_filter):
            if all_index >= 0:
                self.source_filter.setCurrentIndex(all_index)
            self.stock_filter.setText(code)
        self._render_entries()
        self._update_search_status()
        has_reader = callable(getattr(self.timeline_service, "read", None))
        if has_reader and (
            (self.last_result is None and not self._entries)
            or self._full_history_limited
            or (self._pending_search_query and self._pending_search_query != code)
        ):
            self.refresh(search_query=code)
        return True

    def search_result_id(self, result_id: str) -> bool:
        """在研究時間軸以 Advice 的保存結果 ID 篩選／搜尋完整歷史。"""

        query = str(result_id or "").strip()
        if self._closing or not query:
            return False
        decision_index = self.source_filter.findData("decision")
        if decision_index >= 0:
            self.source_filter.setCurrentIndex(decision_index)
        self.stock_filter.setText(query)
        # 跨頁從 Advice 查找時，時間軸可能仍是保存決定之前讀取的舊快照。
        # 精確查找一律重新讀取 Journal，不能只過濾目前記憶體中的清單。
        self._search_timer.stop()
        self.refresh(search_query=query)
        return True

    def _receive(self, generation: int, result: object) -> None:
        if self._closing or generation != self._generation:
            return
        if not isinstance(result, ResearchTimelineReadResult):
            self._receive_error(generation, "timeline reader 回傳無效資料")
            return
        self._entries = result.entries
        self.last_result = result
        if not self._pending_search_query:
            self._full_history_limited = result.limited
            if self._full_history_limited and self.stock_filter.text().strip():
                self._search_timer.start()
        self._render_entries()
        warning = "；".join(result.warnings)
        if result.limited:
            limit_message = (
                "搜尋命中超過 500 筆，顯示最新 500 筆；可用完整 result ID 縮小範圍。"
                if self._pending_search_query
                else "已達 500 筆清單上限；輸入股票代號或 result ID 可搜尋完整 Journal 歷史。"
            )
            warning = limit_message + (" " + warning if warning else "")
        query = self.stock_filter.text().strip()
        visible_count = len(self._filtered_entries())
        read_incomplete = bool(result.warnings)
        if query:
            if self._pending_search_query == query:
                if read_incomplete:
                    message = (
                        f"研究紀錄讀取不完整；目前可讀資料中沒有符合「{query}」的紀錄。"
                        if not self._entries
                        else f"研究紀錄讀取不完整；目前可讀資料中「{query}」找到 {visible_count} 筆。"
                    )
                else:
                    message = (
                        f"完整 Journal 歷史中沒有符合「{query}」的研究紀錄。"
                        if not self._entries
                        else f"完整 Journal 搜尋「{query}」找到 {visible_count} 筆研究紀錄。"
                    )
            elif result.limited:
                message = (
                    f"目前已載入的最新紀錄中，「{query}」符合 {visible_count} 筆；"
                    "正在搜尋完整 Journal 歷史。"
                )
            else:
                if read_incomplete:
                    message = (
                        f"研究紀錄讀取不完整；目前可讀資料中沒有符合「{query}」的資料。"
                        if visible_count == 0
                        else f"研究紀錄讀取不完整；目前可讀資料中「{query}」符合 {visible_count} 筆。"
                    )
                else:
                    message = (
                        f"完整已載入的研究紀錄中沒有符合「{query}」的資料。"
                        if visible_count == 0
                        else f"完整已載入的研究紀錄中，「{query}」符合 {visible_count} 筆。"
                    )
        elif not self._entries:
            message = (
                "研究紀錄讀取不完整，目前沒有可用紀錄；不能判定歷史資料為空。"
                if read_incomplete
                else "目前沒有可查看的研究紀錄。"
            )
        elif read_incomplete:
            message = f"研究紀錄讀取不完整；目前可讀取 {len(self._entries)} 筆。"
        else:
            message = f"已讀取 {len(self._entries)} 筆唯讀研究紀錄。"
        if self._selected is not None and not self._selected.result_id:
            warning = (warning + "；" if warning else "") + (
                "此筆原文未連結保存的推薦結果；後續結果尚無可追蹤來源。"
            )
        self.status_label.setText(message + (" " + warning if warning else ""))
        self.resultReady.emit(result)

    def select_entry(self, entry: ResearchTimelineEntry) -> bool:
        """首頁只可選回同次讀取的原紀錄；舊結果不以同ID新原件替代。"""
        if self._closing or not any(current is entry for current in self._entries):
            return False
        self._selected_identity = (entry.kind, entry.record_id)
        with QSignalBlocker(self.source_filter), QSignalBlocker(self.stock_filter):
            self.source_filter.setCurrentIndex(self.source_filter.findData("all"))
            self.stock_filter.clear()
        self._render_entries()
        return self._selected is entry

    def _receive_error(self, generation: int, message: str) -> None:
        if self._closing or generation != self._generation:
            return
        status = f"讀取失敗；保留原畫面：{message}"
        self.status_label.setText(status)
        selected_is_comparable = (
            self._selected is not None and self._selected.kind != "decision"
        )
        self.compare_evidence_button.setEnabled(selected_is_comparable)
        self.paper_prerequisites_button.setEnabled(selected_is_comparable)
        self.readUnavailable.emit(status)

    def _receive_cancelled(self, generation: int) -> None:
        if not self._closing and generation == self._generation:
            status = "讀取已安全取消；保留目前可用紀錄。"
            self.status_label.setText(status)
            selected_is_comparable = (
                self._selected is not None and self._selected.kind != "decision"
            )
            self.compare_evidence_button.setEnabled(selected_is_comparable)
            self.paper_prerequisites_button.setEnabled(selected_is_comparable)
            self.readUnavailable.emit(status)

    def _render_entries(self) -> None:
        previous = self._selected_identity
        self.entries_table.clearSelection()
        self.entries_table.setRowCount(0)
        visible = self._filtered_entries()
        restore_row = -1
        groups: dict[int, str] = {}
        previous_day = ""
        for row, entry in enumerate(visible):
            self.entries_table.insertRow(row)
            identity = (entry.kind, entry.record_id)
            summary = next((line.strip() for line in entry.text.splitlines() if line.strip()), "原文未提供")
            saved_at = research_saved_time(entry.recorded_at)
            if saved_at.endswith("（台北）"):
                day = saved_at[:10] + "（台北）"
            else:
                try:
                    stamp = datetime.fromisoformat(entry.recorded_at)
                    day = f"{stamp.date().isoformat()}（時區未提供）"
                except (TypeError, ValueError):
                    day = "保存日期未知"
            if day != previous_day:
                groups[row] = day
                previous_day = day
            values = (_KIND_LABELS.get(entry.kind, entry.kind), entry.stock_code, saved_at, summary)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                item.setData(Qt.UserRole, identity)
                if column == 0:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    item.setForeground(QColor(MIDNIGHT_ANALYST.accent))
                elif column == 2:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    item.setForeground(QColor(MIDNIGHT_ANALYST.text_primary))
                self.entries_table.setItem(row, column, item)
            if identity == previous:
                restore_row = row
        self.entries_table.set_date_groups(groups)
        self.entries_heading.setVisible(bool(visible))
        self.previous_entry_button.setVisible(bool(visible))
        self.next_entry_button.setVisible(bool(visible))
        self.entries_table.setVisible(bool(visible))
        self.empty_state_card.setVisible(not bool(visible))
        if not visible:
            if self._has_filters():
                self.empty_state_card.set_content(
                    "沒有符合條件的研究紀錄", "試試其他來源或代號，也可以回到全部來源的最新紀錄。",
                    action_text="清除篩選",
                )
            elif self.last_result is not None and not self.last_result.warnings:
                self.empty_state_card.set_content(
                    "尚未保存研究紀錄", "從「手動筆記與編輯」留下第一筆觀察，或在選股頁保存研究結論後再回來。",
                    action_text="重新讀取",
                )
            else:
                self.empty_state_card.set_content(
                    "目前沒有可顯示的紀錄", "請查看上方的讀取狀態後重試。",
                    action_text="重新讀取",
                )
        if restore_row >= 0:
            self.entries_table.selectRow(restore_row)
            item = self.entries_table.item(restore_row, 0)
            if item is not None:
                self.entries_table.scrollToItem(item)
        elif visible:
            self.entries_table.selectRow(0)
        else:
            self._show_entry(None)

    def _filtered_entries(self) -> tuple[ResearchTimelineEntry, ...]:
        kind = self.source_filter.currentData()
        query = self.stock_filter.text().strip()
        return tuple(
            entry for entry in self._entries
            if (kind == "all" or entry.kind == kind)
            and (
                not query
                or query in entry.stock_code
                or query in entry.result_id
            )
        )

    def _has_filters(self) -> bool:
        return bool(self.stock_filter.text().strip()) or self.source_filter.currentData() != "all"

    def _recover_empty_list(self) -> None:
        if self._has_filters():
            with QSignalBlocker(self.source_filter), QSignalBlocker(self.stock_filter):
                self.source_filter.setCurrentIndex(self.source_filter.findData("all"))
                self.stock_filter.clear()
        self._search_timer.stop()
        self.refresh(search_query="")

    def _apply_filters(self, *_args: object) -> None:
        self._render_entries()
        self._update_search_status()

    def _stock_filter_changed(self, *_args: object) -> None:
        self._render_entries()
        if self._full_history_limited or self._pending_search_query:
            self._update_search_status(searching_full_history=True)
            self._search_timer.start()
        else:
            self._update_search_status()

    def _update_search_status(self, *, searching_full_history: bool = False) -> None:
        """明確區分完整歷史的零符合與清單讀取狀態。"""

        result = self.last_result
        if result is None:
            return
        query = self.stock_filter.text().strip()
        visible_count = len(self._filtered_entries())
        read_incomplete = bool(result.warnings)
        if query:
            if searching_full_history:
                message = (
                    f"目前已載入的最新紀錄中，「{query}」符合 {visible_count} 筆；"
                    "正在搜尋完整 Journal 歷史。"
                )
            elif read_incomplete:
                message = (
                    f"研究紀錄讀取不完整；目前可讀資料中沒有符合「{query}」的資料。"
                    if visible_count == 0
                    else f"研究紀錄讀取不完整；目前可讀資料中「{query}」符合 {visible_count} 筆。"
                )
            else:
                message = (
                    f"完整已載入的研究紀錄中沒有符合「{query}」的資料。"
                    if visible_count == 0
                    else f"完整已載入的研究紀錄中，「{query}」符合 {visible_count} 筆。"
                )
        elif result.limited:
            message = (
                f"已讀取最新 {len(self._entries)} 筆研究紀錄；輸入股票代號或完整 result ID，"
                "可搜尋完整 Journal 歷史。"
            )
        elif self._entries:
            message = (
                f"研究紀錄讀取不完整；目前可讀取 {len(self._entries)} 筆。"
                if read_incomplete
                else f"已讀取完整歷史 {len(self._entries)} 筆研究紀錄。"
            )
        else:
            message = (
                "研究紀錄讀取不完整，目前沒有可用紀錄；不能判定歷史資料為空。"
                if read_incomplete
                else "目前沒有可查看的研究紀錄。"
            )
        warning = "；".join(result.warnings)
        if warning:
            message += " " + warning
        self.status_label.setText(message)

    def _search_full_history(self) -> None:
        if self._closing or not (self._full_history_limited or self._pending_search_query):
            return
        self.refresh(search_query=self.stock_filter.text().strip())

    def _selection_changed(self) -> None:
        row = self.entries_table.currentRow()
        visible = self._filtered_entries()
        self._show_entry(visible[row] if 0 <= row < len(visible) else None)

    def _step_entry(self, delta: int) -> None:
        """依現有篩選順序選取紀錄並保留各筆原始身份。"""
        count = len(self._filtered_entries())
        current = self.entries_table.currentRow()
        target = current + delta
        if 0 <= target < count:
            self.entries_table.setCurrentCell(target, 0)

    def _show_entry(self, entry: ResearchTimelineEntry | None) -> None:
        is_decision = entry is not None and entry.kind == "decision"
        self._clear_evidence_comparison(
            "選取研究紀錄後可對照當時固定證據與目前可讀資料。"
            if entry is None
            else (
                "研究決定歷史是 Journal 中的動作紀錄；沒有可對照的筆記原件。"
                if is_decision
                else "按「對照目前可讀資料」讀取此筆紀錄的雙欄證據。"
            )
        )
        self._selected = entry
        self.same_stock_button.setEnabled(bool(entry is not None and entry.stock_code))
        row = self.entries_table.currentRow()
        count = len(self._filtered_entries())
        self.previous_entry_button.setEnabled(entry is not None and row > 0)
        self.next_entry_button.setEnabled(entry is not None and 0 <= row < count - 1)
        self.detail_scroll.setVisible(entry is not None)
        self._selected_identity = None if entry is None else (entry.kind, entry.record_id)
        self.original_text.setPlainText("" if entry is None else entry.text)
        self.compare_evidence_button.setEnabled(
            entry is not None and entry.kind != "decision" and not self._closing
        )
        self.paper_prerequisites_button.setEnabled(
            entry is not None and entry.kind != "decision" and not self._closing
        )
        if entry is None:
            self.detail_stock_badge.setText("未選取")
            self.detail_source_badge.setText("研究紀錄")
            self.detail_headline_label.setText("請先從左側研究紀錄清單選取一筆紀錄")
            if hasattr(self, "saved_time_badge"):
                self.saved_time_badge.setText("保存時間：—")
                self.decision_date_badge.setText("原決策資料日：—")
            self.detail_label.setText("選取一筆研究紀錄")
            self.open_original_button.setEnabled(False)
            self.follow_up_journey_status_label.setText("待選取紀錄")
            self.follow_up_link_status_label.setText("待選取紀錄")
            if self.journey_widget is not None:
                self.journey_widget.set_context(None)
                self.journey_widget.hide()
            if self.journey_placeholder is not None:
                self.journey_placeholder.setText("選取研究紀錄後可查看已連結的後續結果。")
                self.journey_placeholder.show()
            return
        revision = entry.revision_of or "此筆為修訂根"
        stock = entry.stock_code or "不適用"
        kind_label = _KIND_LABELS.get(entry.kind, entry.kind)
        first_line = next((ln.strip() for ln in (entry.text or "").splitlines() if ln.strip()), "（無內容標題）")
        if len(first_line) > 72:
            first_line = first_line[:71] + "…"
        self.detail_stock_badge.setText(stock)
        self.detail_source_badge.setText(kind_label)
        self.detail_headline_label.setText(first_line)
        data_date = entry.data_date or "原件未提供資料日"
        saved_at_display = research_saved_time(entry.recorded_at) if entry.recorded_at else "未知"
        if hasattr(self, "saved_time_badge"):
            self.saved_time_badge.setText(f"保存時間：{saved_at_display}")
            self.decision_date_badge.setText(f"原決策資料日：{data_date}")
        source_identity = entry.source_identity or "未提供來源 identity"
        displayed_identity = source_identity[:12] + "…" if len(source_identity) == 64 else source_identity
        self.detail_label.setText(
            f"{kind_label}｜{stock}｜保存時間 {entry.recorded_at or '未知'}\n"
            f"來源資料日 {data_date}｜來源版本 {displayed_identity}｜前版 {revision}"
        )
        self.detail_label.setToolTip(f"完整來源版本：{source_identity}")
        can_revisit = entry.kind in {"price", "report", "theme"}
        self.open_original_button.setEnabled(can_revisit)
        if entry.result_id and entry.stock_code and entry.kind != "decision":
            self.follow_up_journey_status_label.setText(f"已記錄結果 ID（{entry.result_id[:18]}）；後續結果待核對")
        elif entry.kind == "decision":
            self.follow_up_journey_status_label.setText("研究決定歷史｜不另綁定後續漲跌結果")
        else:
            self.follow_up_journey_status_label.setText("未提供結果 ID；後續結果狀態未知")
        if can_revisit:
            self.follow_up_link_status_label.setText(f"可回訪原版本（{kind_label}）")
        else:
            self.follow_up_link_status_label.setText("純文字／決定紀錄（無獨立原版本頁面）")
        if entry.kind == "decision" and isinstance(
            entry.reference, DecisionContinuityRevision
        ):
            revision = entry.reference
            identity = revision.decision_identity
            action = _KIND_LABELS.get(entry.kind, entry.kind)
            if hasattr(self, "saved_time_badge"):
                rev_saved = research_saved_time(revision.created_at) if revision.created_at else "未知"
                self.saved_time_badge.setText(f"保存時間：{rev_saved}")
                self.decision_date_badge.setText(f"原決策資料日：{identity.decision_date or '未知'}")
            self.detail_label.setText(
                f"{action}｜{entry.stock_code or '股票未知'}｜保存時間 "
                f"{revision.created_at or '未知'}\n"
                f"決策日 {identity.decision_date or '未知'}｜"
                f"result ID {identity.result_id or '未知'}｜"
                f"來源 snapshot {identity.source_snapshot_id or '未提供'}"
            )
            self.detail_label.setToolTip(
                f"revision ID：{revision.revision_id}\n"
                f"來源 snapshot ID：{identity.source_snapshot_id or '未提供'}\n"
                f"來源 snapshot hash：{identity.source_snapshot_hash or '未提供'}\n"
                f"決策日：{identity.decision_date or '未知'}"
            )
            details = [
                entry.text,
                f"動作：{revision.action}",
                f"股票：{identity.stock_code or '未知'}",
                f"result ID：{identity.result_id or '未知'}",
                f"決策日：{identity.decision_date or '未知'}",
                f"來源 snapshot ID：{identity.source_snapshot_id or '未提供'}",
                f"來源 snapshot hash：{identity.source_snapshot_hash or '未提供'}",
                f"revision ID：{revision.revision_id}",
            ]
            if revision.next_review_at:
                details.append(f"下次檢視：{revision.next_review_at}")
            self.original_text.setPlainText("\n".join(details))
            if self.journey_widget is not None:
                self.journey_widget.set_context(None)
                self.journey_widget.hide()
            if self.journey_placeholder is not None:
                self.journey_placeholder.setText(
                    "此為研究決定歷史；可在此查找，不依賴候選再次出現在 Advice。"
                )
                self.journey_placeholder.show()
            return
        if self.journey_widget is not None:
            if entry.result_id and entry.stock_code:
                self.journey_widget.show()
                if self.journey_placeholder is not None:
                    self.journey_placeholder.hide()
                context = ResearchStockContextDTO(
                    stock_code=entry.stock_code,
                    data_date=entry.data_date,
                    result_id=entry.result_id,
                    source_snapshot_id=entry.source_identity,
                    source_id=entry.source_identity,
                    source_kind=entry.kind,
                    source_label=_KIND_LABELS.get(entry.kind, entry.kind),
                    source_workspace="research_timeline",
                )
                self.journey_widget.set_context(context)
            else:
                self.journey_widget.hide()
                if self.journey_placeholder is not None:
                    self.journey_placeholder.setText("此筆原文未連結保存的推薦結果；後續結果尚無可追蹤來源。")
                    self.journey_placeholder.show()
                self.journey_widget.set_context(
                    ResearchStockContextDTO(stock_code=entry.stock_code or "未知")
                    if entry.stock_code else None
                )

    def _request_evidence_comparison(self) -> None:
        entry = self._selected
        if entry is None or self._closing or self._comparison_loading:
            return
        self._comparison_loading = True
        self._evidence_comparison_revision += 1
        self.compare_evidence_button.setEnabled(False)
        self.evidence_comparison_widget.clear("正在讀取目前可讀資料…")
        self.compareEvidenceRequested.emit(entry)

    def _request_paper_prerequisites(self) -> None:
        """只傳遞目前選取的原件；前置條件讀取由 Main 負責。"""
        entry = self._selected
        if entry is None or self._closing:
            return
        self.paperPrerequisitesRequested.emit(entry)

    def set_evidence_comparison(
        self,
        entry: ResearchTimelineEntry,
        result: ResearchEvidenceComparison,
        *,
        expected_revision: int | None = None,
    ) -> bool:
        """只接受目前仍選取的同一筆原件之比較結果。"""
        if (
            self._closing
            or self._selected is not entry
            or (
                expected_revision is not None
                and expected_revision != self._evidence_comparison_revision
            )
        ):
            return False
        self._comparison_loading = False
        self.evidence_comparison_widget.show_comparison(result)
        self.compare_evidence_button.setEnabled(True)
        return True

    def set_evidence_comparison_error(
        self,
        entry: ResearchTimelineEntry,
        message: str,
        *,
        expected_revision: int | None = None,
    ) -> bool:
        if (
            self._closing
            or self._selected is not entry
            or (
                expected_revision is not None
                and expected_revision != self._evidence_comparison_revision
            )
        ):
            return False
        self._comparison_loading = False
        self.evidence_comparison_widget.clear(f"目前資料對照不可用：{message}")
        self.compare_evidence_button.setEnabled(True)
        return True

    def _clear_evidence_comparison(self, message: str) -> None:
        self._evidence_comparison_revision += 1
        self._comparison_loading = False
        if hasattr(self, "compare_evidence_button"):
            self.compare_evidence_button.setEnabled(self._selected is not None and not self._closing)
        if hasattr(self, "evidence_comparison_widget"):
            self.evidence_comparison_widget.clear(message)

    def invalidate_evidence_comparison(self) -> None:
        """離開頁面即丟棄當次對照；再次返回必須明選重新讀取。"""
        self._clear_evidence_comparison("返回研究紀錄後，請重新對照目前可讀資料。")

    @property
    def evidence_comparison_revision(self) -> int:
        """目前比較請求的唯讀版號，供呼叫端配對非同步回應。"""
        return self._evidence_comparison_revision

    @property
    def selected_entry(self) -> ResearchTimelineEntry | None:
        """目前選取的原始時間軸 entry；供外部讀取，不可直接改寫。"""
        return self._selected

    def capture_view_state(self) -> tuple[ResearchTimelineEntry | None, int]:
        """保留目前選列與捲動位置，供切換輔助頁後返回還原。"""
        return self._selected, self.entries_table.verticalScrollBar().value()

    def restore_view_state(
        self, state: tuple[ResearchTimelineEntry | None, int]
    ) -> bool:
        entry, scroll_position = state
        if entry is None:
            return False
        for row, current in enumerate(self._filtered_entries()):
            if current is entry:
                self.entries_table.setCurrentCell(row, 0)
                self.entries_table.verticalScrollBar().setValue(scroll_position)
                return True
        return False

    def _open_original(self) -> None:
        entry = self._selected
        if entry is not None and entry.kind in {"price", "report", "theme"}:
            self.openOriginalRequested.emit(entry)

    def _filter_selected_stock(self) -> None:
        entry = self._selected
        if entry is not None and entry.stock_code:
            self.source_filter.setCurrentIndex(self.source_filter.findData("all"))
            self.stock_filter.setText(entry.stock_code)

    def request_close(self) -> bool:
        self._closing = True
        self._search_timer.stop()
        self._clear_evidence_comparison("時間軸已關閉；不再套用延遲到達的對照結果。")
        self.paper_prerequisites_button.setEnabled(False)
        self._generation += 1
        workers = [worker for worker in self._workers if worker.isRunning()]
        for worker in workers:
            worker.cancel(cooperative=True, wait=False)
        journey_ready = True
        if self.journey_widget is not None:
            journey_ready = self.journey_widget.request_close()
        if workers or not journey_ready:
            return False
        return True

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt覆寫方法
        if not self.request_close():
            event.ignore()
            return
        super().closeEvent(event)

    def is_busy(self) -> bool:
        return any(worker.isRunning() for worker in self._workers) or bool(
            self.journey_widget is not None and self.journey_widget.is_busy()
        )

    @Slot()
    def _worker_finished(self) -> None:
        worker = self.sender()
        if not isinstance(worker, TaskWorker) or worker not in self._workers:
            return
        del self._workers[worker]
        if self._active_worker is worker:
            self._active_worker = None
        worker.deleteLater()
        if self._closing and not self.is_busy():
            self.readyToClose.emit()

    def _journey_ready_to_close(self) -> None:
        if self._closing and not self.is_busy():
            self.readyToClose.emit()


__all__ = ["ResearchTimelineView"]
