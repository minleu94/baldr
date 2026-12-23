"""以已保存的收據產生待人工審閱的 Gate 2 週摘要。

本模組不建立 evidence、Paper 或市場資料，不推定自然排程綁定，
也不將程序 exit 0 當成品質或 Gate 通過。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import stat
from typing import Any, Mapping


_RUN_ID = re.compile(r"weekly_[0-9a-f]{32}\Z")
_EVIDENCE_ID = re.compile(r"evidence-(\d{8})T\d{12}-[0-9a-f]{32}\Z")
_MAX_RECEIPT_BYTES = 2 * 1024 * 1024
_MAX_TOTAL_RECEIPT_BYTES = 16 * 1024 * 1024
_MAX_RECEIPTS_PER_DAY = 10
_SCHEMA = "baldr-evidence-pipeline-terminal-receipt.v1"


def _canonical_day(value: object) -> date:
    if not isinstance(value, str):
        raise ValueError("weekly_report_period_invalid")
    result = date.fromisoformat(value)
    if result.isoformat() != value:
        raise ValueError("weekly_report_period_not_canonical")
    return result


def _cell(value: object) -> str:
    if value is None or value == "":
        return "未知"
    text = str(value).replace("\r", " ").replace("\n", " ").replace("|", "／")
    return text.replace("`", "'")[:300]


def _is_reparse(path: Path) -> bool:
    info = path.lstat()
    return path.is_symlink() or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _strict_json_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("daily_receipt_duplicate_json_key")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"daily_receipt_invalid_json_constant:{value}")


def _load_daily_receipt(path: Path, *, expected_day: date, root: Path) -> dict[str, Any]:
    if _is_reparse(path) or path.resolve().parent != root.resolve():
        raise ValueError("daily_receipt_path_not_allowed")
    before = path.stat()
    if before.st_size > _MAX_RECEIPT_BYTES:
        raise ValueError("daily_receipt_too_large")
    raw = path.read_bytes()
    after = path.stat()
    if len(raw) != before.st_size or (before.st_size, before.st_mtime_ns) != (
        after.st_size,
        after.st_mtime_ns,
    ):
        raise ValueError("daily_receipt_changed_during_read")
    payload = json.loads(
        raw.decode("utf-8-sig"), object_pairs_hook=_strict_json_pairs,
        parse_constant=_reject_json_constant,
    )
    if not isinstance(payload, dict) or payload.get("schema_version") != _SCHEMA:
        raise ValueError("daily_receipt_schema_invalid")
    run_id = payload.get("run_id")
    match = _EVIDENCE_ID.fullmatch(run_id) if isinstance(run_id, str) else None
    if (
        match is None
        or path.name != f"{run_id}.json"
        or match.group(1) != expected_day.strftime("%Y%m%d")
        or payload.get("decision_date") != expected_day.isoformat()
        or payload.get("task") != "baldr-evidence-pipeline-dry-run-daily"
    ):
        raise ValueError("daily_receipt_identity_mismatch")
    started = datetime.fromisoformat(str(payload.get("started_at") or ""))
    completed = datetime.fromisoformat(str(payload.get("completed_at") or ""))
    if (
        started.utcoffset() is None
        or completed.utcoffset() is None
        or completed < started
        or type(payload.get("exit_code")) is not int
    ):
        raise ValueError("daily_receipt_terminal_invalid")
    gaps = payload.get("pipeline_blocking_gaps")
    if gaps is None:
        gaps = []
    if not isinstance(gaps, list) or any(not isinstance(item, str) for item in gaps):
        raise ValueError("daily_receipt_blocking_gaps_invalid")
    blockers = payload.get("blockers")
    if blockers is None:
        blockers = []
    if not isinstance(blockers, list) or any(not isinstance(item, str) for item in blockers):
        raise ValueError("daily_receipt_blockers_invalid")
    safe = (
        payload.get("dry_run") is True
        and payload.get("writes_evidence_db") is False
        and payload.get("production_scheduler_allowed") is False
    )
    scheduler = payload.get("runbook_pipeline_envelope")
    scheduler = scheduler.get("scheduler_invocation") if isinstance(scheduler, dict) else None
    diagnostics: list[str] = []
    source_blockers: list[str] = []
    for label, field in (
        ("Paper refresh", "paper_health_refresh_receipt"),
        ("Paper source", "paper_health_source_receipt"),
        ("Health transition", "position_health_transition_evaluation"),
    ):
        part = payload.get(field)
        if not isinstance(part, dict):
            continue
        for kind in ("blockers", "warnings"):
            items = part.get(kind)
            if isinstance(items, list):
                entries = [f"{label} {kind}: {item}" for item in items if isinstance(item, str)]
                diagnostics.extend(entries)
                if kind == "blockers":
                    source_blockers.extend(entries)
    actionable = payload.get("pipeline_actionable_warning_counts")
    if isinstance(actionable, dict):
        diagnostics.extend(f"pipeline: {item}" for item in actionable if isinstance(item, str))
    diagnostics = list(dict.fromkeys(diagnostics))
    unique_gaps = list(dict.fromkeys([*gaps, *blockers, *source_blockers]))
    return {
        "run_id": run_id,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "started_at": started.isoformat(),
        "completed_at": completed.isoformat(),
        "status": payload.get("status"),
        "exit_code": payload["exit_code"],
        "pipeline_status": payload.get("pipeline_overall_status"),
        "paper_refresh": payload.get("paper_health_refresh_status"),
        "paper_source": payload.get("paper_health_source_status"),
        "transition": payload.get("position_health_transition_status"),
        "gaps": unique_gaps[:30],
        "gaps_omitted": max(0, len(unique_gaps) - 30),
        "diagnostics": diagnostics[:30],
        "diagnostics_omitted": max(0, len(diagnostics) - 30),
        "safety_verified": safe,
        "scheduler_binding_verified": isinstance(scheduler, dict) and scheduler.get("verified") is True,
    }


def build_weekly_review(
    *, collection_record: Mapping[str, Any], evidence_receipt_root: Path
) -> dict[str, Any]:
    """依既有週收集期間讀取每日終態；缺件和不合約收據都保留。"""
    start = _canonical_day(collection_record.get("period_start"))
    end = _canonical_day(collection_record.get("period_end"))
    if not 0 <= (end - start).days <= 6:
        raise ValueError("weekly_report_period_out_of_range")
    if collection_record.get("status") != "pending_human_review":
        raise ValueError("weekly_report_collection_not_reviewable")
    payload = collection_record.get("payload_json")
    coverage = payload.get("source_coverage") if isinstance(payload, Mapping) else None
    coverage = coverage if isinstance(coverage, Mapping) else {}
    days: list[dict[str, Any]] = []
    total_bytes = 0
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        candidates = sorted(evidence_receipt_root.glob(f"evidence-{day:%Y%m%d}T*.json"))
        errors: list[str] = []
        receipts: list[dict[str, Any]] = []
        if len(candidates) > _MAX_RECEIPTS_PER_DAY:
            errors.append("daily_receipt_count_exceeds_limit")
        else:
            for candidate in candidates:
                try:
                    size = candidate.lstat().st_size
                    if total_bytes + size > _MAX_TOTAL_RECEIPT_BYTES:
                        raise ValueError("daily_receipt_total_bytes_exceeds_limit")
                    total_bytes += size
                    receipts.append(_load_daily_receipt(candidate, expected_day=day, root=evidence_receipt_root))
                except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as exc:
                    errors.append(f"{candidate.name}:{type(exc).__name__}:{exc}")
        days.append({"date": day.isoformat(), "receipts": receipts, "errors": errors})
    return {
        "schema_version": "gate2-weekly-readonly-review.v1",
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "collection_id": collection_record.get("collection_id"),
        "collection_status": collection_record.get("status"),
        "coverage_status": coverage.get("status"),
        "observed_rows": coverage.get("observed_row_count"),
        "trading_days": coverage.get("trading_day_count"),
        "missing_price_rows": coverage.get("incomplete_row_count"),
        "expected_universe_count": coverage.get("expected_universe_count"),
        "days": days,
        "human_review_required": True,
        "formal_evidence_credit_allowed": False,
        "production_scheduler_allowed": False,
        "writes_evidence_db": False,
    }


def render_weekly_review(report: Mapping[str, Any]) -> str:
    lines = [
        f"# Gate 2 Evidence 每週覆盤候選｜{_cell(report.get('period_start'))} 至 {_cell(report.get('period_end'))}",
        "",
        "此報告供人工審閱；每日收據未經此報告證明自然排程綁定，也不授予正式 Evidence 或 Gate credit。",
        "",
        f"- 週收集：`{_cell(report.get('collection_id'))}`／`{_cell(report.get('collection_status'))}`",
        f"- 行情品質：`{_cell(report.get('coverage_status'))}`；交易日 `{_cell(report.get('trading_days'))}`、觀察列 `{_cell(report.get('observed_rows'))}`、缺價列 `{_cell(report.get('missing_price_rows'))}`。",
        f"- 預期母體：`{_cell(report.get('expected_universe_count'))}`；未知不代表全市場覆蓋。",
        "",
        "| 日期 | 收據狀態／exit | 子 pipeline | Paper refresh／source | Health transition | 主要阻擋 |",
        "|---|---|---|---|---|---|",
    ]
    for day in report["days"]:
        receipts = day["receipts"]
        if not receipts:
            detail = "；".join(_cell(item) for item in day["errors"]) or "未找到收據"
            lines.append(f"| {day['date']} | 未確認 | 未知 | 未知 | 未知 | {detail} |")
        for receipt in receipts:
            gaps = "、".join(_cell(item) for item in receipt["gaps"]) or "未列出"
            if receipt["gaps_omitted"]:
                gaps += f"；另有 {receipt['gaps_omitted']} 項，請核原收據"
            if not receipt["safety_verified"]:
                gaps = f"安全旗標未驗證；{gaps}"
            lines.append(
                f"| {day['date']} | {_cell(receipt['status'])}／{receipt['exit_code']} | {_cell(receipt['pipeline_status'])} | "
                f"{_cell(receipt['paper_refresh'])}／{_cell(receipt['paper_source'])} | "
                f"{_cell(receipt['transition'])} | {gaps} |"
            )
        for error in day["errors"]:
            if receipts:
                lines.append(f"| {day['date']} | 收據無效 | 未知 | 未知 | 未知 | {_cell(error)} |")
    lines.extend(["", "## 每日來源診斷", ""])
    for day in report["days"]:
        for receipt in day["receipts"]:
            if receipt["diagnostics"]:
                details = "；".join(_cell(item) for item in receipt["diagnostics"])
                if receipt["diagnostics_omitted"]:
                    details += f"；另有 {receipt['diagnostics_omitted']} 項，請核原收據"
                lines.append(f"- {day['date']} `{_cell(receipt['run_id'])}`：{details}。")
    lines.extend([
        "",
        "## 核對與限制",
        "",
        "- exit 0 只代表程序返回成功；degraded、缺值與 blocking gap 仍須逐項處理。",
        "- 日期是收據的 decision date；沒有推定缺件是休市，也沒有以補跑冒充自然執行。",
        "- 本報告沒有保存人工 review、核准 action item、修改資料庫或啟用正式 Evidence writer。",
        "- 每日來源與 SHA-256：",
    ])
    for day in report["days"]:
        for receipt in day["receipts"]:
            binding = "已標示 verified" if receipt["scheduler_binding_verified"] else "未確認"
            lines.append(
                f"  - `{_cell(receipt['run_id'])}`／`sha256:{receipt['sha256']}`；"
                f"收據時間 `{_cell(receipt['started_at'])}` 至 `{_cell(receipt['completed_at'])}`；"
                f"排程實例綁定：{binding}（未由週報獨立核驗）。"
            )
    return "\n".join(lines) + "\n"


def publish_weekly_review(
    *, collection_record: Mapping[str, Any], source_output_root: Path, report_output_root: Path, run_id: str
) -> dict[str, Any]:
    """只在獨立輸出根 create-only 發布 Markdown，不寫入來源根。"""
    if not _RUN_ID.fullmatch(run_id):
        raise ValueError("weekly_report_run_id_invalid")
    source = source_output_root.resolve()
    destination = report_output_root.resolve()
    if destination == source or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("weekly_report_output_overlaps_source")
    report = build_weekly_review(
        collection_record=collection_record,
        evidence_receipt_root=source / "scheduled" / "evidence_pipeline_dry_run" / "receipts",
    )
    report_dir = destination / "scheduled" / "gate2_weekly_reviews"
    if not report_dir.resolve().is_relative_to(destination):
        raise ValueError("weekly_report_output_path_escape")
    report_dir.mkdir(parents=True, exist_ok=True)
    if not report_dir.resolve().is_relative_to(destination):
        raise ValueError("weekly_report_output_path_changed")
    path = report_dir / f"gate2-review-{report['period_end']}-{run_id}.md"
    raw = render_weekly_review(report).encode("utf-8")
    with path.open("xb") as stream:
        stream.write(raw)
    return {
        "status": "created",
        "path": str(path),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "period_start": report["period_start"],
        "period_end": report["period_end"],
        "daily_receipt_count": sum(len(day["receipts"]) for day in report["days"]),
        "human_review_required": True,
        "formal_evidence_credit_allowed": False,
        "production_scheduler_allowed": False,
    }
