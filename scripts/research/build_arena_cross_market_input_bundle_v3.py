from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import os
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from colab_distribution.baldr_arena.cross_market_v3_loader import (  # noqa: E402
    ACTION_DISPOSITION_AUDIT_FIELDS,
    ACTION_DISPOSITION_ARCHIVE_SHA256,
    SIDECAR_ARCHIVE_SHA256,
    V8_ARCHIVE_SHA256,
    load_cross_market_inputs,
)
from scripts.research.build_arena_cross_market_input_bundle_v1 import (  # noqa: E402
    AUDIT_MEMBER,
    MODEL_MEMBER,
    README_MEMBER,
    REPORT_MEMBER,
    SOURCE_MEMBER,
    BuildError,
    _count_values,
    _json_write,
    _safe_output_paths,
    _sha256_file,
    _sha256_ordered,
    _verify_gzip_csv,
    _write_gzip_csv,
)

SCHEMA = "baldr.arena.cross_market_experiment_input.v3"
OUTPUT_DEFAULT = Path("output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v3")
ARCHIVE_NAME = "arena_cross_market_e0_e3_input_bundle_v3.zip"
MANIFEST_MEMBER = "manifest.json"
TARGET = "forward_excess_return_total_return_bp"

COMPANION_DEFAULTS = {
    "raw_daily_outcome_path": (
        Path("output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"),
        "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd",
        "Raw OHLCV only; corporate actions are not applied and daily tradability/costs are incomplete.",
    ),
    "action_path_crosswalk": (
        Path("output/ml_arena_liquid150_action_path_coverage_20261109_v2/arena_liquid150_action_path_coverage_v2.zip"),
        "ccd5bf840cd10ede355b9929c2e5db0933f839616569ca02b1eac0f35422c1dc",
        "Observed candidate events only; not exhaustive and no factors are applied.",
    ),
    "external_twse_action_crosswalk": (
        Path("output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v3/arena_liquid150_external_action_event_crosswalk_v3.zip"),
        "68d961d904b72c30caf8293e3e4f037ff6ec1f708d36ba1fe4be5a617ce18de8",
        "21 candidate events; candidate price ratios are not approved factors.",
    ),
    "external_twse_factor_identity_reconciliation": (
        Path("output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v4/arena_liquid150_external_action_event_crosswalk_v4.zip"),
        "358353ddd3804391f4869663cafd4316ae8cf6c1cb0239e05bc9ee3c9965a192",
        "Six exact source/factor identities among 21 source events; this narrows event identity but not global coverage or label qualification.",
    ),
    "observed_halt_resume_crosswalk": (
        Path("output/ml_arena_liquid150_observed_halt_resume_crosswalk_20261109_v2/arena_liquid150_observed_halt_resume_crosswalk_v2.zip"),
        "64cd19401796e1b106a47b37719107884461afc57423edf0a7e195bfe67b810b",
        "2025-2026 observed event candidates only; not a complete daily tradability table.",
    ),
}


def _sha256_stream(stream: object) -> str:
    digest = hashlib.sha256()
    while True:
        block = stream.read(1024 * 1024)  # type: ignore[attr-defined]
        if not block:
            break
        digest.update(block)
    return digest.hexdigest()


def _display_path(path: Path, repo: Path) -> str:
    try:
        return str(path.relative_to(repo))
    except ValueError:
        return str(path)


def _readme() -> str:
    return """# E0-E3 cross-market Arena candidate input bundle v3

This is a local research candidate package built from the pinned Taiwan v8 matrix, Yahoo date-aligned feature sidecar, and per-sample corporate-action/label disposition audit. It is not a qualified training or portfolio-performance dataset.

## Members

- `arena_cross_market_e0_e3_model_matrix.csv.gz`: all v8 samples, identity/time fields, the copied parent target, ten Taiwan core features, and five indices' date-aligned features. Use only the group feature allowlist in `manifest.json`.
- `arena_cross_market_sample_audit.csv.gz`: all samples, candidate feature-pair status, explicit label qualification status and reason, v3 action disposition with exact TPEx resolution audit fields, raw-path status, and maturity metadata. Audit fields are not model features.
- `yahoo_source_audit_by_decision_date.csv.gz`: source dates, timestamps, hashes, ages, availability, and PIT qualification fields.
- `build_report.json`, `manifest.json`, and this README: counts, pinned inputs/companions, qualification gates, and limits.

## Two distinct row gates

`paired_e0_e3_feature_candidate=true` means a mature parent target value exists and the required E0-E3 features are complete on the same `sample_id`. It supports only a paired exploratory candidate slice. It does **not** qualify the target.

`paired_e0_e3_label_eligible=true` is required for a qualified label comparison and is true only when row-level label comparability is established. It is false for every row in this version (0 qualified rows). The 439,927 paired rows remain unqualified parent candidates; do not interpret their target values as verified total-return labels. They may only be used in an explicitly labeled exploratory sensitivity analysis if that is separately chosen and recorded.

The target is copied from v8; this package applies no adjustment factor and recomputes no label. Corporate-action source coverage and price comparability are not complete. Yahoo uses the latest captured source trade date strictly before the Taiwan decision date, but historical availability and verified exchange calendars are unknown; the features are date-aligned, exploratory, and not PIT-qualified.

## Portfolio and universe limits

The raw daily path, action crosswalk, external TWSE action crosswalks v3/v4, and observed halt/resume crosswalk are separate hash-pinned companion packages listed in the manifest. They are not merged into this model matrix. Raw OHLCV is unadjusted, action coverage is incomplete, daily tradability is incomplete, and costs are unknown. Net returns, drawdown and executable fills are therefore not qualified. The Top-150 liquidity sample is not a historical Taiwan 50/Mid-Cap 100 constituent universe, and historical issuer episodes remain incomplete.

This bundle is local only. It performs no training, formal database write, or cloud upload. Validation and candidate feature coverage do not imply source rights, PIT, target qualification, or Arena promotion.
"""


