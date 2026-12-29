"""UpdateView Phase 3C 候選與月營收補抓／回補背景流程。

由 ``ui_qt.views.update_view`` 拆出；保留 TaskWorker／ProgressTaskWorker
與 QMessageBox 注入點以相容既有測試 monkeypatch 接縫。
"""

from __future__ import annotations

from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Dict, List

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDateEdit, QFileDialog, QMessageBox

from app_module.paper_portfolio_time import taiwan_market_today
from data_module.monthly_revenue_snapshot_selection import (
    expected_latest_monthly_revenue_period,
    select_latest_monthly_revenue_snapshot,
)
from ui_qt.workers.task_worker import ProgressTaskWorker, TaskWorker


def _default_monthly_revenue_snapshot_path(view) -> Path | None:
    config = getattr(view.update_service, "config", None)
    if config is None:
        return None
    snapshot_dir = getattr(config, "output_root", Path("")) / "monthly_revenue_mops_snapshots"
    selected = select_latest_monthly_revenue_snapshot(snapshot_dir)
    return selected


def _refresh_monthly_revenue_candidate_hint(view) -> None:
    """明示目前選到的 CSV；沒有候選時指向系統自動輸出位置。"""

    label = getattr(view, "monthly_revenue_candidate_hint_label", None)
    if label is None:
        return
    snapshot_text = view.monthly_revenue_snapshot_input.text().strip()
    snapshot_path = Path(snapshot_text) if snapshot_text else None
    if (
        snapshot_path is not None
        and snapshot_path.is_file()
        and snapshot_path.suffix.casefold() == ".csv"
    ):
        state = f"目前候選：{snapshot_path.name}。"
    else:
        config = getattr(view.update_service, "config", None)
        output_root = getattr(config, "output_root", Path(""))
        output_dir = Path(output_root) / "monthly_revenue_mops_snapshots"
        state = (
            "目前沒有可用候選快照；請先按「抓取最新候選快照」。"
            f"系統會自動保存到：{output_dir}（檔名由系統建立）。"
        )
    base_hint = getattr(view, "_monthly_revenue_expected_period_hint", "")
    label.setText(f"{base_hint}\n{state}" if base_hint else state)


def _default_monthly_revenue_availability_path(view) -> Path:
    config = getattr(view.update_service, "config", None)
    if config is None:
        return Path("")
    return getattr(config, "monthly_revenue_availability_file", Path(""))


def _choose_monthly_revenue_snapshot(view) -> None:
    current = view.monthly_revenue_snapshot_input.text().strip()
    selected, _ = QFileDialog.getOpenFileName(
        view, "選擇月營收候選 CSV",
        str(Path(current).parent) if current else "", "CSV 檔案 (*.csv)"
    )
    if selected:
        view.monthly_revenue_snapshot_input.setText(selected)


def _choose_monthly_revenue_availability(view) -> None:
    current = view.monthly_revenue_availability_input.text().strip()
    selected, _ = QFileDialog.getOpenFileName(
        view, "選擇正式歷史可得日對照 CSV",
        str(Path(current).parent) if current else "", "CSV 檔案 (*.csv)"
    )
    if selected:
        view.monthly_revenue_availability_input.setText(selected)


def _monthly_revenue_input_signature(view) -> tuple[str, ...]:
    """將最近一次預覽綁定到輸入路徑、內容雜湊及版本標籤。"""
    signature: list[str] = []
    for raw_path in (
        view.monthly_revenue_snapshot_input.text().strip(),
        view.monthly_revenue_availability_input.text().strip(),
    ):
        path = Path(raw_path)
        try:
            hasher = sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    hasher.update(chunk)
            digest = hasher.hexdigest()
        except OSError:
            digest = "unreadable-or-missing"
        signature.extend((str(path.resolve(strict=False)), digest))
    signature.append(view.monthly_revenue_source_version_input.text().strip())
    return tuple(signature)


def _invalidate_monthly_revenue_preview(view) -> None:
    view._monthly_revenue_preview_signature = None
    button = getattr(view, "monthly_revenue_apply_btn", None)
    if button is not None:
        button.setEnabled(False)


