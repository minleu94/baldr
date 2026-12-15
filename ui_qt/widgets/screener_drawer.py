"""綜合選股的互斥覆蓋面板，暫時借用來源原有條件控制。"""

from __future__ import annotations

from dataclasses import dataclass
from shiboken6 import isValid

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST


@dataclass(slots=True)
class _BorrowedControl:
    widget: QWidget
    owner: QWidget
    layout: QBoxLayout
    index: int
    stretch: int
    alignment: Qt.AlignmentFlag
    was_hidden: bool
    placeholder: QWidget


class _ControlPlaceholder(QWidget):
    """保留被借用控件的版面提示，不保存條件或來源狀態。"""

    def __init__(self, widget: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self._size_hint = widget.sizeHint()
        self._minimum_size_hint = widget.minimumSizeHint()
        self.setSizePolicy(widget.sizePolicy())
        self.setMinimumSize(widget.minimumSize())
        self.setMaximumSize(widget.maximumSize())
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self._size_hint

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self._minimum_size_hint


class ScreenerDrawer(QFrame):
    """疊在工作區上方；切換面板不移動底下的結果表。"""

    closed = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("screenerOverlayDrawer")
        self.setStyleSheet(
            f"QFrame#screenerOverlayDrawer {{background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border};}}"
        )
        self._borrowed: _BorrowedControl | None = None
        self._active_page = ""
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        header = QHBoxLayout()
        self.title = QLabel()
        self.title.setAccessibleName("目前開啟的選股面板")
        self.title.setStyleSheet("font-weight: 600;")
        header.addWidget(self.title, 1)
        self.close_button = QPushButton("關閉")
        self.close_button.clicked.connect(self.close_panel)
        header.addWidget(self.close_button)
        root.addLayout(header)
        self.subtitle = QLabel()
        self.subtitle.setWordWrap(True)
        self.subtitle.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;")
        self.subtitle.hide()
        root.addWidget(self.subtitle)
        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        self.source_layout = self._make_page()
        self.conditions_layout = self._make_page()
        self.conditions_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.funnel_layout = self._make_page()
        self.hide()

    def _make_page(self) -> QVBoxLayout:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(page)
        self.pages.addWidget(scroll)
        return layout

    @property
    def active_page(self) -> str:
        return self._active_page

    def open_panel(self, page: str) -> None:
        positions = {
            "source": (0, "研究來源", "選擇資料來源並先完成核驗，再回左側組合或右側查詢。"),
            "conditions": (1, "自訂條件", "在此調整目前來源的進階條件與排序；完成後按「重新查詢」。"),
            "funnel": (2, "母體漏斗", "檢視目前查詢結果的母體涵蓋、品質排除與符合筆數分布。"),
        }
        if page not in positions:
            raise ValueError("未知選股面板")
        if page == self._active_page and not self.isHidden():
            self.close_panel()
            return
        if page != "conditions":
            self.restore_control()
        index, title, subtitle = positions[page]
        self.pages.setCurrentIndex(index)
        self._active_page = page
        self.title.setText(title)
        self.subtitle.setText(subtitle)
        self.subtitle.show()
        self.show()
        self.raise_()
        self.close_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def borrow_control(self, widget: QWidget) -> bool:
        """只借用可精確歸還的原控件，避免建立另一份條件狀態。"""
        if self._borrowed is not None and self._borrowed.widget is widget:
            return True
        self.restore_control()
        owner = widget.parentWidget()
        layout = owner.layout() if owner is not None else None
        if owner is None or not isinstance(layout, QBoxLayout):
            return False
        index = layout.indexOf(widget)
        if index < 0:
            return False
        item = layout.itemAt(index)
        if item is None:
            return False
        try:
            alignment = item.alignment()
        finally:
            # 立即釋放 QWidgetItem wrapper，避免後續 removeWidget／setParent 留下懸空別名。
            del item
        stretch = layout.stretch(index)
        was_hidden = widget.isHidden()
        placeholder = _ControlPlaceholder(widget, owner)
        borrowed = _BorrowedControl(
            widget, owner, layout, index, stretch, alignment,
            was_hidden, placeholder,
        )
        layout.removeWidget(widget)
        conditions_page = self.conditions_layout.parentWidget()
        if conditions_page is not None:
            widget.setParent(conditions_page)
        layout.insertWidget(index, placeholder, borrowed.stretch, borrowed.alignment)
        placeholder.setVisible(not borrowed.was_hidden)
        self.conditions_layout.addWidget(widget)
        widget.show()
        self._borrowed = borrowed
        return True

    def restore_control(self) -> None:
        borrowed = self._borrowed
        if borrowed is None:
            return
        self._borrowed = None
        if not isValid(borrowed.widget):
            if isValid(borrowed.placeholder):
                if isValid(borrowed.layout):
                    borrowed.layout.removeWidget(borrowed.placeholder)
                borrowed.placeholder.hide()
                borrowed.placeholder.setParent(None)
                borrowed.placeholder.deleteLater()
            return
        self.conditions_layout.removeWidget(borrowed.widget)
        if not isValid(borrowed.owner) or not isValid(borrowed.layout):
            if isValid(borrowed.placeholder):
                borrowed.placeholder.hide()
                borrowed.placeholder.setParent(None)
                borrowed.placeholder.deleteLater()
            borrowed.widget.hide()
            borrowed.widget.setParent(None)
            borrowed.widget.deleteLater()
            return
        if isValid(borrowed.placeholder):
            borrowed.layout.removeWidget(borrowed.placeholder)
            borrowed.placeholder.hide()
            borrowed.placeholder.setParent(None)
            borrowed.placeholder.deleteLater()
        borrowed.widget.setParent(borrowed.owner)
        insert_index = min(borrowed.index, borrowed.layout.count())
        borrowed.layout.insertWidget(insert_index, borrowed.widget, borrowed.stretch, borrowed.alignment)
        borrowed.widget.setVisible(not borrowed.was_hidden)

    def close_panel(self) -> None:
        self.restore_control()
        self._active_page = ""
        self.hide()
        self.closed.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close_panel()
            event.accept()
            return
        super().keyPressEvent(event)
