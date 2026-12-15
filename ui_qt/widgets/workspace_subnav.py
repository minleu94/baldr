"""輕量工作區子頁導覽列。"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QGridLayout,
    QToolButton,
    QSizePolicy,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST


class WorkspaceSubnav(QWidget):
    """依容器寬度排列目前工作區的一層子頁導覽。"""

    routeSelected = Signal(str)
    routeReselected = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("WorkspaceSubnav")
        self.setAccessibleName("工作區子頁導覽")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._layout = QGridLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)
        self._button_group.buttonClicked.connect(self._on_button_clicked)
        self._buttons: dict[str, QToolButton] = {}
        self._current_route: str | None = None
        self._routes: tuple[tuple[str, str], ...] = ()
        self._standby: dict[str, QToolButton] = {}
        self.setStyleSheet(
            f"""
            QWidget#WorkspaceSubnav QToolButton {{
                min-height: 28px;
                padding: 3px 10px;
                color: {MIDNIGHT_ANALYST.text_secondary};
                background: transparent;
                border: none;
                border-bottom: 2px solid {MIDNIGHT_ANALYST.border_subtle};
                border-radius: 0;
            }}
            QWidget#WorkspaceSubnav QToolButton:hover {{
                color: {MIDNIGHT_ANALYST.text_primary};
                border-color: {MIDNIGHT_ANALYST.accent};
            }}
            QWidget#WorkspaceSubnav QToolButton:checked {{
                color: {MIDNIGHT_ANALYST.accent};
                background: {MIDNIGHT_ANALYST.table_selected};
                font-weight: 700;
                border-color: {MIDNIGHT_ANALYST.accent};
            }}
            """
        )
        self._tab_predecessor: QWidget | None = None
        self._column_count = 0

    def set_tab_predecessor(self, widget: QWidget | None) -> None:
        """指定 Tab 進入目前子頁按鈕的前一個可聚焦元件。"""

        if widget is not None and not isinstance(widget, QWidget):
            raise TypeError("Tab 前置元件必須是 QWidget 或 None")
        self._tab_predecessor = widget
        self._update_tab_focus()

    @property
    def current_route(self) -> str | None:
        """目前選取的 route id；尚未設定時為 ``None``。"""

        return self._current_route

    def set_routes(self, routes: Sequence[tuple[str, str]]) -> None:
        """設定最多五個子頁，tuple 依序為 ``(route_id, label)``。"""

        normalized = tuple(routes)
        if len(normalized) > 5:
            raise ValueError("工作區子頁最多只能設定五項")
        route_ids = [route_id for route_id, _label in normalized]
        if any(not isinstance(route_id, str) or not route_id.strip() for route_id in route_ids):
            raise ValueError("route_id 必須是非空字串")
        if len(set(route_ids)) != len(route_ids):
            raise ValueError("route_id 不可重複")
        if any(not isinstance(label, str) or not label.strip() for _route_id, label in normalized):
            raise ValueError("子頁標籤必須是非空字串")
        if normalized == self._routes:
            return

        # Showing each child separately can activate the entire window layout.
        # Batch the swap without revealing a subnav hidden by the detail shell.
        visible = self.isVisible() and not self.isWindow()
        if visible:
            self.hide()
        try:
            self._replace_routes(normalized)
        finally:
            if visible:
                self.show()

    def _replace_routes(self, normalized: tuple[tuple[str, str], ...]) -> None:
        previous_route = self._current_route
        self._clear_buttons()
        self._routes = normalized
        columns = self._columns_for_width(self.width(), len(normalized))
        self._column_count = columns
        for index, (route_id, label) in enumerate(normalized):
            button = self._standby.pop(route_id, None)
            if button is None:
                button = QToolButton(self)
            button.setObjectName(f"WorkspaceSubnavRoute_{route_id}")
            button.setText(label)
            button.setAccessibleName(label)
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            button.setProperty("routeId", route_id)
            self._button_group.addButton(button, index)
            row, column = divmod(index, columns)
            self._layout.addWidget(button, row, column)
            self._buttons[route_id] = button
            button.show()

        self._layout.setColumnStretch(columns, 1)
        self.updateGeometry()
        self._current_route = None
        if previous_route in self._buttons:
            self.set_current_route(previous_route)
        elif self._buttons:
            self.set_current_route(next(iter(self._buttons)))

    def set_current_route(self, route_id: str) -> None:
        """選取已設定的子頁，不會因程式設定而發出導覽訊號。"""

        button = self._buttons.get(route_id)
        if button is None:
            raise ValueError(f"未設定的 route_id：{route_id}")
        self._current_route = route_id
        button.setChecked(True)
        self._update_tab_focus()

    def _update_tab_focus(self) -> None:
        """只讓目前可用的子頁成為 Tab 停駐點，並接回來源順序。"""

        current = self._buttons.get(self._current_route or "")
        for route_button in self._buttons.values():
            route_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if current is None or not current.isEnabled():
            return
        current.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        if self._tab_predecessor is not None:
            QWidget.setTabOrder(self._tab_predecessor, current)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return QSize(280, max(34, self._layout.sizeHint().height()))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return QSize(0, max(30, self._layout.minimumSize().height()))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if not self._routes:
            return
        columns = self._columns_for_width(event.size().width(), len(self._routes))
        if columns == self._column_count:
            return
        self._column_count = columns
        for index, (route_id, _label) in enumerate(self._routes):
            button = self._buttons[route_id]
            self._layout.removeWidget(button)
            row, column = divmod(index, columns)
            self._layout.addWidget(button, row, column)
        for column in range(6):
            self._layout.setColumnStretch(column, 0)
        self._layout.setColumnStretch(columns, 1)
        self.updateGeometry()

    @staticmethod
    def _columns_for_width(width: int, route_count: int) -> int:
        if route_count <= 1:
            return max(route_count, 1)
        if width < 300:
            return 1
        if width < 760:
            return 2
        return route_count

    def _clear_buttons(self) -> None:
        for route_id, button in self._buttons.items():
            self._button_group.removeButton(button)
            self._layout.removeWidget(button)
            button.hide()
            button.setChecked(False)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setObjectName("")
            button.setProperty("routeId", None)
            self._standby[route_id] = button
        while len(self._standby) > 24:
            self._standby.pop(next(iter(self._standby))).deleteLater()
        self._buttons.clear()
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget() is not None:
                self._layout.removeWidget(item.widget())
        for column in range(6):
            self._layout.setColumnStretch(column, 0)
        self._column_count = 0

    def _on_button_clicked(self, button: QAbstractButton) -> None:
        route_id = button.property("routeId")
        if not isinstance(route_id, str):
            return
        if route_id == self._current_route:
            self.routeReselected.emit(route_id)
            return
        self._current_route = route_id
        self._update_tab_focus()
        self.routeSelected.emit(route_id)
