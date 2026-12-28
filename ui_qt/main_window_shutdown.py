"""MainWindow 合作式關閉與 Qt deferred delete 協調器。"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, Sequence

from PySide6.QtCore import QCoreApplication, QEvent, QTimer
from PySide6.QtWidgets import QApplication

from ui_qt.crash_diagnostics import record_diagnostic
from ui_qt.workers.task_worker import (
    request_cooperative_task_worker_shutdown,
    running_task_workers,
)

_LOGGER = logging.getLogger("ui_qt.main")

_CLOSE_REQUEST_VIEW_ATTRS = ("research_timeline_view", "storage_overview_view")
_BEGIN_SHUTDOWN_VIEW_ATTRS = (
    "workbench_view",
    "decision_desk_view",
    "portfolio_view",
    "backtest_view",
    "recommendation_view",
    "watchlist_view",
    "industry_theme_map_view",
    "technical_official_research_view",
    "technical_official_ma_research_view",
    "technical_official_revenue_research_view",
    "technical_official_composite_research_view",
    "technical_official_composite_price_research_view",
)


def drain_qt_deferred_deletes(
    app: QApplication,
    windows: Sequence[Any],
    *,
    record_diagnostic_fn: Callable[..., Any] = record_diagnostic,
) -> None:
    """在 QApplication 有效期間釋放已關閉的 GUI QObject。"""

    record_diagnostic_fn("qt_deferred_delete_drain_started")

    for window in windows:
        try:
            delete_later = getattr(window, "deleteLater", None)
        except RuntimeError:
            continue
        if not callable(delete_later):
            continue
        try:
            delete_later()
        except RuntimeError:
            # 其他關閉路徑可能已先釋放 wrapper；不要再次觸碰失效 C++ object。
            continue
    try:
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
    except RuntimeError:
        # 視窗收尾過程中，排隊的 Qt 回呼可能觸碰到已刪除的子元件；不轉成二次錯誤。
        record_diagnostic_fn("qt_deferred_delete_drain_stopped_invalid_object")
        return
    # processEvents 可能才配送 QThread.finished 的 queued cleanup；若該回呼
    # 在視窗釋放後呼叫 worker.deleteLater，第二次有限 flush 會在 Qt 尚有效時
    # 一併排空新建立的 DeferredDelete。
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    record_diagnostic_fn("qt_deferred_delete_drain_finished")


class MainWindowShutdownCoordinator:
    """協調主視窗的合作式關閉、背景依賴取消與輪詢自動收尾。"""

    @staticmethod
    def record_message(message: str) -> None:
        """把關閉生命週期寫入既有 logger，避免只靠使用者重按 X。"""

        _LOGGER.info(message)

    @staticmethod
    def record_diagnostic(
        event: str,
        *,
        elapsed_seconds: float | None = None,
        worker_count: int | None = None,
        background_process_running: bool | None = None,
    ) -> None:
        """保存不含路徑或工作參數的關閉階段摘要。"""

        record_diagnostic(
            f"ui_shutdown_{event}",
            elapsed_seconds=elapsed_seconds,
            worker_count=worker_count,
            background_process_running=background_process_running,
        )

    @classmethod
    def request_dependencies(
        cls,
        window: Any,
        *,
        send_cancel: bool,
        request_worker_shutdown: Callable[[], Sequence[Any]] = request_cooperative_task_worker_shutdown,
        query_running_workers: Callable[[], Sequence[Any]] = running_task_workers,
    ) -> tuple[tuple[Any, ...], bool]:
        """送出冪等取消並回報仍未完成的背景依賴。"""

        update_view = getattr(window, "update_view", None)
        theme_view = getattr(window, "industry_theme_map_view", None)
        if send_cancel and theme_view is not None:
            try:
                theme_view.shutdown()
            except Exception as exc:  # pragma: no cover - defensive UI path
                cls.record_message(f"IndustryThemeMapView 關閉協調失敗：{exc}")
        theme_notes = getattr(window, "theme_research_notes_widget", None)
        if send_cancel and theme_notes is not None:
            theme_notes.shutdown()
        price_notes = getattr(
            getattr(window, "stock_research_workspace", None),
            "price_notes_widget",
            None,
        )
        if send_cancel and price_notes is not None:
            price_notes.shutdown()
        h20_controller = getattr(window, "_h20_controller", None)
        if send_cancel and h20_controller is not None:
            try:
                h20_controller.cancel_all_workers()
                loading_timer = getattr(window, "_personal_h20_loading_timer", None)
                if loading_timer is not None:
                    loading_timer.stop()
            except Exception as exc:  # pragma: no cover - defensive UI path
                cls.record_message(f"PersonalH20Controller 關閉協調失敗：{exc}")
        if send_cancel:
            update_shutdown = getattr(update_view, "begin_shutdown", None)
            if not callable(update_shutdown):
                update_shutdown = getattr(
                    update_view, "request_cooperative_shutdown", None
                )
            if callable(update_shutdown):
                try:
                    # UpdateView 會建立本次 TPEX cancel marker，並阻止 queued
                    # callback 在收尾期間重新啟動 worker。
                    update_shutdown()
                except Exception as exc:  # pragma: no cover - defensive UI path
                    cls.record_message(f"UpdateView 關閉協調失敗：{exc}")

        if send_cancel:
            try:
                remaining_workers: Sequence[Any] = request_worker_shutdown()
            except Exception as exc:  # pragma: no cover - defensive UI path
                cls.record_message(f"背景 worker 關閉協調失敗：{exc}")
                remaining_workers = (exc,)
        else:
            try:
                remaining_workers = query_running_workers()
            except Exception as exc:  # pragma: no cover - defensive UI path
                cls.record_message(f"背景 worker 狀態查詢失敗：{exc}")
                remaining_workers = (exc,)

        try:
            background_process_running = bool(
                update_view is not None
                and getattr(
                    update_view,
                    "has_running_background_process",
                    lambda: False,
                )()
            )
        except Exception as exc:  # pragma: no cover - defensive UI path
            cls.record_message(f"TPEX 背景程序狀態未知：{exc}")
            background_process_running = True
        return tuple(remaining_workers), background_process_running

    @classmethod
    def freeze_child_refresh_sources(cls, window: Any) -> None:
        """凍結有 pending generation 的子頁，避免取消後又補起新 worker。"""

        get_view = getattr(window, "_get_existing_view_attr", None)
        resolve_view = get_view if callable(get_view) else (lambda attr: getattr(window, attr, None))

        for attribute in _CLOSE_REQUEST_VIEW_ATTRS:
            view = resolve_view(attribute)
            close = getattr(view, "request_close", None)
            if callable(close):
                close()

        for attribute in _BEGIN_SHUTDOWN_VIEW_ATTRS:
            view = resolve_view(attribute)
            begin_shutdown = getattr(view, "begin_shutdown", None)
            if not callable(begin_shutdown):
                continue
            try:
                begin_shutdown()
            except Exception as exc:  # pragma: no cover - defensive UI path
                cls.record_message(f"{attribute} 關閉 gate 設定失敗：{exc}")

        for view in getattr(window, "shared_market_consumers", ()):
            begin_shutdown = getattr(view, "begin_shutdown", None)
            if callable(begin_shutdown):
                try:
                    begin_shutdown()
                except Exception as exc:  # pragma: no cover - defensive UI path
                    cls.record_message(f"研究盤勢 consumer 關閉 gate 設定失敗：{exc}")

    @staticmethod
    def lock_shutdown_ui(window: Any) -> None:
        """鎖住內容操作但保留事件迴圈與狀態列可更新。"""

        central_widget = getattr(window, "centralWidget", None)
        central = central_widget() if callable(central_widget) else None
        if central is not None:
            central.setEnabled(False)

    @classmethod
    def poll_close(
        cls,
        window: Any,
        *,
        request_worker_shutdown: Callable[[], Sequence[Any]] = request_cooperative_task_worker_shutdown,
        query_running_workers: Callable[[], Sequence[Any]] = running_task_workers,
    ) -> None:
        """在 worker／外部 process 安全完成後自動完成原本的 close。"""

        if not getattr(window, "_shutdown_close_requested", False) or getattr(
            window, "_shutdown_close_finalizing", False
        ):
            return
        remaining_workers, background_process_running = cls.request_dependencies(
            window,
            send_cancel=False,
            request_worker_shutdown=request_worker_shutdown,
            query_running_workers=query_running_workers,
        )
        blockers: list[str] = []
        if remaining_workers:
            blockers.append(f"{len(remaining_workers)} 個合作式取消中的背景工作")
        if background_process_running:
            blockers.append("TPEX 背景更新程序（等待 cancel-completed）")
        blocker_tuple = tuple(blockers)
        if blocker_tuple:
            now = time.monotonic()
            if blocker_tuple != getattr(window, "_shutdown_close_last_blockers", ()):
                window._shutdown_close_last_blockers = blocker_tuple
                window._shutdown_close_last_diagnostic_monotonic = now
                started = getattr(window, "_shutdown_close_started_monotonic", None)
                elapsed = now - started if started is not None else 0.0
                cls.record_diagnostic(
                    "waiting",
                    elapsed_seconds=elapsed,
                    worker_count=len(remaining_workers),
                    background_process_running=background_process_running,
                )
                cls.record_message(
                    "主視窗關閉仍在等待：" + "、".join(blocker_tuple)
                )
                window.statusBar().showMessage(
                    "已暫停關閉：" + "、".join(blocker_tuple)
                    + "；目前仍在安全收尾，完成後會自動關閉。"
                )
            elif (
                getattr(window, "_shutdown_close_last_diagnostic_monotonic", None) is None
                or now - window._shutdown_close_last_diagnostic_monotonic >= 5.0
            ):
                window._shutdown_close_last_diagnostic_monotonic = now
                started = getattr(window, "_shutdown_close_started_monotonic", None)
                elapsed = now - started if started is not None else 0.0
                cls.record_diagnostic(
                    "still_waiting",
                    elapsed_seconds=elapsed,
                    worker_count=len(remaining_workers),
                    background_process_running=background_process_running,
                )
                cls.record_message(
                    "主視窗關閉仍在等待（UI event loop 持續運作）："
                    f"elapsed={elapsed:.1f}s，原因=" + "、".join(blocker_tuple)
                )
                window.statusBar().showMessage(
                    f"已暫停關閉 {elapsed:.0f} 秒：" + "、".join(blocker_tuple)
                    + "；介面仍在等待安全收尾，完成後會自動關閉。"
                )
            return

        timer = getattr(window, "_shutdown_close_timer", None)
        if timer is not None:
            timer.stop()
        window._shutdown_close_finalizing = True
        started = getattr(window, "_shutdown_close_started_monotonic", None)
        elapsed = time.monotonic() - started if started is not None else 0.0
        cls.record_message(
            f"主視窗背景工作已安全收尾，關閉耗時 {elapsed:.3f} 秒；自動完成 close。"
        )
        cls.record_diagnostic(
            "workers_finished",
            elapsed_seconds=elapsed,
            worker_count=0,
            background_process_running=False,
        )
        window.statusBar().showMessage("背景工作已安全收尾，正在關閉…", 3_000)
        QTimer.singleShot(0, window.close)

    @classmethod
    def handle_close_event(
        cls,
        window: Any,
        event: Any,
        *,
        request_worker_shutdown: Callable[[], Sequence[Any]] = request_cooperative_task_worker_shutdown,
        query_running_workers: Callable[[], Sequence[Any]] = running_task_workers,
    ) -> None:
        """一次 X 請求合作式取消，完成後自動關閉，不要求再次按 X。"""

        if getattr(window, "_shutdown_close_finalizing", False):
            timer = getattr(window, "_shutdown_close_timer", None)
            if timer is not None:
                timer.stop()
            event.accept()
            return

        first_request = not getattr(window, "_shutdown_close_requested", False)
        if first_request:
            window._shutdown_close_requested = True
            if hasattr(window, "research_data"):
                window.research_data.close()
            realtime_view = getattr(window, "realtime_market_view", None)
            if realtime_view is not None:
                realtime_view.shutdown()
            window._shutdown_close_started_monotonic = time.monotonic()
            window._shutdown_close_last_blockers = ()
            window._shutdown_close_last_diagnostic_monotonic = None
            cls.record_diagnostic("requested")
            cls.freeze_child_refresh_sources(window)

            paper_prerequisite = getattr(window, "_research_paper_prerequisite_dialog", None)
            if paper_prerequisite is not None:
                paper_prerequisite.close()

            research_workspace = getattr(window, "stock_research_workspace", None)
            request_report_close = getattr(research_workspace, "request_close", None)
            if callable(request_report_close):
                request_report_close()
            for dialog in tuple(
                getattr(window, "_personal_h20_current_research_dialogs", {}).values()
            ):
                try:
                    dialog.close()
                except RuntimeError:
                    # 對話框可能已在 Qt 延後刪除佇列中；全域 worker 清理仍會等待。
                    continue

        remaining_workers, background_process_running = cls.request_dependencies(
            window,
            send_cancel=first_request,
            request_worker_shutdown=request_worker_shutdown,
            query_running_workers=query_running_workers,
        )
        if first_request:
            cls.record_diagnostic(
                "cancel_requested",
                elapsed_seconds=0.0,
                worker_count=len(remaining_workers),
                background_process_running=background_process_running,
            )
        if remaining_workers or background_process_running:
            cls.lock_shutdown_ui(window)
            parts: list[str] = []
            if remaining_workers:
                parts.append(f"{len(remaining_workers)} 個合作式取消中的背景工作")
            if background_process_running:
                parts.append("TPEX 背景更新程序（等待安全收尾）")
            blocker_tuple = tuple(parts)
            window._shutdown_close_last_blockers = blocker_tuple
            window.statusBar().showMessage(
                "已暫停關閉：" + "、".join(parts) + "；完成後將自動關閉。",
                10_000,
            )
            cls.record_message(
                "主視窗收到 close request，已進入合作式收尾：" + "、".join(parts)
            )
            timer = getattr(window, "_shutdown_close_timer", None)
            if timer is not None:
                timer.start()
            event.ignore()
            return

        window._shutdown_close_finalizing = True
        timer = getattr(window, "_shutdown_close_timer", None)
        if timer is not None:
            timer.stop()
        started = getattr(window, "_shutdown_close_started_monotonic", None)
        elapsed = time.monotonic() - started if started is not None else 0.0
        cls.record_message(
            f"主視窗閒置關閉耗時 {elapsed:.3f} 秒；沒有背景依賴。"
        )
        cls.record_diagnostic(
            "accepted_idle_close",
            elapsed_seconds=elapsed,
            worker_count=0,
            background_process_running=False,
        )
        event.accept()
