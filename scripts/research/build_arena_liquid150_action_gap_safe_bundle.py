"""建立隔離未解 TWSE 公司行動標籤的 Top-150 Arena 封包。"""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
from typing import Any, Iterator, Sequence
from zipfile import ZIP_STORED, ZipFile


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PARENT_ARCHIVE = PROJECT_ROOT / (
    "output/ml_arena_liquid150_full_feature_bundle_20261108_v2/"
    "arena_liquid150_full_candidate_matrix_v2.zip"
)
DEFAULT_IDENTITY_ARCHIVE = PROJECT_ROOT / (
    "output/historical_issuer_denominator_research/"
    "arena_issuer_identity_candidates_20261108_v3/"
    "arena_liquid150_issuer_identity_candidates_v2.zip"
)
DEFAULT_ACTION_ARCHIVE = PROJECT_ROOT / (
    "output/arena_twse_action_type_gap_sources_2014_20261108_v2/"
    "twse_action_type_reference_candidates_v2.zip"
)
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output/ml_arena_liquid150_action_gap_safe_20261108_v3"

MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
IDENTITY_MEMBER = "arena_liquid150_issuer_identity_candidates.csv.gz"
ACTION_MEMBER = "twse_action_type_reference_candidates.csv.gz"
AUDIT_MEMBER = "twse_action_gap_target_audit_v1.csv.gz"
MERGED_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
PRIMARY_MATURE_STATUS = "research_candidate_scoped_action_total_return_excess"
ACTION_GAP_STATUS = "action_factor_unavailable_in_holding_window"
TARGET_AUDIT_FIELDS = [
    "sample_id",
    "decision_date",
    "symbol",
    "entry_date",
    "exit_date",
    "label_available_at",
    "original_label_status",
    "original_primary_target_bp",
    "original_scoped_action_candidate_target_bp",
    "quarantined_primary_target_bp",
    "action_gap_target_status",
    "action_gap_events_json",
]
ACTION_EVENT_FIELDS = [
    "source_id",
    "event_type",
    "source_action_label",
    "event_date",
    "symbol",
    "pre_event_close",
    "official_resumption_reference_price",
    "price_scale_ratio_candidate",
    "factor_candidate_status",
    "source_response_sha256",
    "source_record_sha256",
]
IDENTITY_SOURCE_FIELDS = [
    "current_roster_market",
    "current_roster_listing_date",
    "venue_at_decision_candidate",
    "venue_assignment_status",
    "termination_event_count",
    "t86_observation_status",
    "t86_unmatched_reason_candidate",
    "metadata_role",
]
IDENTITY_OUTPUT_FIELDS = [f"issuer_identity_{field}" for field in IDENTITY_SOURCE_FIELDS]
ACTION_OUTPUT_FIELDS = [
    "twse_action_gap_event_count",
    "twse_action_gap_events_json",
    "twse_action_gap_target_status",
]
ACTION_AFFECTED_TARGET_FIELDS = [
    "stock_total_return_bp",
    "forward_excess_return_bp",
    "forward_excess_return_total_return_bp",
    "stock_action_factor_product_decimal",
    "scoped_action_candidate_target_bp",
]


class BundleError(ValueError):
    """輸入封包、join 或讀回檢查不符合契約。"""


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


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


