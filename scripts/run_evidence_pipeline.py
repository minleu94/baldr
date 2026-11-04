from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_module.evidence_pipeline_runner import EvidencePipelineRunner, write_pipeline_report
from app_module.evidence_pipeline_runner_dtos import EvidencePipelineRunRequest
from app_module.forward_outcome_context import resolve_canonical_evidence_release_root
from app_module.paper_decision_desk_evidence_source import PaperDecisionDeskEvidenceSource
from app_module.saved_recommendation_queries import (
    build_recommendation_execution_queries,
    canonical_scheduled_decision_date,
)
from app_module.weekly_review_history_source import is_production_like_weekly_db_path
from data_module.config import TWStockConfig
from data_module.ml_storage_capacity import (
    acquire_heavy_chain_reservation,
    heavy_chain_lock_path,
    release_heavy_chain_reservation,
)
from runtime.sqlite_file_set_fingerprint import (
    SQLITE_FILE_SET_FINGERPRINT_METHOD,
    fingerprint_sqlite_file_set,
)
from scripts.scheduled.daily_operations_receipt import code_version


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the manual evidence pipeline dry-run.")
    parser.add_argument("--decision-date", required=True)
    parser.add_argument("--start-date")
    parser.add_argument("--end-date")
    parser.add_argument("--db-path")
    parser.add_argument("--sources", default="all")
    parser.add_argument("--result-id")
    parser.add_argument("--symbol")
    parser.add_argument("--windows", default="5,10,20,60")
    parser.add_argument("--group-by", default="event_type")
    parser.add_argument("--window", type=int, default=20)
    parser.add_argument("--min-sample-size", type=int, default=10)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--dry-run", action="store_true", help="Force dry-run. This is also the default.")
    parser.add_argument("--confirm", action="store_true", help="Write to the explicit working-copy DB.")
    parser.add_argument("--skip-snapshot", action="store_true")
    parser.add_argument("--skip-capture", action="store_true")
    parser.add_argument("--skip-outcomes", action="store_true")
    parser.add_argument("--skip-summary", action="store_true")
    parser.add_argument("--json-output", action="store_true", help="Emit JSON summary. JSON is the default.")
    parser.add_argument("--report-output")
    parser.add_argument("--runbook-artifact-output")
    parser.add_argument("--runbook-period-start")
    parser.add_argument("--runbook-period-end")
    parser.add_argument("--allow-production-db-confirm", action="store_true")
    parser.add_argument("--data-root")
    parser.add_argument("--output-root")
    parser.add_argument(
        "--market-quote-custody-root",
        help=(
            "read-only root containing scheduled/daily_price_source_custody; "
            "defaults to --recommendation-source-root when provided, otherwise --output-root"
        ),
    )
    parser.add_argument(
        "--recommendation-source-root",
        help="read-only canonical output root for saved recommendation artifacts; defaults to --output-root",
    )
    parser.add_argument(
        "--paper-evidence-operation-root",
        help=(
            "explicit isolated Paper operation root for scheduled evidence; "
            "when supplied, its snapshot DB/status are read-only"
        ),
    )
    parser.add_argument(
        "--paper-evidence-source-root",
        help="read-only Paper state/status root, separated from this run's operation/output root",
    )
    parser.add_argument(
        "--paper-evidence-health-baseline",
        help="explicit position-health baseline JSON used by scheduled evidence",
    )
    parser.add_argument(
        "--paper-evidence-status-path",
        help="optional explicit isolated Paper daily status JSON",
    )
    return parser


def _config_from_args(args: argparse.Namespace) -> TWStockConfig:
    kwargs: dict[str, Any] = {}
    if args.data_root:
        kwargs["data_root"] = Path(args.data_root)
    if args.output_root:
        kwargs["output_root"] = Path(args.output_root)
    config = TWStockConfig(**kwargs)
    if args.db_path:
        config.db_file = Path(args.db_path)
        config.db_file.parent.mkdir(parents=True, exist_ok=True)
    return config


def _tuple_csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in str(value or "").split(",") if item.strip())


def _windows(value: str) -> tuple[int, ...]:
    return tuple(int(item.strip()) for item in str(value or "").split(",") if item.strip())


def _canonical_period(value: str, field: str) -> str:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be a canonical YYYY-MM-DD date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be a canonical YYYY-MM-DD date")
    return value


