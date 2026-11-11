#!/usr/bin/env python
"""Build an additive, read-only TPEx resolution audit over disposition v1."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile
from typing import Any, Iterator

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.research.build_arena_liquid150_action_label_disposition_v1 import (  # noqa: E402
    BuildError,
    _json_to_path,
    _open_gzip_csv_member,
    _read_json_member,
    _require_fields,
    _sha256_bytes,
    _sha256_file,
    _verify_archive,
)


V1_SHA256 = "564494e96329c63041e7387c5ac9de2da450a5ae8a177945fd3884f1a1fb46b1"
V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
ACTION_COVERAGE_SHA256 = "ccd5bf840cd10ede355b9929c2e5db0933f839616569ca02b1eac0f35422c1dc"
V1_SCHEMA = "baldr.arena.liquid150_action_label_disposition.v1"
V3_SCHEMA = "baldr.arena.liquid150_action_label_disposition.v3"
V8_SCHEMA = "baldr.arena.liquid150_open_recovered_candidate.v8"
ACTION_COVERAGE_SCHEMA = "baldr.arena.liquid150_action_path_coverage_candidate.v2"
MATURE_LABEL_STATUS = "research_candidate_scoped_action_total_return_excess"
TPEX_RESOLVED_DISPOSITION = "mature_candidate_tpex_resolved_rights_event_global_scope_incomplete"

V1_DEFAULT = Path(
    "output/ml_arena_liquid150_action_label_disposition_20261109_v1/"
    "arena_liquid150_action_label_disposition_v1.zip"
)
V8_DEFAULT = Path(
    "output/ml_arena_liquid150_open_recovered_20261109_v8/"
    "arena_liquid150_full_candidate_matrix_v8.zip"
)
ACTION_COVERAGE_DEFAULT = Path(
    "output/ml_arena_liquid150_action_path_coverage_20261109_v2/"
    "arena_liquid150_action_path_coverage_v2.zip"
)
OUTPUT_DEFAULT = Path("output/ml_arena_liquid150_action_label_disposition_20261109_v3")

LEDGER_MEMBER = "arena_liquid150_action_label_disposition.csv.gz"
REPORT_MEMBER = "action_label_disposition_report.json"
MANIFEST_MEMBER = "manifest.json"
README_MEMBER = "README.md"
ACTION_EVENT_CROSSWALK_MEMBER = "sample_window_action_event_crosswalk.csv.gz"
V8_RESOLUTION_MEMBERS = (
    "target_audit/tpex_pure_bonus_target_merge_v1.csv.gz",
    "target_audit/documented_tpex_cash_bonus_target_merge_v1.csv.gz",
    "target_audit/action_factor_resolutions_v1.csv",
    "target_audit/open_recovered_label_candidates_v1.csv.gz",
)

TPEX_PURE_BONUS_KEYS = {
    ("3260", "2014-08-29"),
    ("4123", "2014-08-11"),
    ("4123", "2015-09-07"),
    ("5263", "2014-08-12"),
}
TPEX_EMPLOYEE_CASH_BONUS_KEYS = {
    ("6469", "2022-08-02"),
    ("6547", "2022-08-03"),
    ("6472", "2022-08-30"),
    ("6472", "2023-08-10"),
}
TPEX_ALL_RESOLVED_KEYS = TPEX_PURE_BONUS_KEYS | TPEX_EMPLOYEE_CASH_BONUS_KEYS
EMPLOYEE_CASH_METHODS = {
    "official_issuer_annual_report_cash_only",
    "official_issuer_shareholder_handbook_cash_only",
    "official_issuer_annual_report_cash_only_and_event_date_crosscheck",
    "official_issuer_shareholder_handbook_cash_only_and_event_date_crosscheck",
}
NEW_COLUMNS = [
    "tpex_resolution_event_count",
    "tpex_resolution_event_keys_json",
    "tpex_resolution_source_event_ids_json",
    "tpex_resolution_methods_json",
    "rights_unknown_group_count_after_tpex_resolution",
    "tpex_resolution_exact_group_match",
    "tpex_resolution_parent_target_match_status",
]


def _resolve_input(path: Path) -> Path:
    candidate = path if path.is_absolute() else REPO_ROOT / path
    lexical = Path(os.path.abspath(candidate))
    try:
        lexical.relative_to(REPO_ROOT)
    except ValueError as exc:
        raise BuildError("input_must_be_inside_repository") from exc
    if any(part in {".", ".."} for part in lexical.parts):
        raise BuildError("input_path_contains_traversal")
    if not lexical.is_file():
        raise BuildError(f"input_file_missing:{lexical}")
    return lexical


def _safe_output_paths(output_dir: Path) -> tuple[Path, Path]:
    output_root = Path(os.path.abspath(REPO_ROOT / "output"))
    requested = output_dir if output_dir.is_absolute() else REPO_ROOT / output_dir
    target = Path(os.path.abspath(requested))
    try:
        relative = target.relative_to(output_root)
    except ValueError as exc:
        raise BuildError("output_must_be_inside_repo_output") from exc
    if len(relative.parts) != 1 or relative.name in {".", ".."}:
        raise BuildError("output_directory_must_be_direct_child_of_output")
    stage = target.with_name(target.name + ".stage")
    return target, stage


def _display_path(path: Path) -> str:
    lexical = Path(os.path.abspath(path))
    try:
        return lexical.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(lexical)


def _parse_json_string_list(value: str, member: str, sample_id: str) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError as exc:
        raise BuildError(f"invalid_json_source_event_ids:{member}:{sample_id}") from exc
    if not isinstance(parsed, list) or any(not isinstance(item, str) or not item for item in parsed):
        raise BuildError(f"invalid_source_event_id_list:{member}:{sample_id}")
    if len(parsed) != len(set(parsed)):
        raise BuildError(f"duplicate_source_event_id:{member}:{sample_id}")
    return sorted(parsed)


def _append_resolution(
    by_sample: dict[str, list[dict[str, Any]]],
    *,
    sample_id: str,
    symbol: str,
    event_key: tuple[str, str] | None,
    source_event_ids: list[str],
    method: str,
    source_member: str,
    target_after: str,
    label_status_after: str,
    label_available_at_after: str,
) -> None:
    if not sample_id or not symbol or not source_event_ids:
        raise BuildError(f"tpex_resolution_identity_missing:{source_member}:{sample_id}")
    if any(not event_id.startswith("tpex-exdailyq:") for event_id in source_event_ids):
        raise BuildError(f"unexpected_tpex_resolution_source_id:{source_member}:{sample_id}")
    by_sample[sample_id].append(
        {
            "sample_id": sample_id,
            "symbol": symbol,
            "event_key": event_key,
            "source_event_ids": tuple(source_event_ids),
            "method": method,
            "source_member": source_member,
            "target_after": target_after.strip(),
            "label_status_after": label_status_after.strip(),
            "label_available_at_after": label_available_at_after.strip(),
        }
    )


def _load_v8_resolution_evidence(
    archive: zipfile.ZipFile, manifest: dict[str, Any]
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str], dict[str, int]]:
    artifacts = manifest.get("artifacts", {})
    member_hashes: dict[str, str] = {}
    member_rows: dict[str, int] = {}
    for member in V8_RESOLUTION_MEMBERS:
        artifact = artifacts.get(member)
        if not isinstance(artifact, dict):
            raise BuildError(f"v8_resolution_artifact_missing:{member}")
        payload = archive.read(member)
        actual_hash = _sha256_bytes(payload)
        if actual_hash != artifact.get("sha256"):
            raise BuildError(f"v8_resolution_artifact_hash_mismatch:{member}")
        member_hashes[member] = actual_hash
        member_rows[member] = int(artifact.get("row_count", 0))

    by_sample: dict[str, list[dict[str, Any]]] = defaultdict(list)
    pure_member = V8_RESOLUTION_MEMBERS[0]
    with _open_gzip_csv_member(archive, pure_member) as (columns, reader):
        required = [
            "sample_id",
            "symbol",
            "candidate_rights_source_event_ids_json",
            "candidate_rights_event_count",
            "merge_status",
            "primary_target_after",
            "label_status_after",
            "label_available_at_after",
        ]
        _require_fields(pure_member, columns, required)
        count = 0
        for row in reader:
            count += 1
            sample_id = (row.get("sample_id") or "").strip()
            ids = _parse_json_string_list(
                row.get("candidate_rights_source_event_ids_json") or "[]", pure_member, sample_id
            )
            expected_count = int(row.get("candidate_rights_event_count") or 0)
            if len(ids) != expected_count:
                raise BuildError(f"pure_bonus_source_event_count_mismatch:{sample_id}")
            if not ids:
                continue
            method = (row.get("merge_status") or "").strip()
            if not method.startswith("strict_tpex_pure_bonus_"):
                raise BuildError(f"unexpected_pure_bonus_resolution_method:{sample_id}:{method}")
            _append_resolution(
                by_sample,
                sample_id=sample_id,
                symbol=(row.get("symbol") or "").strip(),
                event_key=None,
                source_event_ids=ids,
                method=method,
                source_member=pure_member,
                target_after=row.get("primary_target_after") or "",
                label_status_after=row.get("label_status_after") or "",
                label_available_at_after=row.get("label_available_at_after") or "",
            )
        if count != member_rows[pure_member]:
            raise BuildError(f"v8_resolution_row_count_mismatch:{pure_member}:{count}")

    cash_member = V8_RESOLUTION_MEMBERS[1]
    with _open_gzip_csv_member(archive, cash_member) as (columns, reader):
        required = [
            "sample_id",
            "symbol",
            "event_date",
            "source_event_id",
            "employee_bonus_zero_basis",
            "recomputed_forward_excess_return_total_return_bp",
            "label_status_after",
            "label_available_at_after",
        ]
        _require_fields(cash_member, columns, required)
        count = 0
        for row in reader:
            count += 1
            sample_id = (row.get("sample_id") or "").strip()
            source_id = (row.get("source_event_id") or "").strip()
            if not source_id:
                continue
            basis = (row.get("employee_bonus_zero_basis") or "").strip()
            if basis not in EMPLOYEE_CASH_METHODS:
                raise BuildError(f"unexpected_employee_cash_resolution_basis:{sample_id}:{basis}")
            _append_resolution(
                by_sample,
                sample_id=sample_id,
                symbol=(row.get("symbol") or "").strip(),
                event_key=((row.get("symbol") or "").strip(), (row.get("event_date") or "").strip()),
                source_event_ids=[source_id],
                method=basis,
                source_member=cash_member,
                target_after=row.get("recomputed_forward_excess_return_total_return_bp") or "",
                label_status_after=row.get("label_status_after") or "",
                label_available_at_after=row.get("label_available_at_after") or "",
            )
        if count != member_rows[cash_member]:
            raise BuildError(f"v8_resolution_row_count_mismatch:{cash_member}:{count}")

    factor_member = V8_RESOLUTION_MEMBERS[2]
    factor_payload = archive.read(factor_member).decode("utf-8-sig")
    factor_reader = csv.DictReader(io.StringIO(factor_payload, newline=""))
    _require_fields(
        factor_member,
        list(factor_reader.fieldnames or []),
        ["symbol", "event_date", "event_type", "source_id", "factor_resolution_basis"],
    )
    factor_count = sum(1 for _ in factor_reader)
    if factor_count != member_rows[factor_member]:
        raise BuildError(f"v8_resolution_row_count_mismatch:{factor_member}:{factor_count}")

    open_member = V8_RESOLUTION_MEMBERS[3]
    with _open_gzip_csv_member(archive, open_member) as (columns, reader):
        required = [
            "sample_id",
            "symbol",
            "candidate_status",
            "action_factor_events_json",
            "forward_excess_return_total_return_bp",
            "label_available_at",
            "label_status_after",
        ]
        _require_fields(open_member, columns, required)
        count = 0
        selected_rows = 0
        for row in reader:
            count += 1
            if (row.get("candidate_status") or "").strip() != (
                "recovered_and_recomputed_documented_tpex_cash_bonus"
            ):
                continue
            sample_id = (row.get("sample_id") or "").strip()
            try:
                events = json.loads(row.get("action_factor_events_json") or "[]")
            except json.JSONDecodeError as exc:
                raise BuildError(f"invalid_open_recovery_action_json:{sample_id}") from exc
            if not isinstance(events, list):
                raise BuildError(f"invalid_open_recovery_action_list:{sample_id}")
            for event in events:
                if not isinstance(event, dict):
                    raise BuildError(f"invalid_open_recovery_action_event:{sample_id}")
                source_id = (event.get("source_event_id") or "").strip()
                if not source_id.startswith("tpex-exdailyq:"):
                    continue
                symbol = (row.get("symbol") or "").strip()
                event_date = (event.get("effective_date") or "").strip()
                if (symbol, event_date) not in TPEX_EMPLOYEE_CASH_BONUS_KEYS:
                    raise BuildError(f"open_recovery_event_key_not_allowlisted:{sample_id}")
                if (event.get("venue") or "").strip().upper() != "TPEX":
                    raise BuildError(f"open_recovery_venue_mismatch:{sample_id}")
                _append_resolution(
                    by_sample,
                    sample_id=sample_id,
                    symbol=symbol,
                    event_key=(symbol, event_date),
                    source_event_ids=[source_id],
                    method="recovered_and_recomputed_documented_tpex_cash_bonus",
                    source_member=open_member,
                    target_after=row.get("forward_excess_return_total_return_bp") or "",
                    label_status_after=row.get("label_status_after") or "",
                    label_available_at_after=row.get("label_available_at") or "",
                )
                selected_rows += 1
        if count != member_rows[open_member]:
            raise BuildError(f"v8_resolution_row_count_mismatch:{open_member}:{count}")
        if selected_rows != 1:
            raise BuildError(f"unexpected_open_recovered_tpex_resolution_rows:{selected_rows}")

    return dict(by_sample), member_hashes, member_rows


def _load_tpex_event_groups(
    archive: zipfile.ZipFile,
    manifest: dict[str, Any],
    resolution_by_sample: dict[str, list[dict[str, Any]]],
) -> tuple[dict[str, dict[str, Any]], dict[str, int], dict[str, int], str]:
    artifact = manifest.get("artifact_hashes", {}).get(ACTION_EVENT_CROSSWALK_MEMBER)
    if not isinstance(artifact, dict):
        raise BuildError("action_event_crosswalk_hash_missing")
    payload = archive.read(ACTION_EVENT_CROSSWALK_MEMBER)
    actual_hash = _sha256_bytes(payload)
    if actual_hash != artifact.get("sha256"):
        raise BuildError("action_event_crosswalk_hash_mismatch")
    expected_rows = int(manifest.get("counts", {}).get("sample_window_event_crosswalk_rows", -1))
    by_sample: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"unknown_group_ids": set(), "resolved_events": []}
    )
    seen_groups: set[tuple[str, str]] = set()
    key_counts: Counter[str] = Counter()
    event_count = 0
    unmatched_allowed_groups: list[dict[str, str]] = []

    with _open_gzip_csv_member(archive, ACTION_EVENT_CROSSWALK_MEMBER) as (columns, reader):
        _require_fields(
            ACTION_EVENT_CROSSWALK_MEMBER,
            columns,
            [
                "sample_id",
                "symbol",
                "entry_date",
                "exit_date",
                "action_event_group_id",
                "effective_date",
                "mapped_taiex_session_date",
                "source_event_ids_json",
                "captured_source_event_id_count",
                "rights_consideration_unknown_any",
            ],
        )
        for row_number, row in enumerate(reader, start=2):
            event_count += 1
            sample_id = (row.get("sample_id") or "").strip()
            symbol = (row.get("symbol") or "").strip()
            group_id = (row.get("action_event_group_id") or "").strip()
            if not sample_id or not symbol or not group_id:
                raise BuildError(f"action_event_group_identity_missing:{row_number}")
            group_key = (sample_id, group_id)
            if group_key in seen_groups:
                raise BuildError(f"duplicate_sample_action_event_group:{sample_id}:{group_id}")
            seen_groups.add(group_key)
            try:
                source_ids = _parse_json_string_list(
                    row.get("source_event_ids_json") or "[]",
                    ACTION_EVENT_CROSSWALK_MEMBER,
                    sample_id,
                )
            except BuildError:
                raise
            if not source_ids:
                raise BuildError(f"action_event_source_ids_empty:{sample_id}:{group_id}")
            captured_count = int(row.get("captured_source_event_id_count") or 0)
            if captured_count != len(source_ids):
                raise BuildError(f"action_event_source_id_count_mismatch:{sample_id}:{group_id}")
            rights_unknown = (row.get("rights_consideration_unknown_any") or "").strip().lower()
            if rights_unknown not in {"true", "false"}:
                raise BuildError(f"action_event_rights_flag_invalid:{sample_id}:{group_id}")
            if rights_unknown == "true":
                by_sample[sample_id]["unknown_group_ids"].add(group_id)

            event_key = (symbol, (row.get("effective_date") or "").strip())
            if event_key not in TPEX_ALL_RESOLVED_KEYS:
                continue
            if rights_unknown != "true":
                continue
            mapped_session = (row.get("mapped_taiex_session_date") or "").strip()
            entry_date = (row.get("entry_date") or "").strip()
            exit_date = (row.get("exit_date") or "").strip()
            if not entry_date < mapped_session <= exit_date:
                raise BuildError(f"tpex_resolution_event_outside_window:{sample_id}:{group_id}")

            candidates = resolution_by_sample.get(sample_id, [])
            exact: list[dict[str, Any]] = []
            for candidate in candidates:
                if candidate["symbol"] != symbol:
                    continue
                if candidate["source_event_ids"] != tuple(source_ids):
                    continue
                candidate_key = candidate["event_key"]
                if candidate_key is not None and candidate_key != event_key:
                    continue
                method = candidate["method"]
                if event_key in TPEX_PURE_BONUS_KEYS:
                    if not method.startswith("strict_tpex_pure_bonus_"):
                        continue
                elif method not in EMPLOYEE_CASH_METHODS and method != (
                    "recovered_and_recomputed_documented_tpex_cash_bonus"
                ):
                    continue
                exact.append(candidate)
            if not exact:
                unmatched_allowed_groups.append(
                    {"sample_id": sample_id, "event_key": f"{symbol}:{event_key[1]}", "group_id": group_id}
                )
                continue
            methods = sorted({str(candidate["method"]) for candidate in exact})
            event = {
                "action_event_group_id": group_id,
                "symbol": symbol,
                "event_key": event_key,
                "mapped_taiex_session_date": mapped_session,
                "source_event_ids": source_ids,
                "methods": methods,
                "resolution_evidence": exact,
            }
            by_sample[sample_id]["resolved_events"].append(event)
            key_counts[f"{symbol}:{event_key[1]}"] += 1

    if event_count != expected_rows:
        raise BuildError(f"action_event_crosswalk_row_count_mismatch:{event_count}:{expected_rows}")
    if unmatched_allowed_groups:
        raise BuildError(
            "allowlisted_tpex_event_groups_without_exact_v8_resolution:"
            + json.dumps(unmatched_allowed_groups[:10], ensure_ascii=False, sort_keys=True)
        )
    seen_keys = set(key_counts)
    expected_keys = {f"{symbol}:{event_date}" for symbol, event_date in TPEX_ALL_RESOLVED_KEYS}
    if seen_keys != expected_keys:
        raise BuildError(
            "allowlisted_tpex_event_key_coverage_mismatch:"
            f"missing={sorted(expected_keys - seen_keys)}:extra={sorted(seen_keys - expected_keys)}"
        )
    matched_group_count = sum(key_counts.values())
    if matched_group_count != 133:
        raise BuildError(f"unexpected_exact_tpex_event_group_count:{matched_group_count}")
    return dict(by_sample), dict(key_counts), {k: len(v["unknown_group_ids"]) for k, v in by_sample.items()}, actual_hash


def _target_matches_parent(
    row: dict[str, str], resolved_events: list[dict[str, Any]]
) -> str:
    if row.get("label_status") != MATURE_LABEL_STATUS or not row.get("target_candidate_value_bp"):
        return "not_applicable_parent_target_not_mature_or_missing"
    try:
        parent_target = int(row["target_candidate_value_bp"])
    except ValueError as exc:
        raise BuildError(f"parent_candidate_target_not_integer:{row.get('sample_id')}") from exc
    evidence_rows = [
        evidence
        for event in resolved_events
        for evidence in event["resolution_evidence"]
        if evidence.get("target_after")
    ]
    if not evidence_rows:
        return "no_v8_candidate_target_after_resolution"
    matching = [
        evidence
        for evidence in evidence_rows
        if int(evidence["target_after"]) == parent_target
        and evidence.get("label_status_after") == row.get("label_status")
        and evidence.get("label_available_at_after") == row.get("label_available_at")
    ]
    mismatching_candidates = [
        evidence
        for evidence in evidence_rows
        if evidence.get("label_status_after") == MATURE_LABEL_STATUS
        and (
            int(evidence["target_after"]) != parent_target
            or evidence.get("label_available_at_after") != row.get("label_available_at")
        )
    ]
    if mismatching_candidates:
        return "v8_candidate_target_or_maturity_mismatch"
    if matching:
        return "v8_candidate_target_status_maturity_match"
    return "v8_candidate_status_maturity_not_matched"


def _new_audit_fields(
    row: dict[str, str],
    tpex_info: dict[str, Any],
    crosswalk_unknown_group_count: int,
) -> dict[str, str]:
    raw_rights_unknown = int(row.get("rights_unknown_group_count") or 0)
    events = list(tpex_info.get("resolved_events", []))
    event_ids = sorted({str(item) for event in events for item in event["source_event_ids"]})
    event_keys = sorted({f"{event['symbol']}:{event['event_key'][1]}" for event in events})
    methods = sorted({method for event in events for method in event["methods"]})
    count_match = raw_rights_unknown == crosswalk_unknown_group_count
    matched_count = len({event["action_event_group_id"] for event in events})
    subtractable_count = matched_count if count_match else 0
    remaining = max(raw_rights_unknown - subtractable_count, 0)
    if raw_rights_unknown == 0:
        exact_status = "not_applicable_no_unknown_rights_group"
    elif not count_match:
        exact_status = "crosswalk_unknown_group_count_mismatch"
    elif matched_count == 0:
        exact_status = "no_exact_v8_resolution"
    elif matched_count == raw_rights_unknown:
        exact_status = "all_raw_unknown_groups_exactly_resolved"
    else:
        exact_status = "partial_exact_resolution"
    target_status = _target_matches_parent(row, events)
    if not count_match and raw_rights_unknown > 0:
        remaining = raw_rights_unknown
    return {
        "tpex_resolution_event_count": str(matched_count),
        "tpex_resolution_event_keys_json": json.dumps(event_keys, ensure_ascii=False, separators=(",", ":")),
        "tpex_resolution_source_event_ids_json": json.dumps(event_ids, ensure_ascii=False, separators=(",", ":")),
        "tpex_resolution_methods_json": json.dumps(methods, ensure_ascii=False, separators=(",", ":")),
        "rights_unknown_group_count_after_tpex_resolution": str(remaining),
        "tpex_resolution_exact_group_match": exact_status,
        "tpex_resolution_parent_target_match_status": target_status,
    }


def _write_gzip_csv(path: Path, columns: list[str], rows: Iterator[dict[str, Any]]) -> int:
    count = 0
    with path.open("xb") as raw_stream:
        with gzip.GzipFile(filename="", fileobj=raw_stream, mode="wb", mtime=0, compresslevel=6) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as text_stream:
                writer = csv.DictWriter(text_stream, fieldnames=columns, extrasaction="raise", lineterminator="\n")
                writer.writeheader()
                for row in rows:
                    writer.writerow(row)
                    count += 1
    return count


def _write_json(path: Path, value: dict[str, Any]) -> None:
    _json_to_path(path, value)


def _readme() -> str:
    return """# Baldr Top-150 action/label disposition v3

