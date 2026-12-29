"""UpdateView P0 資料來源控制中心載入與表格渲染輔助。

由 ``ui_qt.views.update_view`` 拆出；保留授權狀態、probe 結果與
Owner 核准明細顯示。
"""

from __future__ import annotations

import json
from typing import Any, Dict

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTableWidgetItem

from app_module.p0_source_control_center import P0SourceControlCenterDTO
from data_module.source_acceptance_decision_registry import parse_source_acceptance_decisions
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.update.update_formatters import (
    format_p0_license_capture_status,
    format_p0_owner_decision_details,
    format_p0_route_probe_statuses,
    format_status_token,
)


def _load_p0_source_control_center(
    view,
) -> tuple[P0SourceControlCenterDTO | None, str | None, str]:
    """只讀取明確指定的 P0 artifact；任何錯誤均回傳 fail-closed 投影。"""
    audit = None
    license_evidence = None
    decisions = ()
    references: list[str] = []
    try:
        if view.p0_source_audit_path is not None:
            references.append(str(view.p0_source_audit_path))
            if not view.p0_source_audit_path.is_file():
                raise FileNotFoundError(
                    f"P0 稽核 artifact 不存在：{view.p0_source_audit_path}"
                )
            parsed_audit = json.loads(view.p0_source_audit_path.read_text(encoding="utf-8"))
            if not isinstance(parsed_audit, dict):
                raise TypeError("P0 稽核 artifact 根節點必須是 object")
            audit = parsed_audit
        if view.p0_license_evidence_path is not None:
            references.append(str(view.p0_license_evidence_path))
            if not view.p0_license_evidence_path.is_file():
                raise FileNotFoundError(
                    f"P0 license 候選證據 artifact 不存在：{view.p0_license_evidence_path}"
                )
            parsed_license = json.loads(
                view.p0_license_evidence_path.read_text(encoding="utf-8")
            )
            if not isinstance(parsed_license, dict):
                raise TypeError("P0 license 候選證據 artifact 根節點必須是 object")
            license_evidence = parsed_license
        if view.p0_source_decision_path is not None:
            references.append(str(view.p0_source_decision_path))
            if not view.p0_source_decision_path.is_file():
                raise FileNotFoundError(
                    f"P0 owner decision artifact 不存在：{view.p0_source_decision_path}"
                )
            parsed_decisions = json.loads(
                view.p0_source_decision_path.read_text(encoding="utf-8")
            )
            decisions = parse_source_acceptance_decisions(parsed_decisions)
        center = view._p0_control_center_service.build(
            candidate_audit=audit,
            license_evidence=license_evidence,
            decisions=decisions,
        )
        reference = ", ".join(references) if references else "未設定（contract-only default）"
        return center, None, reference
    except Exception as exc:
        # 仍保留 13 項 contract rows，讓 UI 明確顯示「artifact 讀取失敗」；
        # 不能在讀取失敗時退回成看似正常的 research shadow。
        try:
            center = view._p0_control_center_service.build()
        except Exception:
            center = None
        reference = ", ".join(references) if references else "未設定"
        return center, f"{type(exc).__name__}: {exc}", reference


def _p0_status_color(status: str) -> str:
    return {
        "research_shadow": f"{MIDNIGHT_ANALYST.status_error}",
        "contract_only": f"{MIDNIGHT_ANALYST.status_error}",
        "governance_review": f"{MIDNIGHT_ANALYST.warning}",
        "blocked_provenance": MIDNIGHT_ANALYST.status_error,
        "audit_unavailable": MIDNIGHT_ANALYST.status_error,
        "not_available": f"{MIDNIGHT_ANALYST.text_secondary}",
    }.get(str(status or "").strip().lower(), f"{MIDNIGHT_ANALYST.text_secondary}")


def _p0_percent_text(value: Any) -> str:
    try:
        basis_points = int(value)
    except (TypeError, ValueError):
        return "未提供"
    if basis_points < 0 or basis_points > 10_000:
        return "未提供"
    return f"{basis_points // 100}.{basis_points % 100:02d}%"


def _p0_count_text(value: Any) -> str:
    try:
        return f"{max(0, int(value or 0)):,}"
    except (TypeError, ValueError):
        return "--"


