from __future__ import annotations

import ntpath
import json
import hashlib
from pathlib import Path
from copy import deepcopy

import pytest

from scripts.scheduled import run_paper_portfolio_daily_isolated as runner
from app_module.paper_scope_relocation import (
    BASELINE_SOURCE_F,
    OLD_SCOPE_CONTENT_SHA256,
    OLD_SCOPE_FILE_SHA256,
    OPERATION_ROOT,
    PHYSICAL_STATE_DB_PATH,
    PHYSICAL_STATE_HEAD_PATH,
    PHYSICAL_STATE_SEED_MANIFEST_PATH,
    PHYSICAL_REPOSITORY_OUTPUT_ROOT,
    REPOSITORY_OUTPUT_ROOT,
    REPOSITORY_ROOT,
    SEED_MANIFEST_PATH,
    SOURCE_DATA_ROOT_D,
    SOURCE_DATA_ROOT_F,
    STATE_DB_PATH,
    STATE_HEAD_PATH,
    STATE_SOURCE_D,
    STATE_SOURCE_F,
    MARKET_SOURCE_F,
    verify_paper_scope_relocation,
)


def _h(char: str) -> str:
    return "sha256:" + char * 64


def _fingerprint(
    *, db_hash: str = _h("5"), shm_hash: str = _h("6"),
    journal_hash: str | None = None, wal_hash: str | None = None, db_name: str = "twstock.db",
) -> dict[str, object]:
    files = [
        {"file": db_name, "state": "present", "bytes_count": 10, "sha256": db_hash},
        {"file": db_name + "-journal", "state": "present", "bytes_count": 8, "sha256": journal_hash} if journal_hash else {"file": db_name + "-journal", "state": "absent"},
        {"file": db_name + "-wal", "state": "present", "bytes_count": 16, "sha256": wal_hash} if wal_hash else {"file": db_name + "-wal", "state": "absent"},
        {"file": db_name + "-shm", "state": "present", "bytes_count": 32, "sha256": shm_hash},
    ]
    canonical = json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return {"method": "sha256_sqlite_file_set.v1", "files": files, "sha256": "sha256:" + hashlib.sha256(canonical).hexdigest()}


def _components() -> list[dict[str, object]]:
    required = (
        SOURCE_DATA_ROOT_F, STATE_SOURCE_F, BASELINE_SOURCE_F, MARKET_SOURCE_F,
        REPOSITORY_OUTPUT_ROOT,
        PHYSICAL_REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay\paper_portfolio_scope_manifest.json",
        OPERATION_ROOT,
        PHYSICAL_REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay\paper_portfolio\paper_portfolio.sqlite",
        PHYSICAL_REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay\paper_portfolio\state_seed_manifest.json",
        PHYSICAL_REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay\paper_portfolio\state_head_manifest.json",
    )
    by_path: dict[str, dict[str, object]] = {}
    for path in required:
        drive, tail = ntpath.splitdrive(ntpath.normpath(path))
        current = drive + ntpath.sep if tail.startswith(ntpath.sep) else drive
        for part in (part for part in tail.split(ntpath.sep) if part):
            current = ntpath.join(current, part)
            normalized = ntpath.normcase(ntpath.normpath(current))
            by_path[normalized] = {"path": current, "is_reparse": False}
    output = by_path[ntpath.normcase(ntpath.normpath(REPOSITORY_OUTPUT_ROOT))]
    output["is_reparse"] = True
    output["target"] = PHYSICAL_REPOSITORY_OUTPUT_ROOT
    return list(by_path.values())


