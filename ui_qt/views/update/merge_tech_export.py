"""UpdateView 合併日資料、券商分點合併、技術指標重算與 CSV 匯出流程。

由 ``ui_qt.views.update_view`` 拆出；保留 ProgressTaskWorker 與
QMessageBox 注入點以相容既有測試 monkeypatch 接縫。
"""

from __future__ import annotations

import inspect
from datetime import datetime
from typing import Any, Dict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from ui_qt.views.update.source_update_coordinator import (
    run_broker_branch_merge_and_sync,
    run_daily_merge_and_sync,
)
from ui_qt.views.update.update_formatters import get_update_type_name
from ui_qt.workers.task_worker import ProgressTaskWorker


def _get_update_type_name(view, update_type: str) -> str:
    """獲取更新類型名稱"""
    return get_update_type_name(update_type)


def _execute_merge(view, *, _qmessagebox_cls=QMessageBox):
    """執行數據合併（增量合併）"""
    if view._reject_busy_write("合併每日資料"):
        return
    # 確認對話框
    reply = _qmessagebox_cls.question(
        view,
        "確認合併",
        "確定要合併每日股票數據嗎？\n這將把 daily_price/ 目錄中的新 CSV 文件合併到 stock_data_whole.csv\n（只合併新數據，不會重新合併已有數據）",
        _qmessagebox_cls.Yes | _qmessagebox_cls.No,
        _qmessagebox_cls.No
    )

    if reply != _qmessagebox_cls.Yes:
        return

    view._do_merge(force_all=False)


def _execute_force_merge(view, *, _qmessagebox_cls=QMessageBox):
    """執行強制重新合併所有數據"""
    if view._reject_busy_write("強制合併每日資料"):
        return
    data_root = (
        getattr(getattr(view.update_service, "config", None), "data_root", None)
        or getattr(getattr(view, "config", None), "data_root", None)
        or "{DATA_ROOT}"
    )
    msg_box = _qmessagebox_cls(view)
    msg_box.setIcon(_qmessagebox_cls.Warning)
    msg_box.setWindowTitle("確認強制合併")
    msg_box.setText("強制重新合併會重建股價合併 CSV，並同步可用日檔。")
    msg_box.setInformativeText(
        "此操作會重新讀取日檔並逐鍵同步 SQLite，可能需要較長時間；不會重建索引。"
        f"\n\n不會修改或刪除 {data_root} 底下的 raw CSV 原始檔案。"
        "\n\n建議在執行前確認近期備份狀態；若只是測試取消流程，請按「取消」。"
    )
    cancel_button = msg_box.addButton("取消", _qmessagebox_cls.RejectRole)
    confirm_button = msg_box.addButton("確認強制合併", _qmessagebox_cls.DestructiveRole)
    msg_box.setDefaultButton(cancel_button)
    msg_box.exec()
    if msg_box.clickedButton() is not confirm_button:
        return

    view._do_merge(force_all=True)


