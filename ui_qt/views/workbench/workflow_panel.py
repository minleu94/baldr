"""Workbench 的研究工作流程導覽區。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from app_module.research_session import format_research_workflow_path
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel


def build_workflow_panel(callbacks):
    components = SimpleNamespace()
    workflow_panel = CollapsibleSectionPanel(
        "單一路徑 / Research Workflow",
        collapsed=True,
        subtitle="從資料核對到選股與研究紀錄的標準唯讀路徑",
    )
    components.workflow_collapsible = workflow_panel
    components.workflow_section_title = workflow_panel.title_label
    components.workflow_path_label = QLabel(
        "路徑：" + format_research_workflow_path()
    )
    components.workflow_path_label.setWordWrap(True)
    components.workflow_path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    components.workflow_path_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
    )
    workflow_panel.content_layout.addWidget(components.workflow_path_label)
    workflow_path_layout = QHBoxLayout()
    workflow_path_layout.setContentsMargins(0, 0, 0, 0)
    workflow_path_layout.setSpacing(6)
    components.workflow_path_layout = workflow_path_layout
    components.workflow_path_buttons: dict[str, QPushButton] = {}
    for key, label, callback, tooltip in (
        (
            "market",
            "1 市場總覽",
            callbacks.navigate_to_daily_decision_callback,
            "前往市場總覽，確認市場與風險焦點。",
        ),
        (
            "industry",
            "2 產業探索",
            callbacks.navigate_to_market_explore_callback,
            "前往市場探索，人工比對產業與關鍵股。",
        ),
        (
            "watchlist",
            "4 觀察清單",
            callbacks.navigate_to_watchlist_callback,
            "前往觀察清單，查看研究／等待／買進候選的來源理由。",
        ),
        (
            "portfolio",
            "5 持倉覆盤",
            callbacks.navigate_to_portfolio_callback,
            "前往持倉管理，查看持有／減碼／退出候選與權重差距。",
        ),
    ):
        button = QPushButton(label)
        button.setProperty("variant", "secondary")
        button.setToolTip(tooltip)
        button.setAccessibleName(label)
        button.setEnabled(callback is not None)
        if callback is not None:
            button.clicked.connect(callback)
        workflow_path_layout.addWidget(button)
        components.workflow_path_buttons[key] = button
    workflow_path_layout.addStretch()
    workflow_panel.content_layout.addLayout(workflow_path_layout)
    components.workflow_path_note = callbacks._make_state_label()
    components.workflow_path_note.setText(
        "第 3 段『個股研究』可由每日候選直接開啟，也可從市場焦點、觀察清單或持倉列選取；"
        "此處不自動新增候選，也不自動下單。"
    )
    workflow_panel.content_layout.addWidget(components.workflow_path_note)
    return components
