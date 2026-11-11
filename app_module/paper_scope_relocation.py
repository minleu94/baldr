"""驗證 Paper scope D→F relocation 的唯讀證據投影。

本模組為純函數，不執行 I/O。市場資料驗證同一次只讀觀察的 pre/post
SQLite 主檔、journal 與 WAL 指紋相同；SHM 僅保留診斷，不視為持久內容。
它不聲稱 D 與 F 的市場資料位元組連續。
"""

from __future__ import annotations

import ntpath
import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any


OLD_SCOPE_FILE_SHA256 = "sha256:f64529a83309d2011317297ae7f5553c842ceb062de3bd89218e6299c379b65f"
OLD_SCOPE_CONTENT_SHA256 = "sha256:7406f0ca600d8d5c341b02d3b95fb1202e0deff57e98c539ec377154eaef088e"
REPOSITORY_ROOT = r"C:\Projects\PythonProjects\technical_analysis"
REPOSITORY_OUTPUT_ROOT = REPOSITORY_ROOT + r"\output"
OPERATION_ROOT = REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay"
PAPER_STATE_ROOT = OPERATION_ROOT + r"\paper_portfolio"
SOURCE_DATA_ROOT_D = r"D:\Min\Python\Project\FA_Data"
SOURCE_DATA_ROOT_F = r"F:\Min\Python\Project\FA_Data"
STATE_SOURCE_D = SOURCE_DATA_ROOT_D + r"\output\paper_portfolio\paper_portfolio.sqlite"
STATE_SOURCE_F = SOURCE_DATA_ROOT_F + r"\output\paper_portfolio\paper_portfolio.sqlite"
BASELINE_SOURCE_D = SOURCE_DATA_ROOT_D + r"\output\paper_portfolio\baseline_20260712.json"
BASELINE_SOURCE_F = SOURCE_DATA_ROOT_F + r"\output\paper_portfolio\baseline_20260712.json"
MARKET_SOURCE_D = SOURCE_DATA_ROOT_D + r"\sqlite\twstock.db"
MARKET_SOURCE_F = SOURCE_DATA_ROOT_F + r"\sqlite\twstock.db"
STATE_DB_PATH = PAPER_STATE_ROOT + r"\paper_portfolio.sqlite"
SEED_MANIFEST_PATH = PAPER_STATE_ROOT + r"\state_seed_manifest.json"
STATE_HEAD_PATH = PAPER_STATE_ROOT + r"\state_head_manifest.json"
SCOPE_MANIFEST_PATH = OPERATION_ROOT + r"\paper_portfolio_scope_manifest.json"
PHYSICAL_REPOSITORY_OUTPUT_ROOT = r"F:\Min\Python\Project\BaldrStorage\repo-output"
PHYSICAL_PAPER_STATE_ROOT = PHYSICAL_REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay\paper_portfolio"
PHYSICAL_STATE_DB_PATH = PHYSICAL_PAPER_STATE_ROOT + r"\paper_portfolio.sqlite"
PHYSICAL_STATE_SEED_MANIFEST_PATH = PHYSICAL_PAPER_STATE_ROOT + r"\state_seed_manifest.json"
PHYSICAL_STATE_HEAD_PATH = PHYSICAL_PAPER_STATE_ROOT + r"\state_head_manifest.json"


def _same_path(left: object, right: str) -> bool:
    return isinstance(left, str) and ntpath.normcase(ntpath.normpath(left)) == ntpath.normcase(ntpath.normpath(right))


def _under(path: object, root: str) -> bool:
    if not isinstance(path, str) or not path.strip():
        return False
    try:
        return ntpath.commonpath((ntpath.normcase(ntpath.abspath(path)), ntpath.normcase(ntpath.abspath(root)))) == ntpath.normcase(ntpath.abspath(root))
    except (ValueError, OSError):
        return False


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(f"paper_scope_relocation_rejected:{reason}")


