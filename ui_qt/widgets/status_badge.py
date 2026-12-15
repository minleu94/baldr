"""全站共用狀態徽章與唯讀脈絡橫條（以 QSS statusTone 屬性驅動，不重建龐大行內樣式）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QWidget


_TONE_ALIASES: dict[str, str] = {
    "neutral": "neutral",
    "unknown": "neutral",
    "off": "neutral",
    "read_only": "neutral",
    "info": "info",
    "observed": "info",
    "manual_observed": "info",
    "success": "success",
    "ready": "success",
    "done": "success",
    "passed": "success",
    "warning": "warning",
    "estimated": "warning",
    "degraded": "warning",
    "action_required": "warning",
    "manual_required": "warning",
    "waiting_for_time": "warning",
    "error": "error",
    "missing": "error",
    "blocked": "error",
    "critical": "error",
    "danger": "error",
}


def normalize_status_tone(tone: str | None) -> str:
    """將各頁面狀態／品質詞彙正規化為標準 statusTone（neutral/info/success/warning/error）。"""
    key = str(tone or "").strip().lower()
    return _TONE_ALIASES.get(key, "neutral")


def _repolish_widget(widget: QWidget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


class StatusBadge(QLabel):
    """緊湊型唯讀狀態膠囊徽章，透過 QSS [statusTone=...] 套用 MIDNIGHT_ANALYST 語意色。"""

    def __init__(
        self,
        text: str = "",
        tone: str = "neutral",
        parent: QWidget | None = None,
        *,
        quality: str | None = None,
    ) -> None:
        super().__init__(text, parent)
        self._status_tone = "neutral"
        self.setObjectName("baldrStatusBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(22)
        self.set_tone(quality if quality is not None else tone)

    def status_tone(self) -> str:
        return self._status_tone

    def set_tone(self, tone: str) -> None:
        canonical = normalize_status_tone(tone)
        self._status_tone = canonical
        self.setProperty("statusTone", canonical)
        _repolish_widget(self)

    def set_quality(self, quality: str) -> None:
        """舊版品質欄位別名，內部統一對應至標準 statusTone。"""
        self.set_tone(quality)


class ContextBanner(QFrame):
    """低對比唯讀脈絡橫條，透過 QSS [statusTone=...] 控制色系，不含輸入框邊框與焦點光暈。"""

    def __init__(
        self,
        text: str = "",
        *,
        tone: str = "neutral",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._status_tone = "neutral"
        self.setObjectName("baldrContextBanner")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(8)
        self.label = QLabel(text, self)
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(0)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label.setStyleSheet("border: none; background: transparent; font-size: 9.5pt;")
        layout.addWidget(self.label, 1)
        self.set_tone(tone)

    def status_tone(self) -> str:
        return self._status_tone

    def set_text(self, text: str) -> None:
        self.label.setText(text)

    def set_tone(self, tone: str) -> None:
        canonical = normalize_status_tone(tone)
        self._status_tone = canonical
        self.setProperty("statusTone", canonical)
        self.label.setProperty("statusTone", canonical)
        _repolish_widget(self)
        _repolish_widget(self.label)
