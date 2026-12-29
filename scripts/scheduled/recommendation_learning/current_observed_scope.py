"""Current-observed 排程的日期、來源週期與完整股票範圍驗證。"""

from __future__ import annotations
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Mapping


def _resolve_current_observed_learning_dates(
    *,
    decision_date: date,
    observed_at: datetime,
    source_db: Path,
    calendar_cache_path: Path,
    temporary_closure_path: Path | None,
    source_policy: str | None = None,
    expected_current_observed_source_date: Any, OfficialTradingCalendar: Any,
    CalendarObservationClock: Any,
) -> tuple[str, str, Mapping[str, Any] | None]:
    """Resolve the G6 source cycle separately from the prior feature session."""

    source_cycle_date = expected_current_observed_source_date(
        decision_date=decision_date,
        observed_at=observed_at,
        source_db=source_db,
        calendar_cache_path=calendar_cache_path,
        temporary_closure_path=temporary_closure_path,
        source_policy=source_policy,
    )
    if date.fromisoformat(source_cycle_date) > decision_date:
        raise ValueError("current-observed raw source date is after the decision date")

    calendar = OfficialTradingCalendar(
        db_path=source_db,
        calendar_cache_path=calendar_cache_path,
        temporary_closure_path=temporary_closure_path,
    )
    feature_session = calendar.get_recent_official_trading_days(
        decision_date - timedelta(days=1),
        1,
        include_reference=True,
        allow_online_probe=False,
        observation_clock=CalendarObservationClock.historical_as_of(observed_at),
    )[-1]
    feature_as_of = str(feature_session["date_str"])
    if date.fromisoformat(feature_as_of) >= decision_date:
        raise ValueError("current-observed feature date is not strictly before decision date")

    decision_session = calendar.get_recent_official_trading_days(
        decision_date,
        1,
        include_reference=True,
        allow_online_probe=False,
        observation_clock=CalendarObservationClock.historical_as_of(observed_at),
    )[-1]
    decision_session_evidence: Mapping[str, Any] | None = None
    if (
        source_cycle_date == decision_date.isoformat()
        and str(decision_session.get("date_str") or "") == decision_date.isoformat()
    ):
        evidence = decision_session.get("evidence")
        if isinstance(evidence, Mapping):
            decision_session_evidence = evidence
    return source_cycle_date, feature_as_of, decision_session_evidence


def _current_observed_raw_cycle_discovery_problem(
    payload: Mapping[str, Any],
    *,
    canonical_output_root: Path,
    expected_source_date: str,
    expected_raw_run_id: str | None = None,
    expected_cycle_terminal_path: Path | None = None,
    expected_cycle_terminal_sha256: str | None = None,
    _current_observed_raw_status_is_eligible: Any, _is_sha256_digest: Any,
) -> str | None:
    """Validate a blocked formal raw run with an independently completed G6 child."""

    output_root = canonical_output_root.resolve()
    if (
        payload.get("schema_version") != "ml-raw-pit-refresh-status.v1"
        or not _current_observed_raw_status_is_eligible(payload)
        or str(payload.get("output_root") or "") != str(output_root)
    ):
        return "canonical_raw_status_schema_status_or_root_mismatch"
    raw_run_id = payload.get("run_id")
    child = payload.get("current_stock_research_cycle")
    if not isinstance(raw_run_id, str) or not raw_run_id.strip() or not isinstance(child, Mapping):
        return "canonical_raw_status_has_no_exact_current_stock_cycle"
    supplied_identity = (
        expected_raw_run_id,
        expected_cycle_terminal_path,
        expected_cycle_terminal_sha256,
    )
    supplied_count = sum(item is not None for item in supplied_identity)
    if supplied_count not in {0, 3}:
        return "expected_current_stock_cycle_identity_is_incomplete"
    if supplied_count == 3:
        assert expected_raw_run_id is not None
        assert expected_cycle_terminal_path is not None
        assert expected_cycle_terminal_sha256 is not None
        if raw_run_id != expected_raw_run_id:
            return "canonical_raw_status_run_differs_from_expected_run"
        reported_terminal = child.get("terminal_receipt_path")
        reported_sha256 = child.get("terminal_receipt_sha256")
        if (
            not isinstance(reported_terminal, str)
            or not reported_terminal.strip()
            or not isinstance(reported_sha256, str)
            or not _is_sha256_digest(reported_sha256)
            or not _is_sha256_digest(expected_cycle_terminal_sha256)
        ):
            return "expected_current_stock_cycle_terminal_pin_is_invalid"
        try:
            reported_path = Path(reported_terminal).expanduser().resolve(strict=True)
            expected_path = expected_cycle_terminal_path.expanduser().resolve(strict=True)
        except (OSError, RuntimeError, TypeError, ValueError):
            return "expected_current_stock_cycle_terminal_path_is_unreadable"
        if reported_path != expected_path:
            return "canonical_raw_status_terminal_path_differs_from_expected_terminal"
        if reported_sha256 != expected_cycle_terminal_sha256:
            return "canonical_raw_status_terminal_sha_differs_from_expected_terminal"
    child_status = str(child.get("status") or "")
    if (
        child_status not in {"completed", "skipped_same_inputs"}
        or child.get("raw_run_id") != raw_run_id
        or child.get("source_date") != expected_source_date
        or payload.get("latest_core_date") != expected_source_date
        or payload.get("source_date") not in (None, expected_source_date)
    ):
        return "current_stock_cycle_is_not_the_expected_successful_or_verified_reuse_raw_run"
    return None


def _partition_current_observed_learning_scope(
    symbols: tuple[str, ...],
    *,
    snapshot_cohort: Mapping[str, Any] | None,
    snapshot_source_binding: Mapping[str, Any] | None,
    partition_current_observed_symbols: Any, _is_sha256_text: Any,
) -> tuple[tuple[str, ...], ...]:
    """Partition a bounded scope and require exact saved cohort identity above 16."""

    partitions = partition_current_observed_symbols(symbols)
    ordered_symbols = tuple(symbol for batch in partitions for symbol in batch)
    if ordered_symbols != symbols:
        raise ValueError("current-observed symbols must be sorted and unique")
    if len(symbols) <= 16:
        return partitions
    if not isinstance(snapshot_cohort, Mapping) or not isinstance(snapshot_source_binding, Mapping):
        raise ValueError("17..50 symbols require a verified scheduled snapshot cohort")
    cohort_symbols = snapshot_cohort.get("eligible_symbols")
    cohort_hash = snapshot_cohort.get("cohort_hash")
    source_root = snapshot_source_binding.get("snapshot_output_root")
    if (
        snapshot_cohort.get("schema_version") != "scheduled-recommendation-snapshot-cohort.v1"
        or cohort_symbols != list(symbols)
        or snapshot_cohort.get("eligible_count") != len(symbols)
        or type(cohort_hash) is not str
        or not _is_sha256_text(cohort_hash)
        or snapshot_source_binding.get("cohort_hash") != cohort_hash
    ):
        raise ValueError("verified scheduled snapshot cohort does not match the full symbol scope")
    if type(source_root) is not str or not source_root.strip():
        raise ValueError("verified snapshot binding lacks its exact artifact output root")
    root_path = Path(source_root)
    if not root_path.is_absolute() or str(root_path.resolve()) != source_root:
        raise ValueError("verified snapshot artifact root is not a canonical absolute path")
    return partitions
