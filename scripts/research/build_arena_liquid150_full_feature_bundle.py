"""Create one self-contained Top-150 Arena package with current feature sidecars."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
from typing import Any, Iterator, Sequence
from zipfile import ZIP_STORED, ZipFile


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PARENT_ARCHIVE = (
    PROJECT_ROOT
    / "output/ml_arena_liquid150_benchmark_identity_colab_dataset_20261108_v5/"
    "arena_liquid150_t86_action_context_benchmark_identity_dataset_v5.zip"
)
DEFAULT_BFI_ARCHIVE = (
    PROJECT_ROOT
    / "output/ml_arena_liquid150_bfi82u_optional_20261108_v1/"
    "arena_liquid150_bfi82u_market_features_v1.zip"
)
DEFAULT_IDENTITY_ARCHIVE = (
    PROJECT_ROOT
    / "output/historical_issuer_denominator_research/arena_issuer_identity_candidates_20261108_v3/"
    "arena_liquid150_issuer_identity_candidates_v2.zip"
)
DEFAULT_RIGHTS_TARGET_ARCHIVE = (
    PROJECT_ROOT
    / "output/ml_arena_liquid150_rights_revaluation_candidates_20261108_v1/"
    "arena_liquid150_rights_pure_bonus_target_candidates_v1.zip"
)
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output/ml_arena_liquid150_full_feature_bundle_20261108_v2"
DATA_MEMBER = "arena_liquid150_dataset.csv.gz"
T86_MEMBER = "t86_liquid150_optional_features.csv.gz"
BFI_MEMBER = "market_bfi82u_features.csv.gz"
MERGED_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
RIGHTS_TARGET_MEMBER = "rights_pure_bonus_label_candidates.csv.gz"
JOIN_KEYS = ["sample_id", "decision_date", "symbol"]
TARGET_CANDIDATE_FIELDS = [
    "scoped_action_candidate_target_bp",
    "scoped_action_candidate_label_available_at",
    "scoped_action_candidate_label_status",
]


class BuildError(ValueError):
    """The source packages, joins, or output readback failed a contract."""


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _member_sha(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _manifest(archive: ZipFile, member: str = "manifest.json") -> dict[str, Any]:
    try:
        value = json.loads(archive.read(member).decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BuildError(f"invalid package manifest: {member}") from exc
    if not isinstance(value, dict):
        raise BuildError(f"package manifest must be an object: {member}")
    return value


def _open_csv(archive: ZipFile, member: str) -> tuple[Any, Any, Any]:
    raw_member = archive.open(member, "r")
    gzip_stream = gzip.GzipFile(fileobj=raw_member, mode="rb")
    text = io.TextIOWrapper(gzip_stream, encoding="utf-8-sig", newline="")
    return raw_member, gzip_stream, text


def _read_rows(archive: ZipFile, member: str) -> Iterator[dict[str, str]]:
    raw_member, gzip_stream, text = _open_csv(archive, member)
    try:
        yield from csv.DictReader(text)
    finally:
        text.close()
        gzip_stream.close()
        raw_member.close()


def _write_row(writer: csv.DictWriter, row: dict[str, str], keys: list[str], prefix: str = "") -> None:
    output = {key: row.get(key, "") for key in keys}
    if prefix:
        output = {f"{prefix}{key}": value for key, value in output.items()}
    for key, value in output.items():
        if key in writer.fieldnames and key not in {"sample_id", "decision_date", "symbol"}:
            raise BuildError(f"duplicate output field during join: {key}")
    writer.writerow(output)


def _fingerprint_row(row: dict[str, str], keys: list[str]) -> bytes:
    return (json.dumps([row.get(key, "") for key in keys], ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _gzip_csv_file(path: Path) -> tuple[Any, Any, Any]:
    raw = path.open("xb")
    compressed = gzip.GzipFile(fileobj=raw, mode="wb", mtime=0)
    text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
    return raw, compressed, text


def build(
    parent_archive: Path,
    bfi_archive: Path,
    identity_archive: Path,
    rights_target_archive: Path,
    output_dir: Path,
) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError("output_exists_create_only")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(exist_ok=False)

    merged_path = output_dir / MERGED_MEMBER
    with (
        ZipFile(parent_archive, "r") as parent,
        ZipFile(bfi_archive, "r") as bfi_zip,
        ZipFile(identity_archive, "r") as identity_zip,
        ZipFile(rights_target_archive, "r") as rights_zip,
    ):
        if (
            parent.testzip() is not None
            or bfi_zip.testzip() is not None
            or identity_zip.testzip() is not None
            or rights_zip.testzip() is not None
        ):
            raise BuildError("source package CRC failure")
        parent_manifest = _manifest(parent)
        bfi_manifest = _manifest(bfi_zip)
        identity_manifest = _manifest(identity_zip)
        rights_manifest = _manifest(rights_zip)
        if parent_manifest.get("schema_version") != "baldr.arena.liquid150_t86_action_context_benchmark_identity.v5":
            raise BuildError("unexpected Top-150 parent schema")
        if bfi_manifest.get("schema_version") != "baldr.arena.liquid150_bfi82u_market_sidecar.v1":
            raise BuildError("unexpected BFI82U sidecar schema")
        if (
            rights_manifest.get("schema_version") != "baldr.arena.liquid150.rights_pure_bonus_target_candidates.v1"
            or rights_manifest.get("parent_dataset") != parent_archive.name
            or rights_manifest.get("parent_dataset_sha256") != _sha256_file(parent_archive)
        ):
            raise BuildError("unexpected scoped action target package or parent")
        expected_rows = int(parent_manifest.get("counts", {}).get("selected_sample_rows", -1))
        parent_dataset_member_sha256 = _member_sha(parent, DATA_MEMBER)
        parent_t86_member_sha256 = _member_sha(parent, T86_MEMBER)
        parent_manifest_member_sha256 = _member_sha(parent, "manifest.json")
        identity_meta = identity_manifest.get("artifacts", {}).get(
            "arena_liquid150_issuer_identity_candidates.csv.gz", {}
        )
        if (
            identity_manifest.get("schema_version") != "baldr.arena.liquid150_issuer_identity_candidates.v1"
            or identity_manifest.get("counts", {}).get("arena_sample_rows") != expected_rows
            or _member_sha(identity_zip, "arena_liquid150_issuer_identity_candidates.csv.gz")
            != identity_meta.get("sha256")
        ):
            raise BuildError("issuer identity candidate sidecar does not align to Top-150 parent")
        bfi_meta = bfi_manifest.get("artifact") or {}
        if bfi_meta.get("member") != BFI_MEMBER:
            raise BuildError("BFI sidecar member identity mismatch")
        bfi_member_sha256 = _member_sha(bfi_zip, BFI_MEMBER)
        identity_member_sha256 = _member_sha(identity_zip, "arena_liquid150_issuer_identity_candidates.csv.gz")
        if bfi_member_sha256 != bfi_meta.get("sha256"):
            raise BuildError("BFI sidecar source hash mismatch")
        bfi_fields = list(bfi_meta.get("columns") or [])
        if not bfi_fields or "decision_date" not in bfi_fields or "available_session_date" not in bfi_fields:
            raise BuildError("BFI sidecar has an incomplete key schema")
        bfi_numeric_fields = list((bfi_manifest.get("feature_sets") or {}).get("all_optional_market_bfi82u_fields") or [])
        bfi_meta_fields = [field for field in bfi_fields if field not in bfi_numeric_fields and field != "decision_date"]
        if set(bfi_numeric_fields) - set(bfi_fields):
            raise BuildError("BFI feature list references missing source columns")

        bfi_by_date: dict[str, dict[str, str]] = {}
        for row in _read_rows(bfi_zip, BFI_MEMBER):
            day = row.get("decision_date", "")
            if not day or day in bfi_by_date:
                raise BuildError(f"duplicate or missing BFI decision date: {day}")
            if row.get("available_session_date") != day:
                raise BuildError(f"BFI availability date mismatch: {day}")
            bfi_by_date[day] = row
        if len(bfi_by_date) != int(bfi_meta.get("row_count", -1)):
            raise BuildError("BFI sidecar row count differs from manifest")

        rights_candidates: dict[str, dict[str, str]] = {}
        rights_candidate_counts = {"matured": 0, "missing_stock_open_endpoint": 0}
        for row in _read_rows(rights_zip, RIGHTS_TARGET_MEMBER):
            sample_id = row.get("sample_id", "")
            if not sample_id or sample_id in rights_candidates:
                raise BuildError("scoped action target attachment has a missing or duplicate sample_id")
            if row.get("parent_label_status") != "excluded_rights_consideration_unknown_in_holding_window":
                raise BuildError(f"scoped action target has unexpected parent status: {sample_id}")
            if row.get("candidate_label_status") == "research_candidate_scoped_action_total_return_excess":
                if not row.get("candidate_forward_excess_return_total_return_bp") or not row.get("label_available_at"):
                    raise BuildError(f"mature scoped action target is missing value or maturity: {sample_id}")
                int(row["candidate_forward_excess_return_total_return_bp"])
                rights_candidate_counts["matured"] += 1
            elif row.get("candidate_label_status") == "missing_stock_open_endpoint":
                if row.get("candidate_forward_excess_return_total_return_bp") or row.get("label_available_at"):
                    raise BuildError(f"missing endpoint candidate unexpectedly has target or maturity: {sample_id}")
                rights_candidate_counts["missing_stock_open_endpoint"] += 1
            else:
                raise BuildError(f"unknown scoped action target status: {sample_id}")
            rights_candidates[sample_id] = row
        expected_rights_counts = rights_manifest.get("counts", {})
        if (
            len(rights_candidates) != int(expected_rights_counts.get("strict_candidate_sample_rows", -1))
            or rights_candidate_counts["matured"] != int(expected_rights_counts.get("candidate_mature_target_rows", -1))
            or rights_candidate_counts["missing_stock_open_endpoint"]
            != int(expected_rights_counts.get("candidate_missing_stock_open_endpoint_rows", -1))
        ):
            raise BuildError("scoped action target rows differ from source manifest")
        rights_target_member_sha256 = _member_sha(rights_zip, RIGHTS_TARGET_MEMBER)
        rights_manifest_member_sha256 = _member_sha(rights_zip, "manifest.json")

        with _open_csv(parent, DATA_MEMBER)[2] as main_text, _open_csv(parent, T86_MEMBER)[2] as t86_text:
            main_reader = csv.DictReader(main_text)
            t86_reader = csv.DictReader(t86_text)
            main_fields = list(main_reader.fieldnames or [])
            t86_fields = list(t86_reader.fieldnames or [])
            if not main_fields or not t86_fields or any(key not in t86_fields for key in JOIN_KEYS):
                raise BuildError("parent dataset or T86 keys are incomplete")
            t86_value_fields = [field for field in t86_fields if field not in JOIN_KEYS]
            t86_numeric_fields = [
                field
                for field in t86_value_fields
                if field not in {"t86_source_report_date", "t86_available_session_date", "t86_source_regime", "t86_observation_status"}
            ]
            bfi_output_meta_fields = [f"bfi82u_{field}" for field in bfi_meta_fields]
            output_fields = main_fields + t86_value_fields + bfi_output_meta_fields + bfi_numeric_fields + TARGET_CANDIDATE_FIELDS
            if len(output_fields) != len(set(output_fields)):
                raise BuildError("output schema contains duplicate columns")

            missing_counts = {field: 0 for field in main_fields + t86_numeric_fields + bfi_numeric_fields}
            unique_dates: set[str] = set()
            sample_count = 0
            unmatched_t86_count = 0
            matched_action_target_rows = 0
            base_values_hash = hashlib.sha256()
            t86_values_hash = hashlib.sha256()
            bfi_values_hash = hashlib.sha256()
            action_target_values_hash = hashlib.sha256()
            raw_file, compressed, text = _gzip_csv_file(merged_path)
            try:
                writer = csv.DictWriter(text, fieldnames=output_fields, lineterminator="\n", extrasaction="raise")
                writer.writeheader()
                for main_row, t86_row in zip(main_reader, t86_reader, strict=True):
                    main_key = tuple(main_row.get(key, "") for key in JOIN_KEYS)
                    t86_key = tuple(t86_row.get(key, "") for key in JOIN_KEYS)
                    if main_key != t86_key:
                        raise BuildError("parent dataset and T86 sidecar key/order mismatch")
                    day = main_row.get("decision_date", "")
                    bfi_row = bfi_by_date.get(day)
                    if bfi_row is None:
                        raise BuildError(f"BFI market date missing for Top-150 sample day: {day}")
                    if bfi_row.get("available_session_date") != day:
                        raise BuildError(f"BFI available date does not align with sample day: {day}")
                    merged = dict(main_row)
                    rights_candidate = rights_candidates.get(main_key[0])
                    action_target_row = {field: "" for field in TARGET_CANDIDATE_FIELDS}
                    if rights_candidate is not None:
                        if (
                            rights_candidate.get("decision_date") != day
                            or rights_candidate.get("symbol") != main_row.get("symbol")
                            or rights_candidate.get("parent_label_status") != main_row.get("label_status")
                        ):
                            raise BuildError(f"scoped action target does not match parent sample identity/status: {main_key[0]}")
                        action_target_row = {
                            "scoped_action_candidate_target_bp": rights_candidate.get(
                                "candidate_forward_excess_return_total_return_bp", ""
                            ),
                            "scoped_action_candidate_label_available_at": rights_candidate.get("label_available_at", ""),
                            "scoped_action_candidate_label_status": rights_candidate.get("candidate_label_status", ""),
                        }
                        matched_action_target_rows += 1
                    merged.update(action_target_row)
                    merged.update({field: t86_row.get(field, "") for field in t86_value_fields})
                    merged.update({f"bfi82u_{field}": bfi_row.get(field, "") for field in bfi_meta_fields})
                    merged.update({field: bfi_row.get(field, "") for field in bfi_numeric_fields})
                    writer.writerow(merged)
                    base_values_hash.update(_fingerprint_row(main_row, main_fields))
                    t86_values_hash.update(_fingerprint_row(t86_row, t86_fields))
                    bfi_values_hash.update(_fingerprint_row(bfi_row, bfi_fields))
                    action_target_values_hash.update(_fingerprint_row(merged, TARGET_CANDIDATE_FIELDS))
                    unique_dates.add(day)
                    sample_count += 1
                    if t86_row.get("t86_observation_status") == "no_matching_t86_source_observation":
                        unmatched_t86_count += 1
                    for field in missing_counts:
                        if merged.get(field, "") == "":
                            missing_counts[field] += 1
            finally:
                text.close()
                compressed.close()
                raw_file.close()

        if sample_count != expected_rows:
            raise BuildError(f"merged matrix has {sample_count} rows; expected {expected_rows}")
        if matched_action_target_rows != len(rights_candidates):
            raise BuildError("some scoped action target candidates do not match a Top-150 sample")
        parent_values_sha = base_values_hash.hexdigest()
        t86_values_sha = t86_values_hash.hexdigest()
        bfi_values_sha = bfi_values_hash.hexdigest()
        action_target_values_sha = action_target_values_hash.hexdigest()

    parent_feature_sets = dict(parent_manifest.get("feature_id_sets") or {})
    t86_feature_ids = sorted(t86_numeric_fields)
    parent_feature_sets["t86_all_lag1_numeric_optional"] = t86_feature_ids
    parent_feature_sets["market_bfi82u_all_lag1_optional"] = bfi_numeric_fields
    feature_availability = dict(parent_manifest.get("feature_availability_by_set") or {})
    feature_availability["market_bfi82u_all_lag1_optional"] = {
        "decision_date_field": "decision_date",
        "available_date_field": "bfi82u_available_session_date",
        "scope": "market-wide aggregates; same value for every security on that date",
        "rule": "previous TWSE session source report is mapped to the parent decision date",
    }
    manifest: dict[str, Any] = {
        "schema_version": "baldr.arena.liquid150_full_candidate_matrix.v2",
        "status": "complete_candidate_bundle",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_scope": "daily local-observed liquid Top-150; core price-volume-market, revenue, T86, BFI82U, gross target candidates",
        "parent_dataset": {
            "archive": parent_archive.name,
            "archive_sha256": _sha256_file(parent_archive),
            "schema_version": parent_manifest["schema_version"],
            "dataset_member": DATA_MEMBER,
            "dataset_member_sha256": parent_dataset_member_sha256,
            "t86_member_sha256": parent_t86_member_sha256,
            "manifest_member_sha256": parent_manifest_member_sha256,
            "selected_sample_rows": expected_rows,
        },
        "optional_sources": {
            "t86": {
                "scope": "TWSE per-security flows",
                "matched_rows": expected_rows - unmatched_t86_count,
                "unmatched_rows": unmatched_t86_count,
                "fields": t86_numeric_fields,
                "source_member_sha256": parent_t86_member_sha256,
            },
            "bfi82u": {
                "scope": "market-wide TWD flow totals; not per-security flow",
                "coverage_date_count": len(bfi_by_date),
                "sample_date_count": len(unique_dates),
                "source_archive_sha256": _sha256_file(bfi_archive),
                "source_member_sha256": bfi_meta["sha256"],
                "fields": bfi_numeric_fields,
                "regime_counts": bfi_meta.get("source_regime_counts", {}),
            },
            "issuer_identity": {
                "source_archive_sha256": _sha256_file(identity_archive),
                "role": "metadata sidecar; not model feature",
                "rows": expected_rows,
                "source_member_sha256": identity_member_sha256,
            },
        },
        "target_candidate_sets": {
            "scoped_tpex_pure_bonus": {
                "value_field": TARGET_CANDIDATE_FIELDS[0],
                "available_at_field": TARGET_CANDIDATE_FIELDS[1],
                "status_field": TARGET_CANDIDATE_FIELDS[2],
                "source_archive": rights_target_archive.name,
                "source_archive_sha256": _sha256_file(rights_target_archive),
                "source_member_sha256": rights_target_member_sha256,
                "source_manifest_member_sha256": rights_manifest_member_sha256,
                "candidate_rows": len(rights_candidates),
                "matured_target_rows": rights_candidate_counts["matured"],
                "missing_stock_open_endpoint_rows": rights_candidate_counts["missing_stock_open_endpoint"],
                "status_value_for_mature_rows": "research_candidate_scoped_action_total_return_excess",
                "status_value_for_missing_rows": "missing_stock_open_endpoint",
                "role": "alternate target only; not a feature and does not replace primary_target",
            }
        },
        "feature_id_sets": parent_feature_sets,
        "feature_availability_by_set": feature_availability,
        "primary_target": parent_manifest.get("primary_target"),
        "missing_value_policy": "blank cells remain missing; never filled with zero",
        "counts": {
            "row_count": sample_count,
            "decision_date_count_with_samples": len(unique_dates),
            "core_price_volume_market_context_feature_missing_counts": {
                field: missing_counts.get(field, 0)
                for field in parent_feature_sets.get("core_price_volume_market_context", [])
            },
            "monthly_revenue_proxy_missing_count": missing_counts.get("monthly_revenue_yoy_bp_announcement_date_proxy"),
            "monthly_revenue_strict_missing_count": missing_counts.get("monthly_revenue_yoy_bp"),
            "t86_missing_counts": {field: missing_counts.get(field, 0) for field in t86_numeric_fields},
            "bfi82u_missing_counts": {field: missing_counts.get(field, 0) for field in bfi_numeric_fields},
            "parent_target_status_counts": parent_manifest.get("counts", {}).get("label_status_counts", {}),
            "matured_primary_target_rows": parent_manifest.get("counts", {}).get("matured_primary_target_rows"),
        },
        "artifacts": {
            MERGED_MEMBER: {
                "row_count": sample_count,
                "column_count": len(output_fields),
                "sha256": _sha256_file(merged_path),
                "columns": output_fields,
                "parent_feature_value_stream_sha256": parent_values_sha,
                "t86_value_stream_sha256": t86_values_sha,
                "bfi82u_value_stream_sha256": bfi_values_sha,
                "scoped_action_target_value_stream_sha256": action_target_values_sha,
                "missing_counts_by_feature": missing_counts,
            }
        },
        "qualification": {
            "formal_database_written": False,
            "parent_package_modified": False,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "primary_target_changed": False,
            "alternate_target_candidates_attached": True,
        },
        "limitations": [
            "Core price-volume-market features and gross labels retain the parent v5 contract.",
            "T86 is TWSE-only; unmatched values stay blank and source regime is retained.",
            "BFI82U is market-wide, not per-security flow; foreign source regimes remain separate.",
            "Monthly revenue, flow fields, and issuer metadata keep their distinct missingness and source coverage.",
            "The local observed-symbol Top-150 universe is not the official historical all-market universe.",
            "The issuer identity candidate sidecar is metadata and must not be included in model feature selection.",
            "The scoped TPEx pure-bonus target is an alternate target candidate; it does not replace the primary target and is not a feature.",
        ],
    }

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    quality_path = output_dir / "quality_report.md"
    quality_path.write_text(
        "# Arena Top-150 一次載入研究包 v2\n\n"
        f"- 寬表：{sample_count:,} 列 × {len(output_fields):,} 欄；特徵與來源旁表欄位依 manifest 分組。\n"
        f"- 核心 10 個價量／TAIEX 特徵缺值：{sum(missing_counts.get(f, 0) for f in parent_feature_sets.get('core_price_volume_market_context', [])):,}。\n"
        f"- 成熟 gross TRI 開盤代理標籤：{manifest['counts']['matured_primary_target_rows']:,} 列。\n"
        f"- TPEx 純無償配股替代標籤：{rights_candidate_counts['matured']:,} 筆成熟、{rights_candidate_counts['missing_stock_open_endpoint']:,} 筆缺個股端點；不覆寫 primary target。\n"
        f"- T86 unmatched：{unmatched_t86_count:,} 列；維持 missing。\n"
        f"- BFI82U 日期：{len(bfi_by_date):,} 日；樣本日期交集：{len(unique_dates):,} 日。\n"
        "- 月營收、T86、BFI82U 的缺值均保留；市場級與個股級 flow 不混為一欄。\n"
        "- 包含原始 v5 sidecar、BFI82U sidecar、issuer identity candidate sidecar 與 target-only 權利附件；來源封包原件保留供追溯。\n"
        "- 未訓練、未上傳 Colab／Drive、未改正式 DB 或父資料包。\n",
        encoding="utf-8",
        newline="\n",
    )
    readme_path = output_dir / "README_COLAB.md"
    readme_path.write_text(
        "# Colab 載入說明\n\n"
        "主要寬表為 `arena_liquid150_full_candidate_matrix.csv.gz`。\n"
        "模型欄位只從 manifest 的 `feature_id_sets` 選取；`primary_target` 是主標籤。\n"
        "`target_candidate_sets.scoped_tpex_pure_bonus` 是有限事件子集的替代標籤候選，欄位 `scoped_action_candidate_target_bp` 不能當特徵，也不取代主標籤。\n"
        "`issuer_identity/` 底下的市場身份候選是 universe／來源 join metadata，不可加入模型特徵。\n"
        "T86 為個股股數且僅含 TWSE；BFI82U 為市場級新台幣流量。\n"
        "所有空值維持 missing，不填 0。\n",
        encoding="utf-8",
        newline="\n",
    )

    archive_path = output_dir / "arena_liquid150_full_candidate_matrix_v2.zip"
    with ZipFile(archive_path, "w", compression=ZIP_STORED, allowZip64=True) as package:
        with ZipFile(parent_archive, "r") as parent:
            parent_metadata_members = {
                "manifest.json": "parent/source_manifest.json",
                "quality_report.md": "parent/source_quality_report.md",
                "README_COLAB.md": "parent/source_README_COLAB.md",
                "capture_report.json": "parent/source_capture_report.json",
            }
            for member in parent.namelist():
                if member in parent_metadata_members:
                    continue
                package.writestr(member, parent.read(member), compress_type=ZIP_STORED)
            for member, target in parent_metadata_members.items():
                if member in parent.namelist():
                    package.writestr(target, parent.read(member), compress_type=ZIP_STORED)
        package.write(merged_path, arcname=MERGED_MEMBER)
        package.write(manifest_path, arcname="manifest.json")
        package.write(quality_path, arcname="quality_report.md")
        package.write(readme_path, arcname="README_COLAB.md")
        with ZipFile(bfi_archive, "r") as bfi_zip:
            for member in bfi_zip.namelist():
                if member in {"manifest.json", "quality_report.md", "README_COLAB.md", "capture_report.json"}:
                    continue
                package.writestr(f"bfi82u/{member}", bfi_zip.read(member), compress_type=ZIP_STORED)
            package.writestr("bfi82u/source_manifest.json", bfi_zip.read("manifest.json"), compress_type=ZIP_STORED)
            if "capture_report.json" in bfi_zip.namelist():
                package.writestr("bfi82u/source_capture_report.json", bfi_zip.read("capture_report.json"), compress_type=ZIP_STORED)
        with ZipFile(identity_archive, "r") as identity_zip:
            for member in identity_zip.namelist():
                package.writestr(f"issuer_identity/{member}", identity_zip.read(member), compress_type=ZIP_STORED)
        with ZipFile(rights_target_archive, "r") as rights_zip:
            for member in rights_zip.namelist():
                package.writestr(f"targets/tpex_pure_bonus/{member}", rights_zip.read(member), compress_type=ZIP_STORED)

    readback = {
        "zip_crc_status": "passed",
        "merged_rows": 0,
        "merged_sample_id_unique": True,
        "parent_values_match": True,
        "t86_values_match": True,
        "bfi82u_values_match": True,
        "scoped_action_target_values_match": True,
    }
    readback_parent_values_hash = hashlib.sha256()
    readback_t86_values_hash = hashlib.sha256()
    readback_bfi_values_hash = hashlib.sha256()
    readback_action_target_values_hash = hashlib.sha256()
    seen_sample_ids: set[str] = set()
    with ZipFile(archive_path, "r") as package:
        bad_member = package.testzip()
        if bad_member:
            raise BuildError(f"output archive CRC error: {bad_member}")
        if _member_sha(package, DATA_MEMBER) != parent_dataset_member_sha256:
            raise BuildError("packaged parent dataset hash mismatch")
        if _member_sha(package, T86_MEMBER) != parent_t86_member_sha256:
            raise BuildError("packaged parent T86 sidecar hash mismatch")
        if _member_sha(package, "parent/source_manifest.json") != parent_manifest_member_sha256:
            raise BuildError("packaged parent manifest hash mismatch")
        if _member_sha(package, "bfi82u/" + BFI_MEMBER) != bfi_member_sha256:
            raise BuildError("packaged BFI sidecar hash mismatch")
        if _member_sha(
            package,
            "issuer_identity/arena_liquid150_issuer_identity_candidates.csv.gz",
        ) != identity_member_sha256:
            raise BuildError("packaged issuer identity sidecar hash mismatch")
        if _member_sha(package, f"targets/tpex_pure_bonus/{RIGHTS_TARGET_MEMBER}") != rights_target_member_sha256:
            raise BuildError("packaged scoped action target sidecar hash mismatch")
        if _member_sha(package, "targets/tpex_pure_bonus/manifest.json") != rights_manifest_member_sha256:
            raise BuildError("packaged scoped action target manifest hash mismatch")
        if _member_sha(package, MERGED_MEMBER) != manifest["artifacts"][MERGED_MEMBER]["sha256"]:
            raise BuildError("merged matrix hash mismatch in archive")
        with _open_csv(package, MERGED_MEMBER)[2] as text:
            reader = csv.DictReader(text)
            for row in reader:
                sample_id = row.get("sample_id", "")
                if not sample_id or sample_id in seen_sample_ids:
                    readback["merged_sample_id_unique"] = False
                    raise BuildError("missing or duplicated sample_id in merged matrix readback")
                seen_sample_ids.add(sample_id)
                readback_parent_values_hash.update(_fingerprint_row(row, main_fields))
                readback_t86_values_hash.update(_fingerprint_row(row, t86_fields))
                bfi_readback = {"decision_date": row.get("decision_date", "")}
                bfi_readback.update({field: row.get(f"bfi82u_{field}", "") for field in bfi_meta_fields})
                bfi_readback.update({field: row.get(field, "") for field in bfi_numeric_fields})
                readback_bfi_values_hash.update(_fingerprint_row(bfi_readback, bfi_fields))
                readback_action_target_values_hash.update(_fingerprint_row(row, TARGET_CANDIDATE_FIELDS))
                readback["merged_rows"] += 1
        readback["parent_values_match"] = readback_parent_values_hash.hexdigest() == parent_values_sha
        readback["t86_values_match"] = readback_t86_values_hash.hexdigest() == t86_values_sha
        readback["bfi82u_values_match"] = readback_bfi_values_hash.hexdigest() == bfi_values_sha
        readback["scoped_action_target_values_match"] = readback_action_target_values_hash.hexdigest() == action_target_values_sha
        if not all(readback[key] for key in (
            "parent_values_match",
            "t86_values_match",
            "bfi82u_values_match",
            "scoped_action_target_values_match",
        )):
            raise BuildError("one or more parent feature/value streams changed during wide-matrix assembly")
    if readback["merged_rows"] != expected_rows:
        raise BuildError("merged matrix readback row count differs from parent")

    build_receipt = {
        "status": "passed",
        "package_path": str(archive_path),
        "package_sha256": _sha256_file(archive_path),
        "package_size_bytes": archive_path.stat().st_size,
        "parent_archive_sha256": _sha256_file(parent_archive),
        "bfi_archive_sha256": _sha256_file(bfi_archive),
        "identity_archive_sha256": _sha256_file(identity_archive),
        "rights_target_archive_sha256": _sha256_file(rights_target_archive),
        "parent_sample_rows_unchanged": expected_rows,
        "merged_matrix_columns": len(output_fields),
        "scoped_action_candidate_rows": len(rights_candidates),
        "scoped_action_matured_target_rows": rights_candidate_counts["matured"],
        "merged_matrix_sha256": _sha256_file(merged_path),
        "independent_readback": readback,
        "formal_database_touched": False,
        "model_trained": False,
        "cloud_upload_performed": False,
        "primary_target_changed": False,
    }
    (output_dir / "build_receipt.json").write_text(json.dumps(build_receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return build_receipt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a one-load Top-150 Arena feature bundle from current local candidate packages.")
    parser.add_argument("--parent-archive", type=Path, default=DEFAULT_PARENT_ARCHIVE)
    parser.add_argument("--bfi-archive", type=Path, default=DEFAULT_BFI_ARCHIVE)
    parser.add_argument("--identity-archive", type=Path, default=DEFAULT_IDENTITY_ARCHIVE)
    parser.add_argument("--rights-target-archive", type=Path, default=DEFAULT_RIGHTS_TARGET_ARCHIVE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)
    result = build(args.parent_archive, args.bfi_archive, args.identity_archive, args.rights_target_archive, args.output_dir)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
