"""以 exact G6 source 組裝 current-observed 研究快照。"""

from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Mapping, TYPE_CHECKING

if TYPE_CHECKING:
    from data_module.config import TWStockConfig


@dataclass(frozen=True)
class CurrentObservedSnapshotPorts:
    datetime: Any
    CORE_LONG_HISTORY_FEATURE_REGISTRY: Any
    HistoricalFeatureBuilder: Any
    MLHistoricalSnapshotProvider: Any
    RESEARCH_POST_CLOSE_POLICY: Any
    ROOT: Any
    TAIPEI: Any
    _current_observed_feature_child_snapshot: Any
    _current_observed_raw_cycle_discovery_problem: Any
    _is_sha256_digest: Any
    _is_sha256_text: Any
    _natural_maturity_calendar_paths: Any
    _normalized_sha256_hex: Any
    _partition_current_observed_learning_scope: Any
    _read_current_observed_entry_prices: Any
    _read_regular_file_no_follow: Any
    _resolve_current_observed_learning_dates: Any
    _slice_current_observed_entry_observation: Any
    _source_contract_hash_payload: Any
    classify_current_observed_raw_status: Any
    compose_current_observed_feature_snapshot_v2: Any
    current_stock_research_capacity_passed: Any
    get_ml_research_root: Any
    load_current_observed_context_from_pinned_snapshot: Any
    require_research_after_cutoff: Any
    research_policy_fields: Any
    resolve_ml_research_output_path: Any
    validate_research_terminal_binding: Any
    verify_current_observed_cycle_reuse: Any
    verify_current_observed_feature_snapshot_v2: Any
    verify_saved_scheduled_snapshot_source_binding: Any


