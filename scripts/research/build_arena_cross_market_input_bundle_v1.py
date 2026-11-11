from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from colab_distribution.baldr_arena.cross_market_v1_loader import (
    ACTION_DISPOSITION_AUDIT_FIELDS,
    ACTION_DISPOSITION_ARCHIVE_SHA256,
    SIDECAR_ARCHIVE_SHA256,
    V8_ARCHIVE_SHA256,
    load_cross_market_inputs,
)


V8_DEFAULT = Path(
    "output/ml_arena_liquid150_open_recovered_20261109_v8/"
    "arena_liquid150_full_candidate_matrix_v8.zip"
)
YAHOO_DEFAULT = Path(
    "output/ml_arena_cross_market_yahoo_features_20261109_v1/"
    "arena_cross_market_yahoo_features_v1.zip"
)
DISPOSITION_DEFAULT = Path(
    "output/ml_arena_liquid150_action_label_disposition_20261109_v1/"
    "arena_liquid150_action_label_disposition_v1.zip"
)
OUTPUT_DEFAULT = Path("output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v1")
TARGET = "forward_excess_return_total_return_bp"
SCHEMA = "baldr.arena.cross_market_experiment_input.v1"
MODEL_MEMBER = "arena_cross_market_e0_e3_model_matrix.csv.gz"
AUDIT_MEMBER = "arena_cross_market_sample_audit.csv.gz"
SOURCE_MEMBER = "yahoo_source_audit_by_decision_date.csv.gz"
REPORT_MEMBER = "build_report.json"
MANIFEST_MEMBER = "manifest.json"
README_MEMBER = "README.md"


class BuildError(RuntimeError):
    """凍結的競技場輸入契約不符合時回報。"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_ordered(values: object) -> str:
    digest = hashlib.sha256()
    for value in values:  # type: ignore[union-attr]
        digest.update(str(value).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _json_write(path: Path, value: dict[str, object]) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )


def _safe_output_paths(repo: Path, output_dir: Path) -> tuple[Path, Path]:
    output_root_lexical = Path(os.path.abspath(repo / "output"))
    requested = output_dir if output_dir.is_absolute() else repo / output_dir
    requested_lexical = Path(os.path.abspath(requested))
    try:
        relative = requested_lexical.relative_to(output_root_lexical)
    except ValueError as exc:
        raise BuildError("output_must_be_inside_repo_output") from exc
    if not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise BuildError("output_directory_must_be_named_under_repo_output")
    output_root_resolved = (repo / "output").resolve(strict=True)
    target = requested_lexical.resolve(strict=False)
    try:
        target.relative_to(output_root_resolved)
    except ValueError as exc:
        raise BuildError("resolved_output_escapes_output_root") from exc
    stage = target.with_name(target.name + ".stage")
    if target.exists():
        raise BuildError("output_directory_exists_not_overwritten")
    if stage.exists():
        raise BuildError("staging_directory_exists_not_overwritten")
    return target, stage


def _write_gzip_csv(frame: object, path: Path) -> None:
    frame.to_csv(  # type: ignore[union-attr]
        path,
        index=False,
        na_rep="",
        lineterminator="\n",
        compression={"method": "gzip", "mtime": 0},
    )


def _verify_gzip_csv(path: Path, frame: object, member: str) -> dict[str, object]:
    import pandas as pd

    columns = frame.columns.tolist()  # type: ignore[union-attr]
    sample_id_index = columns.index("sample_id") if "sample_id" in columns else None
    disposition_index = columns.index("label_disposition") if "label_disposition" in columns else None
    sample_digest = hashlib.sha256()
    disposition_counts: Counter[str] = Counter()
    row_count = 0
    expected_rows = frame.itertuples(index=False, name=None)  # type: ignore[union-attr]
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise BuildError(f"readback_empty_file:{member}") from exc
        if header != columns:
            raise BuildError(f"readback_columns_mismatch:{member}")
        for row_count, actual in enumerate(reader, start=1):
            expected = next(expected_rows, None)
            if expected is None:
                raise BuildError(f"readback_extra_row:{member}:{row_count}")
            if len(actual) != len(columns):
                raise BuildError(f"readback_field_count_mismatch:{member}:{row_count}")
            for column_index, (expected_value, actual_value) in enumerate(zip(expected, actual, strict=True)):
                expected_text = "" if pd.isna(expected_value) else str(expected_value)
                if expected_text != actual_value:
                    raise BuildError(
                        f"readback_value_mismatch:{member}:{row_count}:{columns[column_index]}"
                    )
            if sample_id_index is not None:
                sample_digest.update(actual[sample_id_index].encode("utf-8"))
                sample_digest.update(b"\n")
            if disposition_index is not None:
                disposition_counts[actual[disposition_index] or "<missing>"] += 1
    if next(expected_rows, None) is not None:
        raise BuildError(f"readback_missing_rows:{member}")
    return {
        "rows": row_count,
        "columns": columns,
        "sample_id_sha256": sample_digest.hexdigest() if sample_id_index is not None else None,
        "label_disposition_counts": dict(sorted(disposition_counts.items())) if disposition_index is not None else None,
        "all_cells_match_source_frame": True,
    }


def _count_values(series: object) -> dict[str, int]:
    counts = series.astype("string").fillna("<missing>").value_counts(dropna=False)  # type: ignore[union-attr]
    return {str(key): int(value) for key, value in counts.items()}


def _readme() -> str:
    return """# E0–E3 cross-market Arena input bundle v1

