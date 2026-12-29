"""PortfolioView 交易歷史背景載入與交易日誌面板控制。

由 ``ui_qt.views.portfolio_view`` 拆出；維持背景 worker 取消保護、
過時請求丟棄與完整 Decimal 欄位模型。
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any, Dict, Optional

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QListWidgetItem, QMessageBox

from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.views.portfolio.data_readers import (
    _TRADE_HISTORY_COLUMNS,
    _load_trade_history_frame,
)
from ui_qt.views.portfolio.identity_and_receipts import _first_error_line
from ui_qt.widgets.table_style import clamp_table_column_widths
from ui_qt.workers.task_worker import TaskWorker

logger = logging.getLogger(__name__)


def _load_trades_history(view):
    """讀取交易明細；正式 MainWindow 模式在背景讀取及建立資料投影。"""

    if view._closing:
        return
    stock_code = view._trade_history_stock_code()
    if view.async_refresh:
        view._start_trade_history_worker(stock_code)
        return

    try:
        frame = _load_trade_history_frame(view.portfolio_service, stock_code)
    except Exception as e:
        logger.error("Failed to load trades history: %s", e)
        view.trades_table.setEnabled(True)
        view.trade_filter_status_label.setText(
            f"交易歷史載入失敗｜{view._trade_history_scope_label(stock_code)}｜{_first_error_line(str(e))}"
        )
        view._sync_selected_trade_action()
        return
    view._apply_trade_history_frame(frame, stock_code)


def _trade_history_scope_label(stock_code: str) -> str:
    return f"目前只顯示：{stock_code}" if stock_code else "顯示全部交易歷史"


def _trade_history_stock_code(view) -> str:
    if view._trade_history_filter_override is not None:
        return view._trade_history_filter_override
    return view.selected_stock_code


def _apply_trade_history_filter(view) -> None:
    stock_code = view.trade_filter_input.text().strip().upper()
    if stock_code and not re.fullmatch(r"[0-9A-Z]+", stock_code):
        view.trade_filter_status_label.setText("請輸入完整股票代號。")
        return
    view._trade_history_filter_override = stock_code
    view._load_trades_history()


def _empty_trade_history_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=_TRADE_HISTORY_COLUMNS)


def _set_empty_trade_history_model(view) -> None:
    view.trades_model = PandasTableModel(view._empty_trade_history_frame())
    view.trades_model.setVisibleColumns(
        [column for column in _TRADE_HISTORY_COLUMNS if column != "_trade_id"]
    )
    view.trades_table.setModel(view.trades_model)
    view._sync_selected_trade_action()


def _start_trade_history_worker(view, stock_code: str) -> None:
    if view._closing:
        return
    view._trade_history_generation += 1
    generation = view._trade_history_generation
    previous_worker = view._trade_history_worker
    view._trade_history_worker = None
    if previous_worker is not None:
        if previous_worker not in view._retired_trade_history_workers:
            view._retired_trade_history_workers.append(previous_worker)
        try:
            previous_worker.cancel(cooperative=True, wait=False)
        except RuntimeError:
            view._retired_trade_history_workers.remove(previous_worker)

    preserve_previous = (
        view.trades_model is not None
        and view._trade_history_applied_filter == stock_code
    )
    if not preserve_previous:
        view._trade_history_applied_filter = None
        view._set_empty_trade_history_model()

    previous_count = view.trades_model.rowCount() if preserve_previous else 0
    scope = view._trade_history_scope_label(stock_code)
    if previous_count:
        view.trade_filter_status_label.setText(
            f"交易歷史更新中；暫留前次 {previous_count} 筆｜{scope}"
        )
    else:
        view.trade_filter_status_label.setText(f"交易歷史載入中｜{scope}")
    view.clear_trade_filter_button.setEnabled(bool(stock_code))
    view.trades_table.setEnabled(False)
    view.delete_selected_trade_button.setEnabled(False)

    worker = TaskWorker(
        _load_trade_history_frame,
        view.portfolio_service,
        stock_code,
    )
    view._trade_history_worker = worker
    view._trade_history_worker_context[worker] = (generation, stock_code)
    worker.finished.connect(view._on_trade_history_worker_finished)
    worker.error.connect(view._on_trade_history_worker_error)
    worker.cancelled.connect(view._on_trade_history_worker_cancelled)
    worker.native_thread_finished.connect(view._on_trade_history_worker_native_finished)
    try:
        worker.start()
    except Exception as exc:  # noqa: BLE001 - thread startup is a UI boundary
        view._handle_trade_history_error(
            generation,
            stock_code,
            worker,
            f"{type(exc).__name__}: {exc}",
        )
        view._release_trade_history_worker(worker)


def _trade_history_request_is_current(
    view,
    generation: int,
    stock_code: str,
    worker: TaskWorker,
) -> bool:
    return (
        not view._closing
        and generation == view._trade_history_generation
        and stock_code == view._trade_history_stock_code()
        and worker is view._trade_history_worker
    )


def _trade_history_worker_signal_context(
    view,
) -> tuple[TaskWorker, int, str] | None:
    worker = view.sender()
    if not isinstance(worker, TaskWorker):
        return None
    context = view._trade_history_worker_context.get(worker)
    if context is None:
        return None
    generation, stock_code = context
    return worker, generation, stock_code


def _on_trade_history_worker_finished(view, frame: object) -> None:
    context = view._trade_history_worker_signal_context()
    if context is None:
        return
    worker, generation, stock_code = context
    if not view._trade_history_request_is_current(generation, stock_code, worker):
        return
    if not isinstance(frame, pd.DataFrame):
        view._handle_trade_history_error(
            generation,
            stock_code,
            worker,
            "交易歷史 worker 未回傳 DataFrame",
        )
        return
    try:
        view._apply_trade_history_frame(frame, stock_code)
    except Exception as exc:  # noqa: BLE001 - rendering remains a UI boundary
        view._handle_trade_history_error(
            generation,
            stock_code,
            worker,
            f"{type(exc).__name__}: {exc}",
        )


def _on_trade_history_worker_error(view, message: str) -> None:
    context = view._trade_history_worker_signal_context()
    if context is None:
        return
    worker, generation, stock_code = context
    view._handle_trade_history_error(generation, stock_code, worker, message)


def _on_trade_history_worker_cancelled(view) -> None:
    context = view._trade_history_worker_signal_context()
    if context is None:
        return
    worker, generation, stock_code = context
    if not view._trade_history_request_is_current(generation, stock_code, worker):
        return
    view.trades_table.setEnabled(True)
    view.trade_filter_status_label.setText(
        f"交易歷史讀取已取消｜{view._trade_history_scope_label(stock_code)}"
    )
    view._sync_selected_trade_action()


def _handle_trade_history_error(
    view,
    generation: int,
    stock_code: str,
    worker: TaskWorker,
    message: str,
) -> None:
    if not view._trade_history_request_is_current(generation, stock_code, worker):
        return
    error_line = _first_error_line(message)
    logger.error("Failed to load trades history: %s", error_line)
    view.trades_table.setEnabled(True)
    previous_count = (
        view.trades_model.rowCount()
        if view._trade_history_applied_filter == stock_code and view.trades_model is not None
        else 0
    )
    if previous_count:
        view.trade_filter_status_label.setText(
            f"交易歷史更新失敗；暫留前次 {previous_count} 筆｜"
            f"{view._trade_history_scope_label(stock_code)}｜{error_line}"
        )
    else:
        view.trade_filter_status_label.setText(
            f"交易歷史載入失敗；尚無結果｜"
            f"{view._trade_history_scope_label(stock_code)}｜{error_line}"
        )
    view.clear_trade_filter_button.setEnabled(bool(stock_code))
    view._sync_selected_trade_action()


def _apply_trade_history_frame(view, frame: pd.DataFrame, stock_code: str) -> None:
    view.selected_trade_id = ""
    view.trades_model = PandasTableModel(frame)
    view.trades_model.setVisibleColumns(
        [column for column in frame.columns if column != "_trade_id"]
    )
    view.trades_table.setModel(view.trades_model)
    view.trades_table.resizeColumnsToContents()
    clamp_table_column_widths(view.trades_table)
    view.trades_table.setEnabled(True)
    selection_model = view.trades_table.selectionModel()
    if selection_model is not None:
        selection_model.selectionChanged.connect(view._sync_selected_trade_action)
    view._trade_history_applied_filter = stock_code
    count = len(frame)
    view.trade_filter_status_label.setText(
        f"{view._trade_history_scope_label(stock_code)}｜{count} 筆"
    )
    view.clear_trade_filter_button.setEnabled(bool(stock_code))
    view._sync_selected_trade_action()


def _release_trade_history_worker(view, worker: TaskWorker) -> None:
    if view._trade_history_worker is worker:
        view._trade_history_worker = None
    view._trade_history_worker_context.pop(worker, None)
    if worker in view._retired_trade_history_workers:
        view._retired_trade_history_workers.remove(worker)
    worker.deleteLater()


def _on_trade_history_worker_native_finished(view) -> None:
    context = view._trade_history_worker_signal_context()
    if context is not None:
        worker, _, _ = context
        view._release_trade_history_worker(worker)


def _cancel_trade_history_requests(view) -> None:
    view._trade_history_generation += 1
    worker = view._trade_history_worker
    view._trade_history_worker = None
    if worker is None:
        return
    if worker not in view._retired_trade_history_workers:
        view._retired_trade_history_workers.append(worker)
    try:
        worker.cancel(cooperative=True, wait=False)
    except RuntimeError:
        view._retired_trade_history_workers.remove(worker)


def _selected_trade_record(view) -> Optional[Dict[str, Any]]:
    """取得目前表格中選取的原始交易，避免將衍生持倉列當作可刪除紀錄。"""
    if not view.trades_model:
        return None
    selection_model = view.trades_table.selectionModel()
    if selection_model is None:
        return None
    selected_rows = selection_model.selectedRows()
    if not selected_rows:
        return None

    row = selected_rows[0].row()
    df = view.trades_model.getDataFrame()
    if row < 0 or row >= len(df) or "_trade_id" not in df.columns:
        return None

    trade_id = str(df.iloc[row]["_trade_id"] or "").strip()
    if not trade_id:
        return None
    return {
        "trade_id": trade_id,
        "stock_code": str(df.iloc[row].get("證券代號", "")).strip(),
        "stock_name": str(df.iloc[row].get("證券名稱", "")).strip(),
        "side": str(df.iloc[row].get("買賣", "")).strip(),
        "quantity": df.iloc[row].get("交易股數", ""),
        "price": df.iloc[row].get("單價", ""),
    }


def _sync_selected_trade_action(view, *_args) -> None:
    """同步單筆刪除按鈕，未選取交易時永遠不可按。"""
    record = view._selected_trade_record()
    view.selected_trade_id = str(record["trade_id"]) if record is not None else ""
    view.delete_selected_trade_button.setEnabled(record is not None)
    if record is None:
        view.trade_selection_hint_label.setText("選取一筆交易後，可安全刪除該筆紀錄。")
        return
    view.trade_selection_hint_label.setText(
        f"已選取：{record['stock_code']} {record['stock_name']}｜刪除後會重算持倉。"
    )


def _delete_selected_trade(view) -> None:
    """以可見按鈕刪除單筆選取交易；實際寫入仍交由 service 驗證。"""
    record = view._selected_trade_record()
    if record is None:
        QMessageBox.information(view, "請先選取交易", "請先在交易歷史選取一筆交易紀錄。")
        return
    view._confirm_and_delete_trade(record)


def _clear_trade_history_filter(view):
    if view._v2_workspace_mounted:
        view._trade_history_filter_override = ""
        view.trade_filter_input.clear()
        view._load_trades_history()
        return
    view.selected_stock_code = ""
    view._load_trades_history()
    view._load_journal_entries()


def _load_journal_entries(view):
    """加載交易日記列表"""
    stock_code = view.selected_stock_code
    if view.async_refresh:
        if view._visible_secondary_tab != "journal":
            return
        view._set_journal_message("正在背景讀取覆盤日記…")
        service = view.journal_service
        view._queue_section_read(
            "journal", lambda: service.list_journal_entries(stock_code=stock_code),
            view._render_journal_entries, view._journal_read_failed,
        )
        return
    try:
        view._render_journal_entries(view.journal_service.list_journal_entries(stock_code=stock_code))
    except Exception as e:
        view._journal_read_failed(str(e))


def _set_journal_message(view, message: str) -> None:
    view.journal_list.clear()
    item = QListWidgetItem(message)
    item.setFlags(Qt.NoItemFlags)
    view.journal_list.addItem(item)


def _journal_read_failed(view, message: str) -> None:
    logger.error("Failed to load journal entries: %s", message)
    view._set_journal_message("覆盤日記讀取失敗；目前無法判定是否已有筆記。請重新整理或檢查診斷。")


def _render_journal_entries(view, entries) -> None:
    if not entries:
        view._set_journal_message("目前無相關的覆盤日記筆記。您可點擊下方「新增日記」開始記錄您的交易心法！")
        return
    view.journal_list.clear()
    for entry in entries:
        time_str = datetime.fromisoformat(entry.created_at).strftime("%Y-%m-%d %H:%M")
        display_text = f"【{entry.title}】 - {time_str}\n"
        if entry.stock_code:
            display_text += f"關聯股票：{entry.stock_code}\n"
        display_text += f"{entry.body}\n" + "-" * 40
        item = QListWidgetItem(display_text)
        item.setData(Qt.UserRole, entry.journal_id)
        view.journal_list.addItem(item)
