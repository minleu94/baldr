from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import test_current_observed_capacity_replay as replay_fixtures
import test_current_observed_learning_capture as learning_fixtures
import scripts.scheduled.run_daily_recommendation_learning as daily_learning
from ml_module.recommendation_calibration_evidence import (
    load_current_observed_context_from_pinned_snapshot,
    require_current_observed_causal_entry,
    verify_current_observed_input_capture,
)
from ml_module.recommendation_cost_scenario import build_legacy_cost_scenario


DECISION_DATE = date(2026, 10, 5)
OBSERVED_AT = replay_fixtures.OBSERVED_AT
CAPTURED_AT = replay_fixtures.CAPTURED_AT


def _sha256_hex(value: object) -> str:
    assert type(value) is str
    digest = value.removeprefix("sha256:")
    assert len(digest) == 64
    return digest


def _make_terminal_g6_hashes_bare(
    terminal_path: Path,
    status_path: Path,
) -> tuple[dict[str, Any], str]:
    terminal = json.loads(terminal_path.read_text(encoding="utf-8"))
    pins = terminal["same_run_pins"]
    for field in (
        "snapshot_database_sha256",
        "snapshot_receipt_sha256",
        "source_context_envelope_sha256",
    ):
        pins[field] = _sha256_hex(pins[field])
    terminal_sha = replay_fixtures._write_json(terminal_path, terminal)
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["current_stock_research_cycle"]["terminal_receipt_sha256"] = terminal_sha
    replay_fixtures._write_json(status_path, status)
    return terminal, terminal_sha


def test_post_close_validates_the_bound_terminal_identity_before_accepting_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _, _, _, status_path, terminal_path = replay_fixtures._fixture(tmp_path, monkeypatch, reuse=False)
    terminal, terminal_sha = _make_terminal_g6_hashes_bare(terminal_path, status_path)
    raw_status = json.loads(status_path.read_text(encoding="utf-8"))
    checks: list[dict[str, Any]] = []

    def reject_unqualified_terminal(payload, **identity):
        assert payload["raw_run_id"] == terminal["raw_run_id"]
        checks.append(identity)
        raise ValueError("fixture: missing post-close custody")

    monkeypatch.setattr(daily_learning, "validate_research_terminal_binding", reject_unqualified_terminal)
    outcome = daily_learning._current_observed_feature_snapshot_for_learning(
        canonical_output_root=Path(raw_status["output_root"]),
        config=SimpleNamespace(db_file=tmp_path / "calendar-source.sqlite"),
        decision_date=DECISION_DATE,
        history_start_date="2026-06-01",
        symbols=("1477",),
        observed_at=OBSERVED_AT,
        expected_raw_run_id=str(terminal["raw_run_id"]),
        expected_cycle_terminal_path=terminal_path,
        expected_cycle_terminal_sha256=terminal_sha,
        source_policy=daily_learning.RESEARCH_POST_CLOSE_POLICY,
    )
    assert checks == [{
        "raw_run_id": terminal["raw_run_id"],
        "source_date": DECISION_DATE.isoformat(),
        "decision_date": DECISION_DATE,
    }]
    assert outcome["status"] == "pending"
    assert outcome["reason"] == "current_stock_cycle_terminal_research_policy_or_custody_invalid"


