"""系統管理的唯讀儲存維護頁。"""

from ntpath import splitdrive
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
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app_module.storage_overview import StorageLocation, StorageOverview, inspect_storage
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.table_delegates import NumericTableDelegate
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

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("storageOverviewScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setMinimumHeight(0)
        outer_layout.addWidget(self.scroll_area)

        content = QWidget(self.scroll_area)
        content.setObjectName("storageOverviewContent")
        self.scroll_area.setWidget(content)

        layout = self._inventory_layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        header_card = QFrame(content)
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
        heading.setProperty("role", "page-title")
        heading.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 19pt; font-weight: 700; "
            f"padding-bottom: 4px; border-bottom: 2px solid {MIDNIGHT_ANALYST.accent};"
        )
        notice = QLabel(
            "區分整顆磁碟可用空間（同磁碟不跨列相加）、明示根盤點（最多 64 版本／4096 項；套件根僅列一列）及引用核對。",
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
        self.info_button = InfoButton("storage", header_card)
        header_row.addWidget(self.info_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header_card)

        self.status_label = QLabel("開啟本頁後讀取儲存狀態。")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 6px 10px;"
        )
        layout.addWidget(self.status_label)

        self.section_tabs = QTabWidget(content)
        self.section_tabs.setObjectName("storageSectionTabs")
        self.section_tabs.setDocumentMode(True)
        self.section_tabs.setMinimumHeight(0)

        self.locations_group = QGroupBox(
            "磁碟容量｜逐列查看可用空間，不跨位置相加"
        )
        locations_layout = QVBoxLayout(self.locations_group)
        locations_layout.setContentsMargins(10, 8, 10, 8)
        locations_layout.setSpacing(6)
        self.locations_summary_label = QLabel("尚未盤點磁碟位置。")
        self.locations_summary_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.locations_summary_label.setWordWrap(True)
        locations_layout.addWidget(self.locations_summary_label)

        self.disk_bars_container = QWidget(self.locations_group)
        self.disk_bars_container.setObjectName("storageVisualDiskBars")
        self.disk_bars_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self._disk_bars_layout = QVBoxLayout(self.disk_bars_container)
        self._disk_bars_layout.setContentsMargins(0, 0, 0, 0)
        self._disk_bars_layout.setSpacing(4)
        self.disk_bars_container.hide()
        locations_layout.addWidget(self.disk_bars_container)

        self.locations_table = QTableWidget(0, 5)
        self.locations_table.setObjectName("storageLocationsTable")
        self.locations_table.setHorizontalHeaderLabels(("位置", "路徑", "磁碟總量 (GiB)", "磁碟可用 (GiB)", "狀態"))
        self.locations_table.verticalHeader().setVisible(False)
        locations_num_delegate = NumericTableDelegate(decimals=1, parent=self.locations_table)
        self.locations_table.setItemDelegateForColumn(2, locations_num_delegate)
        self.locations_table.setItemDelegateForColumn(3, locations_num_delegate)
        locations_layout.addWidget(self.locations_table, 1)

        self.artifacts_group = QGroupBox(
            "明示根內盤點項目｜大小完整度與保留狀態"
        )
        artifacts_layout = QVBoxLayout(self.artifacts_group)
        artifacts_layout.setSpacing(6)
        self.artifacts_summary_label = QLabel("尚未讀取明示根的盤點項目。")
        self.artifacts_summary_label.setWordWrap(True)
        artifacts_layout.addWidget(self.artifacts_summary_label)
        self.artifacts_filter_input = QLineEdit(self.artifacts_group)
        self.artifacts_filter_input.setObjectName("storageArtifactsFilter")
        self.artifacts_filter_input.setPlaceholderText("篩選盤點項目名稱、狀態或保留說明…")
        self.artifacts_filter_input.setClearButtonEnabled(True)
        self.artifacts_filter_input.textChanged.connect(self._filter_artifacts_table)
        artifacts_layout.addWidget(self.artifacts_filter_input)
        self.artifacts_table = QTableWidget(0, 4)
        self.artifacts_table.setObjectName("storageArtifactsTable")
        self.artifacts_table.setHorizontalHeaderLabels(("盤點項目", "已量測 (GiB)", "大小完整", "引用與保留狀態"))
        self.artifacts_table.verticalHeader().setVisible(False)
        self.artifacts_table.setItemDelegateForColumn(1, NumericTableDelegate(decimals=2, parent=self.artifacts_table))
        artifacts_layout.addWidget(self.artifacts_table)

        self.references_group = QGroupBox(
            "引用、備份與盤點原則｜唯讀核對"
        )
        references_layout = QVBoxLayout(self.references_group)
        references_layout.setSpacing(6)
        self.references_detail_label = QLabel(
            "尚未執行盤點。系統僅提供唯讀盤點，清理前須核對引用、備份與 Owner 授權。"
        )
        self.references_detail_label.setWordWrap(True)
        self.references_detail_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        references_layout.addWidget(self.references_detail_label)
        references_layout.addStretch(1)

        self.section_tabs.addTab(self.locations_group, "磁碟容量")
        self.section_tabs.addTab(self.artifacts_group, "明示根盤點")
        self.section_tabs.addTab(self.references_group, "引用與處置")
        layout.addWidget(self.section_tabs, 1)

        for table, widths in (
            (self.locations_table, (120, 620, 140, 140, 260)),
            (self.artifacts_table, (210, 130, 110, 360)),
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

    def _render_disk_bars(self, locations: tuple[StorageLocation, ...]) -> int:
        self._clear_disk_bars()
        grouped: dict[int | str, list[tuple[StorageLocation, int, int]]] = {}
        for location in locations:
            total, free = location.total_bytes, location.free_bytes
            if total is None or total <= 0 or free is None:
                continue
            drive, _ = splitdrive(location.path)
            key = location.volume_id or location.volume_root or drive.upper() or location.path
            grouped.setdefault(key, []).append((location, total, free))

        for members in grouped.values():
            latest, total, free = members[-1]
            disk_label = latest.volume_root or splitdrive(latest.path)[0] or latest.path
            used = max(0, total - free)
            used_pct = min(100, max(0, round(used / total * 100)))
            card = QFrame(self.disk_bars_container)
            card.setObjectName("storageDiskCard")
            card.setStyleSheet(
                f"QFrame#storageDiskCard {{ background: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
            )
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 6, 8, 6)
            card_layout.setSpacing(4)

            top_row = QHBoxLayout()
            top_row.setSpacing(8)
            disk_title = _DiskPathLabel(f"磁碟 {disk_label}", card)
            disk_title.setToolTip(f"磁碟 {disk_label}（共 {len(members)} 個路徑共用此磁碟空間）")
            bar = QProgressBar(card)
            bar.setRange(0, 100)
            bar.setValue(used_pct)
            bar.setFormat(f"已用 {used_pct}%｜可用 {self._format_size(free)} / {self._format_size(total)}")
            bar.setToolTip(bar.format())
            bar.setTextVisible(True)
            tone = MIDNIGHT_ANALYST.status_warning if used_pct >= 80 else MIDNIGHT_ANALYST.accent
            if used_pct >= 80:
                bar.setProperty("severity", "warning")
            bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; "
                f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.app_bg}; "
                f"font-weight: 700; text-align: center; min-height: 20px; }}"
                f"QProgressBar::chunk {{ background: {tone}; border-radius: 3px; }}"
            )
            top_row.addWidget(disk_title, 1)
            top_row.addWidget(bar, 2)
            card_layout.addLayout(top_row)

            member_text = "、".join(f"{item.name}（{item.path}）" for item, _, _ in members)
            members_label = QLabel(f"共用位置：{member_text}", card)
            members_label.setWordWrap(True)
            members_label.setToolTip("\n".join(f"{item.name}: {item.path}" for item, _, _ in members))
            members_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;"
            )
            card_layout.addWidget(members_label)

            self._disk_bars_layout.addWidget(card)
        self.disk_bars_container.setVisible(bool(grouped))
        return len(grouped)

    def _filter_artifacts_table(self, query: str) -> None:
        needle = query.strip().lower()
        for row in range(self.artifacts_table.rowCount()):
            if not needle:
                self.artifacts_table.setRowHidden(row, False)
                continue
            matched = any(
                needle in (self.artifacts_table.item(row, col).text().lower()
                           if self.artifacts_table.item(row, col) is not None else "")
                for col in range(self.artifacts_table.columnCount())
            )
            self.artifacts_table.setRowHidden(row, not matched)

    def _apply(self, value: object) -> None:
        if self._closing or not isinstance(value, StorageOverview):
            return
        self._loaded = True
        self.locations_table.setRowCount(len(value.locations))
        for row, location in enumerate(value.locations):
            cells = (
                location.name,
                location.path,
                self._gib(location.total_bytes, decimals=1),
                self._gib(location.free_bytes, decimals=1),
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
        unique_disks = self._render_disk_bars(value.locations)
        self.artifacts_table.setRowCount(len(value.artifacts))
        for row, artifact in enumerate(value.artifacts):
            cells = (
                artifact.name,
                self._gib(artifact.measured_bytes, decimals=2),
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
        self._filter_artifacts_table(self.artifacts_filter_input.text())
        for table in (self.locations_table, self.artifacts_table):
            has_rows = table.rowCount() > 0
            table.setVisible(has_rows)
            if has_rows:
                table.resizeRowsToContents()
                visible_rows = min(table.rowCount(), 4)
                header_h = table.horizontalHeader().sizeHint().height()
                rows_h = sum(table.rowHeight(r) for r in range(visible_rows))
                min_h = header_h + rows_h + 2 * table.frameWidth() + table.horizontalScrollBar().sizeHint().height()
                table.setMinimumHeight(min(min_h, 200))
                table.setMaximumHeight(360)
        complete_count = sum(1 for item in value.artifacts if item.complete)
        self.locations_summary_label.setText(
            f"磁碟位置 {len(value.locations)} 個（涵蓋 {unique_disks} 顆磁碟）。每顆磁碟僅顯示一次容量，共用位置列於下方。"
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
        self.references_detail_label.setText(
            f"盤點目標：{value.inventory_path or '未提供盤點位置'}\n"
            f"盤點狀態：{value.inventory_status}\n"
            f"盤點上限：最多 64 個版本／4096 項；套件根僅列一列；"
            f"{'本次已達上限，顯示大小為下界。' if value.limited else '未觸及盤點上限。'}\n"
            f"處置原則：本頁為唯讀盤點，不會自動刪除或清理。清理前請另至「資料與更新／系統狀態」核對引用、備份與 Owner 授權。"
        )

    def _inventory_target(self) -> str:
        root = self._package_root if self._package_root is not None else self._trial_root
        return str(root) if root is not None else "未提供盤點位置"

    @staticmethod
    def _mib(value: int | None) -> str:
        return "未提供" if value is None else str(value // (1024 * 1024))

    @staticmethod
    def _gib(value: int | None, *, decimals: int = 1) -> str:
        if value is None:
            return "—"
        return f"{value / (1024 ** 3):,.{decimals}f}"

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