def _proof() -> dict[str, object]:
    state_sha = _h("1")
    seed_sha = _h("2")
    seed_source_sha = _h("3")
    head_sha = _h("4")
    market = _fingerprint()
    scope = {
        "content_sha256": OLD_SCOPE_CONTENT_SHA256,
        "repository_state": {"operation_root": OPERATION_ROOT, "seed_manifest": SEED_MANIFEST_PATH, "state_db": STATE_DB_PATH},
        "safety": {"writes_D_source": False, "writes_market_database": False, "formal_credit": False, "broker_execution": False},
        "schema_version": "paper-portfolio-daily-isolated-scope.v1",
        "scope_id": "research-paper-preopen-repository-state-v1",
        "source": {
            "baseline": SOURCE_DATA_ROOT_D + r"\output\paper_portfolio\baseline_20260712.json",
            "market_db": SOURCE_DATA_ROOT_D + r"\sqlite\twstock.db",
            "read_mode": "D_read_only_seed_then_repository_state",
            "state_db": STATE_SOURCE_D,
        },
    }
    seed = {
        "schema_version": "paper-portfolio-state-seed.v1",
        "seed_method": "sqlite_readonly_consistent_backup",
        "formal_credit": False,
        "broker_execution": False,
        "writes_source": False,
        "source": {
            "path": STATE_SOURCE_D,
            "read_mode": "sqlite_uri_mode_ro_and_query_only",
            "bundle": {"files": [{"path": STATE_SOURCE_D, "sha256": seed_source_sha}]},
        },
        "target": {"path": STATE_DB_PATH, "file_sha256": _h("7"), "seed_file_sha256": _h("7")},
    }
    return {
        "old_scope": {"sha256": OLD_SCOPE_FILE_SHA256, "payload": scope},
        "seed_manifest": {"sha256": seed_sha, "payload": seed},
        "current_state_head": {
            "sha256": head_sha,
            "path": PHYSICAL_STATE_HEAD_PATH,
            "target_path": PHYSICAL_STATE_DB_PATH,
            "seed_manifest_path": PHYSICAL_STATE_SEED_MANIFEST_PATH,
            "seed_manifest_file_sha256": seed_sha,
            "target_file_sha256": state_sha,
        },
        "current_state_db": {"sha256": state_sha, "path": PHYSICAL_STATE_DB_PATH},
        "f_source_state_db": {"sha256": seed_source_sha, "path": STATE_SOURCE_F},
        "baseline": {"sha256": _h("8"), "path": BASELINE_SOURCE_F, "source_result_id": "baseline-real-id", "decision_date": "2026-07-12"},
        "market_db": {
            "path": MARKET_SOURCE_F,
            "read_mode": "sqlite_uri_mode_ro_and_query_only",
            "required_tables": ["daily_prices"],
            "fingerprint_method": "sha256_sqlite_file_set.v1",
            "content_stability_method": "sha256_sqlite_persistent_file_set.v1",
            "pre_content_fingerprint": runner.persistent_sqlite_fingerprint(market),
            "post_content_fingerprint": runner.persistent_sqlite_fingerprint(market),
            "pre_fingerprint": market,
            "post_fingerprint": deepcopy(market),
        },
        "roots": {
            "old_data_root": SOURCE_DATA_ROOT_D,
            "new_data_root": SOURCE_DATA_ROOT_F,
            "repository_root": REPOSITORY_ROOT,
            "repository_output_root": REPOSITORY_OUTPUT_ROOT,
            "physical_repository_output_root": PHYSICAL_REPOSITORY_OUTPUT_ROOT,
        },
        "repository_output_junction": {"path": REPOSITORY_OUTPUT_ROOT, "is_reparse": True, "target": PHYSICAL_REPOSITORY_OUTPUT_ROOT},
        "reparse_components": _components(),
    }


def test_accepts_dynamic_same_run_market_fingerprint_without_continuity_claim() -> None:
    proof = _proof()
    market = proof["market_db"]
    market["pre_fingerprint"] = _fingerprint(shm_hash=_h("a"))
    market["post_fingerprint"] = _fingerprint(shm_hash=_h("b"))
    market["pre_content_fingerprint"] = runner.persistent_sqlite_fingerprint(market["pre_fingerprint"])
    market["post_content_fingerprint"] = runner.persistent_sqlite_fingerprint(market["post_fingerprint"])
    result = verify_paper_scope_relocation(proof)
    assert result["status"] == "verified_relocation_inputs"
    assert result["scheduler_write_authorized"] is False
    assert result["continuity_claims"]["market_database_bytes_continuity_from_D"] == "unproven_no_old_D_hash"


