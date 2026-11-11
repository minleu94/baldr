#!/usr/bin/env python
"""Build a read-only action/label disposition sidecar for frozen Arena v8."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import zipfile
from typing import Any, Iterator


V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
RAW_PATH_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"
ACTION_COVERAGE_SHA256 = "ccd5bf840cd10ede355b9929c2e5db0933f839616569ca02b1eac0f35422c1dc"
TWSE_CROSSWALK_SHA256 = "68d961d904b72c30caf8293e3e4f037ff6ec1f708d36ba1fe4be5a617ce18de8"
V8_SCHEMA = "baldr.arena.liquid150_open_recovered_candidate.v8"
RAW_PATH_SCHEMA = "baldr.arena.liquid150_forward_price_path_candidate.v1"
ACTION_COVERAGE_SCHEMA = "baldr.arena.liquid150_action_path_coverage_candidate.v2"
TWSE_CROSSWALK_SCHEMA = "baldr.arena.external_action_event_crosswalk_candidate.v3"
MATURE_LABEL_STATUS = "research_candidate_scoped_action_total_return_excess"
ACTION_PATH_STATUS_COUNTS = {
    "captured_event_factor_candidate_present_source_completeness_unknown": 32420,
    "captured_event_factor_or_event_day_bar_unresolved": 635,
    "captured_rights_consideration_unknown": 7823,
    "immature_window_outside_captured_calendar": 3150,
    "no_captured_event_source_scope_incomplete": 409422,
}

V8_DEFAULT = Path(
    "output/ml_arena_liquid150_open_recovered_20261109_v8/"
    "arena_liquid150_full_candidate_matrix_v8.zip"
)
RAW_PATH_DEFAULT = Path(
    "output/ml_arena_liquid150_forward_price_path_20261109_v1/"
    "arena_liquid150_forward_price_path_v1.zip"
)
ACTION_COVERAGE_DEFAULT = Path(
    "output/ml_arena_liquid150_action_path_coverage_20261109_v2/"
    "arena_liquid150_action_path_coverage_v2.zip"
)
TWSE_CROSSWALK_DEFAULT = Path(
    "output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v3/"
    "arena_liquid150_external_action_event_crosswalk_v3.zip"
)
OUTPUT_DEFAULT = Path("output/ml_arena_liquid150_action_label_disposition_20261109_v1")

ACTION_FIELDS = [
    "sample_id",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "label_available_at",
    "label_status",
    "parent_action_event_count_holding20",
    "captured_action_event_group_count",
    "captured_factor_candidate_row_count",
    "captured_source_event_id_count",
    "eligible_factor_candidate_group_count",
    "rights_unknown_group_count",
    "ambiguous_or_unavailable_group_count",
    "event_day_bar_missing_or_invalid_group_count",
    "parent_event_count_equals_captured_source_event_id_count",
    "source_coverage_completeness",
    "action_adjustment_applied",
    "action_path_candidate_status",
]
PATH_FIELDS = [
    "sample_id",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "label_available_at",
    "label_status",
    "raw_price_path_status",
    "action_adjustment_status",
    "expected_inclusive_session_rows",
    "observed_raw_ohlc_sessions",
    "complete_positive_ohlc_sessions",
    "missing_daily_price_rows",
    "invalid_or_partial_ohlc_rows",
    "path_use_role",
]
TWSE_FIELDS = [
    "source_id",
    "symbol",
    "decision_date",
    "entry_date",
    "exit_date",
    "mapped_taiex_session_date",
    "event_type",
    "source_action_label",
    "factor_candidate_status",
    "price_scale_ratio_candidate",
    "parent_label_status",
    "parent_action_key_match",
    "action_factor_applied",
    "source_coverage_status",
]
OUTPUT_COLUMNS = [
    "sample_id",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "label_available_at",
    "label_status",
    "target_candidate_value_bp",
    "target_value_present",
    "exploratory_candidate_label_present",
    "label_disposition",
    "parent_action_event_count_holding20",
    "captured_action_event_group_count",
    "captured_factor_candidate_row_count",
    "captured_source_event_id_count",
    "eligible_factor_candidate_group_count",
    "rights_unknown_group_count",
    "ambiguous_or_unavailable_group_count",
    "event_day_bar_missing_or_invalid_group_count",
    "parent_event_count_equals_captured_source_event_id_count",
    "source_coverage_completeness",
    "action_adjustment_applied",
    "action_path_candidate_status",
    "raw_price_path_status",
    "raw_ohlc_complete_window",
    "raw_path_incomplete_or_unknown_any",
    "action_adjustment_status",
    "expected_inclusive_session_rows",
    "observed_raw_ohlc_sessions",
    "complete_positive_ohlc_sessions",
    "missing_daily_price_rows",
    "invalid_or_partial_ohlc_rows",
    "path_use_role",
    "external_twse_event_count",
    "external_twse_mature_parent_label_event_count",
    "external_twse_event_types_json",
    "external_twse_evidence_json",
    "no_captured_event_does_not_prove_no_action",
    "row_label_comparability_established",
    "global_source_action_coverage_complete",
    "global_label_comparability_gate_passed",
]


class BuildError(RuntimeError):
    """Raised when a frozen input or key contract does not match."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode(
        "utf-8"
    )


