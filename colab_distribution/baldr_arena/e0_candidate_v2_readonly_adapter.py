"""Read-only adapter for the E0 v2 candidate bundle and evidence overlays.

This adapter validates joins and a chronological split preview. It never fits,
compares, or scores models and it fails closed when its base package hash or
sample keys do not match the versioned evidence manifest.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile
from typing import Any, Iterable

from .purged_walk_forward import MLTimeWindowRow, PurgedWalkForwardSplitter


E0_SCHEMA_VERSION = "baldr.arena.first_price_e0_candidate.v2"
FEATURE_FIELDS = (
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
DATASET_MEMBER = "dataset/arena_first_price_e0_candidate_v2.csv.gz"
IDENTITY_MEMBER = "metadata/issuer_identity_candidates.csv.gz"


class CandidateBundleError(ValueError):
    """Raised when a candidate bundle or evidence overlay fails validation."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_external_csv(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _required_file(root: Path, filename: str) -> Path:
    path = root / filename
    if not path.is_file():
        raise CandidateBundleError(f"required evidence file missing: {filename}")
    return path


def _assert_same_keys(
    base: dict[str, str], evidence: dict[str, str], fields: Iterable[str], label: str
) -> None:
    for field in fields:
        if base.get(field) != evidence.get(field):
            raise CandidateBundleError(
                f"{label} sample key mismatch for {base.get('sample_id')}: {field}"
            )


def _preview_first_fold(
    rows: list[MLTimeWindowRow],
    *,
    minimum_train_dates: int,
    test_date_count: int,
    purge_trading_days: int,
) -> dict[str, Any]:
    all_dates = sorted({row.decision_date for row in rows})
    required = minimum_train_dates + test_date_count
    if len(all_dates) < required:
        raise CandidateBundleError(
            f"not enough candidate dates for split preview: {len(all_dates)} < {required}"
        )
    preview_date_set = set(all_dates[:required])
    preview_rows = [row for row in rows if row.decision_date in preview_date_set]
    folds = PurgedWalkForwardSplitter(
        minimum_train_dates=minimum_train_dates,
        test_date_count=test_date_count,
        purge_trading_days=purge_trading_days,
        embargo_trading_days=0,
    ).split(preview_rows)
    if len(folds) != 1:
        raise CandidateBundleError(
            f"expected one chronological split preview fold, got {len(folds)}"
        )
    fold = folds[0]
    if not fold.train_rows or not fold.test_rows:
        raise CandidateBundleError("split preview produced an empty train or test side")
    train_end_max = max(row.label_end_date for row in fold.train_rows)
    train_decision_max = max(row.decision_date for row in fold.train_rows)
    test_decision_min = min(row.decision_date for row in fold.test_rows)
    if not train_end_max < test_decision_min:
        raise CandidateBundleError("split preview has train label-window leakage")
    if not train_decision_max < test_decision_min:
        raise CandidateBundleError("split preview has chronological overlap")
    return {
        "status": "mechanical_preview_passed",
        "fold_id": fold.fold_id,
        "minimum_train_dates": minimum_train_dates,
        "test_date_count": test_date_count,
        "purge_trading_days": purge_trading_days,
        "train_rows": len(fold.train_rows),
        "train_distinct_dates": len({r.decision_date for r in fold.train_rows}),
        "train_decision_start": min(r.decision_date for r in fold.train_rows),
        "train_decision_end": train_decision_max,
        "train_label_end_max": train_end_max,
        "test_rows": len(fold.test_rows),
        "test_distinct_dates": len({r.decision_date for r in fold.test_rows}),
        "test_decision_start": test_decision_min,
        "test_decision_end": max(r.decision_date for r in fold.test_rows),
        "final_holdout": False,
        "model_training_performed": False,
    }