def _fingerprint_row(row: dict[str, str], fields: Sequence[str]) -> bytes:
    value = json.dumps(
        [row.get(field, "") for field in fields],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return value.encode("utf-8") + b"\n"


def _read_manifest(archive: ZipFile, member: str = "manifest.json") -> dict[str, Any]:
    try:
        value = json.loads(archive.read(member).decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BundleError(f"manifest 無效：{member}") from exc
    if not isinstance(value, dict):
        raise BundleError(f"manifest 必須為 JSON object：{member}")
    return value


def _open_csv(archive: ZipFile, member: str) -> tuple[Any, Any, Any]:
    raw = archive.open(member, "r")
    compressed = gzip.GzipFile(fileobj=raw, mode="rb")
    text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
    return raw, compressed, text


def _csv_rows(archive: ZipFile, member: str) -> Iterator[dict[str, str]]:
    raw, compressed, text = _open_csv(archive, member)
    try:
        yield from csv.DictReader(text)
    finally:
        text.close()
        compressed.close()
        raw.close()


def _write_gzip_csv(path: Path, fields: Sequence[str], rows: Sequence[dict[str, str]]) -> None:
    raw = path.open("xb")
    compressed = gzip.GzipFile(fileobj=raw, mode="wb", mtime=0)
    text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
    try:
        writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n", extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)
    finally:
        text.close()
        compressed.close()
        raw.close()


def _action_events(archive: ZipFile) -> tuple[list[dict[str, str]], dict[str, str]]:
    rows = list(_csv_rows(archive, ACTION_MEMBER))
    by_symbol: dict[str, list[dict[str, str]]] = defaultdict(list)
    keys: set[tuple[str, str]] = set()
    for row in rows:
        key = (row.get("symbol", ""), row.get("event_date", ""))
        if not key[0] or not key[1] or key in keys:
            raise BundleError(f"公司行動事件代碼／日期缺漏或重複：{key}")
        keys.add(key)
        by_symbol[key[0]].append(row)
    for records in by_symbol.values():
        records.sort(key=lambda row: row["event_date"])
    return rows, {symbol: json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for symbol, records in by_symbol.items()}


def _event_payload(records: Sequence[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {field: record.get(field, "") for field in ACTION_EVENT_FIELDS}
        for record in records
    ]


def build(
    parent_archive: Path,
    identity_archive: Path,
    action_archive: Path,
    output_dir: Path,
) -> dict[str, Any]:
    for source in (parent_archive, identity_archive, action_archive):
        if not source.is_file():
            raise BundleError(f"來源封包不存在：{source}")
    if output_dir.exists():
        raise FileExistsError(f"輸出目錄已存在，不覆寫：{output_dir}")
    output_dir.mkdir(parents=True, exist_ok=False)

    matrix_path = output_dir / MERGED_MEMBER
    audit_path = output_dir / AUDIT_MEMBER
    with (
        ZipFile(parent_archive, "r") as parent,
        ZipFile(identity_archive, "r") as identity,
        ZipFile(action_archive, "r") as actions,
    ):
        if any(archive.testzip() is not None for archive in (parent, identity, actions)):
            raise BundleError("來源 ZIP CRC 檢查失敗")
        parent_manifest = _read_manifest(parent)
        identity_manifest = _read_manifest(identity)
        action_manifest = _read_manifest(actions)
        if parent_manifest.get("schema_version") != "baldr.arena.liquid150_full_candidate_matrix.v2":
            raise BundleError("父資料包 schema 不是 Top-150 full bundle v2")
        if identity_manifest.get("schema_version") != "baldr.arena.liquid150_issuer_identity_candidates.v1":
            raise BundleError("身份候選旁表 schema 不符合預期")
        if action_manifest.get("schema_version") != "baldr.arena.twse_action_type_reference_candidates.v2":
            raise BundleError("公司行動來源候選 schema 不符合預期")

        target_field = str(parent_manifest.get("primary_target", {}).get("field", ""))
        if not target_field:
            raise BundleError("父 manifest 沒有 primary target field")
        parent_row_count = int(parent_manifest.get("counts", {}).get("row_count", -1))
        identity_artifact = identity_manifest.get("artifacts", {}).get(IDENTITY_MEMBER, {})
        expected_identity_rows = int(identity_artifact.get("row_count", -1))
        if expected_identity_rows != parent_row_count:
            raise BundleError("身份旁表列數與父資料包不同")
        expected_identity_sha = identity_artifact.get("sha256")
        if _member_sha(identity, IDENTITY_MEMBER) != expected_identity_sha:
            raise BundleError("身份旁表 SHA-256 與 manifest 不同")
        expected_action_rows = int(action_manifest.get("counts", {}).get("raw_record_count", -1))
        source_events, _events_json_by_symbol = _action_events(actions)
        if len(source_events) != expected_action_rows:
            raise BundleError("行動事件列數與來源 manifest 不同")
        events_by_symbol: dict[str, list[dict[str, str]]] = defaultdict(list)
        for event in source_events:
            events_by_symbol[event["symbol"]].append(event)

        raw_matrix, matrix_gzip, matrix_text = _open_csv(parent, MATRIX_MEMBER)
        raw_identity, identity_gzip, identity_text = _open_csv(identity, IDENTITY_MEMBER)
        original_matrix_sha = _member_sha(parent, MATRIX_MEMBER)
        identity_reader = csv.DictReader(identity_text)
        matrix_reader = csv.DictReader(matrix_text)
        main_fields = list(matrix_reader.fieldnames or [])
        identity_fields = list(identity_reader.fieldnames or [])
        for key in ("sample_id", "decision_date", "symbol", "entry_date", "exit_date", "label_status", target_field):
            if key not in main_fields:
                raise BundleError(f"父矩陣缺必要欄位：{key}")
        for key in ("sample_id", "decision_date", "symbol", *IDENTITY_SOURCE_FIELDS):
            if key not in identity_fields:
                raise BundleError(f"身份旁表缺必要欄位：{key}")
        affected_targets = [field for field in ACTION_AFFECTED_TARGET_FIELDS if field in main_fields]
        if target_field not in affected_targets:
            raise BundleError("primary target 不在公司行動影響目標欄位中")
        output_fields = main_fields + IDENTITY_OUTPUT_FIELDS + ACTION_OUTPUT_FIELDS
        if len(output_fields) != len(set(output_fields)):
            raise BundleError("v3 輸出欄位名稱重複")

        core_features = list(parent_manifest.get("feature_id_sets", {}).get("core_price_volume_market_context", []))
        if not core_features or any(field not in main_fields for field in core_features):
            raise BundleError("父矩陣 core features 不完整")
        core_feature_hash_before = hashlib.sha256()
        pass_through_fields = [field for field in main_fields if field not in {*affected_targets, "label_status"}]
        pass_through_hash_before = hashlib.sha256()
        venue_status_counts: Counter[str] = Counter()
        identity_market_counts: Counter[str] = Counter()
        action_status_counts: Counter[str] = Counter()
        label_status_counts_before: Counter[str] = Counter()
        label_status_counts_after: Counter[str] = Counter()
        mature_rows_before = 0
        mature_rows_after = 0
        action_sample_ids: set[str] = set()
        action_event_overlap_counts: Counter[tuple[str, str]] = Counter()
        audit_rows: list[dict[str, str]] = []
        row_count = 0

        output_raw = matrix_path.open("xb")
        output_gzip = gzip.GzipFile(fileobj=output_raw, mode="wb", mtime=0)
        output_text = io.TextIOWrapper(output_gzip, encoding="utf-8", newline="")
        try:
            writer = csv.DictWriter(output_text, fieldnames=output_fields, lineterminator="\n", extrasaction="raise")
            writer.writeheader()
            for matrix_row, identity_row in zip(matrix_reader, identity_reader, strict=True):
                row_count += 1
                key = tuple(matrix_row.get(field, "") for field in ("sample_id", "decision_date", "symbol"))
                identity_key = tuple(identity_row.get(field, "") for field in ("sample_id", "decision_date", "symbol"))
                if key != identity_key:
                    raise BundleError(f"身份旁表 join key/order mismatch：{key}")
                if row_count > parent_row_count:
                    raise BundleError("矩陣列數超出 manifest")

                core_feature_hash_before.update(_fingerprint_row(matrix_row, core_features))
                pass_through_hash_before.update(_fingerprint_row(matrix_row, pass_through_fields))
                original_status = matrix_row.get("label_status", "")
                original_target = matrix_row.get(target_field, "")
                label_status_counts_before[original_status] += 1
                if original_target:
                    mature_rows_before += 1

                identity_values = {
                    f"issuer_identity_{field}": identity_row.get(field, "")
                    for field in IDENTITY_SOURCE_FIELDS
                }
                venue_status_counts[identity_row.get("venue_assignment_status", "")] += 1
                identity_market_counts[identity_row.get("venue_at_decision_candidate", "")] += 1

                sample_events = [
                    event
                    for event in events_by_symbol.get(matrix_row.get("symbol", ""), [])
                    if matrix_row.get("entry_date", "")[:10]
                    and matrix_row.get("exit_date", "")[:10]
                    and matrix_row["entry_date"][:10] <= event.get("event_date", "") <= matrix_row["exit_date"][:10]
                ]
                action_status = "not_affected_by_captured_twse_gap_source"
                if sample_events:
                    sample_id = matrix_row["sample_id"]
                    if sample_id in action_sample_ids:
                        raise BundleError(f"sample_id 重複出現在行動事件窗口：{sample_id}")
                    action_sample_ids.add(sample_id)
                    event_payload = _event_payload(sample_events)
                    event_json = json.dumps(event_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    action_status = "factor_unqualified_in_label_window"
                    for event in sample_events:
                        action_event_overlap_counts[(event["symbol"], event["event_date"])] += 1

                    if original_target:
                        if original_status != PRIMARY_MATURE_STATUS:
                            raise BundleError(f"有值標籤的事件窗口狀態不符合預期：{sample_id}:{original_status}")
                        matrix_row["label_status"] = ACTION_GAP_STATUS
                        action_status_counts[ACTION_GAP_STATUS] += 1
                    else:
                        if original_status != "missing_stock_open_endpoint":
                            raise BundleError(f"缺值標籤的事件窗口狀態不符合預期：{sample_id}:{original_status}")
                        action_status_counts["action_factor_unknown_and_primary_target_already_missing"] += 1

                    audit_rows.append(
                        {
                            "sample_id": sample_id,
                            "decision_date": matrix_row["decision_date"],
                            "symbol": matrix_row["symbol"],
                            "entry_date": matrix_row.get("entry_date", ""),
                            "exit_date": matrix_row.get("exit_date", ""),
                            "label_available_at": matrix_row.get("label_available_at", ""),
                            "original_label_status": original_status,
                            "original_primary_target_bp": original_target,
                            "original_scoped_action_candidate_target_bp": matrix_row.get(
                                "scoped_action_candidate_target_bp", ""
                            ),
                            "quarantined_primary_target_bp": "",
                            "action_gap_target_status": (
                                ACTION_GAP_STATUS if original_target else "action_factor_unknown_and_primary_target_already_missing"
                            ),
                            "action_gap_events_json": event_json,
                        }
                    )
                    for field in affected_targets:
                        if field in matrix_row:
                            matrix_row[field] = ""
                    if matrix_row.get("scoped_action_candidate_label_status", ""):
                        matrix_row["scoped_action_candidate_label_status"] = ACTION_GAP_STATUS
                else:
                    event_json = ""
                    action_status_counts[action_status] += 1

                merged = dict(matrix_row)
                merged.update(identity_values)
                merged.update(
                    {
                        "twse_action_gap_event_count": str(len(sample_events)),
                        "twse_action_gap_events_json": event_json,
                        "twse_action_gap_target_status": action_status,
                    }
                )
                writer.writerow(merged)
                label_status_counts_after[merged.get("label_status", "")] += 1
                if merged.get(target_field, ""):
                    mature_rows_after += 1
            if row_count != parent_row_count:
                raise BundleError(f"矩陣列數 {row_count:,} 與 manifest {parent_row_count:,} 不同")
        finally:
            output_text.close()
            output_gzip.close()
            output_raw.close()
            matrix_text.close()
            matrix_gzip.close()
            raw_matrix.close()
            identity_text.close()
            identity_gzip.close()
            raw_identity.close()

        expected_event_overlap = 91
        expected_quarantined = 85
        if (
            len(source_events) != 21
            or len(action_event_overlap_counts) != 6
            or len(action_sample_ids) != expected_event_overlap
            or len(audit_rows) != expected_event_overlap
        ):
            raise BundleError(
                f"事件窗口數不符合已盤點結果：events={len(source_events)}, samples={len(action_sample_ids)}, audit={len(audit_rows)}"
            )
        if action_status_counts[ACTION_GAP_STATUS] != expected_quarantined:
            raise BundleError(f"隔離的成熟標籤不是預期數量：{action_status_counts[ACTION_GAP_STATUS]}")
        if action_status_counts["action_factor_unknown_and_primary_target_already_missing"] != 6:
            raise BundleError("已缺個股開盤價的行動窗口列數不符")
        if mature_rows_before != 439_693 or mature_rows_after != mature_rows_before - expected_quarantined:
            raise BundleError(f"主標籤成熟列數不符：before={mature_rows_before}, after={mature_rows_after}")
        audit_fields = TARGET_AUDIT_FIELDS
        _write_gzip_csv(audit_path, audit_fields, audit_rows)

        core_feature_hash_after = hashlib.sha256()
        pass_through_hash_after = hashlib.sha256()
        readback_rows = 0
        readback_action_counts: Counter[str] = Counter()
        readback_label_status_counts: Counter[str] = Counter()
        readback_feature_missing_counts: Counter[str] = Counter()
        readback_matured = 0
        # 輸出矩陣讀回，確認欄位、核心特徵串流與隔離列數。
        with matrix_path.open("rb") as raw:
            compressed = gzip.GzipFile(fileobj=raw, mode="rb")
            text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
            try:
                reader = csv.DictReader(text)
                readback_fields = list(reader.fieldnames or [])
                if readback_fields != output_fields:
                    raise BundleError("輸出矩陣讀回欄位順序不同")
                for row in reader:
                    readback_rows += 1
                    core_feature_hash_after.update(_fingerprint_row(row, core_features))
                    pass_through_hash_after.update(_fingerprint_row(row, pass_through_fields))
                    readback_action_counts[row.get("twse_action_gap_target_status", "")] += 1
                    readback_label_status_counts[row.get("label_status", "")] += 1
                    for field in core_features:
                        if not row.get(field, ""):
                            readback_feature_missing_counts[field] += 1
                    if row.get(target_field, ""):
                        readback_matured += 1
            finally:
                text.close()
                compressed.close()
        if readback_rows != row_count:
            raise BundleError("輸出矩陣 gzip 讀回列數不同")
        if core_feature_hash_before.hexdigest() != core_feature_hash_after.hexdigest():
            raise BundleError("core feature values changed while building the safe bundle")
        if pass_through_hash_before.hexdigest() != pass_through_hash_after.hexdigest():
            raise BundleError("non-target pass-through values changed while building the safe bundle")
        if readback_matured != mature_rows_after:
            raise BundleError("輸出矩陣 primary target 成熟列數讀回不同")
        if readback_label_status_counts[ACTION_GAP_STATUS] != expected_quarantined:
            raise BundleError("輸出矩陣隔離標籤列數讀回不同")
        if readback_action_counts.get("factor_unqualified_in_label_window", 0) != expected_event_overlap:
            raise BundleError("輸出矩陣公司行動窗口數讀回不同")
        if any(readback_feature_missing_counts.values()):
            raise BundleError("v3 核心特徵欄出現新增缺值")

        original_feature_sets = dict(parent_manifest.get("feature_id_sets", {}))
        metadata_only = list(IDENTITY_OUTPUT_FIELDS)
        target_audit_only = list(ACTION_OUTPUT_FIELDS)
        existing_target_only = list(parent_manifest.get("target_only_column_ids", []))
        new_target_only = sorted(set(existing_target_only + target_audit_only))
        manifest: dict[str, Any] = {
            "schema_version": "baldr.arena.liquid150_action_gap_safe_bundle.v3",
            "status": "complete_candidate_bundle_with_action_gap_quarantine",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "dataset_scope": "daily local-observed liquid Top-150; core price-volume-market, revenue, T86, BFI82U, issuer identity candidate metadata, and action-window target quarantine",
            "parent_dataset": {
                "archive": parent_archive.name,
                "archive_sha256": _sha256_file(parent_archive),
                "schema_version": parent_manifest.get("schema_version"),
                "matrix_member": MATRIX_MEMBER,
                "matrix_member_sha256": original_matrix_sha,
                "sample_rows": parent_row_count,
                "matured_primary_target_rows_before_quarantine": mature_rows_before,
            },
            "identity_source": {
                "archive": identity_archive.name,
                "archive_sha256": _sha256_file(identity_archive),
                "member": IDENTITY_MEMBER,
                "member_sha256": expected_identity_sha,
                "row_count": expected_identity_rows,
                "venue_assignment_status_counts": dict(sorted(venue_status_counts.items())),
                "venue_at_decision_candidate_nonempty_rows": sum(
                    count for value, count in identity_market_counts.items() if value
                ),
                "role": "metadata only; never a model feature",
                "unfilled_field_families": ["security_type", "issuer_episode_id", "complete_listing_episode_dates"],
            },
            "action_gap_source": {
                "archive": action_archive.name,
                "archive_sha256": _sha256_file(action_archive),
                "member": ACTION_MEMBER,
                "member_sha256": _member_sha(actions, ACTION_MEMBER),
                "source_raw_record_count": len(source_events),
                "event_type_counts": action_manifest.get("counts", {}).get("event_type_counts", {}),
                "overlapping_event_count": len(action_event_overlap_counts),
                "overlapping_sample_rows": len(action_sample_ids),
                "current_primary_targets_withheld": action_status_counts[ACTION_GAP_STATUS],
                "primary_targets_already_missing": action_status_counts["action_factor_unknown_and_primary_target_already_missing"],
                "candidate_factor_role": "audit only; official reference-price ratio is not treated as exact share-conversion ratio",
                "maturity_timestamp_preserved": True,
            },
            "feature_id_sets": original_feature_sets,
            "metadata_only_column_ids": metadata_only,
            "target_audit_only_column_ids": target_audit_only,
            "target_only_column_ids": new_target_only,
            "primary_target": {
                **dict(parent_manifest.get("primary_target", {})),
                "field": target_field,
                "matured_rows_after_action_gap_quarantine": mature_rows_after,
            },
            "time_split_fields": {
                "decision_field": "decision_at",
                "label_maturity_field": "label_available_at",
                "rule": "Use the timestamps already present for chronological split and label maturity; no additional PIT-evidence prerequisite is introduced by this data package.",
            },
            "missing_value_policy": "blank cells remain missing; never filled with zero",
            "counts": {
                "row_count": row_count,
                "column_count": len(output_fields),
                "core_price_volume_market_context_feature_missing_counts": {
                    field: 0 for field in core_features
                },
                "primary_target_status_counts_before": dict(sorted(label_status_counts_before.items())),
                "primary_target_status_counts_after": dict(sorted(label_status_counts_after.items())),
                "matured_primary_target_rows_before": mature_rows_before,
                "matured_primary_target_rows_after": mature_rows_after,
                "action_gap_sample_rows": len(action_sample_ids),
                "action_gap_primary_targets_withheld": action_status_counts[ACTION_GAP_STATUS],
                "action_gap_rows_with_primary_target_already_missing": action_status_counts[
                    "action_factor_unknown_and_primary_target_already_missing"
                ],
            },
            "artifacts": {
                MERGED_MEMBER: {
                    "row_count": row_count,
                    "column_count": len(output_fields),
                    "sha256": _sha256_file(matrix_path),
                    "columns": output_fields,
                    "core_feature_value_stream_sha256": core_feature_hash_after.hexdigest(),
                    "non_target_parent_value_stream_sha256": pass_through_hash_after.hexdigest(),
                    "missing_counts_by_feature": {field: 0 for field in core_features},
                },
                AUDIT_MEMBER: {
                    "row_count": len(audit_rows),
                    "column_count": len(audit_fields),
                    "sha256": _sha256_file(audit_path),
                    "columns": audit_fields,
                    "role": "target audit only; never a model feature",
                },
            },
            "qualification": {
                "formal_database_written": False,
                "parent_package_modified": False,
                "model_training_performed": False,
                "cloud_upload_performed": False,
                "unresolved_action_window_labels_removed_from_primary_target": action_status_counts[ACTION_GAP_STATUS],
            },
            "limitations": [
                "TWTB8U/TWTCAU provide official prior close and resumption reference prices but the captured fields omit exact share-conversion ratios.",
                "The 91 sample rows intersecting six captured action events are target-window audit rows; 85 original primary targets are blanked and marked action_factor_unavailable_in_holding_window, while six rows retain their existing missing-stock-open status.",
                "The action context is limited to captured TWSE par-value and ETF split/reverse-split events; TPEx and other action families are not complete.",
                "Issuer venue and listing information is candidate metadata from current rosters and termination events, not a complete historical issuer/security master.",
                "security_type, issuer_episode_id, complete listing episodes, daily tradability, transaction costs, and quarterly announcement fields remain unfilled.",
                "Core features, decision_at, and label_available_at are carried forward; timestamps are used for chronological splitting and label maturity.",
            ],
        }

        manifest_path = output_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        quality_path = output_dir / "quality_report.md"
        quality_path.write_text(
            "# Arena Top-150 一次載入安全版資料包 v3\n\n"
            f"- 矩陣：{row_count:,} 列 × {len(output_fields):,} 欄；核心 10 特徵全欄完整。\n"
            f"- 未受新增行動來源影響的成熟主標籤：{mature_rows_after:,} 列。\n"
            f"- 公司行動窗口：{len(action_sample_ids):,} 個樣本；85 筆原有主標籤已保留在父 v2 封包但在本版清空，6 筆原本缺開盤價仍維持 missing。\n"
            f"- 加入身份候選 metadata：{sum(count for value, count in identity_market_counts.items() if value):,} 列有 venue 候選值；精確分布見 manifest。\n"
            "- TWSE 價格比值仍是候選因子，未用來重算標籤；T+21 成熟時間欄保留。\n"
            "- `decision_at` 與 `label_available_at` 可直接用於時間切分／標籤成熟篩選；沒有增加另一道 PIT 證據門檻。\n"
            "- 未寫正式資料庫、未訓練、未上傳 Colab／Drive、未呼叫 Gemini／AGY。\n",
            encoding="utf-8",
            newline="\n",
        )
        readme_path = output_dir / "README_COLAB.md"
        readme_path.write_text(
            "# Arena Top-150 v3 載入說明\n\n"
            f"主要資料檔為 `{MERGED_MEMBER}`。模型特徵只依 manifest 的 `feature_id_sets` 選擇。\n"
            f"主目標為 `{target_field}`；`label_status={ACTION_GAP_STATUS}` 的 85 列目標已清空，避免未還原的分割／面額事件混入訓練。\n"
            f"`{AUDIT_MEMBER}` 保存受影響樣本、原目標值與候選事件原件欄位，僅供目標稽核，不是特徵或可直接訓練標籤。\n"
            "`metadata_only_column_ids` 是市場／沿革候選資訊，不納入模型特徵；security type 和完整 issuer episode 仍缺。\n"
            "按 `decision_at` 與 `label_available_at` 進行 chronological split 和 maturity filter。\n"
            "空值保持 missing，不填 0；原 v2 與本版 v3 分別封存。\n",
            encoding="utf-8",
            newline="\n",
        )

        archive_path = output_dir / "arena_liquid150_full_candidate_matrix_v3.zip"
        replace_members = {"manifest.json", "quality_report.md", "README_COLAB.md", MATRIX_MEMBER}
        with ZipFile(archive_path, "x", compression=ZIP_STORED, allowZip64=True) as package:
            for member in parent.namelist():
                if member in replace_members:
                    continue
                package.writestr(member, parent.read(member), compress_type=ZIP_STORED)
            package.write(matrix_path, arcname=MERGED_MEMBER)
            package.write(audit_path, arcname=f"target_audit/{AUDIT_MEMBER}")
            package.write(action_archive, arcname="action_event_sources/twse_action_type_reference_candidates_v2.zip")
            package.write(manifest_path, arcname="manifest.json")
            package.write(quality_path, arcname="quality_report.md")
            package.write(readme_path, arcname="README_COLAB.md")
            package.writestr("source_manifests/parent_v2_manifest.json", parent.read("manifest.json"), compress_type=ZIP_STORED)
            package.writestr("source_manifests/issuer_identity_manifest.json", identity.read("manifest.json"), compress_type=ZIP_STORED)
            package.writestr("source_manifests/twse_action_source_manifest.json", actions.read("manifest.json"), compress_type=ZIP_STORED)

        with ZipFile(archive_path, "r") as package:
            bad_member = package.testzip()
            if bad_member:
                raise BundleError(f"輸出 ZIP CRC 失敗：{bad_member}")
            if _member_sha(package, MERGED_MEMBER) != manifest["artifacts"][MERGED_MEMBER]["sha256"]:
                raise BundleError("封包中的 v3 矩陣 SHA-256 不符")
            if _member_sha(package, f"target_audit/{AUDIT_MEMBER}") != manifest["artifacts"][AUDIT_MEMBER]["sha256"]:
                raise BundleError("封包中的目標稽核旁表 SHA-256 不符")
            if _sha256_bytes(package.read("action_event_sources/twse_action_type_reference_candidates_v2.zip")) != _sha256_file(action_archive):
                raise BundleError("封包中的 TWSE 公司行動來源 ZIP SHA-256 不符")

        result = {
            "status": "passed",
            "package_path": str(archive_path),
            "package_sha256": _sha256_file(archive_path),
            "package_size_bytes": archive_path.stat().st_size,
            "matrix_sha256": manifest["artifacts"][MERGED_MEMBER]["sha256"],
            "matrix_rows": row_count,
            "matrix_columns": len(output_fields),
            "core_feature_value_stream_unchanged": True,
            "identity_rows_joined": expected_identity_rows,
            "venue_assignment_status_counts": dict(sorted(venue_status_counts.items())),
            "action_source_events": len(source_events),
            "action_window_sample_rows": len(action_sample_ids),
            "mature_primary_targets_withheld": action_status_counts[ACTION_GAP_STATUS],
            "mature_primary_targets_after_quarantine": mature_rows_after,
            "zip_crc_status": "passed",
            "formal_database_touched": False,
            "model_trained": False,
            "cloud_upload_performed": False,
            "gemini_or_agy_called": False,
        }
        receipt_path = output_dir / "build_receipt.json"
        receipt_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a safe Top-150 Arena package with unresolved action labels quarantined.")
    parser.add_argument("--parent-archive", type=Path, default=DEFAULT_PARENT_ARCHIVE)
    parser.add_argument("--identity-archive", type=Path, default=DEFAULT_IDENTITY_ARCHIVE)
    parser.add_argument("--action-archive", type=Path, default=DEFAULT_ACTION_ARCHIVE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)
    result = build(args.parent_archive, args.identity_archive, args.action_archive, args.output_dir)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
