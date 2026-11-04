"""Read-only, grouped preview of evidence rows that may need quality review."""

from __future__ import annotations

from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Any

from app_module.sqlite_read_only import connect_read_only_sqlite


def _iso_date(value: str, *, field: str) -> str:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be YYYY-MM-DD") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be canonical YYYY-MM-DD")
    return value


def _string_list(value: Any) -> tuple[list[str], bool]:
    try:
        decoded = json.loads(str(value or "[]"))
    except json.JSONDecodeError:
        return [], True
    if not isinstance(decoded, list):
        return [], True
    return [item for item in decoded if isinstance(item, str) and item.strip()], False


def _warning_codes(values: list[str]) -> tuple[str, ...]:
    return tuple(sorted({value.split(":", 1)[0].strip() for value in values if value.strip()}))


def _group_id(key: tuple[str, ...]) -> str:
    payload = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
    return "dq-preview-" + sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_decision_quality_candidate_preview(
    db_path: str | Path,
    *,
    start_date: str,
    end_date: str,
    max_groups: int = 10,
    min_group_size: int = 2,
) -> dict[str, Any]:
    """Group low-quality/warned evidence without creating review or action rows."""

    start = _iso_date(start_date, field="start_date")
    end = _iso_date(end_date, field="end_date")
    if start > end:
        raise ValueError("start_date must not be later than end_date")
    if type(max_groups) is not int or not 1 <= max_groups <= 30:
        raise ValueError("max_groups must be in 1..30")
    if type(min_group_size) is not int or not 1 <= min_group_size <= 100:
        raise ValueError("min_group_size must be in 1..100")

    database = Path(db_path).expanduser().resolve(strict=False)
    if not database.is_file():
        raise FileNotFoundError(f"evidence database is not a file: {database}")
    stat_before = database.stat()
    grouped: dict[tuple[str, ...], dict[str, Any]] = {}
    quality_counts: Counter[str] = Counter()
    low_quality_rows = 0
    low_quality_without_warning = 0
    unclassified_by_source: Counter[str] = Counter()
    warning_rows_below_threshold = 0
    warning_groups_below_threshold = 0
    connection = connect_read_only_sqlite(database)
    try:
        connection.row_factory = sqlite3.Row
        if int(connection.execute("PRAGMA query_only").fetchone()[0]) != 1:
            raise RuntimeError("read-only connection did not enable query_only")
        tables = {
            str(row[0])
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "evidence_events" not in tables:
            raise ValueError("database has no evidence_events table")
        data_version_before = int(connection.execute("PRAGMA data_version").fetchone()[0])
        connection.execute("BEGIN")
        cursor = connection.execute(
            """
            SELECT event_id, event_date, decision_date, symbol, event_type, event_family,
                   source_type, source_id, source_snapshot_id, data_quality,
                   warnings_json, reason_codes_json
            FROM evidence_events
            WHERE decision_date >= ? AND decision_date <= ?
            ORDER BY decision_date, event_id
            """,
            (start, end),
        )
        total_rows = 0
        for row in cursor:
            total_rows += 1
            quality = str(row["data_quality"] or "missing")
            quality_counts[quality] += 1
            warnings, warnings_invalid = _string_list(row["warnings_json"])
            reasons, reasons_invalid = _string_list(row["reason_codes_json"])
            if warnings_invalid:
                warnings = ["warnings_json_invalid"]
            if reasons_invalid:
                reasons = [*reasons, "reason_codes_json_invalid"]
            is_low_quality = quality in {"degraded", "missing"} or bool(warnings)
            if not is_low_quality:
                continue
            low_quality_rows += 1
            codes = _warning_codes(warnings)
            if not codes:
                low_quality_without_warning += 1
                unclassified_by_source[str(row["source_type"] or "unknown")] += 1
                continue
            key = (
                str(row["event_family"] or "unknown"),
                str(row["event_type"] or "unknown"),
                str(row["source_type"] or "unknown"),
                quality,
                "|".join(codes),
            )
            group = grouped.get(key)
            if group is None:
                group = {
                    "candidate_group_id": _group_id(key),
                    "event_family": key[0],
                    "event_type": key[1],
                    "source_type": key[2],
                    "data_quality": quality,
                    "warning_codes": list(codes),
                    "warning_examples": Counter(),
                    "reason_code_counts": Counter(),
                    "event_count": 0,
                    "source_ids": set(),
                    "first_decision_date": str(row["decision_date"]),
                    "last_decision_date": str(row["decision_date"]),
                    "sample_events": [],
                }
                grouped[key] = group
            group["event_count"] += 1
            source_id = str(row["source_id"] or "")
            if source_id:
                group["source_ids"].add(source_id)
            group["last_decision_date"] = str(row["decision_date"])
            group["warning_examples"].update(warnings)
            group["reason_code_counts"].update(reasons)
            if len(group["sample_events"]) < 3:
                group["sample_events"].append(
                    {
                        "event_id": str(row["event_id"]),
                        "symbol": str(row["symbol"] or ""),
                        "decision_date": str(row["decision_date"]),
                        "source_id": source_id,
                        "source_snapshot_id": str(row["source_snapshot_id"] or ""),
                        "warning_codes": list(codes),
                        "warnings": warnings[:3],
                        "reason_codes": reasons[:5],
                    }
                )
        data_version_after = int(connection.execute("PRAGMA data_version").fetchone()[0])
        connection.rollback()
        if data_version_after != data_version_before:
            raise RuntimeError("source database changed during read-only preview")
    finally:
        connection.close()
    stat_after = database.stat()
    if (stat_before.st_size, stat_before.st_mtime_ns) != (stat_after.st_size, stat_after.st_mtime_ns):
        raise RuntimeError("source database file changed during read-only preview")

    warning_groups = list(grouped.values())
    for group in warning_groups:
        group["source_count"] = len(group.pop("source_ids"))
        group["warning_examples"] = [
            {"warning": warning, "count": count}
            for warning, count in group["warning_examples"].most_common(5)
        ]
        group["reason_code_counts"] = [
            {"reason_code": reason, "count": count}
            for reason, count in group["reason_code_counts"].most_common(8)
        ]
        group["disposition"] = "source_diagnosis_candidate"
        group["review_question"] = (
            "這個來源警告是否反映可修復的來源／身分問題？先核對範例與 source trace；此群組尚不是 Action Item。"
        )
    eligible = [group for group in warning_groups if group["event_count"] >= min_group_size]
    small = [group for group in warning_groups if group["event_count"] < min_group_size]
    warning_rows_below_threshold = sum(group["event_count"] for group in small)
    warning_groups_below_threshold = len(small)
    eligible.sort(
        key=lambda group: (
            -int(group["event_count"]),
            str(group["source_type"]),
            str(group["event_type"]),
            str(group["candidate_group_id"]),
        )
    )
    visible = eligible[:max_groups]
    omitted = eligible[max_groups:]
    return {
        "schema_version": "baldr.decision_quality_candidate_preview.v1",
        "period": {"start_date": start, "end_date": end},
        "source_db_path": str(database),
        "source_db_readback": {
            "mode": "sqlite mode=ro + query_only",
            "file_size_bytes": stat_after.st_size,
            "file_mtime_ns": stat_after.st_mtime_ns,
            "file_size_mtime_stable": True,
        },
        "read_only": True,
        "persisted": False,
        "not_an_action_item": True,
        "formal_evidence_credit_allowed": False,
        "summary": {
            "total_event_rows": total_rows,
            "low_quality_or_warned_event_rows": low_quality_rows,
            "quality_counts": dict(sorted(quality_counts.items())),
            "warning_candidate_group_count": len(warning_groups),
            "warning_candidate_group_count_below_threshold": warning_groups_below_threshold,
            "warning_candidate_rows_below_threshold": warning_rows_below_threshold,
            "low_quality_rows_without_warning_code": low_quality_without_warning,
            "unclassified_low_quality_by_source_type": [
                {"source_type": source, "event_count": count}
                for source, count in unclassified_by_source.most_common(8)
            ],
            "groups_omitted_by_result_limit": len(omitted),
        },
        "candidate_groups": visible,
        "limitations": [
            "只按來源警告分群供工程診斷，沒有建立 Decision Quality review/item/action item。",
            "沒有警告碼的低品質列只彙總為待診斷來源，不推測缺失原因或投資結論。",
            "候選群組仍須 Owner/工程覆核 source trace；此預覽不計入 Gate 2 lifecycle rhythm。",
        ],
    }