def _format_p0_source_row(cls, row: Dict[str, Any]) -> tuple[str, ...]:
    source_id = str(row.get("source_id") or "未知來源")
    label = str(row.get("label") or source_id)
    governance = str(row.get("governance_status") or "unknown")
    machine = str(row.get("machine_status") or "not_observed")
    route_id = str(row.get("acquisition_route_id") or "未觀測")
    route_ids = row.get("acquisition_route_ids") or []
    route_ids_text = ", ".join(str(item) for item in route_ids if str(item).strip())
    if route_ids_text and route_ids_text != route_id:
        route_display = f"{route_id}\n可用路徑：{route_ids_text}"
    else:
        route_display = route_id
    fallback_used = row.get("fallback_used")
    fallback_attempted = row.get("fallback_attempted")
    fallback_route = str(
        row.get("fallback_acquisition_route_id")
        or row.get("fallback_endpoint_id")
        or ""
    ).strip()
    fallback_outcome = str(
        row.get("fallback_probe_outcome")
        or row.get("fallback_official_status")
        or row.get("fallback_error_type")
        or ""
    ).strip()
    fallback_reason = str(row.get("fallback_reason") or "").strip()
    if fallback_used is True:
        fallback_from = str(row.get("fallback_from_route_id") or "來源未提供")
        fallback_display = f"是（{fallback_from}）"
        if fallback_route:
            fallback_display += f"\n採用路徑：{fallback_route}"
        if fallback_reason:
            fallback_display += f"\n{fallback_reason}"
    elif fallback_attempted is True:
        fallback_display = "否（已嘗試但未採用）"
        if fallback_outcome:
            fallback_display += f"\n結果：{fallback_outcome}"
        if fallback_route:
            fallback_display += f"\n替代路徑：{fallback_route}"
        requested_date = str(row.get("fallback_requested_date") or "").strip()
        observation_dates = row.get("fallback_observation_dates") or []
        observation_text = ", ".join(
            str(item) for item in observation_dates if str(item).strip()
        )
        if requested_date:
            fallback_display += f"\n要求日：{requested_date}"
        if observation_text:
            fallback_display += f"\n觀測日：{observation_text}"
        # 舊版正規化器會把 ``fallback_from:*`` 當作路徑 lineage 的
        # 合成說明；fallback 未採用時不能把它誤顯示成失敗原因。
        if fallback_reason and not fallback_reason.startswith("fallback_from:"):
            fallback_display += f"\n{fallback_reason}"
    elif fallback_used is False:
        fallback_display = "否"
    else:
        fallback_display = "未提供"
    pit_status = str(row.get("pit_status") or "未提供")
    availability = str(row.get("availability") or row.get("audit_status") or "未提供")
    pit_status_display = (
        "來源日期早於查詢日"
        if pit_status == "source_date_mismatch"
        else pit_status
    )
    pit_display = f"{pit_status_display}\n可得性：{format_status_token(availability)}"
    timestamp_kind = str(row.get("timestamp_kind") or "")
    probe_outcome = str(row.get("probe_outcome") or "")
    if timestamp_kind:
        pit_display += f"\nclass：{timestamp_kind}"
    if probe_outcome:
        pit_display += f"\nprobe：{probe_outcome}"
    coverage = cls._p0_percent_text(row.get("coverage_bp"))
    observed = cls._p0_count_text(row.get("observed_rows"))
    accepted = cls._p0_count_text(row.get("accepted_rows"))
    blocked = cls._p0_count_text(row.get("blocked_rows"))
    # 這裡的比例是 parser row-conservation 的 accepted/observed，
    # 不是官方市場 universe 的完整覆蓋率；明確寫出分母，避免
    # 「100%」被誤讀成來源已涵蓋所有證券／日期。
    coverage_display = (
        f"解析通過率 {coverage}（accepted/observed）\n"
        f"accepted {accepted} / observed {observed}\n"
        f"blocked {blocked}"
    )
    if availability == "stale_fallback_observed":
        fallback_observed = cls._p0_count_text(
            row.get("fallback_raw_row_count")
        )
        fallback_accepted = cls._p0_count_text(
            row.get("fallback_accepted_row_count")
        )
        fallback_dates = row.get("fallback_observation_dates") or []
        fallback_date_text = ", ".join(
            str(item) for item in fallback_dates if str(item).strip()
        ) or "日期未提供"
        coverage_display += (
            f"\n較早日 fallback：accepted {fallback_accepted} / "
            f"observed {fallback_observed}（{fallback_date_text}）"
            "；不可當作查詢日資料"
        )
    license_display = str(row.get("license_status") or "未提供")
    license_urls = row.get("license_evidence_urls") or []
    if license_urls:
        license_display += f"\n證據 URL：{len(license_urls)}"
    capture_status = str(row.get("license_evidence_capture_status") or "not_supplied")
    if capture_status != "not_supplied":
        license_display += (
            f"\n候選證據：{format_p0_license_capture_status(capture_status)}"
        )
    capture_hashes = row.get("license_evidence_content_sha256") or []
    if capture_hashes:
        license_display += f"\n內容 hash：{len(capture_hashes)}"
    keyword_groups = row.get("license_evidence_keyword_groups") or []
    if keyword_groups:
        license_display += f"\n限制提示：{len(keyword_groups)} 組"
    decision = str(row.get("decision_status") or "not_supplied")
    eligibility = str(row.get("downstream_eligibility") or "none")
    owner_display = f"{decision}\n下游：{eligibility}"
    route_probe_display = format_p0_route_probe_statuses(
        row.get("route_probe_statuses")
    )
    return (
        f"{label}\n{source_id}",
        f"{governance}\n{machine}",
        route_display,
        fallback_display,
        pit_display,
        coverage_display,
        license_display,
        owner_display,
        route_probe_display,
    )


