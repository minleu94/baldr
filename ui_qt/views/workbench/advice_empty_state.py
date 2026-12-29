"""Advice 載入失敗時的診斷與導引元件。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


def build_advice_empty_state(advice_panel, toggle_diagnostics, navigate):
    parts = SimpleNamespace()
    # 建立 Advice 狀態訊息、可展開診斷及唯讀導引
    parts.advice_empty_widget = QWidget()
    parts.advice_empty_layout = QVBoxLayout(parts.advice_empty_widget)
    parts.advice_empty_layout.setContentsMargins(0, 0, 0, 0)
    parts.advice_empty_label = QLabel("")
    parts.advice_empty_label.setWordWrap(True)
    parts.advice_empty_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    parts.advice_empty_label.setStyleSheet(f"padding: 10px; background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary}; border-radius: 6px; border: 1px solid {MIDNIGHT_ANALYST.border};")
    parts.advice_empty_layout.addWidget(parts.advice_empty_label)

    parts.advice_technical_diagnostics_button = QPushButton("查看技術診斷")
    parts.advice_technical_diagnostics_button.setProperty("variant", "ghost")
    parts.advice_technical_diagnostics_button.setCheckable(True)
    parts.advice_technical_diagnostics_button.setSizePolicy(
        QSizePolicy.Policy.Fixed,
        QSizePolicy.Policy.Fixed,
    )
    parts.advice_technical_diagnostics_button.setAccessibleName("查看 Advice 技術診斷")
    parts.advice_technical_diagnostics_button.setAccessibleDescription(
        "展開或收合本次 Advice 載入狀態的原始代碼與診斷文字。"
    )
    parts.advice_technical_diagnostics_button.toggled.connect(
        toggle_diagnostics
    )
    diagnostics_actions = QHBoxLayout()
    diagnostics_actions.setContentsMargins(0, 0, 0, 0)
    diagnostics_actions.addWidget(parts.advice_technical_diagnostics_button)
    diagnostics_actions.addStretch(1)
    parts.advice_empty_layout.addLayout(diagnostics_actions)

    parts.advice_technical_diagnostics_text = QPlainTextEdit()
    parts.advice_technical_diagnostics_text.setObjectName("adviceTechnicalDiagnostics")
    parts.advice_technical_diagnostics_text.setReadOnly(True)
    parts.advice_technical_diagnostics_text.setLineWrapMode(QPlainTextEdit.WidgetWidth)
    parts.advice_technical_diagnostics_text.setMaximumHeight(160)
    parts.advice_technical_diagnostics_text.setAccessibleName("Advice 原始狀態與技術診斷")
    parts.advice_technical_diagnostics_text.setAccessibleDescription(
        "可選取並複製原始狀態代碼及載入診斷，供維護者查核。"
    )
    parts.advice_technical_diagnostics_text.setVisible(False)
    parts.advice_empty_layout.addWidget(parts.advice_technical_diagnostics_text)

    # 唯讀導引按鈕列
    nav_buttons_row = QHBoxLayout()
    parts.nav_to_update_btn = QPushButton("前往數據更新工作台")
    parts.nav_to_update_btn.setProperty("variant", "secondary")
    parts.nav_to_update_btn.clicked.connect(lambda: navigate("update"))

    parts.nav_to_recommend_btn = QPushButton("前往綜合選股")
    parts.nav_to_recommend_btn.setProperty("variant", "secondary")
    parts.nav_to_recommend_btn.clicked.connect(lambda: navigate("recommendation"))

    nav_buttons_row.addWidget(parts.nav_to_update_btn)
    nav_buttons_row.addWidget(parts.nav_to_recommend_btn)
    nav_buttons_row.addStretch()
    parts.advice_empty_layout.addLayout(nav_buttons_row)

    advice_panel.layout.addWidget(parts.advice_empty_widget)
    parts.advice_empty_widget.setVisible(False)

    return parts
