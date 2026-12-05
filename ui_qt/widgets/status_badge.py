"""全站共用狀態徽章與唯讀脈絡橫條（取代偽裝成輸入框的長橫條）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


_TONE_COLORS = {
    "neutral": (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_secondary),
    "info": (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.status_info, MIDNIGHT_ANALYST.status_info),
    "success": (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.status_success, MIDNIGHT_ANALYST.status_success),
    "warning": (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning),
    "error": (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.status_error, MIDNIGHT_ANALYST.status_error),
}


class StatusBadge(QLabel):
    """緊湊型唯讀狀態膠囊徽章，全部採用 MIDNIGHT_ANALYST Token。"""

    def __init__(self, text: str = "", tone: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("baldrStatusBadge")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        bg, border, fg = _TONE_COLORS.get(tone, _TONE_COLORS["neutral"])
        self.setStyleSheet(
            f"QLabel#baldrStatusBadge {{ background: {bg}; color: {fg}; "
            f"border: 1px solid {border}; border-radius: {MIDNIGHT_ANALYST.radius_badge}px; "
            "padding: 2px 8px; font-size: 9pt; font-weight: 700; }}"
        )


class ContextBanner(QFrame):
    """低對比唯讀脈絡橫條，不含輸入框邊框與焦點光暈。"""

    def __init__(
        self,
        text: str = "",
        *,
        tone: str = "neutral",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("baldrContextBanner")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(8)
        self.label = QLabel(text, self)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.label, 1)
        self.set_tone(tone)

    def set_text(self, text: str) -> None:
        self.label.setText(text)

    def set_tone(self, tone: str) -> None:
        _bg, border, fg = _TONE_COLORS.get(tone, _TONE_COLORS["neutral"])
        self.setStyleSheet(
            f"QFrame#baldrContextBanner {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {border}; border-radius: {MIDNIGHT_ANALYST.radius_badge}px; }}"
        )
        self.label.setStyleSheet(f"color: {fg}; font-size: 9.5pt; border: none; background: transparent;")
