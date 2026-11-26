"""綜合選股的每日排程名單。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app_module.recommendation.contracts import SnapshotCohortCoverageStatus
from app_module.saved_recommendation_queries import execution_result_config
from app_module.scheduled_recommendation_status import (
    DailyScheduledRecommendation,
    read_daily_scheduled_recommendation,
)
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.views.recommendation.presenter import recommendation_item_to_view_row
from ui_qt.workers.task_worker import TaskWorker


_COLUMNS = ("證券代號", "證券名稱", "收盤價", "總分", "推薦理由")


class DailyRecommendationList(QWidget):
    openResultRequested = Signal(str)

    def __init__(self, output_root: str | Path) -> None:
        super().__init__()
        self.setObjectName("dailyRecommendationList")
        self._output_root = output_root
        self._worker: TaskWorker | None = None
        self._result_id = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel()
        self.status.setObjectName("dailyRecommendationListStatus")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)

        actions = QHBoxLayout()
        self.open_result_button = QPushButton("查看原推薦與理由")
        self.open_result_button.clicked.connect(self._open_result)
        self.open_result_button.hide()
        actions.addWidget(self.open_result_button)
        self.reload_button = QPushButton("重新讀取")
        self.reload_button.setAccessibleName("重新讀取每日推薦排程名單")
        self.reload_button.clicked.connect(self.reload)
        actions.addWidget(self.reload_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.table = QTableView()
        self.table.setObjectName("dailyRecommendationListTable")
        self.table.setAccessibleName("每日排程推薦股票")
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.hide()
        self.table.doubleClicked.connect(self._open_result)
        layout.addWidget(self.table, 1)
        layout.addStretch()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.reload()

    @Slot()
    def reload(self) -> None:
        if self._worker is not None:
            return
        self._result_id = ""
        self.table.hide()
        self.open_result_button.hide()
        self.reload_button.setEnabled(False)
        self._set_status("正在讀取每日排程名單…")
        worker = TaskWorker(read_daily_scheduled_recommendation, self._output_root)
        self._worker = worker
        worker.finished.connect(self._apply_result)
        worker.error.connect(self._show_error)
        worker.native_thread_finished.connect(self._release_worker)
        worker.start()

    @Slot(object)
    def _apply_result(self, result: DailyScheduledRecommendation) -> None:
        pointer, read_model = result.pointer, result.read_model
        if pointer is None or read_model is None:
            self._set_status(result.latest_issue + "目前沒有可顯示的保存名單。", result.diagnostic)
            return

        execution = read_model.execution
        legacy = read_model.legacy_result
        data_date = "未提供"
        note = "供研究參考。"
        if execution is not None:
            rows = [
                recommendation_item_to_view_row(item, ml_status=read_model.ml_read_status)
                for item in execution.items
            ]
            data_date = execution_result_config(execution).get("data_as_of_date") or (
                execution.context.as_of_date.isoformat() if execution.context.as_of_date else data_date
            )
            cohort = execution.context.snapshot_cohort
            if cohort is not None:
                if cohort.coverage_status is not SnapshotCohortCoverageStatus.COMPLETE:
                    note = "部分來源涵蓋受限。" + note
                note = f"掃描範圍 {cohort.requested_count} 檔。" + note
        elif legacy is not None:
            rows = [
                {"證券代號": item.stock_code, "證券名稱": item.stock_name, "收盤價": item.close_price,
                 "總分": item.total_score, "推薦理由": item.recommendation_reasons}
                for item in legacy.recommendations
            ]
            data_date = legacy.run_context.get("data_as_of_date") or legacy.run_context.get("data_date") or data_date
            note = "舊格式保存結果。" + note
        else:
            return

        is_today = pointer.decision_date == result.today and not result.latest_issue
        label = "今日推薦" if is_today else "最近一次成功的名單"
        issue = result.latest_issue or ("今日名單尚未發布。" if not is_today else "")
        count = f"{pointer.recommendations_count} 檔入選"
        status = f"{label}｜決策日 {pointer.decision_date.isoformat()}｜行情日 {data_date}｜{count}。{note}"
        self._set_status("\n".join(part for part in (issue, status) if part), result.diagnostic)
        self._result_id = pointer.result_id
        self.open_result_button.show()
        if rows:
            previous = self.table.model()
            frame = pd.DataFrame(rows, columns=list(_COLUMNS))
            model = PandasTableModel(frame, parent=self.table, decimal_places_by_column={"收盤價": 2, "總分": 2})
            self.table.setModel(model)
            if previous is not None:
                previous.deleteLater()
            header = self.table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(len(_COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)
            self.table.show()

    def _set_status(self, message: str, diagnostic: str = "") -> None:
        self.status.setText(message)
        self.status.setToolTip(diagnostic[:400])
        self.status.setAccessibleDescription(diagnostic[:400])

    @Slot(str)
    def _show_error(self, message: str) -> None:
        self._set_status("每日推薦名單讀取失敗。", message.partition("\n")[0])

    @Slot()
    def _release_worker(self) -> None:
        worker, self._worker = self._worker, None
        self.reload_button.setEnabled(True)
        if worker is not None:
            worker.deleteLater()

    @Slot()
    def _open_result(self) -> None:
        if self._result_id:
            self.openResultRequested.emit(self._result_id)