def _do_merge(view, force_all: bool = False, *, _progresstaskworker_cls=ProgressTaskWorker):
    """執行合併操作（內部方法）"""
    if view._reject_busy_write("強制合併每日資料" if force_all else "合併每日資料"):
        return
    view._active_update_operation = "強制重新合併每日股價" if force_all else "合併每日股價"
    view._active_update_start_date = ""
    view._active_update_end_date = ""
    # 禁用按鈕
    if force_all:
        view.force_merge_btn.setEnabled(False)
        view.force_merge_btn.setText("強制合併中...")
    else:
        view.merge_btn.setEnabled(False)
        view.merge_btn.setText("合併中...")

    # 顯示進度條
    view._reset_progress()
    view.progress_bar.setVisible(True)
    view.progress_bar.setRange(0, 100)
    view.progress_bar.setValue(0)
    view.progress_label.setVisible(True)
    if force_all:
        view.progress_label.setText("正在強制重新合併所有每日股票數據...")
        view._render_manual_update_summary("running", message="正在強制重新合併每日股價…", progress=0)
    else:
        view.progress_label.setText("正在合併每日股票數據...")
        view._render_manual_update_summary("running", message="正在合併每日股價…", progress=0)

    # 清空日誌
    view.log_text.clear()
    if force_all:
        view._log("開始強制重新合併所有每日股票數據")
    else:
        view._log("開始合併每日股票數據（增量模式）")

    # 創建 Worker 任務
    def merge_task(progress_callback=None, cancel_callback=None):
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info(f"[UpdateView] 開始執行合併任務: force_all={force_all}")
            result = run_daily_merge_and_sync(
                view.update_service,
                force_all=force_all,
                progress_callback=progress_callback,
                cancellation_callback=cancel_callback,
            )
            logger.info(f"[UpdateView] 合併任務完成: success={result.get('success', False)}")
            return result
        except Exception as e:
            import traceback
            error_msg = f"合併任務執行時發生異常: {str(e)}\n{traceback.format_exc()}"
            logger.error(f"[UpdateView] {error_msg}")
            # ✅ 不要 raise，讓 Worker 的異常處理機制處理
            raise

    worker = view._start_worker(_progresstaskworker_cls(merge_task), operation_kind="write")
    if hasattr(worker, "progress"):
        worker.progress.connect(view._on_merge_progress)
    worker.finished.connect(view._on_merge_finished)
    worker.error.connect(view._on_merge_error)
    view._attach_worker_cleanup(worker)
    worker.start()


def _on_merge_progress(view, message: str, progress: int):
    """每日資料合併進度更新。"""

    displayed = view._set_progress(message, progress)
    view._render_manual_update_summary("running", message=message, progress=displayed)
    view._log(f"[每日合併 {displayed}%] {message}")


def _on_merge_finished(view, result: Dict[str, Any], *, _qmessagebox_cls=QMessageBox):
    """合併完成"""
    view._invalidate_detail_cache()
    if result.get("sqlite_sync") is not None:
        view._set_sqlite_sync_status(result.get("sqlite_sync"))
    # 恢復按鈕
    view.merge_btn.setEnabled(True)
    view.merge_btn.setText("合併每日股價")
    view.force_merge_btn.setEnabled(True)
    view.force_merge_btn.setText("強制重新合併所有每日股價")

    # 隱藏進度條
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    view._render_manual_update_summary(
        "success" if result.get("success", False) else "failed",
        result=result,
    )

    # 顯示結果
    if result.get('success', False):
        message = result.get('message', '合併完成')
        total_records = result.get('total_records', 0)
        merged_files = result.get('merged_files', 0)
        no_op = bool(result.get("no_op"))

        view._log(f"{'無需合併' if no_op else '合併完成'}：{message}")
        if no_op:
            view._log("本次沒有新資料，未建立新的整合檔備份。")
        if total_records > 0:
            view._log(f"總記錄數：{total_records:,}")
        if merged_files > 0:
            view._log(f"合併文件數：{merged_files}")

        _qmessagebox_cls.information(
            view,
            "資料已是最新" if no_op else "合併完成",
            (
                f"{message}\n總記錄數：{total_records:,}\n"
                "本次沒有新資料，未建立新的整合檔備份。"
                if no_op
                else f"{message}\n總記錄數：{total_records:,}"
            ),
        )

        # 自動刷新數據狀態
        view._check_data_status()
    else:
        message = result.get('message', '合併失敗')
        view._log(f"合併失敗：{message}", error=True)
        _qmessagebox_cls.warning(view, "合併失敗", message)


