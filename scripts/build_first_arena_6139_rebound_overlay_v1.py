"""以既有原件補算 E0 中 6139:2024-01-24 的 15 個候選標籤。"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import shutil
from collections import Counter
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path
import zipfile
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
E0_ZIP = ROOT / "output/tasks/nonml-data-completion-20261114/first_arena_price_e0_20261116_v2/arena_first_price_e0_candidate_v2.zip"
V1_DIR = ROOT / "output/tasks/nonml-data-completion-20261114/first_arena_subsample_20261117_v1"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
PRICE_PATH_ZIP = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"
PRICE_GAP_ZIP = ROOT / "output/arena_2024_jan_price_gap_sources_20261111_v1/arena_2024_jan_price_gap_sources_v1.zip"
TERMS_ZIP = ROOT / "output/arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip"
V5_CANDIDATES = ROOT / "output/arena_rights_label_candidates_20261111_v5/rights_label_candidates.csv"
OUTPUT_DIR = ROOT / "output/tasks/nonml-data-completion-20261114/first_arena_subsample_20261117_v3"

EXPECTED_SHA256 = {
    E0_ZIP: "363c6cf849e9c469b99c51670835672a3aa4a1a05354f9e712c21a688344c55e",
    V8_ZIP: "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103",
    PRICE_PATH_ZIP: "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd",
    PRICE_GAP_ZIP: "7cd369bf5ed9ed7e70a97d9e237b8b8c70db8b9cd69051858efc79a8b534e75a",
    TERMS_ZIP: "5576fc9969b5186b845e08fc911cef2f99871e2d0211fe2e124700dd730b6eb0",
    V5_CANDIDATES: "dec6f291169d9bc577da4ca82412cc0d83f35753f270e9a5bea7af2b8af11701",
}

OVERLAY_NAME = "rights_6139_rebound_candidate_overlay_v2.csv.gz"
OVERLAY_COLUMNS = (
    "sample_id", "symbol", "decision_date", "entry_date", "exit_date",
    "candidate_label_status", "candidate_label_available_at",
    "candidate_stock_total_return_bp", "candidate_benchmark_price_return_bp",
    "candidate_benchmark_total_return_bp", "candidate_forward_excess_return_total_return_bp",
    "event_key", "source_event_id", "event_type", "action_label", "effective_date",
    "terms_kind", "terms_event_state", "terms_package_sha256", "historical_pit_qualified",
    "e0_base_label_status", "overlay_semantics",
)
DIAGNOSTIC_NAME = "unmatched_rights_diagnostics_v2.csv.gz"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_gzip_csv_from_zip(archive: zipfile.ZipFile, member: str):
    with gzip.GzipFile(fileobj=archive.open(member)) as stream:
        yield from csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline=""))


def read_plain_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def round_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def compute_targets(
    stock_entry: Decimal,
    stock_exit: Decimal,
    price_entry: Decimal,
    price_exit: Decimal,
    tri_entry: Decimal,
    tri_exit: Decimal,
    factor: Decimal,
) -> dict[str, int]:
    with localcontext() as context:
        context.prec = 50
        stock_ratio = stock_exit / (stock_entry * factor)
        price_ratio = price_exit / price_entry
        tri_ratio = tri_exit / tri_entry
        return {
            "candidate_stock_total_return_bp": round_bp((stock_ratio - Decimal(1)) * Decimal(10000)),
            "candidate_benchmark_price_return_bp": round_bp((price_ratio - Decimal(1)) * Decimal(10000)),
            "candidate_benchmark_total_return_bp": round_bp((tri_ratio - Decimal(1)) * Decimal(10000)),
            "candidate_forward_excess_return_price_index_bp": round_bp((stock_ratio - price_ratio) * Decimal(10000)),
            "candidate_forward_excess_return_total_return_bp": round_bp((stock_ratio - tri_ratio) * Decimal(10000)),
        }


def write_gzip_csv_create_only(path: Path, columns: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    with path.open("xb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
            writer = csv.DictWriter(text, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            text.flush()


def main() -> int:
    if OUTPUT_DIR.exists() and any(OUTPUT_DIR.iterdir()):
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")
    for path, expected in EXPECTED_SHA256.items():
        actual = sha256_file(path)
        if actual != expected:
            raise ValueError(f"input_sha_mismatch:{path.name}:{actual}!={expected}")

    v1_manifest = json.loads((V1_DIR / "manifest.json").read_text(encoding="utf-8-sig"))
    overlay_v1 = read_gzip_file(V1_DIR / "rights_resolved_candidate_overlay_v1.csv.gz")
    exclusions = read_gzip_file(V1_DIR / "known_action_rights_exclusions_v1.csv.gz")
    diagnostics_v1 = read_gzip_file(V1_DIR / "unmatched_rights_diagnostics_v1.csv.gz")
    existing_overlay_ids = {row["sample_id"] for row in overlay_v1}

    with zipfile.ZipFile(E0_ZIP) as e0, zipfile.ZipFile(V8_ZIP) as v8, zipfile.ZipFile(PRICE_PATH_ZIP) as price_path, zipfile.ZipFile(PRICE_GAP_ZIP) as gaps:
        package_manifest = json.loads(e0.read("manifest.json"))
        event_audit = read_plain_csv_member(
            zipfile.ZipFile(TERMS_ZIP), "twt49u_quan_144_event_audit.csv"
        )
        term_rows = [row for row in event_audit if row["event_key"] == "6139:2024-01-24"]
        if len(term_rows) != 1:
            raise ValueError(f"expected one exact 6139 terms audit row, got {len(term_rows)}")
        terms = term_rows[0]
        if terms["formula_status"] != "exact_reconciled" or terms["formula_verified"] != "True":
            raise ValueError("6139 saved official terms are not exact_reconciled")
        if terms["raw_response_sha256"] != "402e83eec0d54fa8f7f5650291ec00f35554554e0d6f09bd8c70b5bbb1c75bb9":
            raise ValueError("6139 official TWT49U raw-response hash mismatch")
        event_source_id = terms["source_event_id"]

        target_rows: dict[str, dict[str, str]] = {}
        identity_rows: dict[str, dict[str, str]] = {}
        for row, identity in zip(
            read_gzip_csv_from_zip(e0, "dataset/arena_first_price_e0_candidate_v2.csv.gz"),
            read_gzip_csv_from_zip(e0, "metadata/issuer_identity_candidates.csv.gz"),
            strict=True,
        ):
            if row["symbol"] == "6139" and row["decision_date"] in {
                "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08",
                "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12", "2024-01-15",
                "2024-01-16", "2024-01-17", "2024-01-18", "2024-01-19", "2024-01-22",
            }:
                if row["label_status"] != "excluded_rights_consideration_unknown_in_holding_window":
                    raise ValueError(f"unexpected E0 rights status: {row['sample_id']}")
                target_rows[row["sample_id"]] = row
                identity_rows[row["sample_id"]] = identity
        if len(target_rows) != 15:
            raise ValueError(f"expected 15 E0 6139 rows, got {len(target_rows)}")
        if set(target_rows) & existing_overlay_ids:
            raise ValueError("6139 supplemental IDs overlap the existing v1 rights overlay")

        event_rows = [
            row for row in read_gzip_csv_from_zip(v8, "rights_unknown_sample_events.csv.gz")
            if row["symbol"] == "6139" and row["effective_date"] == "2024-01-24"
        ]
        event_rows = [row for row in event_rows if row["source_event_id"] == event_source_id]
        if not event_rows or any(row["adjustment_factor"] != "0.9915" for row in event_rows):
            raise ValueError("6139 event factor does not match the saved exact event evidence")
        factor = Decimal(event_rows[0]["adjustment_factor"])

        benchmark_by_date = {
            row["session_date"]: row
            for row in read_gzip_csv_from_zip(v8, "benchmark_daily_endpoints.csv.gz")
        }
        v5_rows = [r for r in read_plain_csv(V5_CANDIDATES) if r["event_key"] == "6139:2024-01-24"]
        if len(v5_rows) != 5:
            raise ValueError(f"expected five prior 6139 v5 rows for formula control, got {len(v5_rows)}")
        need_price_keys = {
            (row["symbol"], date)
            for row in target_rows.values()
            for date in (row["entry_date"], row["exit_date"])
        }
        need_price_keys.update(
            (row["symbol"], date)
            for row in v5_rows
            for date in (row["entry_date"], row["exit_date"])
        )
        opens: dict[tuple[str, str], str] = {}
        for row in read_gzip_csv_from_zip(price_path, "daily_prices_raw.csv.gz"):
            key = (row["symbol"], row["date"])
            if key in need_price_keys and row["open_raw_unadjusted"].strip():
                opens[key] = row["open_raw_unadjusted"].strip()
        for row in read_gzip_csv_from_zip(gaps, "recovered_raw_daily_prices_8days.csv.gz"):
            key = (row["證券代號"], f"{row['日期'][:4]}-{row['日期'][4:6]}-{row['日期'][6:8]}")
            if key not in need_price_keys:
                continue
            value = row["開盤價"].strip()
            if not value:
                continue
            previous = opens.get(key)
            if previous is not None and Decimal(previous) != Decimal(value):
                raise ValueError(f"conflicting official/raw open endpoints for {key}")
            opens[key] = value
        if set(opens) != need_price_keys:
            raise ValueError(f"missing 6139 endpoints: {sorted(need_price_keys - set(opens))}")

        computed_by_sample: dict[str, dict[str, Any]] = {}
        rebound_rows: list[dict[str, Any]] = []
        for sample_id, row in sorted(target_rows.items(), key=lambda item: item[1]["decision_date"]):
            e_date, x_date = row["entry_date"], row["exit_date"]
            if e_date not in benchmark_by_date or x_date not in benchmark_by_date:
                raise ValueError(f"missing benchmark endpoints for {sample_id}")
            be, bx = benchmark_by_date[e_date], benchmark_by_date[x_date]
            values = compute_targets(
                Decimal(opens[("6139", e_date)]), Decimal(opens[("6139", x_date)]),
                Decimal(be["taiex_price_index_open"]), Decimal(bx["taiex_price_index_open"]),
                Decimal(be["total_return_index_open_proxy"]), Decimal(bx["total_return_index_open_proxy"]),
                factor,
            )
            computed_by_sample[sample_id] = values
            rebound_rows.append({
                "sample_id": sample_id,
                "symbol": "6139",
                "decision_date": row["decision_date"],
                "entry_date": e_date,
                "exit_date": x_date,
                "candidate_label_status": "research_candidate_scoped_action_total_return_excess",
                "candidate_label_available_at": f"{x_date}T09:05:00+08:00",
                "candidate_stock_total_return_bp": str(values["candidate_stock_total_return_bp"]),
                "candidate_benchmark_price_return_bp": str(values["candidate_benchmark_price_return_bp"]),
                "candidate_benchmark_total_return_bp": str(values["candidate_benchmark_total_return_bp"]),
                "candidate_forward_excess_return_total_return_bp": str(values["candidate_forward_excess_return_total_return_bp"]),
                "event_key": "6139:2024-01-24",
                "source_event_id": event_source_id,
                "event_type": "ex_right_dividend_result",
                "action_label": "權",
                "effective_date": "2024-01-24",
                "terms_kind": terms["terms_kind"],
                "terms_event_state": "official_twse_twt49u_detail_exact_reconciled",
                "terms_package_sha256": "5576fc9969b5186b845e08fc911cef2f99871e2d0211fe2e124700dd730b6eb0",
                "historical_pit_qualified": "false",
                "e0_base_label_status": row["label_status"],
                "overlay_semantics": "Exact saved TWSE TWT49U terms reconciled; 6139 raw entry/exit opens rebound from existing forward-price path plus the 2024 official gap-recovery package; TAIEX/TRI open endpoints use the pinned v8 benchmark sidecar. Candidate-only; local price-source rights, feature PIT, tradability and costs remain unqualified.",
            })

        # Reproduce the five already-published v5 rows as an independent formula check.
        control_count = 0
        for control in v5_rows:
            e_date, x_date = control["entry_date"], control["exit_date"]
            if e_date not in benchmark_by_date or x_date not in benchmark_by_date:
                raise ValueError("missing old 6139 benchmark control endpoints")
            be, bx = benchmark_by_date[e_date], benchmark_by_date[x_date]
            e_open = opens.get(("6139", e_date))
            x_open = opens.get(("6139", x_date))
            if e_open is None or x_open is None:
                raise ValueError("missing old 6139 formula-control price endpoints")
            control_values = compute_targets(
                Decimal(e_open), Decimal(x_open), Decimal(be["taiex_price_index_open"]),
                Decimal(bx["taiex_price_index_open"]), Decimal(be["total_return_index_open_proxy"]),
                Decimal(bx["total_return_index_open_proxy"]), factor,
            )
            for field, key in (
                ("candidate_stock_total_return_bp", "candidate_stock_total_return_bp"),
                ("candidate_benchmark_price_return_bp", "candidate_benchmark_price_return_bp"),
                ("candidate_benchmark_total_return_bp", "candidate_benchmark_total_return_bp"),
                ("candidate_forward_excess_return_total_return_bp", "candidate_forward_excess_return_total_return_bp"),
            ):
                if str(control_values[key]) != control[field]:
                    raise ValueError(f"6139 v5 formula control mismatch: {control['sample_id']} {field}")
            control_count += 1

    remaining_diagnostics = [row for row in diagnostics_v1 if row["symbol"] != "6139"]
    if len(remaining_diagnostics) != 20:
        raise ValueError(f"expected 20 unresolved 3035 diagnostics after 6139 bind, got {len(remaining_diagnostics)}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    # Copy the small v1 sidecars into a new immutable evidence version; v1 remains untouched.
    copied = {}
    for filename in ("rights_resolved_candidate_overlay_v1.csv.gz", "known_action_rights_exclusions_v1.csv.gz"):
        target = OUTPUT_DIR / filename
        with target.open("xb") as stream:
            stream.write((V1_DIR / filename).read_bytes())
        copied[filename] = sha256_file(target)
    write_gzip_csv_create_only(OUTPUT_DIR / OVERLAY_NAME, OVERLAY_COLUMNS, rebound_rows)
    write_gzip_csv_create_only(
        OUTPUT_DIR / DIAGNOSTIC_NAME,
        tuple(remaining_diagnostics[0].keys()),
        remaining_diagnostics,
    )

    source_hashes = {str(path.relative_to(ROOT)).replace("\\", "/"): {"bytes": path.stat().st_size, "sha256": sha256_file(path)} for path in EXPECTED_SHA256}
    identity_counts = Counter(row["venue_assignment_status"] for row in identity_rows.values())
    manifest = json.loads(json.dumps(v1_manifest))
    counts = manifest["counts"]
    counts["rights_candidate_overlay_rows"] = 2003
    counts["known_rights_conflict_exclusions"] = len(exclusions)
    counts["unmatched_rights_diagnostics"] = 20
    counts["e0_rights_unknown_not_in_nov11_sidecar"] = 20
    counts["candidate_only_rows_after_overlay_and_exclusions"] = 450319
    counts["candidate_only_decision_date_min"] = "2014-04-08"
    counts["candidate_only_decision_date_max"] = "2026-10-05"
    counts["identity_status_counts_candidate_view"] = dict(Counter(counts["identity_status_counts_candidate_view"]) + identity_counts)
    counts["source_revision_counts_candidate_view"]["2024_full_affected_recovery_v2"] += 15
    counts["feature_time_basis_counts_candidate_view"]["declared_daily_decision_cutoff_not_observed_source_capture_time"] += 15
    counts["cost_policy_status_counts_candidate_view"][""] += 15
    counts["execution_feasibility_status_counts_candidate_view"][""] += 15
    counts["action_path_candidate_status_counts_candidate_view"]["no_action_coverage_row"] += 15
    manifest["schema_version"] = "baldr.arena.first_price_e0_candidate_overlay.v2"
    manifest["created_local_date"] = "2026-11-17"
    manifest["parent_overlay_v1"] = {
        "path": str((V1_DIR / "manifest.json").relative_to(ROOT)).replace("\\", "/"),
        "sha256": sha256_file(V1_DIR / "manifest.json"),
        "candidate_only_rows": 450304,
    }
    manifest["source_artifacts"]["6139_twt49u_endpoint_rebind_v1"] = {
        "path": str(TERMS_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "bytes": TERMS_ZIP.stat().st_size,
        "sha256": sha256_file(TERMS_ZIP),
        "raw_event_response_sha256": terms["raw_response_sha256"],
        "event_key": "6139:2024-01-24",
        "candidate_rows_recomputed": 15,
        "v5_formula_control_rows_reproduced": control_count,
    }
    manifest["source_artifacts"]["forward_price_path_zip"] = {
        "path": str(PRICE_PATH_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "bytes": PRICE_PATH_ZIP.stat().st_size,
        "sha256": sha256_file(PRICE_PATH_ZIP),
    }
    manifest["source_artifacts"]["2024_jan_official_price_gap_zip"] = {
        "path": str(PRICE_GAP_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "bytes": PRICE_GAP_ZIP.stat().st_size,
        "sha256": sha256_file(PRICE_GAP_ZIP),
    }
    manifest["source_artifacts"]["v5_candidate_formula_control"] = {
        "path": str(V5_CANDIDATES.relative_to(ROOT)).replace("\\", "/"),
        "bytes": V5_CANDIDATES.stat().st_size,
        "sha256": sha256_file(V5_CANDIDATES),
    }
    manifest["formal_qualification"]["formal_eligible_rows"] = 0
    manifest["formal_qualification"]["source_pit_qualified_overlay_rows"] = 0
    manifest["formal_qualification"]["reason"] += " The 6139 rows have exact saved event terms and row-level candidate targets now, but source rights for historical price inputs, source-time evidence for features, source-scope completeness, identity, tradability, costs and final holdout still fail."
    manifest["artifacts"][OVERLAY_NAME] = {"rows": 15, "formal_eligible": False, "event_key": "6139:2024-01-24"}
    manifest["artifacts"][DIAGNOSTIC_NAME] = {"rows": 20, "purpose": "remaining 3035:2024-03-12 event terms are not in saved exact TWT49U detail audit"}
    manifest["artifacts"]["rights_resolved_candidate_overlay_v1.csv.gz"] = {"rows": 1988, "formal_eligible": False, "preserved_parent_overlay": True}
    manifest["build_inputs_sha256"] = source_hashes
    manifest["counts"]["unmatched_6139_rows_rebound"] = 15
    manifest["counts"]["unresolved_3035_rows"] = 20
    manifest_path = OUTPUT_DIR / "manifest.json"
    with manifest_path.open("xb") as stream:
        stream.write((json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    readme = """# E0 v2 candidate overlay v2