def _current_observed_feature_snapshot_for_learning(
    *,
    canonical_output_root: Path,
    config: TWStockConfig,
    decision_date: date,
    history_start_date: str,
    symbols: tuple[str, ...],
    observed_at: datetime,
    expected_raw_run_id: str | None = None,
    expected_cycle_terminal_path: Path | None = None,
    expected_cycle_terminal_sha256: str | None = None,
    calendar_cache_path: Path | None = None,
    temporary_closure_path: Path | None = None,
    snapshot_cohort: Mapping[str, Any] | None = None,
    snapshot_source_binding: Mapping[str, Any] | None = None,
    source_policy: str | None = None,
    ports: CurrentObservedSnapshotPorts,
) -> dict[str, Any]:
    """Build a current-only feature snapshot from one exact successful G6 cycle.

    This lane is a dated research observation. It never upgrades historical PIT
    or formal-training eligibility. Its feature date is strictly before the
    decision date; the exact G6 raw-cycle date follows the shared publication
    cutoff and is resolved separately.
    """

    datetime = ports.datetime
    CORE_LONG_HISTORY_FEATURE_REGISTRY = ports.CORE_LONG_HISTORY_FEATURE_REGISTRY
    HistoricalFeatureBuilder = ports.HistoricalFeatureBuilder
    MLHistoricalSnapshotProvider = ports.MLHistoricalSnapshotProvider
    RESEARCH_POST_CLOSE_POLICY = ports.RESEARCH_POST_CLOSE_POLICY
    ROOT = ports.ROOT
    TAIPEI = ports.TAIPEI
    _current_observed_feature_child_snapshot = ports._current_observed_feature_child_snapshot
    _current_observed_raw_cycle_discovery_problem = ports._current_observed_raw_cycle_discovery_problem
    _is_sha256_digest = ports._is_sha256_digest
    _is_sha256_text = ports._is_sha256_text
    _natural_maturity_calendar_paths = ports._natural_maturity_calendar_paths
    _normalized_sha256_hex = ports._normalized_sha256_hex
    _partition_current_observed_learning_scope = ports._partition_current_observed_learning_scope
    _read_current_observed_entry_prices = ports._read_current_observed_entry_prices
    _read_regular_file_no_follow = ports._read_regular_file_no_follow
    _resolve_current_observed_learning_dates = ports._resolve_current_observed_learning_dates
    _slice_current_observed_entry_observation = ports._slice_current_observed_entry_observation
    _source_contract_hash_payload = ports._source_contract_hash_payload
    classify_current_observed_raw_status = ports.classify_current_observed_raw_status
    compose_current_observed_feature_snapshot_v2 = ports.compose_current_observed_feature_snapshot_v2
    current_stock_research_capacity_passed = ports.current_stock_research_capacity_passed
    get_ml_research_root = ports.get_ml_research_root
    load_current_observed_context_from_pinned_snapshot = ports.load_current_observed_context_from_pinned_snapshot
    require_research_after_cutoff = ports.require_research_after_cutoff
    research_policy_fields = ports.research_policy_fields
    resolve_ml_research_output_path = ports.resolve_ml_research_output_path
    validate_research_terminal_binding = ports.validate_research_terminal_binding
    verify_current_observed_cycle_reuse = ports.verify_current_observed_cycle_reuse
    verify_current_observed_feature_snapshot_v2 = ports.verify_current_observed_feature_snapshot_v2
    verify_saved_scheduled_snapshot_source_binding = ports.verify_saved_scheduled_snapshot_source_binding

    def pending(reason: str, **details: Any) -> dict[str, Any]:
        return {
            "schema_version": "recommendation-current-observed-feature-snapshot.v1",
            "status": "pending",
            "verified": False,
            "reason": reason,
            "historical_pit_eligible": False,
            "formal_training_allowed": False,
            "research_only": True,
            **details,
        }

    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        return pending("current_observation_clock_not_timezone_aware")
    if (
        not isinstance(expected_raw_run_id, str)
        or not expected_raw_run_id.strip()
        or expected_cycle_terminal_path is None
        or not isinstance(expected_cycle_terminal_sha256, str)
        or not _is_sha256_digest(expected_cycle_terminal_sha256)
    ):
        return pending("current_stock_cycle_exact_waited_identity_missing")
    observed_utc = observed_at.astimezone(timezone.utc)
    if observed_utc > datetime.now(timezone.utc):
        return pending("current_observation_clock_is_future")
    if observed_at.astimezone(TAIPEI).date() != decision_date:
        return pending("current_observation_date_differs_from_decision_date")
    try:
        research_policy_fields(source_policy)
        if source_policy == RESEARCH_POST_CLOSE_POLICY:
            require_research_after_cutoff(observed_at, decision_date)
    except (TypeError, ValueError):
        return pending("research_post_close_2100_t1_cutoff_not_reached")
    raw_symbols = tuple(str(item).strip() for item in symbols if str(item).strip())
    normalized_symbols = tuple(sorted(set(raw_symbols)))
    if len(raw_symbols) != len(normalized_symbols):
        return pending("current_observed_symbol_scope_contains_duplicates")
    try:
        symbol_batches = _partition_current_observed_learning_scope(
            normalized_symbols,
            snapshot_cohort=snapshot_cohort,
            snapshot_source_binding=snapshot_source_binding,
        )
    except (TypeError, ValueError) as exc:
        return pending(
            "current_observed_symbol_scope_or_snapshot_binding_invalid",
            requested_symbol_count=len(normalized_symbols),
            error_type=type(exc).__name__,
            diagnostic=str(exc),
        )

    calendar_path, closure_path = _natural_maturity_calendar_paths(
        calendar_cache_path=calendar_cache_path,
        temporary_closure_path=temporary_closure_path,
    )
    try:
        source_cycle_date, expected_feature_as_of, decision_session_evidence = (
            _resolve_current_observed_learning_dates(
                decision_date=decision_date,
                observed_at=observed_at,
                source_db=Path(getattr(config, "db_file")),
                calendar_cache_path=calendar_path,
                temporary_closure_path=closure_path,
                source_policy=source_policy,
            )
        )
    except (IndexError, OSError, RuntimeError, TypeError, ValueError) as exc:
        return pending(
            "official_calendar_could_not_resolve_current_and_prior_sessions",
            error_type=type(exc).__name__,
        )

    output_root = canonical_output_root.resolve()
    status_path = output_root / "scheduled" / "ml_raw_pit_refresh" / "latest_status.json"
    try:
        status_bytes = _read_regular_file_no_follow(
            status_path,
            output_root,
            max_bytes=8 * 1024 * 1024,
        )
        status_payload = json.loads(status_bytes.decode("utf-8"))
    except (OSError, RuntimeError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        return pending(
            "canonical_raw_status_missing_or_unreadable",
            status_path=str(status_path),
            error_type=type(exc).__name__,
        )
    if not isinstance(status_payload, Mapping):
        return pending("canonical_raw_status_root_is_not_an_object", status_path=str(status_path))
    status_sha256 = "sha256:" + hashlib.sha256(status_bytes).hexdigest()
    discovery_problem = _current_observed_raw_cycle_discovery_problem(
        status_payload,
        canonical_output_root=output_root,
        expected_source_date=source_cycle_date,
        expected_raw_run_id=expected_raw_run_id,
        expected_cycle_terminal_path=expected_cycle_terminal_path,
        expected_cycle_terminal_sha256=expected_cycle_terminal_sha256,
    )
    if discovery_problem is not None:
        return pending(
            discovery_problem,
            status_path=str(status_path),
            discovery_status_sha256=status_sha256,
        )
    raw_run_id = status_payload.get("run_id")
    child = status_payload.get("current_stock_research_cycle")
    assert isinstance(raw_run_id, str) and isinstance(child, Mapping)
    child_status = str(child.get("status") or "")
    capacity_block_exception = (
        classify_current_observed_raw_status(status_payload) == "blocked_insufficient_storage"
    )
    formal_output_root = status_payload.get("output_root")
    if capacity_block_exception and (
        not isinstance(formal_output_root, str) or not formal_output_root.strip()
    ):
        return pending("formal_capacity_exception_output_root_missing")

    discovery_terminal_path_value = child.get("terminal_receipt_path")
    discovery_terminal_sha256 = child.get("terminal_receipt_sha256")
    if not isinstance(discovery_terminal_path_value, str) or not discovery_terminal_path_value:
        return pending("current_stock_cycle_terminal_path_missing")
    if not _is_sha256_text(discovery_terminal_sha256):
        return pending("current_stock_cycle_terminal_sha256_invalid")
    try:
        discovery_terminal_path = resolve_ml_research_output_path(
            Path(discovery_terminal_path_value),
            repository_root=ROOT,
            access="read",
        )
        accepted_research_roots = (
            get_ml_research_root(repository_root=ROOT),
            resolve_ml_research_output_path(
                ROOT / "output" / "ml_research",
                repository_root=ROOT,
                access="read",
            ),
        )
        research_root = next(
            root
            for root in accepted_research_roots
            if discovery_terminal_path.is_relative_to(root)
        )
        discovery_terminal_bytes = _read_regular_file_no_follow(
            discovery_terminal_path,
            research_root,
            max_bytes=8 * 1024 * 1024,
        )
        actual_discovery_terminal_sha256 = "sha256:" + hashlib.sha256(discovery_terminal_bytes).hexdigest()
        discovery_terminal_payload = json.loads(discovery_terminal_bytes.decode("utf-8"))
    except (OSError, RuntimeError, TypeError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        return pending(
            "current_stock_cycle_discovery_terminal_missing_or_unverifiable",
            terminal_path=discovery_terminal_path_value,
            error_type=type(exc).__name__,
        )
    if (
        actual_discovery_terminal_sha256 != discovery_terminal_sha256
        or not isinstance(discovery_terminal_payload, Mapping)
        or discovery_terminal_payload.get("schema_version") != "current-stock-research-cycle-terminal.v1"
        or discovery_terminal_payload.get("status") != child_status
        or discovery_terminal_payload.get("raw_run_id") != raw_run_id
        or discovery_terminal_payload.get("cycle_id") != raw_run_id
        or discovery_terminal_payload.get("source_date") != source_cycle_date
    ):
        return pending(
            "current_stock_cycle_discovery_terminal_identity_or_hash_mismatch",
            terminal_path=str(discovery_terminal_path),
            expected_terminal_sha256=discovery_terminal_sha256,
            actual_terminal_sha256=actual_discovery_terminal_sha256,
        )

    reuse_source_identity: Mapping[str, Any] | None = None
    terminal_research_root: Path | None = None
    if child_status == "skipped_same_inputs":
        try:
            reuse_source_identity = verify_current_observed_cycle_reuse(
                reuse_terminal_path=discovery_terminal_path,
                reuse_terminal_sha256=str(discovery_terminal_sha256),
                expected_raw_run_id=str(raw_run_id),
                expected_source_date=source_cycle_date,
                require_original_capacity=capacity_block_exception,
                formal_output_root=(formal_output_root if capacity_block_exception else None),
            )
            terminal_path = Path(str(reuse_source_identity["original_terminal_path"]))
            terminal_sha256 = str(reuse_source_identity["original_terminal_sha256"])
            original_research_root = next(
                (
                    root
                    for root in accepted_research_roots
                    if terminal_path.is_relative_to(root)
                ),
                None,
            )
            if original_research_root is None:
                raise ValueError("verified original terminal is outside approved research roots")
            terminal_research_root = original_research_root
            terminal_bytes = _read_regular_file_no_follow(
                terminal_path,
                original_research_root,
                max_bytes=8 * 1024 * 1024,
            )
            actual_terminal_sha256 = "sha256:" + hashlib.sha256(terminal_bytes).hexdigest()
            terminal_payload = json.loads(terminal_bytes.decode("utf-8"))
            if (
                actual_terminal_sha256 != terminal_sha256
                or not isinstance(terminal_payload, Mapping)
                or terminal_payload.get("status") != "completed"
            ):
                raise ValueError("verified reuse did not resolve to its exact completed source cycle")
        except (OSError, RuntimeError, TypeError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
            return pending(
                "current_stock_cycle_reuse_chain_revalidation_failed",
                error_type=type(exc).__name__,
            )
    else:
        terminal_path = discovery_terminal_path
        terminal_research_root = research_root
        terminal_sha256 = str(discovery_terminal_sha256)
        actual_terminal_sha256 = actual_discovery_terminal_sha256
        terminal_bytes = discovery_terminal_bytes
        terminal_payload = discovery_terminal_payload

    if terminal_research_root is None:
        return pending("current_stock_cycle_terminal_has_no_approved_research_root")

    if capacity_block_exception and child_status == "completed":
        if not current_stock_research_capacity_passed(
            terminal_payload,
            expected_raw_run_id=raw_run_id,
            expected_source_date=source_cycle_date,
            formal_output_root=str(formal_output_root),
            expected_research_root=terminal_research_root,
        ):
            return pending("current_stock_cycle_capacity_proof_invalid_under_formal_block")

    if (
        terminal_payload.get("status") != "completed"
        or terminal_payload.get("source_date") != source_cycle_date
        or terminal_payload.get("raw_run_id") != terminal_payload.get("cycle_id")
        or (
            reuse_source_identity is None
            and terminal_payload.get("raw_run_id") != raw_run_id
        )
        or (
            reuse_source_identity is not None
            and (
                terminal_payload.get("raw_run_id") != reuse_source_identity.get("original_raw_run_id")
                or terminal_payload.get("cycle_id") != reuse_source_identity.get("original_cycle_id")
            )
        )
    ):
        return pending("current_stock_cycle_source_terminal_identity_mismatch")

    pins = terminal_payload.get("same_run_pins")
    if not isinstance(pins, Mapping):
        return pending("current_stock_cycle_terminal_exact_snapshot_pins_missing")
    source_cycle_id = str(terminal_payload.get("cycle_id") or "")
    source_raw_run_id = str(terminal_payload.get("raw_run_id") or "")
    if not source_cycle_id or not source_raw_run_id:
        return pending("current_stock_cycle_source_terminal_run_identity_missing")
    if source_policy == RESEARCH_POST_CLOSE_POLICY:
        try:
            validate_research_terminal_binding(
                terminal_payload,
                raw_run_id=source_raw_run_id,
                source_date=source_cycle_date,
                decision_date=decision_date,
            )
        except (TypeError, ValueError):
            return pending("current_stock_cycle_terminal_research_policy_or_custody_invalid")
    required_pin_fields = (
        "snapshot_database_path",
        "snapshot_database_sha256",
        "snapshot_receipt_path",
        "snapshot_receipt_sha256",
        "source_context_envelope_path",
        "source_context_envelope_sha256",
        "snapshot_completed_at",
        "revision_dependencies_verified_at",
        "current_restated_training_as_of",
    )
    if any(pins.get(field) in (None, "") for field in required_pin_fields):
        return pending("current_stock_cycle_terminal_exact_snapshot_pins_incomplete")
    context_snapshot_pins = {
        "cycle_id": source_cycle_id,
        "raw_run_id": source_raw_run_id,
        "cycle_source_date": source_cycle_date,
        "cycle_terminal_path": str(terminal_path),
        "cycle_terminal_sha256": terminal_sha256,
        **dict(pins),
        "observed_at": observed_at.isoformat(),
    }
    try:
        context = load_current_observed_context_from_pinned_snapshot(context_snapshot_pins)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return pending(
            "current_stock_cycle_source_context_revalidation_failed",
            error_type=type(exc).__name__,
        )
    context_database_sha = _normalized_sha256_hex(context.snapshot_database_sha256)
    terminal_database_sha = _normalized_sha256_hex(pins.get("snapshot_database_sha256"))
    context_receipt_sha = _normalized_sha256_hex(context.snapshot_receipt_sha256)
    terminal_receipt_sha = _normalized_sha256_hex(pins.get("snapshot_receipt_sha256"))
    context_envelope_sha = _normalized_sha256_hex(pins.get("source_context_envelope_sha256"))
    if any(
        digest is None
        for digest in (
            context_database_sha,
            terminal_database_sha,
            context_receipt_sha,
            terminal_receipt_sha,
            context_envelope_sha,
        )
    ):
        return pending("current_stock_cycle_terminal_snapshot_hash_invalid")
    try:
        snapshot_completed_at = datetime.fromisoformat(
            str(pins["snapshot_completed_at"]).replace("Z", "+00:00")
        ).astimezone(timezone.utc)
        terminal_training_as_of = datetime.fromisoformat(
            str(pins["current_restated_training_as_of"]).replace("Z", "+00:00")
        ).astimezone(timezone.utc)
        terminal_revision_verified_at = datetime.fromisoformat(
            str(pins["revision_dependencies_verified_at"]).replace("Z", "+00:00")
        ).astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return pending("current_stock_cycle_terminal_clock_pin_invalid")
    if (
        Path(str(context.snapshot_database_path)).resolve()
        != Path(str(pins["snapshot_database_path"])).resolve()
        or context_database_sha != terminal_database_sha
        or Path(str(context.snapshot_receipt_path)).resolve()
        != Path(str(pins["snapshot_receipt_path"])).resolve()
        or context_receipt_sha != terminal_receipt_sha
        or context.training_as_of.astimezone(timezone.utc) != terminal_training_as_of
        or context.revision_dependencies_verified_at.astimezone(timezone.utc)
        != terminal_revision_verified_at
        or terminal_revision_verified_at < snapshot_completed_at
        or terminal_training_as_of < terminal_revision_verified_at
        or terminal_training_as_of < snapshot_completed_at
    ):
        return pending("current_stock_cycle_source_context_pins_conflict_with_terminal")
    if (
        observed_utc < context.training_as_of.astimezone(timezone.utc)
        or observed_utc < snapshot_completed_at
    ):
        return pending("current_observation_predates_verified_snapshot_freeze")

    snapshot_database = Path(str(context.snapshot_database_path)).resolve(strict=True)
    child_snapshots: list[dict[str, Any]] = []
    try:
        provider = MLHistoricalSnapshotProvider(snapshot_database)
        feature_builder = HistoricalFeatureBuilder(CORE_LONG_HISTORY_FEATURE_REGISTRY)
        for batch_index, batch_symbols in enumerate(symbol_batches):
            raw_snapshot = provider.load_current_observed(
                decision_date=decision_date.isoformat(),
                history_start_date=history_start_date,
                symbols=batch_symbols,
                source_context=context,
                local_current_observed_at=observed_at,
                expected_feature_as_of_date=expected_feature_as_of,
                cycle_id=source_cycle_id,
                cycle_terminal_path=terminal_path,
                cycle_terminal_sha256=terminal_sha256,
                source_context_envelope_path=str(pins["source_context_envelope_path"]),
                source_context_envelope_sha256="sha256:" + str(context_envelope_sha),
            )
            feature_rows = feature_builder.compute_current_observed(
                raw_snapshot,
                industry_index_name_by_symbol={},
            )
            rows = [
                {
                    "symbol": row.symbol,
                    "decision_date": row.decision_date,
                    "feature_as_of_date": row.feature_as_of_date,
                    "feature_available_date": decision_date.isoformat(),
                    "local_current_observed_at": row.local_current_observed_at.isoformat(),
                    "feature_registry_id": row.feature_registry_id,
                    "feature_registry_hash": row.feature_registry_hash,
                    "feature_schema_hash": row.feature_schema_hash,
                    "feature_ids": list(row.feature_ids),
                    "feature_values": [value for _, value in row.values],
                    "missing_feature_ids": list(row.missing_feature_ids),
                    "source_row_sha256_by_table": [
                        list(item) for item in row.source_row_sha256_by_table
                    ],
                    "row_sha256": row.row_sha256,
                    "historical_pit_eligible": False,
                    "formal_training_allowed": False,
                }
                for row in feature_rows
            ]
            if tuple(str(row["symbol"]) for row in rows) != batch_symbols:
                return pending(
                    "current_observed_feature_symbol_coverage_mismatch",
                    batch_ordinal=batch_index,
                    expected_symbols=list(batch_symbols),
                    observed_symbols=[str(row["symbol"]) for row in rows],
                )
            child = _current_observed_feature_child_snapshot(
                rows=rows,
                source_rows_sha256_by_table=raw_snapshot.source_rows_sha256_by_table,
                batch_symbols=batch_symbols,
                decision_date=decision_date,
                expected_feature_as_of=expected_feature_as_of,
                history_start_date=history_start_date,
                observed_at=observed_at,
                source_cycle_date=source_cycle_date,
                source_cycle_id=source_cycle_id,
                source_raw_run_id=source_raw_run_id,
                discovery_raw_run_id=str(raw_run_id),
                discovery_terminal_path=discovery_terminal_path,
                discovery_terminal_sha256=str(discovery_terminal_sha256),
                child_status=child_status,
                reuse_source_identity=reuse_source_identity,
                status_path=status_path,
                status_sha256=status_sha256,
                status_bytes=status_bytes,
                terminal_path=terminal_path,
                terminal_sha256=terminal_sha256,
                snapshot_database=snapshot_database,
                context=context,
                pins=pins,
                feature_builder=feature_builder,
            )
            child_snapshots.append(child)
    except (OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
        return pending(
            "current_observed_snapshot_or_feature_build_failed",
            error_type=type(exc).__name__,
            expected_feature_as_of_date=expected_feature_as_of,
            cycle_source_date=source_cycle_date,
            failed_batch_ordinal=len(child_snapshots),
            failed_batch_symbols=list(symbol_batches[len(child_snapshots)]),
            completed_batch_count=len(child_snapshots),
        )
    source_pins = {
            "cycle_id": source_cycle_id,
            "raw_run_id": source_raw_run_id,
            "cycle_terminal_path": str(terminal_path),
            "cycle_terminal_sha256": str(terminal_sha256),
            "snapshot_database_path": str(snapshot_database),
            "snapshot_database_sha256": str(context.snapshot_database_sha256),
            "snapshot_receipt_path": str(context.snapshot_receipt_path),
            "snapshot_receipt_sha256": str(context.snapshot_receipt_sha256),
            "source_context_envelope_path": str(pins["source_context_envelope_path"]),
            "source_context_envelope_sha256": "sha256:" + str(context_envelope_sha),
            "local_observed_at": str(pins["snapshot_completed_at"]),
        }
    full_entry_observation: dict[str, Any]
    if source_policy == RESEARCH_POST_CLOSE_POLICY:
        full_entry_observation = {
            "schema_version": "recommendation-current-observed-entry-observation.v1",
            "status": "pending",
            "reason": "same_day_close_entry_forbidden_use_next_session_open",
            "decision_date": decision_date.isoformat(),
            "cycle_source_date": source_cycle_date,
            "source_database_path": str(snapshot_database.resolve()),
            "source_database_sha256": str(context.snapshot_database_sha256),
            "local_observed_at": source_pins["local_observed_at"],
            "source_available_at": None,
            "historical_pit_eligible": False,
            "formal_training_allowed": False,
            "current_restated": True,
            "research_only": True,
            "missing_symbols": list(normalized_symbols),
            "entry_price_pin_by_symbol": {},
            "benchmark_entry_price_pin": None,
        }
    else:
        full_entry_observation = _read_current_observed_entry_prices(
            snapshot_database=snapshot_database,
            expected_database_sha256=str(context.snapshot_database_sha256),
            decision_date=decision_date,
            cycle_source_date=source_cycle_date,
            decision_session_evidence=(
                decision_session_evidence
                if source_cycle_date == decision_date.isoformat()
                else None
            ),
            symbols=normalized_symbols,
            source_pins=source_pins,
        )
    if len(symbol_batches) > 1:
        for batch_index, (batch_symbols, child_snapshot) in enumerate(
            zip(symbol_batches, child_snapshots, strict=True)
        ):
            child_snapshot["entry_observation"] = _slice_current_observed_entry_observation(
                full_entry_observation,
                batch_symbols,
            )
            child_snapshot["content_sha256"] = _source_contract_hash_payload(
                {key: value for key, value in child_snapshot.items() if key != "content_sha256"}
            )
            child_snapshots[batch_index] = child_snapshot
        if snapshot_cohort is None or snapshot_source_binding is None:
            return pending("current_observed_full_cohort_snapshot_binding_missing")
        try:
            composed = compose_current_observed_feature_snapshot_v2(
                batch_snapshots=child_snapshots,
                full_cohort=snapshot_cohort,
                snapshot_source_binding=snapshot_source_binding,
                source_binding_verifier=verify_saved_scheduled_snapshot_source_binding,
            )
            verify_current_observed_feature_snapshot_v2(composed, source_binding_verifier=verify_saved_scheduled_snapshot_source_binding)
        except (TypeError, ValueError) as exc:
            return pending(
                "current_observed_feature_composition_verification_failed",
                error_type=type(exc).__name__,
                diagnostic=str(exc),
                completed_batch_count=len(child_snapshots),
                expected_batch_count=len(symbol_batches),
            )
        return dict(composed)

    body = child_snapshots[0]
    body["entry_observation"] = full_entry_observation
    body["content_sha256"] = _source_contract_hash_payload(
        {key: value for key, value in body.items() if key != "content_sha256"}
    )
    return body