def _hash_record(record: object, field: str) -> Mapping[str, Any]:
    _require(isinstance(record, Mapping), f"{field}_missing")
    assert isinstance(record, Mapping)
    digest = record.get("sha256")
    _require(isinstance(digest, str) and digest.startswith("sha256:") and len(digest) == 71, f"{field}_hash_missing")
    return record


def persistent_sqlite_fingerprint(record: object, field: str = "market_fingerprint") -> dict[str, Any]:
    """投影 DB／journal／WAL 資料承載槽；刻意排除可變動的 SHM 協調索引。"""

    _require(isinstance(record, Mapping), f"{field}_missing")
    assert isinstance(record, Mapping)
    _require(record.get("method") == "sha256_sqlite_file_set.v1", f"{field}_method_mismatch")
    files = record.get("files")
    _require(isinstance(files, list) and len(files) == 4, f"{field}_files_invalid")
    assert isinstance(files, list)
    for index, item in enumerate(files):
        _require(isinstance(item, Mapping), f"{field}_file_{index}_invalid")
        assert isinstance(item, Mapping)
        state = item.get("state")
        _require(state in {"present", "absent"}, f"{field}_file_{index}_state_invalid")
        if state == "present":
            digest = item.get("sha256")
            _require(
                isinstance(digest, str) and digest.startswith("sha256:") and len(digest) == 71,
                f"{field}_file_{index}_hash_invalid",
            )
            _require(isinstance(item.get("bytes_count"), int) and item["bytes_count"] >= 0, f"{field}_file_{index}_size_invalid")
        else:
            _require("sha256" not in item and "bytes_count" not in item, f"{field}_file_{index}_absent_has_content")
    names = [item.get("file") for item in files]
    _require(
        isinstance(names[0], str)
        and names[1:] == [names[0] + "-journal", names[0] + "-wal", names[0] + "-shm"],
        f"{field}_file_slots_invalid",
    )
    declared = record.get("sha256")
    canonical = json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    actual = "sha256:" + hashlib.sha256(canonical).hexdigest()
    _require(isinstance(declared, str) and declared == actual, f"{field}_aggregate_hash_mismatch")
    durable_files = files[:3]
    durable_bytes = json.dumps(
        durable_files, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return {
        "method": "sha256_sqlite_persistent_file_set.v1",
        "files": durable_files,
        "sha256": "sha256:" + hashlib.sha256(durable_bytes).hexdigest(),
    }


def _validate_reparse_components(raw: object, required_paths: Sequence[str]) -> None:
    _require(isinstance(raw, list), "reparse_component_readback_missing")
    assert isinstance(raw, list)
    seen: dict[str, Mapping[str, Any]] = {}
    for index, item in enumerate(raw):
        _require(isinstance(item, Mapping), f"reparse_component_{index}_invalid")
        assert isinstance(item, Mapping)
        path = item.get("path")
        _require(isinstance(path, str) and bool(path.strip()), f"reparse_component_{index}_path_missing")
        assert isinstance(path, str)
        seen[ntpath.normcase(ntpath.normpath(path))] = item
    for path in required_paths:
        drive, tail = ntpath.splitdrive(ntpath.normpath(path))
        current = drive + ntpath.sep if tail.startswith(ntpath.sep) else drive
        for part in (part for part in tail.split(ntpath.sep) if part):
            current = ntpath.join(current, part)
            normalized = ntpath.normcase(ntpath.normpath(current))
            _require(normalized in seen, "reparse_component_path_not_checked")
            item = seen[normalized]
            # 僅 repo 的 output 根允許是 junction，且其實際 target 另外精確核對。
            if normalized == ntpath.normcase(ntpath.normpath(REPOSITORY_OUTPUT_ROOT)):
                _require(item.get("is_reparse") is True, "repository_output_root_not_reparse")
                _require(_same_path(item.get("target"), PHYSICAL_REPOSITORY_OUTPUT_ROOT), "repository_output_root_target_mismatch")
            else:
                _require(item.get("is_reparse") is False, f"reparse_component_{normalized}_unexpected_reparse")


def _validate_old_scope(record: object) -> Mapping[str, Any]:
    old_scope = _hash_record(record, "old_scope")
    _require(old_scope.get("sha256", "").lower() == OLD_SCOPE_FILE_SHA256, "old_scope_file_hash_mismatch")
    payload = old_scope.get("payload")
    _require(isinstance(payload, Mapping), "old_scope_payload_missing")
    assert isinstance(payload, Mapping)
    _require(payload.get("content_sha256", "").lower() == OLD_SCOPE_CONTENT_SHA256, "old_scope_content_hash_mismatch")
    _require(payload.get("schema_version") == "paper-portfolio-daily-isolated-scope.v1", "old_scope_schema_mismatch")
    _require(payload.get("scope_id") == "research-paper-preopen-repository-state-v1", "old_scope_id_mismatch")
    source, state, safety = payload.get("source"), payload.get("repository_state"), payload.get("safety")
    _require(isinstance(source, Mapping) and isinstance(state, Mapping) and isinstance(safety, Mapping), "old_scope_contract_missing")
    assert isinstance(source, Mapping) and isinstance(state, Mapping) and isinstance(safety, Mapping)
    _require(
        _same_path(source.get("state_db"), STATE_SOURCE_D)
        and _same_path(source.get("baseline"), BASELINE_SOURCE_D)
        and _same_path(source.get("market_db"), MARKET_SOURCE_D)
        and source.get("read_mode") == "D_read_only_seed_then_repository_state",
        "old_scope_source_identity_mismatch",
    )
    _require(
        _same_path(state.get("operation_root"), OPERATION_ROOT)
        and _same_path(state.get("state_db"), STATE_DB_PATH)
        and _same_path(state.get("seed_manifest"), SEED_MANIFEST_PATH),
        "old_scope_repository_identity_mismatch",
    )
    _require(
        safety.get("writes_D_source") is False
        and safety.get("writes_market_database") is False
        and safety.get("formal_credit") is False
        and safety.get("broker_execution") is False,
        "old_scope_safety_mismatch",
    )
    return payload


def verify_paper_scope_relocation(proof: Mapping[str, Any]) -> dict[str, Any]:
    """驗證呼叫端提供的唯讀證據；不讀寫檔案、資料庫或排程。"""

    _require(isinstance(proof, Mapping), "proof_invalid")
    _validate_old_scope(proof.get("old_scope"))

    seed = _hash_record(proof.get("seed_manifest"), "seed_manifest")
    seed_payload = seed.get("payload")
    _require(isinstance(seed_payload, Mapping), "seed_manifest_payload_missing")
    assert isinstance(seed_payload, Mapping)
    _require(seed_payload.get("schema_version") == "paper-portfolio-state-seed.v1", "seed_manifest_schema_mismatch")
    _require(
        seed_payload.get("seed_method") == "sqlite_readonly_consistent_backup"
        and seed_payload.get("formal_credit") is False
        and seed_payload.get("broker_execution") is False
        and seed_payload.get("writes_source") is False,
        "seed_manifest_contract_mismatch",
    )
    seed_source, seed_target = seed_payload.get("source"), seed_payload.get("target")
    _require(isinstance(seed_source, Mapping) and isinstance(seed_target, Mapping), "seed_manifest_binding_missing")
    assert isinstance(seed_source, Mapping) and isinstance(seed_target, Mapping)
    _require(_same_path(seed_source.get("path"), STATE_SOURCE_D), "seed_source_path_mismatch")
    _require(seed_source.get("read_mode") == "sqlite_uri_mode_ro_and_query_only", "seed_source_read_mode_mismatch")
    source_bundle = seed_source.get("bundle")
    _require(isinstance(source_bundle, Mapping), "seed_source_bundle_missing")
    assert isinstance(source_bundle, Mapping)
    source_files = source_bundle.get("files")
    _require(isinstance(source_files, list) and len(source_files) == 1, "seed_source_file_set_mismatch")
    assert isinstance(source_files, list) and len(source_files) == 1
    raw_source_file = source_files[0]
    _require(isinstance(raw_source_file, Mapping), "seed_source_file_missing")
    assert isinstance(raw_source_file, Mapping)
    source_file = {**raw_source_file, "sha256": raw_source_file.get("sha256", raw_source_file.get("file_sha256"))}
    _hash_record(source_file, "seed_source_file")
    _require(_same_path(source_file.get("path"), STATE_SOURCE_D), "seed_source_file_path_mismatch")

    f_source = _hash_record(proof.get("f_source_state_db"), "f_source_state_db")
    _require(_same_path(f_source.get("path"), STATE_SOURCE_F), "f_source_state_db_path_mismatch")
    _require(f_source["sha256"].lower() == source_file["sha256"].lower(), "f_source_does_not_match_seed_source")
    _require(_same_path(seed_target.get("path"), STATE_DB_PATH), "seed_target_path_mismatch")
    _require(seed_target.get("seed_file_sha256", "").lower() == seed_target.get("file_sha256", "").lower(), "seed_target_hash_mismatch")

    head = _hash_record(proof.get("current_state_head"), "current_state_head")
    current_state = _hash_record(proof.get("current_state_db"), "current_state_db")
    _require(_same_path(head.get("path"), PHYSICAL_STATE_HEAD_PATH), "state_head_path_mismatch")
    # state-head 是在 output junction 實際落點寫入；seed target 則保留 repo 邏輯路徑。
    _require(_same_path(head.get("target_path"), PHYSICAL_STATE_DB_PATH), "state_head_target_path_mismatch")
    _require(_same_path(head.get("seed_manifest_path"), PHYSICAL_STATE_SEED_MANIFEST_PATH), "state_head_seed_manifest_path_mismatch")
    _require(head.get("seed_manifest_file_sha256", "").lower() == seed["sha256"].lower(), "state_head_seed_manifest_hash_mismatch")
    _require(_same_path(current_state.get("path"), PHYSICAL_STATE_DB_PATH), "current_state_db_path_mismatch")
    _require(head.get("target_file_sha256", "").lower() == current_state["sha256"].lower(), "current_state_head_hash_mismatch")

    baseline = _hash_record(proof.get("baseline"), "baseline")
    _require(_same_path(baseline.get("path"), BASELINE_SOURCE_F), "baseline_path_mismatch")
    _require(isinstance(baseline.get("source_result_id"), str) and bool(baseline.get("source_result_id")), "baseline_result_identity_missing")
    _require(isinstance(baseline.get("decision_date"), str) and bool(baseline.get("decision_date")), "baseline_decision_date_missing")

    market = proof.get("market_db")
    _require(isinstance(market, Mapping), "market_db_missing")
    assert isinstance(market, Mapping)
    _require(_same_path(market.get("path"), MARKET_SOURCE_F), "market_identity_mismatch")
    _require(market.get("read_mode") == "sqlite_uri_mode_ro_and_query_only", "market_read_mode_mismatch")
    _require(market.get("required_tables") == ["daily_prices"], "market_required_tables_mismatch")
    _require(market.get("fingerprint_method") == "sha256_sqlite_file_set.v1", "market_fingerprint_method_mismatch")
    _require(
        market.get("content_stability_method") == "sha256_sqlite_persistent_file_set.v1",
        "market_content_stability_method_mismatch",
    )
    before, after = market.get("pre_fingerprint"), market.get("post_fingerprint")
    _require(isinstance(before, Mapping) and isinstance(after, Mapping), "market_pre_post_fingerprint_missing")
    assert isinstance(before, Mapping) and isinstance(after, Mapping)
    before_content = persistent_sqlite_fingerprint(before, "market_pre_fingerprint")
    after_content = persistent_sqlite_fingerprint(after, "market_post_fingerprint")
    _require(
        before_content["files"][0]["file"] == ntpath.basename(market["path"]),
        "market_fingerprint_database_name_mismatch",
    )
    _require(before_content == after_content, "market_changed_during_observation")
    _require(market.get("pre_content_fingerprint") == before_content, "market_pre_content_fingerprint_mismatch")
    _require(market.get("post_content_fingerprint") == after_content, "market_post_content_fingerprint_mismatch")

    roots = proof.get("roots")
    _require(isinstance(roots, Mapping), "roots_missing")
    assert isinstance(roots, Mapping)
    _require(
        _same_path(roots.get("old_data_root"), SOURCE_DATA_ROOT_D)
        and _same_path(roots.get("new_data_root"), SOURCE_DATA_ROOT_F)
        and _same_path(roots.get("repository_root"), REPOSITORY_ROOT)
        and _same_path(roots.get("repository_output_root"), REPOSITORY_OUTPUT_ROOT)
        and _same_path(roots.get("physical_repository_output_root"), PHYSICAL_REPOSITORY_OUTPUT_ROOT),
        "root_mapping_mismatch",
    )
    _require(_under(STATE_SOURCE_F, SOURCE_DATA_ROOT_F), "f_source_state_db_escaped_data_root")
    _require(_under(BASELINE_SOURCE_F, SOURCE_DATA_ROOT_F), "baseline_escaped_data_root")
    _require(_under(MARKET_SOURCE_F, SOURCE_DATA_ROOT_F), "market_db_escaped_data_root")
    _require(_under(STATE_DB_PATH, REPOSITORY_OUTPUT_ROOT), "state_db_escaped_repository_output")

    junction = proof.get("repository_output_junction")
    _require(isinstance(junction, Mapping), "repository_output_junction_readback_missing")
    assert isinstance(junction, Mapping)
    _require(
        _same_path(junction.get("path"), REPOSITORY_OUTPUT_ROOT)
        and junction.get("is_reparse") is True
        and _same_path(junction.get("target"), PHYSICAL_REPOSITORY_OUTPUT_ROOT),
        "repository_output_junction_mismatch",
    )
    _validate_reparse_components(
        proof.get("reparse_components"),
        (
            SOURCE_DATA_ROOT_F, STATE_SOURCE_F, BASELINE_SOURCE_F, MARKET_SOURCE_F,
            REPOSITORY_OUTPUT_ROOT,
            PHYSICAL_REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay\paper_portfolio_scope_manifest.json",
            OPERATION_ROOT,
            PHYSICAL_REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay\paper_portfolio\paper_portfolio.sqlite",
            PHYSICAL_REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay\paper_portfolio\state_seed_manifest.json",
            PHYSICAL_REPOSITORY_OUTPUT_ROOT + r"\paper_execution_eod_replay\paper_portfolio\state_head_manifest.json",
        ),
    )

    return {
        "status": "verified_relocation_inputs",
        "formal_credit": False,
        "scheduler_write_authorized": False,
        "scope_manifest_migration_performed": False,
        "old_scope_file_sha256": proof["old_scope"]["sha256"],
        "seed_manifest_file_sha256": seed["sha256"],
        "seed_source_state_db_sha256": source_file["sha256"],
        "f_source_state_db_sha256": f_source["sha256"],
        "current_state_db_sha256": current_state["sha256"],
        "current_state_head_manifest_sha256": head["sha256"],
        "baseline_sha256": baseline["sha256"],
        "market_db_persistent_file_set_sha256": before_content["sha256"],
        "continuity_claims": {
            "seed_source_state_bytes_match_current_F_source": True,
            "baseline_bytes_continuity_from_D": "unproven_no_old_D_hash",
            "market_database_bytes_continuity_from_D": "unproven_no_old_D_hash",
        },
    }