This local-only evidence version preserves the v1 overlay and adds 15 candidate labels for `6139:2024-01-24`. It reuses the exact saved TWSE TWT49U terms, the pinned v8 TAIEX/TRI endpoint sidecar, the existing raw price path, and the official eight-day January 2024 recovery archive. Five earlier `6139:2024-01-24` v5 candidate rows were independently recomputed with zero difference as a formula control.

These 15 rows remain research candidates. The historical daily-price source rights and original source capture clocks are not established, core feature timestamps are declarations, daily tradability/costs are unknown, corporate-action source coverage is incomplete, and no untouched final holdout exists. Formal eligible rows remain zero. The E0 v2 ZIP is unchanged; no DB write, training, backup, new network capture, or cloud upload occurred.

The remaining 20 rights-unknown E0 rows are `3035` decisions from 2024-03-04 through 2024-03-08 crossing `3035:2024-03-12`; exact issuer subscription/right terms are absent from the saved TWT49U detail audit. The candidate label overlay must never be presented as a formal label.
"""
    with (OUTPUT_DIR / "README.md").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(readme)
    receipt = {
        "status": "passed_candidate_6139_rebind",
        "output_dir": str(OUTPUT_DIR.relative_to(ROOT)).replace("\\", "/"),
        "candidate_rows_recomputed": len(rebound_rows),
        "formula_control_rows_reproduced": control_count,
        "unresolved_3035_rows": len(remaining_diagnostics),
        "candidate_rows_after_overlay_and_exclusions": 450319,
        "formal_eligible_rows": 0,
        "model_training_performed": False,
        "database_modified": False,
        "backup_created": False,
        "cloud_upload": False,
        "output_hashes": {
            name: sha256_file(OUTPUT_DIR / name)
            for name in (OVERLAY_NAME, DIAGNOSTIC_NAME, "manifest.json", "README.md", "rights_resolved_candidate_overlay_v1.csv.gz", "known_action_rights_exclusions_v1.csv.gz")
        },
    }
    with (OUTPUT_DIR / "build_receipt.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0


def read_gzip_file(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_plain_csv_member(archive: zipfile.ZipFile, member: str) -> list[dict[str, str]]:
    with archive.open(member) as stream:
        return list(csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")))


if __name__ == "__main__":
    raise SystemExit(main())
