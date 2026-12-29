"""Current-observed 單批次快照的唯讀來源與內容投影。"""

from __future__ import annotations
import base64
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping


def _current_observed_feature_child_snapshot(
    *,
    rows: list[dict[str, Any]],
    source_rows_sha256_by_table: Mapping[str, str],
    batch_symbols: tuple[str, ...],
    decision_date: date,
    expected_feature_as_of: str,
    history_start_date: str,
    observed_at: datetime,
    source_cycle_date: str,
    source_cycle_id: str,
    source_raw_run_id: str,
    discovery_raw_run_id: str,
    discovery_terminal_path: Path,
    discovery_terminal_sha256: str,
    child_status: str,
    reuse_source_identity: Mapping[str, Any] | None,
    status_path: Path,
    status_sha256: str,
    status_bytes: bytes,
    terminal_path: Path,
    terminal_sha256: str,
    snapshot_database: Path,
    context: Any,
    pins: Mapping[str, Any],
    feature_builder: Any,
    _normalized_sha256_hex: Any,
    _source_contract_hash_payload: Any,
    CORE_LONG_HISTORY_FEATURE_REGISTRY: Any,
    HistoricalFeatureBuilder: Any,
    CURRENT_OBSERVED_FEATURE_SNAPSHOT_V1: Any,
) -> dict[str, Any]:
    """Create one hash-bound v1 snapshot for a <=16-symbol provider call."""

    if tuple(str(row["symbol"]) for row in rows) != batch_symbols:
        raise ValueError("current-observed feature child symbols differ from its batch")
    source_context_envelope_digest = _normalized_sha256_hex(
        pins.get("source_context_envelope_sha256")
    )
    if source_context_envelope_digest is None:
        raise ValueError("current-observed source-context envelope SHA-256 is invalid")
    entry_observation: dict[str, Any] = {
        "status": "pending",
        "reason": "entry_observation_not_attached",
    }
    body: dict[str, Any] = {
        "schema_version": CURRENT_OBSERVED_FEATURE_SNAPSHOT_V1,
        "status": "captured",
        "verified": True,
        "decision_date": decision_date.isoformat(),
        "feature_as_of_date": expected_feature_as_of,
        "history_start_date": history_start_date,
        "observed_at": observed_at.isoformat(),
        "cycle_source_date": source_cycle_date,
        "cycle_id": source_cycle_id,
        "raw_run_id": source_raw_run_id,
        "discovery_raw_run_id": discovery_raw_run_id,
        "discovery_cycle_terminal_path": str(discovery_terminal_path),
        "discovery_cycle_terminal_sha256": str(discovery_terminal_sha256),
        "discovery_cycle_terminal_status": child_status,
        "reuse_source_identity": (
            dict(reuse_source_identity) if isinstance(reuse_source_identity, Mapping) else None
        ),
        "discovery_status_path": str(status_path.resolve()),
        "discovery_status_sha256": status_sha256,
        "discovery_status_bytes_base64": base64.b64encode(status_bytes).decode("ascii"),
        "cycle_terminal_path": str(terminal_path),
        "cycle_terminal_sha256": terminal_sha256,
        "snapshot_database_path": str(snapshot_database),
        "snapshot_database_sha256": str(context.snapshot_database_sha256),
        "snapshot_receipt_path": str(context.snapshot_receipt_path),
        "snapshot_receipt_sha256": str(context.snapshot_receipt_sha256),
        "source_context_envelope_path": str(pins["source_context_envelope_path"]),
        "source_context_envelope_sha256": "sha256:" + source_context_envelope_digest,
        "source_rows_sha256_by_table": {name: value for name, value in source_rows_sha256_by_table.items()},
        "feature_registry_id": CORE_LONG_HISTORY_FEATURE_REGISTRY.registry_id,
        "feature_registry_hash": CORE_LONG_HISTORY_FEATURE_REGISTRY.registry_hash,
        "feature_schema_hash": HistoricalFeatureBuilder(
            CORE_LONG_HISTORY_FEATURE_REGISTRY
        ).load_contract.schema_hash,
        "symbols": list(batch_symbols),
        "rows": rows,
        "row_count": len(rows),
        "rows_sha256": _source_contract_hash_payload({"rows": rows}),
        "entry_observation": entry_observation,
        "current_restated": True,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "research_only": True,
        "reason": "verified_current_observation_not_historical_pit",
    }
    body["content_sha256"] = _source_contract_hash_payload(body)
    return body


def _slice_current_observed_entry_observation(
    observation: Mapping[str, Any],
    symbols: tuple[str, ...],
) -> dict[str, Any]:
    """Project one exact full-cohort entry proof to an immutable child batch."""

    sliced = dict(observation)
    raw_pins = observation.get("entry_price_pin_by_symbol")
    if not isinstance(raw_pins, Mapping):
        raise ValueError("current-observed full entry observation has no pin map")
    pins = {symbol: raw_pins[symbol] for symbol in symbols if symbol in raw_pins}
    sliced["entry_price_pin_by_symbol"] = pins
    missing = observation.get("missing_symbols")
    missing_symbols = (
        [symbol for symbol in symbols if symbol in set(str(item) for item in missing)]
        if isinstance(missing, list)
        else []
    )
    if observation.get("status") == "captured":
        if set(pins) != set(symbols) or missing_symbols:
            raise ValueError("captured entry observation does not cover its exact feature batch")
    else:
        if not missing_symbols:
            missing_symbols = [symbol for symbol in symbols if symbol not in pins]
        sliced["missing_symbols"] = missing_symbols
    return sliced
