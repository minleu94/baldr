"""RecommendationView 結果表格、詳情理由區與空狀態區塊建構器。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableView,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.layout_helpers import ensure_visible_rows
from ui_qt.widgets.decision_continuity_controls import (
    PersonalRecommendationChoiceControlsWidget,
)
from ui_qt.widgets.table_style import apply_financial_table_style


def build_result_splitter_section(self: Any, panel: QWidget, layout: QVBoxLayout) -> None:
    """建立結果表格、推薦理由詳情區與個人化選擇控制項。"""

    from ui_qt.views.recommendation_view import (
        _RecommendationReasonText,
        _RecommendationResultsTableView,
    )

    # 使用分割器來控制表格和詳情的比例
    result_splitter = QSplitter(Qt.Vertical)
    result_splitter.setChildrenCollapsible(False)
    result_splitter.setHandleWidth(12)
    self.result_splitter = result_splitter

    # 結果表格
    self.results_table = _RecommendationResultsTableView()
    apply_financial_table_style(self.results_table)
    self.results_table.setMinimumWidth(0)
    self.results_table.setSizePolicy(
        QSizePolicy.Expanding,
        QSizePolicy.Expanding,
    )
    self.results_table.setSortingEnabled(True)
    self.results_table.horizontalHeader().setStretchLastSection(True)
    # 設置選擇模式為單行選擇
    self.results_table.setSelectionBehavior(QTableView.SelectRows)
    self.results_table.setSelectionMode(QTableView.SingleSelection)
    self.results_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    self.results_table_minimum_height = ensure_visible_rows(
        self.results_table,
        rows=5,
    )

    # 啟用右鍵選單
    self.results_table.setContextMenuPolicy(Qt.CustomContextMenu)
    self.results_table.customContextMenuRequested.connect(self._show_results_table_context_menu)

    result_splitter.addWidget(self.results_table)

    # 詳細信息（推薦理由）
    detail_group = QGroupBox("所選股票判讀")
    self.result_detail_group = detail_group
    detail_group.setMinimumHeight(200)
    detail_layout = QVBoxLayout()
    source_heading_row = QHBoxLayout()
    self.source_heading_layout = source_heading_row
    source_heading = QLabel("來源與資料日期")
    source_heading.setObjectName("recommendationSourceSectionHeading")
    source_heading.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;"
    )
    source_heading_row.addWidget(source_heading)
    source_heading_row.addStretch(1)
    self.company_source_snapshot_details_button = QToolButton()
    self.company_source_snapshot_details_button.setText("查看每日來源詳情")
    self.company_source_snapshot_details_button.setObjectName(
        "recommendationCompanySourceDetailsToggle"
    )
    self.company_source_snapshot_details_button.setAccessibleName(
        "查看所選股票的每日來源詳情"
    )
    self.company_source_snapshot_details_button.setToolTip(
        "查看此推薦結果封存的來源狀態、資料日期與限制；不代表來源資格已通過。hash、列觀察、儲存位置和提示碼可再展開。"
    )
    self.company_source_snapshot_details_button.setCheckable(True)
    self.company_source_snapshot_details_button.setChecked(False)
    self.company_source_snapshot_details_button.setAutoRaise(True)
    self.company_source_snapshot_details_button.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextOnly
    )
    self.company_source_snapshot_details_button.toggled.connect(
        self._set_company_source_details_expanded
    )
    source_heading_row.addWidget(self.company_source_snapshot_details_button)
    self.current_fundamental_lineage_button = QToolButton()
    self.current_fundamental_lineage_button.setText("本次基本面資料診斷")
    self.current_fundamental_lineage_button.setObjectName(
        "recommendationFundamentalLineageToggle"
    )
    self.current_fundamental_lineage_button.setAccessibleName(
        "展開本次推薦的月營收與財報來源診斷"
    )
    self.current_fundamental_lineage_button.setToolTip(
        "查看本次推薦封存的基本面輸入、來源品質與診斷；只供核對，不會改變分數、門檻或候選資格。"
    )
    self.current_fundamental_lineage_button.setCheckable(True)
    self.current_fundamental_lineage_button.setChecked(False)
    self.current_fundamental_lineage_button.setAutoRaise(True)
    self.current_fundamental_lineage_button.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextOnly
    )
    self.current_fundamental_lineage_button.toggled.connect(
        self._set_current_fundamental_lineage_expanded
    )
    self.current_fundamental_lineage_button.hide()
    source_heading_row.addWidget(self.current_fundamental_lineage_button)
    detail_layout.addLayout(source_heading_row)
    self.company_source_summary_label = QLabel(
        "選取一列後，這裡顯示該股票的來源核驗狀態。"
    )
    self.company_source_summary_label.setObjectName(
        "recommendationCompanySourceSummary"
    )
    self.company_source_summary_label.setWordWrap(True)
    self.company_source_summary_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    self.company_source_summary_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; "
        f"background-color: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        "border-radius: 5px; padding: 6px 9px;"
    )
    detail_layout.addWidget(self.company_source_summary_label)
    self.company_source_snapshot_label = QTextBrowser()
    self.company_source_snapshot_label.setObjectName(
        "recommendationCompanySourceSnapshot"
    )
    self.company_source_snapshot_label.setReadOnly(True)
    self.company_source_snapshot_label.setOpenLinks(False)
    self.company_source_snapshot_label.setOpenExternalLinks(False)
    self.company_source_snapshot_label.setPlainText(
        "分類來源：尚未有本次推薦的封存來源快照。"
    )
    self.company_source_snapshot_label.setAccessibleName(
        "推薦結果來源核對詳情"
    )
    self.company_source_snapshot_label.setStyleSheet(
        f"QTextBrowser#recommendationCompanySourceSnapshot {{ "
        f"background: {MIDNIGHT_ANALYST.surface_2}; "
        f"color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        ""
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; "
        "padding: 6px; }"
    )
    self.company_source_snapshot_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    self.company_source_snapshot_label.setMaximumHeight(420)
    self.company_source_snapshot_label.hide()
    self.company_source_snapshot_scroll = self.company_source_snapshot_label
    self.company_source_snapshot_scroll.setObjectName(
        "recommendationCompanySourceDetails"
    )
    detail_layout.addWidget(self.company_source_snapshot_label)
    self.current_fundamental_lineage_label = QTextBrowser()
    self.current_fundamental_lineage_label.setObjectName(
        "recommendationFundamentalLineageDetails"
    )
    self.current_fundamental_lineage_label.setReadOnly(True)
    self.current_fundamental_lineage_label.setOpenLinks(False)
    self.current_fundamental_lineage_label.setOpenExternalLinks(False)
    self.current_fundamental_lineage_label.setAccessibleName(
        "本次月營收與財報來源診斷詳情"
    )
    self.current_fundamental_lineage_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    self.current_fundamental_lineage_label.setMaximumHeight(320)
    self.current_fundamental_lineage_label.setStyleSheet(
        f"QTextBrowser#recommendationFundamentalLineageDetails {{ "
        f"background: {MIDNIGHT_ANALYST.surface_2}; "
        f"color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        ""
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 6px; }}"
    )
    self.current_fundamental_lineage_label.hide()
    detail_layout.addWidget(self.current_fundamental_lineage_label)
    self.company_source_technical_details_button = QToolButton()
    self.company_source_technical_details_button.setText("查看技術追溯欄位")
    self.company_source_technical_details_button.setObjectName(
        "recommendationCompanySourceTechnicalDetailsToggle"
    )
    self.company_source_technical_details_button.setAccessibleName(
        "查看每日來源的技術追溯欄位"
    )
    self.company_source_technical_details_button.setToolTip(
        "展開原始 hash、資料列觀察、儲存定位與來源提示碼；這些欄位供追查，不代表來源資格已通過。"
    )
    self.company_source_technical_details_button.setCheckable(True)
    self.company_source_technical_details_button.setChecked(False)
    self.company_source_technical_details_button.setAutoRaise(True)
    self.company_source_technical_details_button.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextOnly
    )
    self.company_source_technical_details_button.toggled.connect(
        self._set_company_source_technical_details_expanded
    )
    self.company_source_technical_details_button.hide()
    detail_layout.addWidget(self.company_source_technical_details_button)
    self.company_source_technical_label = QTextBrowser()
    self.company_source_technical_label.setObjectName(
        "recommendationCompanySourceTechnicalDetails"
    )
    self.company_source_technical_label.setReadOnly(True)
    self.company_source_technical_label.setOpenLinks(False)
    self.company_source_technical_label.setOpenExternalLinks(False)
    self.company_source_technical_label.setAccessibleName(
        "每日來源技術追溯欄位"
    )
    self.company_source_technical_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    self.company_source_technical_label.setMaximumHeight(260)
    self.company_source_technical_label.setStyleSheet(
        f"QTextBrowser#recommendationCompanySourceTechnicalDetails {{ "
        f"background: {MIDNIGHT_ANALYST.surface_2}; "
        f"color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        ""
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 6px; }}"
    )
    self.company_source_technical_label.hide()
    detail_layout.addWidget(self.company_source_technical_label)
    reason_heading_row = QHBoxLayout()
    self.reason_heading_layout = reason_heading_row
    reason_heading = QLabel("推薦理由與限制")
    reason_heading.setObjectName("recommendationReasonSectionHeading")
    reason_heading.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;"
    )
    reason_heading_row.addWidget(reason_heading)
    reason_heading_row.addStretch(1)
    self.detail_expand_button = QToolButton()
    self.detail_expand_button.setText("展開推薦理由")
    self.detail_expand_button.setObjectName("recommendationReasonExpand")
    self.detail_expand_button.setCheckable(True)
    self.detail_expand_button.setAutoRaise(True)
    self.detail_expand_button.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextOnly
    )
    self.detail_expand_button.setAccessibleName("展開推薦理由與限制全文")
    reason_heading_row.addWidget(self.detail_expand_button)
    detail_layout.addLayout(reason_heading_row)
    self.detail_text = _RecommendationReasonText()
    self.detail_text.setReadOnly(True)
    self.detail_text.setMinimumHeight(140)
    self.detail_text.setPlaceholderText("選取推薦結果後，這裡會顯示分數拆解、策略傾向與風險提示。")
    detail_layout.addWidget(self.detail_text)
    self.detail_expand_button.toggled.connect(self._set_recommendation_reason_expanded)
    detail_group.setLayout(detail_layout)
    detail_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    result_splitter.addWidget(detail_group)

    # 設置分割器比例（上面70%，下面30%）
    result_splitter.setStretchFactor(0, 5)
    result_splitter.setStretchFactor(1, 2)
    result_splitter.setSizes([700, 300])
    self.empty_result_state_widget = QWidget()
    empty_state_layout = QVBoxLayout(self.empty_result_state_widget)
    empty_state_layout.setContentsMargins(12, 9, 12, 9)
    empty_state_layout.setSpacing(4)
    empty_state_title = QLabel(_RecommendationResultsTableView.EMPTY_TITLE)
    empty_state_title.setObjectName("recommendationEmptyResultTitle")
    empty_state_title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 600;"
    )
    empty_state_layout.addWidget(empty_state_title)
    empty_state_body = QLabel(_RecommendationResultsTableView.EMPTY_BODY)
    empty_state_body.setObjectName("recommendationEmptyResultBody")
    empty_state_body.setWordWrap(True)
    empty_state_body.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary};"
    )
    empty_state_layout.addWidget(empty_state_body)
    self.empty_result_state_widget.setAccessibleName("推薦結果空狀態")
    self.empty_result_state_widget.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        ""
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
    )
    self._reserve_recommendation_table_rows()
    self._fit_compact_saved_result_splitter()

    # 主要操作緊接狀態摘要，讓選列後不必跨過整個理由區才可開啟個股；
    # 結果與理由接在操作列後，個人評估等工具留在其後。
    result_status_index = layout.indexOf(self.result_status_label)
    layout.insertWidget(result_status_index + 2, self.empty_result_state_widget)
    layout.insertWidget(result_status_index + 3, result_splitter)

    self.personal_choice_controls = PersonalRecommendationChoiceControlsWidget(
        parent=panel
    )
    self.personal_choice_controls.choiceRequested.connect(
        self._request_personal_recommendation_choice
    )
    self.personal_choice_controls.retryRequested.connect(
        self._retry_personal_recommendation_choice
    )
    layout.addWidget(self.personal_choice_controls)

    # 注意：表格選擇事件將在設置模型後連接（在 _on_recommendation_finished 中）