def _companion_inputs(repo: Path) -> dict[str, dict[str, object]]:
    results: dict[str, dict[str, object]] = {}
    for name, (relative_path, expected_sha, limitation) in COMPANION_DEFAULTS.items():
        path = repo / relative_path
        actual = _sha256_file(path.resolve(strict=True))
        if actual != expected_sha:
            raise BuildError(f"companion_archive_hash_mismatch:{name}:{actual}")
        results[name] = {
            "path": str(relative_path),
            "sha256": actual,
            "expected_sha256": expected_sha,
            "limitation": limitation,
        }
    return results


def build(v8_zip: Path, yahoo_zip: Path, disposition_zip: Path, output_dir: Path) -> dict[str, object]:
    repo = REPO_ROOT
    v8_path = (v8_zip if v8_zip.is_absolute() else repo / v8_zip).resolve(strict=True)
    yahoo_path = (yahoo_zip if yahoo_zip.is_absolute() else repo / yahoo_zip).resolve(strict=True)
    disposition_path = (disposition_zip if disposition_zip.is_absolute() else repo / disposition_zip).resolve(strict=True)
    companion_inputs = _companion_inputs(repo)
    target_dir, stage_dir = _safe_output_paths(repo, output_dir)
    stage_dir.mkdir(parents=False, exist_ok=False)
    try:
        prepared = load_cross_market_inputs(
            v8_path,
            yahoo_path,
            disposition_path,
            materialize_comparison_frames=False,
        )
        model = prepared.all_rows
        audit = prepared.sample_inventory.copy()
        source_audit = prepared.source_audit
        report = dict(prepared.report)

        # Disambiguate feature-pair coverage from label qualification in this v3 export.
        audit = audit.rename(columns={"paired_e0_e3_eligible": "paired_e0_e3_feature_candidate"})
        target_present = audit["mature_candidate_target_present"].astype(bool)
        comparable = audit["row_label_comparability_established"].astype("string").eq("true")
        audit["paired_e0_e3_label_eligible"] = (
            audit["paired_e0_e3_feature_candidate"].astype(bool) & comparable & target_present
        )
        label_reason = audit["paired_eligibility_reason"].astype("string").copy()
        feature_candidate = audit["paired_e0_e3_feature_candidate"].astype(bool)
        label_reason.loc[feature_candidate & ~comparable] = "candidate_target_not_label_qualified"
        label_reason.loc[audit["paired_e0_e3_label_eligible"]] = "qualified_label_candidate"
        audit["label_eligibility_reason"] = label_reason

        expected_rows = 453_450
        expected_candidate_rows = 439_927
        if len(model) != expected_rows or len(audit) != expected_rows:
            raise BuildError("unexpected_parent_sample_row_count")
        if len(source_audit) != 3_023:
            raise BuildError("unexpected_yahoo_decision_date_count")
        if int(feature_candidate.sum()) != expected_candidate_rows:
            raise BuildError("unexpected_paired_feature_candidate_count")
        if int(audit["paired_e0_e3_label_eligible"].sum()) != 0:
            raise BuildError("unexpected_label_qualified_rows")
        if int(audit["label_disposition"].eq("mature_candidate_rights_consideration_unknown").sum()) != 0:
            raise BuildError("exactly_resolved_mature_rows_left_in_rights_unknown_bucket")
        if int(audit["label_disposition"].eq("mature_candidate_tpex_resolved_rights_event_global_scope_incomplete").sum()) != 92:
            raise BuildError("unexpected_tpex_resolved_disposition_count")
        if int(audit["label_disposition"].eq("mature_candidate_action_or_event_bar_unresolved").sum()) != 672:
            raise BuildError("unexpected_action_or_event_bar_unresolved_disposition_count")
        if any(int(n) != expected_candidate_rows for n in report["paired_common_rows"].values()):
            raise BuildError("unexpected_paired_feature_candidate_group_count")
        if report["row_label_comparability_established_rows"] != 0:
            raise BuildError("unexpected_row_label_comparability_qualification")

        model_features = list(report["all_model_feature_columns"])
        if not set(model_features).issubset(model.columns):
            raise BuildError("model_feature_columns_missing")
        if model[model_features].isna().any().any():
            raise BuildError("model_feature_matrix_contains_missing_values")
        if set(model_features).intersection(ACTION_DISPOSITION_AUDIT_FIELDS):
            raise BuildError("audit_only_field_in_model_features")
        if not audit["sample_id"].reset_index(drop=True).equals(model["sample_id"].reset_index(drop=True)):
            raise BuildError("model_audit_sample_order_mismatch")

        model_path = stage_dir / MODEL_MEMBER
        audit_path = stage_dir / AUDIT_MEMBER
        source_path = stage_dir / SOURCE_MEMBER
        report_path = stage_dir / REPORT_MEMBER
        manifest_path = stage_dir / MANIFEST_MEMBER
        readme_path = stage_dir / README_MEMBER
        _write_gzip_csv(model, model_path)
        _write_gzip_csv(audit, audit_path)
        _write_gzip_csv(source_audit, source_path)
        model_readback = _verify_gzip_csv(model_path, model, MODEL_MEMBER)
        audit_readback = _verify_gzip_csv(audit_path, audit, AUDIT_MEMBER)
        source_readback = _verify_gzip_csv(source_path, source_audit, SOURCE_MEMBER)

        report.update(
            {
                "bundle_schema_version": SCHEMA,
                "bundle_status": "passed_candidate_input_bundle_build_not_training_qualified",
                "model_matrix_rows": len(model),
                "model_matrix_sample_id_sha256": _sha256_ordered(model["sample_id"]),
                "sample_audit_rows": len(audit),
                "sample_audit_sample_id_sha256": _sha256_ordered(audit["sample_id"]),
                "source_audit_rows": len(source_audit),
                "paired_feature_candidate_rows": int(feature_candidate.sum()),
                "paired_label_eligible_rows": int(audit["paired_e0_e3_label_eligible"].sum()),
                "label_eligibility_reason_counts": _count_values(audit["label_eligibility_reason"]),
                "label_disposition_counts_all_rows": _count_values(audit["label_disposition"]),
                "model_feature_columns": model_features,
                "companion_packages": companion_inputs,
                "portfolio_path_qualified": False,
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "training_performed": False,
                "cloud_upload_performed": False,
                "formal_database_written": False,
                "readback": {
                    "model_matrix": model_readback,
                    "sample_audit": audit_readback,
                    "source_audit": source_readback,
                },
            }
        )
        _json_write(report_path, report)
        archive_inputs = {
            "taiwan_v8": {"path": _display_path(v8_path, repo), "sha256": _sha256_file(v8_path), "expected_sha256": V8_ARCHIVE_SHA256},
            "yahoo_features": {"path": _display_path(yahoo_path, repo), "sha256": _sha256_file(yahoo_path), "expected_sha256": SIDECAR_ARCHIVE_SHA256},
            "action_label_disposition": {"path": _display_path(disposition_path, repo), "sha256": _sha256_file(disposition_path), "expected_sha256": ACTION_DISPOSITION_ARCHIVE_SHA256},
        }
        if any(item["sha256"] != item["expected_sha256"] for item in archive_inputs.values()):
            raise BuildError("input_archive_hash_changed_during_build")

        artifacts = {}
        for path, frame in ((model_path, model), (audit_path, audit), (source_path, source_audit)):
            artifacts[path.name] = {
                "sha256": _sha256_file(path),
                "bytes": path.stat().st_size,
                "row_count": len(frame),
                "columns": frame.columns.tolist(),
            }
        artifacts[report_path.name] = {"sha256": _sha256_file(report_path), "bytes": report_path.stat().st_size}
        group_manifest = {
            group: {
                "features": features,
                "paired_feature_candidate_rows": int(report["paired_common_rows"][group]),
                "paired_label_eligible_rows": 0,
                "paired_feature_candidate_sample_id_sha256": report["paired_common_sample_id_sha256"],
            }
            for group, features in report["model_feature_columns_by_group"].items()
        }
        manifest = {
            "schema_version": SCHEMA,
            "status": "local_exploratory_candidate_bundle_label_and_portfolio_gates_false",
            "inputs": archive_inputs,
            "companion_packages": companion_inputs,
            "row_count": len(model),
            "unique_symbols": int(model["symbol"].nunique()),
            "unique_decision_dates": int(model["decision_date"].nunique()),
            "decision_date_range": [str(model["decision_date"].min()), str(model["decision_date"].max())],
            "target": {
                "field": TARGET,
                "semantics": "copied v8 candidate label; no factor applied and no label recomputation",
                "paired_feature_candidate_rows": int(feature_candidate.sum()),
                "paired_label_eligible_rows": int(audit["paired_e0_e3_label_eligible"].sum()),
                "row_label_comparability_established_rows": int(report["row_label_comparability_established_rows"]),
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "label_qualified_filter": "paired_e0_e3_label_eligible == true",
            },
            "feature_groups": group_manifest,
            "model_matrix": {
                "member": MODEL_MEMBER,
                "columns": model.columns.tolist(),
                "feature_columns": model_features,
                "sample_id_sha256": _sha256_ordered(model["sample_id"]),
                "contains_audit_only_fields": False,
            },
            "audit": {
                "member": AUDIT_MEMBER,
                "sample_id_sha256": _sha256_ordered(audit["sample_id"]),
                "feature_candidate_filter": "paired_e0_e3_feature_candidate == true",
                "label_qualified_filter": "paired_e0_e3_label_eligible == true",
                "action_disposition_columns": ACTION_DISPOSITION_AUDIT_FIELDS,
                "label_disposition_counts": _count_values(audit["label_disposition"]),
                "label_eligibility_reason_counts": _count_values(audit["label_eligibility_reason"]),
            },
            "source_audit": {"member": SOURCE_MEMBER, "row_count": len(source_audit)},
            "qualification": {
                "lane": "R_exploratory_date_aligned_not_pit",
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "label_qualified_rows": 0,
                "portfolio_path_qualified": False,
                "daily_tradability_status_complete": False,
                "net_return_computable": False,
                "p1_portfolio_performance_eligible": False,
                "training_performed": False,
                "cloud_upload_performed": False,
                "formal_database_written": False,
            },
            "artifacts": artifacts,
        }
        _json_write(manifest_path, manifest)
        readme_path.write_text(_readme(), encoding="utf-8")

        package_paths = [model_path, audit_path, source_path, report_path, manifest_path, readme_path]
        archive_path = stage_dir / ARCHIVE_NAME
        with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as archive:
            for path in package_paths:
                info = zipfile.ZipInfo(path.name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED if path.suffix == ".gz" else zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                with path.open("rb") as source, archive.open(info, "w") as dest:
                    shutil.copyfileobj(source, dest, length=1024 * 1024)
        with zipfile.ZipFile(archive_path, "r") as archive:
            if archive.testzip() is not None or set(archive.namelist()) != {p.name for p in package_paths}:
                raise BuildError("archive_crc_or_member_set_failure")
            for path in package_paths:
                with archive.open(path.name, "r") as stream:
                    if _sha256_file(path) != _sha256_stream(stream):
                        raise BuildError(f"archive_member_hash_mismatch:{path.name}")

        receipt = {
            "status": "passed_candidate_input_bundle_build_not_training_qualified",
            "archive_path": str(output_dir / ARCHIVE_NAME),
            "archive_sha256": _sha256_file(archive_path),
            "archive_bytes": archive_path.stat().st_size,
            "model_rows": len(model),
            "paired_feature_candidate_rows": int(feature_candidate.sum()),
            "paired_label_eligible_rows": int(audit["paired_e0_e3_label_eligible"].sum()),
            "paired_feature_candidate_rows_per_group": report["paired_common_rows"],
            "label_disposition_counts": _count_values(audit["label_disposition"]),
            "companion_packages": companion_inputs,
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
    parser = argparse.ArgumentParser(description="建立將特徵候選與標籤資格分開的 E0-E3 輸入包 v3；不訓練或上傳。")
    parser.add_argument("--v8-zip", type=Path, default=Path("output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"))
    parser.add_argument("--yahoo-zip", type=Path, default=Path("output/ml_arena_cross_market_yahoo_features_20261109_v1/arena_cross_market_yahoo_features_v1.zip"))
    parser.add_argument("--disposition-zip", type=Path, default=Path("output/ml_arena_liquid150_action_label_disposition_20261109_v3/arena_liquid150_action_label_disposition_v3.zip"))
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DEFAULT)
    args = parser.parse_args()
    print(json.dumps(build(args.v8_zip, args.yahoo_zip, args.disposition_zip, args.output_dir), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