@pytest.mark.parametrize(
    ("path", "value", "reason"),
    [
        (("old_scope", "sha256"), _h("0"), "old_scope_file_hash_mismatch"),
        (("current_state_head", "target_file_sha256"), _h("0"), "current_state_head_hash_mismatch"),
        (("f_source_state_db", "sha256"), _h("0"), "f_source_does_not_match_seed_source"),
        (("baseline", "source_result_id"), "", "baseline_result_identity_missing"),
        (("market_db", "path"), r"F:\elsewhere\twstock.db", "market_identity_mismatch"),
        (("market_db", "pre_fingerprint", "files", 0, "file"), "other.db", "market_pre_fingerprint_file_slots_invalid"),
        (("current_state_head", "path"), STATE_HEAD_PATH, "state_head_path_mismatch"),
        (("current_state_head", "target_path"), STATE_DB_PATH, "state_head_target_path_mismatch"),
        (("current_state_head", "seed_manifest_path"), SEED_MANIFEST_PATH, "state_head_seed_manifest_path_mismatch"),
        (("roots", "new_data_root"), SOURCE_DATA_ROOT_D, "root_mapping_mismatch"),
    ],
)
def test_rejects_drifted_identity(path: tuple[object, ...], value: object, reason: str) -> None:
    proof = _proof()
    target = proof
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValueError, match=reason):
        verify_paper_scope_relocation(proof)


@pytest.mark.parametrize(
    "after",
    [
        _fingerprint(db_hash=_h("f")),
        _fingerprint(journal_hash=_h("a")),
        _fingerprint(wal_hash=_h("b")),
    ],
    ids=["main-db-bytes", "journal-absent-to-present", "wal-absent-to-present"],
)
def test_rejects_market_change_during_read(after: dict[str, object]) -> None:
    proof = _proof()
    market = proof["market_db"]
    market["post_fingerprint"] = after
    with pytest.raises(ValueError, match="market_changed_during_observation"):
        verify_paper_scope_relocation(proof)


def test_rejects_market_fingerprint_aggregate_tampering() -> None:
    proof = _proof()
    proof["market_db"]["pre_fingerprint"]["sha256"] = _h("f")
    with pytest.raises(ValueError, match="market_pre_fingerprint_aggregate_hash_mismatch"):
        verify_paper_scope_relocation(proof)


def test_rejects_unexpected_reparse_and_missing_component() -> None:
    proof = _proof()
    components = proof["reparse_components"]
    components[1]["is_reparse"] = True
    with pytest.raises(ValueError, match="unexpected_reparse"):
        verify_paper_scope_relocation(proof)
    proof = _proof()
    proof["reparse_components"] = proof["reparse_components"][:-1]
    with pytest.raises(ValueError, match="reparse_component_path_not_checked"):
        verify_paper_scope_relocation(proof)


def test_market_observation_is_query_only_and_uses_dynamic_file_set_fingerprint(tmp_path, monkeypatch) -> None:
    import sqlite3

    db_path = tmp_path / "market.sqlite"
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE daily_prices (code TEXT)")
    fingerprints = iter((
        _fingerprint(shm_hash=_h("a"), db_name=db_path.name),
        _fingerprint(shm_hash=_h("b"), db_name=db_path.name),
    ))
    monkeypatch.setattr(runner, "fingerprint_sqlite_file_set", lambda _path: next(fingerprints))
    observation = runner._observe_market(db_path)
    assert observation["read_mode"] == "sqlite_uri_mode_ro_and_query_only"
    assert observation["fingerprint_method"] == "sha256_sqlite_file_set.v1"
    assert observation["content_stability_method"] == "sha256_sqlite_persistent_file_set.v1"
    assert observation["pre_content_fingerprint"] == observation["post_content_fingerprint"]
    assert observation["pre_fingerprint"] != observation["post_fingerprint"]


def test_market_observation_accepts_read_only_query_with_live_wal_sidecars(tmp_path) -> None:
    import sqlite3

    db_path = tmp_path / "market-wal.sqlite"
    writer = sqlite3.connect(db_path)
    try:
        mode = writer.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        assert str(mode).lower() == "wal"
        writer.execute("CREATE TABLE daily_prices (code TEXT)")
        writer.execute("INSERT INTO daily_prices VALUES ('2330')")
        writer.commit()
        assert Path(f"{db_path}-wal").is_file()
        assert Path(f"{db_path}-shm").is_file()

        observation = runner._observe_market(db_path)

        assert observation["read_mode"] == "sqlite_uri_mode_ro_and_query_only"
        assert observation["content_stability_method"] == "sha256_sqlite_persistent_file_set.v1"
        assert observation["pre_content_fingerprint"] == observation["post_content_fingerprint"]
    finally:
        writer.close()


