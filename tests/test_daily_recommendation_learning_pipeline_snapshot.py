from __future__ import annotations

import hashlib
import json

import pytest

from scripts.scheduled.run_daily_recommendation_learning_pipeline import (
    _snapshot_child_payload_from_stdout,
    _snapshot_no_work_terminal_eligible,
)


def _cohort(*, eligible_count: int = 0) -> dict[str, object]:
    requested = [str(code) for code in range(1000, 1200)]
    eligible = requested[:eligible_count]
    excluded = requested[eligible_count:]
    coverage = {
        symbol: {
            "status": "excluded" if symbol in set(excluded) else "eligible",
            "quality": "complete",
            "stage": "screened",
            "reason_codes": (
                ["no_signal"]
                if int(symbol) - 1000 < 111
                else ["liquidity_insufficient"]
            ) if symbol in set(excluded) else [],
            "warnings": [],
        }
        for symbol in requested
    }
    body: dict[str, object] = {
        "schema_version": "scheduled-recommendation-snapshot-cohort.v1",
        "requested_symbols": requested,
        "eligible_symbols": eligible,
        "missing_symbols": [],
        "degraded_symbols": [],
        "excluded_symbols": excluded,
        "requested_count": len(requested),
        "eligible_count": len(eligible),
        "missing_count": 0,
        "degraded_count": 0,
        "excluded_count": len(excluded),
        "coverage_status": "complete",
        "coverage_by_symbol": coverage,
        "eligible_definition": "final scheduled recommendation DTO rows",
        "missing_definition": "screening rows with quality=missing; same-day retry candidates",
        "degraded_definition": "screening rows with quality=degraded; visible but not source-missing",
        "excluded_definition": "requested rows not selected and not missing/degraded",
    }
    body["cohort_hash"] = _cohort_hash(body)
    return body


def _cohort_hash(body: dict[str, object]) -> str:
    return "sha256:" + hashlib.sha256(
        json.dumps(
            body,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _stdout_payload(cohort: dict[str, object]) -> bytes:
    return json.dumps(
        {
            "task": "baldr-recommendation-snapshot-daily",
            "status": "passed_with_warnings",
            "decision_date": "2026-11-21",
            "result_id": "snapshot-2026-11-21-01",
            "snapshot_cohort": cohort,
        },
        ensure_ascii=False,
        sort_keys=True,
    ).encode("utf-8")


def test_snapshot_stdout_accepts_complete_hashed_zero_eligible_cohort() -> None:
    payload, error = _snapshot_child_payload_from_stdout(_stdout_payload(_cohort()))

    assert error is None
    assert payload is not None
    assert payload["snapshot_cohort"]["requested_count"] == 200
    assert payload["snapshot_cohort"]["eligible_symbols"] == []
    assert payload["snapshot_cohort"]["excluded_count"] == 200


@pytest.mark.parametrize("mutation", ["count", "hash"])
def test_snapshot_stdout_rejects_unverified_zero_eligible_cohort(mutation: str) -> None:
    cohort = _cohort()
    if mutation == "count":
        cohort["excluded_count"] = 199
        body = {key: value for key, value in cohort.items() if key != "cohort_hash"}
        cohort["cohort_hash"] = _cohort_hash(body)
    else:
        cohort["eligible_definition"] = "modified"

    payload, error = _snapshot_child_payload_from_stdout(_stdout_payload(cohort))

    assert payload is None
    assert error == "snapshot_child_stdout_zero_eligible_cohort_invalid"


def test_snapshot_no_work_requires_automatic_cohort_and_exact_invocation_binding() -> None:
    payload, error = _snapshot_child_payload_from_stdout(_stdout_payload(_cohort()))
    assert error is None and payload is not None

    assert _snapshot_no_work_terminal_eligible(
        payload, explicit_symbols=(), snapshot_binding_ready=True
    ) is True
    assert _snapshot_no_work_terminal_eligible(
        payload, explicit_symbols=("2330",), snapshot_binding_ready=True
    ) is False
    assert _snapshot_no_work_terminal_eligible(
        payload, explicit_symbols=(), snapshot_binding_ready=False
    ) is False


def test_nonempty_snapshot_cohort_keeps_existing_parser_path() -> None:
    payload, error = _snapshot_child_payload_from_stdout(
        _stdout_payload(_cohort(eligible_count=2))
    )

    assert error is None
    assert payload is not None
    assert payload["snapshot_cohort"]["eligible_symbols"] == ["1000", "1001"]
    assert _snapshot_no_work_terminal_eligible(
        payload, explicit_symbols=(), snapshot_binding_ready=True
    ) is False
