"""Build an immutable Top-150 package with TWSE action gaps quarantined and strict TPEx rights labels merged."""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
from typing import Any, Iterable, Mapping, Sequence
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PARENT = ROOT / (
    "output/ml_arena_liquid150_action_gap_safe_20261108_v3/"
    "arena_liquid150_full_candidate_matrix_v3.zip"
)
DEFAULT_RIGHTS_AUDIT = ROOT / (
    "output/ml_arena_liquid150_rights_resolved_20261108_v5_final/"
    "tpex_pure_bonus_target_merge_v1.csv.gz"
)
DEFAULT_RIGHTS_SOURCE_ARCHIVE = ROOT / (
    "output/ml_arena_liquid150_rights_resolved_20261108_v5_final/"
    "arena_liquid150_full_candidate_matrix_v5.zip"
)
DEFAULT_OUTPUT_DIR = ROOT / "output/ml_arena_liquid150_action_gap_rights_safe_20261108_v4"

MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
TWSE_ACTION_AUDIT_MEMBER = "target_audit/twse_action_gap_target_audit_v1.csv.gz"
RIGHTS_MERGE_AUDIT_MEMBER = "target_audit/tpex_pure_bonus_target_merge_v1.csv.gz"
RIGHTS_MERGE_AUDIT_NAME = "tpex_pure_bonus_target_merge_v1.csv.gz"
PRIMARY_STATUS = "research_candidate_scoped_action_total_return_excess"
RIGHTS_UNKNOWN_STATUS = "excluded_rights_consideration_unknown_in_holding_window"
ACTION_GAP_STATUS = "action_factor_unavailable_in_holding_window"
MISSING_OPEN_STATUS = "missing_stock_open_endpoint"

CORE_FEATURES = (
    "momentum20_adjusted_close_bp",
    "volatility20_adjusted_close_bp",
    "volume_change20_bp",
    "turnover_amount_change20_bp",
    "market_breadth_60ma_bp",
    "taiex_price_return20_bp",
    "taiex_realized_volatility20_bp",
    "taiex_price_return60_bp",
    "volume_average20_shares",
    "turnover_amount_average20_twd",
)
TARGET_FIELDS = (
    "stock_total_return_bp",
    "benchmark_price_return_bp",
    "forward_excess_return_bp",
    "benchmark_total_return_bp",
    "forward_excess_return_total_return_bp",
    "stock_action_factor_product_decimal",
    "label_available_at",
    "label_status",
    "scoped_action_candidate_target_bp",
    "scoped_action_candidate_label_available_at",
    "scoped_action_candidate_label_status",
)
RIGHTS_REQUIRED_FIELDS = (
    "sample_id",
    "symbol",
    "decision_date",
    "entry_date",
    "exit_date",
    "candidate_rights_source_event_ids_json",
    "candidate_rights_event_count",
    "parent_label_status",
    "candidate_label_status",
    "merge_status",
    "candidate_entry_stock_open",
    "candidate_exit_stock_open",
    "benchmark_entry_taiex_price_index_open",
    "benchmark_exit_taiex_price_index_open",
    "benchmark_entry_total_return_open_proxy",
    "benchmark_exit_total_return_open_proxy",
    "candidate_stock_action_factor_product_decimal",
    "candidate_forward_excess_return_price_index_bp",
    "candidate_forward_excess_return_total_return_bp",
    "recomputed_stock_total_return_bp",
    "recomputed_benchmark_price_return_bp",
    "recomputed_forward_excess_return_bp",
    "recomputed_benchmark_total_return_bp",
    "recomputed_forward_excess_return_total_return_bp",
    "label_available_at_after",
    "label_status_after",
)