def _on_merge_error(view, error_msg: str, *, _qmessagebox_cls=QMessageBox):
    """合併出錯"""
    view._invalidate_detail_cache()
    import logging
    logger = logging.getLogger(__name__)

    # ✅ 記錄錯誤
    logger.error(f"[UpdateView] 合併數據時發生錯誤: {error_msg}")

    # 恢復按鈕
    view.merge_btn.setEnabled(True)
    view.merge_btn.setText("合併每日股價")
    view.force_merge_btn.setEnabled(True)
    view.force_merge_btn.setText("強制重新合併所有每日股價")

    # 隱藏進度條
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    view._render_manual_update_summary("error", message=error_msg)

    # 顯示錯誤
    view._log(f"錯誤：{error_msg}", error=True)

    # ✅ 顯示更友好的錯誤訊息
    error_display = error_msg
    if len(error_msg) > 500:
        error_display = error_msg[:500] + "\n\n（錯誤訊息過長，已截斷，請查看日誌獲取完整信息）"

    _qmessagebox_cls.critical(
        view,
        "合併失敗",
        f"數據合併失敗：\n\n{error_display}\n\n請查看日誌獲取詳細信息。"
    )


def _execute_merge_broker_branch(view, *, _qmessagebox_cls=QMessageBox, _progresstaskworker_cls=ProgressTaskWorker):
    """執行券商分點資料合併"""
    if view._reject_busy_write("合併券商分點資料"):
        return
    # 確認對話框
    reply = _qmessagebox_cls.question(
        view,
        "確認合併",
        "確定要合併券商分點資料嗎？\n這將把各分點的 daily/ 目錄中的新 CSV 文件合併到 meta/merged.csv\n（只合併新數據，不會重新合併已有數據）",
        _qmessagebox_cls.Yes | _qmessagebox_cls.No,
        _qmessagebox_cls.No
    )

    if reply != _qmessagebox_cls.Yes:
        return

    view._active_update_operation = "合併券商分點"
    view._active_update_start_date = ""
    view._active_update_end_date = ""

    # 禁用按鈕
    view.merge_broker_branch_btn.setEnabled(False)
    view.merge_broker_branch_btn.setText("合併中...")

    # 顯示進度條
    view._reset_progress()
    view.progress_bar.setVisible(True)
    view.progress_bar.setRange(0, 100)
    view.progress_bar.setValue(0)
    view.progress_label.setVisible(True)
    view.progress_label.setText("正在合併券商分點資料...")
    view._render_manual_update_summary("running", message="正在合併券商分點資料…", progress=0)

    # 清空日誌
    view.log_text.clear()
    view._log("開始合併券商分點資料（增量模式）")

    # 創建 Worker 任務
    def merge_task(progress_callback=None, cancel_callback=None):
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info(f"[UpdateView] 開始執行券商分點資料合併任務")
            result = run_broker_branch_merge_and_sync(
                view.update_service,
                progress_callback=progress_callback,
                cancellation_callback=cancel_callback,
            )
            logger.info(f"[UpdateView] 券商分點資料合併任務完成: success={result.get('success', False)}")
            return result
        except Exception as e:
            import traceback
            error_msg = f"券商分點資料合併任務執行時發生異常: {str(e)}\n{traceback.format_exc()}"
            logger.error(f"[UpdateView] {error_msg}")
            raise

    worker = view._start_worker(_progresstaskworker_cls(merge_task), operation_kind="write")
    if hasattr(worker, "progress"):
        worker.progress.connect(view._on_merge_broker_branch_progress)
    worker.finished.connect(view._on_merge_broker_branch_finished)
    worker.error.connect(view._on_merge_broker_branch_error)
    view._attach_worker_cleanup(worker)
    worker.start()


def _on_merge_broker_branch_progress(view, message: str, progress: int):
    """券商分點合併進度更新。"""

    displayed = view._set_progress(message, progress)
    view._render_manual_update_summary("running", message=message, progress=displayed)
    view._log(f"[券商分點合併 {displayed}%] {message}")