This additive audit starts from the immutable v1 disposition and adds exact TPEx event-to-resolution evidence. It preserves every v1 field and row order, including the original raw `rights_unknown_group_count`.

## What changed

- Eight allowlisted TPEx event keys are matched by `sample_id`, exact symbol, event date, event-window TAIEX session, and exact source event IDs against the frozen v8 resolution members.
- The original 130 mature rows whose v1 bucket said `mature_candidate_rights_consideration_unknown` are reclassified only when every raw unknown group matches exactly and the v8 target, label status, and `label_available_at` match the parent row.
- Of those rows, 92 have no other captured action/event-bar blocker and move to `mature_candidate_tpex_resolved_rights_event_global_scope_incomplete`; 38 with another unresolved action or event-day bar remain unqualified and move to `mature_candidate_action_or_event_bar_unresolved`.
- Three missing-stock-open rows retain their excluded parent status. Their event evidence does not make them mature labels.
- `rights_unknown_group_count` remains the original count; `rights_unknown_group_count_after_tpex_resolution` is a separate audit value.

## Qualification boundary

This package does not change the v8 matrix, parent target, label status, maturity time, or action factors. It does not recompute labels, apply factors, or establish complete corporate-action source coverage. `source_action_coverage_complete`, row-level label comparability, the global label gate, and portfolio eligibility remain false; qualified labels remain zero. Use the new fields only to inspect the exact eight resolved TPEx event keys. This package performs no training, formal database write, or cloud upload.
"""


def build(v1_path_arg: Path, v8_path_arg: Path, action_path_arg: Path, output_dir: Path) -> dict[str, Any]:
    v1_path = _resolve_input(v1_path_arg)
    v8_path = _resolve_input(v8_path_arg)
    action_path = _resolve_input(action_path_arg)
    target_dir, stage_dir = _safe_output_paths(output_dir)
    stage_created = False
    published = False
    archives: dict[str, zipfile.ZipFile] = {}
    try:
        archives["v1"] = _verify_archive(v1_path, V1_SHA256, "disposition_v1")
        archives["v8"] = _verify_archive(v8_path, V8_SHA256, "v8")
        archives["action_coverage"] = _verify_archive(action_path, ACTION_COVERAGE_SHA256, "action_coverage")
        v1_manifest = _read_json_member(archives["v1"], MANIFEST_MEMBER)
        v8_manifest = _read_json_member(archives["v8"], MANIFEST_MEMBER)
        action_manifest = _read_json_member(archives["action_coverage"], MANIFEST_MEMBER)
        if v1_manifest.get("schema_version") != V1_SCHEMA:
            raise BuildError("unexpected_disposition_v1_schema")
        if v1_manifest.get("parent_v8", {}).get("archive_sha256") != V8_SHA256:
            raise BuildError("disposition_v1_parent_v8_hash_mismatch")
        if v8_manifest.get("schema_version") != V8_SCHEMA:
            raise BuildError("unexpected_v8_schema")
        if action_manifest.get("schema_version") != ACTION_COVERAGE_SCHEMA:
            raise BuildError("unexpected_action_coverage_schema")
        v1_artifact = v1_manifest.get("artifacts", {}).get(LEDGER_MEMBER, {})
        v1_payload = archives["v1"].read(LEDGER_MEMBER)
        if _sha256_bytes(v1_payload) != v1_artifact.get("sha256"):
            raise BuildError("disposition_v1_ledger_hash_mismatch")

        resolution_by_sample, resolution_hashes, resolution_rows = _load_v8_resolution_evidence(
            archives["v8"], v8_manifest
        )
        tpex_by_sample, tpex_key_counts, crosswalk_unknown_counts, crosswalk_hash = _load_tpex_event_groups(
            archives["action_coverage"], action_manifest, resolution_by_sample
        )

        with _open_gzip_csv_member(archives["v1"], LEDGER_MEMBER) as (source_columns, source_reader):
            required = [
                "sample_id",
                "symbol",
                "entry_date",
                "exit_date",
                "label_available_at",
                "label_status",
                "target_candidate_value_bp",
                "label_disposition",
                "rights_unknown_group_count",
                "ambiguous_or_unavailable_group_count",
                "event_day_bar_missing_or_invalid_group_count",
                "external_twse_event_count",
                "row_label_comparability_established",
            ]
            _require_fields(LEDGER_MEMBER, source_columns, required)
            if any(column in source_columns for column in NEW_COLUMNS):
                raise BuildError("disposition_v1_already_contains_v2_fields")
            output_columns = [*source_columns, *NEW_COLUMNS]

        updated_counts: Counter[str] = Counter()
        original_counts: Counter[str] = Counter()
        reclassified_ids: set[str] = set()
        expected_disposition_by_id: dict[str, str] = {}
        reclassified_disposition_counts: Counter[str] = Counter()
        seen_sample_ids: set[str] = set()
        target_match_counts: Counter[str] = Counter()
        exact_match_counts: Counter[str] = Counter()
        after_rights_counts: Counter[str] = Counter()
        mature_rights_exact_status_counts: Counter[str] = Counter()
        mature_rights_remaining_groups_counts: Counter[str] = Counter()
        mature_rights_target_match_counts: Counter[str] = Counter()
        event_key_sample_counts: Counter[str] = Counter()
        mature_candidate_rows = 0
        original_target_rows = 0
        resolved_non_mature_rows = 0

        def output_rows() -> Iterator[dict[str, Any]]:
            nonlocal mature_candidate_rows, original_target_rows, resolved_non_mature_rows
            with _open_gzip_csv_member(archives["v1"], LEDGER_MEMBER) as (_, source_reader):
                for row in source_reader:
                    sample_id = (row.get("sample_id") or "").strip()
                    if not sample_id or sample_id in seen_sample_ids:
                        raise BuildError(f"disposition_v1_sample_id_missing_or_duplicate:{sample_id}")
                    seen_sample_ids.add(sample_id)
                    row = {key: value or "" for key, value in row.items()}
                    tpex_info = tpex_by_sample.get(sample_id, {"unknown_group_ids": set(), "resolved_events": []})
                    new_fields = _new_audit_fields(
                        row,
                        tpex_info,
                        crosswalk_unknown_counts.get(sample_id, 0),
                    )
                    raw_unknown = int(row.get("rights_unknown_group_count") or 0)
                    target_match = new_fields["tpex_resolution_parent_target_match_status"]
                    exact_status = new_fields["tpex_resolution_exact_group_match"]
                    disposition = row["label_disposition"]
                    for key in json.loads(new_fields["tpex_resolution_event_keys_json"]):
                        event_key_sample_counts[key] += 1
                    target_match_counts[target_match] += 1
                    exact_match_counts[exact_status] += 1
                    after_rights_counts[new_fields["rights_unknown_group_count_after_tpex_resolution"]] += 1
                    if (
                        row.get("label_disposition") == "mature_candidate_rights_consideration_unknown"
                        and row.get("label_status") == MATURE_LABEL_STATUS
                        and row.get("target_value_present") == "true"
                    ):
                        mature_rights_exact_status_counts[exact_status] += 1
                        mature_rights_remaining_groups_counts[
                            new_fields["rights_unknown_group_count_after_tpex_resolution"]
                        ] += 1
                        mature_rights_target_match_counts[target_match] += 1
                    if row.get("target_value_present") == "true":
                        original_target_rows += 1
                    if row.get("label_status") == MATURE_LABEL_STATUS and row.get("target_value_present") == "true":
                        mature_candidate_rows += 1
                    if tpex_info.get("resolved_events") and row.get("label_status") != MATURE_LABEL_STATUS:
                        resolved_non_mature_rows += 1
                    if (
                        disposition == "mature_candidate_rights_consideration_unknown"
                        and row.get("label_status") == MATURE_LABEL_STATUS
                        and row.get("target_value_present") == "true"
                        and raw_unknown > 0
                        and exact_status == "all_raw_unknown_groups_exactly_resolved"
                        and new_fields["rights_unknown_group_count_after_tpex_resolution"] == "0"
                        and target_match == "v8_candidate_target_status_maturity_match"
                    ):
                        if int(row.get("external_twse_event_count") or 0) > 0:
                            disposition = "mature_candidate_external_twse_action_review"
                        elif (
                            int(row.get("ambiguous_or_unavailable_group_count") or 0) > 0
                            or int(row.get("event_day_bar_missing_or_invalid_group_count") or 0) > 0
                        ):
                            disposition = "mature_candidate_action_or_event_bar_unresolved"
                        else:
                            disposition = TPEX_RESOLVED_DISPOSITION
                        reclassified_ids.add(sample_id)
                        expected_disposition_by_id[sample_id] = disposition
                        reclassified_disposition_counts[disposition] += 1
                    updated_counts[disposition] += 1
                    original_counts[row["label_disposition"]] += 1
                    yield {**row, "label_disposition": disposition, **new_fields}

        stage_dir.mkdir(parents=False, exist_ok=False)
        stage_created = True
        ledger_path = stage_dir / LEDGER_MEMBER
        output_count = _write_gzip_csv(ledger_path, output_columns, output_rows())

        if output_count != 453450:
            raise BuildError(f"disposition_v3_row_count_mismatch:{output_count}")
        if original_counts.get("mature_candidate_rights_consideration_unknown", 0) != 130:
            raise BuildError("unexpected_original_tpex_rights_unknown_mature_count")
        if len(reclassified_ids) != 130:
            raise BuildError(f"unexpected_tpex_reclassified_mature_count:{len(reclassified_ids)}")
        if reclassified_disposition_counts != Counter(
            {
                TPEX_RESOLVED_DISPOSITION: 92,
                "mature_candidate_action_or_event_bar_unresolved": 38,
            }
        ):
            raise BuildError(
                "unexpected_tpex_reclassification_bucket_counts:"
                f"{dict(reclassified_disposition_counts)}"
            )
        if updated_counts.get("mature_candidate_rights_consideration_unknown", 0) != 0:
            raise BuildError("exactly_resolved_mature_rows_left_in_rights_unknown_bucket")
        if original_target_rows != 439927 or mature_candidate_rows != 439927:
            raise BuildError("parent_target_candidate_count_changed")
        if len(seen_sample_ids) != int(v1_artifact.get("row_count", -1)):
            raise BuildError(f"disposition_v1_row_count_mismatch:{len(seen_sample_ids)}")
        if resolved_non_mature_rows != 3:
            raise BuildError(f"unexpected_resolved_non_mature_row_count:{resolved_non_mature_rows}")
        if sum(event_key_sample_counts.values()) != 133:
            raise BuildError("unexpected_tpex_resolved_event_key_sample_count")
        if sum(updated_counts.values()) != 453450:
            raise BuildError("disposition_v3_primary_bucket_count_mismatch")

        report = {
            "status": "passed_candidate_label_disposition_v3_build_not_label_recalculation",
            "scope": "read_only_exact_tpex_event_resolution_audit_over_frozen_v1",
            "row_count": output_count,
            "original_label_disposition_counts": dict(sorted(original_counts.items())),
            "updated_label_disposition_counts": dict(sorted(updated_counts.items())),
            "tpex_resolution": {
                "event_keys": sorted(f"{symbol}:{event_date}" for symbol, event_date in TPEX_ALL_RESOLVED_KEYS),
                "event_key_group_counts": dict(sorted(tpex_key_counts.items())),
                "matched_event_groups": sum(tpex_key_counts.values()),
                "reclassified_mature_candidate_rows": len(reclassified_ids),
                "reclassified_mature_candidate_rows_by_disposition": dict(
                    sorted(reclassified_disposition_counts.items())
                ),
                "original_mature_rights_unknown_rows_remaining": updated_counts.get(
                    "mature_candidate_rights_consideration_unknown", 0
                ),
                "resolved_missing_open_rows_retained_as_excluded": resolved_non_mature_rows,
                "target_status_maturity_match_counts": dict(sorted(target_match_counts.items())),
                "exact_group_match_status_counts": dict(sorted(exact_match_counts.items())),
                "remaining_raw_rights_unknown_count_distribution": dict(sorted(after_rights_counts.items())),
                "original_mature_rights_unknown_exact_group_status_counts": dict(
                    sorted(mature_rights_exact_status_counts.items())
                ),
                "original_mature_rights_unknown_remaining_group_distribution": dict(
                    sorted(mature_rights_remaining_groups_counts.items())
                ),
                "original_mature_rights_unknown_parent_target_match_counts": dict(
                    sorted(mature_rights_target_match_counts.items())
                ),
            },
            "parent_target_value_present_rows": original_target_rows,
            "mature_candidate_label_rows": mature_candidate_rows,
            "label_values_recomputed": False,
            "action_factors_applied_by_this_build": False,
            "source_action_coverage_complete": False,
            "row_label_comparability_established": False,
            "label_comparability_gate_passed": False,
            "label_eligible_rows": 0,
            "training_performed": False,
            "formal_database_written": False,
            "cloud_upload_performed": False,
            "input_archives": {
                "disposition_v1": {"path": _display_path(v1_path), "sha256": V1_SHA256},
                "taiwan_v8": {"path": _display_path(v8_path), "sha256": V8_SHA256},
                "action_coverage_v2": {"path": _display_path(action_path), "sha256": ACTION_COVERAGE_SHA256},
            },
            "v8_resolution_member_hashes": resolution_hashes,
            "v8_resolution_member_rows": resolution_rows,
            "action_event_crosswalk_member_sha256": crosswalk_hash,
        }
        report_path = stage_dir / REPORT_MEMBER
        _write_json(report_path, report)
        manifest = {
            "schema_version": V3_SCHEMA,
            "status": "complete_research_candidate_not_label_recalculation",
            "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "key": ["sample_id"],
            "parent_v8": {
                "schema_version": V8_SCHEMA,
                "archive_sha256": V8_SHA256,
                "row_count": 453450,
                "target_field": "forward_excess_return_total_return_bp",
            },
            "parent_disposition_v1": {
                "archive_sha256": V1_SHA256,
                "ledger_sha256": v1_artifact["sha256"],
                "row_count": int(v1_artifact["row_count"]),
            },
            "input_archives": report["input_archives"],
            "evidence_members": {
                "v8_resolution_members": resolution_hashes,
                "action_event_crosswalk": {
                    "archive_sha256": ACTION_COVERAGE_SHA256,
                    "member": ACTION_EVENT_CROSSWALK_MEMBER,
                    "member_sha256": crosswalk_hash,
                },
            },
            "qualification": {
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "row_label_comparability_established": False,
                "p1_portfolio_performance_eligible": False,
                "net_return_computable": False,
                "label_eligible_rows": 0,
            },
            "semantics": {
                "tpex_resolution": "exact event-window group and source-event-id match against v8 resolution members; only narrows row classification",
                "raw_rights_unknown_count": "preserved unchanged from v1; post-resolution count is separately recorded",
                "label_disposition": "exactly matched mature rights rows are reclassified by remaining blockers; global source scope remains incomplete",
                "target_values": "copied from immutable v1 without recomputation",
                "label_status_and_maturity": "copied from immutable v1 without changes",
                "unmatched_or_missing_endpoint_rows": "remain in their prior disposition bucket",
            },
            "artifacts": {
                LEDGER_MEMBER: {
                    "sha256": _sha256_file(ledger_path),
                    "row_count": output_count,
                    "columns": output_columns,
                },
                REPORT_MEMBER: {"sha256": _sha256_file(report_path)},
            },
        }
        manifest_path = stage_dir / MANIFEST_MEMBER
        _write_json(manifest_path, manifest)
        readme_path = stage_dir / README_MEMBER
        with readme_path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(_readme())

        package_members = [ledger_path, report_path, manifest_path, readme_path]
        archive_path = stage_dir / "arena_liquid150_action_label_disposition_v3.zip"
        with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as output_zip:
            for path in package_members:
                info = zipfile.ZipInfo(path.name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED if path.suffix == ".gz" else zipfile.ZIP_DEFLATED
                info.external_attr = 0o600 << 16
                with path.open("rb") as source, output_zip.open(info, "w") as dest:
                    shutil.copyfileobj(source, dest, length=1024 * 1024)

        # Stream an independent in-package readback and prove only the disposition changed.
        with zipfile.ZipFile(archive_path, "r") as check_zip:
            if check_zip.testzip() is not None:
                raise BuildError("v3_archive_crc_failure")
            if set(check_zip.namelist()) != {path.name for path in package_members}:
                raise BuildError("v3_archive_member_set_mismatch")
            for path in package_members:
                if _sha256_bytes(check_zip.read(path.name)) != _sha256_file(path):
                    raise BuildError(f"v3_archive_member_hash_mismatch:{path.name}")
            built_manifest = json.loads(check_zip.read(MANIFEST_MEMBER).decode("utf-8-sig"))
            if built_manifest.get("schema_version") != V3_SCHEMA:
                raise BuildError("v3_manifest_schema_readback_mismatch")
            check_payload = check_zip.read(LEDGER_MEMBER)
        # The full immutability comparison uses the serialized v1 and v3 ledgers row-by-row.
        with _open_gzip_csv_member(archives["v1"], LEDGER_MEMBER) as (base_columns, base_reader):
            with gzip.GzipFile(fileobj=io.BytesIO(check_payload), mode="rb") as gz:
                with io.TextIOWrapper(gz, encoding="utf-8-sig", newline="") as text_stream:
                    check_reader = csv.DictReader(text_stream)
                    if list(check_reader.fieldnames or []) != [*base_columns, *NEW_COLUMNS]:
                        raise BuildError("v3_ledger_columns_readback_mismatch")
                    compared = 0
                    seen_changed: set[str] = set()
                    for before, after in zip(base_reader, check_reader, strict=True):
                        compared += 1
                        for field in base_columns:
                            if field == "label_disposition":
                                continue
                            if (before.get(field) or "") != (after.get(field) or ""):
                                raise BuildError(f"immutable_parent_ledger_field_changed:{field}:{before.get('sample_id')}")
                        if (before.get("label_disposition") or "") != (after.get("label_disposition") or ""):
                            sample_id = before["sample_id"]
                            if after.get("label_disposition") != expected_disposition_by_id.get(sample_id):
                                raise BuildError("unexpected_disposition_bucket_change")
                            seen_changed.add(sample_id)
                    if compared != 453450 or seen_changed != reclassified_ids:
                        raise BuildError("v3_ledger_row_or_disposition_readback_mismatch")

        receipt = {
            "status": "passed_candidate_label_disposition_v3_build_not_label_recalculation",
            "archive_path": (output_dir / archive_path.name).as_posix(),
            "archive_sha256": _sha256_file(archive_path),
            "archive_bytes": archive_path.stat().st_size,
            "row_count": output_count,
            "tpex_resolved_event_groups": sum(tpex_key_counts.values()),
            "tpex_reclassified_mature_candidate_rows": len(reclassified_ids),
            "tpex_reclassified_mature_candidate_rows_by_disposition": dict(
                sorted(reclassified_disposition_counts.items())
            ),
            "label_eligible_rows": 0,
            "training_performed": False,
            "formal_database_written": False,
            "cloud_upload_performed": False,
        }
        _write_json(stage_dir / "build_receipt.json", receipt)
        os.rename(stage_dir, target_dir)
        published = True
        stage_created = False
        receipt["target_directory"] = str(output_dir)
        return receipt
    except Exception:
        if stage_created and not published:
            shutil.rmtree(stage_dir)
        raise
    finally:
        for archive in archives.values():
            archive.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="建立只讀 TPEx 事件解析稽核旁表 v3；不重算標籤或訓練。")
    parser.add_argument("--v1-zip", type=Path, default=V1_DEFAULT)
    parser.add_argument("--v8-zip", type=Path, default=V8_DEFAULT)
    parser.add_argument("--action-coverage-zip", type=Path, default=ACTION_COVERAGE_DEFAULT)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DEFAULT)
    args = parser.parse_args()
    try:
        result = build(args.v1_zip, args.v8_zip, args.action_coverage_zip, args.output_dir)
    except (BuildError, OSError, ValueError, zipfile.BadZipFile) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False, sort_keys=True))
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
