"""個股研究報告「摘要」頁籤外殼與四項摘要卡建構器（無 View 反向依賴）。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app_module.stock_research_report_dtos import (
    StockMetricDTO,
    StockReportSourceDTO,
    StockResearchReportDTO,
)
from ui_qt.status_vocabulary import status_detail
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.stock_research.formatters import (
    _daily_status_text,
    _flow_facet_summary_metrics,
    _latest_monthly_revenue_observation,
    _metric_text,
    _quality_tone,
    _source_frequency_text,
    _summary_facet_quality_tone,
    _summary_metric_payload,
)
from ui_qt.views.stock_research.tab_primitives import label_panel, wrapped_label
from ui_qt.widgets.layout_helpers import ensure_visible_rows
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.widgets.v5_research_summary import V5ResearchSummary


@dataclass
class SummaryShellWidgets:
    """由 build_summary_shell 建立並交回給 View 綁定的摘要頁元件集合。"""

    summary_focus: V5ResearchSummary
    summary_question_group: QGroupBox
    summary_question_grid: QGridLayout
    summary_question_labels: tuple[QLabel, ...]
    summary_questions_toggle: QToolButton
    overview_layout: QBoxLayout
    overview_price_group: QGroupBox
    overview_price_layout: QVBoxLayout
    overview_chart_caption: QLabel
    overview_open_chart_button: QPushButton
    overview_return_label: QLabel
    overview_price_status_label: QLabel
    summary_facets_heading: QLabel
    summary_facets_layout: QGridLayout
    summary_saved_advice_label: QLabel
    personal_h20_price_chart_group: QGroupBox
    personal_h20_price_chart_status: QLabel
    personal_h20_price_table: QTableView
    personal_h20_label: QLabel
    personal_h20_load_button: QPushButton
    market_status_group: QGroupBox
    market_status_label: QLabel
    market_status_evidence_label: QLabel
    official_attention_group: QGroupBox
    official_attention_label: QLabel
    official_attention_evidence_label: QLabel
    summary_limitations_panel: QWidget
    summary_detail_toggle: QPushButton
    summary_detail_group: QGroupBox
    summary_values: dict[str, QLabel]
    summary_limitations_detail_label: QLabel
    summary_source_toggle: QPushButton
    summary_source_group: QGroupBox
    summary_source_trace_label: QLabel
    sources_table: QTableView


def build_summary_shell(
    layout: QVBoxLayout,
    *,
    on_focus_section: Callable[[str], None],
    on_request_personal_h20: Callable[[], None],
    on_toggle_five_questions: Callable[[bool], None],
    on_toggle_summary_details: Callable[[bool], None],
    on_toggle_summary_sources: Callable[[bool], None],
) -> SummaryShellWidgets:
    """建構個股研究摘要頁完整骨架，透過明確回呼與 View 協作。"""

    summary_focus = V5ResearchSummary("研究結論與下一步", compact=False)
    summary_focus.setAccessibleName("個股研究日常摘要")
    summary_focus.setToolTip(
        "摘要只整理報告 DTO 已提供的證據；完整來源、代碼與歷史請開啟進階內容。"
    )
    summary_focus.layout().setSpacing(3)
    summary_focus.layout().setContentsMargins(6, 5, 6, 5)
    for label in (
        summary_focus.conclusion_label,
        summary_focus.evidence_label,
        summary_focus.change_label,
        summary_focus.risk_label,
        summary_focus.sufficiency_label,
        summary_focus.reasons_label,
        summary_focus.next_step_label,
    ):
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9.5pt;")
    for label in (
        summary_focus.evidence_label,
        summary_focus.risk_label,
        summary_focus.change_label,
        summary_focus.sufficiency_label,
    ):
        label.setMinimumWidth(0)
        label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: {MIDNIGHT_ANALYST.radius_sm}px; "
            "padding: 4px 7px; font-size: 9pt;"
        )
    summary_focus.risk_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_sm}px; padding: 4px 7px; font-size: 9pt;"
    )
    summary_focus.conclusion_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_md}px; padding: 6px 9px; font-size: 10.5pt; font-weight: 700;"
    )
    summary_focus.next_step_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.accent_hover}; background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_sm}px; padding: 4px 7px; font-size: 9pt; font-weight: 600;"
    )
    summary_layout = summary_focus.layout()
    for label in (
        summary_focus.evidence_label,
        summary_focus.change_label,
        summary_focus.risk_label,
        summary_focus.sufficiency_label,
        summary_focus.reasons_label,
        summary_focus.next_step_label,
    ):
        summary_layout.removeWidget(label)

    summary_question_group = QGroupBox("五問摘要")
    summary_question_group.setObjectName("stockResearchFiveQuestionEvidence")
    summary_question_group.setStyleSheet(
        "QGroupBox#stockResearchFiveQuestionEvidence { background: transparent; border: none; margin-top: 16px; }"
        f"QGroupBox#stockResearchFiveQuestionEvidence::title {{ left: 0px; padding: 0 4px 0 0; background: transparent; color: {MIDNIGHT_ANALYST.text_secondary}; }}"
    )
    question_grid = QGridLayout(summary_question_group)
    question_grid.setContentsMargins(4, 3, 4, 3)
    question_grid.setHorizontalSpacing(8)
    question_grid.setVerticalSpacing(3)
    question_labels = (
        summary_focus.evidence_label,
        summary_focus.risk_label,
        summary_focus.change_label,
        summary_focus.sufficiency_label,
    )
    summary_layout.addWidget(summary_focus.next_step_label)
    summary_layout.addWidget(summary_question_group)
    summary_layout.addWidget(summary_focus.reasons_label)

    summary_questions_toggle = QToolButton()
    summary_questions_toggle.setObjectName("stockResearchFiveQuestionsToggle")
    summary_questions_toggle.setText("展開五問證據與限制")
    summary_questions_toggle.setAccessibleName("展開完整五問證據與限制")
    summary_questions_toggle.setCheckable(True)
    summary_questions_toggle.setToolTip(
        "卡片內先顯示精簡證據；展開後可閱讀五問的完整證據、變化、風險與限制。"
    )
    summary_questions_toggle.toggled.connect(on_toggle_five_questions)
    summary_focus.layout().addWidget(summary_questions_toggle, 0, Qt.AlignmentFlag.AlignLeft)

    overview_layout = QBoxLayout(QBoxLayout.LeftToRight)
    overview_layout.setSpacing(12)
    overview_price_group = QGroupBox("價格走勢｜本報告價格資料")
    overview_price_group.setObjectName("stockResearchOverviewPrice")
    overview_price_layout = QVBoxLayout(overview_price_group)
    overview_price_layout.setContentsMargins(8, 8, 8, 8)
    overview_price_layout.setSpacing(6)
    chart_header_row = QHBoxLayout()
    chart_header_row.setContentsMargins(0, 0, 0, 0)
    chart_header_row.setSpacing(8)
    overview_chart_caption = wrapped_label("尚未載入同來源價格。")
    overview_chart_caption.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
    chart_header_row.addWidget(overview_chart_caption, 1)
    overview_open_chart_button = QPushButton("開啟完整圖表")
    overview_open_chart_button.setProperty("variant", "secondary")
    overview_open_chart_button.setObjectName("stockResearchOverviewOpenFullChart")
    overview_open_chart_button.setAccessibleName("從個股研究摘要開啟完整價格與技術圖表")
    overview_open_chart_button.setToolTip("切到「價格與技術」並定位完整互動圖；不改變本次研究來源。")
    overview_open_chart_button.clicked.connect(lambda: on_focus_section("main_chart"))
    chart_header_row.addWidget(overview_open_chart_button, 0, Qt.AlignmentFlag.AlignTop)
    overview_price_layout.addLayout(chart_header_row)
    overview_return_label = wrapped_label("報酬研究：尚無可核驗估計；不能判定獲利機率。")
    overview_return_label.setObjectName("stockResearchOverviewReturn")
    overview_return_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
    overview_price_layout.addWidget(overview_return_label)
    overview_price_group.hide()
    overview_layout.addWidget(overview_price_group, 3)
    overview_layout.addWidget(summary_focus, 2)
    layout.addLayout(overview_layout)

    overview_price_status_label = wrapped_label("選取股票並載入報告後，這裡會顯示同來源價格狀態。")
    overview_price_status_label.setObjectName("stockResearchOverviewPriceStatus")
    overview_price_status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    overview_price_status_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 8px;"
    )
    overview_price_status_label.hide()
    layout.addWidget(overview_price_status_label)

    summary_facets_heading = QLabel("營收、法人、信用與集保摘要｜日期與品質狀態")
    summary_facets_heading.setObjectName("stockResearchSummaryFacetsHeading")
    summary_facets_heading.setAccessibleName("四項個股研究資料摘要")
    summary_facets_heading.setWordWrap(True)
    summary_facets_heading.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; padding: 2px 1px;"
    )
    layout.addWidget(summary_facets_heading)
    summary_facets_layout = QGridLayout()
    summary_facets_layout.setSpacing(6)
    layout.addLayout(summary_facets_layout)

    summary_saved_advice_label = QLabel("當時保存的推薦判斷：尚未載入。")
    summary_saved_advice_label.setObjectName("stockResearchSavedAdviceSummary")
    summary_saved_advice_label.setAccessibleName("當時保存的推薦判斷摘要")
    summary_saved_advice_label.setWordWrap(True)
    summary_saved_advice_label.setTextFormat(Qt.TextFormat.PlainText)
    summary_saved_advice_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    summary_saved_advice_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    summary_saved_advice_label.setMinimumSize(0, 0)
    summary_saved_advice_label.setToolTip("")
    layout.addWidget(summary_saved_advice_label)

    personal_h20_price_chart_group = QGroupBox("原保存 H20 價格圖")
    personal_h20_price_chart_group.setObjectName("stockResearchPersonalH20PriceChart")
    h20_chart_layout = QVBoxLayout(personal_h20_price_chart_group)
    personal_h20_price_chart_status = wrapped_label("此來源尚未載入同次核驗的 OHLCV 價格資料。")
    personal_h20_price_chart_status.setObjectName("stockResearchPersonalH20PriceChartStatus")
    h20_chart_layout.addWidget(personal_h20_price_chart_status)
    personal_h20_price_table = QTableView()
    personal_h20_price_table.setObjectName("stockResearchPersonalH20PriceTable")
    personal_h20_price_table.setAccessibleName("原保存 H20 OHLCV 明細")
    apply_financial_table_style(personal_h20_price_table)
    personal_h20_price_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    personal_h20_price_table.setSelectionBehavior(QAbstractItemView.SelectRows)
    personal_h20_price_table.setSelectionMode(QAbstractItemView.SingleSelection)
    ensure_visible_rows(personal_h20_price_table, 5)
    personal_h20_price_table.setMinimumHeight(180)
    h20_chart_layout.addWidget(personal_h20_price_table)
    personal_h20_price_chart_group.hide()
    layout.addWidget(personal_h20_price_chart_group)

    personal_h20_label = QLabel("個人 H20 模型：等待受驗預測")
    personal_h20_label.setObjectName("stockResearchPersonalH20")
    personal_h20_label.setWordWrap(True)
    personal_h20_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    personal_h20_load_button = QPushButton("核驗此股 H20 保存預測")
    personal_h20_load_button.setObjectName("stockResearchLoadPersonalH20")
    personal_h20_load_button.setToolTip("核驗可能需要讀取大型保存來源；不會重新訓練模型。")
    personal_h20_load_button.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    personal_h20_load_button.setEnabled(False)
    personal_h20_load_button.clicked.connect(on_request_personal_h20)
    layout.addWidget(personal_h20_load_button, 0, Qt.AlignLeft)

    market_status_group = QGroupBox("當下上市／交易狀態（不作建議或排名）")
    market_status_group.setObjectName("stockResearchMarketStatusGroup")
    market_status_layout = QVBoxLayout(market_status_group)
    market_status_label = wrapped_label("尚未載入當下狀態。")
    market_status_label.setObjectName("stockResearchMarketStatus")
    market_status_layout.addWidget(market_status_label)
    market_status_evidence_label = wrapped_label("")
    market_status_evidence_label.setObjectName("stockResearchMarketStatusEvidence")
    market_status_layout.addWidget(market_status_evidence_label)
    layout.addWidget(market_status_group)

    official_attention_group = QGroupBox("TWSE 官方注意公告（原文證據展示）")
    official_attention_group.setObjectName("stockResearchOfficialAttentionGroup")
    official_attention_layout = QVBoxLayout(official_attention_group)
    official_attention_label = wrapped_label("TWSE 官方注意公告：尚未載入本股。")
    official_attention_label.setObjectName("stockResearchOfficialAttention")
    official_attention_label.setTextFormat(Qt.TextFormat.PlainText)
    official_attention_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    official_attention_layout.addWidget(official_attention_label)
    official_attention_evidence_label = wrapped_label("尚未載入官方注意公告來源證據。")
    official_attention_evidence_label.setObjectName("stockResearchOfficialAttentionEvidence")
    official_attention_evidence_label.setTextFormat(Qt.TextFormat.PlainText)
    official_attention_evidence_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    official_attention_layout.addWidget(official_attention_evidence_label)
    layout.addWidget(official_attention_group)

    summary_limitations_panel = label_panel(
        "資料、模型與等待狀態",
        "目前尚未載入。",
        "stockResearchLimitations",
    )
    layout.addWidget(summary_limitations_panel)

    summary_detail_toggle = QPushButton("展開資料稽核：摘要欄位與原始診斷")
    summary_detail_toggle.setCheckable(True)
    summary_detail_toggle.setProperty("variant", "secondary")
    summary_detail_toggle.setAccessibleName("顯示個股研究逐項證據")
    summary_detail_toggle.setToolTip("展開完整欄位用途與讀取值；不會重新評分或重新讀取資料。")
    summary_detail_toggle.toggled.connect(on_toggle_summary_details)
    layout.addWidget(summary_detail_toggle)

    summary_detail_group = QGroupBox("進階：逐項證據與欄位")
    form = QVBoxLayout(summary_detail_group)
    form.setSpacing(6)
    summary_values: dict[str, QLabel] = {}
    for key, label_text in (
        ("latest_price", "最新可用價格"),
        ("attention", "值得看原因"),
        ("change", "較前變化"),
        ("risk", "主要風險／反證"),
        ("sufficiency", "資料是否足夠"),
        ("freshness", "資料更新狀態"),
        ("advice", "現有建議"),
        ("next_step", "下一步"),
    ):
        value = QLabel("—")
        value.setObjectName(f"stockResearch_{key}")
        value.setWordWrap(True)
        value.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        form.addWidget(QLabel(label_text))
        form.addWidget(value)
        summary_values[key] = value
    detail_limitations = QGroupBox("完整限制與資料缺口")
    detail_limitations_layout = QVBoxLayout(detail_limitations)
    summary_limitations_detail_label = wrapped_label("目前尚未載入。")
    summary_limitations_detail_label.setObjectName("stockResearchLimitationsDetail")
    detail_limitations_layout.addWidget(summary_limitations_detail_label)
    form.addWidget(detail_limitations)
    summary_detail_group.setVisible(False)
    layout.addWidget(summary_detail_group)

    summary_source_toggle = QPushButton("顯示進階：來源與各區塊日期")
    summary_source_toggle.setCheckable(True)
    summary_source_toggle.setProperty("variant", "secondary")
    summary_source_toggle.setAccessibleName("顯示個股研究來源與日期明細")
    summary_source_toggle.setToolTip("展開來源、品質、資料日、可得時間與版本；不會重新讀取報告。")
    summary_source_toggle.toggled.connect(on_toggle_summary_sources)
    layout.addWidget(summary_source_toggle)

    summary_source_group = QGroupBox("進階：來源與各區塊日期")
    source_layout = QVBoxLayout(summary_source_group)
    summary_source_trace_label = wrapped_label("完整來源 trace：尚未選取股票。")
    summary_source_trace_label.setObjectName("stockResearchSourceTrace")
    summary_source_trace_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 6px;"
    )
    summary_source_trace_label.setAccessibleName("個股研究完整來源 trace")
    source_layout.addWidget(summary_source_trace_label)
    source_layout.addWidget(personal_h20_label)
    source_layout.addWidget(market_status_evidence_label)
    sources_table = QTableView()
    apply_financial_table_style(sources_table)
    sources_table.setAccessibleName("個股研究報告來源表")
    sources_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    sources_table.setFocusPolicy(Qt.StrongFocus)
    sources_table.setTabKeyNavigation(True)
    sources_table.setSelectionBehavior(QAbstractItemView.SelectRows)
    sources_table.setSelectionMode(QAbstractItemView.SingleSelection)
    sources_table.verticalHeader().setDefaultSectionSize(28)
    sources_table.verticalHeader().setMinimumSectionSize(28)
    ensure_visible_rows(sources_table, 5)
    source_layout.addWidget(sources_table)
    summary_source_group.setVisible(False)
    layout.addWidget(summary_source_group)
    layout.addStretch()

    return SummaryShellWidgets(
        summary_focus=summary_focus,
        summary_question_group=summary_question_group,
        summary_question_grid=question_grid,
        summary_question_labels=question_labels,
        summary_questions_toggle=summary_questions_toggle,
        overview_layout=overview_layout,
        overview_price_group=overview_price_group,
        overview_price_layout=overview_price_layout,
        overview_chart_caption=overview_chart_caption,
        overview_open_chart_button=overview_open_chart_button,
        overview_return_label=overview_return_label,
        overview_price_status_label=overview_price_status_label,
        summary_facets_heading=summary_facets_heading,
        summary_facets_layout=summary_facets_layout,
        summary_saved_advice_label=summary_saved_advice_label,
        personal_h20_price_chart_group=personal_h20_price_chart_group,
        personal_h20_price_chart_status=personal_h20_price_chart_status,
        personal_h20_price_table=personal_h20_price_table,
        personal_h20_label=personal_h20_label,
        personal_h20_load_button=personal_h20_load_button,
        market_status_group=market_status_group,
        market_status_label=market_status_label,
        market_status_evidence_label=market_status_evidence_label,
        official_attention_group=official_attention_group,
        official_attention_label=official_attention_label,
        official_attention_evidence_label=official_attention_evidence_label,
        summary_limitations_panel=summary_limitations_panel,
        summary_detail_toggle=summary_detail_toggle,
        summary_detail_group=summary_detail_group,
        summary_values=summary_values,
        summary_limitations_detail_label=summary_limitations_detail_label,
        summary_source_toggle=summary_source_toggle,
        summary_source_group=summary_source_group,
        summary_source_trace_label=summary_source_trace_label,
        sources_table=sources_table,
    )


def add_summary_facet(
    layout: QGridLayout,
    title: str,
    *,
    value: str,
    date: str,
    frequency: str = "未知",
    state: str,
    target: str,
    on_focus_section: Callable[[str], None],
    tone: str = "info",
    tooltip: str = "",
) -> None:
    """建立單一摘要面向卡並加入 QGridLayout。"""

    card = QGroupBox(title)
    card.setObjectName(f"stockResearchSummaryFacet_{title}")
    card_layout = QVBoxLayout(card)
    card_layout.setContentsMargins(6, 6, 6, 6)
    card_layout.setSpacing(3)
    meta_row = QHBoxLayout()
    meta_row.setContentsMargins(0, 0, 0, 0)
    meta_row.setSpacing(4)
    date_with_frequency = f"{date}｜頻率 {frequency}"
    date_label = QLabel(date_with_frequency)
    date_label.setObjectName(f"stockResearchSummaryFacetDate_{title}")
    date_label.setAccessibleName(f"{title}資料日、期間與頻率")
    date_label.setWordWrap(True)
    date_label.setTextFormat(Qt.TextFormat.PlainText)
    date_label.setToolTip(f"{title}資料日期／期間：{date}；頻率：{frequency}")
    date_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; padding: 2px 0;"
    )
    state_label = QLabel(state)
    state_label.setObjectName(f"stockResearchSummaryFacetState_{title}")
    state_label.setAccessibleName(f"{title}資料品質與狀態")
    state_label.setWordWrap(True)
    state_label.setTextFormat(Qt.TextFormat.PlainText)
    state_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    state_label.setToolTip(f"{title}資料狀態：{state}")
    tone = tone if tone in {"observed", "warning", "missing", "info"} else "info"
    tone_color = {
        "observed": MIDNIGHT_ANALYST.status_success,
        "warning": MIDNIGHT_ANALYST.status_warning,
        "missing": MIDNIGHT_ANALYST.status_error,
        "info": MIDNIGHT_ANALYST.status_info,
    }[tone]
    state_label.setProperty("qualityTone", tone)
    state_label.setStyleSheet(
        f"color: {tone_color}; background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {tone_color}; border-radius: 5px; "
        "padding: 2px 5px; font-size: 9pt; font-weight: 700;"
    )
    meta_row.addWidget(date_label, 1)
    meta_row.addWidget(state_label)
    card_layout.addLayout(meta_row)

    label = QLabel(value)
    label.setObjectName(f"stockResearchSummaryFacetText_{title}")
    label.setAccessibleName(f"{title}原值與缺件說明")
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10pt; font-weight: 600;"
    )
    label.setToolTip(
        (f"資料日期／期間：{date}\n資料頻率：{frequency}\n資料品質／狀態：{state}\n" + tooltip).strip()
        if tooltip
        else f"資料日期／期間：{date}\n資料頻率：{frequency}\n資料品質／狀態：{state}"
    )
    card_layout.addWidget(label)
    action_row = QHBoxLayout()
    action_row.setContentsMargins(0, 0, 0, 0)
    action_row.addStretch(1)
    button = QToolButton()
    button.setText("查看 →")
    button.setObjectName(f"stockResearchSummaryFacetOpen_{title}")
    button.setStyleSheet("QToolButton { padding: 1px 4px; min-height: 18px; font-size: 9pt; }")
    button.setAutoRaise(True)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    button.setAccessibleName(f"查看{title}研究章節")
    button.setToolTip(f"前往完整的{title}研究章節；不會重新查詢資料。")
    button.clicked.connect(lambda _checked=False, key=target: on_focus_section(key))
    action_row.addWidget(button)
    card_layout.addLayout(action_row)
    layout.addWidget(card, layout.count(), 0)


def add_metric_summary_facet(
    layout: QGridLayout,
    title: str,
    metrics: Sequence[StockMetricDTO],
    target: str,
    *,
    on_focus_section: Callable[[str], None],
    missing_text: str = "目前缺件",
    required_keys: Sequence[str] = (),
    sources: Sequence[StockReportSourceDTO] = (),
    compact: bool = False,
) -> None:
    """將一組指標投影為摘要面向卡並加入 QGridLayout。"""

    value, date, state, tooltip = _summary_metric_payload(
        metrics,
        missing_text,
        include_all=bool(required_keys) and not compact,
    )
    missing_keys = tuple(
        key for key in required_keys if not any(item.key == key for item in metrics)
    )
    if missing_keys and metrics:
        labels = {
            "foreign_investor_net": "外資買賣超",
            "investment_trust_net": "投信買賣超",
            "dealer_net": "自營商買賣超",
            "margin_balance": "融資餘額",
            "short_balance": "融券餘額",
            "large_holder_ratio_bp": "大額持有人比例",
            "retail_holder_ratio_bp": "小額持有人比例",
            "dispersion_index_bp": "持股分散指標",
        }
        value += "\n缺件：" + "、".join(labels.get(key, key) for key in missing_keys)
        state = "部分缺件"
    add_summary_facet(
        layout,
        title,
        value=value,
        date=date,
        frequency=_source_frequency_text(sources, tuple(item.source_id for item in metrics)),
        state=state,
        tone=_summary_facet_quality_tone(metrics, required_keys),
        tooltip=tooltip,
        target=target,
        on_focus_section=on_focus_section,
    )


def render_summary_facets(
    layout: QGridLayout,
    report: StockResearchReportDTO,
    *,
    on_focus_section: Callable[[str], None],
) -> None:
    """渲染營收、法人、信用、集保四張摘要卡。"""

    revenue, revenue_ambiguous = _latest_monthly_revenue_observation(report.fundamentals)
    add_summary_facet(
        layout,
        "營收",
        value=(
            "來源組別不唯一；摘要保留未知"
            if revenue_ambiguous
            else _metric_text(revenue)
            if revenue is not None
            else "目前缺件"
        ),
        date=(
            f"資料日 {revenue.as_of_date or '未知'}"
            + (f"｜期間 {revenue.period}" if revenue.period else "")
        )
        if revenue is not None
        else "來源／期間待核對"
        if revenue_ambiguous
        else "資料日未知",
        frequency=_source_frequency_text(
            report.sources,
            (revenue.source_id,) if revenue is not None else (),
        ),
        state=(
            _daily_status_text(revenue.quality)
            if revenue is not None
            else "待核對"
            if revenue_ambiguous
            else "缺件"
        ),
        tone=(
            "warning"
            if revenue_ambiguous
            else _quality_tone(revenue.quality)
            if revenue is not None
            else "missing"
        ),
        target="fundamental",
        on_focus_section=on_focus_section,
        tooltip=(
            status_detail(revenue.quality)
            if revenue is not None
            else "月營收有多個無法合併的來源／版本／市場／單位組別。"
            if revenue_ambiguous
            else ""
        ),
    )
    institutional_net = _flow_facet_summary_metrics("法人", report.institutional)
    add_metric_summary_facet(
        layout,
        "法人",
        institutional_net,
        "flows",
        on_focus_section=on_focus_section,
        missing_text="法人買賣超欄位缺件",
        required_keys=("foreign_investor_net", "investment_trust_net", "dealer_net"),
        sources=report.sources,
        compact=True,
    )
    credit_balances = _flow_facet_summary_metrics("信用", report.credit)
    add_metric_summary_facet(
        layout,
        "信用",
        credit_balances,
        "flows",
        on_focus_section=on_focus_section,
        missing_text="融資／融券餘額缺件",
        required_keys=("margin_balance", "short_balance"),
        sources=report.sources,
        compact=True,
    )
    tiers = _flow_facet_summary_metrics("集保", report.shareholding)
    if tiers:
        add_metric_summary_facet(
            layout,
            "集保",
            tiers,
            "flows",
            on_focus_section=on_focus_section,
            required_keys=("large_holder_ratio_bp", "retail_holder_ratio_bp", "dispersion_index_bp"),
            sources=report.sources,
            compact=True,
        )
    else:
        tier = next((item for item in report.shareholding if item.key == "shareholding_tiers"), None)
        add_summary_facet(
            layout,
            "集保",
            value="級距原表可查" if tier is not None else "目前缺件",
            date=(tier.data_as_of or "資料日未知") if tier is not None else "資料日未知",
            frequency=_source_frequency_text(
                report.sources,
                (tier.source_id,) if tier is not None else (),
            ),
            state=_daily_status_text(tier.quality) if tier is not None else "缺件",
            tone=_quality_tone(tier.quality) if tier is not None else "missing",
            target="flows",
            on_focus_section=on_focus_section,
            tooltip=status_detail(tier.quality) if tier is not None else "",
        )