class BundleError(ValueError):
    """Raised when a source package or candidate row violates its contract."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_member(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _csv_member(archive: ZipFile, member: str) -> Iterable[dict[str, str]]:
    with archive.open(member, "r") as raw:
        compressed = gzip.GzipFile(fileobj=raw, mode="rb")
        text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
        try:
            yield from csv.DictReader(text)
        finally:
            text.close()
            compressed.close()


def _csv_gzip(path: Path) -> Iterable[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _write_gzip_csv(path: Path, fields: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> int:
    count = 0
    with path.open("xb") as raw:
        compressed = gzip.GzipFile(fileobj=raw, mode="wb", mtime=0)
        text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
        try:
            writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n", extrasaction="raise")
            writer.writeheader()
            for row in rows:
                writer.writerow({field: "" if row.get(field) is None else row.get(field, "") for field in fields})
                count += 1
        finally:
            text.close()
            compressed.close()
    return count


def _parse_decimal(row: Mapping[str, str], field: str) -> Decimal:
    raw = str(row.get(field) or "").strip()
    try:
        value = Decimal(raw)
    except Exception as exc:
        raise BundleError(f"invalid_decimal:{field}:{raw}") from exc
    if not value.is_finite() or value <= 0:
        raise BundleError(f"non_positive_or_non_finite:{field}:{raw}")
    return value


def _round_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _recompute(candidate: Mapping[str, str]) -> dict[str, int]:
    stock_entry = _parse_decimal(candidate, "candidate_entry_stock_open")
    stock_exit = _parse_decimal(candidate, "candidate_exit_stock_open")
    price_entry = _parse_decimal(candidate, "benchmark_entry_taiex_price_index_open")
    price_exit = _parse_decimal(candidate, "benchmark_exit_taiex_price_index_open")
    tri_entry = _parse_decimal(candidate, "benchmark_entry_total_return_open_proxy")
    tri_exit = _parse_decimal(candidate, "benchmark_exit_total_return_open_proxy")
    factor = _parse_decimal(candidate, "candidate_stock_action_factor_product_decimal")
    with localcontext() as context:
        context.prec = 50
        stock_ratio = stock_exit / (stock_entry * factor)
        price_ratio = price_exit / price_entry
        tri_ratio = tri_exit / tri_entry
        return {
            "stock_total_return_bp": _round_bp((stock_ratio - Decimal("1")) * Decimal("10000")),
            "benchmark_price_return_bp": _round_bp((price_ratio - Decimal("1")) * Decimal("10000")),
            "forward_excess_return_bp": _round_bp((stock_ratio - price_ratio) * Decimal("10000")),
            "benchmark_total_return_bp": _round_bp((tri_ratio - Decimal("1")) * Decimal("10000")),
            "forward_excess_return_total_return_bp": _round_bp((stock_ratio - tri_ratio) * Decimal("10000")),
        }


def _fingerprint(digest: Any, row: Mapping[str, str], fields: Sequence[str]) -> None:
    digest.update(
        json.dumps([row.get(field, "") for field in fields], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        + b"\n"
    )


def _read_rights_candidates(path: Path) -> tuple[dict[str, dict[str, str]], str]:
    if not path.is_file():
        raise BundleError(f"rights_audit_missing:{path}")
    candidates: dict[str, dict[str, str]] = {}
    counts: Counter[str] = Counter()
    for row in _csv_gzip(path):
        if set(RIGHTS_REQUIRED_FIELDS) - set(row):
            raise BundleError("rights_merge_audit_schema_incomplete")
        sample_id = str(row.get("sample_id") or "")
        if not sample_id or sample_id in candidates:
            raise BundleError(f"duplicate_or_empty_rights_sample_id:{sample_id}")
        if row.get("parent_label_status") != RIGHTS_UNKNOWN_STATUS:
            raise BundleError(f"rights_parent_status_invalid:{sample_id}")
        status = row.get("candidate_label_status", "")
        if status == PRIMARY_STATUS:
            targets = _recompute(row)
            comparisons = {
                "recomputed_stock_total_return_bp": "stock_total_return_bp",
                "recomputed_benchmark_price_return_bp": "benchmark_price_return_bp",
                "recomputed_forward_excess_return_bp": "forward_excess_return_bp",
                "recomputed_benchmark_total_return_bp": "benchmark_total_return_bp",
                "recomputed_forward_excess_return_total_return_bp": "forward_excess_return_total_return_bp",
            }
            for source_field, target_field in comparisons.items():
                if str(targets[target_field]) != str(row.get(source_field) or ""):
                    raise BundleError(f"rights_formula_mismatch:{sample_id}:{source_field}")
            if row.get("candidate_forward_excess_return_total_return_bp") != row.get(
                "recomputed_forward_excess_return_total_return_bp"
            ):
                raise BundleError(f"rights_primary_candidate_mismatch:{sample_id}")
            maturity = row.get("label_available_at_after", "")
            expected_prefix = f"{row.get('exit_date', '')}T09:05:00"
            if not maturity.startswith(expected_prefix):
                raise BundleError(f"rights_maturity_mismatch:{sample_id}:{maturity}")
            if row.get("label_status_after") != PRIMARY_STATUS:
                raise BundleError(f"rights_after_status_mismatch:{sample_id}")
        elif status == MISSING_OPEN_STATUS:
            if row.get("candidate_forward_excess_return_total_return_bp"):
                raise BundleError(f"missing_endpoint_candidate_has_target:{sample_id}")
            if row.get("candidate_exit_stock_open") or row.get("label_available_at_after"):
                raise BundleError(f"missing_endpoint_candidate_has_exit_or_maturity:{sample_id}")
            if row.get("label_status_after") != MISSING_OPEN_STATUS:
                raise BundleError(f"missing_endpoint_after_status_mismatch:{sample_id}")
        else:
            raise BundleError(f"unknown_rights_candidate_status:{sample_id}:{status}")
        event_ids = json.loads(row.get("candidate_rights_source_event_ids_json") or "[]")
        if not event_ids or len(event_ids) != int(row.get("candidate_rights_event_count") or 0):
            raise BundleError(f"rights_event_provenance_invalid:{sample_id}")
        candidates[sample_id] = row
        counts[status] += 1
    if len(candidates) != 60 or counts[PRIMARY_STATUS] != 57 or counts[MISSING_OPEN_STATUS] != 3:
        raise BundleError(f"rights_candidate_counts_invalid:{len(candidates)}:{dict(counts)}")
    return candidates, _sha256_file(path)


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def build(
    parent_path: Path,
    rights_audit_path: Path,
    rights_source_archive: Path,
    output_dir: Path,
) -> dict[str, Any]:
    if not parent_path.is_file():
        raise BundleError(f"parent_missing:{parent_path}")
    if not rights_source_archive.is_file():
        raise BundleError(f"rights_source_archive_missing:{rights_source_archive}")
    if output_dir.exists():
        raise FileExistsError(f"output_exists_not_overwritten:{output_dir}")
    candidates, source_rights_sha = _read_rights_candidates(rights_audit_path)
    rights_archive_sha = _sha256_file(rights_source_archive)
    with ZipFile(rights_source_archive, "r") as rights_archive:
        bad_rights_member = rights_archive.testzip()
        if bad_rights_member:
            raise BundleError(f"rights_source_zip_crc_failed:{bad_rights_member}")
        rights_manifest = json.loads(rights_archive.read("manifest.json").decode("utf-8"))
        if rights_manifest.get("schema_version") != "baldr.arena.liquid150_action_resolved_tpex_pure_bonus.v5":
            raise BundleError("unexpected_rights_source_schema")
        embedded_rights_sha = _sha256_member(rights_archive, RIGHTS_MERGE_AUDIT_MEMBER)
        if embedded_rights_sha != source_rights_sha:
            raise BundleError("rights_audit_differs_from_source_archive_member")
        source_rights_artifact = (rights_manifest.get("artifacts") or {}).get(RIGHTS_MERGE_AUDIT_MEMBER) or {}
        if source_rights_artifact.get("sha256") != source_rights_sha:
            raise BundleError("rights_source_manifest_sha_mismatch")
    output_dir.mkdir(parents=True, exist_ok=False)
    matrix_path = output_dir / MATRIX_MEMBER
    rights_audit_copy = output_dir / RIGHTS_MERGE_AUDIT_NAME
    shutil.copyfile(rights_audit_path, rights_audit_copy)
    package_path = output_dir / "arena_liquid150_full_candidate_matrix_v4.zip"
    manifest_path = output_dir / "manifest.json"
    report_path = output_dir / "quality_report.md"
    readme_path = output_dir / "README_COLAB.md"

    with ZipFile(parent_path, "r") as parent:
        bad_parent_member = parent.testzip()
        if bad_parent_member:
            raise BundleError(f"parent_zip_crc_failed:{bad_parent_member}")
        manifest = json.loads(parent.read("manifest.json").decode("utf-8"))
        if manifest.get("schema_version") != "baldr.arena.liquid150_action_gap_safe_bundle.v3":
            raise BundleError("unexpected_safe_parent_schema")
        matrix_record = (manifest.get("artifacts") or {}).get(MATRIX_MEMBER) or {}
        if _sha256_member(parent, MATRIX_MEMBER) != matrix_record.get("sha256"):
            raise BundleError("parent_matrix_sha_mismatch")
        action_rows = list(_csv_member(parent, TWSE_ACTION_AUDIT_MEMBER))
        action_ids = {str(row.get("sample_id") or "") for row in action_rows}
        action_ids.discard("")
        if len(action_rows) != 91 or len(action_ids) != 91:
            raise BundleError(f"parent_twse_action_audit_invalid:{len(action_rows)}:{len(action_ids)}")
        rights_action_overlap = action_ids & set(candidates)
        if rights_action_overlap:
            raise BundleError(f"rights_candidate_overlaps_twse_action_gap:{sorted(rights_action_overlap)[:5]}")
        source_manifest = dict(manifest)
        source_matrix_sha = str(matrix_record.get("sha256") or "")
        raw_matrix = parent.open(MATRIX_MEMBER, "r")
        compressed_matrix = gzip.GzipFile(fileobj=raw_matrix, mode="rb")
        source_text = io.TextIOWrapper(compressed_matrix, encoding="utf-8-sig", newline="")
        reader = csv.DictReader(source_text)
        fields = list(reader.fieldnames or [])
        required_fields = set(CORE_FEATURES) | set(TARGET_FIELDS) | {
            "sample_id", "symbol", "decision_date", "entry_date", "exit_date"
        }
        missing_fields = required_fields - set(fields)
        if missing_fields:
            raise BundleError(f"parent_matrix_fields_missing:{sorted(missing_fields)}")
        non_target_fields = [field for field in fields if field not in set(TARGET_FIELDS) | {"label_status"}]
        core_hash = hashlib.sha256()
        non_target_before = hashlib.sha256()
        non_target_after = hashlib.sha256()
        statuses_before: Counter[str] = Counter()
        statuses_after: Counter[str] = Counter()
        row_count = 0
        matured_added = 0
        missing_reclassified = 0
        matched: set[str] = set()
        with matrix_path.open("xb") as raw_out:
            compressed_out = gzip.GzipFile(fileobj=raw_out, mode="wb", mtime=0)
            output_text = io.TextIOWrapper(compressed_out, encoding="utf-8", newline="")
            try:
                writer = csv.DictWriter(output_text, fieldnames=fields, lineterminator="\n", extrasaction="raise")
                writer.writeheader()
                for row in reader:
                    row_count += 1
                    sample_id = str(row.get("sample_id") or "")
                    if not sample_id:
                        raise BundleError(f"empty_parent_sample_id_at_row:{row_count}")
                    _fingerprint(core_hash, row, CORE_FEATURES)
                    _fingerprint(non_target_before, row, non_target_fields)
                    statuses_before[str(row.get("label_status") or "")] += 1
                    candidate = candidates.get(sample_id)
                    if candidate is not None:
                        if sample_id in matched:
                            raise BundleError(f"duplicate_parent_sample_id:{sample_id}")
                        if row.get("label_status") != RIGHTS_UNKNOWN_STATUS:
                            raise BundleError(f"safe_parent_rights_status_mismatch:{sample_id}:{row.get('label_status')}")
                        if row.get("forward_excess_return_total_return_bp"):
                            raise BundleError(f"safe_parent_rights_target_not_blank:{sample_id}")
                        for key in ("symbol", "decision_date", "entry_date", "exit_date"):
                            if str(row.get(key) or "")[:10] != str(candidate.get(key) or "")[:10]:
                                raise BundleError(f"rights_join_identity_mismatch:{sample_id}:{key}")
                        status = candidate.get("candidate_label_status", "")
                        if status == PRIMARY_STATUS:
                            mapping = {
                                "stock_total_return_bp": "recomputed_stock_total_return_bp",
                                "benchmark_price_return_bp": "recomputed_benchmark_price_return_bp",
                                "forward_excess_return_bp": "recomputed_forward_excess_return_bp",
                                "benchmark_total_return_bp": "recomputed_benchmark_total_return_bp",
                                "forward_excess_return_total_return_bp": "recomputed_forward_excess_return_total_return_bp",
                            }
                            for target_field, source_field in mapping.items():
                                row[target_field] = candidate[source_field]
                            row["stock_action_factor_product_decimal"] = candidate[
                                "candidate_stock_action_factor_product_decimal"
                            ]
                            row["label_available_at"] = candidate["label_available_at_after"]
                            row["label_status"] = PRIMARY_STATUS
                            row["scoped_action_candidate_target_bp"] = candidate[
                                "recomputed_forward_excess_return_total_return_bp"
                            ]
                            row["scoped_action_candidate_label_available_at"] = candidate["label_available_at_after"]
                            row["scoped_action_candidate_label_status"] = PRIMARY_STATUS
                            matured_added += 1
                        else:
                            for field in TARGET_FIELDS:
                                if field != "label_status":
                                    row[field] = ""
                            row["label_status"] = MISSING_OPEN_STATUS
                            row["scoped_action_candidate_label_status"] = MISSING_OPEN_STATUS
                            missing_reclassified += 1
                        matched.add(sample_id)
                    writer.writerow(row)
                    _fingerprint(non_target_after, row, non_target_fields)
                    statuses_after[str(row.get("label_status") or "")] += 1
            finally:
                output_text.close()
                compressed_out.close()
        source_text.close()
        compressed_matrix.close()
        raw_matrix.close()

        if row_count != 453450 or len(matched) != 60 or matched != set(candidates):
            raise BundleError(f"rights_join_coverage_invalid:{row_count}:{len(matched)}:{len(candidates)}")
        if matured_added != 57 or missing_reclassified != 3:
            raise BundleError(f"rights_merge_counts_invalid:{matured_added}:{missing_reclassified}")
        expected_before = {
            ACTION_GAP_STATUS: 85,
            RIGHTS_UNKNOWN_STATUS: 7823,
            "label_tail_not_mature": 3150,
            MISSING_OPEN_STATUS: 2784,
            PRIMARY_STATUS: 439608,
        }
        expected_after = {
            ACTION_GAP_STATUS: 85,
            RIGHTS_UNKNOWN_STATUS: 7763,
            "label_tail_not_mature": 3150,
            MISSING_OPEN_STATUS: 2787,
            PRIMARY_STATUS: 439665,
        }
        if dict(statuses_before) != expected_before or dict(statuses_after) != expected_after:
            raise BundleError(f"target_status_counts_invalid:{dict(statuses_before)}:{dict(statuses_after)}")
        core_hash_value = core_hash.hexdigest()
        if core_hash_value != matrix_record.get("core_feature_value_stream_sha256"):
            raise BundleError("core_feature_stream_changed")
        if non_target_before.hexdigest() != non_target_after.hexdigest():
            raise BundleError("non_target_value_stream_changed")
        merge_audit_count = len(candidates)
        if merge_audit_count != 60:
            raise BundleError(f"rights_audit_row_count_invalid:{merge_audit_count}")

        parent_sha = _sha256_file(parent_path)
        manifest["schema_version"] = "baldr.arena.liquid150_action_gap_rights_safe.v4"
        manifest["status"] = "complete_candidate_bundle_with_action_gap_quarantine_and_partial_rights_resolution"
        manifest["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest["inherited_parent_dataset"] = dict(source_manifest.get("parent_dataset") or {})
        manifest["parent_dataset"] = {
            "archive": parent_path.name,
            "archive_sha256": parent_sha,
            "matrix_member": MATRIX_MEMBER,
            "matrix_member_sha256": source_matrix_sha,
            "sample_rows": row_count,
            "schema_version": "baldr.arena.liquid150_action_gap_safe_bundle.v3",
        }
        counts = dict(manifest.get("counts") or {})
        counts.update({
            "row_count": row_count,
            "column_count": len(fields),
            "matured_primary_target_rows_before_rights_merge": 439608,
            "matured_primary_target_rows_after": 439665,
            "primary_target_status_counts_before_rights_merge": dict(statuses_before),
            "primary_target_status_counts_after": dict(statuses_after),
            "rights_unknown_rows_before": 7823,
            "rights_unknown_rows_after": 7763,
            "strict_tpex_pure_bonus_events_merged": 4,
            "strict_tpex_pure_bonus_sample_rows": 60,
            "strict_tpex_pure_bonus_mature_targets_added": 57,
            "strict_tpex_pure_bonus_missing_endpoints": 3,
            "action_gap_primary_targets_withheld": 85,
        })
        manifest["counts"] = counts
        target = dict(manifest.get("primary_target") or {})
        target["matured_rows_after_action_and_rights_resolution"] = 439665
        target["maturity_rule"] = (
            "T+21 09:05:00+08:00; 57 strict TPEx pure-free-bonus target rows retain the candidate sidecar's T+21 maturity. "
            "The action-gap-safe 85 TWSE target rows remain quarantined."
        )
        manifest["primary_target"] = target
        manifest["rights_resolution"] = {
            "status": "strict_tpex_pure_bonus_subset_merged_into_primary_target",
            "source_audit_member": RIGHTS_MERGE_AUDIT_MEMBER,
            "source_audit_sha256": source_rights_sha,
            "source_archive": rights_source_archive.name,
            "source_archive_sha256": rights_archive_sha,
            "source_archive_audit_member": RIGHTS_MERGE_AUDIT_MEMBER,
            "strict_event_count": 4,
            "sample_rows": 60,
            "mature_targets_added": 57,
            "missing_stock_open_rows_preserved": 3,
            "overlap_with_twse_action_gap_rows": 0,
            "event_scope": "TPEx 除權；原始欄明列正數無償配股，現金股利、息值、付費認購、承銷及員工認購／轉增資欄位為零",
            "factor_clock_limit": "source sidecar capture time is 2026-11-08, not a historical publication time; the 57 labels retain T+21 09:05 maturity.",
        }
        manifest["action_gap_quarantine"] = {
            "status": "retained",
            "sample_rows": 91,
            "mature_targets_withheld": 85,
            "missing_stock_open_rows": 6,
            "reason": "The five ordinary-stock event rows do not explicitly capture event-specific share-conversion ratios; the 0050 4:1 notice is separately explicit, but the conservative package keeps the six-event window quarantined pending per-event reconciliation.",
        }
        qualification = dict(manifest.get("qualification") or {})
        qualification.update({
            "strict_tpex_pure_bonus_targets_merged": True,
            "all_rights_consideration_resolved": False,
            "action_gap_targets_quarantined": True,
            "formal_database_written": False,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "gemini_or_agy_called": False,
            "parent_package_modified": False,
        })
        manifest["qualification"] = qualification
        manifest["dataset_scope"] = (
            "daily local-observed liquid Top-150; 10 complete core price-volume-market features; "
            "strict TPEx pure-free-bonus labels merged; 85 unresolved TWSE action-window targets quarantined"
        )
        artifacts = dict(manifest.get("artifacts") or {})
        matrix_artifact = dict(artifacts.get(MATRIX_MEMBER) or {})
        matrix_artifact.update({
            "sha256": _sha256_file(matrix_path),
            "row_count": row_count,
            "column_count": len(fields),
            "columns": fields,
            "core_feature_value_stream_sha256": core_hash_value,
            "non_target_value_stream_sha256": non_target_after.hexdigest(),
            "primary_target_values_recomputed": 57,
            "missing_core_feature_counts_preserved": True,
        })
        artifacts[MATRIX_MEMBER] = matrix_artifact
        artifacts[RIGHTS_MERGE_AUDIT_MEMBER] = {
            "sha256": _sha256_file(rights_audit_copy),
            "row_count": merge_audit_count,
            "role": "strict TPEx rights target merge provenance; never a feature or sample-selection input",
        }
        manifest["artifacts"] = artifacts
        manifest["limitations"] = list(manifest.get("limitations") or []) + [
            "The 85 TWSE action-window targets remain quarantined; this package does not inherit the higher-coverage v4/v5 target values for those rows.",
            "The 57 TPEx pure-free-bonus targets are merged after exact sample-id join and formula readback; the sidecar capture timestamp is not a historical publication timestamp.",
        ]
        _write_json(manifest_path, manifest)
        report_path.write_text(
            "# Arena Top-150 conservative action-gap + TPEx rights package v4\n\n"
            f"- Matrix: {row_count:,} rows × {len(fields)} columns; all 10 core price-volume-market features are complete.\n"
            "- Conservative TWSE action-gap policy is retained: 85 target labels remain quarantined across six events; six additional rows already lacked stock-open endpoints.\n"
            "- Added 57 mature labels from four strict TPEx pure-free-bonus events; three candidate rows with missing stock-open endpoints remain missing.\n"
            "- Mature primary labels: 439,608 → 439,665; rights-unknown: 7,823 → 7,763; missing stock-open endpoints: 2,784 → 2,787; immature tail: 3,150.\n"
            "- Core features, all other non-target fields, and the 85 quarantined rows are unchanged from conservative v3.\n"
            "- Split using row decision_at and label_available_at. Gross-only local-observed Top-150 sample; no full historical market-universe or tradability claim.\n"
            "- The TPEx source capture time is not historical publication time. TRI opening benchmark remains a derived proxy; costs and daily tradability are unavailable.\n"
            "- No formal database write, training, Colab/Drive upload, or Gemini/AGY call.\n",
            encoding="utf-8",
            newline="\n",
        )
        readme_path.write_text(
            "# Arena Top-150 conservative v4 loading notes\n\n"
            f"Load `{MATRIX_MEMBER}`. Select model inputs only from the manifest feature whitelist.\n"
            "Use forward_excess_return_total_return_bp as the primary target and filter label_status for mature rows.\n"
            "The 85 TWSE action-window targets remain empty and marked action_factor_unavailable_in_holding_window; the 57 TPEx pure-free-bonus targets were rejoined and recomputed.\n"
            "Chronological splitting and label maturity can use decision_at and label_available_at. Blank cells remain missing.\n"
            "This is a gross-only, local-observed Top-150 research candidate. The repo Colab runner currently has no real-data training mode.\n",
            encoding="utf-8",
            newline="\n",
        )

        replaced = {"manifest.json", "quality_report.md", "README_COLAB.md", MATRIX_MEMBER}
        with ZipFile(package_path, "x", compression=ZIP_STORED, allowZip64=True) as output:
            for member in parent.namelist():
                if member in replaced:
                    continue
                with parent.open(member, "r") as source, output.open(member, "w", force_zip64=True) as target_stream:
                    shutil.copyfileobj(source, target_stream, length=1024 * 1024)
            output.write(matrix_path, arcname=MATRIX_MEMBER, compress_type=ZIP_STORED)
            output.write(rights_audit_copy, arcname=RIGHTS_MERGE_AUDIT_MEMBER, compress_type=ZIP_STORED)
            output.write(manifest_path, arcname="manifest.json", compress_type=ZIP_STORED)
            output.write(report_path, arcname="quality_report.md", compress_type=ZIP_STORED)
            output.write(readme_path, arcname="README_COLAB.md", compress_type=ZIP_STORED)

    with ZipFile(package_path, "r") as packaged:
        bad_member = packaged.testzip()
        if bad_member:
            raise BundleError(f"output_zip_crc_failed:{bad_member}")
        if _sha256_member(packaged, MATRIX_MEMBER) != manifest["artifacts"][MATRIX_MEMBER]["sha256"]:
            raise BundleError("output_matrix_sha_mismatch")
        if _sha256_member(packaged, RIGHTS_MERGE_AUDIT_MEMBER) != source_rights_sha:
            raise BundleError("output_rights_audit_sha_mismatch")
        readback_manifest = json.loads(packaged.read("manifest.json").decode("utf-8"))
        if readback_manifest.get("counts", {}).get("matured_primary_target_rows_after") != 439665:
            raise BundleError("output_manifest_mature_count_mismatch")
        statuses: Counter[str] = Counter()
        matched_readback: dict[str, dict[str, str]] = {}
        readback_core_hash = hashlib.sha256()
        readback_non_target_hash = hashlib.sha256()
        for row in _csv_member(packaged, MATRIX_MEMBER):
            statuses[str(row.get("label_status") or "")] += 1
            _fingerprint(readback_core_hash, row, CORE_FEATURES)
            _fingerprint(readback_non_target_hash, row, non_target_fields)
            sample_id = row.get("sample_id", "")
            if sample_id in candidates:
                if sample_id in matched_readback:
                    raise BundleError(f"duplicate_readback_candidate:{sample_id}")
                matched_readback[sample_id] = row
        if dict(statuses) != expected_after or set(matched_readback) != set(candidates):
            raise BundleError(f"output_status_or_join_readback_mismatch:{dict(statuses)}:{len(matched_readback)}")
        if readback_core_hash.hexdigest() != core_hash_value:
            raise BundleError("output_core_feature_readback_mismatch")
        if readback_non_target_hash.hexdigest() != non_target_after.hexdigest():
            raise BundleError("output_non_target_readback_mismatch")
        for sample_id, candidate in candidates.items():
            row = matched_readback[sample_id]
            if row.get("label_status") != candidate.get("label_status_after"):
                raise BundleError(f"output_candidate_status_mismatch:{sample_id}")
            if row.get("forward_excess_return_total_return_bp", "") != candidate.get(
                "recomputed_forward_excess_return_total_return_bp", ""
            ):
                raise BundleError(f"output_candidate_target_mismatch:{sample_id}")

    receipt = {
        "status": "passed",
        "package_path": str(package_path),
        "package_sha256": _sha256_file(package_path),
        "package_size_bytes": package_path.stat().st_size,
        "matrix_sha256": manifest["artifacts"][MATRIX_MEMBER]["sha256"],
        "matrix_rows": row_count,
        "matrix_columns": len(fields),
        "mature_primary_targets_before": 439608,
        "mature_primary_targets_after": 439665,
        "rights_unknown_rows_before": 7823,
        "rights_unknown_rows_after": 7763,
        "missing_stock_open_rows_before": 2784,
        "missing_stock_open_rows_after": 2787,
        "twse_action_gap_targets_quarantined": 85,
        "strict_tpex_pure_bonus_samples_joined": 60,
        "strict_tpex_pure_bonus_targets_recomputed": matured_added,
        "strict_tpex_pure_bonus_missing_endpoints": missing_reclassified,
        "overlap_with_twse_action_gap_rows": 0,
        "core_feature_value_stream_sha256": core_hash_value,
        "non_target_value_stream_sha256": non_target_after.hexdigest(),
        "parent_v3_sha256": parent_sha,
        "rights_source_archive": rights_source_archive.name,
        "rights_source_archive_sha256": rights_archive_sha,
        "source_rights_audit_sha256": source_rights_sha,
        "zip_crc_status": "passed",
        "formal_database_touched": False,
        "model_trained": False,
        "cloud_upload_performed": False,
        "gemini_or_agy_called": False,
    }
    _write_json(output_dir / "build_receipt.json", receipt)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge strict TPEx pure-bonus target candidates into conservative Top-150 action-gap package v3.")
    parser.add_argument("--parent", type=Path, default=DEFAULT_PARENT)
    parser.add_argument("--rights-audit", type=Path, default=DEFAULT_RIGHTS_AUDIT)
    parser.add_argument("--rights-source-archive", type=Path, default=DEFAULT_RIGHTS_SOURCE_ARCHIVE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    try:
        receipt = build(args.parent, args.rights_audit, args.rights_source_archive, args.output_dir)
    except (BundleError, OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise SystemExit(f"build_failed:{exc}") from exc
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
