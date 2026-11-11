"""建立含精確 TPEx 面額目標覆寫的 E0-E3 R-lane 候選資料包 v4。"""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.research.build_arena_cross_market_input_bundle_v1 import (  # noqa: E402
    _count_values,
    _json_write,
    _sha256_file,
    _sha256_ordered,
    _write_gzip_csv,
)

SCHEMA = "baldr.arena.cross_market_experiment_input.v4"
PARENT_V3_SHA256 = "36d4686b1f0ad37f915c949bcd68886aedd7ce56fa1441318b68bee67e14e3de"
REVALUATION_SHA256 = "844d2d26424f40ca8fff1ab234858cf7ff7360d2a154e939b8f048b3a8617ad2"
PARENT_V3_DEFAULT = Path(
    "output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v3/"
    "arena_cross_market_e0_e3_input_bundle_v3.zip"
)
REVALUATION_DEFAULT = Path(
    "output/ml_arena_tpex_par_value_revaluation_20261109_v1/"
    "arena_tpex_par_value_revaluation_v1.zip"
)
OUTPUT_DEFAULT = Path("output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v4")
ARCHIVE_NAME = "arena_cross_market_e0_e3_input_bundle_v4.zip"
MANIFEST_MEMBER = "manifest.json"
MODEL_MEMBER = "arena_cross_market_e0_e3_model_matrix.csv.gz"
AUDIT_MEMBER = "arena_cross_market_sample_audit.csv.gz"
SOURCE_MEMBER = "yahoo_source_audit_by_decision_date.csv.gz"
REPORT_MEMBER = "build_report.json"
README_MEMBER = "README.md"
OVERRIDE_MEMBER = "arena_cross_market_target_revaluation_overrides.csv.gz"
TARGET = "forward_excess_return_total_return_bp"
PARENT_TARGET = "parent_target_value_bp"

EXPECTED_TARGETS = {
    "observed-5314-2025-02-27": ("-8486", "8322"),
    "observed-5314-2025-03-03": ("-8348", "9744"),
    "observed-5314-2025-03-04": ("-8389", "10428"),
    "observed-5314-2025-03-07": ("-7635", "2185"),
    "observed-5314-2025-03-10": ("-7744", "2261"),
    "observed-5314-2025-03-11": ("-7992", "1426"),
    "observed-5314-2025-03-12": ("-8231", "2747"),
}


class BuildError(RuntimeError):
    """凍結輸入或標籤覆寫不符合候選包契約。"""


def _sha256_bytes(value: bytes) -> str:
    return sha256(value).hexdigest()


def _safe_output_paths(output_dir: Path) -> tuple[Path, Path]:
    """驗證輸出留在 repo output junction，並以詞法路徑保留 junction 身分。"""
    repo = REPO_ROOT
    output_root_lexical = Path(os.path.abspath(repo / "output"))
    requested = output_dir if output_dir.is_absolute() else repo / output_dir
    target = Path(os.path.abspath(requested))
    try:
        relative = target.relative_to(output_root_lexical)
    except ValueError as exc:
        raise BuildError("output_must_be_inside_repo_output") from exc
    if not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise BuildError("output_directory_must_be_named_under_repo_output")
    output_root_resolved = (repo / "output").resolve(strict=True)
    try:
        target.resolve(strict=False).relative_to(output_root_resolved)
    except ValueError as exc:
        raise BuildError("resolved_output_escapes_output_root") from exc
    stage = target.with_name(target.name + ".stage")
    # Path.exists() follows symlinks and treats a dangling link as absent.  The
    # package path is immutable, so reject every existing directory entry.
    if os.path.lexists(target):
        raise BuildError("output_directory_exists_not_overwritten")
    if os.path.lexists(stage):
        raise BuildError("staging_directory_exists_not_overwritten")
    return target, stage


