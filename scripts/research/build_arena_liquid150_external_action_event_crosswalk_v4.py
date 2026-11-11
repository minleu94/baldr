from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[2]
SOURCE_ARCHIVE = ROOT / "output/arena_twse_action_type_gap_sources_2014_20261108_v2/twse_action_type_reference_candidates_v2.zip"
V3_ARCHIVE = ROOT / "output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v3/arena_liquid150_external_action_event_crosswalk_v3.zip"
V6_ARCHIVE = ROOT / "output/ml_arena_liquid150_official_action_factor_20261108_v6/arena_liquid150_full_candidate_matrix_v6.zip"
V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
OUTPUT_DIR = ROOT / "output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v4"
OUTPUT_ZIP = OUTPUT_DIR / "arena_liquid150_external_action_event_crosswalk_v4.zip"

EXPECTED_V3_SHA256 = "68d961d904b72c30caf8293e3e4f037ff6ec1f708d36ba1fe4be5a617ce18de8"
EXPECTED_V6_SHA256 = "71e87fdabfe276d2dfe3b420a87457dc051d74a88c8a2f79f07b222065c025bc"
EXPECTED_V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"

SOURCE_EVENT_MEMBER = "twse_action_type_reference_candidates.csv.gz"
V3_EVENT_MEMBER = "twse_action_event_crosswalk.csv.gz"
V3_WINDOW_MEMBER = "sample_window_twse_action_event_crosswalk.csv.gz"
V6_FACTOR_MEMBER = "target_audit/official_action_factor_evidence_v1.csv"
V6_MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
V8_MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"

EVENT_COLUMNS = (
    "source_id",
    "event_type",
    "symbol",
    "event_date",
    "source_detail_key",
    "source_record_sha256",
    "factor_identity_status",
    "factor_evidence_symbol",
    "factor_evidence_event_date",
    "factor_evidence_event_type",
    "official_price_scale_factor_decimal",
    "units_after_per_unit_before",
    "event_reference_price_ratio_candidate",
    "candidate_ratio_relation_to_official_factor",
    "official_evidence_publisher",
    "official_evidence_title",
    "official_evidence_url",
    "ratio_evidence",
    "captured_twse_source_record_sha256",
    "v6_factor_evidence_source_record_match",
)
WINDOW_COLUMNS = (
    "sample_id",
    "source_id",
    "symbol",
    "decision_date",
    "entry_date",
    "exit_date",
    "mapped_taiex_session_date",
    "event_type",
    "source_record_sha256",
    "factor_identity_status",
    "official_price_scale_factor_decimal",
    "event_reference_price_ratio_candidate",
    "candidate_ratio_relation_to_official_factor",
    "v6_label_status",
    "v6_label_available_at",
    "v6_target_candidate_value_bp",
    "v8_label_status",
    "v8_label_available_at",
    "v8_target_candidate_value_bp",
    "v6_v8_target_value_equal",
    "v6_v8_label_status_equal",
    "v6_v8_label_available_at_equal",
    "target_recompute_provenance",
    "label_eligible_after_event_identity_reconciliation",
)


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_stream(stream) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def read_csv_member(archive: zipfile.ZipFile, member: str) -> list[dict[str, str]]:
    with archive.open(member) as binary:
        if member.endswith(".gz"):
            with gzip.GzipFile(fileobj=binary, mode="rb") as compressed:
                with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
                    return list(csv.DictReader(text))
        with io.TextIOWrapper(binary, encoding="utf-8-sig", newline="") as text:
            return list(csv.DictReader(text))


def stream_matrix_targets(
    archive_path: Path, member: str, sample_ids: set[str]
) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(archive_path) as archive:
        with archive.open(member) as binary:
            with gzip.GzipFile(fileobj=binary, mode="rb") as compressed:
                with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
                    for row in csv.DictReader(text):
                        sample_id = row.get("sample_id", "")
                        if sample_id in sample_ids:
                            if sample_id in result:
                                raise ValueError(f"duplicate_parent_sample_id:{sample_id}")
                            result[sample_id] = {
                                key: row.get(key, "")
                                for key in (
                                    "label_status",
                                    "label_available_at",
                                    "forward_excess_return_total_return_bp",
                                )
                            }
    return result


