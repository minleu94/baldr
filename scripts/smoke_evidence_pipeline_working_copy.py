from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_module.evidence_pipeline_runner import EvidencePipelineRunner, write_pipeline_report
from app_module.evidence_pipeline_runner_dtos import EvidencePipelineRunRequest
from app_module.saved_recommendation_queries import build_recommendation_execution_queries
from data_module.config import TWStockConfig
from app_module.sqlite_read_only import connect_read_only_sqlite
from runtime.sqlite_file_set_fingerprint import (
    SQLITE_FILE_SET_FINGERPRINT_METHOD,
    fingerprint_sqlite_file_set,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run evidence pipeline confirm smoke on a DB working copy.")
    parser.add_argument("--source-db-path", required=True)
    parser.add_argument("--working-copy-db-path", required=True)
    parser.add_argument("--decision-date", required=True)
    parser.add_argument("--start-date")
    parser.add_argument("--end-date")
    parser.add_argument("--sources", default="all")
    parser.add_argument("--windows", default="5,10,20,60")
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--report-output")
    parser.add_argument("--receipt-output")
    parser.add_argument("--json-output", action="store_true")
    parser.add_argument("--keep-working-copy", action="store_true")
    parser.add_argument("--data-root")
    parser.add_argument("--output-root")
    parser.add_argument(
        "--recommendation-source-root",
        help="read-only canonical output root used to resolve saved recommendation runs",
    )
    return parser


def _config_from_args(args: argparse.Namespace, db_path: Path) -> TWStockConfig:
    kwargs: dict[str, Any] = {}
    if args.data_root:
        kwargs["data_root"] = Path(args.data_root)
    if args.output_root:
        kwargs["output_root"] = Path(args.output_root)
    config = TWStockConfig(**kwargs)
    config.db_file = db_path
    config.db_file.parent.mkdir(parents=True, exist_ok=True)
    return config


def _tuple_csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in str(value or "").split(",") if item.strip())


def _windows(value: str) -> tuple[int, ...]:
    return tuple(int(item.strip()) for item in str(value or "").split(",") if item.strip())


def _production_db_path() -> Path:
    return (Path(os.environ.get("DATA_ROOT", "F:/Min/Python/Project/FA_Data")) / "sqlite" / "twstock.db").resolve()


def _is_production_like(path: Path) -> bool:
    return path.resolve() == _production_db_path()


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _paths_overlap(left: Path, right: Path) -> bool:
    return _is_relative_to(left, right) or _is_relative_to(right, left)


def _prepare_working_copy(source_db: Path, working_copy: Path) -> None:
    if source_db.resolve() == working_copy.resolve():
        raise ValueError("working-copy DB must differ from source DB")
    if _is_production_like(working_copy):
        raise ValueError("working-copy DB must not be the production DB path")
    if not source_db.exists():
        raise ValueError(f"source DB not found: {source_db}")
    if not working_copy.exists():
        working_copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_db, working_copy)


def _table_count(db_path: Path, table_name: str) -> int:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,)).fetchone()
        if row is None:
            return 0
        return int(conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0])


