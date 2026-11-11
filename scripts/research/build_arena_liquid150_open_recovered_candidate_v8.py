"""Build a create-only v8 candidate bundle with audited stock-open recoveries.

The builder consumes the completed local endpoint/action audits for task
baldr-arena-data-completion-20261108-01. It does not connect to a database,
fetch network data, train a model, or upload anything.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
from itertools import zip_longest
from typing import Any, Iterable, Mapping, Sequence
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
TASK_TEMP = ROOT / ".pytest-owned-temp/baldr-arena-data-completion-20261108-01"
PARENT = ROOT / "output/ml_arena_liquid150_documented_tpex_cash_bonus_20261108_v7/arena_liquid150_full_candidate_matrix_v7.zip"
CAPTURE_DIR = ROOT / "output/arena_missing_stock_open_recovery_20261108_v3"
FACTOR_DIR = ROOT / "output/ml_arena_observed_population_20261108_v12"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8"
EXPECTED_PARENT_SHA256 = "85d20ba6ba82a7e67197571bd3311799c5b3993189f44616173736418d7dcc0c"
PRIMARY_STATUS = "research_candidate_scoped_action_total_return_excess"
MISSING_STATUS = "missing_stock_open_endpoint"
RIGHTS_STATUS = "excluded_rights_consideration_unknown_in_holding_window"
TAIL_STATUS = "label_tail_not_mature"
FULL_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
COMPACT_MEMBER = "arena_liquid150_dataset.csv.gz"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"module_spec_failed:{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


v7 = _load_module("arena_open_recovery_v7", ROOT / "scripts/research/build_arena_liquid150_documented_tpex_cash_bonus_v7.py")
v6 = _load_module("arena_open_recovery_v6", ROOT / "scripts/research/build_arena_liquid150_action_resolved_bundle.py")


class BuildError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _hash_member(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def _fingerprint(digest: Any, row: Mapping[str, str], fields: Sequence[str]) -> None:
    digest.update(json.dumps([row.get(field, "") for field in fields], ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")


def _artifact_record(path: Path, *, row_count: int | None, role: str, columns: Sequence[str] | None = None) -> dict[str, Any]:
    record: dict[str, Any] = {"sha256": _sha256(path), "row_count": row_count, "role": role}
    if columns is not None:
        record["columns"] = list(columns)
    return record


def _load_audits() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    recovery_path = TASK_TEMP / "recovered_open_label_candidate_audit.json"
    capture_audit_path = TASK_TEMP / "open_capture_candidate_coverage_audit.json"
    endpoints_path = TASK_TEMP / "open_capture_endpoint_candidates.csv"
    missing_path = TASK_TEMP / "open_capture_missing_label_candidates.csv"
    factor_path = FACTOR_DIR / "corporate_action_factors_all_sources.csv.gz"
    factor_manifest_path = FACTOR_DIR / "corporate_action_coverage_manifest.json"
    action_manifest_path = FACTOR_DIR / "manifest.json"
    required = (recovery_path, capture_audit_path, endpoints_path, missing_path, factor_path, factor_manifest_path, action_manifest_path)
    if not all(path.is_file() for path in required):
        raise BuildError("required_local_audit_or_factor_source_missing")
    recovery = json.loads(recovery_path.read_text(encoding="utf-8"))
    capture_audit = json.loads(capture_audit_path.read_text(encoding="utf-8"))
    expected_hashes = {
        "capture_audit_sha256": _sha256(capture_audit_path),
        "endpoint_candidates_sha256": _sha256(endpoints_path),
        "missing_label_candidates_sha256": _sha256(missing_path),
        "action_factor_file_sha256": _sha256(factor_path),
    }
    if recovery.get("status") != "passed_recovered_open_label_candidate_audit":
        raise BuildError("recovery_candidate_audit_not_passed")
    for field, expected in expected_hashes.items():
        if recovery.get(field) != expected:
            raise BuildError(f"recovery_audit_input_hash_mismatch:{field}")
    if capture_audit.get("status") != "passed_candidate_coverage_audit" or capture_audit.get("records_and_raw_hashes_verified") is not True:
        raise BuildError("open_capture_candidate_coverage_not_passed")
    if capture_audit.get("parent_package_sha256") != EXPECTED_PARENT_SHA256:
        raise BuildError("open_capture_parent_package_sha_mismatch")
    if capture_audit.get("query_groups_planned_and_completed") != 5184 or capture_audit.get("response_journal_record_count") != 5229:
        raise BuildError("open_capture_receipt_count_mismatch")
    if recovery.get("parent_v7_sha256") != EXPECTED_PARENT_SHA256:
        raise BuildError("recovery_audit_parent_package_sha_mismatch")
    action_manifest = json.loads(action_manifest_path.read_text(encoding="utf-8"))
    if action_manifest.get("action_sources", {}).get("absence_semantics", "").find("does not cover unlisted") < 0:
        raise BuildError("factor_source_absence_semantics_missing")
    return recovery, capture_audit, {
        **expected_hashes,
        "recovery_candidate_audit_sha256": _sha256(recovery_path),
        "factor_coverage_manifest_sha256": _sha256(factor_manifest_path),
        "action_source_manifest_sha256": _sha256(action_manifest_path),
    }


def _candidate_map(recovery: Mapping[str, Any]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    rows = recovery.get("candidate_rows")
    if not isinstance(rows, list) or len(rows) != 2788:
        raise BuildError("candidate_audit_row_count_mismatch")
    all_rows: list[dict[str, Any]] = []
    candidates: dict[str, dict[str, Any]] = {}
    seen_sample_ids: set[str] = set()
    for item in rows:
        if not isinstance(item, dict) or not item.get("sample_id"):
            raise BuildError("candidate_audit_row_invalid")
        sample_id = str(item["sample_id"])
        if sample_id in seen_sample_ids:
            raise BuildError(f"candidate_audit_duplicate_sample_id:{sample_id}")
        seen_sample_ids.add(sample_id)
        all_rows.append(item)
        if str(item.get("candidate_status", "")).startswith("recovered_and_recomputed"):
            candidates[sample_id] = item
    if len(candidates) != 105:
        raise BuildError(f"candidate_target_count_mismatch:{len(candidates)}")
    if sum(row.get("candidate_status") == "recovered_and_recomputed_captured_action_factor" for row in candidates.values()) != 104:
        raise BuildError("captured_action_factor_candidate_count_mismatch")
    if sum(row.get("candidate_status") == "recovered_and_recomputed_documented_tpex_cash_bonus" for row in candidates.values()) != 1:
        raise BuildError("documented_cash_bonus_candidate_count_mismatch")
    return candidates, all_rows


def _verify_target_candidate(candidate: Mapping[str, Any]) -> dict[str, str]:
    required_fields = (
        "candidate_stock_open_entry", "candidate_stock_open_exit", "benchmark_entry_taiex_price_index_open",
        "benchmark_exit_taiex_price_index_open", "benchmark_entry_total_return_open_proxy",
        "benchmark_exit_total_return_open_proxy", "stock_action_factor_product_decimal",
    )
    values: dict[str, Decimal] = {}
    for field in required_fields:
        source_field = field
        if field == "candidate_stock_open_entry":
            source_field = "entry_stock_open"
        elif field == "candidate_stock_open_exit":
            source_field = "exit_stock_open"
        raw = str(candidate.get(source_field) or "").strip()
        try:
            value = Decimal(raw)
        except Exception as exc:
            raise BuildError(f"candidate_numeric_field_invalid:{candidate.get('sample_id')}:{source_field}") from exc
        if not value.is_finite() or value <= 0:
            raise BuildError(f"candidate_numeric_field_not_positive:{candidate.get('sample_id')}:{source_field}")
        values[field] = value
    computed = v6._calculate_targets(
        values["candidate_stock_open_entry"], values["candidate_stock_open_exit"],
        values["benchmark_entry_taiex_price_index_open"], values["benchmark_exit_taiex_price_index_open"],
        values["benchmark_entry_total_return_open_proxy"], values["benchmark_exit_total_return_open_proxy"],
        values["stock_action_factor_product_decimal"],
    )
    for field, value in computed.items():
        if str(candidate.get(field) or "") != str(value):
            raise BuildError(f"candidate_target_recompute_mismatch:{candidate.get('sample_id')}:{field}")
    maturity = f"{candidate['exit_date']}T09:05:00+08:00"
    if candidate.get("label_available_at") != maturity or candidate.get("label_status_after") != PRIMARY_STATUS:
        raise BuildError(f"candidate_maturity_or_status_mismatch:{candidate.get('sample_id')}")
    return {field: str(value) for field, value in computed.items()}


def _copy_source_recovery(output_dir: Path) -> dict[str, Path]:
    result: dict[str, Path] = {}
    fixed = {
        "source_recovery/open_capture_query_plan_v3.csv": CAPTURE_DIR / "query_plan_v3.csv",
        "source_recovery/open_capture_run_manifest_v3.json": CAPTURE_DIR / "run_manifest_v3.json",
        "source_recovery/corporate_action_factors_all_sources.csv.gz": FACTOR_DIR / "corporate_action_factors_all_sources.csv.gz",
        "source_recovery/corporate_action_coverage_manifest.json": FACTOR_DIR / "corporate_action_coverage_manifest.json",
        "source_recovery/corporate_action_v12_manifest.json": FACTOR_DIR / "manifest.json",
        "source_recovery/open_capture_candidate_coverage_audit.json": TASK_TEMP / "open_capture_candidate_coverage_audit.json",
        "source_recovery/open_capture_endpoint_candidates.csv": TASK_TEMP / "open_capture_endpoint_candidates.csv",
        "source_recovery/open_capture_missing_label_candidates.csv": TASK_TEMP / "open_capture_missing_label_candidates.csv",
    }
    for member, source in fixed.items():
        if not source.is_file():
            raise BuildError(f"source_recovery_member_missing:{source}")
        target = output_dir / member
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        result[member] = target
    response_paths = sorted(CAPTURE_DIR.glob("source_responses_*.jsonl"))
    receipt_paths = sorted((CAPTURE_DIR / "batch_receipts").glob("*.json"))
    if len(response_paths) != 8 or len(receipt_paths) != 8 or list(CAPTURE_DIR.glob("source_responses_*.partial")):
        raise BuildError(f"source_recovery_journal_set_invalid:{len(response_paths)}:{len(receipt_paths)}")
    for source in response_paths + receipt_paths:
        relative = source.relative_to(CAPTURE_DIR).as_posix()
        member = f"source_recovery/{relative}"
        target = output_dir / member
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        result[member] = target
    return result


def build(output_dir: Path) -> dict[str, Any]:
    output_dir = output_dir if output_dir.is_absolute() else ROOT / output_dir
    output_dir = Path(os.path.abspath(str(output_dir)))
    output_root = Path(os.path.abspath(str(ROOT / "output")))
    if output_dir == output_root or not output_dir.is_relative_to(output_root):
        raise BuildError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise BuildError(f"output_exists_create_only:{output_dir}")
    if _sha256(PARENT) != EXPECTED_PARENT_SHA256:
        raise BuildError("parent_v7_package_sha256_mismatch")
    recovery, capture_audit, input_hashes = _load_audits()
    candidates, audit_rows = _candidate_map(recovery)
    for candidate in candidates.values():
        _verify_target_candidate(candidate)

    output_dir.mkdir(parents=True, exist_ok=False)
    full_path = output_dir / FULL_MEMBER
    compact_path = output_dir / COMPACT_MEMBER
    candidate_audit_path = output_dir / "target_audit/open_recovered_label_candidates_v1.csv.gz"
    summary_path = output_dir / "target_audit/open_recovered_label_recovery_summary_v1.json"
    manifest_path = output_dir / "manifest.json"
    quality_path = output_dir / "quality_report.md"
    readme_path = output_dir / "README_COLAB.md"
    package_path = output_dir / "arena_liquid150_full_candidate_matrix_v8.zip"
    for path in (candidate_audit_path, summary_path):
        path.parent.mkdir(parents=True, exist_ok=True)

    recovery_summary = {key: value for key, value in recovery.items() if key != "candidate_rows"}
    _write_json(summary_path, recovery_summary)
    source_files = _copy_source_recovery(output_dir)
    audit_fields = sorted({str(key) for row in audit_rows for key in row})
    v7._write_gzip_csv(candidate_audit_path, audit_fields, audit_rows)

    with ZipFile(PARENT, "r") as parent:
        if parent.testzip():
            raise BuildError("parent_v7_zip_crc_failed")
        manifest = json.loads(parent.read("manifest.json").decode("utf-8"))
        artifacts = dict(manifest.get("artifacts") or {})
        full_record = dict(artifacts.get(FULL_MEMBER) or {})
        compact_record = dict(artifacts.get(COMPACT_MEMBER) or {})
        if _hash_member(parent, FULL_MEMBER) != full_record.get("sha256") or _hash_member(parent, COMPACT_MEMBER) != compact_record.get("sha256"):
            raise BuildError("parent_matrix_member_hash_mismatch")
        if manifest.get("primary_target", {}).get("field") != "forward_excess_return_total_return_bp":
            raise BuildError("parent_primary_target_contract_mismatch")
        compact_fields = list(compact_record.get("columns") or [])
        if not compact_fields:
            raise BuildError("parent_compact_projection_fields_missing")

        full_fields: list[str] = []
        core_features = list(manifest.get("core_feature_allowlist") or manifest.get("core_features") or [])
        if not core_features:
            core_features = [
                "momentum20_adjusted_close_bp", "volatility20_adjusted_close_bp", "volume_change20_bp",
                "turnover_amount_change20_bp", "market_breadth_60ma_bp", "taiex_price_return20_bp",
                "taiex_realized_volatility20_bp", "taiex_price_return60_bp", "volume_average20_shares",
                "turnover_amount_average20_twd",
            ]
        non_target_fields: list[str] = []
        core_before = hashlib.sha256()
        core_after = hashlib.sha256()
        non_target_before = hashlib.sha256()
        non_target_after = hashlib.sha256()
        status_before: dict[str, int] = {}
        status_after: dict[str, int] = {}
        row_count = 0
        changed_rows = 0
        seen_candidates: set[str] = set()

        with parent.open(FULL_MEMBER, "r") as raw:
            compressed = gzip.GzipFile(fileobj=raw, mode="rb")
            text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
            reader = csv.DictReader(text)
            if not reader.fieldnames:
                raise BuildError("parent_full_matrix_header_missing")
            full_fields = list(reader.fieldnames)
            expected_columns = set(v7.PRIMARY_VALUE_FIELDS) | {"label_status", *v7.SCOPED_VALUE_FIELDS, "scoped_action_candidate_label_status"}
            if not expected_columns.issubset(set(full_fields)):
                raise BuildError("parent_full_matrix_target_columns_missing")
            non_target_fields = [field for field in full_fields if field not in expected_columns]

            def updated_rows() -> Iterable[Mapping[str, Any]]:
                nonlocal row_count, changed_rows
                for row in reader:
                    row_count += 1
                    sample_id = str(row.get("sample_id") or "")
                    status = str(row.get("label_status") or "")
                    status_before[status] = status_before.get(status, 0) + 1
                    for feature in core_features:
                        _fingerprint(core_before, row, [feature])
                    _fingerprint(non_target_before, row, non_target_fields)
                    candidate = candidates.get(sample_id)
                    if candidate is not None:
                        if sample_id in seen_candidates:
                            raise BuildError(f"duplicate_parent_candidate_sample:{sample_id}")
                        if row.get("label_status") != MISSING_STATUS or any(row.get(field) for field in v7.PRIMARY_VALUE_FIELDS + v7.SCOPED_VALUE_FIELDS):
                            raise BuildError(f"candidate_parent_label_not_empty:{sample_id}")
                        for field in ("symbol", "decision_date", "decision_at", "entry_date", "exit_date"):
                            if str(row.get(field) or "") != str(candidate.get(field) or ""):
                                raise BuildError(f"candidate_parent_identity_mismatch:{sample_id}:{field}")
                        computed = _verify_target_candidate(candidate)
                        target_map = {
                            "stock_total_return_bp": "stock_total_return_bp",
                            "benchmark_price_return_bp": "benchmark_price_return_bp",
                            "forward_excess_return_bp": "forward_excess_return_bp",
                            "benchmark_total_return_bp": "benchmark_total_return_bp",
                            "forward_excess_return_total_return_bp": "forward_excess_return_total_return_bp",
                        }
                        for field, source in target_map.items():
                            row[field] = computed[source]
                        row["stock_action_factor_product_decimal"] = str(candidate["stock_action_factor_product_decimal"])
                        row["label_available_at"] = str(candidate["label_available_at"])
                        row["label_status"] = PRIMARY_STATUS
                        row["scoped_action_candidate_target_bp"] = computed["forward_excess_return_total_return_bp"]
                        row["scoped_action_candidate_label_available_at"] = str(candidate["label_available_at"])
                        row["scoped_action_candidate_label_status"] = PRIMARY_STATUS
                        seen_candidates.add(sample_id)
                        changed_rows += 1
                    new_status = str(row.get("label_status") or "")
                    status_after[new_status] = status_after.get(new_status, 0) + 1
                    for feature in core_features:
                        _fingerprint(core_after, row, [feature])
                    _fingerprint(non_target_after, row, non_target_fields)
                    yield row

            v7._write_gzip_csv(full_path, full_fields, updated_rows())
            text.close()
            compressed.close()
            raw.close()

        expected_before = {PRIMARY_STATUS: 439822, RIGHTS_STATUS: 7690, TAIL_STATUS: 3150, MISSING_STATUS: 2788}
        expected_after = {PRIMARY_STATUS: 439927, RIGHTS_STATUS: 7690, TAIL_STATUS: 3150, MISSING_STATUS: 2683}
        if row_count != 453450 or changed_rows != 105 or seen_candidates != set(candidates):
            raise BuildError(f"matrix_candidate_coverage_mismatch:{row_count}:{changed_rows}:{len(seen_candidates)}")
        if status_before != expected_before or status_after != expected_after:
            raise BuildError(f"matrix_label_status_counts_mismatch:{status_before}:{status_after}")
        if core_before.digest() != core_after.digest():
            raise BuildError("core_feature_stream_changed")
        if non_target_before.digest() != non_target_after.digest():
            raise BuildError("non_target_value_stream_changed")
        core_hash = core_after.hexdigest()
        non_target_hash = non_target_after.hexdigest()

        compact_count = 0
        with gzip.open(full_path, "rt", encoding="utf-8", newline="") as source:
            compact_reader = csv.DictReader(source)

            def projected_rows() -> Iterable[Mapping[str, Any]]:
                nonlocal compact_count
                for row in compact_reader:
                    compact_count += 1
                    yield {field: row.get(field, "") for field in compact_fields}

            v7._write_gzip_csv(compact_path, compact_fields, projected_rows())
        if compact_count != row_count:
            raise BuildError(f"compact_projection_row_count_mismatch:{compact_count}:{row_count}")

        generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest["schema_version"] = "baldr.arena.liquid150_open_recovered_candidate.v8"
        manifest["status"] = "complete_candidate_bundle_with_105_recovered_stock_open_labels"
        manifest["generated_at_utc"] = generated
        manifest["parent_dataset"] = {
            "archive": PARENT.name, "archive_sha256": EXPECTED_PARENT_SHA256,
            "matrix_member": FULL_MEMBER, "matrix_member_sha256": full_record.get("sha256"),
            "sample_rows": row_count, "schema_version": "baldr.arena.liquid150_documented_tpex_cash_bonus.v7",
        }
        counts = dict(manifest.get("counts") or {})
        counts.update({
            "row_count": row_count,
            "matured_primary_target_rows_after_action_and_rights_resolution": 439927,
            "matured_primary_target_rows_before_open_recovery": 439822,
            "matured_primary_target_rows_after_open_recovery": 439927,
            "recovered_stock_open_target_rows": 105,
            "primary_target_status_counts_before_open_recovery": expected_before,
            "primary_target_status_counts_after": expected_after,
            "remaining_missing_stock_open_rows": 2683,
            "rows_with_both_opens_but_unsafe_zero_event_factor_inference": 2008,
            "recovered_captured_action_factor_rows": 104,
            "recovered_documented_tpex_cash_bonus_rows": 1,
        })
        manifest["counts"] = counts
        primary_target = dict(manifest.get("primary_target") or {})
        primary_target["matured_rows_after_open_endpoint_recovery"] = 439927
        primary_target["maturity_rule"] = (
            "T+21 09:05:00+08:00. This v8 candidate adds 104 rows with one captured, non-ambiguous action factor and both recovered official stock opens, plus one previously documented TPEx cash-only employee-bonus row. Source capture time is provenance only and does not replace label maturity."
        )
        manifest["primary_target"] = primary_target
        manifest["open_endpoint_recovery"] = {
            "status": "candidate_stock_open_endpoints_recovered_and_recomputed",
            "parent_v7_sha256": EXPECTED_PARENT_SHA256,
            "official_query_groups_completed": 5184,
            "response_journal_records": 5229,
            "unique_symbol_date_endpoints": 5060,
            "unique_positive_open_endpoints": 4462,
            "cross_market_positive_open_conflicts": 0,
            "missing_label_rows_with_both_stock_opens": 2116,
            "new_primary_labels": 105,
            "factor_source_rows_with_unproven_zero_event_windows_left_missing": 2008,
            "unresolved_rights_rows_left_missing": 3,
            "twse_action_gap_rows_with_entry_open_still_missing": 6,
            "label_maturity_rule": "exit_date T+21 open at 09:05:00+08:00; not capture time",
            "capture_audit_sha256": input_hashes["capture_audit_sha256"],
            "endpoint_candidates_sha256": input_hashes["endpoint_candidates_sha256"],
            "missing_label_candidates_sha256": input_hashes["missing_label_candidates_sha256"],
            "action_factor_file_sha256": input_hashes["action_factor_file_sha256"],
            "recovery_candidate_audit_sha256": input_hashes["recovery_candidate_audit_sha256"],
            "factor_coverage_manifest_sha256": input_hashes["factor_coverage_manifest_sha256"],
            "action_source_manifest_sha256": input_hashes["action_source_manifest_sha256"],
            "raw_response_journals_included": True,
            "formal_database_written": False, "model_training_performed": False, "cloud_upload_performed": False,
        }
        manifest["qualification"] = dict(manifest.get("qualification") or {})
        manifest["qualification"].update({
            "formal_database_written": False, "model_training_performed": False,
            "cloud_upload_performed": False, "gemini_or_agy_called": False,
            "parent_package_modified": False,
        })
        manifest["dataset_scope"] = (
            "daily local-observed liquid Top-150; 10 complete core price-volume-market features; "
            "v7 labels plus 105 individually auditable recovered stock-open labels; source-bounded action factors only"
        )
        manifest["limitations"] = list(manifest.get("limitations") or []) + [
            "Official TWSE/TPEx query responses recover both positive stock opens for 2,116 of 2,788 missing-label rows; only 105 rows pass the action-factor and source-evidence rules for recomputation.",
            "2,008 rows with both stock opens but no captured action event remain unlabeled because listed-source absence does not prove factor 1 or complete corporate-action coverage.",
            "Three TPEx rights-consideration windows remain excluded; six TWSE special-action rows still lack an entry open; 2,683 missing-stock-open labels remain.",
            "This is a research candidate package. It does not certify complete corporate-action coverage, historical tradability, costs, production suitability, or training eligibility.",
        ]

        artifacts["target_audit/open_recovered_label_candidates_v1.csv.gz"] = _artifact_record(
            candidate_audit_path, row_count=len(audit_rows), role="all 2,788 missing-label recovery decisions; only passed candidates update targets", columns=audit_fields
        )
        artifacts["target_audit/open_recovered_label_recovery_summary_v1.json"] = _artifact_record(
            summary_path, row_count=None, role="recovery counts and source hash summary"
        )
        for member, path in source_files.items():
            row_count_value = None
            if member.endswith("open_capture_endpoint_candidates.csv"):
                row_count_value = 5060
            elif member.endswith("open_capture_missing_label_candidates.csv"):
                row_count_value = 2788
            elif member.endswith("corporate_action_factors_all_sources.csv.gz"):
                row_count_value = 19407
            artifacts[member] = _artifact_record(path, row_count=row_count_value, role="source recovery provenance only; never a feature or sample-selection input")

        for member, path, columns in ((FULL_MEMBER, full_path, full_fields), (COMPACT_MEMBER, compact_path, compact_fields)):
            record = dict(artifacts.get(member) or {})
            record.update({
                "sha256": _sha256(path), "row_count": row_count, "column_count": len(columns), "columns": columns,
                "primary_target_values_recomputed": int(record.get("primary_target_values_recomputed") or 0) + 105,
            })
            if member == FULL_MEMBER:
                record["core_feature_value_stream_sha256"] = core_hash
                record["non_target_value_stream_sha256"] = non_target_hash
            artifacts[member] = record
        manifest["artifacts"] = artifacts
        _write_json(manifest_path, manifest)
        quality_path.write_text(
            "# Arena Top-150 recovered-open candidate v8\n\n"
            f"- Matrix: {row_count:,} rows × {len(full_fields)} columns; compact projection {len(compact_fields)} columns.\n"
            "- Core price-volume-market features and all non-target fields are unchanged from v7.\n"
            "- Recovered official stock opens for 2,116 of 2,788 rows previously missing a stock-open target endpoint.\n"
            "- Recomputed 105 primary labels: 104 with one captured, non-ambiguous action factor; one 6472 event supported by the existing issuer-document cash-only resolution.\n"
            "- Primary labels: 439,822 → 439,927; missing-stock-open labels: 2,788 → 2,683.\n"
            "- 2,008 rows have both opens but remain unlabeled because no captured action factor cannot be assumed to equal 1. Three rights-consideration windows and six TWSE action-gap rows also remain unresolved.\n"
            "- Labels use T+1 to T+21 opens, Decimal precision 50, integer bp, ROUND_HALF_EVEN, and the existing TAIEX total-return-index open proxy. Maturity remains exit-date 09:05:00+08:00.\n"
            "- Original response journals, query receipts, endpoint map, factor source file, and source coverage manifest are included for audit.\n"
            "- No formal database write, model training, Colab upload, Gemini, or AGY call was performed.\n",
            encoding="utf-8", newline="\n",
        )
        readme_path.write_text(
            "# Colab data package v8 (candidate labels only)\n\n"
            "Load `arena_liquid150_dataset.csv.gz` for the compact matrix or `arena_liquid150_full_candidate_matrix.csv.gz` for full provenance columns.\n\n"
            "Use only the manifest core-feature allowlist as inputs. The target is `forward_excess_return_total_return_bp`; require `label_status` equal to `research_candidate_scoped_action_total_return_excess` and non-empty `label_available_at`. Split and purge using `decision_at` and `label_available_at`. Treat source-recovery members as audit evidence, never as model features.\n\n"
            "This package adds 105 labels to v7 but still has 2,683 missing stock-open labels and incomplete corporate-action coverage. It does not include or enable a real-data training runner. Read the manifest, quality report, and limitations before any experiment.\n",
            encoding="utf-8", newline="\n",
        )

        additions: dict[str, Path] = {
            "manifest.json": manifest_path, "quality_report.md": quality_path, "README_COLAB.md": readme_path,
            FULL_MEMBER: full_path, COMPACT_MEMBER: compact_path,
            "target_audit/open_recovered_label_candidates_v1.csv.gz": candidate_audit_path,
            "target_audit/open_recovered_label_recovery_summary_v1.json": summary_path,
        }
        additions.update(source_files)
        with ZipFile(package_path, "x", compression=ZIP_STORED, allowZip64=True) as output:
            replaced = set(additions)
            for info in parent.infolist():
                if info.filename in replaced:
                    continue
                with parent.open(info.filename, "r") as source, output.open(info.filename, "w", force_zip64=True) as target_stream:
                    shutil.copyfileobj(source, target_stream, length=1024 * 1024)
            for member, path in additions.items():
                compression = ZIP_DEFLATED if path.suffix in {".json", ".csv", ".md", ".jsonl"} else ZIP_STORED
                output.write(path, arcname=member, compress_type=compression)

    with ZipFile(package_path, "r") as package:
        bad_member = package.testzip()
        if bad_member:
            raise BuildError(f"output_zip_crc_failed:{bad_member}")
        if package.namelist().count(FULL_MEMBER) != 1 or package.namelist().count(COMPACT_MEMBER) != 1:
            raise BuildError("output_matrix_member_count_invalid")
        if _hash_member(package, FULL_MEMBER) != manifest["artifacts"][FULL_MEMBER]["sha256"]:
            raise BuildError("output_full_matrix_sha_mismatch")
        if _hash_member(package, COMPACT_MEMBER) != manifest["artifacts"][COMPACT_MEMBER]["sha256"]:
            raise BuildError("output_compact_matrix_sha_mismatch")
        if _hash_member(package, "target_audit/open_recovered_label_candidates_v1.csv.gz") != _sha256(candidate_audit_path):
            raise BuildError("output_target_audit_sha_mismatch")
        readback_counts: dict[str, int] = {}
        readback_candidates: dict[str, dict[str, str]] = {}
        for row in v7._csv_member(package, FULL_MEMBER):
            label_status = str(row.get("label_status") or "")
            readback_counts[label_status] = readback_counts.get(label_status, 0) + 1
            if row.get("sample_id") in candidates:
                readback_candidates[str(row["sample_id"])] = row
        if readback_counts != expected_after or set(readback_candidates) != set(candidates):
            raise BuildError("output_status_or_candidate_coverage_mismatch")
        for sample_id, candidate in candidates.items():
            row = readback_candidates[sample_id]
            expected_target = str(candidate["forward_excess_return_total_return_bp"])
            if row.get("forward_excess_return_total_return_bp") != expected_target or row.get("label_available_at") != candidate["label_available_at"]:
                raise BuildError(f"output_candidate_target_readback_mismatch:{sample_id}")
        full_rows = v7._csv_member(package, FULL_MEMBER)
        compact_rows = v7._csv_member(package, COMPACT_MEMBER)
        full_iter = iter(full_rows)
        compact_iter = iter(compact_rows)
        parity_rows = 0
        for full_row, compact_row in zip_longest(full_iter, compact_iter):
            if full_row is None or compact_row is None:
                raise BuildError("compact_full_row_count_mismatch")
            if any(full_row.get(field, "") != compact_row.get(field, "") for field in compact_fields):
                raise BuildError(f"compact_full_projection_mismatch:{parity_rows}")
            parity_rows += 1
        if parity_rows != row_count:
            raise BuildError(f"compact_full_parity_count_mismatch:{parity_rows}:{row_count}")

    if _sha256(PARENT) != EXPECTED_PARENT_SHA256:
        raise BuildError("parent_v7_changed_during_build")
    receipt = {
        "status": "passed_v8_candidate_package_validation",
        "package_path": str(package_path), "package_sha256": _sha256(package_path), "package_size_bytes": package_path.stat().st_size,
        "parent_v7_sha256": EXPECTED_PARENT_SHA256, "parent_v7_modified": False,
        "matrix_rows": row_count, "matrix_columns": len(full_fields), "compact_columns": len(compact_fields),
        "candidate_labels_recomputed": changed_rows, "label_status_counts_before": expected_before, "label_status_counts_after": expected_after,
        "core_feature_stream_unchanged": True, "non_target_stream_unchanged": True, "compact_full_projection_rows_checked": parity_rows,
        "source_capture_audit_sha256": input_hashes["capture_audit_sha256"],
        "endpoint_candidates_sha256": input_hashes["endpoint_candidates_sha256"],
        "action_factor_file_sha256": input_hashes["action_factor_file_sha256"],
        "action_source_manifest_sha256": input_hashes["action_source_manifest_sha256"],
        "recovery_candidate_audit_sha256": input_hashes["recovery_candidate_audit_sha256"],
        "formal_database_written": False, "model_training_performed": False, "cloud_upload_performed": False,
        "gemini_or_agy_called": False,
    }
    receipt_path = output_dir / "build_receipt.json"
    _write_json(receipt_path, receipt)
    return receipt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the isolated v8 Arena candidate package from audited local recovery evidence.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        receipt = build(args.output_dir)
    except Exception as exc:
        print(f"build_error:{type(exc).__name__}:{exc}", file=sys.stderr)
        return 1
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
