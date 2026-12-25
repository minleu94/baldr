"""個股研究報告背景載入、request ID、LRU 快取與合作式取消控制器（無 View 反向依賴）。"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
import time
from typing import Any

from PySide6.QtCore import QObject, Signal
from shiboken6 import isValid

from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO
from ui_qt.workers.task_worker import TaskWorker


class StockReportLoadController(QObject):
    """管理單股報告的背景讀取生命週期、過期回呼過濾、記憶體快取與安全關閉。"""

    loadStarted = Signal(int, str)
    reportLoaded = Signal(int, str, object, object)
    loadError = Signal(int, str, str)
    loadCancelled = Signal(int, str)
    workerFinished = Signal(object)
    readyToClose = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        cache_max_entries: int = 8,
        cache_ttl_seconds: float = 180.0,
    ) -> None:
        super().__init__(parent)
        self.request_id = 0
        self.active_code = ""
        self.completed_report_request_id: int | None = None
        self.active_worker: TaskWorker | None = None
        self.workers: set[TaskWorker] = set()
        self.closing = False
        self.general_report_cache: OrderedDict[
            tuple[str, tuple[str, ...]], tuple[float, StockResearchReportDTO]
        ] = OrderedDict()
        self.general_report_cache_max_entries = int(cache_max_entries)
        self.general_report_cache_ttl_seconds = float(cache_ttl_seconds)

    def begin_request(self, stock_code: str) -> int:
        """建立新請求世代、更新作用中代號並取消前一個背景讀取。"""

        self.request_id += 1
        self.completed_report_request_id = None
        self.active_code = stock_code
        self.cancel_active()
        return self.request_id

    def is_current(self, request_id: int, stock_code: str) -> bool:
        """核對回呼是否屬於最新請求且代號吻合。"""

        return request_id == self.request_id and stock_code == self.active_code

    def lookup_general_cache(
        self,
        cache_key: tuple[str, tuple[str, ...]],
        stock_code: str,
        *,
        force_refresh: bool = False,
        now_monotonic: float | None = None,
    ) -> StockResearchReportDTO | None:
        """查詢一般最新研究 LRU 快取；逾期或代號不符即淘汰。"""

        if force_refresh:
            self.general_report_cache.pop(cache_key, None)
            return None
        entry = self.general_report_cache.get(cache_key)
        if entry is None:
            return None
        cached_at, cached_report = entry
        now = time.monotonic() if now_monotonic is None else now_monotonic
        if (
            (now - cached_at) <= self.general_report_cache_ttl_seconds
            and str(cached_report.stock_code).strip() == stock_code
        ):
            self.general_report_cache.move_to_end(cache_key)
            return cached_report
        self.general_report_cache.pop(cache_key, None)
        return None

    def store_general_cache(
        self,
        cache_key: tuple[str, tuple[str, ...]],
        report: StockResearchReportDTO,
        *,
        now_monotonic: float | None = None,
    ) -> None:
        """寫入一般最新研究 LRU 快取並維持最大容量。"""

        now = time.monotonic() if now_monotonic is None else now_monotonic
        self.general_report_cache[cache_key] = (now, report)
        self.general_report_cache.move_to_end(cache_key)
        while len(self.general_report_cache) > self.general_report_cache_max_entries:
            self.general_report_cache.popitem(last=False)

    def start_load(
        self,
        request_id: int,
        stock_code: str,
        context: ResearchStockContextDTO | None,
        task: Callable[..., StockResearchReportDTO],
    ) -> TaskWorker:
        """啟動背景 TaskWorker 並將事件轉發為控制器訊號。"""

        worker = TaskWorker(task)
        self.workers.add(worker)
        self.active_worker = worker
        worker.started.connect(
            lambda rid=request_id, code=stock_code: self._emit_if_alive("loadStarted", rid, code)
        )
        worker.finished.connect(
            lambda report, rid=request_id, code=stock_code, ctx=context: self._emit_if_alive(
                "reportLoaded", rid, code, report, ctx
            )
        )
        worker.error.connect(
            lambda error, rid=request_id, code=stock_code: self._emit_if_alive("loadError", rid, code, error)
        )
        worker.cancelled.connect(
            lambda rid=request_id, code=stock_code: self._emit_if_alive("loadCancelled", rid, code)
        )
        worker.native_thread_finished.connect(
            lambda current=worker: self._on_worker_finished(current)
        )
        worker.start()
        return worker

    def _emit_if_alive(self, signal_name: str, *args: Any) -> None:
        # 視窗可能在原生執行緒完成的 queued callback 送達前已被 Qt 釋放。
        if isValid(self) and not self.closing:
            getattr(self, signal_name).emit(*args)

    def cancel_active(self) -> None:
        """合作式取消目前執行中的主要 worker。"""

        worker = self.active_worker
        if worker is not None and worker.isRunning():
            worker.cancel(cooperative=True, wait=False)

    def request_close(self) -> bool:
        """標記關閉、作廢現有 request ID 並合作式取消所有執行中 worker。"""

        self.closing = True
        self.request_id += 1
        active_workers = [item for item in self.workers if item.isRunning()]
        if (
            self.active_worker is not None
            and self.active_worker.isRunning()
            and self.active_worker not in active_workers
        ):
            active_workers.append(self.active_worker)
        if active_workers:
            for current in active_workers:
                current.cancel(cooperative=True, wait=False)
            return False
        return True

    def is_busy(self) -> bool:
        return any(worker.isRunning() for worker in self.workers)

    def _on_worker_finished(self, worker: TaskWorker) -> None:
        self.workers.discard(worker)
        if self.active_worker is worker:
            self.active_worker = None
        if isValid(self):
            self.workerFinished.emit(worker)
        if not isinstance(worker, QObject) or isValid(worker):
            worker.deleteLater()
        if isValid(self) and self.closing and not self.is_busy():
            self.readyToClose.emit()