def _set_monthly_revenue_buttons_enabled(view, enabled: bool):
    for attr in (
        "monthly_revenue_fetch_btn",
        "monthly_revenue_dry_run_btn",
        "monthly_revenue_apply_btn",
        "monthly_revenue_current_btn",
    ):
        button = getattr(view, attr, None)
        if button:
            if attr == "monthly_revenue_apply_btn":
                preview_ready = getattr(
                    view, "_monthly_revenue_preview_signature", None
                ) == view._monthly_revenue_input_signature()
                button.setEnabled(enabled and preview_ready)
            else:
                button.setEnabled(enabled)


def _default_taiwan_market_qdate(view, date_edit: QDateEdit) -> QDate:
    """用頁面啟動時的台灣日期設定欄位；日期未知時不借用主機日期。"""

    market_date = view._market_date_at_start
    if market_date is None:
        date_edit.setEnabled(False)
        date_edit.setToolTip(
            "無法取得台灣市場日期，日期欄位已停用；確認時間服務後請重新開啟此頁。"
        )
        return QDate()
    return QDate(market_date.year, market_date.month, market_date.day)


def _reject_if_startup_market_date_unknown(view, *, _qmessagebox_cls=QMessageBox) -> bool:
    if view._market_date_at_start is not None:
        return False
    _qmessagebox_cls.warning(
        view,
        "台灣市場日期不可用",
        "頁面啟動時無法取得台灣市場日期，未啟動資料更新。"
        "請確認時間服務後重新開啟此頁。",
    )
    return True


def _safe_update_end_date(*, _taiwan_market_today_cls=taiwan_market_today, _date_cls=date) -> date:
    """回傳台灣市場日期；未知時拒絕推算查詢區間。"""
    try:
        return _taiwan_market_today_cls()
    except Exception as exc:
        raise RuntimeError("無法取得台灣市場日期，未推算或啟動資料更新。") from exc


def _latest_expected_monthly_revenue_period(
    cls, *, current: date | None = None, _date_cls=date) -> str:
    """依月初／月中公告節奏提示本次應抓的月營收期別。"""

    current = current if current is not None else cls._safe_update_end_date()
    return expected_latest_monthly_revenue_period(current)


def _candidate_update_window(view, source: str) -> tuple[str, str]:
    """取得候選來源的增量窗口；沒有 checkpoint 時只抓近 30 日。"""

    end_date = view._safe_update_end_date()
    if source == "tdcc_shareholding":
        return end_date.isoformat(), end_date.isoformat()

    start_date = end_date - timedelta(days=30)
    try:
        source_status = view.update_service.check_decision_data_status().get(source, {})
        # 增量依隔離候選資料的日期計算；正式資料可能領先或落後，
        # 不得把正式日期當成候選已完成的 checkpoint。
        latest = view._parse_status_date(source_status.get("candidate_latest_date"))
        if latest is not None:
            start_date = latest.date() + timedelta(days=1)
    except Exception:
        # 狀態查詢失敗時仍以 bounded 近 30 日窗口執行，真正的 runner
        # 會保留失敗摘要；不猜測更久的歷史範圍。
        pass
    if start_date > end_date:
        start_date = end_date
    return start_date.isoformat(), end_date.isoformat()