def _render_p0_source_control_status(view, payload: Any) -> None:
    """將 P0 projection 投影到可讀表格；不以顏色取代狀態文字。"""
    table = getattr(view, "p0_source_control_table", None)
    label = getattr(view, "p0_source_control_summary_label", None)
    if table is None or label is None:
        return
    value = payload if isinstance(payload, dict) else {}
    status = str(value.get("status") or "not_available")
    source_count = view._p0_count_text(value.get("source_count"))
    summary = value.get("summary") if isinstance(value.get("summary"), dict) else {}
    governance_counts = summary.get("governance_status_counts") or {}
    machine_counts = summary.get("machine_status_counts") or {}
    decision_counts = summary.get("decision_status_counts") or {}
    governance_text = ", ".join(
        f"{key} {view._p0_count_text(item)}"
        for key, item in governance_counts.items()
    ) or "未提供"
    machine_text = ", ".join(
        f"{key} {view._p0_count_text(item)}"
        for key, item in machine_counts.items()
    ) or "未提供"
    decision_text = ", ".join(
        f"{key} {view._p0_count_text(item)}"
        for key, item in decision_counts.items()
    ) or "未提供"
    license_capture_counts = summary.get("license_evidence_capture_status_counts") or {}
    lines = [
        f"P0 狀態：{status}｜來源：{source_count}｜治理：{governance_text}",
        f"Machine：{machine_text}｜Owner 決議：{decision_text}",
        "唯讀邊界：writes=false、formal_oos=false、scheduler=false、"
        "auto_accept=false、downstream_eligibility=none",
    ]
    if license_capture_counts and set(license_capture_counts) != {"not_supplied"}:
        license_capture_text = ", ".join(
            f"{key} {view._p0_count_text(item)}"
            for key, item in license_capture_counts.items()
        )
        lines.append(f"License 候選證據：{license_capture_text}")
    observed_rows = summary.get("observed_rows")
    accepted_rows = summary.get("accepted_rows")
    blocked_rows = summary.get("blocked_rows")
    if observed_rows is not None or accepted_rows is not None or blocked_rows is not None:
        lines.append(
            "Rows：observed {0} / accepted {1} / blocked {2}".format(
                view._p0_count_text(observed_rows),
                view._p0_count_text(accepted_rows),
                view._p0_count_text(blocked_rows),
            )
        )
    fallback_attempted_count = summary.get("fallback_attempted_count")
    fallback_used_count = summary.get("fallback_used_count")
    fallback_rejected_count = summary.get("fallback_rejected_count")
    if any(
        value is not None
        for value in (
            fallback_attempted_count,
            fallback_used_count,
            fallback_rejected_count,
        )
    ):
        lines.append(
            "Fallback：已嘗試 {0}／已採用 {1}／未採用 {2}".format(
                view._p0_count_text(fallback_attempted_count),
                view._p0_count_text(fallback_used_count),
                view._p0_count_text(fallback_rejected_count),
            )
        )
    route_probe_counts = summary.get("route_probe_status_counts") or {}
    route_count = summary.get("route_probe_count")
    route_attempted_count = summary.get("route_probe_attempted_count")
    if route_count is not None or route_attempted_count is not None or route_probe_counts:
        route_probe_text = "、".join(
            f"{key} {view._p0_count_text(item)}"
            for key, item in route_probe_counts.items()
        ) or "未提供"
        lines.append(
            "Probe 路徑：已嘗試 {0}／總數 {1}｜{2}".format(
                view._p0_count_text(route_attempted_count),
                view._p0_count_text(route_count),
                route_probe_text,
            )
        )
    reference = str(value.get("reference") or "").strip()
    if reference:
        lines.append(f"Artifact：{reference}")
    load_error = str(value.get("load_error") or "").strip()
    if load_error:
        lines.append(f"讀取問題：{load_error}")
    label.setText("\n".join(lines))
    label.setStyleSheet(
        f"color: {view._p0_status_color(status)}; font-size: 11px;"
    )

    rows = value.get("rows") if isinstance(value.get("rows"), list) else []
    view._p0_source_rows = [row for row in rows if isinstance(row, dict)]
    table.setRowCount(0)
    for raw_row in view._p0_source_rows:
        row_index = table.rowCount()
        table.insertRow(row_index)
        display_values = view._format_p0_source_row(raw_row)
        for column_index, display_value in enumerate(display_values):
            item = QTableWidgetItem(display_value)
            item.setToolTip(display_value)
            if column_index == 1:
                item.setForeground(QColor(view._p0_status_color(raw_row.get("governance_status", ""))))
            table.setItem(row_index, column_index, item)
        blockers = raw_row.get("blockers") or []
        owner_actions = raw_row.get("owner_actions") or []
        license_urls = raw_row.get("license_evidence_urls") or []
        extra = [str(item) for item in (*blockers, *owner_actions) if str(item).strip()]
        extra.extend(
            f"license_evidence_url={item}"
            for item in license_urls
            if str(item).strip()
        )
        fallback_diagnostics = []
        if raw_row.get("fallback_attempted") is True:
            fallback_diagnostics.append(
                "fallback_attempted=true"
            )
        for key in (
            "fallback_probe_outcome",
            "fallback_official_status",
            "fallback_endpoint_id",
            "fallback_acquisition_route_id",
            "fallback_http_status",
            "fallback_requested_date",
            "fallback_error_type",
            "fallback_error",
            "fallback_payload_sha256",
            "fallback_payload_size_bytes",
            "primary_official_status",
        ):
            raw_value = raw_row.get(key)
            if raw_value not in (None, "", []):
                fallback_diagnostics.append(f"{key}={raw_value}")
        for key in ("fallback_observation_dates", "fallback_quarantine_reasons"):
            values = raw_row.get(key) or []
            if values:
                fallback_diagnostics.append(
                    f"{key}={';'.join(str(item) for item in values)}"
                )
        extra.extend(fallback_diagnostics)
        if extra:
            for column_index in range(table.columnCount()):
                item = table.item(row_index, column_index)
                if item is not None:
                    item.setToolTip(f"{item.toolTip()}\n缺口／下一步：{'；'.join(extra)}")
    table.resizeRowsToContents()


def _render_selected_p0_source_decision_details(view) -> None:
    label = getattr(view, "p0_source_decision_detail_label", None)
    table = getattr(view, "p0_source_control_table", None)
    if label is None or table is None:
        return
    row_index = table.currentRow()
    if row_index < 0 or row_index >= len(view._p0_source_rows):
        label.setText("選取一個來源，分開查看 Owner 決議、資料／授權／PIT 缺口與下一步。")
        return
    label.setText(format_p0_owner_decision_details(view._p0_source_rows[row_index]))
