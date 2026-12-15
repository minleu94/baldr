"""系統管理的唯讀儲存維護頁。"""

from datetime import datetime
from ntpath import splitdrive
from pathlib import Path
from typing import Mapping

from PySide6.QtCore import Qt, QTimer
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
        self._last_scan_time: str | None = None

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
            "padding-bottom: 4px;"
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
        locations_layout.addWidget(self.locations_table, 0)
        locations_layout.addStretch(1)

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
        self.artifact_inspector = QFrame(self.artifacts_group)
        self.artifact_inspector.setObjectName("storageArtifactInspector")
        self.artifact_inspector.setStyleSheet(
            f"QFrame#storageArtifactInspector {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        inspector_layout = QVBoxLayout(self.artifact_inspector)
        inspector_layout.setContentsMargins(12, 10, 12, 10)
        inspector_title = QLabel("所選項目", self.artifact_inspector)
        inspector_title.setProperty("role", "section-title")
        inspector_layout.addWidget(inspector_title)
        self.artifact_inspector_text = QLabel("選擇盤點項目，查看原始狀態及大小完整度。", self.artifact_inspector)
        self.artifact_inspector_text.setObjectName("storageArtifactInspectorText")
        self.artifact_inspector_text.setWordWrap(True)
        self.artifact_inspector_text.setTextFormat(Qt.TextFormat.PlainText)
        self.artifact_inspector_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        inspector_layout.addWidget(self.artifact_inspector_text)
        self.artifact_references_button = QPushButton("核對引用與處置", self.artifact_inspector)
        self.artifact_references_button.setProperty("variant", "secondary")
        self.artifact_references_button.clicked.connect(
            lambda: self.section_tabs.setCurrentWidget(self.references_group)
        )
        inspector_layout.addWidget(self.artifact_references_button, 0, Qt.AlignmentFlag.AlignLeft)
        artifacts_layout.addWidget(self.artifact_inspector)
        self.artifacts_table.currentCellChanged.connect(self._inspect_artifact)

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

        self.locations_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.locations_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.locations_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.locations_table.setWordWrap(False)
        self.locations_table.setTextElideMode(Qt.TextElideMode.ElideNone)
        loc_header = self.locations_table.horizontalHeader()
        loc_header.setStretchLastSection(False)
        for col in (0, 2, 3, 4):
            loc_header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        loc_header.setSectionResizeMode(1, QHeaderView.Stretch)
        self.locations_table.hide()

        self.artifacts_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.artifacts_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.artifacts_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        art_header = self.artifacts_table.horizontalHeader()
        art_header.setSectionResizeMode(QHeaderView.Interactive)
        art_header.setStretchLastSection(True)
        for column, width in enumerate((210, 130, 110, 360)):
            self.artifacts_table.setColumnWidth(column, width)
        self.artifacts_table.hide()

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
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
            )
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(14, 12, 14, 12)
            card_layout.setSpacing(8)

            top_row = QHBoxLayout()
            top_row.setSpacing(8)
            disk_title = _DiskPathLabel(f"磁碟 {disk_label}", card)
            disk_title.setToolTip(f"磁碟 {disk_label}（共 {len(members)} 個路徑共用此磁碟空間）")
            bar = QProgressBar(card)
            bar.setRange(0, 100)
            bar.setValue(used_pct)
            bar.setFormat(f"已用 {used_pct}%｜可用 {self._format_size(free)} / {self._format_size(total)}")
            bar.setToolTip(bar.format())
            # Keep figures legible at both low and high utilisation.
            bar.setTextVisible(False)
            figures = QLabel(bar.format(), card)
            figures.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 700;")
            figures.setWordWrap(True)
            bar.setAccessibleName(bar.format())
            bar.setFixedHeight(10)
            tone = MIDNIGHT_ANALYST.status_warning if used_pct >= 80 else MIDNIGHT_ANALYST.accent
            if used_pct >= 80:
                bar.setProperty("severity", "warning")
            bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; "
                f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.app_bg}; "
                f"font-weight: 700; text-align: center; min-height: 8px; }}"
                f"QProgressBar::chunk {{ background: {tone}; border-radius: 3px; }}"
            )
            top_row.addWidget(disk_title, 1)
            top_row.addWidget(figures, 2)
            card_layout.addLayout(top_row)
            card_layout.addWidget(bar)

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
        current = self.artifacts_table.currentRow()
        if current >= 0 and self.artifacts_table.isRowHidden(current):
            self.artifacts_table.clearSelection()
            self.artifacts_table.setCurrentCell(-1, -1)

    def _inspect_artifact(self, row: int, _column: int, _old_row: int, _old_column: int) -> None:
        if row < 0 or row >= self.artifacts_table.rowCount():
            self.artifact_inspector_text.setText("選擇盤點項目，查看原始狀態及大小完整度。")
            return
        name, size, completeness, status = (self.artifacts_table.item(row, col) for col in range(4))
        if name is None or size is None or completeness is None or status is None:
            self.artifact_inspector_text.setText("此項目尚未完整讀取，請重新盤點。")
            return
        self.artifact_inspector_text.setText(
            f"{name.text()}\n已量測：{size.toolTip()}｜大小完整：{completeness.text()}\n"
            f"引用與保留狀態：{status.text()}"
        )

    def _apply(self, value: object) -> None:
        if self._closing or not isinstance(value, StorageOverview):
            return
        self._loaded = True
        self._last_scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.artifacts_table.setCurrentCell(-1, -1)
        self._inspect_artifact(-1, -1, -1, -1)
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
                if column == 1:
                    item.setData(Qt.ItemDataRole.UserRole, location.path)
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
        self.locations_table.setVisible(self.locations_table.rowCount() > 0)
        self.artifacts_table.setVisible(self.artifacts_table.rowCount() > 0)
        if self.locations_table.rowCount() > 0:
            self._sync_locations_table_layout()
        if self.artifacts_table.rowCount() > 0:
            self.artifacts_table.resizeRowsToContents()
            visible_rows = min(self.artifacts_table.rowCount(), 4)
            header_h = max(
                self.artifacts_table.horizontalHeader().height(),
                self.artifacts_table.horizontalHeader().sizeHint().height(),
                28,
            )
            rows_h = sum(self.artifacts_table.rowHeight(r) for r in range(visible_rows))
            min_h = (
                header_h
                + rows_h
                + 2 * self.artifacts_table.frameWidth()
                + self.artifacts_table.horizontalScrollBar().sizeHint().height()
            )
            self.artifacts_table.setMinimumHeight(min(min_h, 200))
            self.artifacts_table.setMaximumHeight(360)
        complete_count = sum(1 for item in value.artifacts if item.complete)
        self.locations_summary_label.setText(
            f"磁碟位置 {len(value.locations)} 個（涵蓋 {unique_disks} 顆磁碟）。每顆磁碟僅顯示一次容量，共用位置列於下方。"
        )
        self.artifacts_summary_label.setText(
            f"盤點項目 {len(value.artifacts)} 個；大小完整 {complete_count} 個、"
            f"部分或不完整 {len(value.artifacts) - complete_count} 個。"
            + ("已達盤點上限，清單或大小可能不完整。" if value.limited else "")
        )
        root_summary = value.inventory_path or "未提供盤點位置"
        scan_note = f"唯讀掃描時間：{self._last_scan_time}"
        detail = f"盤點根目錄：{root_summary}｜{scan_note}｜{value.inventory_status}"
        if value.inventory_available:
            self.status_label.setText(
                f"{detail}。所有版本仍保留，清理須另行核對引用與 Owner 授權。")
        else:
            self.status_label.setText(f"盤點未完成：{detail}。未將缺失或不可讀位置視為空清單。")
        self.references_detail_label.setText(
            f"盤點目標：{root_summary}\n"
            f"唯讀掃描時間：{self._last_scan_time}\n"
            f"盤點狀態：{value.inventory_status}\n"
            f"盤點上限：最多 64 個版本／4096 項；套件根僅列一列；"
            f"{'本次已達上限，顯示大小為下界。' if value.limited else '未觸及盤點上限。'}\n"
            f"處置原則：本頁為唯讀盤點，不會自動刪除或清理。清理前請另至「資料與更新／系統狀態」核對引用、備份與 Owner 授權。"
        )

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if self.locations_table.rowCount() > 0:
            QTimer.singleShot(0, self, self._sync_locations_table_layout)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if self.locations_table.rowCount() > 0:
            QTimer.singleShot(0, self, self._sync_locations_table_layout)

    def _sync_locations_table_layout(self) -> None:
        """依可用寬度調適路徑欄（中段省略）與高度，避免水平溢位與空白高度。"""
        if self._closing or self.locations_table.rowCount() <= 0:
            return
        table = self.locations_table
        header = table.horizontalHeader()
        for col in (0, 2, 3, 4):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        table.resizeColumnToContents(0)
        table.resizeColumnToContents(2)
        table.resizeColumnToContents(3)
        table.resizeColumnToContents(4)

        other_width = sum(table.columnWidth(c) for c in (0, 2, 3, 4))
        viewport_width = table.viewport().width()
        if viewport_width <= 0:
            viewport_width = max(0, self.width() - 56) if self.width() > 0 else 900
        available_path_w = viewport_width - other_width - 2

        if available_path_w < 220:
            header.setSectionResizeMode(1, QHeaderView.Interactive)
            target_path_w = 220
            table.setColumnWidth(1, target_path_w)
            hsb_needed = True
        else:
            header.setSectionResizeMode(1, QHeaderView.Stretch)
            target_path_w = available_path_w
            hsb_needed = False

        fm = QFontMetrics(table.font())
        elide_budget = max(80, target_path_w - 16)
        for row in range(table.rowCount()):
            item = table.item(row, 1)
            if item is None:
                continue
            full_path = item.data(Qt.ItemDataRole.UserRole) or item.toolTip() or item.text()
            if isinstance(full_path, str) and full_path:
                item.setText(fm.elidedText(full_path, Qt.TextElideMode.ElideMiddle, elide_budget))
                item.setToolTip(full_path)

        table.resizeRowsToContents()
        visible_rows = min(table.rowCount(), 6)
        header_h = max(header.height(), header.sizeHint().height(), 28)
        rows_h = sum(table.rowHeight(r) for r in range(visible_rows))
        hsb_h = table.horizontalScrollBar().sizeHint().height() if hsb_needed else 0
        fitted_h = header_h + rows_h + 2 * table.frameWidth() + hsb_h + 4
        table.setMinimumHeight(fitted_h)
        table.setMaximumHeight(fitted_h if table.rowCount() <= 6 else 360)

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
