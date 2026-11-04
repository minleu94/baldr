"""Build a read-only Gate 2 natural operation-day bundle from saved evidence."""

from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from contextlib import closing
from typing import Any, Iterable, Mapping

from app_module.gate2_operation_day_package import NATURAL_BUNDLE_SCHEMA
from app_module.evidence_event_importer_dtos import capture_context_is_valid
from app_module.sqlite_read_only import connect_read_only_sqlite


_EVENT_COLUMNS = (
    "event_id",
    "event_hash",
    "event_date",
    "decision_date",
    "symbol",
    "event_type",
    "event_family",
    "source_type",
    "source_id",
    "source_snapshot_id",
    "strategy_version_id",
    "profile_id",
    "run_id",
    "reason_codes_json",
    "why_not_codes_json",
    "risk_codes_json",
    "score_bp",
    "score_percentile_bp",
    "regime",
    "sector",
    "liquidity_state",
    "data_quality",
    "warnings_json",
    "as_of_date",
    "available_date",
    "metadata_json",
    "created_at",
)


def _digest_json(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + sha256(encoded.encode("utf-8")).hexdigest()


def _file_pin(path: Path) -> dict[str, Any]:
    def pin(candidate: Path) -> dict[str, Any]:
        try:
            stat = candidate.stat()
        except FileNotFoundError:
            return {"path": str(candidate.resolve(strict=False)), "exists": False}
        return {
            "path": str(candidate.resolve(strict=False)),
            "exists": True,
            "size_bytes": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "device": getattr(stat, "st_dev", None),
            "inode": getattr(stat, "st_ino", None),
        }

    return {
        "database": pin(path),
        "journal": pin(Path(str(path) + "-journal")),
        "wal": pin(Path(str(path) + "-wal")),
        "shared_memory": pin(Path(str(path) + "-shm")),
    }


def _content_file_pin(file_pin: Mapping[str, Any]) -> dict[str, Any]:
    """核對資料承載檔案；SHM 是可變動協調狀態，僅留在原始 pin 診斷。"""

    return {name: file_pin[name] for name in ("database", "journal", "wal")}


def _fingerprint(path: Path, conn: sqlite3.Connection, event_hashes: list[str]) -> str:
    return _digest_json(
        {
            "file": _content_file_pin(_file_pin(path)),
            "schema_version": int(conn.execute("PRAGMA schema_version").fetchone()[0]),
            "page_count": int(conn.execute("PRAGMA page_count").fetchone()[0]),
            "data_version": int(conn.execute("PRAGMA data_version").fetchone()[0]),
            "event_hashes": event_hashes,
        }
    )


def _load_json(path: Path, *, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} is not readable JSON") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _verify_capture_receipt(receipt: Mapping[str, Any]) -> tuple[str, str, int]:
    day = receipt.get("decision_date")
    if not isinstance(day, str):
        raise ValueError("capture receipt decision_date is missing")
    try:
        parsed_day = date.fromisoformat(day)
    except ValueError as exc:
        raise ValueError("capture receipt decision_date is invalid") from exc
    if parsed_day.isoformat() != day:
        raise ValueError("capture receipt decision_date is not canonical")
    if (
        receipt.get("receipt_schema_version") != "decision-evidence-capture-receipt.v1"
        or receipt.get("receipt_status") != "complete"
        or receipt.get("finalized") is not True
        or receipt.get("status") != "passed"
        or receipt.get("temporal_status") != "verified"
        or receipt.get("capture_mode") != "eod_research"
        or receipt.get("research_only") is not True
        or receipt.get("natural_authority") is not False
    ):
        raise ValueError("capture receipt is not a completed verified research capture")
    run_id = receipt.get("run_id")
    context_hash = receipt.get("capture_context_hash")
    evidence = receipt.get("evidence")
    event_count = evidence.get("persisted_unique_event_count") if isinstance(evidence, dict) else None
    if event_count is None and isinstance(evidence, dict):
        event_count = evidence.get("events_seen")
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("capture receipt run_id is missing")
    if not isinstance(context_hash, str) or len(context_hash) != 71 or not context_hash.startswith("sha256:"):
        raise ValueError("capture receipt capture_context_hash is malformed")
    if type(event_count) is not int or event_count <= 0:
        raise ValueError("capture receipt events_seen is invalid")
    snapshot = receipt.get("snapshot")
    if (
        not isinstance(snapshot, dict)
        or snapshot.get("status") != "passed"
        or not isinstance(snapshot.get("snapshot_id"), str)
        or not snapshot.get("snapshot_id")
        or not isinstance(snapshot.get("snapshot_hash"), str)
    ):
        raise ValueError("capture receipt snapshot identity is incomplete")
    return day, context_hash, event_count


def _reference(role: str, path: Path) -> dict[str, Any]:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "role": role,
        "path": str(path.resolve()),
        "sha256": "sha256:" + digest.hexdigest(),
        "bytes": path.stat().st_size,
    }


