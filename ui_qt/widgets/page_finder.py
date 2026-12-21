"""Route-aware, keyboard accessible jump list for the live Qt workspace."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton, QDialog, QGroupBox, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from ui_qt.main_window_coordinator import ROUTE_BY_ID

# Each entry describes the first decision on this route and its next read-only destination.
GUIDES = {
    "overview": ("先看市場與自選異動，再核對今天的研究任務。", "market", "lists"),
    "market": ("先確認快照日期，再比較大盤、類股與買賣超。", "themes", "screener"),
    "themes": ("從熱力圖選題材，再看成分股、輪動和資料覆蓋率。", "market", "lookup"),
    "realtime": ("先確認連線與報價時間，再選股票查看分時走勢和五檔。", "lists", "lookup"),
    "screener": ("選名單或自訂條件，再核對候選股的資料日期與篩選理由。", "strategies", "lookup"),
    "lookup": ("用上方搜尋或最近查詢開啟個股，保存來源請從研究紀錄進入。", "lists", "journal"),
    "lists": ("先篩出異動股，再用眼睛圖示預覽。群組管理保留完整來源。", "lookup", "positions"),
    "positions": ("先確認帳戶與報價日期，再查看部位、交易和損益。", "paper", "journal"),
    "paper": ("確認模擬帳戶後，再檢查持倉健康、配置比例與風險。", "positions", "performance"),
    "journal": ("用代號與日期找回原始判斷，再對照後續結果。", "positions", "performance"),
    "strategies": ("選策略版本，檢查規則與參數，再準備回測。", "backtests", "journal"),
    "backtests": ("設定標的、期間與成本，執行後先看摘要，再查交易明細。", "performance", "strategies"),
    "performance": ("先核對期間、成本與策略版本，再比較報酬及最大回撤。", "backtests", "journal"),
    "ml": ("先看模型和資料截止日，再核對觀察名單。預測不等於實績。", "screener", "performance"),
    "data": ("先查資料缺口，再決定更新範圍。完成後核對執行歷史。", "operations", "storage"),
    "operations": ("先看日常就緒狀態，再查排程、失敗事件和診斷紀錄。", "data", "storage"),
    "storage": ("先看剩餘容量，再核對檔案位置與引用關係。盤點不會刪檔。", "operations", "data"),
    "research": ("行情摘要看現況，研究報告保留原日期、籌碼、基本面與筆記。", "lists", "journal"),
}


class PageFinder(QPushButton):
    """Inventory only on request. Focusing a command must never execute it."""

    def __init__(self, shell: Any):
        super().__init__("本頁導覽   Ctrl+J", shell)
        self.shell = shell
        self.setObjectName("pageFinder")
        self.clicked.connect(self.open_finder)
        self.shortcut = QShortcut(QKeySequence("Ctrl+J"), shell)
        self.shortcut.activated.connect(self.open_finder)
        self.dialog: QDialog | None = None

    def open_finder(self) -> None:
        if self.dialog and isValid(self.dialog) and self.dialog.isVisible():
            self.dialog.raise_()
            return
        shell = self.shell
        page = shell.host.workspace_stack.currentWidget()
        key = "research" if page is getattr(shell.host, "stock_research_workspace", None) else shell.route_id
        title = "個股研究" if key == "research" else ROUTE_BY_ID[key].label
        guide, first, second = GUIDES[key]
        box = self.dialog = QDialog(shell)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.setWindowTitle(title + " · 本頁導覽")
        box.setWindowModality(Qt.WindowModality.WindowModal)
        box.resize(560, 500)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        heading = QLabel(title)
        heading.setProperty("role", "page-title")
        layout.addWidget(heading)
        hint = QLabel(guide)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        entry = QLineEdit()
        entry.setPlaceholderText("找分頁、區塊或操作名稱（↑／↓ 選擇，Enter 跳轉）")
        entry.setAccessibleName("篩選本頁導覽項目")
        entry.setClearButtonEnabled(True)
        layout.addWidget(entry)
        menu = QListWidget()
        menu.setObjectName("pageFinderChoices")
        layout.addWidget(menu)
        targets: list[tuple[Any, int]] = []

        def add(kind: str, name: str, widget: Any, index: int = -1) -> None:
            label = " ".join(name.replace("&", "").split())
            if not label:
                return
            item = QListWidgetItem(f"{kind}　 {label}", menu)
            item.setToolTip(label)
            targets.append((widget, index))

        for tabs in page.findChildren(QTabWidget):
            if tabs.isVisible() and tabs.tabBar().isVisible():
                for i in range(tabs.count()):
                    if tabs.isTabVisible(i) and tabs.isTabEnabled(i):
                        add("分頁", tabs.tabText(i), tabs, i)
        for area in page.findChildren(QGroupBox):
            if area.isVisible():
                add("區塊", area.title(), area)
        for button in page.findChildren(QAbstractButton):
            if button.isVisible() and button.isEnabled() and 1 < len(button.text()) <= 48:
                add("定位", button.text(), button)
        for route in (first, second):
            add("前往", ROUTE_BY_ID[route].label, route)
        layout.addWidget(QLabel("定位只移動焦點，不執行操作。按 Esc 關閉。"))

        def filter_items(query: str) -> None:
            current = -1
            for i in range(menu.count()):
                item = menu.item(i)
                show = query.strip().casefold() in item.text().casefold()
                item.setHidden(not show)
                if show and current < 0:
                    current = i
            menu.setCurrentRow(current)
            hint.setText(guide if current >= 0 else "找不到項目，請縮短關鍵字或清除搜尋。")

        def jump() -> None:
            row = menu.currentRow()
            if row < 0 or menu.item(row).isHidden():
                return
            target, index = targets[row]
            box.accept()
            if isinstance(target, str):
                shell.activate_route(target)
                return
            if not isValid(target) or not target.isVisible():
                return
            if isinstance(target, QTabWidget):
                if target.isTabVisible(index) and target.isTabEnabled(index):
                    target.setCurrentIndex(index)
                return
            parent = target.parentWidget()
            while parent:
                if isinstance(parent, QScrollArea):
                    parent.ensureWidgetVisible(target, 15, 40)
                parent = parent.parentWidget()
            target.setFocus(Qt.FocusReason.ShortcutFocusReason)

        class _ArrowForwarder(QObject):
            def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
                if obj is entry and event.type() == QEvent.Type.KeyPress:
                    key_code = event.key()
                    if key_code in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                        visible_rows = [r for r in range(menu.count()) if not menu.item(r).isHidden()]
                        if visible_rows:
                            cur = menu.currentRow()
                            if cur not in visible_rows:
                                menu.setCurrentRow(visible_rows[0] if key_code == Qt.Key.Key_Down else visible_rows[-1])
                            else:
                                pos = visible_rows.index(cur)
                                step = 1 if key_code == Qt.Key.Key_Down else -1
                                menu.setCurrentRow(visible_rows[(pos + step) % len(visible_rows)])
                            return True
                return super().eventFilter(obj, event)

        forwarder = _ArrowForwarder(box)
        entry.installEventFilter(forwarder)
        entry.textChanged.connect(filter_items)
        entry.returnPressed.connect(jump)
        menu.itemClicked.connect(lambda _: jump())
        menu.itemActivated.connect(lambda _: jump() if box.isVisible() else None)
        filter_items("")
        entry.setFocus()
        box.open()