This immutable research bundle joins the pinned Taiwan v8 matrix, the five-index Yahoo feature sidecar, and the per-sample action/label disposition sidecar.

## Members

- `arena_cross_market_e0_e3_model_matrix.csv.gz`: one row per v8 `sample_id`; contains identity, target, the ten v8 core features, and all five indices' date-aligned features. The `manifest.json` defines the feature columns for each E0–E3 experiment.
- `arena_cross_market_sample_audit.csv.gz`: one row per sample; contains target maturity, E0–E3 inclusion reasons, source-action disposition, raw-path status, and comparability flags. These are audit fields and must not be used as model features.
- `yahoo_source_audit_by_decision_date.csv.gz`: source dates, timestamps, hashes, ages, and source qualification fields for each index/date join.
- `build_report.json`: coverage counts, disposition counts, paired sample identity, and qualification gates.
- `manifest.json`: frozen input hashes, output hashes, schema, feature groups, and limitations.

## Qualification

The model matrix preserves the parent v8 target and timestamps. A mature candidate target means only that the parent's maturity/status and target value are present; it does not establish complete corporate-action coverage or comparable total-return prices. The action-disposition sidecar is audit-only. No candidate factor is applied and no target is recomputed.

For a paired E0–E3 comparison, join the model matrix to the audit member by `sample_id` and select `paired_e0_e3_eligible=true`; the model matrix deliberately retains immature, missing-target, and other non-paired rows. Within each experiment, select only the feature columns listed for that group in `manifest.json`, together with the target and identity/time columns.

Yahoo features use the latest source trade date strictly before the Taiwan decision date. The historical Yahoo availability time and verified exchange calendar remain unknown, so this bundle is for R-lane exploratory work and is not PIT-qualified. Use the actual `label_available_at` in any chronological training cutoff; one mature candidate row is later than the expected exit-date 09:05 timestamp.