def build_natural_operation_day_bundle(
    capture_receipt_path: str | Path,
    source_db_path: str | Path,
    *,
    authorized_roots: Iterable[str | Path],
    artifact_references: Mapping[str, str | Path] | None = None,
) -> dict[str, Any]:
    """Bind a completed scheduled capture receipt to its exact saved event rows.

    All database access uses ``mode=ro`` plus ``query_only``.  The returned
    bundle is a diagnostic input; it grants no Gate, review, or scheduler credit.
    """

    roots = tuple(Path(root).expanduser().resolve(strict=False) for root in authorized_roots)
    if not roots or any(not root.is_dir() for root in roots):
        raise ValueError("authorized_roots must contain existing directories")

    def contained(value: str | Path, label: str) -> Path:
        candidate = Path(value).expanduser().resolve(strict=False)
        if not candidate.is_file() or not any(candidate == root or root in candidate.parents for root in roots):
            raise ValueError(f"{label} escapes authorized roots or is not a file")
        return candidate

    receipt_path = contained(capture_receipt_path, "capture receipt")
    database_path = contained(source_db_path, "source database")
    receipt = _load_json(receipt_path, label="capture receipt")
    decision_day, capture_hash, expected_count = _verify_capture_receipt(receipt)
    receipt_context = {
        key: receipt.get(key)
        for key in (
            "decision_at",
            "as_of",
            "captured_at",
            "capture_mode",
            "temporal_status",
            "research_only",
            "preopen_authority",
            "natural_authority",
            "source_availability_preserved",
            "source_availability_policy",
            "capture_context_hash",
            "capture_context_identity_hash",
        )
    }
    if not capture_context_is_valid(receipt_context):
        raise ValueError("capture receipt temporal context hashes are invalid")
    if receipt_context.get("as_of") != decision_day:
        raise ValueError("capture receipt as_of does not match decision date")
    declared_db_path = receipt.get("db_path")
    if isinstance(declared_db_path, str) and declared_db_path.strip():
        if Path(declared_db_path).resolve(strict=False) != database_path:
            raise ValueError("capture receipt database path does not match the selected source database")
        database_binding_status = "verified_by_capture_receipt"
    elif declared_db_path is None or declared_db_path == "":
        # Some scheduled v1 receipts deliberately omit the absolute SQLite path.
        # Keep the explicitly selected, authorized DB usable for read-only rowset
        # verification, but preserve the missing receipt attestation as a gap.
        database_binding_status = "capture_receipt_did_not_attest_database_path"
    else:
        raise ValueError("capture receipt database path is malformed")
    expected_context_identity_hash = receipt.get("capture_context_identity_hash")
    if not isinstance(expected_context_identity_hash, str) or len(expected_context_identity_hash) != 71:
        raise ValueError("capture receipt capture_context_identity_hash is malformed")
    evidence_receipt = receipt.get("evidence")
    snapshot_receipt = receipt.get("snapshot")
    if not isinstance(evidence_receipt, dict) or not isinstance(snapshot_receipt, dict):
        raise ValueError("capture receipt evidence or snapshot identity is missing")
    for label, step in (("evidence", evidence_receipt), ("snapshot", snapshot_receipt)):
        persisted_context = step.get("persisted_capture_context")
        if (
            not isinstance(persisted_context, dict)
            or not capture_context_is_valid(persisted_context)
            or persisted_context.get("capture_context_identity_hash") != expected_context_identity_hash
        ):
            raise ValueError(f"capture receipt {label} persisted context does not match temporal identity")

    with closing(connect_read_only_sqlite(database_path)) as conn:
        conn.row_factory = sqlite3.Row
        query_only = int(conn.execute("PRAGMA query_only").fetchone()[0])
        if query_only != 1:
            raise ValueError("source database connection is not query_only")
        conn.execute("BEGIN")
        before_pin = _file_pin(database_path)
        before_version = int(conn.execute("PRAGMA data_version").fetchone()[0])
        available_columns = {
            str(row[1]) for row in conn.execute("PRAGMA table_info(evidence_events)").fetchall()
        }
        if not set(_EVENT_COLUMNS).issubset(available_columns):
            raise ValueError("source database evidence_events schema is incomplete")
        selected_columns = ", ".join(f'"{column}"' for column in _EVENT_COLUMNS)
        rows = conn.execute(
            f"SELECT {selected_columns} FROM evidence_events WHERE decision_date = ? ORDER BY event_id",
            (decision_day,),
        ).fetchall()
        events: list[dict[str, Any]] = []
        event_capture_hashes: set[str] = set()
        for row in rows:
            try:
                metadata = json.loads(str(row["metadata_json"] or "{}"))
            except json.JSONDecodeError:
                continue
            capture_context = metadata.get("capture_context") if isinstance(metadata, dict) else None
            if (
                not isinstance(capture_context, dict)
                or capture_context.get("capture_context_identity_hash") != expected_context_identity_hash
            ):
                continue
            if not capture_context_is_valid(capture_context):
                raise ValueError("saved event capture context hash is invalid")
            event_capture_hashes.add(str(capture_context.get("capture_context_hash") or ""))
            if (
                capture_context.get("temporal_status") != "verified"
                or capture_context.get("capture_mode") != "eod_research"
                or capture_context.get("research_only") is not True
                or capture_context.get("natural_authority") is not False
                or capture_context.get("as_of") != decision_day
                or str(row["decision_date"]) != decision_day
                or str(row["event_date"]) != decision_day
                or str(row["available_date"]) != decision_day
                or str(row["as_of_date"]) != decision_day
            ):
                raise ValueError("saved event temporal identity does not match the natural operation day")
            event = {column: row[column] for column in _EVENT_COLUMNS if column != "metadata_json"}
            event["metadata"] = metadata
            event["temporal_status"] = "verified"
            events.append(event)

        event_hashes = [str(event["event_hash"]) for event in events]
        rowset_hash = _digest_json(events)
        after_pin = _file_pin(database_path)
        after_version = int(conn.execute("PRAGMA data_version").fetchone()[0])
        after_fingerprint = _fingerprint(database_path, conn, event_hashes)
        before_fingerprint = _digest_json(
            {
                "file": _content_file_pin(before_pin),
                "schema_version": int(conn.execute("PRAGMA schema_version").fetchone()[0]),
                "page_count": int(conn.execute("PRAGMA page_count").fetchone()[0]),
                "data_version": before_version,
                "event_hashes": event_hashes,
            }
        )
        conn.rollback()

    if (
        _content_file_pin(before_pin) != _content_file_pin(after_pin)
        or before_version != after_version
        or before_fingerprint != after_fingerprint
    ):
        raise ValueError("source database changed during read-only event capture")
    if len(events) != expected_count:
        raise ValueError("saved event row count does not match the scheduled capture receipt")
    event_ids = [str(event["event_id"]) for event in events]
    if len(set(event_ids)) != len(event_ids) or not event_ids:
        raise ValueError("saved event IDs are empty or duplicated")
    identity_manifest = [
        {"event_id": str(event["event_id"]), "event_hash": str(event["event_hash"])}
        for event in events
    ]
    identity_manifest_hash = _digest_json(identity_manifest)
    receipt_manifest_hash = evidence_receipt.get("persisted_event_identity_manifest_sha256")
    manifest_attested = isinstance(receipt_manifest_hash, str)
    if manifest_attested and receipt_manifest_hash != identity_manifest_hash:
        raise ValueError("saved event identities do not match the capture receipt manifest")

    recommendation_rows = [event for event in events if event.get("source_type") == "recommendation_result"]
    result_ids = {str(event.get("source_id") or "") for event in recommendation_rows}
    source_snapshot_ids = {str(event.get("source_snapshot_id") or "") for event in recommendation_rows}
    identity_match = bool(recommendation_rows) and len(result_ids) == 1 and result_ids == source_snapshot_ids and "" not in result_ids
    result_id = next(iter(result_ids)) if identity_match else None

    refs = [_reference("decision_evidence_capture_receipt", receipt_path)]
    for role, raw_path in sorted((artifact_references or {}).items()):
        if not isinstance(role, str) or not role.strip() or role == "decision_evidence_capture_receipt":
            raise ValueError("artifact reference roles must be non-empty and unique")
        refs.append(_reference(role, contained(raw_path, f"artifact reference {role}")))

    return {
        "schema_version": NATURAL_BUNDLE_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "decision_date": decision_day,
        "natural_capture": {
            "snapshot_status": "passed",
            "result_source_snapshot_identity_match": identity_match,
            "result_id": result_id,
            "evidence_event_count": len(events),
            "event_rowset_sha256": rowset_hash,
            "event_identity_manifest_sha256": identity_manifest_hash,
            "event_identity_manifest_attested_by_receipt": manifest_attested,
            "events": events,
            "capture_run_id": receipt["run_id"],
            "capture_context_hash": capture_hash,
            "capture_context_identity_hash": expected_context_identity_hash,
            "event_capture_context_hashes": sorted(event_capture_hashes),
            "event_attempt_binding": "semantic_context; event rows may predate this idempotent capture attempt",
            "temporal_status": "verified",
            "research_only": True,
            "natural_authority": False,
            "data_quality_counts": {
                quality: sum(1 for event in events if event.get("data_quality") == quality)
                for quality in sorted({str(event.get("data_quality") or "missing") for event in events})
            },
        },
        "artifact_references": refs,
        "source_db_readback": {
            "mode": "sqlite mode=ro + query_only",
            "query_only": True,
            "source_db_path": str(database_path),
            "database_binding_status": database_binding_status,
            "file_pins_before": before_pin,
            "file_pins_after": after_pin,
            "file_set_fingerprint_before": before_fingerprint,
            "file_set_fingerprint_after": after_fingerprint,
            "event_rowset_sha256": rowset_hash,
            "event_row_count": len(events),
            "capture_run_id": receipt["run_id"],
        },
        "credit": {
            "formal_evidence_credit_allowed": False,
            "production_scheduler_allowed": False,
            "owner_reviewed": False,
        },
    }


def write_natural_operation_day_bundle(bundle: Mapping[str, Any], output_path: str | Path) -> Path:
    output = Path(output_path).expanduser().resolve(strict=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(dict(bundle), handle, ensure_ascii=False, sort_keys=True, indent=2)
        handle.write("\n")
    return output