def _write_manual_runbook_artifact(
    output_path: str | Path,
    *,
    period_start: str,
    period_end: str,
    summary: Any,
    config: TWStockConfig,
    db_path: Path,
    fingerprint_before: dict[str, Any],
    fingerprint_after: dict[str, Any],
    recommendation_source_root: Path,
    recommendation_result: Any,
) -> Path:
    """Persist a period-bound manual dry-run envelope, without crediting its result."""
    decision_date = _canonical_period(str(summary.decision_date), "decision_date")
    if not period_start <= decision_date <= period_end:
        raise ValueError("decision_date must be inside the Runbook period")
    resolved_db = db_path.expanduser().resolve(strict=False)
    if not resolved_db.is_file():
        raise ValueError("Runbook manual dry-run working-copy database must already exist")
    if resolved_db != Path(summary.db_path).expanduser().resolve(strict=False):
        raise ValueError("pipeline summary DB path does not match the explicit working-copy path")
    if is_production_like_weekly_db_path(resolved_db, config):
        raise ValueError("Runbook manual dry-run requires a non-production working-copy database")
    stable = fingerprint_before.get("sha256") == fingerprint_after.get("sha256")
    result_id = str(recommendation_result.result_id)
    result_date = canonical_scheduled_decision_date(recommendation_result)
    if result_date != decision_date:
        raise ValueError("recommendation result decision date does not match the manual dry-run")

    output = Path(output_path).expanduser().resolve(strict=False)
    protected = {
        resolved_db,
        *(Path(f"{resolved_db}{suffix}") for suffix in ("-journal", "-wal", "-shm")),
    }
    if output in protected:
        raise ValueError("Runbook artifact output must be separate from the working-copy SQLite file set")
    if not output.parent.is_dir():
        raise ValueError("Runbook artifact output parent must already exist")
    payload = {
        "schema_version": "baldr-weekly-runbook-artifact.v1",
        "artifact_role": "manual_pipeline_dry_run",
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "period_start": period_start,
        "period_end": period_end,
        "execution": {
            "invocation_mode": "manual",
            "invocation_id": f"manual-epr-{uuid4().hex}",
            "execution_started": True,
            "started_at": summary.started_at,
            "completed_at": summary.finished_at,
            "pipeline_run_id": summary.run_id,
            "pipeline_cli_sha256": code_version(Path(__file__).resolve()),
            # This is the CLI's process result (artifact production succeeded),
            # separate from the business status inside the pipeline summary.
            "producer_command_exit_code": 0,
        },
        "database_identity": {
            "role": "working_copy",
            "path": str(resolved_db),
            "fingerprint_method": SQLITE_FILE_SET_FINGERPRINT_METHOD,
            "fingerprint_before": fingerprint_before.get("sha256"),
            "fingerprint_after": fingerprint_after.get("sha256"),
            "stable": stable,
        },
        "source_identity": {
            "recommendation_source_root": str(recommendation_source_root.expanduser().resolve()),
            "recommendation_result_id": result_id,
            "recommendation_decision_date": result_date,
            "recommendation_payload_sha256": str(recommendation_result.payload_hash),
            "recommendation_artifact_location": str(recommendation_result.artifact_location),
            "recommendation_raw_artifact_sha256": str(recommendation_result.raw_artifact_sha256),
            "recommendation_integrity_basis": str(recommendation_result.integrity_basis),
        },
        "safety": {
            "dry_run": bool(summary.dry_run),
            "confirm": bool(summary.confirm),
            "writes_evidence_db": False,
            "source_db_changed": not stable,
            "production_scheduler_allowed": False,
        },
        "pipeline_summary": summary.to_dict(),
        "business_result": {
            "status": str(summary.overall_status),
            "blocking_gaps": list(summary.blocking_gaps),
            "warnings_count": int(summary.warnings_count),
            "errors_count": int(summary.errors_count),
        },
    }
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.dry_run and args.confirm:
        parser.error("--dry-run and --confirm are mutually exclusive")
    dry_run = bool(args.dry_run or not args.confirm)
    runbook_period_start = None
    runbook_period_end = None
    if args.runbook_artifact_output:
        if not dry_run or args.confirm:
            parser.error("--runbook-artifact-output requires dry-run mode")
        if not args.db_path or not args.result_id or not args.recommendation_source_root:
            parser.error(
                "Runbook artifact requires explicit --db-path, --result-id, "
                "and --recommendation-source-root"
            )
        if not args.runbook_period_start or not args.runbook_period_end:
            parser.error("Runbook artifact requires --runbook-period-start and --runbook-period-end")
        try:
            runbook_period_start = _canonical_period(args.runbook_period_start, "runbook-period-start")
            runbook_period_end = _canonical_period(args.runbook_period_end, "runbook-period-end")
            if runbook_period_start > runbook_period_end:
                raise ValueError("Runbook period start must not be later than end")
            decision_date = _canonical_period(args.decision_date, "decision-date")
            if not runbook_period_start <= decision_date <= runbook_period_end:
                raise ValueError("decision-date must be inside the Runbook period")
        except ValueError as exc:
            parser.error(str(exc))
    config = _config_from_args(args)
    request = EvidencePipelineRunRequest(
        decision_date=args.decision_date,
        start_date=args.start_date,
        end_date=args.end_date,
        db_path=args.db_path,
        sources=_tuple_csv(args.sources),
        result_id=args.result_id,
        symbol=args.symbol,
        windows=_windows(args.windows),
        group_by=args.group_by,
        window=args.window,
        min_sample_size=args.min_sample_size,
        limit=args.limit,
        dry_run=dry_run,
        confirm=bool(args.confirm),
        skip_snapshot=bool(args.skip_snapshot),
        skip_capture=bool(args.skip_capture),
        skip_outcomes=bool(args.skip_outcomes),
        skip_summary=bool(args.skip_summary),
        report_output=args.report_output,
        allow_production_db_confirm=bool(args.allow_production_db_confirm),
    )
    reservation = None
    if args.confirm:
        print("WARNING: confirm mode writes only to the explicit --db-path.", file=sys.stderr)
    try:
        if args.confirm and not dry_run:
            canonical_config = TWStockConfig()
            release_root = resolve_canonical_evidence_release_root(
                canonical_config=canonical_config,
                db_path=config.db_file,
            )
            if release_root is not None:
                lock_path = heavy_chain_lock_path(release_root)
                reservation = acquire_heavy_chain_reservation(lock_path)
                if reservation is None:
                    print(
                        json.dumps(
                            {
                                "status": "blocked_writer_busy",
                                "db_path": str(config.db_file),
                                "lock_path": str(lock_path),
                            },
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                        file=sys.stderr,
                    )
                    return 2
        paper_source = None
        recommendation_queries = None
        if args.recommendation_source_root:
            recommendation_queries = build_recommendation_execution_queries(
                SimpleNamespace(output_root=Path(args.recommendation_source_root))
            )
        paper_source_root = args.paper_evidence_source_root or args.paper_evidence_operation_root
        if bool(paper_source_root) != bool(args.paper_evidence_health_baseline):
            parser.error(
                "a Paper evidence source root and "
                "--paper-evidence-health-baseline must be supplied together"
            )
        if args.paper_evidence_source_root and args.paper_evidence_operation_root:
            parser.error("--paper-evidence-source-root and --paper-evidence-operation-root are mutually exclusive")
        if paper_source_root and args.paper_evidence_health_baseline:
            source_root = Path(paper_source_root).resolve()
            paper_source = PaperDecisionDeskEvidenceSource(
                state_db_path=source_root / "paper_portfolio" / "paper_portfolio.sqlite",
                status_path=(
                    Path(args.paper_evidence_status_path).resolve()
                    if args.paper_evidence_status_path
                    else source_root
                    / "scheduled"
                    / "paper_portfolio_daily"
                    / "latest_status.json"
                ),
                health_baseline_path=Path(args.paper_evidence_health_baseline).resolve(),
            )
        fingerprint_before = (
            fingerprint_sqlite_file_set(Path(config.db_file))
            if args.runbook_artifact_output
            else None
        )
        summary = EvidencePipelineRunner(
            config,
            db_path=args.db_path,
            paper_evidence_source=paper_source,
            recommendation_queries=recommendation_queries,
            market_quote_custody_root=(
                args.market_quote_custody_root
                or args.recommendation_source_root
                or None
            ),
        ).run(request)
        if args.runbook_artifact_output:
            fingerprint_after = fingerprint_sqlite_file_set(Path(config.db_file))
            recommendation_result = recommendation_queries.get(args.result_id)
            if recommendation_result is None:
                raise ValueError("manual Runbook recommendation result could not be resolved")
            artifact_path = _write_manual_runbook_artifact(
                args.runbook_artifact_output,
                period_start=str(runbook_period_start),
                period_end=str(runbook_period_end),
                summary=summary,
                config=config,
                db_path=Path(config.db_file),
                fingerprint_before=fingerprint_before or {},
                fingerprint_after=fingerprint_after,
                recommendation_source_root=Path(args.recommendation_source_root),
                recommendation_result=recommendation_result,
            )
            print(f"runbook_artifact_path={artifact_path}", file=sys.stderr)
    except ValueError as exc:
        parser.error(str(exc))
    finally:
        release_heavy_chain_reservation(reservation)
    print(json.dumps(summary.to_dict(), ensure_ascii=True, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