def _execute_phase3c_candidate_update(view, source: str, *, _qmessagebox_cls=QMessageBox, _progresstaskworker_cls=ProgressTaskWorker) -> None:
    """確認後更新單一 Phase 3C 候選來源，不觸碰正式 SQLite。"""

    if view._reject_busy_write("Phase 3C 候選資料"):
        return
    update_method = getattr(
        view.update_service, "update_phase3c_candidate_range", None
    )
    if not callable(update_method):
        _qmessagebox_cls.warning(
            view,
            "候選更新不可用",
            "目前 UpdateService 沒有提供受控 Phase 3C 候選更新方法；未執行任何寫入。",
        )
        return

    source_token = {
        "institutional_flow": "institutional",
        "credit_transaction": "credit",
        "tdcc_shareholding": "tdcc",
    }.get(source)
    if source_token is None:
        return
    source_label = {
        "institutional_flow": "三大法人",
        "credit_transaction": "信用交易",
        "tdcc_shareholding": "集保股權",
    }[source]
    try:
        start_date, end_date = view._candidate_update_window(source)
    except RuntimeError as exc:
        message = f"{exc}未啟動{source_label}候選更新。"
        view._log(message)
        _qmessagebox_cls.warning(view, "台灣市場日期不可用", message)
        return
    try:
        decision_status = view.update_service.check_decision_data_status()
    except Exception as exc:
        # 確認視窗仍應能說明「未取得狀態」，不能因候選 DB 暫時不可讀
        # 讓按鈕 callback 把整個 Qt event loop 弄成未處理例外。
        view._log(f"{source_label}候選狀態讀取失敗，仍保留安全確認邊界：{exc}")
        decision_status = {}
    current_status = (
        decision_status.get(source, {})
        if isinstance(decision_status, dict)
        else {}
    )
    candidate_path = str(current_status.get("candidate_db_path") or "未設定")
    if candidate_path in {
        "未設定",
        "未設定 PHASE3C_CANDIDATE_DB_PATH",
    }:
        _qmessagebox_cls.warning(
            view,
            "候選更新不可用",
            "尚未設定 PHASE3C_CANDIDATE_DB_PATH；為避免猜測或寫入正式資料，"
            "本次未執行任何候選更新。",
        )
        return
    reply = _qmessagebox_cls.question(
        view,
        f"確認更新{source_label}候選",
        f"將抓取 {start_date} ~ {end_date} 的官方資料並寫入隔離 Candidate DB：\n"
        f"{candidate_path}\n\n"
        "此操作不會寫入正式 twstock.db，也不會接入評分、推薦或交易邏輯。",
        _qmessagebox_cls.Yes | _qmessagebox_cls.No,
        _qmessagebox_cls.No,
    )
    if reply != _qmessagebox_cls.Yes:
        return

    button = getattr(view, f"{source}_update_btn", None)
    if button is not None:
        button.setEnabled(False)
        button.setText("更新中...")
    view._active_update_operation = f"{source_label}候選更新"
    view._active_update_start_date = start_date
    view._active_update_end_date = end_date
    view._reset_progress()
    view.progress_bar.setVisible(True)
    view.progress_bar.setRange(0, 100)
    view.progress_bar.setValue(0)
    view.progress_label.setVisible(True)
    view.progress_label.setText(f"正在更新{source_label}候選資料...")
    view._render_manual_update_summary(
        "running",
        message=f"正在更新{source_label}候選資料…",
        progress=0,
    )
    view.log_text.clear()
    view._log(
        f"開始{source_label}候選更新：{start_date} ~ {end_date}；"
        "只寫入隔離 Candidate DB"
    )

    def task(progress_callback=None, cancel_callback=None):
        return update_method(
            start_date=start_date,
            end_date=end_date,
            sources=(source_token,),
            include_latest_tdcc_snapshot=source_token == "tdcc",
            allow_online_calendar_probe=True,
            progress_callback=progress_callback,
            cancel_callback=cancel_callback,
        )

    worker = view._start_worker(
        _progresstaskworker_cls(task),
        operation_kind="write",
    )
    worker.progress.connect(view._on_phase3c_candidate_progress)
    worker.finished.connect(
        lambda result, current_source=source: view._on_phase3c_candidate_finished(
            current_source, result
        )
    )
    worker.error.connect(
        lambda error_msg, current_source=source: view._on_phase3c_candidate_error(
            current_source, error_msg
        )
    )
    view._attach_worker_cleanup(worker)
    worker.start()


def _on_phase3c_candidate_progress(view, message: str, percentage: int) -> None:
    displayed = view._set_progress(message, percentage)
    view.progress_label.setText(message)
    view._render_manual_update_summary(
        "running",
        message=message,
        progress=displayed,
    )
    if displayed % 10 == 0 or displayed == 100:
        view._log(f"[候選更新 {displayed}%] {message}")


