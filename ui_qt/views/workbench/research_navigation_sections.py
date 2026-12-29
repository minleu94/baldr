"""工作台保存研究、持倉健康與下鑽入口面板。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton


def build_research_navigation_sections(
    content_layout, panel_with_title, make_state_label, make_table, make_detail_box,
    make_drilldown_button, position_model, position_selected, position_selected_dynamic,
    open_position, toggle_position_detail, clear_manual, daily_callback, market_callback,
    evidence_callback, portfolio_callback,
):
    parts = SimpleNamespace()
    manual_research_panel, parts.manual_research_section_title = panel_with_title(
        "所選保存結果 Advice"
    )
    parts.manual_research_panel = manual_research_panel
    parts.manual_research_status = QLabel(
        "尚未明選保存結果。到「綜合選股」選取已核驗的保存推薦結果後，可送來此處產生指定結果的 Advice。"
    )
    parts.manual_research_status.setObjectName("manualSavedResearchStatus")
    parts.manual_research_status.setWordWrap(True)
    parts.manual_research_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
    manual_research_panel.layout.addWidget(parts.manual_research_status)
    parts.manual_research_clear_button = QPushButton("清除此保存結果")
    parts.manual_research_clear_button.setProperty("variant", "secondary")
    parts.manual_research_clear_button.clicked.connect(
        clear_manual
    )
    manual_research_panel.layout.addWidget(parts.manual_research_clear_button)
    parts.manual_research_text = QPlainTextEdit()
    parts.manual_research_text.setObjectName("manualSavedResearchDetails")
    parts.manual_research_text.setReadOnly(True)
    parts.manual_research_text.setMinimumHeight(190)
    parts.manual_research_text.setMaximumHeight(380)
    parts.manual_research_text.setPlaceholderText("明選結果後，這裡會顯示原保存日期及研究判讀。")
    parts.manual_research_text.hide()
    manual_research_panel.layout.addWidget(parts.manual_research_text)
    parts.manual_research_clear_button.hide()
    manual_research_panel.hide()
    content_layout.addWidget(manual_research_panel)

    position_health_panel, parts.position_health_section_title = panel_with_title(
        "持倉健康／退出候選 / Paper Position Health"
    )
    parts.position_health_panel = position_health_panel
    parts.position_health_summary_label = make_state_label()
    parts.position_health_table = make_table(position_model)
    parts.position_health_table.clicked.connect(position_selected)
    parts.position_health_table.selectionModel().currentRowChanged.connect(
        lambda current, _previous: position_selected_dynamic(current)
    )
    parts.position_health_open_portfolio_button = QPushButton("在模擬帳持倉健康查看此部位")
    parts.position_health_open_portfolio_button.setEnabled(False)
    parts.position_health_open_portfolio_button.setToolTip(
        "先明選部位；持倉頁重新讀取後，帳本、日期與來源版本相同才定位。"
    )
    parts.position_health_open_portfolio_button.clicked.connect(
        open_position
    )
    parts.position_health_detail_button = QPushButton("查看 Position Health 技術詳情")
    parts.position_health_detail_button.setProperty("variant", "secondary")
    parts.position_health_detail_button.setCheckable(True)
    parts.position_health_detail_button.setAccessibleName("查看 Position Health 技術詳情")
    parts.position_health_detail_button.setToolTip(
        "展開來源 hash、available_at、identity、why／why-not 與安全邊界；唯讀。"
    )
    parts.position_health_detail_button.toggled.connect(
        toggle_position_detail
    )
    parts.position_health_detail_label = make_detail_box()
    parts.position_health_detail_label.setVisible(False)
    position_health_panel.layout.addWidget(parts.position_health_summary_label)
    position_health_panel.layout.addWidget(parts.position_health_table)
    position_health_panel.layout.addWidget(parts.position_health_open_portfolio_button)
    position_health_panel.layout.addWidget(parts.position_health_detail_button)
    position_health_panel.layout.addWidget(parts.position_health_detail_label)
    content_layout.addWidget(position_health_panel)

    drilldown_panel, parts.drilldown_section_title = panel_with_title("操作下鑽 / Drill-down")
    drilldown_layout = QHBoxLayout()
    drilldown_layout.setContentsMargins(0, 0, 0, 0)
    drilldown_layout.setSpacing(8)
    parts.drilldown_layout = drilldown_layout
    parts.daily_decision_button = make_drilldown_button(
        "開啟市場總覽",
        daily_callback,
        "切到市場探索的唯一市場總覽；Workbench 不持有第二份 Decision Desk。",
    )
    parts.market_explore_button = make_drilldown_button(
        "開啟市場探索",
        market_callback,
        "切到市場探索工作區，供人工研究與比對。",
    )
    parts.evidence_review_button = make_drilldown_button(
        "開啟證據覆盤",
        evidence_callback,
        "切到策略回測內的證據覆盤，不啟用排程器。",
    )
    parts.portfolio_button = make_drilldown_button(
        "開啟持倉管理",
        portfolio_callback,
        "切到持倉管理頁做人工覆盤，不產生買賣建議。",
    )
    drilldown_layout.addWidget(parts.daily_decision_button)
    drilldown_layout.addWidget(parts.market_explore_button)
    drilldown_layout.addWidget(parts.evidence_review_button)
    drilldown_layout.addWidget(parts.portfolio_button)
    drilldown_layout.addStretch()
    drilldown_panel.layout.addLayout(drilldown_layout)
    content_layout.addWidget(drilldown_panel)

    return parts