def _on_merge_broker_branch_finished(view, result: Dict[str, Any], *, _qmessagebox_cls=QMessageBox):
    """券商分點資料合併完成"""
    view._invalidate_detail_cache()
    if result.get("sqlite_sync") is not None:
        view._set_sqlite_sync_status(result.get("sqlite_sync"))
    # 恢復按鈕
    view.merge_broker_branch_btn.setEnabled(True)
    view.merge_broker_branch_btn.setText("合併券商分點")

    # 隱藏進度條
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    view._render_manual_update_summary(
        "success" if result.get("success", False) else "failed",
        result=result,
    )

        # 顯示結果
    if result.get('success', False):
        message = result.get('message', '合併完成')
        merged_branches = result.get('merged_branches', [])
        new_records = result.get('new_records', 0)
        total_records = result.get('total_records', 0)
        date_range = result.get('date_range', {})

        view._log(f"合併完成：{message}")
        if merged_branches:
            view._log(f"成功合併的分點：{len(merged_branches)} 個")
        if new_records > 0:
            view._log(f"新增記錄數：{new_records:,}")
        if total_records > 0:
            view._log(f"總記錄數：{total_records:,}")

        # 構建詳細訊息
        detail_message = f"{message}\n\n成功合併分點：{len(merged_branches)} 個\n新增記錄：{new_records:,}\n總記錄：{total_records:,}"
        if date_range.get('start_date') and date_range.get('end_date'):
            detail_message += f"\n\n日期範圍：{date_range['start_date']} 至 {date_range['end_date']}"
            detail_message += f"\n最新日期：{date_range['end_date']}"

        _qmessagebox_cls.information(
            view,
            "券商分點資料合併完成",
            detail_message
        )

        # 自動刷新數據狀態
        view._check_data_status()
    else:
        message = result.get('message', '合併失敗')
        view._log(f"合併失敗：{message}", error=True)
        _qmessagebox_cls.warning(view, "合併失敗", message)


def _on_merge_broker_branch_error(view, error_msg: str, *, _qmessagebox_cls=QMessageBox):
    """券商分點資料合併出錯"""
    view._invalidate_detail_cache()
    # 恢復按鈕
    view.merge_broker_branch_btn.setEnabled(True)
    view.merge_broker_branch_btn.setText("合併券商分點")

    # 隱藏進度條
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    view._render_manual_update_summary("error", message=error_msg)

    # 顯示錯誤
    view._log(f"錯誤：{error_msg}", error=True)

    # 顯示友好的錯誤訊息
    error_display = error_msg
    if len(error_msg) > 500:
        error_display = error_msg[:500] + "\n\n（錯誤訊息過長，已截斷，請查看日誌獲取完整信息）"

    _qmessagebox_cls.critical(
        view,
        "合併失敗",
        f"券商分點資料合併失敗：\n\n{error_display}\n\n請查看日誌獲取詳細信息。"
    )


def _set_log_expanded(view, expanded: bool) -> None:
    view.log_toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
    view.log_group.setVisible(expanded and not view.log_toggle.isHidden())


