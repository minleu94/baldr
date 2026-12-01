"""綜合選股組合導覽的呈現元件；狀態與查詢由工作區及來源擁有。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True, slots=True)
class ScreenerLensItem:
    """供使用者閱讀的單一組合投影；計數由來源提供。"""

    key: str
    label: str
    count_text: str = "尚未查詢"
    performance_text: str = "未驗證（僅篩選）"
    enabled: bool = True
    unavailable_reason: str = ""


class ScreenerLensRail(QWidget):
    """同一組合在寬版清單與窄版選單中保持一致的選取。"""

    lens_requested = Signal(str)
    custom_requested = Signal()

    def __init__(self, parent: QWidget | None = None, *, show_secondary_actions: bool = True) -> None:
        super().__init__(parent)
        self.setObjectName("screenerLensRail")
        self.setAccessibleName("選股組合清單")
        self._items: tuple[ScreenerLensItem, ...] = ()
        self._current_key = ""
        self._show_secondary_actions = show_secondary_actions
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.title = QLabel("組合清單")
        self.title.setObjectName("screenerLensRailTitle")
        layout.addWidget(self.title)
        self.stack = QStackedWidget()
        self.stack.setObjectName("screenerLensRailStack")
        self.list_widget = QListWidget()
        self.list_widget.setObjectName("screenerLensRailList")
        self.list_widget.setAccessibleName("選擇篩選組合")
        self.list_widget.setWordWrap(True)
        self.combo = QComboBox()
        self.combo.setObjectName("screenerLensRailCombo")
        self.combo.setAccessibleName("選擇篩選組合")
        self.combo.setMinimumContentsLength(12)
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.stack.addWidget(self.list_widget)
        self.stack.addWidget(self.combo)
        layout.addWidget(self.stack, 1)
        self.custom_button = QPushButton("＋ 自訂／調整條件組合")
        self.custom_button.setObjectName("screenerLensCustom")
        self.custom_button.clicked.connect(self.custom_requested)
        layout.addWidget(self.custom_button)
        self.list_widget.currentItemChanged.connect(self._on_list_changed)
        self.combo.currentIndexChanged.connect(self._on_combo_changed)

    @property
    def current_key(self) -> str:
        return self._current_key

    def set_compact(self, compact: bool) -> None:
        self.stack.setCurrentIndex(1 if compact else 0)
        self.title.setVisible(not compact)
        self.custom_button.setVisible(self._show_secondary_actions and not compact)
        self.setMinimumWidth(0 if compact else 220)
        self.setMaximumWidth(16777215 if compact else 250)
        self.stack.setMaximumHeight(max(30, self.combo.sizeHint().height()) if compact else 16777215)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed if compact else QSizePolicy.Policy.Expanding)

    def set_items(self, items: Sequence[ScreenerLensItem], current_key: str) -> None:
        """來源刷新只更新資料，不觸發使用者選擇訊號。"""
        incoming = tuple(items)
        if len({item.key for item in incoming}) != len(incoming):
            raise ValueError("組合識別不可重複")
        selected = self.list_widget.currentItem()
        selected_key = selected.data(Qt.ItemDataRole.UserRole) if selected is not None else None
        if (incoming == self._items and current_key == self._current_key
                and selected_key == current_key and self.combo.currentData() == current_key):
            return
        same_keys = tuple(item.key for item in incoming) == tuple(item.key for item in self._items)
        self._items = incoming
        self._current_key = current_key
        scroll_position = self.list_widget.verticalScrollBar().value()
        with QSignalBlocker(self.list_widget), QSignalBlocker(self.combo):
            if same_keys and self.list_widget.count() == len(incoming):
                for index, item in enumerate(incoming):
                    row = self.list_widget.item(index)
                    status = self._item_status(item)
                    row.setText(f"{item.label}\n{status}")
                    row.setToolTip(item.unavailable_reason or f"{item.count_text}；{item.performance_text}")
                    flags = row.flags()
                    row.setFlags(flags | Qt.ItemFlag.ItemIsEnabled if item.enabled
                                 else flags & ~Qt.ItemFlag.ItemIsEnabled)
                    self.combo.setItemText(index, f"{item.label}｜{status}")
                    model = self.combo.model()
                    if isinstance(model, QStandardItemModel):
                        combo_item = model.item(index)
                        if combo_item is not None:
                            combo_item.setEnabled(item.enabled)
                            combo_item.setToolTip(item.unavailable_reason or f"{item.count_text}；{item.performance_text}")
                    if item.key == current_key:
                        if self.list_widget.currentRow() != index:
                            self.list_widget.setCurrentRow(index)
                        if self.combo.currentIndex() != index:
                            self.combo.setCurrentIndex(index)
                self.list_widget.verticalScrollBar().setValue(scroll_position)
                return
            self.list_widget.clear()
            self.combo.clear()
            for index, item in enumerate(incoming):
                status = self._item_status(item)
                row = QListWidgetItem(f"{item.label}\n{status}")
                row.setData(Qt.ItemDataRole.UserRole, item.key)
                row.setToolTip(item.unavailable_reason or f"{item.count_text}；{item.performance_text}")
                if not item.enabled:
                    row.setFlags(row.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                self.list_widget.addItem(row)
                self.combo.addItem(f"{item.label}｜{status}", item.key)
                model = self.combo.model()
                if isinstance(model, QStandardItemModel):
                    combo_item = model.item(index)
                    if combo_item is not None:
                        combo_item.setEnabled(item.enabled)
                        combo_item.setToolTip(item.unavailable_reason or f"{item.count_text}；{item.performance_text}")
                if item.key == current_key:
                    self.list_widget.setCurrentRow(index)
                    self.combo.setCurrentIndex(index)
            self.list_widget.doItemsLayout()
            self.list_widget.verticalScrollBar().setValue(scroll_position)

    def _item_status(self, item: ScreenerLensItem) -> str:
        if self._show_secondary_actions:
            return f"{item.count_text}｜{item.performance_text}"
        return item.count_text

    def _on_list_changed(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if current is None:
            return
        key = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(key, str) and key != self._current_key:
            self.lens_requested.emit(key)

    def _on_combo_changed(self, index: int) -> None:
        key = self.combo.itemData(index)
        if isinstance(key, str) and key != self._current_key:
            self.lens_requested.emit(key)
