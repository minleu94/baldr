"""觀察狀態控制項，與資料讀寫分離。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QGroupBox, QLabel, QPushButton, QVBoxLayout

from ui_qt.theme import MIDNIGHT_ANALYST


def build_observation_controls(edit_reason, set_state):
    parts = SimpleNamespace()
    parts.observation_group = QGroupBox("收藏理由與查看狀態")
    layout = QVBoxLayout(parts.observation_group)
    parts.observation_reason_label = QLabel("收藏理由：尚未選取")
    parts.observation_reason_label.setTextFormat(Qt.PlainText)
    parts.observation_reason_label.setWordWrap(True)
    parts.observation_change_label = QLabel("較前變化：未知；沒有同源比較資料。")
    parts.observation_change_label.setTextFormat(Qt.PlainText)
    parts.observation_change_label.setWordWrap(True)
    parts.observation_state_label = QLabel("查看狀態：尚未選取；私人理由與狀態不改研究證據。")
    parts.observation_state_label.setWordWrap(True)
    for label in (parts.observation_reason_label, parts.observation_change_label, parts.observation_state_label):
        layout.addWidget(label)
    actions = QGridLayout()
    parts.pending_observation_button = QPushButton("待查看")
    parts.pending_observation_button.setObjectName("watchlistPendingObservationButton")
    parts.confirm_observation_button = QPushButton("已確認查看")
    parts.later_observation_button = QPushButton("稍後查看")
    parts.edit_observation_reason_button = QPushButton("編輯收藏理由")
    colors = {
        parts.pending_observation_button: MIDNIGHT_ANALYST.accent,
        parts.confirm_observation_button: MIDNIGHT_ANALYST.status_success,
        parts.later_observation_button: MIDNIGHT_ANALYST.status_info,
    }
    for button, color in colors.items():
        button.setCheckable(True)
        button.setStyleSheet(
            f"QPushButton {{ border-radius: 5px; padding: 4px 10px; }} "
            f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; "
            f"color: {color}; border: 1px solid {color}; font-weight: 700; }}"
        )
    parts.edit_observation_reason_button.clicked.connect(edit_reason)
    parts.pending_observation_button.clicked.connect(lambda: set_state("pending"))
    parts.confirm_observation_button.clicked.connect(lambda: set_state("confirmed"))
    parts.later_observation_button.clicked.connect(lambda: set_state("deferred"))
    parts._observation_buttons = (
        parts.pending_observation_button, parts.confirm_observation_button,
        parts.later_observation_button, parts.edit_observation_reason_button,
    )
    for index, button in enumerate(parts._observation_buttons):
        button.setEnabled(False)
        actions.addWidget(button, index // 2, index % 2)
    layout.addLayout(actions)
    return parts