The bundle does not establish executable fills, action-adjusted daily portfolio paths, net returns, or portfolio-performance eligibility. It does not train a model, write the formal database, upload to Colab/Drive, or contact an external model service.
"""


def build(v8_zip: Path, yahoo_zip: Path, disposition_zip: Path, output_dir: Path) -> dict[str, object]:
    repo = REPO_ROOT
    v8_path = v8_zip if v8_zip.is_absolute() else repo / v8_zip
    yahoo_path = yahoo_zip if yahoo_zip.is_absolute() else repo / yahoo_zip
    disposition_path = disposition_zip if disposition_zip.is_absolute() else repo / disposition_zip
    v8_path = v8_path.resolve(strict=True)
    yahoo_path = yahoo_path.resolve(strict=True)
    disposition_path = disposition_path.resolve(strict=True)
    target_dir, stage_dir = _safe_output_paths(repo, output_dir)
    stage_dir.mkdir(parents=False, exist_ok=False)

    try:
        prepared = load_cross_market_inputs(
            v8_path,
            yahoo_path,
            disposition_path,
            materialize_comparison_frames=False,
        )
        model_matrix = prepared.all_rows
        sample_audit = prepared.sample_inventory
        source_audit = prepared.source_audit
        report = dict(prepared.report)

        required_rows = 453_450
        required_candidate_rows = 439_927
        if len(model_matrix) != required_rows or len(sample_audit) != required_rows:
            raise BuildError("unexpected_parent_sample_row_count")
        if len(source_audit) != 3_023:
            raise BuildError("unexpected_yahoo_decision_date_count")
        if any(
            int(count) != required_candidate_rows
            for count in report["paired_common_rows"].values()
        ):
            raise BuildError("unexpected_paired_e0_e3_row_count")
        if int(report.get("mature_label_rows", -1)) != required_candidate_rows:
            raise BuildError("unexpected_mature_candidate_row_count")
        if report.get("row_label_comparability_established_rows") != 0:
            raise BuildError("unexpected_row_label_comparability_qualification")
        if not sample_audit["sample_id"].reset_index(drop=True).equals(
            model_matrix["sample_id"].reset_index(drop=True)
        ):
            raise BuildError("model_matrix_audit_sample_order_mismatch")
        if sample_audit["label_disposition"].isna().any():
            raise BuildError("label_disposition_missing_after_join")
        feature_columns = list(report["all_model_feature_columns"])
        if not set(feature_columns).issubset(model_matrix.columns):
            raise BuildError("model_feature_columns_missing_from_matrix")
        if set(feature_columns).intersection(ACTION_DISPOSITION_AUDIT_FIELDS):
            raise BuildError("audit_only_fields_leaked_into_feature_allowlist")
        if model_matrix[feature_columns].isna().any().any():
            raise BuildError("model_feature_matrix_contains_missing_values")

        model_path = stage_dir / MODEL_MEMBER
        audit_path = stage_dir / AUDIT_MEMBER
        source_path = stage_dir / SOURCE_MEMBER
        report_path = stage_dir / REPORT_MEMBER
        manifest_path = stage_dir / MANIFEST_MEMBER
        readme_path = stage_dir / README_MEMBER
        _write_gzip_csv(model_matrix, model_path)
        _write_gzip_csv(sample_audit, audit_path)
        _write_gzip_csv(source_audit, source_path)

        model_readback = _verify_gzip_csv(model_path, model_matrix, MODEL_MEMBER)
        audit_readback = _verify_gzip_csv(audit_path, sample_audit, AUDIT_MEMBER)
        source_readback = _verify_gzip_csv(source_path, source_audit, SOURCE_MEMBER)
        if int(model_readback["rows"]) != required_rows or int(audit_readback["rows"]) != required_rows:
            raise BuildError("model_or_audit_readback_row_count_mismatch")
        if int(source_readback["rows"]) != len(source_audit):
            raise BuildError("source_audit_readback_row_count_mismatch")
        if model_readback["sample_id_sha256"] != _sha256_ordered(model_matrix["sample_id"]):
            raise BuildError("model_matrix_readback_sample_hash_mismatch")
        if audit_readback["sample_id_sha256"] != _sha256_ordered(sample_audit["sample_id"]):
            raise BuildError("sample_audit_readback_sample_hash_mismatch")
        if audit_readback["label_disposition_counts"] != _count_values(sample_audit["label_disposition"]):
            raise BuildError("label_disposition_readback_counts_mismatch")

        report.update(
            {
                "bundle_status": "passed_candidate_input_bundle_build",
                "model_matrix_rows": len(model_matrix),
                "model_matrix_columns": len(model_matrix.columns),
                "model_matrix_sample_id_sha256": _sha256_ordered(model_matrix["sample_id"]),
                "sample_audit_rows": len(sample_audit),
                "sample_audit_columns": len(sample_audit.columns),
                "sample_audit_sample_id_sha256": _sha256_ordered(sample_audit["sample_id"]),
                "source_audit_rows": len(source_audit),
                "label_disposition_counts_all_rows": _count_values(sample_audit["label_disposition"]),
                "label_disposition_counts_candidate_target_rows": _count_values(
                    sample_audit.loc[sample_audit["mature_candidate_target_present"], "label_disposition"]
                ),
                "readback": {
                    "model_matrix": model_readback,
                    "sample_audit": audit_readback,
                    "source_audit": source_readback,
                },
                "training_performed": False,
                "cloud_upload_performed": False,
                "formal_database_written": False,
            }
        )
        _json_write(report_path, report)
        artifact_paths = [model_path, audit_path, source_path, report_path]
        input_archives = {
            "taiwan_v8": {
                "path": str(v8_path.relative_to(repo)) if v8_path.is_relative_to(repo) else str(v8_path),
                "sha256": _sha256_file(v8_path),
                "expected_sha256": V8_ARCHIVE_SHA256,
            },
            "yahoo_features": {
                "path": str(yahoo_path.relative_to(repo)) if yahoo_path.is_relative_to(repo) else str(yahoo_path),
                "sha256": _sha256_file(yahoo_path),
                "expected_sha256": SIDECAR_ARCHIVE_SHA256,
            },
            "action_label_disposition": {
                "path": str(disposition_path.relative_to(repo)) if disposition_path.is_relative_to(repo) else str(disposition_path),
                "sha256": _sha256_file(disposition_path),
                "expected_sha256": ACTION_DISPOSITION_ARCHIVE_SHA256,
            },
        }
        if any(item["sha256"] != item["expected_sha256"] for item in input_archives.values()):
            raise BuildError("input_archive_hash_changed_during_build")

        artifacts = {
            path.name: {
                "sha256": _sha256_file(path),
                "bytes": path.stat().st_size,
                "row_count": len(model_matrix) if path == model_path else (
                    len(sample_audit) if path == audit_path else len(source_audit) if path == source_path else None
                ),
                "columns": (
                    model_matrix.columns.tolist() if path == model_path else
                    sample_audit.columns.tolist() if path == audit_path else
                    source_audit.columns.tolist() if path == source_path else None
                ),
            }
            for path in artifact_paths
        }
        manifest = {
            "schema_version": SCHEMA,
            "status": "complete_research_candidate_bundle_not_training_qualification",
            "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "inputs": input_archives,
            "row_count": len(model_matrix),
            "decision_date_range": [
                str(model_matrix["decision_date"].min()),
                str(model_matrix["decision_date"].max()),
            ],
            "unique_symbols": int(model_matrix["symbol"].nunique()),
            "unique_decision_dates": int(model_matrix["decision_date"].nunique()),
            "target": {
                "field": TARGET,
                "semantics": "copied parent v8 scoped-action candidate; no target recomputation or corporate-action factor application",
                "mature_candidate_rows": int(report["mature_label_rows"]),
                "late_after_exit_plus_0905_rows": int(report["mature_label_available_after_exit_plus_0905_rows"]),
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
            },
            "feature_groups": {
                group: {
                    "features": features,
                    "paired_candidate_rows": int(report["paired_common_rows"][group]),
                    "paired_sample_id_sha256": report["paired_common_sample_id_sha256"],
                }
                for group, features in report["model_feature_columns_by_group"].items()
            },
            "model_matrix": {
                "member": MODEL_MEMBER,
                "columns": model_matrix.columns.tolist(),
                "feature_columns": report["all_model_feature_columns"],
                "sample_id_sha256": report["model_matrix_sample_id_sha256"],
                "contains_audit_only_fields": False,
                "paired_sample_filter": "join sample audit by sample_id and require paired_e0_e3_eligible=true",
            },
            "audit": {
                "member": AUDIT_MEMBER,
                "sample_id_sha256": report["sample_audit_sample_id_sha256"],
                "action_disposition_columns": ACTION_DISPOSITION_AUDIT_FIELDS,
                "action_disposition_counts": report["label_disposition_counts_all_rows"],
            },
            "source_audit": {
                "member": SOURCE_MEMBER,
                "row_count": len(source_audit),
                "source_available_at_unknown_rows_by_ticker": {
                    ticker: int(detail["source_available_at_unknown_rows"])
                    for ticker, detail in report["yahoo_source_audit_by_ticker"].items()
                },
            },
            "qualification": {
                "lane": report["lane"],
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "p1_portfolio_performance_eligible": False,
                "net_return_computable": False,
                "training_performed": False,
                "cloud_upload_performed": False,
                "formal_database_written": False,
            },
            "artifacts": artifacts,
        }
        _json_write(manifest_path, manifest)
        readme_path.write_text(_readme(), encoding="utf-8")

        archive_path = stage_dir / "arena_cross_market_e0_e3_input_bundle_v1.zip"
        package_paths = [model_path, audit_path, source_path, report_path, manifest_path, readme_path]
        with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as archive:
            for path in package_paths:
                info = zipfile.ZipInfo(path.name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED if path.suffix == ".gz" else zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                with path.open("rb") as source, archive.open(info, "w") as destination:
                    shutil.copyfileobj(source, destination, length=1024 * 1024)
        with zipfile.ZipFile(archive_path, "r") as archive:
            damaged = archive.testzip()
            if damaged is not None:
                raise BuildError(f"output_archive_crc_failure:{damaged}")
            expected_members = {path.name: _sha256_file(path) for path in package_paths}
            if set(archive.namelist()) != set(expected_members):
                raise BuildError("output_archive_member_set_mismatch")
            for member, expected_hash in expected_members.items():
                digest = hashlib.sha256()
                with archive.open(member, "r") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(block)
                if digest.hexdigest() != expected_hash:
                    raise BuildError(f"output_archive_member_hash_mismatch:{member}")

        receipt = {
            "status": "passed_candidate_input_bundle_build",
            "archive_path": str(output_dir / archive_path.name),
            "archive_sha256": _sha256_file(archive_path),
            "archive_bytes": archive_path.stat().st_size,
            "manifest_sha256": _sha256_file(manifest_path),
            "model_matrix_rows": len(model_matrix),
            "paired_candidate_rows_per_group": report["paired_common_rows"],
            "label_disposition_counts": report["label_disposition_counts_all_rows"],
            "readback": report["readback"],
            "training_performed": False,
            "cloud_upload_performed": False,
            "formal_database_written": False,
        }
        _json_write(stage_dir / "build_receipt.json", receipt)
        os.replace(stage_dir, target_dir)
        receipt["target_directory"] = str(output_dir)
        return receipt
    except Exception:
        if stage_dir.exists() and not target_dir.exists():
            shutil.rmtree(stage_dir)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="建立固定 hash 的跨市場 E0-E3 真實資料研究候選包；不訓練或上傳。"
    )
    parser.add_argument("--v8-zip", type=Path, default=V8_DEFAULT)
    parser.add_argument("--yahoo-zip", type=Path, default=YAHOO_DEFAULT)
    parser.add_argument("--disposition-zip", type=Path, default=DISPOSITION_DEFAULT)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DEFAULT)
    args = parser.parse_args()
    print(json.dumps(build(args.v8_zip, args.yahoo_zip, args.disposition_zip, args.output_dir), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
