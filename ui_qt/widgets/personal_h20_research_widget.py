"""完整已保存 H20 母體的研究列表與 exact 返回；主工作區由中央接線。"""
from __future__ import annotations

from decimal import Decimal

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QColor, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QComboBox, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from app_module.recommendation.personal_h20_research_cohort import (
    PersonalH20ResearchCohort, PersonalH20ResearchRow, PersonalH20ResearchSelection,
    sort_personal_h20_research_rows,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel


class PersonalH20ResearchWidget(QWidget):
    researchRequested = Signal(object)
    bookmarkRequested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cohort: PersonalH20ResearchCohort | None = None
        self._closing = False
        self._bookmark_busy = False

        header_card = QFrame(self)
        header_card.setObjectName("personalH20HeaderCard")
        header_card.setStyleSheet(
            f"QFrame#personalH20HeaderCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        header_layout = QVBoxLayout(header_card)
        header_layout.setContentsMargins(12, 10, 12, 10)
        header_layout.setSpacing(6)

        self.summary_label = QLabel("請讀取明確指定的原保存 H20 manifest。")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700;"
        )
        header_layout.addWidget(self.summary_label)

        self.limit_label = QLabel(
            "H20 gross 是未扣成本的20交易日模型預測毛報酬，不是勝率或機率，也不是實際報酬。\n"
            "效果尚未成熟；成本後有效性未證明。高預測不代表值得買，不授自動交易。"
        )
        self.limit_label.setWordWrap(True)
        self.limit_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.warning}; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-left: 4px solid {MIDNIGHT_ANALYST.warning}; "
            "border-radius: 5px; padding: 6px 10px; font-size: 9pt;"
        )
        header_layout.addWidget(self.limit_label)

        self.error_detail_heading = QLabel("本次核驗錯誤明細（完整文字，可選取複製）")
        self.error_detail_heading.setWordWrap(True)
        self.error_detail_heading.setVisible(False)
        self.error_detail = QPlainTextEdit()
        self.error_detail.setObjectName("personalH20ErrorDetail")
        self.error_detail.setAccessibleName("H20 保存名單核驗錯誤完整內容，可選取複製")
        self.error_detail.setReadOnly(True)
        self.error_detail.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.error_detail.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.error_detail.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.error_detail.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.error_detail.setMinimumHeight(80)
        self.error_detail.setVisible(False)
        header_layout.addWidget(self.error_detail_heading)
        header_layout.addWidget(self.error_detail)

        self.scope_section = CollapsibleSectionPanel(
            "來源身份與 SHA256 指紋（點擊展開檢視或複製）", collapsed=True, parent=self
        )
        self.scope_heading = QLabel("來源身份（完整內容，可選取複製）")
        self.scope_heading.setWordWrap(True)
        self.scope_text = QPlainTextEdit("尚無已核保存母體")
        self.scope_text.setObjectName("personalH20ScopeIdentity")
        self.scope_text.setAccessibleName("來源身份，完整原文，可選取複製")
        self.scope_heading.setBuddy(self.scope_text)
        self.scope_text.setReadOnly(True)
        self.scope_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.scope_text.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.scope_text.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scope_text.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scope_text.setMinimumHeight(76)
        self.scope_section.content_layout.addWidget(self.scope_heading)
        self.scope_section.content_layout.addWidget(self.scope_text)
        header_layout.addWidget(self.scope_section)

        # 中段：左側全寬排序表 + 右側選中個股核驗檢視卡
        self._body_split = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._body_split.setSpacing(10)

        left_card = QFrame(self)
        left_card.setObjectName("personalH20TableCard")
        left_card.setStyleSheet(
            f"QFrame#personalH20TableCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(8)

        sort_row = QHBoxLayout()
        sort_row.setSpacing(8)
        sort_label = QLabel("排序方向：", left_card)
        self.sort_combo = QComboBox(left_card)
        self.sort_combo.addItems(["預測毛報酬由高到低", "預測毛報酬由低到高"])
        direction_legend = QLabel("紅正／綠負（僅為模型 20 日未扣成本預測）", left_card)
        direction_legend.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt;")
        sort_row.addWidget(sort_label)
        sort_row.addWidget(self.sort_combo)
        sort_row.addStretch(1)
        sort_row.addWidget(direction_legend)
        left_layout.addLayout(sort_row)

        self.table = QTableWidget(0, 8, left_card)
        self.table.setHorizontalHeaderLabels(
            ["股票", "H20 毛報酬（bp）", "換算 20 日毛報酬（未扣成本預測）", "狀態", "決策日", "來源日", "特徵截至", "原因"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSortingEnabled(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.setAlternatingRowColors(True)
        left_layout.addWidget(self.table, 1)

        right_card = QFrame(self)
        right_card.setObjectName("personalH20InspectorCard")
        right_card.setStyleSheet(
            f"QFrame#personalH20InspectorCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(12, 10, 12, 10)
        right_layout.setSpacing(8)
        inspector_title = QLabel("選股預測核驗與缺失原因", right_card)
        inspector_title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700;")
        right_layout.addWidget(inspector_title)

        self.diagnostic_text = QPlainTextEdit(right_card)
        self.diagnostic_text.setObjectName("personalH20RowDiagnostic")
        self.diagnostic_text.setReadOnly(True)
        self.diagnostic_text.setPlaceholderText("於左側點選一列股票，查看完整來源核驗狀態、預測數值與缺失前置條件。")
        self.diagnostic_text.setMaximumBlockCount(80)
        right_layout.addWidget(self.diagnostic_text, 1)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        self.research_button = QPushButton("研究選取股票", right_card)
        self.research_button.setProperty("variant", "primary")
        self.research_button.setEnabled(False)
        self.bookmark_button = QPushButton("收藏原保存 H20 研究", right_card)
        self.bookmark_button.setProperty("variant", "secondary")
        self.bookmark_button.setAccessibleName("收藏所選原保存 H20 研究")
        self.bookmark_button.setEnabled(False)
        actions_row.addWidget(self.research_button)
        actions_row.addWidget(self.bookmark_button)
        actions_row.addStretch(1)
        right_layout.addLayout(actions_row)

        self.bookmark_status_label = QLabel("收藏只保存此版本的來源身份；不保存交易建議或重算預測。", right_card)
        self.bookmark_status_label.setWordWrap(True)
        self.bookmark_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt;")
        right_layout.addWidget(self.bookmark_status_label)

        self._body_split.addWidget(left_card, 3)
        self._body_split.addWidget(right_card, 2)

        for label in (
            self.summary_label,
            self.error_detail_heading,
            self.scope_heading,
            self.limit_label,
            self.bookmark_status_label,
        ):
            label_policy = label.sizePolicy()
            label_policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
            label.setSizePolicy(label_policy)
            label.setMinimumWidth(0)
        for text_edit in (self.error_detail, self.scope_text, self.diagnostic_text):
            policy = text_edit.sizePolicy()
            policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
            text_edit.setSizePolicy(policy)
            text_edit.setMinimumWidth(0)
        self.table.setMinimumWidth(0)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table_policy = self.table.sizePolicy()
        table_policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        self.table.setSizePolicy(table_policy)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        layout.addWidget(header_card, 0)
        layout.addLayout(self._body_split, 1)

        widget_policy = self.sizePolicy()
        widget_policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        self.setSizePolicy(widget_policy)
        self.setMinimumWidth(0)
        self.sort_combo.currentIndexChanged.connect(self._render)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.itemDoubleClicked.connect(self._request_item)
        self.research_button.clicked.connect(self._request_current)
        self.bookmark_button.clicked.connect(self._request_bookmark)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._body_split.setDirection(
            QBoxLayout.Direction.TopToBottom if self.width() < 860 else QBoxLayout.Direction.LeftToRight
        )

    def clear_error_summary_text(self) -> None:
        """清除舊錯誤並隱藏明細，避免一般狀態留下空白區域。"""

        self.error_detail.clear()
        self.error_detail_heading.setVisible(False)
        self.error_detail.setVisible(False)

    def set_error_summary_text(self, full_text: str, short_text: str) -> None:
        """保留原完整摘要文字，分開呈現短狀態與可複製錯誤明細。"""

        if type(full_text) is not str or type(short_text) is not str or not full_text.startswith(short_text):
            raise ValueError("personal_h20_error_summary_prefix_invalid")
        detail = full_text[len(short_text):]
        self.summary_label.setText(short_text)
        self.error_detail.setPlainText(detail)
        visible = bool(detail)
        self.error_detail_heading.setVisible(visible)
        self.error_detail.setVisible(visible)

    def set_cohort(self, cohort: PersonalH20ResearchCohort) -> None:
        if self._closing:
            return
        self.clear_error_summary_text()
        # 本 widget 無 background reader；中央須先核其 worker generation，再送此同步 API。
        if (not isinstance(cohort, PersonalH20ResearchCohort)
                or not 1 <= len(cohort.symbols) <= 50
                or tuple(sorted(row.symbol for row in cohort.rows)) != cohort.symbols
                or len(set(cohort.symbols)) != len(cohort.symbols)
                or any(row.decision_date != cohort.decision_date for row in cohort.rows)):
            raise ValueError("personal_h20_research_widget_complete_cohort_required")
        sort_personal_h20_research_rows(cohort)
        self._cohort = cohort
        self.summary_label.setText(
            f"已保存 H20 研究母體：{len(cohort.symbols)} 股｜決策日 {cohort.decision_date}"
            f"｜模型 {cohort.candidate_id}｜排序僅涵蓋此原 manifest 成員，缺件保留未知（不代表全市場）。"
        )
        self.scope_text.setPlainText(
            f"模型 {cohort.candidate_id}｜cycle {cohort.cycle_id}\n"
            f"contract {cohort.contract_hash}\nmanifest {cohort.manifest_path}\nraw pin {cohort.manifest_sha256}"
        )
        self._render()

    def _selection(self, row: PersonalH20ResearchRow) -> PersonalH20ResearchSelection:
        assert self._cohort is not None
        cohort = self._cohort
        return PersonalH20ResearchSelection(cohort.manifest_sha256, cohort.candidate_id,
            cohort.contract_hash, cohort.cycle_id, row.symbol, row.sample_id,
            row.prediction_id, row.capture_sha256)

    @staticmethod
    def _format_bp_percent(bp: int | None) -> tuple[str, str]:
        if bp is None or isinstance(bp, bool):
            return "未知（不補0）", MIDNIGHT_ANALYST.text_muted
        pct = Decimal(bp).scaleb(-2)
        color = (
            MIDNIGHT_ANALYST.market_up if bp > 0
            else MIDNIGHT_ANALYST.market_down if bp < 0
            else MIDNIGHT_ANALYST.market_flat
        )
        arrow = "▲ " if bp > 0 else "▼ " if bp < 0 else ""
        return f"{arrow}{pct:+.2f}%", color

    def _render(self, *_args: object) -> None:
        if self._closing or self._cohort is None:
            return
        self.table.clearSelection()
        self.diagnostic_text.clear()
        rows = sort_personal_h20_research_rows(self._cohort, descending=self.sort_combo.currentIndex() == 0)
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            bp_text = str(row.gross_return_bp) if row.gross_return_bp is not None else "—"
            pct_text, pct_color = self._format_bp_percent(row.gross_return_bp)
            status_text = "可核原預測" if row.status == "available" else "未知"
            values = (
                row.symbol, bp_text, pct_text, status_text, row.decision_date,
                row.source_date or "未知", row.feature_as_of_date or "未知", row.reason,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, self._selection(row))
                item.setData(Qt.ItemDataRole.UserRole + 1, row)
                if column == 2:
                    item.setForeground(QColor(pct_color))
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                elif column == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                item.setToolTip(
                    f"sample {row.sample_id}\nprediction {row.prediction_id}\n"
                    f"capture {row.capture_path}\nraw {row.capture_sha256}\n"
                    f"完整原因：{row.reason or '原 reader 未提供文字原因'}"
                )
                self.table.setItem(index, column, item)
        self.table.resizeColumnsToContents()
        self.table.setCurrentItem(None)
        self.research_button.setEnabled(False)
        self.bookmark_button.setEnabled(False)

    def _accepted(self, selection: object) -> bool:
        return (not self._closing and self._cohort is not None
            and isinstance(selection, PersonalH20ResearchSelection)
            and any(row.status == "available" and self._selection(row) == selection for row in self._cohort.rows))

    def restore_selection(self, selection: PersonalH20ResearchSelection) -> bool:
        self.table.clearSelection()
        self.table.setCurrentItem(None)
        if not self._accepted(selection):
            self.research_button.setEnabled(False)
            self.bookmark_button.setEnabled(False)
            return False
        for index in range(self.table.rowCount()):
            item = self.table.item(index, 0)
            if item.data(Qt.ItemDataRole.UserRole) == selection:
                self.table.setCurrentItem(item)
                self.table.selectRow(index)
                return True
        return False

    def _selection_changed(self) -> None:
        selected = self.table.selectedItems()
        current = self.table.currentItem()
        row_index = (
            current.row() if current is not None else selected[0].row()
        ) if selected else -1
        item = self.table.item(row_index, 0) if row_index >= 0 else None
        self.research_button.setEnabled(bool(selected) and item is not None
            and self._accepted(item.data(Qt.ItemDataRole.UserRole)))
        self.bookmark_button.setEnabled(self.research_button.isEnabled() and not self._bookmark_busy)
        row = item.data(Qt.ItemDataRole.UserRole + 1) if item is not None else None
        self.diagnostic_text.setPlainText(
            self._row_diagnostic(row) if isinstance(row, PersonalH20ResearchRow) else ""
        )

    @staticmethod
    def _row_diagnostic(row: PersonalH20ResearchRow) -> str:
        """呈現可複製的原保存 reader 原因與修復前置條件。"""
        pct_text = (
            f"{Decimal(row.gross_return_bp).scaleb(-2):+.2f}%（{row.gross_return_bp} bp；未扣成本模型預測，非實際報酬或勝率）"
            if row.gross_return_bp is not None and not isinstance(row.gross_return_bp, bool)
            else "未知（不以 0 填補）"
        )
        lines = [
            f"股票：{row.symbol}",
            f"狀態：{'原保存預測已核驗' if row.status == 'available' else '未知；研究操作停用'}",
            f"20 日模型預測毛報酬：{pct_text}",
            f"決策日：{row.decision_date}",
            f"來源日：{row.source_date or '未知'}",
            f"特徵截至：{row.feature_as_of_date or '未知'}",
            f"sample：{row.sample_id}",
            f"prediction：{row.prediction_id}",
            f"原 capture：{row.capture_path}",
            f"capture SHA：{row.capture_sha256}",
            "",
            "原保存來源核驗原因：",
            row.reason or "reader 未提供文字原因。",
        ]
        if row.status == "unknown":
            lines.extend((
                "",
                "研究按鈕維持停用，直到這列以原 manifest 與原 capture pin 通過核驗。",
                "修復前置條件：依上方完整原因修復或恢復它指出的原來源、設定或檔案；重讀同一保存版本並保持原 SHA。不可改指最新 cycle、借其他股票或重算值替代。",
            ))
            prefix = "current-observed immutable path is outside approved research roots:"
            if row.reason.startswith(prefix):
                field = row.reason[len(prefix):].strip() or "原始來源路徑"
                lines.extend((
                    "",
                    f"來源定位：原 capture 所 pin 的 {field} 不在目前核准研究來源根內，或無法依目前路徑設定解析。",
                    "具體前置條件：讓該保存版本的原檔在核准 current-observed research root 下可讀，並維持 capture 內記錄的原 SHA；若使用了不同儲存根，先修正該版本的核准根設定，再讀回原 capture。",
                ))
        else:
            lines.extend(("", "研究操作只沿此列精確保存的原預測下鑽；自然結果仍須另外核驗。"))
        return "\n".join(lines)

    def _request_item(self, item: QTableWidgetItem) -> None:
        selection = item.data(Qt.ItemDataRole.UserRole)
        if self._accepted(selection):
            self.researchRequested.emit(selection)

    def _request_current(self) -> None:
        item = self.table.currentItem()
        if item is None:
            selected = self.table.selectedItems()
            item = self.table.item(selected[0].row(), 0) if selected else None
        if item is not None and self.table.selectedItems():
            self._request_item(item)

    def _request_bookmark(self) -> None:
        if self._bookmark_busy:
            return
        item = self.table.currentItem()
        if item is not None and self.table.selectedItems():
            selection = item.data(Qt.ItemDataRole.UserRole)
            if self._accepted(selection):
                self.bookmarkRequested.emit(selection)

    def set_bookmark_busy(self, busy: bool) -> None:
        self._bookmark_busy = busy
        self._selection_changed()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._closing = True
        self._cohort = None
        self.table.clearSelection()
        self.research_button.setEnabled(False)
        self.bookmark_button.setEnabled(False)
        super().closeEvent(event)
