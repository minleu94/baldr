"""Build a small, hash-pinned E0 candidate evidence overlay (never a formal dataset)."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile
from collections import Counter, defaultdict
from typing import Any, Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_E0 = PROJECT_ROOT / "output/tasks/nonml-data-completion-20261114/first_arena_price_e0_20261116_v2/arena_first_price_e0_candidate_v2.zip"
DEFAULT_RIGHTS_V5 = PROJECT_ROOT / "output/arena_rights_label_candidates_20261111_v5/rights_label_candidates.csv"
DEFAULT_RIGHTS_RECON = PROJECT_ROOT / "output/arena_rights_and_open_status_reconciliation_20261111_v1/rights_unknown_row_status_7690.csv.gz"
DEFAULT_ACTION_COVERAGE = PROJECT_ROOT / "output/ml_arena_liquid150_action_path_coverage_20261109_v2/arena_liquid150_action_path_coverage_v2.zip"
DEFAULT_TERMS_AUDIT = PROJECT_ROOT / "output/arena_twse_twt49u_quan_144_terms_audit_20261111_v1/twt49u_quan_144_event_audit.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "output/tasks/nonml-data-completion-20261114/first_arena_subsample_20261117_v1"

OVERLAY_COLUMNS = (
    "sample_id", "symbol", "decision_date", "entry_date", "exit_date",
    "candidate_label_status", "candidate_label_available_at",
    "candidate_stock_total_return_bp", "candidate_benchmark_price_return_bp",
    "candidate_benchmark_total_return_bp", "candidate_forward_excess_return_total_return_bp",
    "event_key", "source_event_id", "event_type", "action_label", "effective_date",
    "terms_kind", "terms_event_state", "terms_package_sha256", "historical_pit_qualified",
    "e0_base_label_status", "overlay_semantics",
)
EXCLUSION_COLUMNS = (
    "sample_id", "symbol", "decision_date", "entry_date", "exit_date",
    "e0_label_status", "action_path_candidate_status", "action_event_group_id",
    "event_key", "effective_date", "source_event_ids_json", "candidate_resolution_status",
    "rights_consideration_unknown_any", "event_day_raw_bar_status",
    "source_coverage_completeness", "source_names_json", "source_versions_json",
    "available_at_values_json", "candidate_factor_values_json",
    "exclusion_semantics",
)
DIAGNOSTIC_COLUMNS = (
    "sample_id", "symbol", "decision_date", "entry_date", "exit_date",
    "e0_label_status", "event_key", "effective_date", "source_event_ids_json",
    "action_event_count_holding20", "saved_terms_audit_status", "saved_terms_raw_sha256",
    "unresolved_input_or_source", "formal_label_status",
)


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_csv(path: Path) -> list[dict[str, str]]:
    if path.suffix == ".gz":
        stream = gzip.open(path, "rt", encoding="utf-8-sig", newline="")
    else:
        stream = path.open("r", encoding="utf-8-sig", newline="")
    with stream:
        return list(csv.DictReader(stream))


def _read_zip_csv(archive: zipfile.ZipFile, member: str) -> Iterable[dict[str, str]]:
    with gzip.GzipFile(fileobj=archive.open(member)) as binary:
        text = io.TextIOWrapper(binary, encoding="utf-8-sig", newline="")
        yield from csv.DictReader(text)


def _write_gzip_csv(path: Path, columns: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    with path.open("xb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
            writer = csv.DictWriter(text, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
            text.flush()


def _write_json_create_only(path: Path, value: Any) -> None:
    encoded = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(encoded)


def _key_fields_match(base: dict[str, str], other: dict[str, str]) -> bool:
    return all(base.get(field) == other.get(field) for field in (
        "sample_id", "symbol", "decision_date", "entry_date", "exit_date"
    ))


def build(output_dir: Path = DEFAULT_OUTPUT) -> dict[str, Any]:
    sources = {
        "base_e0_v2": DEFAULT_E0,
        "rights_candidate_rows_v5": DEFAULT_RIGHTS_V5,
        "rights_row_reconciliation": DEFAULT_RIGHTS_RECON,
        "action_path_coverage_v2": DEFAULT_ACTION_COVERAGE,
        "twt49u_terms_audit": DEFAULT_TERMS_AUDIT,
    }
    for name, path in sources.items():
        if not path.is_file():
            raise FileNotFoundError(f"missing source {name}: {path}")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"refusing to overwrite existing evidence directory: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    e0_sha = _sha256_path(sources["base_e0_v2"])
    rights_v5 = _read_csv(sources["rights_candidate_rows_v5"])
    rights_recon = _read_csv(sources["rights_row_reconciliation"])
    rights_by_id = {row["sample_id"]: row for row in rights_v5}
    if len(rights_by_id) != len(rights_v5):
        raise ValueError("duplicate sample_id in v5 rights candidate file")
    recon_by_id = {row["sample_id"]: row for row in rights_recon}
    if len(recon_by_id) != len(rights_recon):
        raise ValueError("duplicate sample_id in rights reconciliation")

    with zipfile.ZipFile(sources["action_path_coverage_v2"]) as action_zip:
        coverage_by_id: dict[str, dict[str, str]] = {}
        for row in _read_zip_csv(action_zip, "sample_window_action_coverage.csv.gz"):
            coverage_by_id[row["sample_id"]] = row
        event_by_id: dict[str, dict[str, str]] = {}
        for row in _read_zip_csv(action_zip, "sample_window_action_event_crosswalk.csv.gz"):
            event_by_id[row["sample_id"]] = row
        group_by_id: dict[str, dict[str, str]] = {}
        for row in _read_zip_csv(action_zip, "action_event_groups_in_path_universe.csv.gz"):
            group_by_id[row["action_event_group_id"]] = row

    conflicts = {
        sample_id: coverage
        for sample_id, coverage in coverage_by_id.items()
        if coverage.get("action_path_candidate_status") == "captured_rights_consideration_unknown"
    }
    terms_rows = _read_csv(sources["twt49u_terms_audit"])
    terms_by_event = {
        f"{row['symbol']}:{row['effective_date']}": row for row in terms_rows
    }
    event_groups_by_key: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(sources["action_path_coverage_v2"]) as action_zip:
        for row in _read_zip_csv(action_zip, "action_event_groups_in_path_universe.csv.gz"):
            event_groups_by_key[f"{row.get('symbol')}:{row.get('effective_date')}"] = row

    overlay_rows: list[dict[str, Any]] = []
    exclusion_rows: list[dict[str, Any]] = []
    diagnostic_rows: list[dict[str, Any]] = []
    base_label_counts: Counter[str] = Counter()
    identity_counts_all: Counter[str] = Counter()
    logical_identity_counts: Counter[str] = Counter()
    logical_source_revision_counts: Counter[str] = Counter()
    logical_time_basis_counts: Counter[str] = Counter()
    logical_cost_counts: Counter[str] = Counter()
    logical_execution_counts: Counter[str] = Counter()
    logical_action_coverage_counts: Counter[str] = Counter()
    symbols: set[str] = set()
    dates: set[str] = set()
    data_rows = 0
    identity_rows = 0
    key_mismatches = 0
    e0_ids: set[str] = set()
    conflict_ids_seen: set[str] = set()
    overlay_ids_seen: set[str] = set()
    rights_unknown_unmatched_rows: list[dict[str, str]] = []

    with zipfile.ZipFile(sources["base_e0_v2"]) as base_zip:
        bad_member = base_zip.testzip()
        if bad_member:
            raise ValueError(f"E0 v2 CRC failed at {bad_member}")
        data_iter = iter(_read_zip_csv(base_zip, "dataset/arena_first_price_e0_candidate_v2.csv.gz"))
        identity_iter = iter(_read_zip_csv(base_zip, "metadata/issuer_identity_candidates.csv.gz"))
        sentinel = object()
        while True:
            row = next(data_iter, sentinel)
            identity = next(identity_iter, sentinel)
            if row is sentinel and identity is sentinel:
                break
            if row is sentinel or identity is sentinel:
                raise ValueError("E0 dataset and identity sidecar row counts differ")
            data_rows += 1
            identity_rows += 1
            e0_ids.add(row["sample_id"])
            if not all(row.get(field) == identity.get(field) for field in (
                "sample_id", "decision_date", "symbol"
            )):
                key_mismatches += 1
                continue
            label = row["label_status"]
            base_label_counts[label] += 1
            identity_counts_all[identity.get("venue_assignment_status", "")] += 1

            rights_row = rights_by_id.get(row["sample_id"])
            if rights_row and label == "excluded_rights_consideration_unknown_in_holding_window":
                if not _key_fields_match(row, rights_row):
                    raise ValueError(f"rights overlay key mismatch: {row['sample_id']}")
                if rights_row.get("candidate_label_status") != "research_candidate_scoped_action_total_return_excess":
                    raise ValueError(f"rights sidecar is not a candidate label: {row['sample_id']}")
                overlay_rows.append({
                    **{field: rights_row.get(field, "") for field in OVERLAY_COLUMNS},
                    "e0_base_label_status": label,
                    "overlay_semantics": "research_candidate_only; historical_pit_qualified=false; does_not_change_E0_v2_or_formal_status",
                })
                overlay_ids_seen.add(row["sample_id"])

            rights_status_row = recon_by_id.get(row["sample_id"])
            if label == "excluded_rights_consideration_unknown_in_holding_window":
                if rights_status_row is None:
                    rights_unknown_unmatched_rows.append(row)

            if row["sample_id"] in conflicts and label == "research_candidate_scoped_action_total_return_excess":
                coverage = conflicts[row["sample_id"]]
                event = event_by_id.get(row["sample_id"], {})
                group = group_by_id.get(event.get("action_event_group_id", ""), {})
                if not _key_fields_match(row, event) or not _key_fields_match(row, coverage):
                    raise ValueError(f"action conflict key mismatch: {row['sample_id']}")
                event_key = f"{event.get('symbol', row['symbol'])}:{event.get('effective_date', '')}"
                exclusion_rows.append({
                    **{field: row.get(field, "") for field in EXCLUSION_COLUMNS},
                    "e0_label_status": label,
                    "action_path_candidate_status": coverage.get("action_path_candidate_status", ""),
                    "action_event_group_id": event.get("action_event_group_id", ""),
                    "event_key": event_key,
                    "effective_date": event.get("effective_date", ""),
                    "source_event_ids_json": event.get("source_event_ids_json", ""),
                    "candidate_resolution_status": event.get("candidate_resolution_status", ""),
                    "rights_consideration_unknown_any": event.get("rights_consideration_unknown_any", ""),
                    "event_day_raw_bar_status": event.get("event_day_raw_bar_status", ""),
                    "source_coverage_completeness": event.get("source_coverage_completeness", ""),
                    "source_names_json": group.get("source_names_json", ""),
                    "source_versions_json": group.get("source_versions_json", ""),
                    "available_at_values_json": group.get("available_at_values_json", ""),
                    "candidate_factor_values_json": group.get("candidate_factor_values_json", ""),
                    "exclusion_semantics": "exclude_from_candidate_view; sidecar marks rights_consideration_unknown; E0 v2 remains unchanged",
                })
                conflict_ids_seen.add(row["sample_id"])

            candidate = (
                label == "research_candidate_scoped_action_total_return_excess"
                and row["sample_id"] not in conflicts
            ) or row["sample_id"] in rights_by_id
            if candidate:
                symbols.add(row["symbol"])
                dates.add(row["decision_date"])
                logical_identity_counts[identity.get("venue_assignment_status", "")] += 1
                logical_source_revision_counts[row.get("candidate_source_revision", "")] += 1
                logical_time_basis_counts[row.get("core_features_available_at_basis", "")] += 1
                logical_cost_counts[row.get("cost_policy_status", "")] += 1
                logical_execution_counts[row.get("execution_feasibility_status", "")] += 1
                coverage = coverage_by_id.get(row["sample_id"])
                logical_action_coverage_counts[
                    coverage.get("action_path_candidate_status", "") if coverage else "no_action_coverage_row"
                ] += 1

        if key_mismatches:
            raise ValueError(f"E0 and identity sidecar key mismatches: {key_mismatches}")

        for row in rights_recon:
            if row["sample_id"] in rights_by_id and row["sample_id"] not in overlay_ids_seen:
                raise ValueError(f"rights candidate missing from E0 overlay merge: {row['sample_id']}")
        if overlay_ids_seen != set(rights_by_id):
            raise ValueError(f"rights overlay IDs absent from E0 or wrong status: {len(set(rights_by_id) - overlay_ids_seen)}")
        for row in rights_unknown_unmatched_rows:
            sample_id = row["sample_id"]
            event_date = "2024-01-24" if row["symbol"] == "6139" else "2024-03-12" if row["symbol"] == "3035" else ""
            event_key = f"{row['symbol']}:{event_date}" if event_date else ""
            saved_terms = terms_by_event.get(event_key, {})
            event_group = event_groups_by_key.get(event_key, {})
            if row["symbol"] == "6139" and event_date == "2024-01-24":
                status = "exact official TWT49U terms exist; E0 row-level candidate target still absent"
                raw_sha = saved_terms.get("raw_response_sha256", "")
                missing_input = "Rebind official entry/exit/benchmark endpoints to these 15 new 2024 recovery sample IDs, then recompute candidate labels; the saved exact event detail covers only the earlier five sample windows."
            elif row["symbol"] == "3035" and event_date == "2024-03-12":
                status = "no exact event row in saved TWT49U detail audit"
                raw_sha = ""
                missing_input = "Exact issuer subscription/right terms for 3035:2024-03-12 are absent from the saved TWT49U detail audit; do not infer from the adjustment factor alone."
            else:
                status = "no matched row-level rights evidence"
                raw_sha = ""
                missing_input = "No exact row-level rights evidence matched this new E0 sample ID."
            diagnostic_rows.append({
                **{field: row.get(field, "") for field in DIAGNOSTIC_COLUMNS},
                "e0_label_status": row.get("label_status", ""),
                "event_key": event_key,
                "effective_date": event_date,
                "source_event_ids_json": event_group.get("source_event_ids_json", ""),
                "action_event_count_holding20": row.get("action_event_count_holding20", ""),
                "saved_terms_audit_status": status,
                "saved_terms_raw_sha256": raw_sha,
                "unresolved_input_or_source": missing_input,
                "formal_label_status": "unqualified; E0 v2 remains unchanged",
            })

    if len(overlay_rows) != len(overlay_ids_seen):
        raise ValueError("rights overlay contains duplicate sample IDs")
    if len(exclusion_rows) != len(conflict_ids_seen):
        raise ValueError("action exclusion contains duplicate sample IDs")
    if len(exclusion_rows) != 130:
        raise ValueError(f"expected 130 E0 candidate/right conflicts; found {len(exclusion_rows)}")
    if len(overlay_rows) != 1988:
        raise ValueError(f"expected 1,988 existing scoped rights candidates; found {len(overlay_rows)}")
    if len(diagnostic_rows) != 35:
        raise ValueError(f"expected 35 E0 rights rows missing from reconciliation; found {len(diagnostic_rows)}")

    _write_gzip_csv(output_dir / "rights_resolved_candidate_overlay_v1.csv.gz", OVERLAY_COLUMNS, overlay_rows)
    _write_gzip_csv(output_dir / "known_action_rights_exclusions_v1.csv.gz", EXCLUSION_COLUMNS, exclusion_rows)
    _write_gzip_csv(output_dir / "unmatched_rights_diagnostics_v1.csv.gz", DIAGNOSTIC_COLUMNS, diagnostic_rows)

    total_labels = sum(base_label_counts.values())
    candidate_after = (
        base_label_counts["research_candidate_scoped_action_total_return_excess"]
        - len(exclusion_rows) + len(overlay_rows)
    )
    total_source_hashes = {
        key: {"path": str(path.relative_to(PROJECT_ROOT)), "bytes": path.stat().st_size, "sha256": _sha256_path(path)}
        for key, path in sources.items()
    }
    manifest = {
        "schema_version": "baldr.arena.first_price_e0_candidate_overlay.v1",
        "created_local_date": "2026-11-17",
        "base_e0_v2": {
            "path": str(sources["base_e0_v2"].relative_to(PROJECT_ROOT)),
            "bytes": sources["base_e0_v2"].stat().st_size,
            "sha256": e0_sha,
            "rows": data_rows,
            "preserved_unchanged": True,
        },
        "source_artifacts": total_source_hashes,
        "counts": {
            "base_rows": data_rows,
            "base_identity_rows": identity_rows,
            "base_label_status_counts": dict(base_label_counts),
            "identity_status_counts_all_rows": dict(identity_counts_all),
            "rights_candidate_overlay_rows": len(overlay_rows),
            "known_rights_conflict_exclusions": len(exclusion_rows),
            "unmatched_rights_diagnostics": len(diagnostic_rows),
            "sidecar_only_rights_rows_not_in_e0": len(set(recon_by_id) - e0_ids),
            "candidate_only_rows_after_overlay_and_exclusions": candidate_after,
            "candidate_only_unique_symbols": len(symbols),
            "candidate_only_unique_decision_dates": len(dates),
            "candidate_only_date_min": min(dates),
            "candidate_only_date_max": max(dates),
            "identity_status_counts_candidate_view": dict(logical_identity_counts),
            "source_revision_counts_candidate_view": dict(logical_source_revision_counts),
            "feature_time_basis_counts_candidate_view": dict(logical_time_basis_counts),
            "cost_policy_status_counts_candidate_view": dict(logical_cost_counts),
            "execution_feasibility_status_counts_candidate_view": dict(logical_execution_counts),
            "action_path_candidate_status_counts_candidate_view": dict(logical_action_coverage_counts),
            "e0_rights_unknown_matched_to_nov11_sidecar": len(set(recon_by_id) & e0_ids),
            "e0_rights_unknown_not_in_nov11_sidecar": len(diagnostic_rows),
            "key_mismatches": key_mismatches,
        },
        "formal_qualification": {
            "formal_eligible_rows": 0,
            "source_pit_qualified_overlay_rows": 0,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "formal_database_written": False,
            "new_database_backup_created": False,
            "reason": "Candidate-only rights labels and action conflict exclusions do not close the global history, PIT, corporate-action coverage, tradability, cost, rights, or untouched holdout gates.",
        },
        "artifacts": {
            "rights_resolved_candidate_overlay_v1.csv.gz": {"rows": len(overlay_rows), "formal_eligible": False},
            "known_action_rights_exclusions_v1.csv.gz": {"rows": len(exclusion_rows), "purpose": "remove contradictory research candidates from the logical candidate view"},
            "unmatched_rights_diagnostics_v1.csv.gz": {"rows": len(diagnostic_rows), "purpose": "named rights rows absent from prior reconciliation"},
        },
    }
    _write_json_create_only(output_dir / "manifest.json", manifest)
    readme = """# E0 v2 candidate overlay v1\n\nThis is a small, local-only evidence overlay pinned to the unchanged E0 v2 ZIP SHA-256. It does not copy or modify the 40 MB base ZIP. It applies 1,988 existing scoped rights-label candidates to matching E0 sample IDs and excludes 130 E0 research-candidate rows whose existing action-path sidecar still says rights consideration is unknown. It also lists 35 E0 rights-unknown rows absent from the November 11 row reconciliation.\n\nEvery overlaid row remains research-candidate-only (`historical_pit_qualified=false`). The action-path source scope is still incomplete, feature timestamps are declarations rather than observed capture times, execution and costs are unknown, and no untouched final holdout exists. The formal eligible count remains zero. No model training, database write, database backup, cloud upload, or source-data capture occurs in this build.\n\n`run_arena_experiment.py --mode e0-candidate-audit` reads this overlay and produces a no-training validation receipt with a chronological split preview. A split preview is not a model comparison or a clean holdout.\n"""
    (output_dir / "README.md").open("x", encoding="utf-8", newline="\n").write(readme)
    receipt = {
        "status": "passed_candidate_overlay_build",
        "output_dir": str(output_dir.relative_to(PROJECT_ROOT)),
        "manifest_sha256": _sha256_path(output_dir / "manifest.json"),
        "artifact_sha256": {
            name: _sha256_path(output_dir / name)
            for name in (
                "rights_resolved_candidate_overlay_v1.csv.gz",
                "known_action_rights_exclusions_v1.csv.gz",
                "unmatched_rights_diagnostics_v1.csv.gz",
                "README.md",
            )
        },
        "formal_eligible_rows": 0,
        "model_training_performed": False,
        "database_modified": False,
        "backup_created": False,
        "cloud_upload": False,
    }
    _write_json_create_only(output_dir / "build_receipt.json", receipt)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    manifest = build(args.output_dir)
    print(json.dumps({
        "output_dir": str(args.output_dir),
        "counts": manifest["counts"],
        "formal_eligible_rows": 0,
        "model_training_performed": False,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
