"""UpdateView 總覽狀態、資料更新時間軸與 Program Readiness 投影面板。

由 ``ui_qt.views.update_view`` 拆出；維持唯讀、明確路徑與 fail-closed
診斷呈現。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTableWidgetItem

from app_module.program_readiness_projection import (
    PROGRAM_READINESS_LANE_LABELS,
    PROGRAM_READINESS_LANE_ORDER,
    load_program_readiness,
    project_program_readiness,
)
from app_module.update_source_status_projection import compose_source_status_projection
from app_module.update_status_timeline import load_data_update_timeline
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.update.update_formatters import (
    format_program_readiness_blockers,
    format_program_readiness_lane_progress,
    format_program_readiness_summary,
    format_status_token,
)


def _get_overview_status(view) -> Dict[str, Any]:
    """取得全部資料頁使用的輕量狀態"""
    if hasattr(view.update_service, "check_data_overview"):
        res = view.update_service.check_data_overview()
    else:
        res = view.update_service.check_data_status()

    # 呼叫 Service 層以維護架構邊界，不直連 SQLite
    if hasattr(view.update_service, "check_decision_data_status"):
        decision_status = view.update_service.check_decision_data_status()
        res.update(decision_status)
    else:
        # 測試或 Mock Service 時的向下相容預設值
        if 'institutional_flow' not in res:
            res['institutional_flow'] = {'total_records': 0, 'latest_date': '無', 'status': 'MISSING'}
        if 'credit_transaction' not in res:
            res['credit_transaction'] = {'total_records': 0, 'latest_date': '無', 'status': 'MISSING'}
        if 'tdcc_shareholding' not in res:
            res['tdcc_shareholding'] = {'total_records': 0, 'latest_date': '無', 'status': 'MISSING'}
    res["data_update_timeline"] = view._get_data_update_timeline()
    res["program_readiness"] = view._get_program_readiness()
    p0_center, p0_error, p0_reference = view._load_p0_source_control_center()
    return compose_source_status_projection(
        res,
        p0_control_center=p0_center,
        p0_load_error=p0_error,
        p0_reference=p0_reference,
    )


def _get_program_readiness(view) -> Dict[str, Any]:
    """優先讀指定報告；正式主程式未指定時做背景唯讀即時盤點。"""

    try:
        freshness_paths = tuple(
            path
            for path in (
                view.data_update_status_path,
                view.data_freshness_status_path,
            )
            if path is not None
        )
        if view.program_readiness_path is not None:
            return load_program_readiness(
                view.program_readiness_path,
                freshness_reference_paths=freshness_paths,
            )
        if not view.program_readiness_live_inspection:
            return load_program_readiness(None)

        from scripts.inspect_program_readiness import inspect_program_readiness

        config = view.update_service.config
        data_root = getattr(config, "data_root", None)
        output_root = getattr(config, "output_root", None)
        if data_root is None or output_root is None:
            return load_program_readiness(None)
        report = inspect_program_readiness(
            data_root=data_root,
            output_root=output_root,
            p0_audit_path=view.p0_source_audit_path,
            p0_license_evidence_path=view.p0_license_evidence_path,
            p0_decision_path=view.p0_source_decision_path,
            training_as_of=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        return project_program_readiness(report)
    except Exception as exc:
        # loader 已將常見 malformed 狀態轉成 fail-closed payload；這層
        # 仍保留最後防線，避免一個狀態 artifact 讓資料頁整體消失。
        return {
            "schema_version": "program-readiness.v1",
            "status": "invalid",
            "path": str(view.program_readiness_path)
            if view.program_readiness_path is not None
            else None,
            "workstreams": {},
            "lane_order": list(PROGRAM_READINESS_LANE_ORDER),
            "boundary": {
                "read_only": True,
                "writes_allowed": False,
                "broker_order_allowed": False,
                "formal_oos_allowed": False,
                "production_scheduler_allowed": False,
                "historical_replay_backfill_allowed": False,
            },
            "diagnostics": [
                f"program_readiness_loader_error:{type(exc).__name__}:{exc}"
            ],
            "read_only": True,
            "writes_allowed": False,
        }


def _get_data_update_timeline(view) -> Dict[str, Any]:
    """只讀取明確設定的更新狀態 artifact；讀取失敗時回傳可見的 fail-closed 結果。"""
    try:
        return load_data_update_timeline(
            update_status_path=view.data_update_status_path,
            freshness_status_path=view.data_freshness_status_path,
            tpex_status_path=view.tpex_status_path,
            history_path=view.data_update_history_path,
        )
    except Exception as exc:
        # 狀態面板不能因 artifact 異常而讓整個資料頁消失，也不能退回
        # 上一次成功摘要；保留明確診斷供 UI／log 排錯。
        return {
            "schema_version": "data-update-timeline.v1",
            "status": "invalid",
            "source": "scheduled_data_update",
            "last_success_at": None,
            "last_attempt_at": None,
            "age_seconds": None,
            "steps": [],
            "step_count": 0,
            "failed_step_count": 0,
            "history": {
                "status": "invalid",
                "configured": view.data_update_history_path is not None,
                "available": False,
                "records": [],
                "record_count": 0,
                "diagnostics": ["history:not_loaded"],
            },
            "diagnostics": [f"timeline_loader_error:{type(exc).__name__}:{exc}"],
            "boundary": {
                "read_only": True,
                "writes_allowed": False,
                "network_allowed": False,
                "explicit_paths_only": True,
            },
        }


def _format_timeline_age(value: Any) -> str:
    try:
        seconds = max(0, int(value))
    except (TypeError, ValueError):
        return "未知"
    days, remainder = divmod(seconds, 24 * 60 * 60)
    hours, remainder = divmod(remainder, 60 * 60)
    minutes, _ = divmod(remainder, 60)
    if days:
        return f"{days} 天 {hours} 小時"
    if hours:
        return f"{hours} 小時 {minutes} 分"
    return f"{minutes} 分鐘"


def _timeline_status_text(value: Any) -> str:
    raw_status = str(value or "").strip().lower()
    known_text = {
        "current": "最新",
        "partial": "部分可用",
        "degraded": "freshness 異常",
        "stale": "已過期",
        "candidate_available": "候選可用",
        "waiting_for_external_input": "等待外部輸入",
        "waiting_for_formal_inputs": "等待 Formal 輸入",
        "action_required": "需處理",
        "official_no_data": "官方無資料",
        "no_data": "官方無資料",
        "no_data_skipped_dates": "官方無資料",
        "date_mismatch": "日期不符",
        "network_error": "網路失敗",
        "transport_error": "傳輸失敗",
        "registry_error": "登錄檔異常",
        "blocked_insufficient_storage": "磁碟空間不足",
        "not_computable": "尚不可計算",
        "not_computable_cost_ledger_missing": "尚不可計算（成本帳缺漏）",
        "pending_human_review": "待人工覆核",
        "summary": "已讀取摘要",
        "ready": "已讀取",
        "attention": "需處理",
        "guarded": "受控",
        "running": "執行中",
        "failed": "失敗",
        "missing": "缺漏",
        "empty": "尚未建立",
        "invalid": "格式異常",
        "not_configured": "未設定",
        "passed": "完成",
        "success": "完成",
        "succeeded": "完成",
        "done": "完成",
        "ok": "完成",
        "completed": "完成",
        "failure": "失敗",
        "error": "錯誤",
        "blocked": "阻擋",
        "unknown": "未知",
    }.get(raw_status)
    if known_text is not None:
        return known_text
    # Keep the timeline in sync with the shared formatter for valid tokens
    # introduced by scheduled workers, while still exposing an unknown raw
    # token instead of silently claiming success.
    return format_status_token(raw_status)


def _timeline_status_color(value: Any) -> str:
    return {
        "current": f"{MIDNIGHT_ANALYST.success}",
        "partial": f"{MIDNIGHT_ANALYST.status_warning}",
        "degraded": f"{MIDNIGHT_ANALYST.status_warning}",
        "stale": f"{MIDNIGHT_ANALYST.status_warning}",
        "candidate_available": f"{MIDNIGHT_ANALYST.status_warning}",
        "waiting_for_external_input": f"{MIDNIGHT_ANALYST.status_warning}",
        "waiting_for_formal_inputs": f"{MIDNIGHT_ANALYST.status_warning}",
        "action_required": f"{MIDNIGHT_ANALYST.status_warning}",
        "official_no_data": f"{MIDNIGHT_ANALYST.status_warning}",
        "no_data": f"{MIDNIGHT_ANALYST.status_warning}",
        "no_data_skipped_dates": f"{MIDNIGHT_ANALYST.status_warning}",
        "date_mismatch": f"{MIDNIGHT_ANALYST.status_warning}",
        "not_computable": f"{MIDNIGHT_ANALYST.status_warning}",
        "not_computable_cost_ledger_missing": f"{MIDNIGHT_ANALYST.status_warning}",
        "pending_human_review": f"{MIDNIGHT_ANALYST.status_warning}",
        "summary": f"{MIDNIGHT_ANALYST.status_warning}",
        "ready": f"{MIDNIGHT_ANALYST.success}",
        "attention": f"{MIDNIGHT_ANALYST.status_warning}",
        "guarded": f"{MIDNIGHT_ANALYST.status_warning}",
        "running": f"{MIDNIGHT_ANALYST.info}",
        "in_progress": f"{MIDNIGHT_ANALYST.info}",
        "started": f"{MIDNIGHT_ANALYST.info}",
        "failed": f"{MIDNIGHT_ANALYST.danger}",
        "failure": f"{MIDNIGHT_ANALYST.danger}",
        "error": f"{MIDNIGHT_ANALYST.danger}",
        "network_error": f"{MIDNIGHT_ANALYST.danger}",
        "transport_error": f"{MIDNIGHT_ANALYST.danger}",
        "registry_error": f"{MIDNIGHT_ANALYST.danger}",
        "schema_mismatch": f"{MIDNIGHT_ANALYST.danger}",
        "blocked_provenance": f"{MIDNIGHT_ANALYST.danger}",
        "blocked_insufficient_storage": f"{MIDNIGHT_ANALYST.danger}",
        "blocked": f"{MIDNIGHT_ANALYST.danger}",
        "missing": f"{MIDNIGHT_ANALYST.danger}",
        "invalid": f"{MIDNIGHT_ANALYST.danger}",
        "not_configured": f"{MIDNIGHT_ANALYST.text_secondary}",
        "unknown": f"{MIDNIGHT_ANALYST.text_secondary}",
        "passed": f"{MIDNIGHT_ANALYST.success}",
        "success": f"{MIDNIGHT_ANALYST.success}",
        "succeeded": f"{MIDNIGHT_ANALYST.success}",
        "done": f"{MIDNIGHT_ANALYST.success}",
        "ok": f"{MIDNIGHT_ANALYST.success}",
        "completed": f"{MIDNIGHT_ANALYST.success}",
    }.get(str(value or "").strip().lower(), f"{MIDNIGHT_ANALYST.text_primary}")


def _render_data_update_timeline(view, payload: Any) -> None:
    """把更新時間軸及步驟結果投影到看板，並清除本輪沒有的舊列。"""
    label = getattr(view, "data_update_timeline_summary_label", None)
    table = getattr(view, "data_update_timeline_table", None)
    if label is None or table is None:
        return
    value = payload if isinstance(payload, dict) else {}
    status = str(value.get("status") or "not_configured")
    status_text = view._timeline_status_text(status)
    lines = [f"狀態：{status_text}（{status}）"]
    last_success = str(value.get("last_success_at") or "").strip()
    last_attempt = str(value.get("last_attempt_at") or "").strip()
    if last_success:
        lines.append(f"最後成功完成：{last_success}")
    elif last_attempt:
        lines.append(f"最後嘗試：{last_attempt}（本輪未取得成功完成證據）")
    else:
        lines.append("最後成功完成：未提供")
    age = value.get("age_seconds")
    if isinstance(age, int):
        lines.append(f"距今：{view._format_timeline_age(age)}")
    target_date = str(value.get("target_date") or "").strip()
    if target_date:
        lines.append(f"目標資料日：{target_date}")
    run_id = str(value.get("run_id") or "").strip()
    if run_id:
        lines.append(f"Run：{run_id}")
    freshness = value.get("artifacts", {}).get("freshness") if isinstance(value.get("artifacts"), dict) else None
    if isinstance(freshness, dict):
        freshness_status = str(freshness.get("status") or "").strip()
        if freshness_status:
            freshness_age = freshness.get("age_seconds")
            freshness_suffix = (
                f"（距今 {view._format_timeline_age(freshness_age)}）"
                if isinstance(freshness_age, int)
                else ""
            )
            lines.append(
                f"Freshness 檢查：{view._timeline_status_text(freshness_status)}"
                f"（{freshness_status}）{freshness_suffix}"
            )
        daily_latest = str(
            freshness.get("daily_prices_latest_date")
            or freshness.get("daily_price_latest_date_key")
            or ""
        ).strip()
        technical_latest = str(
            freshness.get("technical_indicators_latest_date") or ""
        ).strip()
        if daily_latest or technical_latest:
            lines.append(
                "Freshness 最新日："
                f"日價={daily_latest or '未提供'}；"
                f"技術指標={technical_latest or '未提供'}"
            )
        quick_status = str(
            freshness.get("data_update_quick_status") or ""
        ).strip()
        if quick_status:
            quick_line = (
                f"Freshness 對應快速更新：{view._timeline_status_text(quick_status)}"
                f"（{quick_status}）"
            )
            quick_checked = str(
                freshness.get("data_update_quick_checked_date") or ""
            ).strip()
            quick_expected = str(
                freshness.get("data_update_quick_expected_date") or ""
            ).strip()
            if quick_checked or quick_expected:
                quick_line += (
                    f"；檢查日={quick_checked or '未提供'}"
                    f"；預期日={quick_expected or '未提供'}"
                )
            lines.append(quick_line)
        file_checks = []
        if "twse_daily_price_file_exists_for_latest_date" in freshness:
            file_checks.append(
                "TWSE 日檔="
                + (
                    "存在"
                    if freshness["twse_daily_price_file_exists_for_latest_date"]
                    else "缺漏"
                )
            )
        if "tpex_daily_price_file_exists_for_latest_date" in freshness:
            file_checks.append(
                "TPEx 日檔="
                + (
                    "存在"
                    if freshness["tpex_daily_price_file_exists_for_latest_date"]
                    else "缺漏"
                )
            )
        if file_checks:
            lines.append("Freshness 原始日檔：" + "；".join(file_checks))
    tpex = value.get("artifacts", {}).get("tpex") if isinstance(value.get("artifacts"), dict) else None
    if isinstance(tpex, dict) and tpex.get("available"):
        tpex_status = str(tpex.get("status") or "unknown")
        tpex_at = str(tpex.get("completed_at") or "").strip()
        tpex_suffix = f"（{tpex_at}）" if tpex_at else ""
        lines.append(
            f"TPEX 背景：{view._timeline_status_text(tpex_status)}"
            f"（{tpex_status}）{tpex_suffix}"
        )
    history = value.get("history")
    if isinstance(history, dict):
        history_status = str(history.get("status") or "unknown").strip()
        history_count = history.get("record_count")
        if history_status == "current" and isinstance(history_count, int):
            lines.append(f"執行歷史：{history_count} 筆 append-only")
        elif history_status == "missing":
            lines.append("執行歷史：缺漏（新版 runner 尚未產生；不回填舊 latest）")
        elif history_status == "empty":
            lines.append("執行歷史：尚未建立（等待下一次真實排程）")
        elif history_status == "invalid":
            lines.append("執行歷史：格式異常（請修復 JSONL）")
        elif history.get("configured"):
            lines.append(f"執行歷史：{view._timeline_status_text(history_status)}")
    diagnostics = [str(item) for item in value.get("diagnostics", []) if str(item).strip()]
    if diagnostics:
        lines.append("診斷：" + "；".join(diagnostics[:3]))
    lines.append("邊界：唯讀、明確路徑、不啟動網路或寫入")
    label.setText("\n".join(lines))
    label.setStyleSheet(
        f"color: {view._timeline_status_color(status)}; font-size: 11px;"
    )

    table.setRowCount(0)
    steps = value.get("steps") if isinstance(value.get("steps"), list) else []
    for raw_step in steps:
        if not isinstance(raw_step, dict):
            continue
        row_index = table.rowCount()
        table.insertRow(row_index)
        raw_status = str(raw_step.get("status") or "unknown").strip().lower()
        cells = (
            str(raw_step.get("name") or "未命名步驟"),
            f"{view._timeline_status_text(raw_status)}（{raw_status}）",
            str(raw_step.get("message") or ""),
        )
        for column_index, cell in enumerate(cells):
            item = QTableWidgetItem(cell)
            if column_index == 1:
                item.setToolTip(
                    f"{view._timeline_status_text(raw_status)}（{raw_status}）"
                )
                item.setForeground(QColor(view._timeline_status_color(raw_status)))
            else:
                item.setToolTip(cell)
            table.setItem(row_index, column_index, item)

    history_table = getattr(view, "data_update_timeline_history_table", None)
    if history_table is None:
        return
    history_table.setRowCount(0)
    history = value.get("history") if isinstance(value.get("history"), dict) else {}
    records = history.get("records") if isinstance(history.get("records"), list) else []
    for raw_record in reversed(records[-32:]):
        if not isinstance(raw_record, dict):
            continue
        row_index = history_table.rowCount()
        history_table.insertRow(row_index)
        completed_at = str(
            raw_record.get("completed_at")
            or raw_record.get("started_at")
            or raw_record.get("captured_at")
            or "未知"
        )
        start_date = str(raw_record.get("start_date") or "")
        end_date = str(raw_record.get("end_date") or "")
        period = f"{start_date} ~ {end_date}" if start_date or end_date else "未提供"
        raw_status = str(raw_record.get("status") or "unknown").strip().lower()
        cells = (
            completed_at,
            f"{view._timeline_status_text(raw_status)}（{raw_status}）",
            str(raw_record.get("run_id") or "未知"),
            period,
        )
        for column_index, cell in enumerate(cells):
            item = QTableWidgetItem(cell)
            if column_index == 1:
                item.setToolTip(
                    f"{view._timeline_status_text(raw_status)}（{raw_status}）"
                )
                item.setForeground(QColor(view._timeline_status_color(raw_status)))
            else:
                item.setToolTip(cell)
            history_table.setItem(row_index, column_index, item)


def _render_program_readiness(view, payload: Any) -> None:
    """把整體 readiness 的 bounded lane 摘要投影到唯讀表格。"""

    label = getattr(view, "program_readiness_summary_label", None)
    table = getattr(view, "program_readiness_table", None)
    if label is None or table is None:
        return
    value = payload if isinstance(payload, dict) else {}
    status = str(value.get("status") or "unknown").strip().lower() or "unknown"
    label.setText(format_program_readiness_summary(value))
    label.setToolTip(f"整體狀態代碼：{status}")
    label.setTextFormat(Qt.PlainText)
    label.setStyleSheet(
        f"color: {view._timeline_status_color(status)}; font-size: 11px;"
    )

    table.setRowCount(0)
    workstreams = value.get("workstreams")
    if not isinstance(workstreams, dict):
        workstreams = {}
    raw_order = value.get("lane_order")
    lane_order = (
        [
            str(item).strip()
            for item in raw_order
            if str(item).strip() in PROGRAM_READINESS_LANE_ORDER
        ]
        if isinstance(raw_order, list)
        else list(PROGRAM_READINESS_LANE_ORDER)
    )
    lane_order = list(dict.fromkeys(lane_order)) or list(
        PROGRAM_READINESS_LANE_ORDER
    )
    for lane in lane_order:
        raw_lane = workstreams.get(lane)
        lane_supplied = isinstance(raw_lane, dict)
        raw_lane = raw_lane if lane_supplied else {}
        raw_status = (
            str(raw_lane.get("status") or "not_supplied").strip().lower()
            or "not_supplied"
        )
        blockers_raw = raw_lane.get("blockers")
        blockers = (
            [str(item).strip() for item in blockers_raw if str(item).strip()]
            if isinstance(blockers_raw, list)
            else []
        )
        next_actions_raw = raw_lane.get("next_actions")
        next_actions = (
            [str(item).strip() for item in next_actions_raw if str(item).strip()]
            if isinstance(next_actions_raw, list)
            else []
        )
        if not lane_supplied:
            blockers = [f"readiness_lane_not_supplied:{lane}"]
            next_actions = ["重新產生包含此 lane 的完整 readiness artifact。"]
        progress_text = (
            format_program_readiness_lane_progress(lane, raw_lane)
            if lane_supplied
            else ""
        )
        next_text = "；".join(next_actions) or "無"
        if not lane_supplied or raw_lane.get("external_input_required") is True:
            next_text = f"{next_text}（需補資料、實測或人工審查）"
        progress_cell = progress_text or "未提供可量化進度"
        cells = (
            PROGRAM_READINESS_LANE_LABELS.get(lane, lane),
            format_status_token(raw_status),
            progress_cell,
            format_program_readiness_blockers(blockers, include_raw=False),
            next_text,
        )
        row_index = table.rowCount()
        table.insertRow(row_index)
        for column_index, cell in enumerate(cells):
            item = QTableWidgetItem(cell)
            item.setToolTip(cell)
            if column_index == 1:
                item.setForeground(QColor(view._timeline_status_color(raw_status)))
                item.setToolTip(f"狀態代碼：{raw_status}")
            elif column_index == 3:
                raw_blockers = "\n".join(blockers) or "無"
                item.setToolTip(f"完整阻擋原因代碼（供追查）：\n{raw_blockers}")
            table.setItem(row_index, column_index, item)
    table.resizeRowsToContents()
