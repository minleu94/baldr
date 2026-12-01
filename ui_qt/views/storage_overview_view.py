"""系統管理的唯讀儲存維護頁。"""

from pathlib import Path
from typing import Mapping

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app_module.storage_overview import StorageOverview, inspect_storage
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.workers.task_worker import TaskWorker


class _DiskPathLabel(QLabel):
    def __init__(self, full_text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._full_text = full_text
        self.setAccessibleName(full_text)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(115)
        self.setMaximumWidth(330)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.setText(QFontMetrics(self.font()).elidedText(
            self._full_text, Qt.TextElideMode.ElideMiddle, self.contentsRect().width()
        ))


class StorageOverviewView(QWidget):
    def __init__(self, roots: Mapping[str, Path], trial_root: Path | None = None,
                 parent=None, *, package_root: Path | None = None):
        super().__init__(parent)
        self._roots = dict(roots)
        self._trial_root = trial_root
        self._package_root = package_root
        self._worker: TaskWorker | None = None
        self._loaded = False
        self._closing = False

        layout = self._inventory_layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        header_card = QFrame(self)
        header_card.setObjectName("storageHeaderCard")
        header_card.setStyleSheet(
            f"QFrame#storageHeaderCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        header_row = QHBoxLayout(header_card)
        header_row.setContentsMargins(12, 10, 12, 10)
        header_row.setSpacing(12)
        header_text = QVBoxLayout()
        header_text.setSpacing(3)
        heading = QLabel("儲存維護（唯讀盤點，不會自動刪除）", header_card)
        heading.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13pt; font-weight: 700;"
        )
        notice = QLabel(
            "區分三種資訊：整顆磁碟可用空間（不同位置共用同磁碟時不可相加）、明示根資料夾盤點大小（最多 64 版本／4096 項；套件根僅列一列），"
            "以及另由「資料與更新／系統狀態」查看的排程狀態。清理前須另外核對引用、備份與回退。",
            header_card,
        )
        notice.setWordWrap(True)
        notice.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        header_text.addWidget(heading)
        header_text.addWidget(notice)
        header_row.addLayout(header_text, 1)

        self.refresh_button = QPushButton("重新盤點儲存位置與明示根", header_card)
        self.refresh_button.setObjectName("storageOverviewRefresh")
        self.refresh_button.setProperty("variant", "primary")
        self.refresh_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.refresh_button.clicked.connect(self.refresh)
        header_row.addWidget(self.refresh_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header_card)

        self.status_label = QLabel("開啟本頁後讀取儲存狀態。")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 6px 10px;"
        )
        layout.addWidget(self.status_label)

        self.locations_group = QGroupBox(
            "磁碟容量｜逐列查看可用空間，不跨位置相加"
        )
        locations_layout = QVBoxLayout(self.locations_group)
        locations_layout.setSpacing(6)
        self.locations_summary_label = QLabel("尚未盤點磁碟位置。")
        self.locations_summary_label.setWordWrap(True)
        locations_layout.addWidget(self.locations_summary_label)

        self.disk_bars_container = QWidget(self.locations_group)
        self.disk_bars_container.setObjectName("storageVisualDiskBars")
        self._disk_bars_layout = QVBoxLayout(self.disk_bars_container)
        self._disk_bars_layout.setContentsMargins(0, 0, 0, 0)
        self._disk_bars_layout.setSpacing(4)
        self.disk_bars_container.hide()
        locations_layout.addWidget(self.disk_bars_container)

        self.locations_table = QTableWidget(0, 5)
        self.locations_table.setObjectName("storageLocationsTable")
        self.locations_table.setHorizontalHeaderLabels(("位置", "路徑", "磁碟總量 MiB", "磁碟可用 MiB", "狀態"))
        locations_layout.addWidget(self.locations_table)
        layout.addWidget(self.locations_group)

        self.artifacts_group = QGroupBox(
            "明示根內盤點項目｜大小完整度與保留狀態"
        )
        artifacts_layout = QVBoxLayout(self.artifacts_group)
        artifacts_layout.setSpacing(6)
        self.artifacts_summary_label = QLabel("尚未讀取明示根的盤點項目。")
        self.artifacts_summary_label.setWordWrap(True)
        artifacts_layout.addWidget(self.artifacts_summary_label)
        self.artifacts_table = QTableWidget(0, 4)
        self.artifacts_table.setObjectName("storageArtifactsTable")
        self.artifacts_table.setHorizontalHeaderLabels(("盤點項目", "已量測 MiB", "大小完整", "引用與保留狀態"))
        artifacts_layout.addWidget(self.artifacts_table)
        layout.addWidget(self.artifacts_group)
        layout.addStretch(1)

        for table, widths in (
            (self.locations_table, (110, 280, 125, 125, 250)),
            (self.artifacts_table, (190, 120, 110, 330)),
        ):
            table.setEditTriggers(QTableWidget.NoEditTriggers)
            table.setSelectionBehavior(QTableWidget.SelectRows)
            table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            header = table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.Interactive)
            table.horizontalHeader().setStretchLastSection(True)
            for column, width in enumerate(widths):
                table.setColumnWidth(column, width)
            table.hide()

    def refresh_if_needed(self) -> None:
        if not self._loaded:
            self.refresh()

    def refresh(self) -> None:
        if self._closing or self._worker is not None:
            return
        worker = TaskWorker(inspect_storage, self._roots, self._trial_root,
                            package_root=self._package_root)
        self._worker = worker
        self.refresh_button.setEnabled(False)
        self.status_label.setText(
            "正在唯讀盤點，畫面暫顯示上次結果。" if self._loaded
            else "正在唯讀盤點；未檢查引用的版本一律保留。"
        )
        worker.finished.connect(self._apply)
        worker.error.connect(lambda error: self.status_label.setText(
            f"盤點未完成：{self._inventory_target()}（{str(error).splitlines()[0]}）"))

        def cleanup():
            self._worker = None
            if not self._closing:
                self.refresh_button.setEnabled(True)
            worker.deleteLater()

        worker.native_thread_finished.connect(cleanup)
        worker.start()

    def _clear_disk_bars(self) -> None:
        while self._disk_bars_layout.count():
            item = self._disk_bars_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _render_disk_bars(self, locations: tuple[object, ...]) -> None:
        self._clear_disk_bars()
        shown = 0
        for location in locations:
            total = getattr(location, "total_bytes", None)
            free = getattr(location, "free_bytes", None)
            name = str(getattr(location, "name", "") or "未命名")
            path = str(getattr(location, "path", "") or "")
            if not isinstance(total, int) or not isinstance(free, int) or total <= 0:
                continue
            used = max(0, total - free)
            used_pct = min(100, max(0, round(used / total * 100)))
            row = QFrame(self.disk_bars_container)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(6, 3, 6, 3)
            row_layout.setSpacing(8)
            label = _DiskPathLabel(f"{name}（{path}）", row)
            label.setToolTip(f"{path}（整顆磁碟可用空間；若與他列共用磁碟請勿跨列相加）")
            bar = QProgressBar(row)
            bar.setRange(0, 100)
            bar.setValue(used_pct)
            bar.setFormat(f"已用 {used_pct}%｜可用 {self._format_size(free)} / {self._format_size(total)}")
            bar.setToolTip(bar.format())
            bar.setTextVisible(True)
            tone = MIDNIGHT_ANALYST.status_warning if used_pct >= 85 else MIDNIGHT_ANALYST.accent
            bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; "
                f"background: {MIDNIGHT_ANALYST.surface_1}; text-align: center; min-height: 18px; }}"
                f"QProgressBar::chunk {{ background: {tone}; border-radius: 3px; }}"
            )
            row_layout.addWidget(label, 1)
            row_layout.addWidget(bar, 2)
            self._disk_bars_layout.addWidget(row)
            shown += 1
        self.disk_bars_container.setVisible(shown > 0)

    def _apply(self, value: object) -> None:
        if self._closing or not isinstance(value, StorageOverview):
            return
        self._loaded = True
        self.locations_table.setRowCount(len(value.locations))
        for row, location in enumerate(value.locations):
            cells = (
                location.name,
                location.path,
                self._mib(location.total_bytes),
                self._mib(location.free_bytes),
                location.status,
            )
            tooltips = (
                location.name,
                location.path,
                self._format_size(location.total_bytes),
                self._format_size(location.free_bytes),
                location.status,
            )
            for column, (text, tip) in enumerate(zip(cells, tooltips)):
                item = QTableWidgetItem(text)
                item.setToolTip(tip)
                self.locations_table.setItem(row, column, item)
        self._render_disk_bars(value.locations)
        self.artifacts_table.setRowCount(len(value.artifacts))
        for row, artifact in enumerate(value.artifacts):
            cells = (
                artifact.name,
                self._mib(artifact.measured_bytes),
                "是" if artifact.complete else "否／部分",
                artifact.status,
            )
            tooltips = (
                artifact.name,
                self._format_size(artifact.measured_bytes),
                "是" if artifact.complete else "否／部分",
                artifact.status,
            )
            for column, (text, tip) in enumerate(zip(cells, tooltips)):
                item = QTableWidgetItem(text)
                item.setToolTip(tip)
                self.artifacts_table.setItem(row, column, item)
        for table, group in (
            (self.locations_table, self.locations_group),
            (self.artifacts_table, self.artifacts_group),
        ):
            has_rows = table.rowCount() > 0
            table.setVisible(has_rows)
            if has_rows:
                table.resizeRowsToContents()
                visible_rows = min(table.rowCount(), 6)
                header_h = table.horizontalHeader().sizeHint().height()
                rows_h = sum(table.rowHeight(r) for r in range(visible_rows))
                table.setFixedHeight(header_h + rows_h + 2 * table.frameWidth()
                                     + table.horizontalScrollBar().sizeHint().height())
            self._inventory_layout.setStretchFactor(group, 0)
        self._inventory_layout.setStretch(self._inventory_layout.count() - 1, 1)
        complete_count = sum(1 for item in value.artifacts if item.complete)
        self.locations_summary_label.setText(
            f"磁碟位置 {len(value.locations)} 個。每列容量是整顆磁碟的總量與可用量，不同位置若在同磁碟不可相加。"
        )
        self.artifacts_summary_label.setText(
            f"盤點項目 {len(value.artifacts)} 個；大小完整 {complete_count} 個、"
            f"部分或不完整 {len(value.artifacts) - complete_count} 個。"
            + ("已達盤點上限，清單或大小可能不完整。" if value.limited else "")
        )
        detail = f"{value.inventory_path or '未提供盤點位置'}；{value.inventory_status}"
        if value.inventory_available:
            self.status_label.setText(
                f"{detail}。所有版本仍保留，清理須另行核對引用與 Owner 授權。")
        else:
            self.status_label.setText(f"盤點未完成：{detail}。未將缺失或不可讀位置視為空清單。")

    def _inventory_target(self) -> str:
        root = self._package_root if self._package_root is not None else self._trial_root
        return str(root) if root is not None else "未提供盤點位置"

    @staticmethod
    def _mib(value: int | None) -> str:
        return "未提供" if value is None else str(value // (1024 * 1024))

    @staticmethod
    def _format_size(value: int | None) -> str:
        if value is None:
            return "未提供"
        mib = value / (1024 * 1024)
        if mib >= 1024:
            return f"{mib / 1024:.1f} GiB"
        return f"{int(mib)} MiB"

    def request_close(self) -> bool:
        self._closing = True
        if self._worker is not None:
            self._worker.cancel(cooperative=True, wait=False)
            return not self._worker.isRunning()
        return True