def audit_candidate_bundle(
    *,
    data_path: str | Path,
    evidence_dir: str | Path,
    minimum_train_dates: int = 1250,
    test_date_count: int = 63,
    purge_trading_days: int = 20,
) -> dict[str, Any]:
    """Validate an E0 candidate ZIP plus versioned overlays without training."""
    data_path = Path(data_path)
    evidence_dir = Path(evidence_dir)
    manifest_path = _required_file(evidence_dir, "manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    actual_sha = sha256_file(data_path)
    expected_sha = manifest.get("base_e0_v2", {}).get("sha256")
    if not expected_sha or actual_sha.casefold() != str(expected_sha).casefold():
        raise CandidateBundleError("base E0 v2 SHA-256 does not match evidence manifest")

    overlay_path = _required_file(
        evidence_dir, "rights_resolved_candidate_overlay_v1.csv.gz"
    )
    exclusions_path = _required_file(
        evidence_dir, "known_action_rights_exclusions_v1.csv.gz"
    )
    overlay = _read_external_csv(overlay_path)
    overlay_source_counts = {overlay_path.name: len(overlay)}
    artifacts = manifest.get("artifacts", {})
    declared_overlay_names = {
        name for name in artifacts
        if name.startswith("rights_") and "candidate_overlay" in name and name != overlay_path.name
    }
    unlisted_overlay_files = {
        path.name for path in evidence_dir.glob("rights_*candidate_overlay*.csv.gz")
    } - declared_overlay_names - {overlay_path.name}
    if unlisted_overlay_files:
        raise CandidateBundleError(
            f"supplemental rights overlay is not declared in evidence manifest: {sorted(unlisted_overlay_files)}"
        )
    for supplemental_name in sorted(declared_overlay_names):
        declared_supplement = artifacts[supplemental_name]
        if declared_supplement.get("formal_eligible") is not False:
            raise CandidateBundleError(
                f"supplemental rights overlay must remain candidate-only: {supplemental_name}"
            )
        supplemental = _read_external_csv(_required_file(evidence_dir, supplemental_name))
        if len(supplemental) != int(declared_supplement.get("rows", -1)):
            raise CandidateBundleError(
                f"supplemental rights overlay row count differs from manifest: {supplemental_name}"
            )
        overlay.extend(supplemental)
        overlay_source_counts[supplemental_name] = len(supplemental)
    exclusions = _read_external_csv(exclusions_path)
    overlay_map = {row["sample_id"]: row for row in overlay}
    exclusion_map = {row["sample_id"]: row for row in exclusions}
    if len(overlay_map) != len(overlay):
        raise CandidateBundleError("duplicate sample_id in candidate overlay")
    if len(exclusion_map) != len(exclusions):
        raise CandidateBundleError("duplicate sample_id in action exclusions")
    if overlay_map.keys() & exclusion_map.keys():
        raise CandidateBundleError("a sample cannot be both overlaid and excluded")

    package_rows = 0
    base_label_counts: dict[str, int] = {}
    identity_counts: dict[str, int] = {}
    feature_missing_cells = 0
    candidate_rows: list[MLTimeWindowRow] = []
    candidate_symbols: set[str] = set()
    candidate_dates: set[str] = set()
    core_basis_counts: dict[str, int] = {}
    cost_counts: dict[str, int] = {}
    execution_counts: dict[str, int] = {}
    found_overlay: set[str] = set()
    found_exclusions: set[str] = set()
    seen_ids: set[str] = set()

    try:
        archive = zipfile.ZipFile(data_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise CandidateBundleError("E0 candidate ZIP is unreadable") from exc
    with archive:
        bad_member = archive.testzip()
        if bad_member:
            raise CandidateBundleError(f"E0 candidate ZIP CRC failed: {bad_member}")
        try:
            package_manifest = json.loads(archive.read("manifest.json"))
            dataset_member = archive.open(DATASET_MEMBER)
            identity_member = archive.open(IDENTITY_MEMBER)
        except (KeyError, json.JSONDecodeError) as exc:
            raise CandidateBundleError("E0 candidate ZIP misses required members") from exc
        if package_manifest.get("schema_version") != E0_SCHEMA_VERSION:
            raise CandidateBundleError("unsupported E0 candidate schema version")
        qualification = package_manifest.get("qualification", {})
        if int(qualification.get("formal_label_eligible_rows", -1)) != 0:
            raise CandidateBundleError("candidate-only adapter expected formal eligibility = 0")
        with gzip.GzipFile(fileobj=dataset_member) as dataset_gz, gzip.GzipFile(
            fileobj=identity_member
        ) as identity_gz:
            dataset_reader = csv.DictReader(
                io.TextIOWrapper(dataset_gz, encoding="utf-8-sig", newline="")
            )
            identity_reader = csv.DictReader(
                io.TextIOWrapper(identity_gz, encoding="utf-8-sig", newline="")
            )
            if not set(FEATURE_FIELDS).issubset(dataset_reader.fieldnames or []):
                raise CandidateBundleError("E0 dataset is missing required feature fields")
            required_fields = {
                "sample_id", "decision_date", "symbol", "entry_date", "exit_date",
                "label_status", "label_available_at", "core_features_available_at_basis",
                "cost_policy_status", "execution_feasibility_status",
            }
            if not required_fields.issubset(dataset_reader.fieldnames or []):
                raise CandidateBundleError("E0 dataset is missing required label or gate fields")
            for row_number, (row, identity) in enumerate(
                zip(dataset_reader, identity_reader, strict=True), start=1
            ):
                package_rows += 1
                sample_id = row.get("sample_id", "")
                if not sample_id or sample_id in seen_ids:
                    raise CandidateBundleError(
                        f"missing or duplicate sample_id at row {row_number}"
                    )
                seen_ids.add(sample_id)
                _assert_same_keys(
                    row,
                    identity,
                    ("sample_id", "decision_date", "symbol"),
                    "identity sidecar",
                )
                label_status = row["label_status"]
                base_label_counts[label_status] = base_label_counts.get(label_status, 0) + 1
                identity_status = identity.get("venue_assignment_status", "")
                identity_counts[identity_status] = identity_counts.get(identity_status, 0) + 1

                if sample_id in overlay_map:
                    overlay_row = overlay_map[sample_id]
                    if label_status != "excluded_rights_consideration_unknown_in_holding_window":
                        raise CandidateBundleError(
                            f"overlay base status is not rights-unknown: {sample_id}"
                        )
                    _assert_same_keys(
                        row,
                        overlay_row,
                        ("sample_id", "symbol", "decision_date", "entry_date", "exit_date"),
                        "rights overlay",
                    )
                    if overlay_row.get("candidate_label_status") != "research_candidate_scoped_action_total_return_excess":
                        raise CandidateBundleError(f"overlay has a non-candidate label: {sample_id}")
                    if overlay_row.get("historical_pit_qualified", "").casefold() != "false":
                        raise CandidateBundleError(f"overlay PIT claim is not fail-closed: {sample_id}")
                    found_overlay.add(sample_id)

                if sample_id in exclusion_map:
                    exclusion = exclusion_map[sample_id]
                    if label_status != "research_candidate_scoped_action_total_return_excess":
                        raise CandidateBundleError(
                            f"action exclusion base status is not a candidate: {sample_id}"
                        )
                    _assert_same_keys(
                        row,
                        exclusion,
                        ("sample_id", "symbol", "decision_date", "entry_date", "exit_date"),
                        "action exclusion",
                    )
                    if exclusion.get("action_path_candidate_status") != "captured_rights_consideration_unknown":
                        raise CandidateBundleError(f"action exclusion status mismatch: {sample_id}")
                    found_exclusions.add(sample_id)

                is_candidate = (
                    label_status == "research_candidate_scoped_action_total_return_excess"
                    and sample_id not in exclusion_map
                ) or sample_id in overlay_map
                if is_candidate:
                    for field in FEATURE_FIELDS:
                        if not row.get(field, "").strip():
                            feature_missing_cells += 1
                    candidate_rows.append(
                        MLTimeWindowRow(
                            row_id=sample_id,
                            decision_date=row["decision_date"],
                            label_end_date=row["exit_date"],
                        )
                    )
                    candidate_symbols.add(row["symbol"])
                    candidate_dates.add(row["decision_date"])
                    for counts, field in (
                        (core_basis_counts, "core_features_available_at_basis"),
                        (cost_counts, "cost_policy_status"),
                        (execution_counts, "execution_feasibility_status"),
                    ):
                        value = row.get(field, "")
                        counts[value] = counts.get(value, 0) + 1

    if found_overlay != overlay_map.keys():
        missing = len(overlay_map.keys() - found_overlay)
        raise CandidateBundleError(f"rights overlay rows not found in E0 base: {missing}")
    if found_exclusions != exclusion_map.keys():
        missing = len(exclusion_map.keys() - found_exclusions)
        raise CandidateBundleError(f"action exclusion rows not found in E0 base: {missing}")
    if package_rows != int(package_manifest.get("counts", {}).get("rows", -1)):
        raise CandidateBundleError("E0 dataset row count does not match package manifest")
    if feature_missing_cells:
        raise CandidateBundleError(
            f"candidate feature matrix has {feature_missing_cells} missing cells"
        )

    split_preview = _preview_first_fold(
        candidate_rows,
        minimum_train_dates=minimum_train_dates,
        test_date_count=test_date_count,
        purge_trading_days=purge_trading_days,
    )
    return {
        "adapter_version": "e0_candidate_v2_readonly_adapter.v2",
        "base_e0_sha256": actual_sha,
        "base_schema_version": package_manifest["schema_version"],
        "base_rows": package_rows,
        "base_label_status_counts": base_label_counts,
        "identity_status_counts_all_rows": identity_counts,
        "rights_overlay_rows": len(overlay),
        "rights_overlay_source_counts": overlay_source_counts,
        "known_action_rights_exclusion_rows": len(exclusions),
        "candidate_only_rows_after_overlay_and_exclusions": len(candidate_rows),
        "candidate_only_unique_symbols": len(candidate_symbols),
        "candidate_only_unique_decision_dates": len(candidate_dates),
        "candidate_only_decision_date_min": min(candidate_dates) if candidate_dates else None,
        "candidate_only_decision_date_max": max(candidate_dates) if candidate_dates else None,
        "feature_missing_cells": feature_missing_cells,
        "core_features_available_at_basis_counts": core_basis_counts,
        "cost_policy_status_counts": cost_counts,
        "execution_feasibility_status_counts": execution_counts,
        "read_status": "passed",
        "split_preview": split_preview,
        "research_exploration_status": "candidate_only; no model was trained or compared",
        "formal_eligible_rows": 0,
        "formal_comparison_status": "blocked_by_data_qualification_gates",
        "final_holdout_available": False,
        "model_training_performed": False,
        "cloud_upload_performed": False,
    }