def test_bare_g6_hashes_pass_loader_runner_child_and_public_capture_replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (
        initial_capture_path,
        _initial_capture_sha,
        original_contract_path,
        initial_capture,
        status_path,
        terminal_path,
    ) = replay_fixtures._fixture(tmp_path, monkeypatch, reuse=False)
    terminal, terminal_sha = _make_terminal_g6_hashes_bare(terminal_path, status_path)
    pins = terminal["same_run_pins"]

    pinned_snapshot = {
        "cycle_id": terminal["cycle_id"],
        "raw_run_id": terminal["raw_run_id"],
        "cycle_source_date": terminal["source_date"],
        "cycle_terminal_path": str(terminal_path.resolve()),
        "cycle_terminal_sha256": terminal_sha,
        "observed_at": OBSERVED_AT.isoformat(),
        **pins,
    }
    context = load_current_observed_context_from_pinned_snapshot(pinned_snapshot)
    assert context.current_restated is True
    assert context.historical_pit_eligible is False
    assert context.snapshot_database_sha256 == "sha256:" + pins["snapshot_database_sha256"]

    raw_status = json.loads(status_path.read_text(encoding="utf-8"))
    before_publication = daily_learning._current_observed_feature_snapshot_for_learning(
        canonical_output_root=Path(raw_status["output_root"]),
        config=SimpleNamespace(db_file=tmp_path / "calendar-source.sqlite"),
        decision_date=DECISION_DATE,
        history_start_date="2026-06-01",
        symbols=("1477",),
        observed_at=OBSERVED_AT.replace(hour=20, minute=0),
        expected_raw_run_id=str(terminal["raw_run_id"]),
        expected_cycle_terminal_path=terminal_path,
        expected_cycle_terminal_sha256=terminal_sha,
    )
    assert before_publication["status"] == "pending"
    assert before_publication["reason"] == (
        "current_stock_cycle_is_not_the_expected_successful_or_verified_reuse_raw_run"
    )
    feature_snapshot = daily_learning._current_observed_feature_snapshot_for_learning(
        canonical_output_root=Path(raw_status["output_root"]),
        config=SimpleNamespace(db_file=tmp_path / "calendar-source.sqlite"),
        decision_date=DECISION_DATE,
        history_start_date="2026-06-01",
        symbols=("1477",),
        observed_at=OBSERVED_AT,
        expected_raw_run_id=str(terminal["raw_run_id"]),
        expected_cycle_terminal_path=terminal_path,
        expected_cycle_terminal_sha256=terminal_sha,
    )
    assert feature_snapshot["status"] == "captured", feature_snapshot
    assert feature_snapshot["snapshot_database_sha256"].startswith("sha256:")
    assert feature_snapshot["snapshot_receipt_sha256"].startswith("sha256:")
    assert feature_snapshot["source_context_envelope_sha256"] == (
        "sha256:" + pins["source_context_envelope_sha256"]
    )
    assert (
        feature_snapshot["entry_observation"]["benchmark_entry_price_pin"][
            "source_context_envelope_sha256"
        ]
        == feature_snapshot["source_context_envelope_sha256"]
    )

    old_contract = json.loads(original_contract_path.read_text(encoding="utf-8"))
    contract_body = {
        key: value
        for key, value in old_contract.items()
        if key not in {"contract_sha256", "checked_at"}
    }
    contract_body["technical"]["current_observed_feature_snapshot"] = feature_snapshot
    contract_payload = {
        **contract_body,
        "contract_sha256": daily_learning._source_contract_hash_payload(contract_body),
        "checked_at": CAPTURED_AT.isoformat(),
    }
    contract_path = tmp_path / "source-contract-bare-g6-hashes.json"
    contract_file_sha = replay_fixtures._write_json(contract_path, contract_payload)
    contract_audit = {
        "source_contract": contract_payload,
        "source_contract_receipt": {
            "contract_path": str(contract_path.resolve()),
            "contract_content_sha256": contract_payload["contract_sha256"],
            "contract_file_sha256": contract_file_sha,
        },
    }
    learning_output_root = tmp_path / "after-close-output"
    persisted = daily_learning._persist_current_observed_input_capture(
        output_root=learning_output_root,
        source_contract_audit=contract_audit,
        decision_date=DECISION_DATE,
        captured_at=CAPTURED_AT,
        cost_scenario=build_legacy_cost_scenario(80),
        fixed_round_trip_cost_bp=80,
    )
    assert persisted["status"] == "pending"
    assert persisted["reason"] == "same_day_close_precedes_research_capture"
    assert persisted["capture_eligible"] is False
    assert not list(learning_output_root.rglob("*.json"))

    # 重綁同一份隔離舊收據，驗證裸雜湊可讀回。正式 writer 仍拒絕盤後補成當日收盤 Capture。
    entry = feature_snapshot["entry_observation"]
    stock_pins = entry["entry_price_pin_by_symbol"]
    initial_capture = {
        **initial_capture,
        "entry_price_pin_by_symbol": stock_pins,
        "benchmark_entry_price_pin": entry["benchmark_entry_price_pin"],
        "rows": [
            {
                **row,
                "row_id": stock_pins[row["symbol"]]["row_id"],
                "entry_price_pin": stock_pins[row["symbol"]],
            }
            for row in initial_capture["rows"]
        ],
    }
    rebound = replay_fixtures._rehash_capture_source(
        initial_capture, contract_path=contract_path, contract=contract_payload,
    )
    rebound.pop("_verified_capture_path", None)
    rebound.pop("_verified_capture_sha256", None)
    rebound_path = initial_capture_path.with_name("rebound-bare-g6-hashes.json")
    rebound_hash = replay_fixtures._write_json(rebound_path, rebound)
    verified = verify_current_observed_input_capture(
        rebound_path, expected_sha256=rebound_hash,
    )
    with pytest.raises(ValueError, match="close precedes|entry order"):
        require_current_observed_causal_entry(verified)
    replayed_snapshot = verified["source_contract_binding"]["current_observed_feature_snapshot"]
    assert replayed_snapshot["snapshot_database_sha256"].startswith("sha256:")
    assert replayed_snapshot["source_context_envelope_sha256"] == feature_snapshot[
        "source_context_envelope_sha256"
    ]