def _on_phase3c_candidate_finished(
    view,
    source: str,
    result: Dict[str, Any], *, _qmessagebox_cls=QMessageBox) -> None:
    view._invalidate_detail_cache()
    button = getattr(view, f"{source}_update_btn", None)
    if button is not None:
        button.setEnabled(True)
        button.setText(
            "抓取最新週候選" if source == "tdcc_shareholding" else "更新至最新候選"
        )
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    message = str(result.get("message") or "候選更新完成")
    cancelled = result.get("cancelled") is True
    view._render_manual_update_summary(
        "cancelled" if cancelled else "success" if result.get("success") is True else "failed",
        result=result,
    )
    view._log(message)
    # 後續日期取消或失敗時，先前完整交易仍可能已提交；重讀以呈現部分結果。
    view._check_source_detail(source, force=True)
    if result.get("success") is True:
        _qmessagebox_cls.information(view, "候選資料更新完成", message)
    elif cancelled:
        _qmessagebox_cls.warning(view, "候選更新已安全取消", message)
    else:
        _qmessagebox_cls.warning(view, "候選資料更新未完成", message)


def _on_phase3c_candidate_error(view, source: str, error_msg: str, *, _qmessagebox_cls=QMessageBox) -> None:
    view._invalidate_detail_cache()
    button = getattr(view, f"{source}_update_btn", None)
    if button is not None:
        button.setEnabled(True)
        button.setText(
            "抓取最新週候選" if source == "tdcc_shareholding" else "更新至最新候選"
        )
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    view._render_manual_update_summary("error", message=error_msg)
    view._log(f"候選資料更新失敗：{error_msg}", error=True)
    _qmessagebox_cls.critical(view, "候選資料更新失敗", error_msg)


def _execute_monthly_revenue_candidate_fetch(view, *, _qmessagebox_cls=QMessageBox, _progresstaskworker_cls=ProgressTaskWorker) -> None:
    """抓取通常應可用月份的 MOPS snapshot 候選。"""

    if view._reject_busy_write("月營收候選快照"):
        return
    fetch_method = getattr(
        view.update_service,
        "fetch_mops_monthly_revenue_snapshot_candidate",
        None,
    )
    if not callable(fetch_method):
        _qmessagebox_cls.warning(
            view,
            "月營收候選抓取不可用",
            "目前 UpdateService 沒有提供受控 MOPS 候選抓取方法；未執行任何寫入。",
        )
        return

    try:
        fetch_market_date = view._safe_update_end_date()
        target_period = view._latest_expected_monthly_revenue_period(
            current=fetch_market_date
        )
    except RuntimeError as exc:
        _qmessagebox_cls.warning(
            view,
            "台灣市場日期不可用",
            f"{exc}月營收候選抓取未啟動。",
        )
        return
    fetch_date = fetch_market_date.isoformat()
    output_dir = Path(view.update_service.config.output_root) / "monthly_revenue_mops_snapshots"
    reply = _qmessagebox_cls.question(
        view,
        "確認抓取月營收候選",
        f"將向 MOPS 官方端點抓取 {target_period} 月營收（抓取日 {fetch_date}），"
        f"並把候選檔寫入：\n{output_dir}\n\n"
        "這只建立候選 snapshot／raw HTML，不會寫入正式 SQLite 或 availability mapping。",
        _qmessagebox_cls.Yes | _qmessagebox_cls.No,
        _qmessagebox_cls.No,
    )
    if reply != _qmessagebox_cls.Yes:
        return

    view._set_monthly_revenue_buttons_enabled(False)
    view._active_update_operation = "月營收候選快照抓取"
    view._active_update_start_date = target_period
    view._active_update_end_date = target_period
    view._reset_progress()
    view.progress_bar.setVisible(True)
    view.progress_bar.setRange(0, 100)
    view.progress_bar.setValue(0)
    view.progress_label.setVisible(True)
    view.progress_label.setText(f"正在抓取 {target_period} 月營收候選...")
    view._render_manual_update_summary(
        "running",
        message=f"正在抓取 {target_period} 月營收候選…",
        progress=0,
    )
    view.log_text.clear()
    view._log(
        f"開始抓取 MOPS 月營收候選：{target_period}；"
        "只寫入候選 snapshot／raw HTML"
    )

    def task(progress_callback=None, cancel_callback=None):
        return fetch_method(
            start_period=target_period,
            end_period=target_period,
            markets=("twse", "tpex"),
            fetch_date=fetch_date,
            sleep_seconds=0.5,
            progress_callback=progress_callback,
            cancel_callback=cancel_callback,
        )

    worker = view._start_worker(
        _progresstaskworker_cls(task),
        operation_kind="write",
    )
    worker.progress.connect(view._on_monthly_revenue_candidate_progress)
    worker.finished.connect(view._on_monthly_revenue_candidate_finished)
    worker.error.connect(view._on_monthly_revenue_candidate_error)
    view._attach_worker_cleanup(worker)
    worker.start()


