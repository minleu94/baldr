from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import datetime, timezone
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
PARENT_ARCHIVE = ROOT / "output/ml_arena_liquid150_action_resolved_20261108_v4/arena_liquid150_full_candidate_matrix_v4.zip"
DEFAULT_OUTPUT_DIR = ROOT / "output/ml_arena_liquid150_rights_resolved_20261108_v5"

MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
RIGHTS_MANIFEST_MEMBER = "targets/tpex_pure_bonus/manifest.json"
RIGHTS_CANDIDATE_MEMBER = "targets/tpex_pure_bonus/rights_pure_bonus_label_candidates.csv.gz"
RIGHTS_CLASSIFICATION_MEMBER = "targets/tpex_pure_bonus/rights_event_classification.csv"
ACTION_AUDIT_MEMBER = "target_audit/action_target_recompute_audit_v1.csv.gz"
MERGE_AUDIT_MEMBER = "target_audit/tpex_pure_bonus_target_merge_v1.csv.gz"
MERGE_AUDIT_FILENAME = "tpex_pure_bonus_target_merge_v1.csv.gz"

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
    "twse_action_gap_target_status",
    "twse_action_gap_events_json",
)
REQUIRED_CANDIDATE_FIELDS = (
    "sample_id",
    "decision_date",
    "decision_at",
    "symbol",
    "entry_date",
    "exit_date",
    "label_available_at",
    "candidate_entry_stock_open",
    "candidate_exit_stock_open",
    "benchmark_entry_taiex_price_index_open",
    "benchmark_exit_taiex_price_index_open",
    "benchmark_entry_total_return_open_proxy",
    "benchmark_exit_total_return_open_proxy",
    "parent_label_status",
    "candidate_label_status",
    "candidate_forward_excess_return_total_return_bp",
    "candidate_forward_excess_return_price_index_bp",
    "candidate_stock_total_return_bp",
    "candidate_benchmark_total_return_bp",
    "candidate_stock_action_factor_product_decimal",
    "candidate_rights_source_event_ids_json",
    "candidate_rights_event_count",
)
AUDIT_FIELDS = (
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
    "label_available_at_before",
    "label_available_at_after",
    "primary_target_before",
    "primary_target_after",
    "label_status_before",
    "label_status_after",
    "maturity_rule",
)