def _resolve_repo_path(repo: Path, path: Path) -> Path:
    candidate = path if path.is_absolute() else repo / path
    return candidate.resolve(strict=True)


def _display_repo_path(repo: Path, path: Path) -> str:
    candidate = path if path.is_absolute() else repo / path
    lexical = Path(os.path.abspath(candidate))
    try:
        return lexical.relative_to(repo).as_posix()
    except ValueError:
        return str(lexical)


def _verify_archive(path: Path, expected_sha256: str, label: str) -> zipfile.ZipFile:
    actual = _sha256_file(path)
    if actual != expected_sha256:
        raise BuildError(f"{label}_archive_sha256_mismatch:{actual}")
    archive = zipfile.ZipFile(path, "r")
    bad_member = archive.testzip()
    if bad_member is not None:
        archive.close()
        raise BuildError(f"{label}_archive_crc_failure:{bad_member}")
    names = archive.namelist()
    if len(names) != len(set(names)):
        archive.close()
        raise BuildError(f"{label}_archive_duplicate_members")
    return archive


def _read_json_member(archive: zipfile.ZipFile, name: str) -> dict[str, Any]:
    try:
        value = json.loads(archive.read(name).decode("utf-8-sig"))
    except KeyError as exc:
        raise BuildError(f"required_json_member_missing:{name}") from exc
    if not isinstance(value, dict):
        raise BuildError(f"json_member_not_object:{name}")
    return value


@contextmanager
def _open_gzip_csv_member(
    archive: zipfile.ZipFile, name: str
) -> Iterator[tuple[list[str], csv.DictReader[str]]]:
    try:
        payload = archive.read(name)
    except KeyError as exc:
        raise BuildError(f"required_csv_member_missing:{name}") from exc
    with gzip.GzipFile(fileobj=io.BytesIO(payload), mode="rb") as binary_stream:
        with io.TextIOWrapper(binary_stream, encoding="utf-8-sig", newline="") as text_stream:
            reader = csv.DictReader(text_stream)
            if not reader.fieldnames:
                raise BuildError(f"csv_header_missing:{name}")
            yield list(reader.fieldnames), reader


def _require_fields(member: str, actual: list[str], required: list[str]) -> None:
    missing = sorted(set(required) - set(actual))
    if missing:
        raise BuildError(f"csv_fields_missing:{member}:{','.join(missing)}")


def _load_keyed_member(
    archive: zipfile.ZipFile,
    member: str,
    fields: list[str],
    expected_count: int,
) -> dict[str, tuple[str, ...]]:
    indexed: dict[str, tuple[str, ...]] = {}
    with _open_gzip_csv_member(archive, member) as (columns, reader):
        _require_fields(member, columns, fields)
        for row_number, row in enumerate(reader, start=2):
            sample_id = (row.get("sample_id") or "").strip()
            if not sample_id:
                raise BuildError(f"sample_id_missing:{member}:{row_number}")
            if sample_id in indexed:
                raise BuildError(f"duplicate_sample_id:{member}:{sample_id}")
            indexed[sample_id] = tuple(row.get(field, "") or "" for field in fields)
    if len(indexed) != expected_count:
        raise BuildError(f"row_count_mismatch:{member}:{len(indexed)}:{expected_count}")
    return indexed