def _on_monthly_revenue_candidate_progress(
    view,
    message: str,
    percentage: int,
) -> None:
    displayed = view._set_progress(message, percentage)
    view.progress_label.setText(message)
    view._render_manual_update_summary(
        "running",
        message=message,
        progress=displayed,
    )
    if displayed % 10 == 0 or displayed == 100:
        view._log(f"[月營收候選 {displayed}%] {message}")


def _on_monthly_revenue_candidate_finished(view, result: Dict[str, Any], *, _qmessagebox_cls=QMessageBox) -> None:
    view._invalidate_detail_cache()
    view._set_monthly_revenue_buttons_enabled(True)
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    message = str(result.get("message") or "月營收候選抓取完成")
    cancelled = result.get("cancelled") is True
    view._render_manual_update_summary(
        "cancelled" if cancelled else "success" if result.get("success") is True else "failed",
        result=result,
    )
    output_csv = str(result.get("output_csv") or "").strip()
    if output_csv:
        view.monthly_revenue_snapshot_input.setText(output_csv)
    for diagnostic in result.get("diagnostics") or []:
        if isinstance(diagnostic, dict):
            view._log(
                f"{diagnostic.get('code', 'candidate.diagnostic')}: "
                f"{diagnostic.get('message', '')}"
            )
    view._log(message)
    if result.get("success") is True:
        _qmessagebox_cls.information(view, "月營收候選抓取完成", message)
        view._check_source_detail("monthly_revenue", force=True)
    elif cancelled:
        _qmessagebox_cls.warning(view, "月營收候選已安全取消", message)
    else:
        _qmessagebox_cls.warning(view, "月營收候選抓取未完成", message)


def _on_monthly_revenue_candidate_error(view, error_msg: str, *, _qmessagebox_cls=QMessageBox) -> None:
    view._invalidate_detail_cache()
    view._set_monthly_revenue_buttons_enabled(True)
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    view._render_manual_update_summary("error", message=error_msg)
    view._log(f"月營收候選抓取失敗：{error_msg}", error=True)
    _qmessagebox_cls.critical(view, "月營收候選抓取失敗", error_msg)


