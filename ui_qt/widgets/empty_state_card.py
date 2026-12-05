"""全站共用空狀態卡片（標題、原因說明與緊鄰 Primary CTA 按鈕）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


class EmptyStateCard(QFrame):
    """統一空狀態與引導卡片，限制最大寬度避免標題與動作按鈕被拉開至兩端。"""

    def __init__(
        self,
        title: str,
        message: str,
        *,
        action_text: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("midnightEmptyState")
        self.setMaximumWidth(780)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setStyleSheet(
            f"QFrame#midnightEmptyState {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px dashed {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )

        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(16)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)
        self.title_label = QLabel(title, self)
        self.title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 700; border: none;"
        )
        self.message_label = QLabel(message, self)
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt; border: none;"
        )
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.message_label)
        outer.addLayout(text_col, 1)

        self.action_button: QPushButton | None = None
        if action_text:
            btn = QPushButton(action_text, self)
            btn.setProperty("variant", "primary")
            btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            outer.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
            self.action_button = btn

    def set_content(self, title: str, message: str) -> None:
        self.title_label.setText(title)
        self.message_label.setText(message)