def _read_json_member(archive: zipfile.ZipFile, member: str) -> dict[str, object]:
    try:
        value = json.loads(archive.read(member).decode("utf-8-sig"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BuildError(f"invalid_json_member:{member}") from exc
    if not isinstance(value, dict):
        raise BuildError(f"json_member_not_object:{member}")
    return value


def _read_csv_member(archive: zipfile.ZipFile, member: str):
    import pandas as pd

    try:
        payload = archive.read(member)
    except KeyError as exc:
        raise BuildError(f"missing_archive_member:{member}") from exc
    if not payload:
        raise BuildError(f"empty_archive_member:{member}")
    return pd.read_csv(BytesIO(payload), compression="gzip", dtype="string", keep_default_na=False)


def _read_override(sidecar: zipfile.ZipFile):
    manifest = _read_json_member(sidecar, MANIFEST_MEMBER)
    if manifest.get("schema_version") != "baldr.arena.tpex_par_value_revaluation_candidates.v1":
        raise BuildError("unexpected_tpex_revaluation_schema")
    members = manifest.get("members")
    if not isinstance(members, dict):
        raise BuildError("tpex_revaluation_member_manifest_missing")
    import pandas as pd

    member_manifest = members.get("tpex_par_value_revaluation_candidates.csv.gz")
    if not isinstance(member_manifest, dict):
        raise BuildError("tpex_revaluation_candidate_member_missing")
    payload = sidecar.read("tpex_par_value_revaluation_candidates.csv.gz")
    if _sha256_bytes(payload) != member_manifest.get("sha256"):
        raise BuildError("tpex_revaluation_candidate_hash_mismatch")
    overrides = pd.read_csv(
        BytesIO(payload), compression="gzip", dtype="string", keep_default_na=False
    )
    expected_fields = {
        "sample_id",
        "symbol",
        "decision_date",
        "event_date",
        "entry_date",
        "exit_date",
        "label_available_at",
        "declared_share_ratio_after_per_before",
        "par_value_before_twd",
        "par_value_after_twd",
        "price_scale_factor_applied_to_entry_price",
        "parent_forward_excess_return_total_return_bp",
        "candidate_forward_excess_return_total_return_bp",
        "candidate_target_delta_bp",
        "parent_label_status",
        "candidate_disposition",
        "candidate_label_eligible",
    }
    if not expected_fields.issubset(set(overrides.columns)):
        raise BuildError("tpex_revaluation_required_fields_missing")
    if len(overrides) != 7 or int(member_manifest.get("row_count", -1)) != 7:
        raise BuildError("unexpected_tpex_revaluation_row_count")
    if overrides["sample_id"].duplicated().any():
        raise BuildError("duplicate_tpex_revaluation_sample_id")
    return manifest, overrides


def _readme() -> str:
    return """# E0-E3 cross-market Arena R-lane candidate input bundle v4

本機探索候選封裝。v4 的 `forward_excess_return_total_return_bp` 目標視圖，已依 TPEx 官方面額變更精確換股率，對 5314 的 7 個持有窗覆寫 v3 父候選值。每列舊父值保存在 sample audit 的 `parent_target_value_bp`，7 列完整覆寫來源與修正前後值另存於 `arena_cross_market_target_revaluation_overrides.csv.gz`。

## 使用邊界

- E0-E3 仍是同一 30 欄 feature allowlist、453,450 個樣本鍵及 3,023 個決策日；每組 439,927 個 feature-paired candidates。覆寫目標與 audit 欄都不是模型特徵。
- Yahoo 海外指數仍是日期對齊、not PIT 候選。資料源本機研究／雲端用途權利未知時，不得把封裝標成已核准或上傳 ready。
- 全域公司行動來源完整性及 label-comparability 仍為 false，qualified labels=0。7 個修正值只是 exploratory candidate，不能用於合格 scorecard 或正式績效結論。
- 2025 為 development-only；holdout=unavailable。此封裝不切 fold、不訓練、不上傳、不寫正式 DB。
- 保留 v3 與 v8 原件不變；v4 只提供具來源 audit 的目標候選視圖。

先讀 `manifest.json` 的 feature allowlist、qualification 和 target revision contract；切分、補值、標準化或訓練不屬於本封裝。
"""


def build(parent_zip: Path, revaluation_zip: Path, output_dir: Path) -> dict[str, object]:
    import pandas as pd

    repo = REPO_ROOT
    parent_path = (parent_zip if parent_zip.is_absolute() else repo / parent_zip).resolve(strict=True)
    revaluation_path = (
        revaluation_zip if revaluation_zip.is_absolute() else repo / revaluation_zip
    ).resolve(strict=True)
    parent_hash = _sha256_file(parent_path)
    revaluation_hash = _sha256_file(revaluation_path)
    if parent_hash != PARENT_V3_SHA256:
        raise BuildError(f"parent_v3_hash_mismatch:{parent_hash}")
    if revaluation_hash != REVALUATION_SHA256:
        raise BuildError(f"revaluation_archive_hash_mismatch:{revaluation_hash}")

    target_dir, stage_dir = _safe_output_paths(output_dir)
    stage_dir.mkdir(parents=False, exist_ok=False)
    try:
        with zipfile.ZipFile(parent_path, "r") as parent_archive, zipfile.ZipFile(
            revaluation_path, "r"
        ) as sidecar_archive:
            if parent_archive.testzip() is not None or sidecar_archive.testzip() is not None:
                raise BuildError("input_archive_crc_failure")
            parent_manifest = _read_json_member(parent_archive, MANIFEST_MEMBER)
            parent_report = _read_json_member(parent_archive, REPORT_MEMBER)
            if parent_manifest.get("schema_version") != "baldr.arena.cross_market_experiment_input.v3":
                raise BuildError("unexpected_parent_v3_schema")
            if int(parent_manifest.get("row_count", -1)) != 453_450:
                raise BuildError("unexpected_parent_v3_row_count")
            if int(parent_manifest.get("unique_decision_dates", -1)) != 3_023:
                raise BuildError("unexpected_parent_v3_decision_date_count")
            if int(parent_manifest.get("target", {}).get("paired_feature_candidate_rows", -1)) != 439_927:
                raise BuildError("unexpected_parent_v3_paired_candidate_count")
            if int(parent_manifest.get("target", {}).get("paired_label_eligible_rows", -1)) != 0:
                raise BuildError("parent_v3_has_unexpected_qualified_labels")
            parent_members = set(parent_archive.namelist())
            required_members = {
                MANIFEST_MEMBER,
                REPORT_MEMBER,
                README_MEMBER,
                MODEL_MEMBER,
                AUDIT_MEMBER,
                SOURCE_MEMBER,
            }
            if parent_members != required_members:
                raise BuildError(f"unexpected_parent_v3_members:{sorted(parent_members)}")
            sidecar_manifest, overrides = _read_override(sidecar_archive)
            if sidecar_manifest.get("archive_role") != "additive_candidate_revaluation_sidecar":
                raise BuildError("unexpected_revaluation_archive_role")
            sidecar_qualification = sidecar_manifest.get("label_eligibility_gate")
            if sidecar_qualification is not False:
                raise BuildError("revaluation_sidecar_gate_not_false")

            model = _read_csv_member(parent_archive, MODEL_MEMBER)
            audit = _read_csv_member(parent_archive, AUDIT_MEMBER)
            source_audit_bytes = parent_archive.read(SOURCE_MEMBER)

        if len(model) != 453_450 or len(audit) != 453_450:
            raise BuildError("parent_v3_row_count_mismatch")
        if model["sample_id"].duplicated().any() or audit["sample_id"].duplicated().any():
            raise BuildError("duplicate_parent_sample_id")
        if not model["sample_id"].reset_index(drop=True).equals(
            audit["sample_id"].reset_index(drop=True)
        ):
            raise BuildError("parent_model_audit_order_mismatch")

        feature_columns = parent_manifest.get("model_matrix", {}).get("feature_columns")
        if not isinstance(feature_columns, list) or len(feature_columns) != 30:
            raise BuildError("parent_feature_allowlist_mismatch")
        if TARGET not in model.columns or TARGET not in audit.columns:
            raise BuildError("parent_target_column_missing")
        if TARGET in feature_columns:
            raise BuildError("target_column_in_feature_allowlist")
        if "symbol" not in model.columns or "symbol" not in audit.columns:
            raise BuildError("parent_symbol_column_missing")
        if set(feature_columns).intersection(
            {
                PARENT_TARGET,
                "target_revision_status",
                "target_revision_event_date",
                "target_revision_scale_factor",
                "target_override_source",
            }
        ):
            raise BuildError("target_audit_column_in_feature_allowlist")

        candidate_ids = set(overrides["sample_id"].tolist())
        if candidate_ids != set(EXPECTED_TARGETS):
            raise BuildError("unexpected_tpex_revaluation_sample_ids")
        if overrides["symbol"].ne("5314").any() or overrides["event_date"].ne("2025-03-31").any():
            raise BuildError("unexpected_tpex_revaluation_event_identity")
        if overrides["declared_share_ratio_after_per_before"].ne("20.00000000").any():
            raise BuildError("unexpected_tpex_declared_share_ratio")
        if overrides["par_value_before_twd"].ne("10.00").any() or overrides[
            "par_value_after_twd"
        ].ne("0.50").any():
            raise BuildError("unexpected_tpex_par_value_change")
        if overrides["price_scale_factor_applied_to_entry_price"].ne("0.05").any():
            raise BuildError("unexpected_tpex_price_scale_factor")
        if overrides["candidate_label_eligible"].str.lower().ne("false").any():
            raise BuildError("revaluation_candidate_inappropriately_eligible")
        if overrides["candidate_disposition"].ne(
            "par_value_corrected_candidate_global_action_coverage_incomplete"
        ).any():
            raise BuildError("unexpected_revaluation_disposition")

        model_positions = {sample_id: index for index, sample_id in enumerate(model["sample_id"])}
        audit_positions = {sample_id: index for index, sample_id in enumerate(audit["sample_id"])}
        for row in overrides.to_dict(orient="records"):
            sample_id = row["sample_id"]
            if sample_id not in model_positions or sample_id not in audit_positions:
                raise BuildError(f"revaluation_sample_not_in_parent:{sample_id}")
            model_index = model_positions[sample_id]
            audit_index = audit_positions[sample_id]
            if model.at[model_index, "symbol"] != "5314" or audit.at[audit_index, "symbol"] != "5314":
                raise BuildError(f"parent_symbol_mismatch:{sample_id}")
            if audit.at[audit_index, "paired_e0_e3_feature_candidate"].lower() != "true":
                raise BuildError(f"revaluation_sample_not_feature_paired:{sample_id}")
            if audit.at[audit_index, "paired_e0_e3_label_eligible"].lower() != "false":
                raise BuildError(f"revaluation_sample_unexpectedly_label_eligible:{sample_id}")
            expected_parent, expected_candidate = EXPECTED_TARGETS[sample_id]
            try:
                expected_delta = int(expected_candidate) - int(expected_parent)
                actual_delta = int(row["candidate_target_delta_bp"])
            except (TypeError, ValueError) as exc:
                raise BuildError(f"invalid_revaluation_bp_value:{sample_id}") from exc
            if actual_delta != expected_delta:
                raise BuildError(f"revaluation_delta_mismatch:{sample_id}")
            for frame, index in ((model, model_index), (audit, audit_index)):
                if frame.at[index, TARGET] != expected_parent:
                    raise BuildError(f"parent_target_mismatch:{sample_id}:{frame.at[index, TARGET]}")
                for field in ("decision_date", "entry_date", "exit_date", "label_available_at", "label_status"):
                    sidecar_field = "parent_label_status" if field == "label_status" else field
                    if field in frame.columns and sidecar_field in row:
                        if frame.at[index, field] != row[sidecar_field]:
                            raise BuildError(f"parent_identity_or_maturity_mismatch:{sample_id}:{field}")
            if row["parent_forward_excess_return_total_return_bp"] != expected_parent:
                raise BuildError(f"override_parent_value_mismatch:{sample_id}")
            if row["candidate_forward_excess_return_total_return_bp"] != expected_candidate:
                raise BuildError(f"override_candidate_value_mismatch:{sample_id}")

        # 建立具名候選目標視圖；舊值只保留在 audit/override provenance，不留在 target 欄。
        if PARENT_TARGET not in audit.columns:
            audit[PARENT_TARGET] = audit[TARGET]
        audit["target_revision_status"] = "unchanged_v3_candidate"
        audit["target_revision_event_date"] = ""
        audit["target_revision_scale_factor"] = ""
        audit["target_override_source"] = ""
        target_updates: dict[str, str] = {}
        for row in overrides.to_dict(orient="records"):
            sample_id = row["sample_id"]
            index = model_positions[sample_id]
            audit_index = audit_positions[sample_id]
            target_value = row["candidate_forward_excess_return_total_return_bp"]
            target_updates[sample_id] = target_value
            model.at[index, TARGET] = target_value
            audit.at[audit_index, TARGET] = target_value
            audit.at[audit_index, "target_revision_status"] = (
                "tpex_5314_par_value_corrected_candidate_not_qualified"
            )
            audit.at[audit_index, "target_revision_event_date"] = row["event_date"]
            audit.at[audit_index, "target_revision_scale_factor"] = row[
                "price_scale_factor_applied_to_entry_price"
            ]
            audit.at[audit_index, "target_override_source"] = "tpex_par_value_revaluation_v1"

        if not audit[TARGET].equals(model[TARGET]):
            raise BuildError("v4_model_audit_target_mismatch")
        if len(target_updates) != 7:
            raise BuildError("unexpected_target_override_count")
        for column in ("label_available_at", "label_status", "decision_at", "entry_date", "exit_date"):
            if column not in model.columns or column not in audit.columns:
                raise BuildError(f"required_temporal_column_missing:{column}")
            if not model[column].reset_index(drop=True).equals(audit[column].reset_index(drop=True)):
                raise BuildError(f"v3_temporal_identity_mismatch:{column}")

        eligible = audit["paired_e0_e3_label_eligible"].str.lower().eq("true")
        paired = audit["paired_e0_e3_feature_candidate"].str.lower().eq("true")
        if int(eligible.sum()) != 0 or int(paired.sum()) != 439_927:
            raise BuildError("candidate_or_eligibility_count_changed")
        if any(
            int(parent_manifest.get("feature_groups", {}).get(group, {}).get("paired_feature_candidate_rows", -1))
            != 439_927
            for group in ("E0", "E1", "E2", "E3")
        ):
            raise BuildError("parent_group_candidate_count_mismatch")
        if model[feature_columns].isna().any().any():
            raise BuildError("model_features_missing_after_overlay")
        if model[feature_columns].eq("").any().any():
            raise BuildError("model_features_empty_after_overlay")
        with zipfile.ZipFile(parent_path, "r") as parent_archive:
            parent_model = _read_csv_member(parent_archive, MODEL_MEMBER)
        if not model[feature_columns].equals(parent_model[feature_columns]):
            raise BuildError("model_feature_values_changed")

        target_override_path = stage_dir / OVERRIDE_MEMBER
        model_path = stage_dir / MODEL_MEMBER
        audit_path = stage_dir / AUDIT_MEMBER
        source_path = stage_dir / SOURCE_MEMBER
        report_path = stage_dir / REPORT_MEMBER
        manifest_path = stage_dir / MANIFEST_MEMBER
        readme_path = stage_dir / README_MEMBER
        _write_gzip_csv(overrides, target_override_path)
        _write_gzip_csv(model, model_path)
        _write_gzip_csv(audit, audit_path)
        source_path.write_bytes(source_audit_bytes)

        parent_report["bundle_schema_version"] = SCHEMA
        parent_report["bundle_status"] = "passed_candidate_target_revaluation_not_training_qualified"
        parent_report["target_revaluation"] = {
            "parent_v3_archive_sha256": parent_hash,
            "revaluation_archive_sha256": revaluation_hash,
            "override_rows": len(overrides),
            "corrected_sample_ids": sorted(target_updates),
            "parent_target_retained_in_audit": True,
            "candidate_label_eligible_rows": 0,
            "source_action_coverage_complete": False,
            "label_comparability_gate_passed": False,
        }
        parent_report["model_matrix_sample_id_sha256"] = _sha256_ordered(model["sample_id"])
        parent_report["sample_audit_sample_id_sha256"] = _sha256_ordered(audit["sample_id"])
        parent_report["target_revaluation_override_member"] = OVERRIDE_MEMBER
        parent_report["training_performed"] = False
        parent_report["cloud_upload_performed"] = False
        parent_report["formal_database_written"] = False
        _json_write(report_path, parent_report)

        def artifact(path: Path, frame=None) -> dict[str, object]:
            payload: dict[str, object] = {"sha256": _sha256_file(path), "bytes": path.stat().st_size}
            if frame is not None:
                payload["row_count"] = len(frame)
                payload["columns"] = frame.columns.tolist()
            return payload

        original_manifest = parent_manifest
        v4_manifest = dict(original_manifest)
        v4_manifest["schema_version"] = SCHEMA
        v4_manifest["status"] = "local_r_exploratory_candidate_bundle_not_pit_and_label_gates_false"
        v4_manifest["parent_v3_bundle"] = {
            "path": str(parent_path),
            "archive_sha256": parent_hash,
            "schema_version": original_manifest["schema_version"],
        }
        v4_manifest["target_revaluation"] = {
            "sidecar_path": str(revaluation_path),
            "sidecar_archive_sha256": revaluation_hash,
            "member": OVERRIDE_MEMBER,
            "source_sidecar_member": "tpex_par_value_revaluation_candidates.csv.gz",
            "source_sidecar_member_sha256": sidecar_manifest["members"][
                "tpex_par_value_revaluation_candidates.csv.gz"
            ]["sha256"],
            "join_key": "sample_id",
            "override_count": len(overrides),
            "corrected_sample_ids": sorted(target_updates),
            "price_scale_factor": "0.05",
            "parent_target_audit_column": PARENT_TARGET,
            "target_column_view": TARGET,
            "target_view_semantics": "v3 parent candidate target with seven exact TPEx 5314 par-value corrections; candidate-only, not label-qualified",
            "label_maturity_preserved": True,
            "candidate_labels_eligible": False,
        }
        v4_manifest["target"] = dict(original_manifest["target"])
        v4_manifest["target"].update(
            {
                "semantics": "v3 candidate target view with seven exact TPEx 5314 par-value corrections; no global label qualification",
                "revaluation_override_rows": len(overrides),
                "paired_label_eligible_rows": 0,
                "row_label_comparability_established_rows": 0,
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
            }
        )
        v4_manifest["model_matrix"] = dict(original_manifest["model_matrix"])
        v4_manifest["model_matrix"]["columns"] = model.columns.tolist()
        v4_manifest["model_matrix"]["sample_id_sha256"] = _sha256_ordered(model["sample_id"])
        v4_manifest["model_matrix"]["contains_audit_only_fields"] = False
        v4_manifest["audit"] = dict(original_manifest["audit"])
        v4_manifest["audit"].update(
            {
                "member": AUDIT_MEMBER,
                "columns": audit.columns.tolist(),
                "sample_id_sha256": _sha256_ordered(audit["sample_id"]),
                "parent_target_audit_column": PARENT_TARGET,
                "target_revision_status_counts": _count_values(audit["target_revision_status"]),
            }
        )
        v4_manifest["target_override_member"] = {
            "member": OVERRIDE_MEMBER,
            "row_count": len(overrides),
            "sample_id_sha256": _sha256_ordered(overrides["sample_id"]),
        }
        v4_manifest["qualification"] = dict(original_manifest["qualification"])
        v4_manifest["qualification"].update(
            {
                "lane": "R_exploratory_date_aligned_not_pit",
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "label_qualified_rows": 0,
                "training_performed": False,
                "cloud_upload_performed": False,
                "formal_database_written": False,
                "2025_data_role": "development_only",
                "holdout": "unavailable",
            }
        )
        readme_path.write_text(_readme(), encoding="utf-8")
        artifacts = {
            MODEL_MEMBER: artifact(model_path, model),
            AUDIT_MEMBER: artifact(audit_path, audit),
            SOURCE_MEMBER: artifact(source_path),
            OVERRIDE_MEMBER: artifact(target_override_path, overrides),
            REPORT_MEMBER: artifact(report_path),
            README_MEMBER: artifact(readme_path),
        }
        _json_write(manifest_path, {**v4_manifest, "artifacts": artifacts})

        package_paths = [
            model_path,
            audit_path,
            source_path,
            target_override_path,
            report_path,
            manifest_path,
            readme_path,
        ]
        archive_path = stage_dir / ARCHIVE_NAME
        with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as archive:
            for path in package_paths:
                info = zipfile.ZipInfo(path.name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED if path.suffix == ".gz" else zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                with path.open("rb") as source, archive.open(info, "w") as dest:
                    shutil.copyfileobj(source, dest, length=1024 * 1024)
        with zipfile.ZipFile(archive_path, "r") as archive:
            expected_members = {path.name for path in package_paths}
            if archive.testzip() is not None or set(archive.namelist()) != expected_members:
                raise BuildError("v4_archive_crc_or_member_set_failure")
            for path in package_paths:
                with archive.open(path.name, "r") as stream:
                    if _sha256_bytes(stream.read()) != _sha256_file(path):
                        raise BuildError(f"v4_archive_member_hash_mismatch:{path.name}")

        receipt = {
            "status": "passed_candidate_target_revaluation_not_training_qualified",
            "archive_path": str(target_dir / ARCHIVE_NAME),
            "target_directory": str(target_dir),
            "archive_sha256": _sha256_file(archive_path),
            "archive_bytes": archive_path.stat().st_size,
            "parent_v3_archive_sha256": parent_hash,
            "revaluation_sidecar_sha256": revaluation_hash,
            "model_rows": len(model),
            "model_features": len(feature_columns),
            "decision_dates": int(model["decision_date"].nunique()),
            "paired_feature_candidate_rows": int(paired.sum()),
            "paired_feature_candidate_rows_per_group": original_manifest["feature_groups"],
            "target_override_rows": len(overrides),
            "target_override_sample_ids": sorted(target_updates),
            "label_eligible_rows": int(eligible.sum()),
            "source_action_coverage_complete": False,
            "label_comparability_gate_passed": False,
            "training_performed": False,
            "cloud_upload_performed": False,
            "formal_database_written": False,
        }
        _json_write(stage_dir / "build_receipt.json", receipt)
        # On Windows os.rename refuses an existing destination, unlike
        # os.replace; together with lexists this keeps publication no-clobber.
        os.rename(stage_dir, target_dir)
        return receipt
    except Exception:
        if stage_dir.exists() and not target_dir.exists():
            shutil.rmtree(stage_dir)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build an immutable E0-E3 candidate bundle with seven exact target overrides; no training or upload."
    )
    parser.add_argument("--parent-v3-zip", type=Path, default=PARENT_V3_DEFAULT)
    parser.add_argument("--revaluation-zip", type=Path, default=REVALUATION_DEFAULT)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DEFAULT)
    args = parser.parse_args()
    print(json.dumps(build(args.parent_v3_zip, args.revaluation_zip, args.output_dir), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