class BundleError(ValueError):
    pass


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_member(package: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with package.open(member) as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_member_csv(package: ZipFile, member: str) -> Iterable[dict[str, str]]:
    with package.open(member) as raw:
        if member.endswith(".gz"):
            compressed = gzip.GzipFile(fileobj=raw, mode="rb")
            text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
            try:
                yield from csv.DictReader(text)
            finally:
                text.close()
                compressed.close()
        else:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            try:
                yield from csv.DictReader(text)
            finally:
                text.close()


def _read_gzip_csv(path: Path) -> Iterable[dict[str, str]]:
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
                writer.writerow({key: "" if row.get(key) is None else row.get(key, "") for key in fields})
                count += 1
        finally:
            text.close()
            compressed.close()
    return count


def _decimal(value: str, field: str, *, required: bool = True) -> Decimal | None:
    text = str(value or "").strip()
    if not text and not required:
        return None
    try:
        result = Decimal(text)
    except Exception as exc:
        raise BundleError(f"{field}_invalid:{text}") from exc
    if not result.is_finite():
        raise BundleError(f"{field}_non_finite")
    return result


def _round_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _recompute_targets(candidate: Mapping[str, str]) -> dict[str, int]:
    entry = _decimal(candidate.get("candidate_entry_stock_open", ""), "candidate_entry_stock_open")
    exit_value = _decimal(candidate.get("candidate_exit_stock_open", ""), "candidate_exit_stock_open")
    price_entry = _decimal(candidate.get("benchmark_entry_taiex_price_index_open", ""), "benchmark_entry_taiex_price_index_open")
    price_exit = _decimal(candidate.get("benchmark_exit_taiex_price_index_open", ""), "benchmark_exit_taiex_price_index_open")
    tri_entry = _decimal(candidate.get("benchmark_entry_total_return_open_proxy", ""), "benchmark_entry_total_return_open_proxy")
    tri_exit = _decimal(candidate.get("benchmark_exit_total_return_open_proxy", ""), "benchmark_exit_total_return_open_proxy")
    factor = _decimal(candidate.get("candidate_stock_action_factor_product_decimal", ""), "candidate_stock_action_factor_product_decimal")
    assert entry is not None and exit_value is not None and price_entry is not None and price_exit is not None
    assert tri_entry is not None and tri_exit is not None and factor is not None
    if min(entry, exit_value, price_entry, price_exit, tri_entry, tri_exit, factor) <= 0:
        raise BundleError(f"non_positive_endpoint_or_factor:{candidate.get('sample_id')}")
    with localcontext() as context:
        context.prec = 50
        stock_ratio = exit_value / (entry * factor)
        price_ratio = price_exit / price_entry
        tri_ratio = tri_exit / tri_entry
        return {
            "stock_total_return_bp": _round_bp((stock_ratio - Decimal("1")) * Decimal("10000")),
            "benchmark_price_return_bp": _round_bp((price_ratio - Decimal("1")) * Decimal("10000")),
            "forward_excess_return_bp": _round_bp((stock_ratio - price_ratio) * Decimal("10000")),
            "benchmark_total_return_bp": _round_bp((tri_ratio - Decimal("1")) * Decimal("10000")),
            "forward_excess_return_total_return_bp": _round_bp((stock_ratio - tri_ratio) * Decimal("10000")),
        }


def _candidate_map(parent: ZipFile, parent_manifest: Mapping[str, Any]) -> tuple[dict[str, dict[str, str]], dict[str, Any]]:
    rights_manifest = json.loads(parent.read(RIGHTS_MANIFEST_MEMBER).decode("utf-8"))
    if rights_manifest.get("schema_version") != "baldr.arena.liquid150.rights_pure_bonus_target_candidates.v1":
        raise BundleError("unexpected_rights_candidate_schema")
    artifact = rights_manifest.get("artifact", {}).get(Path(RIGHTS_CANDIDATE_MEMBER).name, {})
    source_sha = _sha256_member(parent, RIGHTS_CANDIDATE_MEMBER)
    if source_sha != artifact.get("sha256"):
        raise BundleError("rights_candidate_source_sha_mismatch")
    expected_counts = rights_manifest.get("counts", {})
    rows: dict[str, dict[str, str]] = {}
    statuses: Counter[str] = Counter()
    for row in _read_member_csv(parent, RIGHTS_CANDIDATE_MEMBER):
        if set(REQUIRED_CANDIDATE_FIELDS) - set(row):
            raise BundleError("rights_candidate_schema_incomplete")
        sample_id = str(row.get("sample_id") or "")
        if not sample_id or sample_id in rows:
            raise BundleError(f"rights_candidate_sample_id_duplicate_or_empty:{sample_id}")
        if row.get("parent_label_status") != "excluded_rights_consideration_unknown_in_holding_window":
            raise BundleError(f"rights_candidate_parent_status_invalid:{sample_id}")
        status = str(row.get("candidate_label_status") or "")
        if status == "research_candidate_scoped_action_total_return_excess":
            if not row.get("candidate_forward_excess_return_total_return_bp") or not row.get("label_available_at"):
                raise BundleError(f"mature_rights_candidate_missing_target_or_maturity:{sample_id}")
            targets = _recompute_targets(row)
            comparisons = {
                "candidate_stock_total_return_bp": "stock_total_return_bp",
                "candidate_forward_excess_return_price_index_bp": "forward_excess_return_bp",
                "candidate_benchmark_total_return_bp": "benchmark_total_return_bp",
                "candidate_forward_excess_return_total_return_bp": "forward_excess_return_total_return_bp",
            }
            for candidate_field, target_field in comparisons.items():
                if str(targets[target_field]) != str(row.get(candidate_field) or ""):
                    raise BundleError(f"rights_candidate_formula_mismatch:{sample_id}:{candidate_field}")
            expected_maturity = f"{row['exit_date']}T09:05:00+08:00"
            if row["label_available_at"] != expected_maturity:
                raise BundleError(f"rights_candidate_maturity_mismatch:{sample_id}")
        elif status == "missing_stock_open_endpoint":
            if row.get("candidate_forward_excess_return_total_return_bp") or row.get("label_available_at"):
                raise BundleError(f"missing_endpoint_candidate_has_label:{sample_id}")
            if row.get("candidate_exit_stock_open"):
                raise BundleError(f"missing_endpoint_candidate_has_exit_open:{sample_id}")
        else:
            raise BundleError(f"rights_candidate_status_unknown:{sample_id}:{status}")
        event_ids = json.loads(row.get("candidate_rights_source_event_ids_json") or "[]")
        if not event_ids or len(event_ids) != int(row.get("candidate_rights_event_count") or 0):
            raise BundleError(f"rights_candidate_event_provenance_invalid:{sample_id}")
        rows[sample_id] = row
        statuses[status] += 1

    if (
        len(rows) != int(expected_counts.get("strict_candidate_sample_rows", -1))
        or statuses["research_candidate_scoped_action_total_return_excess"]
        != int(expected_counts.get("candidate_mature_target_rows", -1))
        or statuses["missing_stock_open_endpoint"]
        != int(expected_counts.get("candidate_missing_stock_open_endpoint_rows", -1))
        or int(expected_counts.get("strict_tp_ex_pure_bonus_events", -1)) != 4
    ):
        raise BundleError("rights_candidate_counts_differ_from_manifest")
    if int(expected_counts.get("rights_unknown_sample_rows_scanned", -1)) != 7823:
        raise BundleError("rights_candidate_scan_population_mismatch")
    return rows, rights_manifest


def _load_action_audit_ids(parent: ZipFile) -> set[str]:
    ids = {str(row.get("sample_id") or "") for row in _read_member_csv(parent, ACTION_AUDIT_MEMBER)}
    ids.discard("")
    return ids


def _hash_row(digest: Any, row: Mapping[str, str], fields: Sequence[str]) -> None:
    digest.update(json.dumps([row.get(field, "") for field in fields], ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")


def _merge_audit_row(candidate: Mapping[str, str], before: Mapping[str, str], after: Mapping[str, str], status: str, targets: Mapping[str, int] | None) -> dict[str, str]:
    return {
        "sample_id": candidate.get("sample_id", ""),
        "symbol": candidate.get("symbol", ""),
        "decision_date": candidate.get("decision_date", ""),
        "entry_date": candidate.get("entry_date", ""),
        "exit_date": candidate.get("exit_date", ""),
        "candidate_rights_source_event_ids_json": candidate.get("candidate_rights_source_event_ids_json", ""),
        "candidate_rights_event_count": candidate.get("candidate_rights_event_count", ""),
        "parent_label_status": candidate.get("parent_label_status", ""),
        "candidate_label_status": candidate.get("candidate_label_status", ""),
        "merge_status": status,
        "candidate_entry_stock_open": candidate.get("candidate_entry_stock_open", ""),
        "candidate_exit_stock_open": candidate.get("candidate_exit_stock_open", ""),
        "benchmark_entry_taiex_price_index_open": candidate.get("benchmark_entry_taiex_price_index_open", ""),
        "benchmark_exit_taiex_price_index_open": candidate.get("benchmark_exit_taiex_price_index_open", ""),
        "benchmark_entry_total_return_open_proxy": candidate.get("benchmark_entry_total_return_open_proxy", ""),
        "benchmark_exit_total_return_open_proxy": candidate.get("benchmark_exit_total_return_open_proxy", ""),
        "candidate_stock_action_factor_product_decimal": candidate.get("candidate_stock_action_factor_product_decimal", ""),
        "candidate_forward_excess_return_price_index_bp": candidate.get("candidate_forward_excess_return_price_index_bp", ""),
        "candidate_forward_excess_return_total_return_bp": candidate.get("candidate_forward_excess_return_total_return_bp", ""),
        "recomputed_stock_total_return_bp": "" if targets is None else str(targets["stock_total_return_bp"]),
        "recomputed_benchmark_price_return_bp": "" if targets is None else str(targets["benchmark_price_return_bp"]),
        "recomputed_forward_excess_return_bp": "" if targets is None else str(targets["forward_excess_return_bp"]),
        "recomputed_benchmark_total_return_bp": "" if targets is None else str(targets["benchmark_total_return_bp"]),
        "recomputed_forward_excess_return_total_return_bp": "" if targets is None else str(targets["forward_excess_return_total_return_bp"]),
        "label_available_at_before": before.get("label_available_at", ""),
        "label_available_at_after": after.get("label_available_at", ""),
        "primary_target_before": before.get("forward_excess_return_total_return_bp", ""),
        "primary_target_after": after.get("forward_excess_return_total_return_bp", ""),
        "label_status_before": before.get("label_status", ""),
        "label_status_after": after.get("label_status", ""),
        "maturity_rule": "T+21 open 09:05:00+08:00 from the candidate sidecar; factor capture time is not used as historical publication time",
    }


def _build(output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        if any(output_dir.iterdir()):
            raise BundleError(f"output_dir_exists_and_not_empty:{output_dir}")
    else:
        output_dir.mkdir(parents=True, exist_ok=False)

    matrix_path = output_dir / MATRIX_MEMBER
    audit_path = output_dir / MERGE_AUDIT_FILENAME
    manifest_path = output_dir / "manifest.json"
    quality_path = output_dir / "quality_report.md"
    readme_path = output_dir / "README_COLAB.md"
    archive_path = output_dir / "arena_liquid150_full_candidate_matrix_v5.zip"

    with ZipFile(PARENT_ARCHIVE) as parent:
        bad_source = parent.testzip()
        if bad_source:
            raise BundleError(f"v4_source_zip_crc_failed:{bad_source}")
        parent_manifest = json.loads(parent.read("manifest.json").decode("utf-8"))
        if parent_manifest.get("schema_version") != "baldr.arena.liquid150_action_resolved.v4":
            raise BundleError("unexpected_v4_parent_schema")
        parent_counts = parent_manifest.get("counts", {})
        if int(parent_counts.get("row_count", -1)) != 453450:
            raise BundleError("unexpected_v4_parent_row_count")
        before_counts = Counter(parent_counts.get("primary_target_status_counts_after", {}))
        if before_counts["research_candidate_scoped_action_total_return_excess"] != 439693:
            raise BundleError("unexpected_v4_mature_target_count")

        candidates, rights_manifest = _candidate_map(parent, parent_manifest)
        action_ids = _load_action_audit_ids(parent)
        overlap = set(candidates) & action_ids
        if overlap:
            raise BundleError(f"rights_candidates_overlap_action_resolutions:{sorted(overlap)[:5]}")

        matrix_artifact = parent_manifest.get("artifacts", {}).get(MATRIX_MEMBER, {})
        source_matrix_sha = _sha256_member(parent, MATRIX_MEMBER)
        if source_matrix_sha != matrix_artifact.get("sha256"):
            raise BundleError("v4_parent_matrix_sha_mismatch")

        core_hash = hashlib.sha256()
        original_non_target_hash = hashlib.sha256()
        output_non_target_hash = hashlib.sha256()
        row_count = 0
        target_status_before: Counter[str] = Counter()
        target_status_after: Counter[str] = Counter()
        audit_rows: list[dict[str, str]] = []
        matched_ids: set[str] = set()
        update_count = Counter()
        raw, compressed, text = _open_matrix_member(parent)
        try:
            reader = csv.DictReader(text)
            fields = list(reader.fieldnames or [])
            required_matrix_fields = set(CORE_FEATURES) | set(TARGET_FIELDS) | {
                "sample_id", "decision_date", "decision_at", "symbol", "entry_date", "exit_date"
            }
            if required_matrix_fields - set(fields) or len(fields) != 120:
                raise BundleError("v4_matrix_schema_invalid")
            non_target_fields = [field for field in fields if field not in TARGET_FIELDS]
            with matrix_path.open("xb") as out_raw:
                out_gzip = gzip.GzipFile(fileobj=out_raw, mode="wb", mtime=0)
                out_text = io.TextIOWrapper(out_gzip, encoding="utf-8", newline="")
                try:
                    writer = csv.DictWriter(out_text, fieldnames=fields, lineterminator="\n", extrasaction="raise")
                    writer.writeheader()
                    for row in reader:
                        row_count += 1
                        before = dict(row)
                        sample_id = str(row.get("sample_id") or "")
                        candidate = candidates.get(sample_id)
                        target_status_before[str(before.get("label_status") or "")] += 1
                        if candidate is not None:
                            if sample_id in matched_ids:
                                raise BundleError(f"rights_candidate_join_duplicate:{sample_id}")
                            matched_ids.add(sample_id)
                            identity_fields = ("decision_date", "decision_at", "symbol", "entry_date", "exit_date")
                            for field in identity_fields:
                                if str(before.get(field) or "") != str(candidate.get(field) or ""):
                                    raise BundleError(f"rights_candidate_identity_mismatch:{sample_id}:{field}")
                            if before.get("label_status") != "excluded_rights_consideration_unknown_in_holding_window":
                                raise BundleError(f"rights_candidate_current_status_invalid:{sample_id}")
                            if any(before.get(field) for field in (
                                "stock_total_return_bp", "benchmark_price_return_bp", "forward_excess_return_bp",
                                "benchmark_total_return_bp", "forward_excess_return_total_return_bp",
                                "stock_action_factor_product_decimal", "label_available_at",
                            )):
                                raise BundleError(f"rights_candidate_parent_primary_target_not_blank:{sample_id}")
                            candidate_target = candidate.get("candidate_forward_excess_return_total_return_bp", "")
                            if before.get("scoped_action_candidate_target_bp", "") != candidate_target:
                                raise BundleError(f"embedded_scoped_candidate_value_mismatch:{sample_id}")
                            if before.get("scoped_action_candidate_label_available_at", "") != candidate.get("label_available_at", ""):
                                raise BundleError(f"embedded_scoped_candidate_maturity_mismatch:{sample_id}")
                            if before.get("scoped_action_candidate_label_status", "") != candidate.get("candidate_label_status", ""):
                                raise BundleError(f"embedded_scoped_candidate_status_mismatch:{sample_id}")

                            targets: dict[str, int] | None = None
                            status = str(candidate.get("candidate_label_status") or "")
                            row["scoped_action_candidate_target_bp"] = candidate_target
                            row["scoped_action_candidate_label_available_at"] = candidate.get("label_available_at", "")
                            row["scoped_action_candidate_label_status"] = status
                            if status == "research_candidate_scoped_action_total_return_excess":
                                targets = _recompute_targets(candidate)
                                row.update({key: str(value) for key, value in targets.items()})
                                row["stock_action_factor_product_decimal"] = candidate.get("candidate_stock_action_factor_product_decimal", "")
                                row["label_available_at"] = candidate.get("label_available_at", "")
                                row["label_status"] = status
                                update_count["matured"] += 1
                                merge_status = "strict_tpex_pure_bonus_target_recomputed"
                            elif status == "missing_stock_open_endpoint":
                                row["label_status"] = "missing_stock_open_endpoint"
                                update_count["missing_endpoint_reclassified"] += 1
                                merge_status = "strict_tpex_pure_bonus_missing_stock_open_preserved"
                            else:
                                raise BundleError(f"rights_candidate_status_unhandled:{sample_id}:{status}")
                            audit_rows.append(_merge_audit_row(candidate, before, row, merge_status, targets))

                        core_hash.update(json.dumps([row.get(feature, "") for feature in CORE_FEATURES], separators=(",", ":")).encode("utf-8") + b"\n")
                        _hash_row(original_non_target_hash, before, non_target_fields)
                        _hash_row(output_non_target_hash, row, non_target_fields)
                        target_status_after[str(row.get("label_status") or "")] += 1
                        writer.writerow(row)
                finally:
                    out_text.close()
                    out_gzip.close()
        finally:
            text.close()
            compressed.close()
            raw.close()

        if row_count != 453450 or matched_ids != set(candidates):
            raise BundleError(f"rights_candidate_join_coverage_invalid:{row_count}:{len(matched_ids)}:{len(candidates)}")
        if update_count["matured"] != 57 or update_count["missing_endpoint_reclassified"] != 3:
            raise BundleError(f"rights_candidate_update_counts_invalid:{dict(update_count)}")
        if core_hash.hexdigest() != matrix_artifact.get("core_feature_value_stream_sha256"):
            raise BundleError("core_feature_stream_changed_from_v4")
        expected_parent_non_target = str(matrix_artifact.get("non_target_parent_value_stream_sha256") or "")
        if original_non_target_hash.hexdigest() != expected_parent_non_target:
            raise BundleError("v4_parent_non_target_stream_readback_mismatch")
        if output_non_target_hash.hexdigest() != expected_parent_non_target:
            raise BundleError("v5_non_target_stream_changed")

        after_counts = Counter(target_status_after)
        expected_after = {
            "research_candidate_scoped_action_total_return_excess": 439750,
            "excluded_rights_consideration_unknown_in_holding_window": 7763,
            "label_tail_not_mature": 3150,
            "missing_stock_open_endpoint": 2787,
        }
        if dict(after_counts) != expected_after:
            raise BundleError(f"v5_target_status_counts_invalid:{dict(after_counts)}")
        audit_count = _write_gzip_csv(audit_path, AUDIT_FIELDS, audit_rows)
        if audit_count != 60:
            raise BundleError(f"rights_merge_audit_count_invalid:{audit_count}")

        manifest = json.loads(json.dumps(parent_manifest))
        parent_sha = _sha256_file(PARENT_ARCHIVE)
        source_rights_sha = _sha256_member(parent, RIGHTS_CANDIDATE_MEMBER)
        manifest["schema_version"] = "baldr.arena.liquid150_action_resolved_tpex_pure_bonus.v5"
        manifest["status"] = "complete_candidate_bundle_with_partial_rights_resolution"
        manifest["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest["inherited_parent_dataset"] = dict(parent_manifest.get("parent_dataset") or {})
        manifest["parent_dataset"] = {
            "archive": PARENT_ARCHIVE.name,
            "archive_sha256": parent_sha,
            "matrix_member": MATRIX_MEMBER,
            "matrix_member_sha256": source_matrix_sha,
            "sample_rows": row_count,
            "schema_version": "baldr.arena.liquid150_action_resolved.v4",
        }
        counts = dict(manifest.get("counts") or {})
        counts.update({
            "matured_primary_target_rows_before": 439693,
            "matured_primary_target_rows_after": 439750,
            "primary_target_status_counts_before": dict(before_counts),
            "primary_target_status_counts_after": dict(after_counts),
            "resolved_tpex_pure_bonus_event_count": 4,
            "resolved_tpex_pure_bonus_sample_rows": 60,
            "resolved_tpex_pure_bonus_mature_targets": 57,
            "resolved_tpex_pure_bonus_missing_stock_open_rows": 3,
            "rights_consideration_unknown_rows_after": 7763,
        })
        manifest["counts"] = counts
        primary_target = dict(manifest.get("primary_target") or {})
        primary_target.update({
            "matured_rows_after_action_gap_quarantine": 439693,
            "matured_rows_after_action_and_rights_resolution": 439750,
            "maturity_rule": "max(T+21 09:05:00+08:00, captured historical factor availability where available); strict TPEx pure-bonus candidates retain T+21 09:05:00+08:00 from the target sidecar. Sidecar source capture time is not treated as historical publication time.",
        })
        manifest["primary_target"] = primary_target
        manifest["rights_resolution"] = {
            "status": "strict_tpex_pure_bonus_subset_merged_into_primary_target",
            "source_candidate_member": RIGHTS_CANDIDATE_MEMBER,
            "source_candidate_sha256": _sha256_member(parent, RIGHTS_CANDIDATE_MEMBER),
            "strict_event_count": 4,
            "event_keys": ["3260:2014-08-29", "4123:2014-08-11", "4123:2015-09-07", "5263:2014-08-12"],
            "sample_rows": 60,
            "mature_targets_added": 57,
            "missing_stock_open_rows_preserved": 3,
            "event_scope": "TPEx 除權；原始欄明列正數無償配股，現金股利、息值、付費認購、承銷及員工認購／轉增資欄位為零",
            "factor_rule": "官方參考價 / 事件前收盤價；不另加權值、息值或配股價值",
            "target_rule": "T+1 至 T+21 開盤；TAIEX TRI 開盤代理；integer bp、Decimal precision 50、ROUND_HALF_EVEN",
            "factor_clock_limit": "候選 sidecar available_at 是 2026-11-08 擷取時間，不是歷史公告時鐘；標籤成熟使用 sidecar 的 T+21 09:05 時間。",
            "target_candidate_columns_preserved": list((manifest.get("target_candidate_sets") or {}).get("scoped_tpex_pure_bonus", {}).values()) if isinstance(manifest.get("target_candidate_sets"), dict) else ["scoped_action_candidate_target_bp", "scoped_action_candidate_label_available_at", "scoped_action_candidate_label_status"],
        }
        qualification = dict(manifest.get("qualification") or {})
        qualification.update({
            "strict_tpex_pure_bonus_targets_merged": True,
            "all_rights_consideration_resolved": False,
            "formal_database_written": False,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "gemini_or_agy_called": False,
            "parent_package_modified": False,
        })
        manifest["qualification"] = qualification
        artifacts = dict(manifest.get("artifacts") or {})
        matrix_artifact = dict(artifacts.get(MATRIX_MEMBER) or {})
        matrix_artifact.update({
            "sha256": _sha256_file(matrix_path),
            "row_count": row_count,
            "column_count": 120,
            "core_feature_value_stream_sha256": core_hash.hexdigest(),
            "non_target_parent_value_stream_sha256": output_non_target_hash.hexdigest(),
            "primary_target_values_recomputed": 57,
            "missing_core_feature_counts_preserved": True,
        })
        artifacts[MATRIX_MEMBER] = matrix_artifact
        artifacts[MERGE_AUDIT_MEMBER] = {
            "sha256": _sha256_file(audit_path),
            "row_count": audit_count,
            "columns": list(AUDIT_FIELDS),
            "role": "strict TPEx rights target merge provenance; never a feature or sample-selection input",
        }
        manifest["artifacts"] = artifacts
        manifest["limitations"] = list(manifest.get("limitations") or []) + [
            "Only four TPEx pure-free-bonus events passed strict captured-field conditions; other TPEx and TWSE rights windows remain excluded or unknown.",
            "The TPEx candidate source capture timestamp is not a historical publication timestamp; the 57 merged candidate labels retain the sidecar's T+21 09:05 maturity.",
        ]

        _write_json(manifest_path, manifest)
        quality_path.write_text(
            "# Arena Top-150 TPEx 純無償配股標籤併入包 v5\n\n"
            f"- 主矩陣：{row_count:,} 列 × 120 欄；10 個核心價量／市場特徵完整，特徵串流與 v4 相同。\n"
            "- 4 個嚴格 TPEx 純無償配股事件的 57 筆成熟標籤，已從 target-only 候選併入主目標；全部依相同 T+1 至 T+21 公式與 Decimal bp 規則逐列重算。\n"
            "- 另 3 筆候選缺少個股開盤，重新分類為 missing，沒有補值。\n"
            "- 成熟主標籤由 439,693 增至 439,750；權利對價未知由 7,823 降至 7,763；個股開盤缺值由 2,784 增至 2,787。標籤尾端未成熟仍為 3,150。\n"
            "- TPEx sidecar 的來源擷取時間不是歷史公告時間；這 57 筆沿用 T+21 09:05 label maturity。\n"
            "- 其餘 TWSE／TPEx 權利事件維持 unknown/excluded；TAIEX TRI 開盤仍為 proxy，成本及逐日可成交狀態未補。\n"
            "- 未寫正式資料庫、未訓練、未上傳 Colab／Drive、未呼叫 Gemini／AGY。\n",
            encoding="utf-8",
            newline="\n",
        )
        readme_path.write_text(
            "# Arena Top-150 v5 載入說明\n\n"
            f"主要資料檔為 `{MATRIX_MEMBER}`。模型特徵只依 manifest 的 `feature_id_sets` 白名單選取。\n"
            "主目標 `forward_excess_return_total_return_bp` 含 439,750 筆成熟候選標籤，其中 57 筆來自嚴格 TPEx 純無償配股子集；6 個 TWSE 分割／面額事件已先前重算。\n"
            "權利事件 target audit 與 `scoped_action_candidate_*` 欄位只作標籤 provenance，不是特徵，也不能用來篩樣本或排名。\n"
            "依 `decision_at` 與 `label_available_at` 做 chronological split 和 label-maturity filter。\n"
            "此包是 research-only、gross-only Top-150 觀測母體，TAIEX TRI 開盤是 proxy；仍有 7,763 權利對價未知、3,150 筆未成熟及 2,787 筆缺個股開盤。\n"
            "讀取 `manifest.json`、`quality_report.md`、`target_audit/` 後再載入。未寫正式資料庫、未訓練、未上傳。\n",
            encoding="utf-8",
            newline="\n",
        )

        replaced = {"manifest.json", "quality_report.md", "README_COLAB.md", MATRIX_MEMBER}
        with ZipFile(archive_path, "x", compression=ZIP_STORED, allowZip64=True) as output:
            for member in parent.namelist():
                if member in replaced:
                    continue
                with parent.open(member) as source, output.open(member, "w", force_zip64=True) as target:
                    shutil.copyfileobj(source, target, length=1024 * 1024)
            output.write(matrix_path, arcname=MATRIX_MEMBER, compress_type=ZIP_STORED)
            output.write(audit_path, arcname=MERGE_AUDIT_MEMBER, compress_type=ZIP_STORED)
            output.write(manifest_path, arcname="manifest.json", compress_type=ZIP_STORED)
            output.write(quality_path, arcname="quality_report.md", compress_type=ZIP_STORED)
            output.write(readme_path, arcname="README_COLAB.md", compress_type=ZIP_STORED)

    with ZipFile(archive_path) as packaged:
        bad_member = packaged.testzip()
        if bad_member:
            raise BundleError(f"v5_package_crc_failed:{bad_member}")
        if _sha256_member(packaged, MATRIX_MEMBER) != manifest["artifacts"][MATRIX_MEMBER]["sha256"]:
            raise BundleError("v5_packaged_matrix_sha_mismatch")
        if _sha256_member(packaged, MERGE_AUDIT_MEMBER) != manifest["artifacts"][MERGE_AUDIT_MEMBER]["sha256"]:
            raise BundleError("v5_packaged_audit_sha_mismatch")
        readback_manifest = json.loads(packaged.read("manifest.json").decode("utf-8"))
        if readback_manifest.get("counts", {}).get("matured_primary_target_rows_after") != 439750:
            raise BundleError("v5_packaged_manifest_mature_count_mismatch")
        readback_statuses: Counter[str] = Counter()
        readback_ids: dict[str, dict[str, str]] = {}
        for row in _read_member_csv(packaged, MATRIX_MEMBER):
            readback_statuses[str(row.get("label_status") or "")] += 1
            if row.get("sample_id") in candidates:
                readback_ids[row["sample_id"]] = row
        if dict(readback_statuses) != expected_after or set(readback_ids) != set(candidates):
            raise BundleError("v5_packaged_matrix_status_or_candidate_readback_mismatch")
        for sample_id, candidate in candidates.items():
            packaged_row = readback_ids[sample_id]
            if packaged_row.get("label_status") != candidate.get("candidate_label_status"):
                raise BundleError(f"v5_packaged_candidate_status_mismatch:{sample_id}")
            if packaged_row.get("forward_excess_return_total_return_bp", "") != candidate.get("candidate_forward_excess_return_total_return_bp", ""):
                raise BundleError(f"v5_packaged_candidate_target_mismatch:{sample_id}")

    receipt = {
        "status": "passed",
        "package_path": str(archive_path),
        "package_sha256": _sha256_file(archive_path),
        "package_size_bytes": archive_path.stat().st_size,
        "matrix_sha256": manifest["artifacts"][MATRIX_MEMBER]["sha256"],
        "matrix_rows": row_count,
        "matrix_columns": 120,
        "mature_primary_targets_before": 439693,
        "mature_primary_targets_after": 439750,
        "rights_unknown_rows_before": 7823,
        "rights_unknown_rows_after": 7763,
        "missing_stock_open_rows_before": 2784,
        "missing_stock_open_rows_after": 2787,
        "rights_candidate_sample_rows": len(candidates),
        "rights_candidate_mature_targets_recomputed": update_count["matured"],
        "rights_candidate_missing_endpoints_preserved": update_count["missing_endpoint_reclassified"],
        "rights_candidate_action_window_overlap": len(overlap),
        "core_feature_value_stream_sha256": core_hash.hexdigest(),
        "non_target_parent_value_stream_sha256": output_non_target_hash.hexdigest(),
        "source_v4_sha256": parent_sha,
        "source_rights_member_sha256": source_rights_sha,
        "zip_crc_status": "passed",
        "formal_database_touched": False,
        "model_trained": False,
        "cloud_upload_performed": False,
        "gemini_or_agy_called": False,
    }
    _write_json(output_dir / "build_receipt.json", receipt)
    return receipt


def _open_matrix_member(parent: ZipFile) -> tuple[Any, Any, Any]:
    raw = parent.open(MATRIX_MEMBER)
    compressed = gzip.GzipFile(fileobj=raw, mode="rb")
    text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
    return raw, compressed, text


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="將嚴格 TPEx 純無償配股標籤候選併入 Top-150 v5 研究包。")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    try:
        receipt = _build(args.output_dir)
    except (BundleError, OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise SystemExit(f"build_failed:{exc}") from exc
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
