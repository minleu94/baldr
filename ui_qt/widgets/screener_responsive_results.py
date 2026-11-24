"""同一來源的名單與詳情依可用寬度並列或切頁。"""

from __future__ import annotations

from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QWidget


class ScreenerResponsiveResults(QWidget):
    """保留兩個原生頁面及其選取，不複製來源狀態。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pages: list[QWidget] = []
        self._current = 0
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)

    def addWidget(self, widget: QWidget) -> int:  # noqa: N802 - 與既有頁面呼叫相容
        index = len(self._pages)
        self._pages.append(widget)
        self._layout.addWidget(widget, 2 if index == 0 else 1)
        self._sync_visibility()
        return index

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if 0 <= index < len(self._pages):
            self._current = index
            self._sync_visibility()

    def currentIndex(self) -> int:  # noqa: N802
        return self._current

    def _sync_visibility(self) -> None:
        wide_detail = self.width() >= 760 and self._current == 1
        for index, page in enumerate(self._pages):
            page.setVisible(index == self._current or (wide_detail and index == 0))

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_visibility()