def csv_gzip_bytes(rows: list[dict[str, str]], columns: tuple[str, ...]) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
        with io.TextIOWrapper(compressed, encoding="utf-8", newline="", write_through=True) as text:
            writer = csv.DictWriter(text, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    return raw.getvalue()


def deterministic_zip(path: Path, members: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in members.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 9, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def build() -> dict[str, object]:
    paths = (SOURCE_ARCHIVE, V3_ARCHIVE, V6_ARCHIVE, V8_ARCHIVE)
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")

    input_hashes = {path.name: sha256_path(path) for path in paths}
    if input_hashes[V3_ARCHIVE.name] != EXPECTED_V3_SHA256:
        raise ValueError(f"unexpected_v3_hash:{input_hashes[V3_ARCHIVE.name]}")
    if input_hashes[V6_ARCHIVE.name] != EXPECTED_V6_SHA256:
        raise ValueError(f"unexpected_v6_hash:{input_hashes[V6_ARCHIVE.name]}")
    if input_hashes[V8_ARCHIVE.name] != EXPECTED_V8_SHA256:
        raise ValueError(f"unexpected_v8_hash:{input_hashes[V8_ARCHIVE.name]}")

    with zipfile.ZipFile(SOURCE_ARCHIVE) as source_zip:
        source_events = read_csv_member(source_zip, SOURCE_EVENT_MEMBER)
    with zipfile.ZipFile(V3_ARCHIVE) as v3_zip:
        v3_manifest = json.loads(v3_zip.read("manifest.json"))
        v3_events = read_csv_member(v3_zip, V3_EVENT_MEMBER)
        v3_windows = read_csv_member(v3_zip, V3_WINDOW_MEMBER)
    with zipfile.ZipFile(V6_ARCHIVE) as v6_zip:
        v6_manifest = json.loads(v6_zip.read("manifest.json"))
        factor_evidence = read_csv_member(v6_zip, V6_FACTOR_MEMBER)

    source_by_key: dict[tuple[str, str, str], dict[str, str]] = {}
    source_by_hash: dict[str, dict[str, str]] = {}
    for event in source_events:
        key = (event.get("source_id", ""), event.get("symbol", ""), event.get("event_date", ""))
        if key in source_by_key:
            raise ValueError(f"duplicate_source_event_key:{key}")
        source_by_key[key] = event
        record_hash = event.get("source_record_sha256", "")
        if record_hash in source_by_hash:
            raise ValueError(f"duplicate_source_record_hash:{record_hash}")
        source_by_hash[record_hash] = event

    factor_by_hash: dict[str, dict[str, str]] = {}
    for factor in factor_evidence:
        source_hash = factor.get("captured_twse_source_record_sha256", "")
        if source_hash in factor_by_hash:
            raise ValueError(f"duplicate_v6_factor_source_hash:{source_hash}")
        factor_by_hash[source_hash] = factor

    event_rows: list[dict[str, str]] = []
    event_identity_by_key: dict[tuple[str, str, str], dict[str, str]] = {}
    matched_event_count = 0
    candidate_ratio_equal_count = 0
    for event in source_events:
        key = (event.get("source_id", ""), event.get("symbol", ""), event.get("event_date", ""))
        factor = factor_by_hash.get(event.get("source_record_sha256", ""))
        matched = factor is not None
        if matched:
            if (
                factor.get("symbol") != event.get("symbol")
                or factor.get("event_date") != event.get("event_date")
                or factor.get("event_type") != event.get("event_type")
            ):
                raise ValueError(f"source_hash_identity_field_mismatch:{key}")
            matched_event_count += 1
        candidate_ratio = event.get("price_scale_ratio_candidate", "")
        official_factor = factor.get("price_scale_factor_decimal", "") if factor else ""
        ratio_relation = "unmatched_no_official_factor_evidence"
        if matched:
            if candidate_ratio == official_factor:
                ratio_relation = "reference_price_candidate_equals_official_share_ratio"
                candidate_ratio_equal_count += 1
            else:
                ratio_relation = "reference_price_ratio_differs_from_official_share_ratio_candidate_not_used"
        row = {
            "source_id": event.get("source_id", ""),
            "event_type": event.get("event_type", ""),
            "symbol": event.get("symbol", ""),
            "event_date": event.get("event_date", ""),
            "source_detail_key": event.get("source_detail_key", ""),
            "source_record_sha256": event.get("source_record_sha256", ""),
            "factor_identity_status": "exact_source_record_hash_symbol_date_type_match" if matched else "no_v6_factor_evidence_match",
            "factor_evidence_symbol": factor.get("symbol", "") if factor else "",
            "factor_evidence_event_date": factor.get("event_date", "") if factor else "",
            "factor_evidence_event_type": factor.get("event_type", "") if factor else "",
            "official_price_scale_factor_decimal": official_factor,
            "units_after_per_unit_before": factor.get("units_after_per_unit_before", "") if factor else "",
            "event_reference_price_ratio_candidate": candidate_ratio,
            "candidate_ratio_relation_to_official_factor": ratio_relation,
            "official_evidence_publisher": factor.get("official_evidence_publisher", "") if factor else "",
            "official_evidence_title": factor.get("official_evidence_title", "") if factor else "",
            "official_evidence_url": factor.get("official_evidence_url", "") if factor else "",
            "ratio_evidence": factor.get("ratio_evidence", "") if factor else "",
            "captured_twse_source_record_sha256": factor.get("captured_twse_source_record_sha256", "") if factor else "",
            "v6_factor_evidence_source_record_match": str(matched).lower(),
        }
        event_rows.append(row)
        event_identity_by_key[key] = row

    if len(event_rows) != 21 or matched_event_count != 6:
        raise ValueError(f"unexpected_event_identity_counts:{len(event_rows)}:{matched_event_count}")

    sample_ids = {row.get("sample_id", "") for row in v3_windows}
    if len(v3_windows) != 91 or len(sample_ids) != 91 or "" in sample_ids:
        raise ValueError(f"unexpected_v3_window_shape:{len(v3_windows)}:{len(sample_ids)}")
    v6_targets = stream_matrix_targets(V6_ARCHIVE, V6_MATRIX_MEMBER, sample_ids)
    v8_targets = stream_matrix_targets(V8_ARCHIVE, V8_MATRIX_MEMBER, sample_ids)
    if set(v6_targets) != sample_ids or set(v8_targets) != sample_ids:
        raise ValueError(f"parent_target_sample_coverage:{len(v6_targets)}:{len(v8_targets)}:{len(sample_ids)}")

    window_rows: list[dict[str, str]] = []
    label_counts: dict[str, int] = {}
    value_equal_count = 0
    status_equal_count = 0
    maturity_equal_count = 0
    for window in v3_windows:
        key = (
            window.get("source_id", ""),
            window.get("symbol", ""),
            window.get("mapped_taiex_session_date", ""),
        )
        identity = event_identity_by_key.get(key)
        if identity is None:
            raise ValueError(f"window_event_identity_not_found:{key}")
        sample_id = window["sample_id"]
        v6 = v6_targets[sample_id]
        v8 = v8_targets[sample_id]
        target_equal = v6["forward_excess_return_total_return_bp"] == v8["forward_excess_return_total_return_bp"]
        label_equal = v6["label_status"] == v8["label_status"]
        maturity_equal = v6["label_available_at"] == v8["label_available_at"]
        value_equal_count += target_equal
        status_equal_count += label_equal
        maturity_equal_count += maturity_equal
        status = window.get("parent_label_status", "")
        label_counts[status] = label_counts.get(status, 0) + 1
        factor_matched = identity["v6_factor_evidence_source_record_match"] == "true"
        target_provenance = (
            "v6_official_factor_recomputation_carried_forward_unchanged_in_v8"
            if factor_matched and target_equal and label_equal and maturity_equal and status != "missing_stock_open_endpoint"
            else "factor_identity_reconciled_but_target_unavailable_due_missing_stock_open_endpoint"
            if factor_matched and status == "missing_stock_open_endpoint"
            else "not_reconciled"
        )
        row = {
            "sample_id": sample_id,
            "source_id": window.get("source_id", ""),
            "symbol": window.get("symbol", ""),
            "decision_date": window.get("decision_date", ""),
            "entry_date": window.get("entry_date", ""),
            "exit_date": window.get("exit_date", ""),
            "mapped_taiex_session_date": window.get("mapped_taiex_session_date", ""),
            "event_type": window.get("event_type", ""),
            "source_record_sha256": identity["source_record_sha256"],
            "factor_identity_status": identity["factor_identity_status"],
            "official_price_scale_factor_decimal": identity["official_price_scale_factor_decimal"],
            "event_reference_price_ratio_candidate": identity["event_reference_price_ratio_candidate"],
            "candidate_ratio_relation_to_official_factor": identity["candidate_ratio_relation_to_official_factor"],
            "v6_label_status": v6["label_status"],
            "v6_label_available_at": v6["label_available_at"],
            "v6_target_candidate_value_bp": v6["forward_excess_return_total_return_bp"],
            "v8_label_status": v8["label_status"],
            "v8_label_available_at": v8["label_available_at"],
            "v8_target_candidate_value_bp": v8["forward_excess_return_total_return_bp"],
            "v6_v8_target_value_equal": str(target_equal).lower(),
            "v6_v8_label_status_equal": str(label_equal).lower(),
            "v6_v8_label_available_at_equal": str(maturity_equal).lower(),
            "target_recompute_provenance": target_provenance,
            "label_eligible_after_event_identity_reconciliation": "false",
        }
        window_rows.append(row)

    if value_equal_count != 91 or status_equal_count != 91 or maturity_equal_count != 91:
        raise ValueError(f"v6_v8_target_transport_mismatch:{value_equal_count}:{status_equal_count}:{maturity_equal_count}")
    if label_counts != {
        "research_candidate_scoped_action_total_return_excess": 85,
        "missing_stock_open_endpoint": 6,
    }:
        raise ValueError(f"unexpected_label_status_counts:{label_counts}")

    event_bytes = csv_gzip_bytes(event_rows, EVENT_COLUMNS)
    window_bytes = csv_gzip_bytes(window_rows, WINDOW_COLUMNS)
    manifest = {
        "schema_version": "baldr.arena.liquid150_external_action_identity_crosswalk.v4",
        "status": "candidate_event_identity_reconciliation",
        "extends_v3": {
            "archive_sha256": input_hashes[V3_ARCHIVE.name],
            "candidate_event_rows": len(v3_events),
            "sample_window_event_rows": len(v3_windows),
        },
        "parent_v6_factor_evidence": {
            "archive_sha256": input_hashes[V6_ARCHIVE.name],
            "member": V6_FACTOR_MEMBER,
            "evidence_rows": len(factor_evidence),
            "exact_source_record_hash_matches": matched_event_count,
        },
        "current_parent_v8": {
            "archive_sha256": input_hashes[V8_ARCHIVE.name],
            "window_sample_count": len(sample_ids),
        },
        "source_candidate_archive": {
            "path": str(SOURCE_ARCHIVE.relative_to(ROOT)).replace("\\", "/"),
            "archive_sha256": input_hashes[SOURCE_ARCHIVE.name],
            "member": SOURCE_EVENT_MEMBER,
            "candidate_event_rows": len(source_events),
        },
        "artifacts": {
            "twse_event_identity_reconciliation.csv.gz": {
                "row_count": len(event_rows),
                "sha256": hashlib.sha256(event_bytes).hexdigest(),
                "columns": list(EVENT_COLUMNS),
            },
            "twse_sample_window_factor_reconciliation.csv.gz": {
                "row_count": len(window_rows),
                "unique_sample_ids": len(sample_ids),
                "sha256": hashlib.sha256(window_bytes).hexdigest(),
                "columns": list(WINDOW_COLUMNS),
            },
        },
        "counts": {
            "source_candidate_events": len(event_rows),
            "events_reconciled_by_exact_source_record_hash_symbol_date_type": matched_event_count,
            "events_without_v6_factor_identity": len(event_rows) - matched_event_count,
            "candidate_ratio_equals_official_factor": candidate_ratio_equal_count,
            "candidate_ratio_differs_from_official_factor": matched_event_count - candidate_ratio_equal_count,
            "sample_window_event_rows": len(window_rows),
            "mature_parent_target_candidates": label_counts.get("research_candidate_scoped_action_total_return_excess", 0),
            "missing_stock_open_endpoint_windows": label_counts.get("missing_stock_open_endpoint", 0),
            "v6_v8_target_values_equal": value_equal_count,
            "v6_v8_label_status_equal": status_equal_count,
            "v6_v8_maturity_time_equal": maturity_equal_count,
        },
        "semantics": {
            "identity_key": "captured_twse_source_record_sha256 plus symbol/event_date/event_type consistency",
            "ratio_rule": "use the issuer-supported exact share conversion factor in v6 evidence; do not use a rounded reference-price ratio when it differs",
            "target_rule": "v6 already recomputed the 85 mature event-window candidates; v8 carries the same candidate values/status/maturity unchanged",
            "action_adjustment_applied_by_v4": False,
            "parent_labels_modified_by_v4": False,
            "unmatched_event_means_no_action": False,
        },
        "qualification": {
            "source_action_coverage_complete": False,
            "label_comparability_gate_passed": False,
            "label_eligible_rows_added": 0,
            "net_return_computable": False,
            "cloud_upload_performed": False,
            "formal_database_written": False,
            "training_performed": False,
        },
        "limitations": [
            "This reconciliation covers only the six captured source events linked to v6 official factor evidence; it does not close the full TWSE/TPEx action-source scope.",
            "For 0050, the event record hash matches exactly, but the reference-price ratio candidate differs slightly from the issuer-supported 4:1 share conversion because the reference price is tick-rounded; the 0.25 factor is retained and the candidate ratio is not applied.",
            "The 85 mature target values remain research candidates because global action coverage and label comparability are still false.",
            "Six affected sample windows remain without a stock open endpoint and therefore have no target value.",
        ],
        "inputs": {
            "source_candidate_archive_sha256": input_hashes[SOURCE_ARCHIVE.name],
            "v3_crosswalk_archive_sha256": input_hashes[V3_ARCHIVE.name],
            "v6_official_factor_archive_sha256": input_hashes[V6_ARCHIVE.name],
            "v8_current_parent_archive_sha256": input_hashes[V8_ARCHIVE.name],
        },
    }
    report = "\n".join(
        [
            "# Supplemental TWSE event-factor identity reconciliation v4",
            "",
            f"- Official candidate source events: {len(event_rows)}; exact v6 source-record identity matches: {matched_event_count}.",
            f"- Matched event windows: {len(window_rows)}; 85 mature candidate targets and 6 missing stock-open endpoints.",
            "- The matched event source-record hashes, symbol, event date and event type agree with the v6 official-factor evidence rows.",
            "- All 91 targeted v6/v8 rows have identical candidate target value, label status and label maturity timestamp.",
            "- Five reference-price ratios equal the issuer-supported factor. 0050 has a rounded reference-price ratio slightly different from its exact 4:1 share ratio; the 0.25 factor is retained, and the rounded candidate is not applied.",
            "- This package reconciles event identity and inherited target provenance only. It does not apply factors, change parent labels, or create label-eligible rows.",
            "- Global corporate-action source coverage and label comparability remain false; the 85 values remain research candidates.",
        ]
    ) + "\n"
    readme = "\n".join(
        [
            "# TWSE event-factor identity reconciliation v4",
            "",
            "This sidecar connects supplemental TWTB8U/TWTCAU event candidates to exact v6 factor evidence by the original source-record SHA-256, then verifies the affected v6/v8 candidate targets and maturity fields match.",
            "",
            "The package is a provenance reconciliation only. It does not apply factors, change any parent matrix, make the 85 candidate labels eligible, or close overall action-source coverage. Six windows still lack a stock open endpoint.",
            "",
            "For 0050, the exact 4:1 issuer-supported share ratio is retained. The rounded reference-price ratio in the event record differs slightly and is not used as the final factor.",
            "",
        ]
    )

    output_root = OUTPUT_DIR.parent
    output_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=output_root))
    try:
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"
        (staging / "manifest.json").write_bytes(manifest_bytes)
        (staging / "quality_report.md").write_text(report, encoding="utf-8", newline="\n")
        (staging / "README.md").write_text(readme, encoding="utf-8", newline="\n")
        archive_path = staging / OUTPUT_ZIP.name
        deterministic_zip(
            archive_path,
            {
                "twse_event_identity_reconciliation.csv.gz": event_bytes,
                "twse_sample_window_factor_reconciliation.csv.gz": window_bytes,
                "manifest.json": manifest_bytes,
                "quality_report.md": report.encode("utf-8"),
                "README.md": readme.encode("utf-8"),
            },
        )
        receipt = {
            "status": "built_candidate_identity_reconciliation",
            "output_zip": str((OUTPUT_DIR / OUTPUT_ZIP.name).relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": sha256_path(archive_path),
            "output_zip_bytes": archive_path.stat().st_size,
            "source_events": len(event_rows),
            "exact_factor_identity_matches": matched_event_count,
            "sample_window_event_rows": len(window_rows),
            "mature_parent_target_candidates": label_counts.get("research_candidate_scoped_action_total_return_excess", 0),
            "missing_stock_open_endpoint_windows": label_counts.get("missing_stock_open_endpoint", 0),
            "v6_v8_target_and_maturity_matches": value_equal_count == status_equal_count == maturity_equal_count == 91,
            "label_eligible_rows_added": 0,
            "global_label_comparability_gate_passed": False,
        }
        with (staging / "build_receipt.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        if OUTPUT_DIR.exists():
            raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")
        os.replace(staging, OUTPUT_DIR)
        print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
        return receipt
    except BaseException:
        if staging.exists():
            import shutil

            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    build()