def _quote_sqlite_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _table_rowset_signature(
    db_path: Path,
    table_name: str,
    *,
    excluded_columns: tuple[str, ...] = (),
) -> dict[str, Any]:
    """以唯讀連線串流計算證據表完整列內容指紋。"""
    if table_name not in {"evidence_events", "evidence_outcomes"}:
        raise ValueError(f"unsupported evidence table: {table_name}")
    digest = sha256()
    with connect_read_only_sqlite(db_path) as conn:
        conn.execute("BEGIN")
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        if exists is None:
            digest.update(b"missing-table\0")
            return {"row_count": 0, "sha256": digest.hexdigest()}
        schema = list(conn.execute(f"PRAGMA table_info({table_name})"))
        all_columns = [str(row[1]) for row in schema]
        missing_exclusions = set(excluded_columns) - set(all_columns)
        if missing_exclusions:
            raise ValueError(f"excluded columns are absent from {table_name}: {sorted(missing_exclusions)}")
        columns = [column for column in all_columns if column not in set(excluded_columns)]
        primary_key = [
            str(row[1])
            for row in sorted(
                (row for row in schema if int(row[5]) > 0),
                key=lambda row: int(row[5]),
            )
        ]
        if not columns or not primary_key:
            raise ValueError(f"evidence table lacks a stable primary key: {table_name}")
        header = json.dumps(
            {"table": table_name, "columns": columns, "primary_key": primary_key},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        digest.update(len(header).to_bytes(8, "big"))
        digest.update(header)
        primary_key_indexes = [columns.index(column) for column in primary_key]
        order_by = ", ".join(_quote_sqlite_identifier(column) for column in primary_key)
        row_count = 0
        quoted_table = _quote_sqlite_identifier(table_name)
        selected_columns = ", ".join(_quote_sqlite_identifier(column) for column in columns)
        for row in conn.execute(f"SELECT {selected_columns} FROM {quoted_table} ORDER BY {order_by}"):
            if any(row[index] is None for index in primary_key_indexes):
                raise ValueError(f"evidence table has NULL primary-key data: {table_name}")
            typed_values: list[list[Any]] = []
            for value in row:
                if value is None:
                    typed_values.append(["null", None])
                elif isinstance(value, bytes):
                    typed_values.append(["blob", base64.b64encode(value).decode("ascii")])
                elif isinstance(value, int):
                    typed_values.append(["integer", str(value)])
                elif isinstance(value, float):
                    typed_values.append(["real", value.hex()])
                else:
                    typed_values.append(["text", str(value)])
            encoded = json.dumps(typed_values, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
            row_count += 1
    return {"row_count": row_count, "sha256": digest.hexdigest()}


def _report_path(base: Path | None, run_number: int) -> str | None:
    if base is None:
        return None
    suffix = base.suffix or ".md"
    return str(base.with_name(f"{base.stem}_run_{run_number}{suffix}"))


def _write_receipt(payload: dict[str, Any], path: Path) -> Path:
    """Create a receipt at a new path; never replace an existing artifact."""
    output = path.expanduser().resolve(strict=False)
    if not output.parent.is_dir():
        raise ValueError("receipt output parent must already exist")
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    created = False
    try:
        with output.open("x", encoding="utf-8", newline="\n") as handle:
            created = True
            handle.write(serialized)
            handle.flush()
    except FileExistsError as exc:
        raise ValueError("receipt output already exists; choose a new file") from exc
    except Exception:
        if created and output.exists():
            output.unlink()
        raise
    return output


def run_working_copy_smoke(args: argparse.Namespace) -> dict[str, Any]:
    source_db = Path(args.source_db_path)
    working_copy = Path(args.working_copy_db_path)
    repeat = max(2, int(args.repeat or 2))
    start_date = str(args.start_date or "").strip()
    end_date = str(args.end_date or "").strip()
    if bool(start_date) != bool(end_date):
        raise ValueError("--start-date and --end-date must be provided together")
    if args.receipt_output:
        if not start_date or not end_date:
            raise ValueError("--receipt-output requires explicit --start-date and --end-date")
        try:
            canonical_start = datetime.strptime(start_date, "%Y-%m-%d").date().isoformat()
            canonical_end = datetime.strptime(end_date, "%Y-%m-%d").date().isoformat()
        except ValueError as exc:
            raise ValueError("receipt period dates must use canonical YYYY-MM-DD") from exc
        if canonical_start != start_date or canonical_end != end_date:
            raise ValueError("receipt period dates must use canonical YYYY-MM-DD")
        if canonical_start > canonical_end:
            raise ValueError("--start-date must not be after --end-date")
    source_db_resolved = source_db.expanduser().resolve(strict=False)
    working_copy_resolved = working_copy.expanduser().resolve(strict=False)
    _prepare_working_copy(source_db, working_copy)
    source_fingerprint_before = fingerprint_sqlite_file_set(source_db)
    working_copy_fingerprint_before = fingerprint_sqlite_file_set(working_copy)
    config = _config_from_args(args, working_copy)
    report_base = Path(args.report_output) if args.report_output else None
    recommendation_queries = None
    recommendation_source_root = None
    if args.recommendation_source_root:
        recommendation_source_root = Path(args.recommendation_source_root).expanduser().resolve()
        scratch_output_root = config.output_root.expanduser().resolve()
        working_copy_parent = working_copy_resolved.parent
        if _paths_overlap(recommendation_source_root, scratch_output_root):
            raise ValueError("recommendation source root must be separate from smoke output root")
        if _paths_overlap(recommendation_source_root, working_copy_parent):
            raise ValueError("recommendation source root must be separate from working-copy storage")
        recommendation_queries = build_recommendation_execution_queries(
            config,
            runs_dir=recommendation_source_root / "recommendation" / "runs",
        )

    event_before = _table_count(working_copy, "evidence_events")
    outcome_before = _table_count(working_copy, "evidence_outcomes")
    run_summaries = []
    event_counts = []
    outcome_counts = []
    event_signatures: list[dict[str, Any]] = []
    outcome_signatures: list[dict[str, Any]] = []
    outcome_semantic_signatures: list[dict[str, Any]] = []
    report_paths: list[str] = []
    smoke_invocation_at = datetime.now(timezone.utc).replace(microsecond=0)

    for index in range(1, repeat + 1):
        per_run_report = _report_path(report_base, index)
        request = EvidencePipelineRunRequest(
            decision_date=args.decision_date,
            start_date=args.start_date,
            end_date=args.end_date,
            db_path=str(working_copy),
            sources=_tuple_csv(args.sources),
            windows=_windows(args.windows),
            dry_run=False,
            confirm=True,
            # Reuse the snapshot persisted by the first run. Rebuilding a
            # decision snapshot on each repeat changes its identity and tests
            # snapshot production, not retry idempotency for the same input.
            skip_snapshot=index > 1,
            report_output=per_run_report,
        )
        summary = EvidencePipelineRunner(
            config,
            db_path=working_copy,
            recommendation_queries=recommendation_queries,
            clock=lambda: smoke_invocation_at,
        ).run(request)
        run_summaries.append(summary.to_dict())
        if per_run_report:
            report_paths.append(per_run_report)
        event_signature = _table_rowset_signature(working_copy, "evidence_events")
        outcome_signature = _table_rowset_signature(working_copy, "evidence_outcomes")
        outcome_semantic_signature = _table_rowset_signature(
            working_copy,
            "evidence_outcomes",
            excluded_columns=("calculated_at",),
        )
        event_signatures.append(event_signature)
        outcome_signatures.append(outcome_signature)
        outcome_semantic_signatures.append(outcome_semantic_signature)
        event_counts.append(int(event_signature["row_count"]))
        outcome_counts.append(int(outcome_signature["row_count"]))

    first_events = event_counts[0] if event_counts else event_before
    second_events = event_counts[1] if len(event_counts) > 1 else first_events
    first_outcomes = outcome_counts[0] if outcome_counts else outcome_before
    second_outcomes = outcome_counts[1] if len(outcome_counts) > 1 else first_outcomes
    first_event_signature = event_signatures[0] if event_signatures else {"row_count": event_before, "sha256": None}
    second_event_signature = event_signatures[1] if len(event_signatures) > 1 else first_event_signature
    first_outcome_signature = outcome_signatures[0] if outcome_signatures else {"row_count": outcome_before, "sha256": None}
    second_outcome_signature = outcome_signatures[1] if len(outcome_signatures) > 1 else first_outcome_signature
    blocking_gaps = sorted({gap for item in run_summaries for gap in item.get("blocking_gaps", [])})
    duplicate_events_detected = any(
        later > earlier for earlier, later in zip(event_counts, event_counts[1:])
    )
    event_rows_stable = len(set(event_counts)) <= 1 and len(
        {signature["sha256"] for signature in event_signatures}
    ) <= 1
    outcome_rows_stable = len(set(outcome_counts)) <= 1 and len(
        {signature["sha256"] for signature in outcome_semantic_signatures}
    ) <= 1
    source_fingerprint_after = fingerprint_sqlite_file_set(source_db)
    source_stable = source_fingerprint_before == source_fingerprint_after
    idempotency_check = {
        "passed": (
            not duplicate_events_detected
            and event_rows_stable
            and outcome_rows_stable
            and source_stable
        ),
        "events_stable_after_run_2": len(event_counts) > 1 and event_counts[1] == event_counts[0],
        "outcomes_stable_after_run_2": len(outcome_counts) > 1 and outcome_counts[1] == outcome_counts[0],
        "events_content_stable_after_run_2": len(event_signatures) > 1 and event_signatures[1]["sha256"] == event_signatures[0]["sha256"],
        "outcomes_content_stable_after_run_2": len(outcome_signatures) > 1 and outcome_signatures[1]["sha256"] == outcome_signatures[0]["sha256"],
        "outcomes_semantic_content_stable_after_run_2": len(outcome_semantic_signatures) > 1 and outcome_semantic_signatures[1]["sha256"] == outcome_semantic_signatures[0]["sha256"],
        "events_stable_across_repeats": event_rows_stable,
        "outcomes_stable_across_repeats": outcome_rows_stable,
        "source_identity_stable": source_stable,
    }
    readiness = run_summaries[-1].get("scheduler_readiness_after", "not_ready") if run_summaries else "not_ready"
    payload = {
        "working_copy_db_path": str(working_copy),
        "source_db_path": str(source_db),
        "decision_date": args.decision_date,
        "repeat_count": repeat,
        "run_summaries": run_summaries,
        "idempotency_check": idempotency_check,
        "event_count_before": event_before,
        "event_count_after_run_1": first_events,
        "event_count_after_run_2": second_events,
        "duplicate_events_detected": duplicate_events_detected,
        "outcome_count_before": outcome_before,
        "outcome_count_after_run_1": first_outcomes,
        "outcome_count_after_run_2": second_outcomes,
        "event_rowset_sha256_after_run_1": first_event_signature["sha256"],
        "event_rowset_sha256_after_run_2": second_event_signature["sha256"],
        "outcome_rowset_sha256_after_run_1": first_outcome_signature["sha256"],
        "outcome_rowset_sha256_after_run_2": second_outcome_signature["sha256"],
        "outcome_semantic_sha256_after_run_1": outcome_semantic_signatures[0]["sha256"] if outcome_semantic_signatures else None,
        "outcome_semantic_sha256_after_run_2": outcome_semantic_signatures[1]["sha256"] if len(outcome_semantic_signatures) > 1 else None,
        "repeat_input_policy": "fixed invocation time; first run captures a decision snapshot; later repeats reuse that persisted snapshot",
        "recommendation_source_root": str(recommendation_source_root) if recommendation_source_root else None,
        "readiness_after_smoke": readiness,
        "blocking_gaps": blocking_gaps,
        "report_paths": report_paths,
    }
    if report_base is not None:
        _write_smoke_report(payload, report_base)
        payload["report_paths"].append(str(report_base))
    working_copy_fingerprint_after = fingerprint_sqlite_file_set(working_copy)
    payload["runbook_artifact"] = {
        "schema_version": "baldr-weekly-runbook-artifact.v1",
        "artifact_role": "working_copy_smoke",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "period_start": start_date or None,
        "period_end": end_date or None,
        "decision_date": args.decision_date,
        "repeat_count": repeat,
        "idempotency_check": idempotency_check,
        "blocking_gaps": blocking_gaps,
        "source_db_path": str(source_db_resolved),
        "working_copy_db_path": str(working_copy_resolved),
        "fingerprint_method": SQLITE_FILE_SET_FINGERPRINT_METHOD,
        "source_fingerprint_before": source_fingerprint_before,
        "source_fingerprint_after": source_fingerprint_after,
        "source_identity_stable": source_stable,
        "working_copy_fingerprint_before": working_copy_fingerprint_before,
        "working_copy_fingerprint_after": working_copy_fingerprint_after,
        "source_write_performed": False,
        "working_copy_write_performed": True,
        "diagnostics": [] if source_stable else ["source_sqlite_file_set_changed_during_smoke"],
    }
    return payload


def _write_smoke_report(payload: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".json":
        path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
        return
    lines = [
        "# Evidence Pipeline Working-copy Smoke Report",
        "",
        "## Run Comparison",
        f"- repeat_count: {payload['repeat_count']}",
        f"- event_count_before: {payload['event_count_before']}",
        f"- event_count_after_run_1: {payload['event_count_after_run_1']}",
        f"- event_count_after_run_2: {payload['event_count_after_run_2']}",
        f"- outcome_count_before: {payload['outcome_count_before']}",
        f"- outcome_count_after_run_1: {payload['outcome_count_after_run_1']}",
        f"- outcome_count_after_run_2: {payload['outcome_count_after_run_2']}",
        f"- event_rowset_sha256_after_run_1: {payload['event_rowset_sha256_after_run_1']}",
        f"- event_rowset_sha256_after_run_2: {payload['event_rowset_sha256_after_run_2']}",
        f"- outcome_rowset_sha256_after_run_1: {payload['outcome_rowset_sha256_after_run_1']}",
        f"- outcome_rowset_sha256_after_run_2: {payload['outcome_rowset_sha256_after_run_2']}",
        f"- outcome_semantic_sha256_after_run_1: {payload['outcome_semantic_sha256_after_run_1']}",
        f"- outcome_semantic_sha256_after_run_2: {payload['outcome_semantic_sha256_after_run_2']}",
        f"- repeat_input_policy: {payload['repeat_input_policy']}",
        f"- recommendation_source_root: {payload['recommendation_source_root'] or 'config default'}",
        f"- idempotency_passed: {payload['idempotency_check']['passed']}",
        "",
        "## Blocking Gaps",
        *(f"- {gap}" for gap in payload["blocking_gaps"]),
        "",
        "## Evidence Boundary",
        "- This report is research evidence only.",
        "- Close-to-close forward return is not executable live performance.",
        "- No trading recommendation is produced.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        payload = run_working_copy_smoke(args)
        if args.receipt_output:
            receipt = dict(payload["runbook_artifact"])
            receipt.update(
                {key: value for key, value in payload.items() if key != "runbook_artifact"}
            )
            receipt["source_db_path"] = payload["runbook_artifact"]["source_db_path"]
            receipt["working_copy_db_path"] = payload["runbook_artifact"][
                "working_copy_db_path"
            ]
            receipt_path = _write_receipt(receipt, Path(args.receipt_output))
            raw = receipt_path.read_bytes()
            payload["receipt_path"] = str(receipt_path)
            payload["receipt_sha256"] = "sha256:" + sha256(raw).hexdigest()
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
