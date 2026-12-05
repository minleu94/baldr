"""全站共用的唯讀排程狀態表格元件（供資料與更新、系統狀態共用）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHeaderView, QTableWidget, QTableWidgetItem, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.table_style import apply_financial_table_style

_TAIPEI_TZ = ZoneInfo("Asia/Taipei")

_STATUS_COLOR_MAP = {
    "success": MIDNIGHT_ANALYST.status_success,
    "ok": MIDNIGHT_ANALYST.status_success,
    "passed": MIDNIGHT_ANALYST.status_success,
    "current": MIDNIGHT_ANALYST.status_success,
    "attention": MIDNIGHT_ANALYST.status_warning,
    "warning": MIDNIGHT_ANALYST.status_warning,
    "stale": MIDNIGHT_ANALYST.status_warning,
    "degraded": MIDNIGHT_ANALYST.status_warning,
    "error": MIDNIGHT_ANALYST.danger,
    "failed": MIDNIGHT_ANALYST.danger,
    "unavailable": MIDNIGHT_ANALYST.text_muted,
    "missing": MIDNIGHT_ANALYST.text_muted,
    "unknown": MIDNIGHT_ANALYST.text_muted,
}

_STATUS_LABEL_MAP = {
    "success": "正常",
    "ok": "正常",
    "passed": "正常",
    "current": "正常",
    "attention": "需處理",
    "warning": "需處理",
    "stale": "過期",
    "degraded": "降級",
    "error": "失敗",
    "failed": "失敗",
    "unavailable": "不可用",
    "missing": "不可用",
    "unknown": "未知",
}


def _format_observed_time(raw: Any) -> str:
    txt = str(raw or "").strip()
    if not txt or txt == "—":
        return "—"
    try:
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(_TAIPEI_TZ)
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return txt[:16].replace("T", " ") if "T" in txt else txt


class SchedulerStatusTable(QTableWidget):
    """結構化排程任務狀態表：工作名稱｜語意狀態｜觀測時間｜診斷摘要。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(0, 4, parent)
        self.setObjectName("sharedSchedulerStatusTable")
        self.setHorizontalHeaderLabels(("工作名稱", "狀態", "觀測時間", "診斷摘要"))
        self.verticalHeader().setVisible(False)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.setAlternatingRowColors(True)
        apply_financial_table_style(self, minimum_visible_rows=3)
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

    def set_operations(self, operations: Sequence[Mapping[str, Any]] | None) -> None:
        rows = list(operations or ())
        self.setRowCount(len(rows))
        for idx, op in enumerate(rows):
            name = str(op.get("label") or op.get("name") or op.get("operation") or "未命名工作")
            raw_status = str(op.get("status") or op.get("result") or "unknown").strip().lower()
            raw_label = str(op.get("status_label") or "").strip()
            if raw_label and raw_label.lower() not in _STATUS_LABEL_MAP:
                status_text = raw_label
            else:
                status_text = _STATUS_LABEL_MAP.get(raw_label.lower() or raw_status, _STATUS_LABEL_MAP.get(raw_status, "未知"))
            observed = _format_observed_time(op.get("observed_at") or op.get("updated_at") or op.get("timestamp"))
            summary = str(op.get("summary") or op.get("message") or op.get("reason") or "—")
            for col, text in enumerate((name, status_text, observed, summary)):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if col == 1:
                    color = _STATUS_COLOR_MAP.get(raw_status, MIDNIGHT_ANALYST.text_secondary)
                    item.setForeground(QColor(color))
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.setItem(idx, col, item)
        self.resizeRowsToContents()
