"""綜合選股的固定摘要與互斥面板入口。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout


class _ElidedLabel(QLabel):
    """摘要過長時保留完整文字於輔助說明，不改變高度。"""

    def __init__(self) -> None:
        super().__init__()
        self._full_text = ""
        self._compact_text = ""
        self.setMinimumWidth(0)
        self.setTextFormat(Qt.TextFormat.PlainText)

    def set_full_text(self, text: str, compact_text: str = "") -> None:
        if text == self._full_text and compact_text == self._compact_text:
            return
        self._full_text = text
        self._compact_text = compact_text
        self.setToolTip(text)
        self.setAccessibleName(text)
        self._update_text()

    def _update_text(self) -> None:
        text = self._full_text
        if self._compact_text and self.fontMetrics().horizontalAdvance(text) > self.width():
            text = self._compact_text
        self.setText(self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(0, self.width())))

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_text()


class ScreenerContextHeader(QFrame):
    """固定顯示來源狀態；狀態資料仍由來源提供者擁有。"""

    panel_requested = Signal(str)
    query_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("screenerContextHeader")
        self.setAccessibleName("綜合選股來源與查詢摘要")
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 3, 6, 3)
        root.setSpacing(3)
        self.summary_grid = QGridLayout()
        self.summary_grid.setContentsMargins(0, 0, 0, 0)
        self.summary_grid.setSpacing(2)
        self.summary_grid.setColumnStretch(0, 1)
        self.summary_grid.setColumnStretch(1, 1)
        self.source_label = _ElidedLabel()
        self.source_label.setObjectName("screenerHeaderSource")
        self.date_label = _ElidedLabel()
        self.date_label.setObjectName("screenerHeaderDates")
        root.addLayout(self.summary_grid)
        self.version_label = _ElidedLabel()
        self.version_label.setObjectName("screenerHeaderVersion")
        self.version_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.version_label.hide()
        root.addWidget(self.version_label)
        self.status_label = _ElidedLabel()
        self.status_label.setObjectName("screenerHeaderStatus")
        self.notice_label = _ElidedLabel()
        self.notice_label.setObjectName("screenerHeaderNotice")
        self.status_grid = QGridLayout()
        self.status_grid.setContentsMargins(0, 0, 0, 0)
        self.status_grid.setSpacing(2)
        self.status_grid.setColumnStretch(0, 1)
        self.status_grid.setColumnStretch(1, 1)
        root.addLayout(self.status_grid)
        self.actions = QGridLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(4)
        self.source_button = QPushButton("切換來源")
        self.conditions_button = QPushButton("自訂條件")
        self.funnel_button = QPushButton("母體漏斗")
        self.query_button = QPushButton("重新查詢")
        self.query_button.setProperty("variant", "primary")
        self.buttons = (self.source_button, self.conditions_button, self.funnel_button, self.query_button)
        for button, name in zip(self.buttons, ("source", "conditions", "funnel", "query")):
            button.setObjectName(f"screenerHeader_{name}")
            self._size_action(button)
        self.source_button.clicked.connect(lambda: self.panel_requested.emit("source"))
        self.conditions_button.clicked.connect(lambda: self.panel_requested.emit("conditions"))
        self.funnel_button.clicked.connect(lambda: self.panel_requested.emit("funnel"))
        self.query_button.clicked.connect(self.query_requested)
        root.addLayout(self.actions)
        self._columns = 0
        self._summary_columns = 0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._reflow(800)

    def add_action(self, button: QPushButton) -> None:
        self._size_action(button)
        self.buttons = (*self.buttons, button)
        self._columns = 0
        self._reflow(self.width())

    @staticmethod
    def _size_action(button: QPushButton) -> None:
        button.setStyleSheet("padding: 2px 4px; min-height: 0px;")
        button.setFixedHeight(max(28, button.fontMetrics().height() + 6))
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_status(
        self, *, source: str, decision_date: str | None, data_date: str | None,
        source_state: str, quality: str | None, conditions_changed: bool | None,
        data_date_label: str = "資料日", version: str | None = None,
    ) -> None:
        self.source_label.set_full_text(f"研究來源：{source}")
        self.date_label.set_full_text(
            f"決策日：{decision_date or '未知'}｜{data_date_label}：{data_date or '未知'}"
        )
        self.version_label.set_full_text(f"版本：{version}" if version else "")
        self.version_label.setVisible(bool(version))
        self.status_label.set_full_text(f"{source_state}｜品質：{quality or '未知'}")
        warning = (
            "條件已變更，尚未套用"
            if conditions_changed is True
            else "條件變更狀態未知"
            if conditions_changed is None
            else "條件已套用"
        )
        short_warning = "尚未套用" if conditions_changed is True else "狀態未知" if conditions_changed is None else "已套用"
        self.notice_label.set_full_text(f"篩選用，非推薦｜{warning}", f"{short_warning}｜非推薦")

    def _reflow(self, width: int) -> None:
        # 視窗過窄時動作換列，摘要仍保持可預期的兩行。
        required = sum(button.minimumSizeHint().width() + 4 for button in self.buttons)
        columns = len(self.buttons) if width >= required + 12 else 2
        summary_columns = 2
        if columns == self._columns and summary_columns == self._summary_columns:
            return
        self._columns = columns
        self._summary_columns = summary_columns
        self.summary_grid.setColumnStretch(1, 1 if summary_columns == 2 else 0)
        self.status_grid.setColumnStretch(1, 1 if summary_columns == 2 else 0)
        while self.summary_grid.count():
            self.summary_grid.takeAt(0)
        self.summary_grid.addWidget(self.source_label, 0, 0)
        self.summary_grid.addWidget(self.date_label, 0 if summary_columns == 2 else 1,
                                    1 if summary_columns == 2 else 0)
        while self.status_grid.count():
            self.status_grid.takeAt(0)
        self.status_grid.addWidget(self.status_label, 0, 0)
        self.status_grid.addWidget(self.notice_label, 0 if summary_columns == 2 else 1,
                                   1 if summary_columns == 2 else 0)
        while self.actions.count():
            self.actions.takeAt(0)
        for index, button in enumerate(self.buttons):
            self.actions.addWidget(button, index // columns, index % columns)
        self.updateGeometry()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reflow(event.size().width())
