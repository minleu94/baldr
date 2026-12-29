"""PortfolioView Paper 模擬帳、壓力測試、監控、生命週期與稽核分頁 UI 建構器。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app_module.portfolio_stress_history import PortfolioStressHistoryRecord
from app_module.portfolio_stress_lab_service import StressScenarioDefinition
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.portfolio.visuals import (
    _PaperNavComparisonWidget,
    _StressHistorySummaryLabel,
)
from ui_qt.widgets.layout_helpers import (
    bind_scroll_area_viewport_width,
    create_scroll_area,
)
from ui_qt.widgets.portfolio_bars import PortfolioWeightChart
from ui_qt.widgets.portfolio_research_scenario_widget import (
    PortfolioResearchScenarioWidget,
)
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel


def build_paper_and_monitoring_tabs(
    self: Any,
    right_widget: QTabWidget,
) -> tuple[QWidget, QWidget, QWidget, QWidget, QWidget, QWidget]:
    """建立 Paper、壓力測試、策略監控、生命週期、籌碼與資料稽核分頁並掛入 right_widget。"""

    # Right Tab 4: Paper Portfolio / Equal Weight（唯讀狀態）
    paper_tab = QWidget()
    paper_layout = self._paper_overview_layout = QVBoxLayout(paper_tab)
    paper_layout.setContentsMargins(10, 10, 10, 10)
    paper_layout.setSpacing(10)

    paper_header_row = QHBoxLayout()
    paper_header_row.setContentsMargins(0, 0, 0, 0)
    paper_header_row.setSpacing(8)
    paper_intro = self._paper_overview_intro = QLabel(
        "Paper 模擬帳獨立於真實／手動登錄帳：只讀既有 status／ledger，不自動下單、不建資料庫、也不代表實盤績效。"
    )
    paper_intro.setWordWrap(True)
    paper_intro.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
    paper_header_row.addWidget(paper_intro, 1)
    self.btn_switch_to_allocation = QPushButton("切換至配置研究封存 →")
    self.btn_switch_to_allocation.setObjectName("paperSwitchToAllocationButton")
    self.btn_switch_to_allocation.setProperty("variant", "secondary")
    self.btn_switch_to_allocation.clicked.connect(lambda: self._set_portfolio_detail_tab("allocation"))
    paper_header_row.addWidget(self.btn_switch_to_allocation, 0)
    paper_layout.addLayout(paper_header_row)

    self.paper_status_cards = QFrame()
    self.paper_status_cards.setObjectName("paperStatusCards")
    self.paper_status_cards.setStyleSheet(
        f"QFrame#paperStatusCards {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
    )
    paper_cards_layout = QHBoxLayout(self.paper_status_cards)
    paper_cards_layout.setContentsMargins(8, 8, 8, 8)
    paper_cards_layout.setSpacing(8)
    self._paper_card_labels: dict[str, QLabel] = {}
    for ckey, ctitle, cinit in (
        ("state", "目前狀態", "尚未讀取"),
        ("missing", "缺漏與限制", "尚未檢查"),
        ("next", "建議下一步", "點下方「重新讀取 Paper 狀態」檢核既有紀錄。"),
    ):
        card = QFrame(self.paper_status_cards)
        card.setObjectName(f"paperStatusCard_{ckey}")
        edge = MIDNIGHT_ANALYST.accent if ckey == "next" else MIDNIGHT_ANALYST.border
        card.setStyleSheet(
            f"QFrame#paperStatusCard_{ckey} {{ background-color: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {edge}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)
        ct = QLabel(ctitle, card)
        ct.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt; font-weight: 700; border: none;")
        cv = QLabel(cinit, card)
        cv.setObjectName(f"paperStatusCardValue_{ckey}")
        cv.setWordWrap(True)
        cv.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 600; border: none;")
        cl.addWidget(ct)
        cl.addWidget(cv)
        cl.addStretch(1)
        paper_cards_layout.addWidget(card, 1)
        self._paper_card_labels[ckey] = cv
    paper_layout.addWidget(self.paper_status_cards)
    self.paper_overview_metrics = QLabel("Paper 快照尚未讀取｜總值、現金、持倉未知")
    self.paper_overview_metrics.setWordWrap(True)
    self.paper_overview_metrics.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
    self.paper_overview_metrics.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.paper_overview_metrics.setStyleSheet(
        f"background-color: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 10px;"
    )
    self.paper_overview_metrics.hide()
    paper_layout.addWidget(self.paper_overview_metrics)

    # 右側 Paper pane 約佔分割區四成；兩欄保留操作文字，避免高 DPI 壓成殘字。
    paper_controls = QGridLayout()
    self.paper_controls_layout = paper_controls
    paper_controls.setColumnStretch(0, 1)
    paper_controls.setColumnStretch(1, 1)
    self.btn_refresh_paper = QPushButton("重新讀取 Paper 狀態")
    self.btn_refresh_paper.setProperty("variant", "secondary")
    self.btn_refresh_paper.setToolTip("只讀 status JSON 與既有 append-only ledger，不會寫入資料。")
    self.btn_refresh_paper.clicked.connect(self._refresh_paper_account)
    paper_controls.addWidget(self.btn_refresh_paper, 0, 0)
    self.btn_build_paper_benchmark = QPushButton("預覽／更新 Equal Weight")
    self.btn_build_paper_benchmark.setProperty("variant", "secondary")
    self.btn_build_paper_benchmark.setToolTip(
        "先以 baseline、snapshot 與市場資料完整重算唯讀 preview；確認後才建立 ledger 或追加已核對的連續尾段。既有列不覆寫。"
    )
    self.btn_build_paper_benchmark.clicked.connect(self._build_paper_benchmark)
    paper_controls.addWidget(self.btn_build_paper_benchmark, 0, 1)
    self.btn_import_paper_fills = QPushButton("匯入 Paper 成交 CSV")
    self.btn_import_paper_fills.setProperty("variant", "secondary")
    self.btn_import_paper_fills.setToolTip(
        "要求完整 paper fill、成本、turnover 與 execution gap；確認後只寫入 Paper Trade Ledger。"
    )
    self.btn_import_paper_fills.clicked.connect(self._show_import_paper_fills_dialog)
    paper_controls.addWidget(self.btn_import_paper_fills, 1, 0)
    self.btn_export_paper_template = QPushButton("匯出成交範本")
    self.btn_export_paper_template.setProperty("variant", "secondary")
    self.btn_export_paper_template.setToolTip(
        "只建立空白 Paper fills CSV 欄位範本，不建立 ledger、不填入示例成交。"
    )
    self.btn_export_paper_template.clicked.connect(self._export_paper_fills_template)
    paper_controls.addWidget(self.btn_export_paper_template, 1, 1)
    self.paper_weekly_expected_days = QSpinBox()
    self.paper_weekly_expected_days.setRange(1, 31)
    self.paper_weekly_expected_days.setValue(5)
    self.paper_weekly_expected_days.setSuffix(" 個交易日")
    self.paper_weekly_expected_days.setToolTip("只用來標示 expected trading days；不足時週報會顯示 degraded。")
    self.paper_weekly_expected_days.valueChanged.connect(self._on_paper_weekly_days_changed)
    paper_controls.addWidget(self.paper_weekly_expected_days, 2, 0)
    self.btn_refresh_paper_weekly = QPushButton("計算最近週報")
    self.btn_refresh_paper_weekly.setProperty("variant", "secondary")
    self.btn_refresh_paper_weekly.setToolTip("只讀最近 snapshot 邊界、benchmark 與成本帳，不會寫入資料。")
    self.btn_refresh_paper_weekly.clicked.connect(self._load_paper_weekly_evidence)
    paper_controls.addWidget(self.btn_refresh_paper_weekly, 2, 1)
    self.paper_tools_panel = CollapsibleSectionPanel("帳務工具", collapsed=False)
    self.paper_tools_panel.content_layout.addLayout(paper_controls)
    paper_layout.addWidget(self.paper_tools_panel)

    self.paper_readiness_summary_label = QLabel("尚未讀取 Paper Portfolio 狀態。")
    self.paper_readiness_summary_label.setWordWrap(True)
    self.paper_readiness_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.paper_readiness_summary_label.setStyleSheet(
        f"background-color: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 6px 10px;"
    )
    paper_layout.addWidget(self.paper_readiness_summary_label)
    self.paper_identity_label = QLabel("帳戶命名空間：未知｜最新 snapshot ID：未知")
    self.paper_identity_label.setWordWrap(True)
    self.paper_identity_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.paper_identity_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; padding: 0 4px;"
    )
    paper_layout.addWidget(self.paper_identity_label)
    self.paper_snapshot_empty_label = QLabel("")
    self.paper_snapshot_empty_label.setWordWrap(True)
    self.paper_snapshot_empty_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.paper_snapshot_empty_label.hide()
    paper_layout.addWidget(self.paper_snapshot_empty_label)

    self.paper_weekly_summary_label = QLabel("最近週報尚未計算。")
    self.paper_weekly_summary_label.setWordWrap(True)
    self.paper_weekly_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.paper_weekly_summary_label.setStyleSheet(
        f"background-color: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 6px 10px;"
    )
    paper_layout.addWidget(self.paper_weekly_summary_label)
    self.paper_diagnostics_toggle = QPushButton("展開來源與完整診斷")
    self.paper_diagnostics_toggle.setCheckable(True)
    self.paper_diagnostics_toggle.setChecked(False)
    self.paper_diagnostics_toggle.setToolTip(
        "查看 Paper readiness 的來源路徑、狀態、阻擋與警告，以及週報完整診斷。"
    )
    paper_layout.addWidget(self.paper_diagnostics_toggle)
    self.paper_diagnostics_panel = QWidget()
    paper_diagnostics_layout = QVBoxLayout(self.paper_diagnostics_panel)
    paper_diagnostics_layout.setContentsMargins(0, 0, 0, 0)
    paper_diagnostics_layout.setSpacing(6)
    self.paper_readiness_detail_label = QLabel("")
    self.paper_readiness_detail_label.setWordWrap(True)
    self.paper_readiness_detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    paper_diagnostics_layout.addWidget(self.paper_readiness_detail_label)

    self.paper_weekly_report_label = QLabel("尚未計算 Paper Portfolio 週報。")
    self.paper_weekly_report_label.setWordWrap(True)
    self.paper_weekly_report_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    paper_diagnostics_layout.addWidget(self.paper_weekly_report_label)
    paper_layout.addWidget(self.paper_diagnostics_panel)
    self.paper_diagnostics_panel.hide()
    self.paper_diagnostics_toggle.toggled.connect(self._set_paper_diagnostics_expanded)

    self.paper_snapshot_table = QTableView()
    apply_financial_table_style(self.paper_snapshot_table)
    self.paper_snapshot_table.setSelectionBehavior(QTableView.SelectRows)
    self.paper_snapshot_table.setSelectionMode(QAbstractItemView.SingleSelection)
    self.paper_snapshot_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    self.paper_snapshot_table.horizontalHeader().setStretchLastSection(True)
    self.paper_snapshot_table.clicked.connect(self._sync_paper_research_actions)
    self.paper_snapshot_table.doubleClicked.connect(self._open_paper_stock_research)
    paper_layout.addWidget(self.paper_snapshot_table, 1)
    self.paper_snapshot_empty_filler = QWidget()
    self.paper_snapshot_empty_filler.setSizePolicy(
        QSizePolicy.Preferred, QSizePolicy.Expanding
    )
    self.paper_snapshot_empty_filler.hide()
    paper_layout.addWidget(self.paper_snapshot_empty_filler, 1)

    self.paper_nav_comparison_widget = _PaperNavComparisonWidget(paper_tab)
    self.paper_weight_chart = PortfolioWeightChart(
        "實際與參考權重", "橫條為實際，短線為參考目標", paper_tab,
    )
    self.paper_charts_layout = QBoxLayout(QBoxLayout.LeftToRight)
    self.paper_charts_layout.addWidget(self.paper_nav_comparison_widget, 5)
    self.paper_charts_layout.addWidget(self.paper_weight_chart, 4)
    paper_layout.addLayout(self.paper_charts_layout)

    self.paper_weight_comparison_label = QLabel(
        "目標／實際權重對照：尚未讀取 Paper snapshot 與 baseline allocations。"
    )
    self.paper_weight_comparison_label.setObjectName("paperWeightComparisonSummary")
    self.paper_weight_comparison_label.setWordWrap(True)
    self.paper_weight_comparison_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; padding: 2px 4px;"
    )
    paper_layout.addWidget(self.paper_weight_comparison_label)

    # 以既有快照與週報元件組成雙欄，不另行推算缺少的權重或績效。
    paper_columns = QBoxLayout(QBoxLayout.LeftToRight)
    paper_columns.setSpacing(10)
    self.paper_workspace_columns = paper_columns
    paper_positions = self._paper_positions_group = QGroupBox("模擬持倉與快照")
    paper_positions_layout = QVBoxLayout(paper_positions)
    paper_positions_layout.addWidget(self.paper_snapshot_empty_label)
    paper_positions_layout.addWidget(self.paper_snapshot_table, 1)
    paper_positions_layout.addWidget(self.paper_snapshot_empty_filler, 1)

    self.paper_research_actions_bar = QFrame(paper_positions)
    self.paper_research_actions_bar.setObjectName("portfolioPaperResearchActionsBar")
    self.paper_research_actions_bar.setStyleSheet(
        f"QFrame#portfolioPaperResearchActionsBar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
    )
    paper_actions_v = QVBoxLayout(self.paper_research_actions_bar)
    paper_actions_v.setContentsMargins(8, 6, 8, 6)
    paper_actions_v.setSpacing(6)
    self.paper_research_boundary_label = QLabel(
        "模擬帳唯讀研究入口，不代表實際交易建議",
        self.paper_research_actions_bar,
    )
    self.paper_research_boundary_label.setObjectName("portfolioPaperResearchBoundaryLabel")
    self.paper_research_boundary_label.setWordWrap(True)
    self.paper_research_boundary_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; font-weight: 600; border: 0px;"
    )
    paper_actions_v.addWidget(self.paper_research_boundary_label)
    paper_btn_grid = QGridLayout()
    paper_btn_grid.setContentsMargins(0, 0, 0, 0)
    paper_btn_grid.setHorizontalSpacing(6)
    paper_btn_grid.setVerticalSpacing(6)
    self.paper_open_research_btn = QPushButton("開啟個股研究", self.paper_research_actions_bar)
    self.paper_open_research_btn.setObjectName("portfolioPaperOpenResearchBtn")
    self.paper_open_research_btn.setProperty("variant", "primary")
    self.paper_open_research_btn.setEnabled(False)
    self.paper_open_research_btn.setToolTip("以選取的模擬帳標的與快照日開啟唯讀個股研究。")
    self.paper_open_research_btn.clicked.connect(self._open_paper_stock_research)

    self.paper_broker_research_btn = QPushButton("查看分點籌碼", self.paper_research_actions_bar)
    self.paper_broker_research_btn.setObjectName("portfolioPaperBrokerResearchBtn")
    self.paper_broker_research_btn.setProperty("variant", "secondary")
    self.paper_broker_research_btn.setEnabled(False)
    self.paper_broker_research_btn.setToolTip("以選取的模擬帳標的與快照日查看券商分點（唯讀）。")
    self.paper_broker_research_btn.clicked.connect(self._open_paper_broker_research)

    self.paper_timeline_research_btn = QPushButton("查看研究紀錄", self.paper_research_actions_bar)
    self.paper_timeline_research_btn.setObjectName("portfolioPaperTimelineResearchBtn")
    self.paper_timeline_research_btn.setProperty("variant", "secondary")
    self.paper_timeline_research_btn.setEnabled(False)
    self.paper_timeline_research_btn.setToolTip("依選取的模擬帳標的查看研究紀錄時間軸（唯讀）。")
    self.paper_timeline_research_btn.clicked.connect(self._open_paper_timeline_research)

    self._paper_research_buttons = (
        self.paper_open_research_btn,
        self.paper_broker_research_btn,
        self.paper_timeline_research_btn,
    )
    self._paper_research_btn_grid = paper_btn_grid
    self._paper_research_btn_cols = 0
    self._reflow_paper_research_actions()
    paper_actions_v.addLayout(paper_btn_grid)
    paper_positions_layout.addWidget(self.paper_research_actions_bar)
    paper_evidence = QGroupBox("週報摘要與來源診斷")
    self._paper_evidence_panel = paper_evidence
    paper_evidence_layout = QVBoxLayout(paper_evidence)
    for widget in (
        self.paper_readiness_summary_label,
        self.paper_identity_label,
        self.paper_weekly_summary_label,
        self.paper_diagnostics_toggle,
        self.paper_diagnostics_panel,
    ):
        paper_evidence_layout.addWidget(widget)
    paper_evidence_layout.addStretch(1)
    paper_columns.addWidget(paper_positions, 55)
    paper_columns.addWidget(paper_evidence, 45)
    paper_layout.addLayout(paper_columns, 1)
    paper_scroll = QScrollArea()
    self.paper_scroll_area = paper_scroll
    paper_scroll.setWidgetResizable(True)
    paper_scroll.setFrameShape(QFrame.NoFrame)
    paper_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    paper_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    paper_scroll.setMinimumSize(0, 0)
    paper_scroll.setWidget(paper_tab)
    right_widget.addTab(paper_scroll, "Paper Portfolio")

    self.portfolio_research_scenario_widget = PortfolioResearchScenarioWidget(
        workspace=self.portfolio_research_workspace,
        disabled_reason=self.portfolio_research_disabled_reason,
        parent=self,
    )
    self.portfolio_research_scenario_widget.stockResearchRequested.connect(self._open_scenario_stock_research)
    self.portfolio_research_scenario_scroll = QScrollArea()
    self.portfolio_research_scenario_scroll.setWidgetResizable(True)
    self.portfolio_research_scenario_scroll.setFrameShape(QFrame.NoFrame)
    self.portfolio_research_scenario_scroll.setHorizontalScrollBarPolicy(
        Qt.ScrollBarAsNeeded
    )
    self.portfolio_research_scenario_scroll.setVerticalScrollBarPolicy(
        Qt.ScrollBarAsNeeded
    )
    self.portfolio_research_scenario_scroll.setAccessibleName(
        "配置研究封存內容捲動區"
    )
    self.portfolio_research_scenario_scroll.setWidget(
        self.portfolio_research_scenario_widget
    )
    right_widget.addTab(self.portfolio_research_scenario_scroll, "配置研究封存")
    bind_scroll_area_viewport_width(
        self.portfolio_research_scenario_scroll,
        self.portfolio_research_scenario_widget,
    )

    # Right Tab 4: 情境與壓力測試（唯讀研究投影）
    stress_tab = QWidget()
    stress_layout = QVBoxLayout(stress_tab)
    stress_layout.setContentsMargins(10, 10, 10, 10)
    stress_layout.setSpacing(10)
    self.stress_workspace_tabs = QTabWidget()
    current_stress_tab = QWidget()
    current_stress_layout = QVBoxLayout(current_stress_tab)
    history_stress_tab = QWidget()
    history_stress_layout = QVBoxLayout(history_stress_tab)
    self.stress_workspace_tabs.addTab(current_stress_tab, "目前情境")
    history_stress_scroll = create_scroll_area(
        history_stress_tab, object_name="portfolioStressHistoryScrollArea"
    )
    bind_scroll_area_viewport_width(history_stress_scroll, history_stress_tab)
    history_stress_scroll.setAccessibleName("情境壓力已保存歷史")
    self.stress_workspace_tabs.addTab(history_stress_scroll, "已保存歷史")
    stress_layout.addWidget(self.stress_workspace_tabs)

    stress_intro = QLabel(
        "只對目前持倉套用明確的靜態情境；缺最新價格時不補值、不外推。\n"
        "結果是研究用敏感度分析，不是預測、績效證據或交易指令。"
    )
    stress_intro.setWordWrap(True)
    stress_intro.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
    current_stress_layout.addWidget(stress_intro)
    self.stress_source_label = QLabel(
        "輸入來源：PortfolioService 的交易／手動持倉 DTO（Main 預設 portfolio_id=default）；"
        "歸屬手動持倉情境，不讀 Paper snapshot、ledger 或 Health。"
    )
    self.stress_source_label.setAccessibleName("情境壓力輸入來源")
    self.stress_source_label.setWordWrap(True)
    self.stress_source_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 600;"
    )
    current_stress_layout.addWidget(self.stress_source_label)

    stress_controls = QHBoxLayout()
    self.stress_scenario_combo = QComboBox()
    self._stress_scenarios_by_id: dict[str, StressScenarioDefinition] = {}
    for scenario in self.stress_lab_service.list_scenarios():
        scenario_id = str(getattr(scenario, "scenario_id", "") or "").strip()
        if scenario_id:
            self._stress_scenarios_by_id[scenario_id] = scenario
        self.stress_scenario_combo.addItem(scenario.label, scenario.scenario_id)
    self.stress_scenario_combo.setToolTip("情境為靜態壓力假設，不代表市場預測。")
    stress_controls.addWidget(self.stress_scenario_combo, 1)
    self.btn_run_stress = QPushButton("執行情境")
    self.btn_run_stress.setProperty("variant", "secondary")
    self.btn_run_stress.clicked.connect(self._load_stress_lab)
    stress_controls.addWidget(self.btn_run_stress)
    self.btn_save_stress_history = QPushButton("保存研究快照")
    self.btn_save_stress_history.setProperty("variant", "secondary")
    self.btn_save_stress_history.setToolTip(
        "只在確認後保存目前 Stress Lab 結果；這是研究歷史，不是正式績效或交易證據。"
    )
    self.btn_save_stress_history.setEnabled(False)
    self.btn_save_stress_history.clicked.connect(self._save_stress_history)
    stress_controls.addWidget(self.btn_save_stress_history)
    self.stress_scenario_combo.currentIndexChanged.connect(
        self._on_stress_scenario_changed
    )
    current_stress_layout.addLayout(stress_controls)

    self.stress_scenario_preview_label = QLabel()
    self.stress_scenario_preview_label.setWordWrap(True)
    self.stress_scenario_preview_label.setTextInteractionFlags(
        Qt.TextSelectableByMouse
    )
    self.stress_scenario_preview_label.setAccessibleName("情境壓力選取情境說明")
    self.stress_scenario_preview_scroll = QScrollArea()
    self.stress_scenario_preview_scroll.setWidgetResizable(True)
    self.stress_scenario_preview_scroll.setFrameShape(QFrame.NoFrame)
    self.stress_scenario_preview_scroll.setHorizontalScrollBarPolicy(
        Qt.ScrollBarAlwaysOff
    )
    self.stress_scenario_preview_scroll.setVerticalScrollBarPolicy(
        Qt.ScrollBarAsNeeded
    )
    self.stress_scenario_preview_scroll.setMinimumHeight(42)
    self.stress_scenario_preview_scroll.setMaximumHeight(72)
    self.stress_scenario_preview_scroll.setAccessibleName("情境壓力情境說明捲動區")
    self.stress_scenario_preview_scroll.setWidget(
        self.stress_scenario_preview_label
    )
    current_stress_layout.addWidget(self.stress_scenario_preview_scroll)
    self._refresh_stress_scenario_preview()

    self.stress_summary_label = QLabel("尚未執行情境。")
    self.stress_summary_label.setWordWrap(True)
    self.stress_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    current_stress_layout.addWidget(self.stress_summary_label)
    self.stress_detail_label = QLabel("")
    self.stress_detail_label.setWordWrap(True)
    self.stress_detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    current_stress_layout.addWidget(self.stress_detail_label)

    self.stress_positions_table = QTableView()
    apply_financial_table_style(self.stress_positions_table)
    self.stress_positions_table.setSelectionBehavior(QTableView.SelectRows)
    self.stress_positions_table.horizontalHeader().setStretchLastSection(True)
    current_stress_layout.addWidget(self.stress_positions_table, 1)
    self.stress_position_source_detail_label = QLabel(
        "選取一列持倉，可核對該列同次報價來源與完整 SHA-256。"
    )
    self.stress_position_source_detail_label.setWordWrap(True)
    self.stress_position_source_detail_label.setTextInteractionFlags(
        Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
    )
    self.stress_position_source_detail_label.setAccessibleName(
        "情境壓力所選持倉報價來源完整資料"
    )
    current_stress_layout.addSpacing(12)
    current_stress_layout.addWidget(self.stress_position_source_detail_label)
    current_stress_layout.addStretch(1)

    self.stress_history_summary_label = _StressHistorySummaryLabel("Stress 歷史尚未讀取。")
    self.stress_history_summary_label.setWordWrap(True)
    self.stress_history_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    history_stress_layout.addWidget(self.stress_history_summary_label)

    self.stress_history_card = QFrame()
    self.stress_history_card.setObjectName("stress_history_comparison_card")
    self.stress_history_card.setFrameShape(QFrame.StyledPanel)
    self.stress_history_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
    self.stress_history_card.setStyleSheet(
        "QFrame#stress_history_comparison_card {"
        f"background-color: {MIDNIGHT_ANALYST.surface_1};"
        f"border: 1px solid {MIDNIGHT_ANALYST.border};"
        "border-radius: 6px;}"
    )
    history_card_layout = QVBoxLayout(self.stress_history_card)
    history_card_layout.setContentsMargins(10, 8, 10, 8)
    history_card_layout.setSpacing(6)
    self.stress_history_card_title = QLabel("選取一筆已保存紀錄")
    self.stress_history_card_title.setWordWrap(True)
    self.stress_history_card_title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 600;"
    )
    history_card_layout.addWidget(self.stress_history_card_title)
    self.stress_history_card_meta = QLabel(
        "情境是靜態研究假設，不是預測；此歷史不代表投資有效性。"
    )
    self.stress_history_card_meta.setWordWrap(True)
    self.stress_history_card_meta.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.stress_history_card_meta.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary};"
    )
    history_card_layout.addWidget(self.stress_history_card_meta)
    history_metrics_layout = QGridLayout()
    history_metrics_layout.setContentsMargins(0, 2, 0, 0)
    history_metrics_layout.setHorizontalSpacing(12)
    history_metrics_layout.setVerticalSpacing(2)
    self.stress_history_metric_values: dict[str, QLabel] = {}
    for column, (key, title) in enumerate(
        (
            ("base_market_value", "基準市值（TWD）"),
            ("stressed_market_value", "壓力後市值（TWD）"),
            ("value_delta", "原始變動（TWD）"),
        )
    ):
        heading = QLabel(title)
        heading.setWordWrap(True)
        heading.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        value_label = QLabel("未提供")
        value_label.setWordWrap(True)
        value_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        value_label.setMinimumWidth(0)
        value_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 600;"
        )
        history_metrics_layout.addWidget(heading, 0, column)
        history_metrics_layout.addWidget(value_label, 1, column)
        self.stress_history_metric_values[key] = value_label
        history_metrics_layout.setColumnStretch(column, 1)
    history_card_layout.addLayout(history_metrics_layout)
    history_stress_layout.addWidget(self.stress_history_card)

    self.stress_history_positions_group = QWidget()
    history_positions_outer_layout = QVBoxLayout(self.stress_history_positions_group)
    history_positions_outer_layout.setContentsMargins(0, 0, 0, 0)
    history_positions_outer_layout.setSpacing(2)
    self.stress_history_positions_toggle = QToolButton()
    self.stress_history_positions_toggle.setText("本次保存的逐列結果")
    self.stress_history_positions_toggle.setCheckable(True)
    self.stress_history_positions_toggle.setChecked(False)
    self.stress_history_positions_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    self.stress_history_positions_toggle.setArrowType(Qt.RightArrow)
    self.stress_history_positions_toggle.toggled.connect(
        self._toggle_stress_history_positions
    )
    history_positions_outer_layout.addWidget(self.stress_history_positions_toggle)
    self.stress_history_positions_body = QWidget()
    self.stress_history_positions_body.setVisible(False)
    history_positions_layout = QVBoxLayout(self.stress_history_positions_body)
    history_positions_layout.setContentsMargins(8, 2, 8, 6)
    history_positions_layout.setSpacing(4)
    self.stress_history_positions_summary = QLabel(
        "明選一筆已保存紀錄後，檢視其保存的逐列結果。"
    )
    self.stress_history_positions_summary.setWordWrap(True)
    self.stress_history_positions_summary.setTextFormat(Qt.PlainText)
    self.stress_history_positions_summary.setTextInteractionFlags(
        Qt.TextSelectableByMouse
    )
    history_positions_layout.addWidget(self.stress_history_positions_summary)
    self.stress_history_positions_table = QTableView()
    apply_financial_table_style(self.stress_history_positions_table)
    self.stress_history_positions_table.setSelectionBehavior(QTableView.SelectRows)
    self.stress_history_positions_table.setSortingEnabled(False)
    self.stress_history_positions_table.horizontalHeader().setStretchLastSection(True)
    self.stress_history_positions_table.setMinimumHeight(0)
    self.stress_history_positions_table.setMaximumHeight(190)
    self.stress_history_positions_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    history_positions_layout.addWidget(self.stress_history_positions_table)
    self.stress_history_position_detail = QLabel(
        "選取一列可核對該列保存的報價來源指紋。"
    )
    self.stress_history_position_detail.setWordWrap(True)
    self.stress_history_position_detail.setTextFormat(Qt.PlainText)
    self.stress_history_position_detail.setTextInteractionFlags(
        Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
    )
    self.stress_history_position_detail.setAccessibleName(
        "已保存歷史所選持倉逐列報價來源完整資料"
    )
    history_positions_layout.addWidget(self.stress_history_position_detail)
    history_positions_outer_layout.addWidget(self.stress_history_positions_body)
    history_stress_layout.addWidget(self.stress_history_positions_group)

    self.stress_history_table = QTableView()
    apply_financial_table_style(self.stress_history_table)
    self.stress_history_table.setSelectionBehavior(QTableView.SelectRows)
    self.stress_history_table.horizontalHeader().setStretchLastSection(True)
    self.stress_history_table.setSortingEnabled(False)
    self.stress_history_table.setMinimumHeight(0)
    self.stress_history_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    history_stress_layout.addWidget(self.stress_history_table)
    history_stress_layout.addStretch(1)
    self._stress_history_display_records: list[PortfolioStressHistoryRecord] = []
    self._stress_history_records_by_id: dict[str, PortfolioStressHistoryRecord] = {}
    self._stress_history_selected_record_id: str | None = None
    self._stress_history_projection = None
    self._stress_history_projection_rows_by_index: dict[int, Any] = {}
    right_widget.addTab(stress_tab, "情境壓力")

    # Right Tab 5: 策略與價格監控 (Strategy & Price Monitor)
    monitor_tab = QWidget()
    monitor_layout = QVBoxLayout(monitor_tab)
    monitor_layout.setContentsMargins(10, 10, 10, 10)
    monitor_layout.setSpacing(10)

    # 價格對比區 (Entry vs Current vs SL/TP)
    price_group = QGroupBox("價格與停損停利對照")
    price_form = QFormLayout(price_group)
    price_form.setSpacing(8)

    self.lbl_mon_entry_price = QLabel("-")
    self.lbl_mon_current_price = QLabel("-")
    self.lbl_mon_pnl_pct = QLabel("-")
    self.lbl_mon_stop_loss = QLabel("-")
    self.lbl_mon_take_profit = QLabel("-")
    self.lbl_mon_status = QLabel("-")

    price_form.addRow("進場平均成本:", self.lbl_mon_entry_price)
    price_form.addRow("最新價格:", self.lbl_mon_current_price)
    price_form.addRow("未實現損益%:", self.lbl_mon_pnl_pct)
    price_form.addRow("停損門檻 (Stop Loss):", self.lbl_mon_stop_loss)
    price_form.addRow("停利門檻 (Take Profit):", self.lbl_mon_take_profit)
    price_form.addRow("監控判定狀態:", self.lbl_mon_status)

    monitor_layout.addWidget(price_group)

    # 策略版本詳情區
    strategy_group = QGroupBox("關聯策略與回測版本")
    strategy_form = QFormLayout(strategy_group)
    strategy_form.setSpacing(8)

    self.lbl_strat_id = QLabel("-")
    self.lbl_strat_version = QLabel("-")
    self.lbl_strat_params = QLabel("-")
    self.lbl_strat_perf = QLabel("-")
    self.lbl_strat_perf.setWordWrap(True)
    self.lbl_strat_perf.setTextInteractionFlags(Qt.TextSelectableByMouse)

    strategy_form.addRow("策略 ID / 來源:", self.lbl_strat_id)
    strategy_form.addRow("推薦/版本細節:", self.lbl_strat_version)
    strategy_form.addRow("參數設定:", self.lbl_strat_params)
    strategy_form.addRow("回測/歷史績效:", self.lbl_strat_perf)

    monitor_layout.addWidget(strategy_group)
    monitor_layout.addStretch()

    right_widget.addTab(monitor_tab, "策略與價格監控")

    # Right Tab 6: 生命週期回顧 (Lifecycle Review)
    lifecycle_tab = QWidget()
    lifecycle_layout = QVBoxLayout(lifecycle_tab)
    lifecycle_layout.setContentsMargins(10, 10, 10, 10)
    lifecycle_layout.setSpacing(10)

    lifecycle_group = QGroupBox("Post-trade Attribution / Live vs Research Gap")
    lifecycle_form = QFormLayout(lifecycle_group)
    lifecycle_form.setSpacing(8)

    self.lbl_lifecycle_status = QLabel("-")
    self.lbl_lifecycle_source = QLabel("-")
    self.lbl_lifecycle_execution = QLabel("-")
    self.lbl_lifecycle_signal = QLabel("-")
    self.lbl_lifecycle_market = QLabel("-")
    self.lbl_lifecycle_data_quality = QLabel("-")
    self.lbl_lifecycle_tokens = QLabel("-")
    for label in [
        self.lbl_lifecycle_status,
        self.lbl_lifecycle_source,
        self.lbl_lifecycle_execution,
        self.lbl_lifecycle_signal,
        self.lbl_lifecycle_market,
        self.lbl_lifecycle_data_quality,
        self.lbl_lifecycle_tokens,
    ]:
        label.setWordWrap(True)

    lifecycle_form.addRow("Thesis 狀態:", self.lbl_lifecycle_status)
    lifecycle_form.addRow("來源追溯:", self.lbl_lifecycle_source)
    lifecycle_form.addRow("執行落差:", self.lbl_lifecycle_execution)
    lifecycle_form.addRow("訊號落差:", self.lbl_lifecycle_signal)
    lifecycle_form.addRow("市場體制:", self.lbl_lifecycle_market)
    lifecycle_form.addRow("資料品質:", self.lbl_lifecycle_data_quality)
    lifecycle_form.addRow("摘要 tokens:", self.lbl_lifecycle_tokens)

    lifecycle_layout.addWidget(lifecycle_group)
    lifecycle_layout.addStretch()
    right_widget.addTab(lifecycle_tab, "生命週期回顧")

    # Right Tab 7: 籌碼監控 (Chip Monitor)
    chip_tab = QWidget()
    chip_layout = QVBoxLayout(chip_tab)
    chip_layout.setContentsMargins(10, 10, 10, 10)
    chip_layout.setSpacing(10)

    # 1. 籌碼狀態與風險警告區
    chip_risk_group = QGroupBox("主力籌碼風險警示")
    chip_risk_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
    chip_risk_form = QFormLayout(chip_risk_group)
    chip_risk_form.setSpacing(8)

    self.lbl_chip_risk_level = QLabel("-")
    self.lbl_chip_consecutive = QLabel("-")
    self.lbl_chip_net_5d = QLabel("-")
    self.lbl_chip_concentration = QLabel("-")
    self.lbl_chip_reasons = QLabel("-")
    self.lbl_chip_reasons.setWordWrap(True)

    chip_risk_form.addRow("籌碼風險評級:", self.lbl_chip_risk_level)
    chip_risk_form.addRow("連續買賣超天數:", self.lbl_chip_consecutive)
    chip_risk_form.addRow("近 5 日累計淨買賣超:", self.lbl_chip_net_5d)
    chip_risk_form.addRow("主力籌碼集中度:", self.lbl_chip_concentration)
    chip_risk_form.addRow("警示原因:", self.lbl_chip_reasons)

    chip_layout.addWidget(chip_risk_group)

    # 2. 分點買賣明細表
    chip_detail_group = QGroupBox("追蹤分點近 5 日買賣明細 (張)")
    chip_detail_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
    chip_detail_layout = QVBoxLayout(chip_detail_group)
    chip_detail_layout.setContentsMargins(6, 6, 6, 6)

    self.lbl_chip_detail_empty = QLabel("目前沒有可顯示的分點明細")
    self.lbl_chip_detail_empty.setWordWrap(True)
    chip_detail_layout.addWidget(self.lbl_chip_detail_empty)

    self.chip_detail_table = QTableView()
    apply_financial_table_style(self.chip_detail_table)
    self.chip_detail_table.setSelectionBehavior(QTableView.SelectRows)
    self.chip_detail_table.horizontalHeader().setStretchLastSection(True)
    self.chip_detail_table.setVisible(False)
    chip_detail_layout.addWidget(self.chip_detail_table)

    chip_layout.addWidget(chip_detail_group)

    # 3. 下鑽詳細主力流向按鈕
    self.btn_drill_down_chip = QPushButton("下鑽詳細主力流向")
    self.btn_drill_down_chip.setProperty("variant", "primary")
    self.btn_drill_down_chip.clicked.connect(self._on_drill_down_chip_clicked)
    chip_layout.addWidget(self.btn_drill_down_chip)
    chip_layout.addStretch(1)

    right_widget.addTab(chip_tab, "籌碼監控")

    # Right Tab 8: 資料稽核 (Data Audit & Isolation)
    audit_tab = QWidget()
    audit_tab.setObjectName("portfolioDataAuditTab")
    audit_layout = QVBoxLayout(audit_tab)
    audit_layout.setContentsMargins(10, 10, 10, 10)
    audit_layout.setSpacing(8)
    audit_group = QGroupBox("帳本隔離與資料稽核口徑")
    audit_group_layout = QVBoxLayout(audit_group)
    audit_group_layout.setSpacing(6)
    self.audit_account_basis_label = QLabel(
        "帳本隔離規則：真實／手動帳、使用者聲明研究帳、Paper 模擬帳各自獨立計價；缺件顯示未知，不補零、不跨帳合併。"
    )
    self.audit_account_basis_label.setObjectName("portfolioAuditAccountBasis")
    self.audit_account_basis_label.setWordWrap(True)
    self.audit_account_basis_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    audit_group_layout.addWidget(self.audit_account_basis_label)
    self.audit_freshness_label = QLabel(
        "此處為帳本隔離說明；逐筆來源、日期與缺漏請至所選帳本的持倉明細，或 Paper 頁展開「來源與完整診斷」。"
    )
    self.audit_freshness_label.setObjectName("portfolioAuditFreshness")
    self.audit_freshness_label.setWordWrap(True)
    self.audit_freshness_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    audit_group_layout.addWidget(self.audit_freshness_label)
    audit_layout.addWidget(audit_group)
    audit_layout.addStretch(1)
    right_widget.addTab(audit_tab, "資料稽核")


    return paper_scroll, stress_tab, monitor_tab, lifecycle_tab, chip_tab, audit_tab