def test_market_observation_accepts_wal_database_without_open_connections(tmp_path) -> None:
    import sqlite3
    from contextlib import closing

    db_path = tmp_path / "closed-wal.sqlite"
    with closing(sqlite3.connect(db_path)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("CREATE TABLE daily_prices (code TEXT)")
        writer.commit()
    assert not Path(f"{db_path}-wal").exists()
    original_bytes = db_path.read_bytes()

    observation = runner._observe_market(db_path)

    assert observation["pre_content_fingerprint"] == observation["post_content_fingerprint"]
    assert db_path.read_bytes() == original_bytes


def test_relocation_activation_is_create_only_and_keeps_legacy_bytes(tmp_path, monkeypatch) -> None:
    proof = _proof()
    second_live_proof = deepcopy(proof)
    second_market_proof = second_live_proof["market_db"]
    assert isinstance(second_market_proof, dict)
    second_market_proof["pre_fingerprint"] = _fingerprint(shm_hash=_h("a"))
    second_market_proof["post_fingerprint"] = _fingerprint(shm_hash=_h("a"))
    second_market_proof["pre_content_fingerprint"] = runner.persistent_sqlite_fingerprint(second_market_proof["pre_fingerprint"])
    second_market_proof["post_content_fingerprint"] = runner.persistent_sqlite_fingerprint(second_market_proof["post_fingerprint"])
    live_proofs = [proof, second_live_proof]
    verified_proofs: list[dict[str, object]] = []
    operation_root = tmp_path / "operation"
    operation_root.mkdir()
    legacy_path = operation_root / "paper_portfolio_scope_manifest.json"
    legacy_bytes = json.dumps(proof["old_scope"]["payload"], sort_keys=True).encode()
    legacy_path.write_bytes(legacy_bytes)
    paths = {
        "operation_root": operation_root,
        "source_state_db": tmp_path / "source.sqlite",
        "source_baseline": tmp_path / "baseline.json",
        "market_db": tmp_path / "market.sqlite",
        "state_db": tmp_path / "target.sqlite",
        "state_seed_manifest": tmp_path / "seed.json",
    }
    monkeypatch.setattr(runner, "_collect_scope_relocation_proof", lambda _paths: live_proofs.pop(0))

    def _verify_live_proof(current: dict[str, object]) -> dict[str, object]:
        verified_proofs.append(deepcopy(current))
        return {
            "status": "verified_relocation_inputs",
            "continuity_claims": {
                "seed_source_state_bytes_match_current_F_source": True,
                "baseline_bytes_continuity_from_D": "unproven_no_old_D_hash",
                "market_database_bytes_continuity_from_D": "unproven_no_old_D_hash",
            },
            "formal_credit": False,
            "scheduler_write_authorized": False,
        }

    monkeypatch.setattr(runner, "verify_paper_scope_relocation", _verify_live_proof)

    scope_path, _scope_hash, result = runner._verify_and_activate_relocated_scope(paths, write_activation=True)
    assert result["status"] == "verified_relocation_inputs"
    assert legacy_path.read_bytes() == legacy_bytes
    first_scope_bytes = scope_path.read_bytes()
    first_receipts = sorted(operation_root.glob("paper_scope_relocation_*.json"))
    assert len(first_receipts) == 1
    first_receipt_bytes = first_receipts[0].read_bytes()

    runner._verify_and_activate_relocated_scope(paths, write_activation=True)
    assert scope_path.read_bytes() == first_scope_bytes
    second_receipts = sorted(operation_root.glob("paper_scope_relocation_*.json"))
    assert second_receipts == first_receipts
    assert first_receipts[0].read_bytes() == first_receipt_bytes
    assert len(verified_proofs) == 2
    assert runner._payload_hash(verified_proofs[0]) != runner._payload_hash(verified_proofs[1])


def test_read_only_diagnostic_does_not_start_run_state_or_write(monkeypatch) -> None:
    result: dict[str, object] = {}
    proof = _proof()
    monkeypatch.setattr(runner, "_validate_scope", lambda: {"operation_root": object()})
    monkeypatch.setattr(runner, "_collect_scope_relocation_proof", lambda _paths: proof)
    monkeypatch.setattr(runner, "_print_json", lambda value: result.update(value))

    assert runner.main(["--verify-scope-relocation"]) == 0
    assert result["status"] == "verified_read_only_relocation_inputs"
    assert result["activation_written"] is False