def _execute_monthly_revenue_backfill(view, apply: bool = False, *, current_only: bool = False, _qmessagebox_cls=QMessageBox, _taskworker_cls=TaskWorker):
    """Run MOPS monthly revenue dry-run or controlled SQLite apply."""
    if view._reject_busy_write("月營收處理"):
        return
    input_signature = view._monthly_revenue_input_signature()
    if apply and not current_only and input_signature != getattr(
        view, "_monthly_revenue_preview_signature", None
    ):
        _qmessagebox_cls.warning(
            view,
            "請先檢查候選",
            "正式歷史回填前，請先檢查目前選取的候選檔與可得日對照；"
            "檢查通過後若更換檔案，需重新檢查。",
        )
        return
    if apply:
        reply = _qmessagebox_cls.question(
            view,
            "確認更新現況研究資料" if current_only else "確認寫入月營收",
            ("重驗官方原件及金額單位、備份SQLite後，追加現況研究觀測。\n\n"
             "以現在的觀測時間提供現況研究，不回填歷史公告時間或正式PIT資格。")
            if current_only else
            "確定要正式寫入 fundamental_monthly_revenues 嗎？\n\n"
            "系統會先建立 SQLite 備份，再用 MOPS snapshot 與正式 availability mapping 回填月營收。",
            _qmessagebox_cls.Yes | _qmessagebox_cls.No,
            _qmessagebox_cls.No,
        )
        if reply != _qmessagebox_cls.Yes:
            return

    snapshot_text = view.monthly_revenue_snapshot_input.text().strip()
    if not snapshot_text:
        selected_snapshot = view._default_monthly_revenue_snapshot_path()
        if selected_snapshot is None:
            _qmessagebox_cls.warning(
                view,
                "尚無月營收候選快照",
                "請先按「抓取最新候選快照」。完成後系統會自動帶入候選 CSV，"
                "不需要自行命名或指定輸出檔。",
            )
            return
        snapshot_text = str(selected_snapshot)
        view.monthly_revenue_snapshot_input.setText(snapshot_text)
    snapshot_path = Path(snapshot_text)
    if not snapshot_path.is_file() or snapshot_path.suffix.casefold() != ".csv":
        _qmessagebox_cls.warning(
            view,
            "月營收候選快照無效",
            "請選擇既有候選 CSV，或先抓取最新候選快照；資料夾不能當作候選檔。",
        )
        return
    availability_text = view.monthly_revenue_availability_input.text().strip()
    source_version = view.monthly_revenue_source_version_input.text().strip()

    view._set_monthly_revenue_buttons_enabled(False)
    view._reset_progress()
    view.progress_bar.setVisible(True)
    view.progress_bar.setRange(0, 0)
    view.progress_label.setVisible(True)
    view.progress_label.setText("正在處理 MOPS 月營收...")
    view.log_text.clear()
    mode_text = "現況研究更新" if current_only else "正式寫入" if apply else "dry-run"
    view._log(f"開始 MOPS 月營收 {mode_text}")
    view._log(f"MOPS snapshot: {snapshot_text}")
    view._log(f"Availability mapping: {availability_text}")

    def task(cancel_callback=None):
        if cancel_callback is not None and cancel_callback():
            return {"success": False, "cancelled": True, "message": "月營收處理已在開始前取消"}
        kwargs = {
            "snapshot_file": Path(snapshot_text) if snapshot_text else None,
            "availability_file": Path(availability_text) if availability_text else None,
            "source_version": source_version or None,
            "cancel_callback": cancel_callback,
        }
        if current_only:
            result = view.update_service.materialize_current_monthly_revenue(
                snapshot_file=kwargs['snapshot_file'], apply=apply, cancel_callback=cancel_callback,
            )
        elif apply:
            result = view.update_service.apply_mops_monthly_revenue_backfill(**kwargs)
        else:
            result = view.update_service.dry_run_mops_monthly_revenue_backfill(**kwargs)
        # SQLite 回填是完整交易；交易期間按取消只在提交後回報，不切斷寫入。
        if isinstance(result, dict):
            result.setdefault("cancelled", False)
            if cancel_callback is not None and cancel_callback():
                result["cancel_requested_after_commit"] = True
        return result

    worker = view._start_worker(_taskworker_cls(task), operation_kind="write")
    worker.finished.connect(
        lambda result, apply_mode=apply, only=current_only, signature=input_signature:
        view._on_monthly_revenue_finished(
            result, apply_mode, current_only=only, input_signature=signature
        )
    )
    worker.error.connect(view._on_monthly_revenue_error)
    view._attach_worker_cleanup(worker)
    worker.start()


def _on_monthly_revenue_finished(
    view,
    result: Dict[str, Any],
    apply: bool,
    *,
    current_only: bool = False,
    input_signature: tuple[str, ...] | None = None, _qmessagebox_cls=QMessageBox):
    view._invalidate_detail_cache()
    view._set_monthly_revenue_buttons_enabled(True)
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)

    message = result.get("message", "月營收處理完成")
    diagnostic_blocks = view._monthly_revenue_diagnostic_display(result)
    for block in diagnostic_blocks:
        view._log(block.replace("\n", " | "))
    if diagnostic_blocks:
        message = f"{message}\n\n" + "\n\n".join(diagnostic_blocks)
    cancelled = result.get("cancelled") is True
    if not apply and not current_only and result.get("ready_for_apply") is True:
        current_signature = view._monthly_revenue_input_signature()
        if input_signature == current_signature:
            view._monthly_revenue_preview_signature = current_signature
            view.monthly_revenue_apply_btn.setEnabled(True)
            view.monthly_revenue_apply_btn.setToolTip(
                f"檢查通過：{result.get('normalized_record_count', 0):,} 筆；"
                "按下後仍會重新驗證並先備份資料庫。"
            )
    elif not apply and not current_only:
        view._invalidate_monthly_revenue_preview()
    elif apply and not current_only:
        view._invalidate_monthly_revenue_preview()
    if result.get("cancel_requested_after_commit") is True:
        message = f"{message}（取消要求於交易提交後收到，完整交易已保留）"
    view._log(message)
    view._log(f"raw rows: {result.get('raw_row_count', 0):,}")
    view._log(f"normalized records: {result.get('normalized_record_count', result.get('inserted_count', 0)):,}")
    view._log(f"diagnostics: {result.get('diagnostic_count', 0):,}")
    backup_file = result.get("backup_file")
    if backup_file:
        view._log(f"SQLite backup: {backup_file}")

    if cancelled:
        view._render_manual_update_summary("cancelled", message=message, result=result)
        _qmessagebox_cls.warning(view, "月營收處理已安全取消", message)
    elif result.get("success", False):
        view._render_manual_update_summary("success", message=message, result=result)
        _qmessagebox_cls.information(view, "月營收處理完成", message)
        if apply:
            view._check_source_detail("monthly_revenue", force=True)
    else:
        view._render_manual_update_summary("failed", message=message, result=result)
        _qmessagebox_cls.warning(view, "月營收處理失敗", message)