def _strict_int(value: str, field: str, sample_id: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise BuildError(f"integer_field_invalid:{field}:{sample_id}:{value!r}") from exc


def _is_true(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"true", "1"}:
        return True
    if normalized in {"false", "0"}:
        return False
    raise BuildError(f"boolean_field_invalid:{value!r}")


def _event_disposition(
    *,
    label_status: str,
    target_present: bool,
    action_status: str,
    rights_unknown_groups: int,
    unresolved_groups: int,
    missing_event_bars: int,
    captured_groups: int,
    external_twse_events: int,
) -> str:
    if label_status != MATURE_LABEL_STATUS:
        return f"excluded_parent_label_status:{label_status or 'missing'}"
    if not target_present:
        return "mature_label_status_without_target_value"
    if external_twse_events > 0:
        return "mature_candidate_external_twse_action_review"
    if rights_unknown_groups > 0 or action_status == "captured_rights_consideration_unknown":
        return "mature_candidate_rights_consideration_unknown"
    if (
        unresolved_groups > 0
        or missing_event_bars > 0
        or action_status == "captured_event_factor_or_event_day_bar_unresolved"
    ):
        return "mature_candidate_action_or_event_bar_unresolved"
    if captured_groups > 0:
        return "mature_candidate_captured_factor_scope_incomplete"
    if action_status == "no_captured_event_source_scope_incomplete":
        return "mature_candidate_no_captured_event_source_scope_incomplete"
    return "mature_candidate_action_disposition_unclassified"


def _write_gzip_csv(path: Path, rows: Iterator[dict[str, Any]]) -> tuple[int, list[str]]:
    count = 0
    with path.open("xb") as raw_stream:
        with gzip.GzipFile(filename="", fileobj=raw_stream, mode="wb", mtime=0, compresslevel=6) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as text_stream:
                writer = csv.DictWriter(
                    text_stream,
                    fieldnames=OUTPUT_COLUMNS,
                    extrasaction="raise",
                    lineterminator="\n",
                )
                writer.writeheader()
                for row in rows:
                    writer.writerow(row)
                    count += 1
    return count, OUTPUT_COLUMNS


def _safe_output_paths(repo: Path, output_dir: Path) -> tuple[Path, Path]:
    output_root_lexical = Path(os.path.abspath(repo / "output"))
    requested = output_dir if output_dir.is_absolute() else repo / output_dir
    requested_lexical = Path(os.path.abspath(requested))
    try:
        relative = requested_lexical.relative_to(output_root_lexical)
    except ValueError as exc:
        raise BuildError("output_must_be_inside_repo_output") from exc
    if not relative.parts or any(part in {".", ".."} for part in relative.parts):
        raise BuildError("output_directory_must_be_named_under_repo_output")
    output_root_resolved = (repo / "output").resolve(strict=True)
    target = requested_lexical.resolve(strict=False)
    try:
        target.relative_to(output_root_resolved)
    except ValueError as exc:
        raise BuildError("resolved_output_escapes_output_root") from exc
    if target.exists():
        raise BuildError("output_directory_exists_not_overwritten")
    stage = target.with_name(target.name + ".stage")
    if stage.exists():
        raise BuildError("staging_directory_exists_not_overwritten")
    return target, stage


def _aggregate_twse_events(
    archive: zipfile.ZipFile,
    member: str,
    expected_rows: int,
    mature_label_status: str,
) -> tuple[dict[str, dict[str, Any]], Counter[str]]:
    by_sample: dict[str, dict[str, Any]] = {}
    event_type_counts: Counter[str] = Counter()
    count = 0
    with _open_gzip_csv_member(archive, member) as (columns, reader):
        _require_fields(member, columns, ["sample_id", *TWSE_FIELDS])
        for row_number, row in enumerate(reader, start=2):
            count += 1
            sample_id = (row.get("sample_id") or "").strip()
            if not sample_id:
                raise BuildError(f"sample_id_missing:{member}:{row_number}")
            evidence = {field: row.get(field, "") or "" for field in TWSE_FIELDS}
            bucket = by_sample.setdefault(
                sample_id,
                {"events": [], "mature_parent_label_event_count": 0, "event_types": set()},
            )
            bucket["events"].append(evidence)
            bucket["mature_parent_label_event_count"] += int(
                evidence["parent_label_status"] == mature_label_status
            )
            event_type = evidence["event_type"] or "<missing>"
            bucket["event_types"].add(event_type)
            event_type_counts[event_type] += 1
    if count != expected_rows:
        raise BuildError(f"row_count_mismatch:{member}:{count}:{expected_rows}")
    return by_sample, event_type_counts


def _build_rows(
    v8_archive: zipfile.ZipFile,
    action_by_sample: dict[str, tuple[str, ...]],
    path_by_sample: dict[str, tuple[str, ...]],
    twse_by_sample: dict[str, dict[str, Any]],
    target_field: str,
    expected_rows: int,
) -> tuple[Iterator[dict[str, Any]], dict[str, Any]]:
    summary: dict[str, Any] = {
        "row_count": 0,
        "target_value_present_rows": 0,
        "exploratory_candidate_label_present_rows": 0,
        "label_status_counts": Counter(),
        "label_disposition_counts": Counter(),
        "action_path_candidate_status_counts": Counter(),
        "source_coverage_completeness_counts": Counter(),
        "raw_price_path_status_counts": Counter(),
        "orthogonal_quality_flags": Counter(),
        "external_twse_event_type_counts": Counter(),
        "external_twse_mature_parent_label_event_rows": 0,
    }

    def generate() -> Iterator[dict[str, Any]]:
        with _open_gzip_csv_member(v8_archive, "arena_liquid150_dataset.csv.gz") as (
            columns,
            reader,
        ):
            required = [
                "sample_id",
                "symbol",
                "decision_date",
                "decision_at",
                "entry_date",
                "exit_date",
                "label_available_at",
                "label_status",
                target_field,
            ]
            _require_fields("arena_liquid150_dataset.csv.gz", columns, required)
            seen: set[str] = set()
            for row_number, parent in enumerate(reader, start=2):
                sample_id = (parent.get("sample_id") or "").strip()
                if not sample_id:
                    raise BuildError(f"sample_id_missing:v8_compact:{row_number}")
                if sample_id in seen:
                    raise BuildError(f"duplicate_sample_id:v8_compact:{sample_id}")
                seen.add(sample_id)
                if sample_id not in action_by_sample:
                    raise BuildError(f"action_coverage_sample_missing:{sample_id}")
                if sample_id not in path_by_sample:
                    raise BuildError(f"raw_path_sample_missing:{sample_id}")

                action = dict(zip(ACTION_FIELDS, action_by_sample[sample_id], strict=True))
                path = dict(zip(PATH_FIELDS, path_by_sample[sample_id], strict=True))
                for label, sidecar in (("action", action), ("path", path)):
                    for key in (
                        "sample_id",
                        "symbol",
                        "decision_date",
                        "decision_at",
                        "entry_date",
                        "exit_date",
                        "label_available_at",
                        "label_status",
                    ):
                        if (parent.get(key) or "") != (sidecar.get(key) or ""):
                            raise BuildError(f"sample_identity_mismatch:{label}:{key}:{sample_id}")

                target_raw = (parent.get(target_field) or "").strip()
                target_present = bool(target_raw)
                if target_present:
                    try:
                        target_value = str(int(target_raw))
                    except ValueError as exc:
                        raise BuildError(f"target_not_integer_bp:{sample_id}:{target_raw!r}") from exc
                else:
                    target_value = ""

                captured_groups = _strict_int(
                    action["captured_action_event_group_count"],
                    "captured_action_event_group_count",
                    sample_id,
                )
                rights_unknown = _strict_int(
                    action["rights_unknown_group_count"], "rights_unknown_group_count", sample_id
                )
                unresolved = _strict_int(
                    action["ambiguous_or_unavailable_group_count"],
                    "ambiguous_or_unavailable_group_count",
                    sample_id,
                )
                missing_bars = _strict_int(
                    action["event_day_bar_missing_or_invalid_group_count"],
                    "event_day_bar_missing_or_invalid_group_count",
                    sample_id,
                )
                if not _is_true(action["parent_event_count_equals_captured_source_event_id_count"]):
                    raise BuildError(f"parent_event_count_crosscheck_failed:{sample_id}")

                external = twse_by_sample.get(
                    sample_id,
                    {"events": [], "mature_parent_label_event_count": 0, "event_types": set()},
                )
                label_status = parent.get("label_status") or ""
                for event in external["events"]:
                    for key in ("symbol", "decision_date", "entry_date", "exit_date"):
                        if (event.get(key) or "") != (parent.get(key) or ""):
                            raise BuildError(
                                f"twse_sample_identity_mismatch:{key}:{sample_id}"
                            )
                    mapped_session = event.get("mapped_taiex_session_date") or ""
                    if not (
                        parent["entry_date"] < mapped_session <= parent["exit_date"]
                    ):
                        raise BuildError(f"twse_event_outside_holding_window:{sample_id}")
                    if (event.get("parent_label_status") or "") != label_status:
                        raise BuildError(f"twse_parent_label_status_mismatch:{sample_id}")
                disposition = _event_disposition(
                    label_status=label_status,
                    target_present=target_present,
                    action_status=action["action_path_candidate_status"],
                    rights_unknown_groups=rights_unknown,
                    unresolved_groups=unresolved,
                    missing_event_bars=missing_bars,
                    captured_groups=captured_groups,
                    external_twse_events=len(external["events"]),
                )
                no_captured_event = captured_groups == 0
                raw_path_status = path["raw_price_path_status"]
                expected_sessions = _strict_int(
                    path["expected_inclusive_session_rows"],
                    "expected_inclusive_session_rows",
                    sample_id,
                )
                observed_sessions = _strict_int(
                    path["observed_raw_ohlc_sessions"],
                    "observed_raw_ohlc_sessions",
                    sample_id,
                )
                complete_ohlc_sessions = _strict_int(
                    path["complete_positive_ohlc_sessions"],
                    "complete_positive_ohlc_sessions",
                    sample_id,
                )
                missing_price_rows = _strict_int(
                    path["missing_daily_price_rows"], "missing_daily_price_rows", sample_id
                )
                invalid_ohlc_rows = _strict_int(
                    path["invalid_or_partial_ohlc_rows"],
                    "invalid_or_partial_ohlc_rows",
                    sample_id,
                )
                raw_ohlc_complete = (
                    expected_sessions > 0
                    and observed_sessions == expected_sessions
                    and complete_ohlc_sessions == expected_sessions
                    and missing_price_rows == 0
                    and invalid_ohlc_rows == 0
                )
                summary["row_count"] += 1
                summary["target_value_present_rows"] += int(target_present)
                candidate_present = label_status == MATURE_LABEL_STATUS and target_present
                summary["exploratory_candidate_label_present_rows"] += int(candidate_present)
                summary["label_status_counts"][label_status or "<missing>"] += 1
                summary["label_disposition_counts"][disposition] += 1
                summary["action_path_candidate_status_counts"][
                    action["action_path_candidate_status"] or "<missing>"
                ] += 1
                summary["source_coverage_completeness_counts"][
                    action["source_coverage_completeness"] or "<missing>"
                ] += 1
                summary["raw_price_path_status_counts"][raw_path_status or "<missing>"] += 1
                summary["orthogonal_quality_flags"]["rights_unknown_group_any"] += int(
                    rights_unknown > 0
                )
                summary["orthogonal_quality_flags"]["unresolved_action_group_any"] += int(
                    unresolved > 0
                )
                summary["orthogonal_quality_flags"]["event_day_bar_missing_or_invalid_any"] += int(
                    missing_bars > 0
                )
                summary["orthogonal_quality_flags"]["captured_action_event_group_any"] += int(
                    captured_groups > 0
                )
                summary["orthogonal_quality_flags"]["no_captured_event_source_scope_incomplete"] += int(
                    action["action_path_candidate_status"]
                    == "no_captured_event_source_scope_incomplete"
                )
                summary["orthogonal_quality_flags"]["no_captured_event_any"] += int(
                    no_captured_event
                )
                summary["orthogonal_quality_flags"]["raw_ohlc_complete_window"] += int(
                    raw_ohlc_complete
                )
                summary["orthogonal_quality_flags"][
                    "raw_path_incomplete_or_unknown_any"
                ] += int(not raw_ohlc_complete)
                summary["orthogonal_quality_flags"]["unadjusted_raw_path"] += int(
                    path["action_adjustment_status"] == "not_applied"
                )
                summary["orthogonal_quality_flags"]["external_twse_event_any"] += int(
                    bool(external["events"])
                )
                summary["orthogonal_quality_flags"]["external_twse_mature_parent_label_any"] += int(
                    external["mature_parent_label_event_count"] > 0
                )
                summary["external_twse_mature_parent_label_event_rows"] += int(
                    external["mature_parent_label_event_count"]
                )
                for event_type in external["event_types"]:
                    summary["external_twse_event_type_counts"][event_type] += 1

                yield {
                    "sample_id": sample_id,
                    "symbol": parent["symbol"],
                    "decision_date": parent["decision_date"],
                    "decision_at": parent["decision_at"],
                    "entry_date": parent["entry_date"],
                    "exit_date": parent["exit_date"],
                    "label_available_at": parent["label_available_at"],
                    "label_status": label_status,
                    "target_candidate_value_bp": target_value,
                    "target_value_present": str(target_present).lower(),
                    "exploratory_candidate_label_present": str(candidate_present).lower(),
                    "label_disposition": disposition,
                    "parent_action_event_count_holding20": action[
                        "parent_action_event_count_holding20"
                    ],
                    "captured_action_event_group_count": action[
                        "captured_action_event_group_count"
                    ],
                    "captured_factor_candidate_row_count": action[
                        "captured_factor_candidate_row_count"
                    ],
                    "captured_source_event_id_count": action[
                        "captured_source_event_id_count"
                    ],
                    "eligible_factor_candidate_group_count": action[
                        "eligible_factor_candidate_group_count"
                    ],
                    "rights_unknown_group_count": action["rights_unknown_group_count"],
                    "ambiguous_or_unavailable_group_count": action[
                        "ambiguous_or_unavailable_group_count"
                    ],
                    "event_day_bar_missing_or_invalid_group_count": action[
                        "event_day_bar_missing_or_invalid_group_count"
                    ],
                    "parent_event_count_equals_captured_source_event_id_count": action[
                        "parent_event_count_equals_captured_source_event_id_count"
                    ],
                    "source_coverage_completeness": action["source_coverage_completeness"],
                    "action_adjustment_applied": action["action_adjustment_applied"],
                    "action_path_candidate_status": action["action_path_candidate_status"],
                    "raw_price_path_status": path["raw_price_path_status"],
                    "raw_ohlc_complete_window": str(raw_ohlc_complete).lower(),
                    "raw_path_incomplete_or_unknown_any": str(
                        (not raw_ohlc_complete)
                    ).lower(),
                    "action_adjustment_status": path["action_adjustment_status"],
                    "expected_inclusive_session_rows": path[
                        "expected_inclusive_session_rows"
                    ],
                    "observed_raw_ohlc_sessions": path["observed_raw_ohlc_sessions"],
                    "complete_positive_ohlc_sessions": path[
                        "complete_positive_ohlc_sessions"
                    ],
                    "missing_daily_price_rows": path["missing_daily_price_rows"],
                    "invalid_or_partial_ohlc_rows": path["invalid_or_partial_ohlc_rows"],
                    "path_use_role": path["path_use_role"],
                    "external_twse_event_count": len(external["events"]),
                    "external_twse_mature_parent_label_event_count": external[
                        "mature_parent_label_event_count"
                    ],
                    "external_twse_event_types_json": json.dumps(
                        sorted(external["event_types"]), ensure_ascii=False, separators=(",", ":")
                    ),
                    "external_twse_evidence_json": json.dumps(
                        external["events"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
                    ),
                    "no_captured_event_does_not_prove_no_action": str(no_captured_event).lower(),
                    "row_label_comparability_established": "false",
                    "global_source_action_coverage_complete": "false",
                    "global_label_comparability_gate_passed": "false",
                }

            if len(seen) != expected_rows:
                raise BuildError(f"v8_row_count_mismatch:{len(seen)}:{expected_rows}")
            extra_action = set(action_by_sample) - seen
            extra_path = set(path_by_sample) - seen
            extra_twse = set(twse_by_sample) - seen
            if extra_action or extra_path or extra_twse:
                raise BuildError(
                    "orphaned_sidecar_samples:"
                    f"action={len(extra_action)}:path={len(extra_path)}:twse={len(extra_twse)}"
                )

    return generate(), summary


def _counter_dict(counter: Counter[str]) -> dict[str, int]:
    return {str(key): int(counter[key]) for key in sorted(counter)}


def _json_to_path(path: Path, payload: dict[str, Any]) -> None:
    with path.open("xb") as stream:
        stream.write(_json_bytes(payload))


def _write_text(path: Path, text: str) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def build(args: argparse.Namespace) -> dict[str, Any]:
    repo = Path(__file__).resolve().parents[2]
    v8_path = _resolve_repo_path(repo, args.v8_zip)
    raw_path = _resolve_repo_path(repo, args.raw_path_zip)
    action_path = _resolve_repo_path(repo, args.action_coverage_zip)
    twse_path = _resolve_repo_path(repo, args.twse_crosswalk_zip)
    target_dir, stage_dir = _safe_output_paths(repo, args.output_dir)

    input_specs = [
        ("v8", v8_path, V8_SHA256, "manifest.json", V8_SCHEMA),
        ("raw_path", raw_path, RAW_PATH_SHA256, "manifest.json", RAW_PATH_SCHEMA),
        (
            "action_coverage",
            action_path,
            ACTION_COVERAGE_SHA256,
            "manifest.json",
            ACTION_COVERAGE_SCHEMA,
        ),
        (
            "twse_crosswalk",
            twse_path,
            TWSE_CROSSWALK_SHA256,
            "manifest.json",
            TWSE_CROSSWALK_SCHEMA,
        ),
    ]
    input_display_paths = {
        "v8": args.v8_zip,
        "raw_path": args.raw_path_zip,
        "action_coverage": args.action_coverage_zip,
        "twse_crosswalk": args.twse_crosswalk_zip,
    }
    output_display_path = _display_repo_path(repo, args.output_dir)
    archives: dict[str, zipfile.ZipFile] = {}
    stage_created = False
    try:
        manifests: dict[str, dict[str, Any]] = {}
        for label, path, expected_hash, member, expected_schema in input_specs:
            archive = _verify_archive(path, expected_hash, label)
            archives[label] = archive
            manifest = _read_json_member(archive, member)
            if manifest.get("schema_version") != expected_schema:
                raise BuildError(f"unexpected_{label}_schema:{manifest.get('schema_version')}")
            manifests[label] = manifest

        v8_manifest = manifests["v8"]
        target_field = v8_manifest.get("primary_target", {}).get("field")
        if target_field != "forward_excess_return_total_return_bp":
            raise BuildError(f"unexpected_primary_target:{target_field}")
        v8_rows = int(v8_manifest["artifacts"]["arena_liquid150_dataset.csv.gz"]["row_count"])
        if v8_rows != 453450:
            raise BuildError(f"unexpected_v8_row_count:{v8_rows}")

        action_report = _read_json_member(archives["action_coverage"], "coverage_report.json")
        path_report = _read_json_member(archives["raw_path"], "path_coverage_report.json")
        twse_report = _read_json_member(archives["twse_crosswalk"], "crosswalk_report.json")
        action_counts = action_report.get("counts", {})
        path_counts = path_report.get("counts", {})
        twse_counts = twse_report.get("counts", {})
        if action_counts.get("sample_windows") != v8_rows:
            raise BuildError("action_coverage_parent_count_mismatch")
        if path_counts.get("sample_rows") != v8_rows:
            raise BuildError("raw_path_parent_count_mismatch")

        action_by_sample = _load_keyed_member(
            archives["action_coverage"],
            "sample_window_action_coverage.csv.gz",
            ACTION_FIELDS,
            v8_rows,
        )
        path_by_sample = _load_keyed_member(
            archives["raw_path"],
            "sample_windows.csv.gz",
            PATH_FIELDS,
            v8_rows,
        )
        twse_by_sample, twse_event_type_counts = _aggregate_twse_events(
            archives["twse_crosswalk"],
            "sample_window_twse_action_event_crosswalk.csv.gz",
            int(twse_counts.get("sample_window_event_rows", -1)),
            MATURE_LABEL_STATUS,
        )
        if len(twse_by_sample) != int(twse_counts.get("distinct_sample_windows_with_external_event", -1)):
            raise BuildError("twse_distinct_sample_window_count_mismatch")
        if sum(twse_event_type_counts.values()) != int(twse_counts.get("sample_window_event_rows", -1)):
            raise BuildError("twse_event_type_count_mismatch")

        for status, expected_count in ACTION_PATH_STATUS_COUNTS.items():
            report_count = action_counts.get("sample_window_action_path_status_counts", {}).get(status)
            if report_count != expected_count:
                raise BuildError(f"action_status_report_contract_changed:{status}:{report_count}")

        for label, archive in archives.items():
            archive.close()
        archives.clear()

        # Reopen only v8 after sidecars are indexed; the stream emits the parent order.
        v8_archive = _verify_archive(v8_path, V8_SHA256, "v8_second_read")
        try:
            rows, summary = _build_rows(
                v8_archive,
                action_by_sample,
                path_by_sample,
                twse_by_sample,
                target_field,
                v8_rows,
            )
            stage_dir.mkdir(parents=True, exist_ok=False)
            stage_created = True
            ledger_path = stage_dir / "arena_liquid150_action_label_disposition.csv.gz"
            ledger_rows, ledger_columns = _write_gzip_csv(ledger_path, rows)
        finally:
            v8_archive.close()

        summary["label_status_counts"] = _counter_dict(summary["label_status_counts"])
        summary["label_disposition_counts"] = _counter_dict(summary["label_disposition_counts"])
        summary["action_path_candidate_status_counts"] = _counter_dict(
            summary["action_path_candidate_status_counts"]
        )
        summary["source_coverage_completeness_counts"] = _counter_dict(
            summary["source_coverage_completeness_counts"]
        )
        summary["raw_price_path_status_counts"] = _counter_dict(
            summary["raw_price_path_status_counts"]
        )
        summary["orthogonal_quality_flags"] = _counter_dict(
            summary["orthogonal_quality_flags"]
        )
        summary["external_twse_event_type_counts"] = _counter_dict(
            summary["external_twse_event_type_counts"]
        )
        if summary["row_count"] != v8_rows or ledger_rows != v8_rows:
            raise BuildError(f"output_row_count_mismatch:{ledger_rows}:{v8_rows}")
        if sum(summary["label_disposition_counts"].values()) != v8_rows:
            raise BuildError("primary_disposition_not_mutually_exclusive")
        if summary["exploratory_candidate_label_present_rows"] != int(
            v8_manifest["primary_target"]["matured_rows_after_open_endpoint_recovery"]
        ):
            raise BuildError("mature_candidate_label_count_mismatch")
        if summary["action_path_candidate_status_counts"] != ACTION_PATH_STATUS_COUNTS:
            raise BuildError("action_status_counts_differ_from_frozen_report")
        if summary["orthogonal_quality_flags"]["external_twse_event_any"] != int(
            twse_counts["distinct_sample_windows_with_external_event"]
        ):
            raise BuildError("twse_joined_sample_window_count_mismatch")
        if summary["external_twse_mature_parent_label_event_rows"] != int(
            twse_counts["sample_window_rows_with_mature_parent_label"]
        ):
            raise BuildError("twse_mature_parent_label_count_mismatch")

        report = {
            "status": "passed_candidate_label_disposition_build",
            "scope": "read_only_sample_level_disposition_of_existing_v8_labels",
            "row_count": v8_rows,
            "primary_target_field": target_field,
            "primary_disposition_counts_mutually_exclusive": True,
            "orthogonal_quality_flags_may_overlap": True,
            "label_status_counts": summary["label_status_counts"],
            "label_disposition_counts": summary["label_disposition_counts"],
            "action_path_candidate_status_counts": summary[
                "action_path_candidate_status_counts"
            ],
            "source_coverage_completeness_counts": summary[
                "source_coverage_completeness_counts"
            ],
            "raw_price_path_status_counts": summary["raw_price_path_status_counts"],
            "orthogonal_quality_flags": summary["orthogonal_quality_flags"],
            "external_twse_event_type_counts": summary["external_twse_event_type_counts"],
            "external_twse_sample_windows": len(twse_by_sample),
            "external_twse_sample_windows_with_mature_parent_label": summary[
                "orthogonal_quality_flags"
            ]["external_twse_mature_parent_label_any"],
            "external_twse_mature_parent_label_event_rows": summary[
                "external_twse_mature_parent_label_event_rows"
            ],
            "twse_crosswalk_report_mature_parent_label_event_rows": int(
                twse_counts["sample_window_rows_with_mature_parent_label"]
            ),
            "external_twse_event_rows": int(twse_counts["sample_window_event_rows"]),
            "target_value_present_rows": summary["target_value_present_rows"],
            "exploratory_candidate_label_present_rows": summary[
                "exploratory_candidate_label_present_rows"
            ],
            "no_captured_event_means_no_action": False,
            "candidate_price_scale_ratio_applied": False,
            "action_adjustment_applied_by_this_build": False,
            "label_values_recomputed": False,
            "formal_database_written": False,
            "training_performed": False,
            "input_archives": {
                label: {
                    "path": _display_repo_path(repo, input_display_paths[label]),
                    "sha256": expected_hash,
                }
                for label, _path, expected_hash, _member, _schema in input_specs
            },
        }
        report_path = stage_dir / "action_label_disposition_report.json"
        _json_to_path(report_path, report)

        manifest = {
            "schema_version": "baldr.arena.liquid150_action_label_disposition.v1",
            "status": "complete_research_candidate_not_label_recalculation",
            "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "key": ["sample_id"],
            "parent_v8": {
                "schema_version": V8_SCHEMA,
                "archive_sha256": V8_SHA256,
                "row_count": v8_rows,
                "target_field": target_field,
            },
            "input_archives": report["input_archives"],
            "qualification": {
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "row_label_comparability_established": False,
                "p1_portfolio_performance_eligible": False,
                "net_return_computable": False,
            },
            "semantics": {
                "no_captured_event": "source_scope_incomplete; does not imply no action or factor one",
                "external_twse_candidates": "candidate events only; factor candidates are not applied",
                "raw_price_path": "unadjusted; completeness flags describe raw OHLC availability only",
                "primary_disposition": "mutually exclusive row disposition using documented precedence",
                "orthogonal_flags": "may overlap and must not be summed as mutually exclusive groups",
                "target_values": "copied from parent v8 without recomputation",
            },
            "artifacts": {
                "arena_liquid150_action_label_disposition.csv.gz": {
                    "sha256": _sha256_file(ledger_path),
                    "row_count": ledger_rows,
                    "columns": ledger_columns,
                },
                "action_label_disposition_report.json": {
                    "sha256": _sha256_file(report_path),
                },
            },
        }
        manifest_path = stage_dir / "manifest.json"
        _json_to_path(manifest_path, manifest)
        readme = """# Baldr Top-150 action/label disposition v1

One row per v8 `sample_id`. This sidecar aligns the frozen v8 label status and candidate value with the existing action-coverage, raw-price-path, and supplemental TWSE event crosswalks.

## Interpretation

- `label_disposition` is a mutually exclusive review bucket. Orthogonal counters and event flags may overlap.
- `no_captured_event_source_scope_incomplete` means the captured source set did not identify an event; it does not mean no corporate action occurred and never means factor 1.
- `external_twse_evidence_json` contains source-event candidates. Candidate scale ratios remain evidence only; no factor is applied.
- `raw_price_path_status` describes unadjusted raw OHLC availability, not corporate-action-adjusted returns or trade execution.
- `raw_ohlc_complete_window` checks that expected sessions all have complete positive OHLC; `raw_path_incomplete_or_unknown_any` is its per-row inverse and is independent of action disposition.
- Parent label values and `label_available_at` are copied as-is. This package does not recompute or correct labels.
- `source_action_coverage_complete=false`, `label_comparability_gate_passed=false`, `row_label_comparability_established=false`, and portfolio/net-return eligibility remain false.
- Use for sample triage and exploratory-label sensitivity only. Do not claim comparable total return, executable portfolio performance, or net return.

The parent v8 ZIP and all input sidecars are immutable and hash-pinned in `manifest.json`. The manifest records build time, so identical inputs can still produce different package hashes across rebuilds. No formal database write, training, or cloud upload is performed by the builder.
"""
        readme_path = stage_dir / "README.md"
        _write_text(readme_path, readme)

        archive_path = stage_dir / "arena_liquid150_action_label_disposition_v1.zip"
        archive_members = [ledger_path, report_path, manifest_path, readme_path]
        with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as output_zip:
            for path in archive_members:
                archive_name = path.name
                compression = zipfile.ZIP_STORED if archive_name.endswith(".gz") else zipfile.ZIP_DEFLATED
                info = zipfile.ZipInfo(archive_name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = compression
                info.external_attr = 0o600 << 16
                output_zip.writestr(info, path.read_bytes(), compress_type=compression)
        with zipfile.ZipFile(archive_path, "r") as check_zip:
            damaged = check_zip.testzip()
            if damaged is not None:
                raise BuildError(f"output_archive_crc_failure:{damaged}")
            expected_members = {path.name: _sha256_file(path) for path in archive_members}
            if set(check_zip.namelist()) != set(expected_members):
                raise BuildError("output_archive_member_set_mismatch")
            for member, expected_hash in expected_members.items():
                actual_hash = _sha256_bytes(check_zip.read(member))
                if actual_hash != expected_hash:
                    raise BuildError(f"output_archive_member_hash_mismatch:{member}")

        receipt = {
            "status": "passed_candidate_label_disposition_build",
            "row_count": ledger_rows,
            "archive_path": f"{output_display_path}/{archive_path.name}",
            "archive_sha256": _sha256_file(archive_path),
            "archive_bytes": archive_path.stat().st_size,
            "manifest_sha256": _sha256_file(manifest_path),
            "report_sha256": _sha256_file(report_path),
            "target_directory": output_display_path,
            "formal_database_written": False,
            "training_performed": False,
        }
        _json_to_path(stage_dir / "build_receipt.json", receipt)
        os.replace(stage_dir, target_dir)
        return receipt
    finally:
        for archive in archives.values():
            archive.close()
        if stage_created and stage_dir.exists() and not target_dir.exists():
            shutil.rmtree(stage_dir)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a sample-level action/label disposition sidecar for frozen Arena v8."
    )
    parser.add_argument("--v8-zip", type=Path, default=V8_DEFAULT)
    parser.add_argument("--raw-path-zip", type=Path, default=RAW_PATH_DEFAULT)
    parser.add_argument("--action-coverage-zip", type=Path, default=ACTION_COVERAGE_DEFAULT)
    parser.add_argument("--twse-crosswalk-zip", type=Path, default=TWSE_CROSSWALK_DEFAULT)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DEFAULT)
    args = parser.parse_args()
    try:
        receipt = build(args)
    except (BuildError, OSError, ValueError, zipfile.BadZipFile) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False, sort_keys=True))
        return 2
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
