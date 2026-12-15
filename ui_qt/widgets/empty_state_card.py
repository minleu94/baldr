"""全站共用空狀態／載入／錯誤／不可用引導卡片（支援模式語意、原因說明與單一 Primary CTA）。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.status_badge import StatusBadge


_MODE_SETTINGS: dict[str, tuple[str, str, str]] = {
    # mode -> (cardTone, badge_text, badge_tone)
    "empty": ("default", "", "neutral"),
    "loading": ("info", "載入中", "info"),
    "error": ("error", "讀取失敗", "error"),
    "unavailable": ("warning", "暫不可用", "warning"),
}


class EmptyStateCard(QFrame):
    """統一空狀態、載入、錯誤與不可用引導卡片，限制最大寬度並提供單一主要動作按鈕。"""

    def __init__(
        self,
        title: str,
        message: str,
        *,
        mode: str = "empty",
        action_text: str | None = None,
        on_action: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._mode = "empty"
        self.setObjectName("midnightEmptyState")
        self.setMaximumWidth(780)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(
            MIDNIGHT_ANALYST.space_lg,
            14,
            MIDNIGHT_ANALYST.space_lg,
            14,
        )
        outer.setSpacing(MIDNIGHT_ANALYST.space_lg)

        text_col = QVBoxLayout()
        text_col.setSpacing(MIDNIGHT_ANALYST.space_xs)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(MIDNIGHT_ANALYST.space_sm)

        self.mode_badge = StatusBadge("", tone="neutral", parent=self)
        self.mode_badge.setVisible(False)
        title_row.addWidget(self.mode_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self.title_label = QLabel(title, self)
        self.title_label.setProperty("role", "section-title")
        self.title_label.setWordWrap(True)
        self.title_label.setMinimumWidth(0)
        self.title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 700; border: none;"
        )
        title_row.addWidget(self.title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        text_col.addLayout(title_row)

        self.message_label = QLabel(message, self)
        self.message_label.setProperty("role", "muted")
        self.message_label.setWordWrap(True)
        self.message_label.setMinimumWidth(0)
        self.message_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt; border: none;"
        )
        text_col.addWidget(self.message_label)
        outer.addLayout(text_col, 1)

        self.action_button: QPushButton | None = None
        if action_text:
            btn = QPushButton(action_text, self)
            btn.setProperty("variant", "primary")
            btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            if callable(on_action):
                btn.clicked.connect(on_action)
            outer.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
            self.action_button = btn

        self.set_mode(mode)

    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str) -> None:
        normalized = str(mode or "empty").strip().lower()
        if normalized not in _MODE_SETTINGS:
            normalized = "empty"
        self._mode = normalized
        card_tone, badge_text, badge_tone = _MODE_SETTINGS[normalized]
        self.setProperty("cardTone", card_tone)
        if badge_text:
            self.mode_badge.setText(badge_text)
            self.mode_badge.set_tone(badge_tone)
            self.mode_badge.setVisible(True)
        else:
            self.mode_badge.setVisible(False)
        style = self.style()
        if style is not None:
            style.unpolish(self)
            style.polish(self)
        self.update()

    def set_content(
        self,
        title: str,
        message: str,
        *,
        mode: str | None = None,
        action_text: str | None = None,
    ) -> None:
        self.title_label.setText(title)
        self.message_label.setText(message)
        if mode is not None:
            self.set_mode(mode)
        if action_text is not None and self.action_button is not None:
            self.action_button.setText(action_text)