def _monthly_revenue_diagnostic_display(result: Any) -> List[str]:
    """將月營收 dry-run 診斷轉成可操作的繁中說明，不改變服務判定。"""
    if not isinstance(result, dict):
        return []
    diagnostics = result.get("diagnostics")
    if not isinstance(diagnostics, (list, tuple)):
        return []

    blocks: List[str] = []
    display_limit = 5
    for raw_diagnostic in diagnostics[:display_limit]:
        if not isinstance(raw_diagnostic, dict):
            blocks.append(
                "診斷格式：無法辨識的診斷資料。\n"
                "說明：目前無法安全判讀這筆診斷，也不代表檢查通過。\n"
                "下一步：保留失敗狀態，查看原始 dry-run 結果並交維護者確認。"
            )
            continue

        raw_code = raw_diagnostic.get("code")
        code = raw_code.strip() if isinstance(raw_code, str) and raw_code.strip() else "（診斷代碼缺失）"
        raw_message = raw_diagnostic.get("message")
        detail = raw_message.strip() if isinstance(raw_message, str) and raw_message.strip() else "（沒有文字訊息）"
        if len(detail) > 800:
            detail = f"{detail[:800]}…（訊息已截斷，完整內容請查看原始結果）"

        explanation = "目前介面沒有這個診斷代碼的已知解讀；不會推定資料可用。"
        next_action = "保留檢查失敗，核對原始診斷後再處理；不要以此結果執行正式回填。"
        if code == "fundamental_availability.snapshot_mapping_incomplete":
            explanation = "候選月營收列缺少正式治理的可得日 mapping，因此無法確認何時可供使用。"
            next_action = (
                "補齊並核准對應期間的正式可得日 mapping，再重新執行 dry-run。"
                "不得以抓取日代替可得日；mapping 未完整前不可正式回填。"
            )
        elif code == "monthly_revenue.dry_run_error":
            lowered_detail = detail.casefold()
            if "snapshot 不存在" in lowered_detail or "snapshot file not found" in lowered_detail:
                explanation = "指定的月營收候選快照檔不存在。"
                next_action = (
                    "先使用「抓取最新候選快照」建立候選檔，再重新執行 dry-run；"
                    "抓取只建立候選，不會替代正式可得日 mapping。"
                )

        blocks.append(
            f"診斷代碼：{code}\n"
            f"原始訊息：{detail}\n"
            f"說明：{explanation}\n"
            f"下一步：{next_action}"
        )

    omitted = len(diagnostics) - len(blocks)
    if omitted > 0:
        blocks.append(
            f"另有 {omitted} 筆診斷未在視窗中展開；請查看原始 dry-run 結果。"
        )
    return blocks


def _on_monthly_revenue_error(view, error_msg: str, *, _qmessagebox_cls=QMessageBox):
    view._invalidate_detail_cache()
    view._set_monthly_revenue_buttons_enabled(True)
    view.progress_bar.setVisible(False)
    view.progress_label.setVisible(False)
    view._log(f"錯誤：{error_msg}", error=True)
    _qmessagebox_cls.critical(view, "月營收處理失敗", error_msg)