def _log(view, message: str, *, error: bool = False) -> None:
    """添加日誌"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    view.log_text.append(f"[{timestamp}] {message}")
    if error:
        view.log_toggle.setChecked(True)


def _execute_calculate_technical_indicators(view, *, _qmessagebox_cls=QMessageBox, _progresstaskworker_cls=ProgressTaskWorker):
    """執行技術指標計算"""
    if view._reject_busy_write("技術指標計算"):
        return
    # 獲取計算模式
    force_all = view.tech_force_all_radio.isChecked()

    # 獲取股票代號（如果指定）
    target_stock = view.tech_stock_input.text().strip()
    if not target_stock:
        target_stock = None

    # 確認對話框
    if force_all:
        reply = _qmessagebox_cls.question(
            view,
            "確認計算",
            "確定要強制全量更新技術指標嗎？\n\n"
            "這將重新計算所有股票的技術指標，可能需要較長時間。\n\n"
            "建議：只有在需要完全重建指標時才使用此功能。",
            _qmessagebox_cls.Yes | _qmessagebox_cls.No,
            _qmessagebox_cls.No
        )
    else:
        reply = _qmessagebox_cls.question(
            view,
            "確認計算",
            f"確定要計算技術指標嗎？\n\n"
            f"模式：增量更新（只計算新數據）\n"
            f"{'股票：' + target_stock if target_stock else '股票：全部'}",
            _qmessagebox_cls.Yes | _qmessagebox_cls.No,
            _qmessagebox_cls.Yes
        )

    if reply != _qmessagebox_cls.Yes:
        return

    view._active_update_operation = "計算技術指標"
    view._active_update_start_date = ""
    view._active_update_end_date = ""

    # 禁用按鈕
    view.calculate_tech_btn.setEnabled(False)
    view.calculate_tech_btn.setText("計算中...")

    # 顯示進度條
    view._reset_progress()
    view.progress_bar.setVisible(True)
    view.progress_bar.setRange(0, 100)
    view.progress_bar.setValue(0)
    view.progress_label.setVisible(True)
    view.progress_label.setText("準備開始計算技術指標...")

    # 清空日誌
    view.log_text.clear()
    mode_text = "強制全量更新" if force_all else "增量更新"
    stock_text = f"股票：{target_stock}" if target_stock else "股票：全部"
    view._render_manual_update_summary(
        "running",
        message=f"正在計算技術指標（{mode_text}，{stock_text}）…",
        progress=0,
    )
    view._log(f"開始計算技術指標（{mode_text}，{stock_text}）")

    # 創建 Worker 任務（使用 ProgressTaskWorker 支持進度回調）
    def calculate_task(progress_callback=None, cancel_callback=None):
        """技術指標計算任務（支持進度回調）"""
        import logging
        logger = logging.getLogger(__name__)
        try:
            logger.info(f"[UpdateView] 開始執行技術指標計算任務: target_stock={target_stock}, force_all={force_all}")
            indicator_kwargs: dict[str, Any] = {
                "target_stock": target_stock,
                "force_all": force_all,
                "start_date": None,
                "progress_callback": progress_callback,
            }
            if cancel_callback is not None:
                try:
                    parameters = inspect.signature(
                        view.update_service.calculate_technical_indicators
                    ).parameters.values()
                except (TypeError, ValueError):
                    parameters = ()
                if any(
                    parameter.name in {"cancel_callback", "cancellation_callback"}
                    or parameter.kind is inspect.Parameter.VAR_KEYWORD
                    for parameter in parameters
                ):
                    indicator_kwargs["cancel_callback"] = cancel_callback
            result = view.update_service.calculate_technical_indicators(
                **indicator_kwargs
            )
            logger.info(f"[UpdateView] 技術指標計算任務完成: success={result.get('success', False)}")
            return result
        except Exception as e:
            import traceback
            error_msg = f"技術指標計算任務執行時發生異常: {str(e)}\n{traceback.format_exc()}"
            logger.error(f"[UpdateView] {error_msg}")
            raise

    worker = view._start_worker(
        _progresstaskworker_cls(calculate_task),
        operation_kind="write",
    )
    worker.progress.connect(view._on_tech_progress)
    worker.finished.connect(view._on_tech_calculate_finished)
    worker.error.connect(view._on_tech_calculate_error)
    view._attach_worker_cleanup(worker)
    worker.start()


def _on_tech_progress(view, message: str, progress: int):
    """技術指標計算進度更新"""
    displayed = view._set_progress(message, progress)
    view._render_manual_update_summary("running", message=message, progress=displayed)
    view._log(f"[進度 {displayed}%] {message}")


def _on_tech_calculate_finished(view, result: Dict[str, Any], *, _qmessagebox_cls=QMessageBox):
    """技術指標計算完成"""
    view._invalidate_detail_cache()
    # 恢復按鈕
    view.calculate_tech_btn.setEnabled(True)
    view.calculate_tech_btn.setText("計算技術指標")

    # 隱藏進度條
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    view._render_manual_update_summary(
        "success" if result.get("success", False) else "failed",
        result=result,
    )

    # 顯示結果
    if result.get('success', False):
        message = result.get('message', '計算完成')
        total_stocks = result.get('total_stocks', 0)
        success_count = result.get('success_count', 0)
        fail_count = result.get('fail_count', 0)
        insufficient_count = result.get('insufficient_data_count', 0)
        updated_stocks = result.get('updated_stocks', [])
        failed_stocks = result.get('failed_stocks', [])

        view._log(f"計算完成：{message}")
        if updated_stocks:
            view._log(f"成功更新的股票：{len(updated_stocks)} 檔")
            if len(updated_stocks) <= 10:
                view._log(f"股票列表：{', '.join(updated_stocks)}")
        if failed_stocks:
            view._log(f"失敗的股票：{len(failed_stocks)} 檔")
            if len(failed_stocks) <= 10:
                view._log(f"股票列表：{', '.join(failed_stocks)}")

        # 顯示詳細結果對話框
        detail_message = (
            f"技術指標計算完成\n\n"
            f"總處理股票數：{total_stocks}\n"
            f"成功處理數：{success_count}\n"
            f"失敗數：{fail_count}\n"
            f"數據不足股票數：{insufficient_count}\n"
            f"處理數據日期範圍：{result.get('start_date', '未知')} 至 {result.get('end_date', '未知')}"
        )

        _qmessagebox_cls.information(view, "計算完成", detail_message)
        view._check_source_detail("technical", force=True)
        view._check_data_status()
    else:
        message = result.get('message', '計算失敗')
        view._log(f"計算失敗：{message}", error=True)
        _qmessagebox_cls.warning(view, "計算失敗", message)
        view._check_source_detail("technical", force=True)


def _on_tech_calculate_error(view, error_msg: str, *, _qmessagebox_cls=QMessageBox):
    """技術指標計算出錯"""
    view._invalidate_detail_cache()
    # 恢復按鈕
    view.calculate_tech_btn.setEnabled(True)
    view.calculate_tech_btn.setText("計算技術指標")

    # 隱藏進度條
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    view._render_manual_update_summary("error", message=error_msg)

    # 顯示錯誤
    view._log(f"錯誤：{error_msg}", error=True)

    # 顯示友好的錯誤訊息
    error_display = error_msg
    if len(error_msg) > 500:
        error_display = error_msg[:500] + "\n\n（錯誤訊息過長，已截斷，請查看日誌獲取完整信息）"

    _qmessagebox_cls.critical(
        view,
        "計算失敗",
        f"技術指標計算失敗：\n\n{error_display}\n\n請查看日誌獲取詳細信息。"
    )


def _execute_export_csv(view, source: str, *, _qmessagebox_cls=QMessageBox, _progresstaskworker_cls=ProgressTaskWorker):
    """執行 CSV 匯出邏輯（支援範圍選擇與非同步處理）"""
    if view._reject_busy_write("CSV 匯出"):
        return
    table_mapping = {
        "daily": "daily_prices",
        "market": "market_indices",
        "industry": "industry_indices",
        "broker_branch": "broker_flows",
        "technical": "technical_indicators",
    }

    table_name = table_mapping.get(source)
    if not table_name:
        _qmessagebox_cls.warning(view, "警告", f"未知的匯出來源：{source}")
        return

    # 1. 取得 UI 設定日期範圍並彈出選擇對話框
    start_date, end_date = view._get_selected_date_range()

    msg_box = _qmessagebox_cls(view)
    msg_box.setWindowTitle("匯出 CSV 範圍選擇")
    msg_box.setText("請選擇要匯出的資料日期範圍：")
    msg_box.setInformativeText(
        f"目前的 UI 設定範圍：{start_date} 至 {end_date}\n\n"
        f"點選「最近範圍」將只匯出此區間資料。\n"
        f"點選「全部歷史」將匯出該資料表內的所有歷史資料。"
    )

    btn_range = msg_box.addButton("最近範圍", _qmessagebox_cls.ButtonRole.YesRole)
    btn_all = msg_box.addButton("全部歷史", _qmessagebox_cls.ButtonRole.NoRole)
    btn_cancel = msg_box.addButton("取消", _qmessagebox_cls.ButtonRole.RejectRole)

    msg_box.exec()

    if msg_box.clickedButton() == btn_cancel:
        return
    elif msg_box.clickedButton() == btn_range:
        s_date, e_date = start_date, end_date
    else:
        s_date, e_date = None, None

    # 2. 選擇檔案儲存路徑
    import os
    from pathlib import Path

    export_date = datetime.now().strftime("%Y%m%d")
    default_filename = f"{table_name}_export_{export_date}.csv"

    # 預設儲存於 config 的 data_root 或是 專案根目錄/exports
    default_dir = getattr(view.update_service.config, "data_root", Path.cwd())
    default_path = Path(default_dir) / default_filename

    from PySide6.QtWidgets import QFileDialog
    file_path_str, _ = QFileDialog.getSaveFileName(
        view,
        "選擇儲存的 CSV 檔案",
        str(default_path),
        "CSV 檔案 (*.csv)"
    )

    if not file_path_str:
        return

    target_path = Path(file_path_str)

    # 3. 啟動背景 Worker 執行匯出
    view._reset_progress()
    view.progress_bar.setVisible(True)
    view.progress_bar.setRange(0, 100)
    view.progress_bar.setValue(0)
    view.progress_label.setVisible(True)
    view.progress_label.setText(f"正在匯出 {table_name} 資料至 CSV...")
    view._log(f"開始匯出 {table_name} 資料至 {target_path}")

    def export_task(progress_callback=None, cancel_callback=None):
        kwargs: dict[str, Any] = {
            "table_name": table_name,
            "target_path": target_path,
            "start_date": s_date,
            "end_date": e_date,
        }
        if cancel_callback is not None:
            try:
                parameters = inspect.signature(view.update_service.export_table_to_csv).parameters.values()
            except (TypeError, ValueError):
                parameters = ()
            if any(
                parameter.name in {"cancel_callback", "cancellation_callback"}
                or parameter.kind is inspect.Parameter.VAR_KEYWORD
                for parameter in parameters
            ):
                kwargs["cancel_callback"] = cancel_callback
        if progress_callback is not None:
            try:
                parameters = inspect.signature(view.update_service.export_table_to_csv).parameters.values()
            except (TypeError, ValueError):
                parameters = ()
            if any(
                parameter.name == "progress_callback"
                or parameter.kind is inspect.Parameter.VAR_KEYWORD
                for parameter in parameters
            ):
                kwargs["progress_callback"] = progress_callback
        return view.update_service.export_table_to_csv(**kwargs)

    worker = view._start_worker(_progresstaskworker_cls(export_task), operation_kind="write")
    if hasattr(worker, "progress"):
        worker.progress.connect(view._on_export_progress)

    def on_export_finished(result: Dict[str, Any]):
        view.progress_bar.setVisible(False)
        view.progress_label.setVisible(False)
        if result.get("success", False):
            msg = result.get("message", "匯出成功")
            view._log(f"匯出成功：{msg}")
            _qmessagebox_cls.information(view, "匯出完成", msg)
        else:
            msg = result.get("message", "匯出失敗")
            view._log(f"匯出失敗：{msg}", error=True)
            _qmessagebox_cls.warning(view, "匯出失敗", msg)

    def on_export_error(error_msg: str):
        view.progress_bar.setVisible(False)
        view.progress_label.setVisible(False)
        view._log(f"匯出出錯：{error_msg}", error=True)
        _qmessagebox_cls.critical(view, "匯出失敗", f"匯出過程發生錯誤：\n{error_msg}")

    worker.finished.connect(on_export_finished)
    worker.error.connect(on_export_error)
    view._attach_worker_cleanup(worker)
    worker.start()


def _on_export_progress(view, message: str, progress: int):
    """CSV 匯出進度更新。"""

    displayed = view._set_progress(message, progress)
    view._log(f"[CSV 匯出 {displayed}%] {message}")