@pytest.mark.parametrize(
    "pin_field",
    (
        "snapshot_database_sha256",
        "snapshot_receipt_sha256",
        "source_context_envelope_sha256",
    ),
)
@pytest.mark.parametrize(
    "invalid_form",
    ("double_prefix", "uppercase", "wrong_length", "non_hex", "non_string"),
)
def test_pinned_context_rejects_identical_invalid_terminal_and_snapshot_hashes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pin_field: str,
    invalid_form: str,
) -> None:
    fixture = learning_fixtures._write_pinned_context_fixture(tmp_path, monkeypatch)
    valid_hex = _sha256_hex(fixture[pin_field])
    invalid_value: object
    if invalid_form == "double_prefix":
        invalid_value = "sha256:sha256:" + valid_hex
    elif invalid_form == "uppercase":
        invalid_value = "sha256:" + "A" * 64
    elif invalid_form == "wrong_length":
        invalid_value = "sha256:" + valid_hex[:-1]
    elif invalid_form == "non_hex":
        invalid_value = "sha256:" + "g" * 64
    else:
        invalid_value = 123

    terminal_path = fixture["cycle_terminal"]
    assert isinstance(terminal_path, Path)
    terminal = json.loads(terminal_path.read_text(encoding="utf-8"))
    terminal["same_run_pins"][pin_field] = invalid_value
    fixture[pin_field] = invalid_value
    fixture["cycle_terminal_sha256"] = replay_fixtures._write_json(terminal_path, terminal)

    with pytest.raises(ValueError):
        load_current_observed_context_from_pinned_snapshot(fixture)


def test_pinned_context_rejects_well_formed_but_wrong_terminal_digest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = learning_fixtures._write_pinned_context_fixture(tmp_path, monkeypatch)
    terminal_path = fixture["cycle_terminal"]
    assert isinstance(terminal_path, Path)
    terminal = json.loads(terminal_path.read_text(encoding="utf-8"))
    terminal["same_run_pins"]["snapshot_database_sha256"] = "sha256:" + "f" * 64
    fixture["cycle_terminal_sha256"] = replay_fixtures._write_json(terminal_path, terminal)

    with pytest.raises(ValueError, match="terminal pin differs|immutable file hash"):
        load_current_observed_context_from_pinned_snapshot(fixture)


@pytest.mark.parametrize(
    ("pin_field", "invalid_value"),
    (
        ("snapshot_database_sha256", "sha256:sha256:" + "a" * 64),
        ("snapshot_receipt_sha256", "sha256:" + "g" * 64),
        ("source_context_envelope_sha256", 123),
    ),
)
def test_pinned_context_rejects_invalid_terminal_digest_even_when_snapshot_pin_is_valid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pin_field: str,
    invalid_value: object,
) -> None:
    fixture = learning_fixtures._write_pinned_context_fixture(tmp_path, monkeypatch)
    terminal_path = fixture["cycle_terminal"]
    assert isinstance(terminal_path, Path)
    terminal = json.loads(terminal_path.read_text(encoding="utf-8"))
    terminal["same_run_pins"][pin_field] = invalid_value
    fixture["cycle_terminal_sha256"] = replay_fixtures._write_json(terminal_path, terminal)

    with pytest.raises(ValueError, match="terminal pin differs"):
        load_current_observed_context_from_pinned_snapshot(fixture)
