"""完整已保存 H20 母體的研究列表與 exact 返回；主工作區由中央接線。"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from PySide6.QtCore import QSignalBlocker, QRect, QSize, Qt, Signal
from PySide6.QtGui import QCloseEvent, QColor, QPainter, QPen, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QComboBox, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from app_module.recommendation.personal_h20_research_cohort import (
    PersonalH20ResearchCohort, PersonalH20ResearchRow, PersonalH20ResearchSelection,
    sort_personal_h20_research_rows,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.comparison_evidence_panel import compact_comparison_audit
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel


class _H20PredictionDistributionBar(QWidget):
    """呈現目前已載入列的四類整數預測分布；未知獨立保留。"""

    _CATEGORIES = (
        ("positive", "正預測", MIDNIGHT_ANALYST.status_error),
        ("zero", "零", MIDNIGHT_ANALYST.border),
        ("negative", "負預測", MIDNIGHT_ANALYST.status_success),
        ("unknown", "未知", MIDNIGHT_ANALYST.text_muted),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.counts: dict[str, int] = {key: 0 for key, _label, _color in self._CATEGORIES}
        self.setObjectName("personalH20PredictionDistributionBar")
        self.setAccessibleName("H20 預測方向分布")
        self.setMinimumHeight(18)
        self.setMaximumHeight(20)
        self.setMinimumWidth(0)
        self.hide()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API name.
        return QSize(360, 18)

    def set_counts(self, counts: dict[str, int]) -> None:
        self.counts = {key: max(0, counts.get(key, 0)) for key, _label, _color in self._CATEGORIES}
        description = "；".join(
            f"{label}{self.counts[key]} 列" for key, label, _color in self._CATEGORIES
        )
        self.setAccessibleDescription(description)
        self.setToolTip(description)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt callback name.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bar = self.rect().adjusted(1, 1, -1, -1)
        painter.fillRect(bar, QColor(MIDNIGHT_ANALYST.surface_2))
        total = sum(self.counts.values())
        if total <= 0 or bar.width() <= 0:
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1))
            painter.drawRect(bar)
            return
        remaining = bar.width()
        x = bar.left()
        visible_categories = [item for item in self._CATEGORIES if self.counts[item[0]] > 0]
        for index, (key, _label, color) in enumerate(visible_categories):
            count = self.counts[key]
            width = remaining if index == len(visible_categories) - 1 else bar.width() * count // total
            if count > 0 and width > 0:
                painter.fillRect(QRect(x, bar.top(), width, bar.height()), QColor(color))
            x += width
            remaining -= width
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1))
        painter.drawRect(bar)


class PersonalH20ResearchWidget(QWidget):
    researchRequested = Signal(object)
    bookmarkRequested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cohort: PersonalH20ResearchCohort | None = None
        self._closing = False
        self._bookmark_busy = False
        self._selected_identity: PersonalH20ResearchSelection | None = None
        self._compact = False

        header_card = QFrame(self)
        header_card.setObjectName("personalH20HeaderCard")
        header_card.setStyleSheet(
            f"QFrame#personalH20HeaderCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        header_layout = QVBoxLayout(header_card)
        header_layout.setContentsMargins(10, 6, 10, 6)
        header_layout.setSpacing(4)

        # 固定置頂邊界宣告：明示模型身分、樣本截止日、成熟度與僅供研究（未扣成本）
        self.boundary_banner = QFrame(header_card)
        self.boundary_banner.setObjectName("personalH20BoundaryBanner")
        self.boundary_banner.setStyleSheet(
            f"QFrame#personalH20BoundaryBanner {{ background: {MIDNIGHT_ANALYST.status_warning_bg}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.warning}; border-radius: {MIDNIGHT_ANALYST.radius_sm}px; }}"
        )
        boundary_layout = QHBoxLayout(self.boundary_banner)
        boundary_layout.setContentsMargins(10, 5, 10, 5)
        boundary_layout.setSpacing(8)
        self.boundary_label = QLabel(
            "模型身分：個人版 H20（尚未載入批次）｜樣本截止日：未知｜成熟度：效果尚未成熟、未證實成本後優勢｜僅供研究（未扣成本）",
            self.boundary_banner,
        )
        self.boundary_label.setObjectName("personalH20BoundaryLabel")
        self.boundary_label.setWordWrap(True)
        self.boundary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.warning}; font-size: 9pt; font-weight: 700; border: none; background: transparent;"
        )
        boundary_layout.addWidget(self.boundary_label, 1)
        header_layout.addWidget(self.boundary_banner)

        self.summary_label = QLabel("請讀取明確指定的原保存 H20 manifest。")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700;"
        )
        header_layout.addWidget(self.summary_label)

        self.limit_label = QLabel(
            "H20｜20 日未扣成本模型預測分布；非勝率或實際報酬。"
        )
        self.limit_label.setToolTip(
            "H20 是未扣成本的 20 交易日模型毛報酬預測。\n"
            "效果尚未成熟；成本後有效性未證明。高預測不代表值得買，不授自動交易。"
        )
        self.limit_label.setWordWrap(True)
        self.limit_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.warning}; font-size: 12px;"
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
            "保存批次與來源身分", collapsed=True, parent=self
        )
        compact_comparison_audit(self.scope_section)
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
        self.scope_verification = QLabel()
        self.scope_verification.setWordWrap(True)
        self.scope_verification.setTextFormat(Qt.TextFormat.PlainText)
        self.scope_verification.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.scope_verification.hide()
        self.scope_section.content_layout.addWidget(self.scope_verification)
        header_layout.addWidget(self.scope_section)

        # 中段：左側全寬排序表 + 右側選中個股核驗檢視卡
        self._body_split = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._body_split.setSpacing(10)

        left_card = self._table_card = QFrame(self)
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
        self.sort_combo = QComboBox(left_card)
        for label, field, descending in (
            ("毛報酬由高到低", "gross_return_bp", True), ("毛報酬由低到高", "gross_return_bp", False),
            ("來源日由新到舊", "source_date", True), ("來源日由舊到新", "source_date", False),
            ("特徵截至由新到舊", "feature_as_of_date", True), ("特徵截至由舊到新", "feature_as_of_date", False),
        ):
            self.sort_combo.addItem(label, (field, descending))
        self.sort_combo.setAccessibleName("H20 保存名單排序")
        self.sort_combo.setToolTip("依原保存的預測基點或日期排序，未知列固定置底。")
        self.search_edit = QLineEdit(left_card)
        self.search_edit.setPlaceholderText("代號或名稱")
        self.search_edit.setClearButtonEnabled(True)
        self.status_filter = QComboBox(left_card)
        self.status_filter.setAccessibleName("H20 來源核驗狀態篩選")
        for label, status in (("全部狀態", ""), ("原預測已核", "available"), ("僅未知", "unknown")):
            self.status_filter.addItem(label, status)
        sort_row.addWidget(self.search_edit, 1)
        sort_row.addWidget(self.status_filter)
        sort_row.addWidget(self.sort_combo)
        left_layout.addLayout(sort_row)
        self.filtered_notice = QLabel(left_card)
        self.filtered_notice.setWordWrap(True)
        self.filtered_notice.hide()
        left_layout.addWidget(self.filtered_notice)
        self.distribution_summary = QLabel("讀取保存母體後顯示預測分布。", left_card)
        self.distribution_summary.setObjectName("personalH20PredictionDistributionSummary")
        self.distribution_summary.setWordWrap(True)
        self.distribution_summary.setToolTip(
            "正預測以紅色、零為中性、負預測以綠色、未知以灰色獨立顯示；未知不計入零。"
        )
        self.distribution_summary.setVisible(False)
        left_layout.addWidget(self.distribution_summary)
        self.distribution_bar = _H20PredictionDistributionBar(left_card)
        left_layout.addWidget(self.distribution_bar)
        self.compact_unknown_reason = QLabel(left_card)
        self.compact_unknown_reason.setTextFormat(Qt.TextFormat.PlainText)
        self.compact_unknown_reason.setWordWrap(True)
        self.compact_unknown_reason.setStyleSheet(f"color: {MIDNIGHT_ANALYST.warning};")
        self.compact_unknown_reason.hide()
        left_layout.addWidget(self.compact_unknown_reason)

        self.table = QTableWidget(0, 8, left_card)
        self.table.setHorizontalHeaderLabels(
            ["股票", "毛報酬 (bp)", "預測毛報酬", "核驗狀態", "決策日", "來源日", "特徵截至", "原因"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSortingEnabled(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.setMinimumHeight(158)
        self.table.setAlternatingRowColors(True)
        widths = (106, 86, 88, 82, 86, 86, 86, 150)
        for column, width in enumerate(widths):
            self.table.setColumnWidth(column, width)
        left_layout.addWidget(self.table, 1)

        right_card = self._inspector_card = QFrame(self)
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

        self.selected_summary = QLabel(right_card)
        self.selected_summary.setObjectName("personalH20SelectedSummary")
        self.selected_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.selected_summary.setWordWrap(True)
        self.selected_summary.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 10px; font-size: 10.5pt;"
        )
        right_layout.addWidget(self.selected_summary)

        detail_heading = QLabel("原始核驗與來源明細", right_card)
        detail_heading.setProperty("role", "section-title")
        right_layout.addWidget(detail_heading)
        self.diagnostic_text = QPlainTextEdit(right_card)
        self.diagnostic_text.setObjectName("personalH20RowDiagnostic")
        self.diagnostic_text.setReadOnly(True)
        self.diagnostic_text.setPlaceholderText("於左側點選一列股票，查看完整來源核驗狀態、預測數值與缺失前置條件。")
        self.diagnostic_text.setMaximumBlockCount(80)
        self.diagnostic_text.setMinimumHeight(126)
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
        left_card.hide()
        right_card.hide()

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

        self.empty_guide_card = QFrame(self)
        self.empty_guide_card.setObjectName("personalH20EmptyGuideCard")
        self.empty_guide_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.empty_guide_card.setStyleSheet(
            f"QFrame#personalH20EmptyGuideCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        guide_layout = QVBoxLayout(self.empty_guide_card)
        guide_layout.setContentsMargins(12, 10, 12, 10)
        guide_layout.setSpacing(4)
        guide_title = QLabel("使用說明與來源前置條件", self.empty_guide_card)
        guide_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 700;"
        )
        guide_body = QLabel(
            "1. 確認本機已設定 H20 安全副本目錄，並備妥該批次的 manifest 與預測名單。\n"
            "2. 點選「重讀已保存名單」核對並載入固定批次。請依狀態提示排查目錄或來源核驗問題。\n"
            "3. 載入後可依預測毛報酬、來源日排序，或點選個股開啟詳情與收藏該次來源身份。",
            self.empty_guide_card,
        )
        guide_body.setWordWrap(True)
        guide_body.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt;")
        guide_layout.addWidget(guide_title)
        guide_layout.addWidget(guide_body)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)
        layout.addWidget(header_card, 0)
        layout.addWidget(self.empty_guide_card, 0)
        layout.addLayout(self._body_split, 1)
        self._empty_bottom_spacer = QWidget(self)
        self._empty_bottom_spacer.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        layout.addWidget(self._empty_bottom_spacer, 1)

        widget_policy = self.sizePolicy()
        widget_policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        self.setSizePolicy(widget_policy)
        self.setMinimumWidth(0)
        self.sort_combo.currentIndexChanged.connect(self._render)
        self.status_filter.currentIndexChanged.connect(self._render)
        self.search_edit.textChanged.connect(self._render)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.itemDoubleClicked.connect(self._request_item)
        self.research_button.clicked.connect(self._request_current)
        self.bookmark_button.clicked.connect(self._request_bookmark)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        compact = self.width() < 780
        if compact != self._compact:
            self._compact = compact
            self._body_split.setDirection(
                QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight
            )
            self.compact_unknown_reason.setVisible(compact and bool(self.compact_unknown_reason.text()))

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
        self._selected_identity = None
        available = sum(row.status == "available" for row in cohort.rows)
        manifest_id = cohort.manifest_sha256.removeprefix("sha256:")[:12]
        self.summary_label.setText(
            f"{cohort.decision_date}｜可研究 {available} 列｜未知 {len(cohort.symbols) - available} 列（不代表全市場）"
        )
        feature_cutoffs = sorted({r.feature_as_of_date for r in cohort.rows if r.feature_as_of_date})
        cutoff_text = feature_cutoffs[-1] if feature_cutoffs else (cohort.decision_date or "未知")
        self.boundary_label.setText(
            f"模型身分：{cohort.candidate_id}（{cohort.cycle_id}）｜樣本截止日：{cutoff_text}｜成熟度：效果未成熟、未扣成本驗證｜僅供研究（未扣成本）"
        )
        if hasattr(self, "_empty_bottom_spacer"):
            self._empty_bottom_spacer.hide()
        cycle = cohort.cycle_id if len(cohort.cycle_id) <= 24 else f"{cohort.cycle_id[:19]}…"
        self.scope_section.title_label.setText(f"鎖定批次 {cycle} · {manifest_id}")
        scope = (
            f"模型 {cohort.candidate_id}｜cycle {cohort.cycle_id}\n"
            f"contract {cohort.contract_hash}\nmanifest {cohort.manifest_path}\nraw pin {cohort.manifest_sha256}"
        )
        self.summary_label.setToolTip(scope)
        self.scope_text.setPlainText(scope)
        self.scope_verification.hide()
        self._render()
        self.distribution_summary.show()
        self.distribution_bar.show()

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
        if hasattr(self, "empty_guide_card"):
            self.empty_guide_card.hide()
        identity = self._selected_identity
        field, descending = self.sort_combo.currentData()
        if field == "gross_return_bp":
            rows = sort_personal_h20_research_rows(self._cohort, descending=descending)
        else:
            dated: list[tuple[date, PersonalH20ResearchRow]] = []
            unknown: list[PersonalH20ResearchRow] = []
            for row in self._cohort.rows:
                raw = getattr(row, field)
                if row.status == "available" and raw:
                    try:
                        dated.append((date.fromisoformat(raw), row))
                        continue
                    except ValueError:
                        pass
                unknown.append(row)
            rows = tuple(row for _, row in sorted(dated, key=lambda item: item[0], reverse=descending)) + tuple(unknown)
        query = self.search_edit.text().strip().casefold()
        status = self.status_filter.currentData()
        rows = tuple(
            row for row in rows
            if (not status or row.status == status)
            and (not query or query in row.symbol.casefold() or query in (row.stock_name or "").casefold())
        )
        self._render_prediction_distribution(rows)
        with QSignalBlocker(self.table):
            self.table.clearContents()
            self.table.setCurrentItem(None)
            self.table.setRowCount(len(rows))
            for index, row in enumerate(rows):
                self._render_row(index, row)
            restored = self._select_visible(identity) if identity is not None else False
        self._selection_changed()
        self._table_card.show()
        self.table.setVisible(bool(rows))
        self.filtered_notice.setText(
            "目前篩選無符合的股票。" if not rows
            else f"已顯示 {len(rows)}／{len(self._cohort.rows)} 股"
        )
        if identity is not None and not restored:
            self.filtered_notice.setText(f"原選取 {identity.symbol} 暫時隱藏｜{self.filtered_notice.text()}")
        self.filtered_notice.setVisible(not rows or bool(query or status))

    def _render_prediction_distribution(
        self, rows: tuple[PersonalH20ResearchRow, ...]
    ) -> None:
        counts = {key: 0 for key, _label, _color in _H20PredictionDistributionBar._CATEGORIES}
        for row in rows:
            value = row.gross_return_bp
            if row.status != "available" or type(value) is not int:
                counts["unknown"] += 1
            elif value > 0:
                counts["positive"] += 1
            elif value < 0:
                counts["negative"] += 1
            else:
                counts["zero"] += 1
        self.distribution_bar.set_counts(counts)
        filtered = bool(self.search_edit.text().strip() or self.status_filter.currentData())
        scope = "篩選後" if filtered else "全母體"
        total = len(self._cohort.rows) if self._cohort is not None else 0
        if rows:
            details = "｜".join(
                f"{label} {counts[key]}" for key, label, _color in _H20PredictionDistributionBar._CATEGORIES
            )
            text = f"20 日未扣成本模型預測分布（{scope} {len(rows)}／{total} 列）｜{details}"
        else:
            text = f"20 日未扣成本模型預測分布（篩選後 0／{total} 列）｜目前沒有符合列；未知不計入零。"
        self.distribution_summary.setText(text)
        self.distribution_summary.setAccessibleName(text)

    def _render_row(self, index: int, row: PersonalH20ResearchRow) -> None:
        bp_text = str(row.gross_return_bp) if row.gross_return_bp is not None else "—"
        pct_text, pct_color = self._format_bp_percent(row.gross_return_bp)
        status_text = "可核原預測" if row.status == "available" else "未知"
        identity = self._selection(row)
        values = (
            self._stock_label(row), bp_text, pct_text, status_text, row.decision_date,
            row.source_date or "未知", row.feature_as_of_date or "未知", row.reason,
        )
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setData(Qt.ItemDataRole.UserRole, identity)
            item.setData(Qt.ItemDataRole.UserRole + 1, row)
            if column in {1, 2}:
                item.setForeground(QColor(pct_color))
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setToolTip(
                f"sample {row.sample_id}\nprediction {row.prediction_id}\n"
                f"capture {row.capture_path}\nraw {row.capture_sha256}\n"
                f"完整原因：{row.reason or '原 reader 未提供文字原因'}"
            )
            self.table.setItem(index, column, item)

    @staticmethod
    def _stock_label(row: PersonalH20ResearchRow) -> str:
        return f"{row.symbol} {row.stock_name}" if row.stock_name else row.symbol

    def _accepted(self, selection: object) -> bool:
        return (not self._closing and self._cohort is not None
            and isinstance(selection, PersonalH20ResearchSelection)
            and any(row.status == "available" and self._selection(row) == selection for row in self._cohort.rows))

    def restore_selection(self, selection: PersonalH20ResearchSelection) -> bool:
        if not self._accepted(selection):
            self._selected_identity = None
            self.table.setCurrentItem(None)
            self.table.clearSelection()
            self._selection_changed()
            return False
        self._selected_identity = selection
        if not self._select_visible(selection):
            # 精確返回個股時讓原列可見；一般篩選則保留目前顯示條件。
            with QSignalBlocker(self.search_edit), QSignalBlocker(self.status_filter):
                self.search_edit.clear()
                self.status_filter.setCurrentIndex(0)
            self._render()
        return bool(self.table.selectedItems())

    def _select_visible(self, selection: PersonalH20ResearchSelection) -> bool:
        for index in range(self.table.rowCount()):
            item = self.table.item(index, 0)
            if item.data(Qt.ItemDataRole.UserRole) == selection:
                self.table.setCurrentItem(item)
                self.table.selectRow(index)
                self.table.scrollToItem(item)
                return True
        return False

    def _selection_changed(self) -> None:
        selected = self.table.selectedItems()
        current = self.table.currentItem()
        row_index = (
            current.row() if current is not None else selected[0].row()
        ) if selected else -1
        item = self.table.item(row_index, 0) if row_index >= 0 else None
        self._inspector_card.setVisible(item is not None)
        if item is not None:
            self._selected_identity = item.data(Qt.ItemDataRole.UserRole)
        self.research_button.setEnabled(bool(selected) and item is not None
            and self._accepted(item.data(Qt.ItemDataRole.UserRole)))
        self.bookmark_button.setEnabled(self.research_button.isEnabled() and not self._bookmark_busy)
        row = item.data(Qt.ItemDataRole.UserRole + 1) if item is not None else None
        if isinstance(row, PersonalH20ResearchRow):
            percent, _color = self._format_bp_percent(row.gross_return_bp)
            verified = "原保存預測已核驗" if row.status == "available" else "未知，研究操作停用"
            self.selected_summary.setText(
                f"{self._stock_label(row)}  ·  {verified}\n"
                f"20 日預測毛報酬 {percent}（未扣成本）\n"
                f"決策日 {row.decision_date}  ·  來源日 {row.source_date or '未知'}"
                f"  ·  特徵截至 {row.feature_as_of_date or '未知'}"
            )
        else:
            self.selected_summary.clear()
        reason = (
            f"{row.symbol} 未知｜{row.reason or '原來源未提供原因'}"
            if isinstance(row, PersonalH20ResearchRow) and row.status == "unknown" else ""
        )
        self.compact_unknown_reason.setText(reason)
        self.compact_unknown_reason.setVisible(self._compact and bool(reason))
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
            f"股票：{PersonalH20ResearchWidget._stock_label(row)}",
            f"狀態：{'原保存預測已核驗' if row.status == 'available' else '未知；研究操作停用'}",
            f"原因：{row.reason or 'reader 未提供文字原因。'}",
            f"20 日模型預測毛報酬：{pct_text}",
            f"決策日：{row.decision_date} ｜ 來源日：{row.source_date or '未知'} ｜ 特徵截至：{row.feature_as_of_date or '未知'}",
        ]
        if row.status == "unknown":
            lines.extend((
                "",
                "研究按鈕維持停用，直到這列以原 manifest 與原 capture pin 通過核驗。",
                "修復前置條件：依上方原因恢復原來源、設定或檔案後重讀同一保存版本（保持原 SHA），不可改指最新 cycle 或重算值替代。",
            ))
            prefix = "current-observed immutable path is outside approved research roots:"
            if row.reason.startswith(prefix):
                field = row.reason[len(prefix):].strip() or "原始來源路徑"
                lines.extend((
                    "",
                    f"來源定位：原 capture 所 pin 的 {field} 不在目前核准研究來源根內，或無法依目前路徑設定解析。",
                    "具體前置條件：讓該保存版本的原檔在核准 current-observed research root 下可讀，並維持 capture 內記錄的原 SHA。",
                ))
        else:
            lines.extend(("", "研究操作只沿此列精確保存的原預測下鑽；自然結果仍須另外核驗。"))
        lines.extend((
            "",
            "--- 來源身分明細 ---",
            f"sample：{row.sample_id}",
            f"prediction：{row.prediction_id}",
            f"原 capture：{row.capture_path}",
            f"capture SHA：{row.capture_sha256}",
        ))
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
