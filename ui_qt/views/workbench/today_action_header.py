"""今日行動區標題與主要控制項。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


def build_today_action_header(on_primary_action, on_refresh):
    controls = SimpleNamespace()
    header = QWidget()
    header_layout = QBoxLayout(QBoxLayout.LeftToRight, header)
    header_layout.setContentsMargins(0, 0, 0, 0)
    header_layout.setSpacing(8)
    controls.today_action_header_layout = header_layout
    title_hint_row = QHBoxLayout()
    title_hint_row.setContentsMargins(0, 0, 0, 0)
    title_hint_row.setSpacing(8)
    controls.today_action_title = QLabel("下一步")
    title_font = QFont()
    title_font.setPointSize(11)
    title_font.setBold(True)
    controls.today_action_title.setFont(title_font)
    controls.today_action_title.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 5px; "
        "padding: 2px 8px; font-size: 9pt; font-weight: 600;"
    )
    controls.today_action_hint_label = QLabel("")
    controls.today_action_hint_label.setWordWrap(True)
    controls.today_action_hint_label.setMinimumWidth(0)
    controls.today_action_hint_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt; border: none;"
    )
    title_hint_row.addWidget(controls.today_action_title, 0, Qt.AlignVCenter)
    title_hint_row.addWidget(controls.today_action_hint_label, 1, Qt.AlignVCenter)
    header_layout.addLayout(title_hint_row, 1)

    action_btns_row = QHBoxLayout()
    action_btns_row.setContentsMargins(0, 0, 0, 0)
    action_btns_row.setSpacing(6)
    controls.primary_action_button = QPushButton("開始今天的檢查")
    controls.primary_action_button.setObjectName("todayPrimaryAction")
    controls.primary_action_button.setProperty("variant", "secondary")
    controls.primary_action_button.setMinimumHeight(28)
    controls.primary_action_button.setToolTip(
        "只會帶你前往既有工作區；不會更新資料、執行策略、寫入持倉或交易。"
    )
    controls.primary_action_button.clicked.connect(on_primary_action)
    action_btns_row.addWidget(controls.primary_action_button)

    controls.refresh_button = QPushButton("重新整理狀態")
    controls.refresh_button.setProperty("variant", "secondary")
    controls.refresh_button.setMinimumHeight(28)
    controls.refresh_button.setAccessibleName("重新整理工作台狀態")
    controls.refresh_button.setAccessibleDescription(
        "重新讀取唯讀 Workbench 狀態；失敗時保留最後可信資料並標示 stale。"
    )
    controls.refresh_button.setToolTip("重新讀取既有的唯讀工作台狀態。")
    controls.refresh_button.clicked.connect(on_refresh)
    action_btns_row.addWidget(controls.refresh_button)
    header_layout.addLayout(action_btns_row, 0)
    controls.header = header
    return controls
