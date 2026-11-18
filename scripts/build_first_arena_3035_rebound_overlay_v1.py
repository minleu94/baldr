"""Rebind the saved 3035:2024-03-12 official terms to E0 candidate windows."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_first_arena_6139_rebound_overlay_v1 import (  # noqa: E402
    compute_targets,
    read_gzip_csv_from_zip,
    read_gzip_file,
    read_plain_csv_member,
    sha256_file,
    write_gzip_csv_create_only,
)

TASK = ROOT / "output/tasks/nonml-data-completion-20261114"
E0_ZIP = TASK / "first_arena_price_e0_20261116_v2/arena_first_price_e0_candidate_v2.zip"
PARENT = TASK / "first_arena_subsample_20261117_v3"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
PRICE_ZIP = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"
V12_ZIP = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
RAW_TERMS = PARENT / "raw/twse_twt49u_3035_20240312.json"
TERMS_RECEIPT = PARENT / "twt49u_3035_capture_receipt.json"
OUTPUT = TASK / "first_arena_subsample_20261117_v4"
OVERLAY_NAME = "rights_3035_rebound_candidate_overlay_v1.csv.gz"
DIAGNOSTIC_NAME = "unmatched_rights_diagnostics_v3.csv.gz"
OVERLAY_COLUMNS = (
    "sample_id", "symbol", "decision_date", "entry_date", "exit_date",
    "candidate_label_status", "candidate_label_available_at",
    "candidate_stock_total_return_bp", "candidate_benchmark_price_return_bp",
    "candidate_benchmark_total_return_bp", "candidate_forward_excess_return_total_return_bp",
    "event_key", "source_event_id", "event_type", "action_label", "effective_date",
    "terms_kind", "terms_event_state", "terms_package_sha256", "historical_pit_qualified",
    "e0_base_label_status", "overlay_semantics",
)


def read_plain_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def main() -> int:
    if OUTPUT.exists() and any(OUTPUT.iterdir()):
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT}")

    parent_manifest_path = PARENT / "manifest.json"
    parent_manifest = json.loads(parent_manifest_path.read_text(encoding="utf-8-sig"))
    e0_sha = sha256_file(E0_ZIP)
    if e0_sha != parent_manifest["base_e0_v2"]["sha256"]:
        raise ValueError("E0 v2 package SHA does not match parent evidence manifest")

    raw_bytes = RAW_TERMS.read_bytes()
    terms_receipt = json.loads(TERMS_RECEIPT.read_text(encoding="utf-8-sig"))
    raw_sha = hashlib.sha256(raw_bytes).hexdigest()
    if raw_sha != terms_receipt["sha256"] or len(raw_bytes) != terms_receipt["bytes"]:
        raise ValueError("saved 3035 TWT49U detail does not match its capture receipt")
    detail = json.loads(raw_bytes.decode("utf-8-sig"))
    if detail.get("stat") != "ok" or len(detail.get("data") or []) != 1:
        raise ValueError("saved 3035 TWT49U detail is not a single successful event")
    terms = dict(zip(detail["fields"], detail["data"][0], strict=True))
    if terms.get("股票代號", "").strip() != "3035":
        raise ValueError("saved TWT49U detail symbol mismatch")
    if "12,000,000" not in terms.get("C. (有償) 現金增資", ""):
        raise ValueError("saved TWT49U terms do not identify the expected paid-increase amount")
    if "310" not in terms.get("每股認購金額", "") or "38.62397067" not in terms.get("按股東持股比例每千股認購", ""):
        raise ValueError("saved TWT49U subscription terms differ from expected official event")

    with zipfile.ZipFile(V12_ZIP) as v12:
        factor_rows = [
            row for row in read_gzip_csv_from_zip(v12, "corporate_action_factors_all_sources.csv.gz")
            if row["symbol"] == "3035" and row["effective_date"] == "2024-03-12"
        ]
    if len(factor_rows) != 1:
        raise ValueError(f"expected one official 3035 factor row, got {len(factor_rows)}")
    factor_row = factor_rows[0]
    factor = Decimal(factor_row["adjustment_factor"])
    raw_fields = json.loads(factor_row["raw_fields_json"])
    if (
        factor_row["event_type"] != "ex_right_dividend_result"
        or factor_row["factor_status"] != "available"
        or factor_row["rights_consideration_unknown"].casefold() != "true"
        or factor_row["source_name"] != "twse.TWT49U.ex_right_dividend_result"
        or Decimal(factor_row["official_reference_price"]) / Decimal(factor_row["pre_event_price"]) != factor
        or raw_fields.get("權值+息值") != "2.440988"
        or raw_fields.get("除權息前收盤價") != "363.00"
        or raw_fields.get("除權息參考價") != "360.55"
        or abs((Decimal("363.00") - Decimal("360.55")) - Decimal("2.440988")) > Decimal("0.01")
    ):
        raise ValueError("3035 official TWT49U factor and event terms do not reconcile")

    diagnostics_v2 = read_gzip_file(PARENT / "unmatched_rights_diagnostics_v2.csv.gz")
    target_ids = {row["sample_id"] for row in diagnostics_v2}
    if len(target_ids) != 20 or any(
        row["symbol"] != "3035" or row["event_key"] != "3035:2024-03-12"
        for row in diagnostics_v2
    ):
        raise ValueError("parent diagnostics do not contain exactly the 20 3035 event windows")

    target_rows: dict[str, dict[str, str]] = {}
    identity_rows: dict[str, dict[str, str]] = {}
    existing_overlay = read_gzip_file(PARENT / "rights_6139_rebound_candidate_overlay_v2.csv.gz")
    old_overlay = read_gzip_file(PARENT / "rights_resolved_candidate_overlay_v1.csv.gz")
    exclusions = read_gzip_file(PARENT / "known_action_rights_exclusions_v1.csv.gz")
    covered_ids = {row["sample_id"] for row in old_overlay + existing_overlay}
    if target_ids & covered_ids:
        raise ValueError("3035 supplemental IDs overlap a resolved overlay")

    with zipfile.ZipFile(E0_ZIP) as e0:
        rows = read_gzip_csv_from_zip(e0, "dataset/arena_first_price_e0_candidate_v2.csv.gz")
        identities = read_gzip_csv_from_zip(e0, "metadata/issuer_identity_candidates.csv.gz")
        for row, identity in zip(rows, identities, strict=True):
            if row["sample_id"] in target_ids:
                if row["label_status"] != "excluded_rights_consideration_unknown_in_holding_window":
                    raise ValueError(f"unexpected E0 rights status: {row['sample_id']}")
                target_rows[row["sample_id"]] = row
                identity_rows[row["sample_id"]] = identity
    if target_rows.keys() != target_ids:
        raise ValueError(f"E0 diagnostics do not join one-to-one: missing={len(target_ids-target_rows.keys())}")

    need_price_keys = {
        (row["symbol"], date)
        for row in target_rows.values()
        for date in (row["entry_date"], row["exit_date"])
    }
    opens: dict[tuple[str, str], str] = {}
    benchmark_by_date: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(PRICE_ZIP) as prices, zipfile.ZipFile(V8_ZIP) as v8:
        for row in read_gzip_csv_from_zip(prices, "daily_prices_raw.csv.gz"):
            key = (row["symbol"], row["date"])
            if key in need_price_keys and row.get("open_raw_unadjusted", "").strip():
                opens[key] = row["open_raw_unadjusted"].strip()
        benchmark_by_date = {
            row["session_date"]: row
            for row in read_gzip_csv_from_zip(v8, "benchmark_daily_endpoints.csv.gz")
        }
    if set(opens) != need_price_keys:
        raise ValueError(f"missing 3035 stock opens: {sorted(need_price_keys-set(opens))}")

    event_available = datetime.fromisoformat(factor_row["available_at"])
    rebound_rows: list[dict[str, str]] = []
    computed: dict[str, dict[str, int]] = {}
    for sample_id, row in sorted(target_rows.items(), key=lambda item: item[1]["decision_date"]):
        entry_date, exit_date = row["entry_date"], row["exit_date"]
        if entry_date not in benchmark_by_date or exit_date not in benchmark_by_date:
            raise ValueError(f"missing benchmark endpoints for {sample_id}")
        be, bx = benchmark_by_date[entry_date], benchmark_by_date[exit_date]
        values = compute_targets(
            Decimal(opens[("3035", entry_date)]), Decimal(opens[("3035", exit_date)]),
            Decimal(be["taiex_price_index_open"]), Decimal(bx["taiex_price_index_open"]),
            Decimal(be["total_return_index_open_proxy"]), Decimal(bx["total_return_index_open_proxy"]),
            factor,
        )
        computed[sample_id] = values
        outcome_available = datetime.fromisoformat(f"{exit_date}T09:05:00+08:00")
        available_at = max(event_available, outcome_available).isoformat()
        rebound_rows.append({
            "sample_id": sample_id,
            "symbol": "3035",
            "decision_date": row["decision_date"],
            "entry_date": entry_date,
            "exit_date": exit_date,
            "candidate_label_status": "research_candidate_scoped_action_total_return_excess",
            "candidate_label_available_at": available_at,
            "candidate_stock_total_return_bp": str(values["candidate_stock_total_return_bp"]),
            "candidate_benchmark_price_return_bp": str(values["candidate_benchmark_price_return_bp"]),
            "candidate_benchmark_total_return_bp": str(values["candidate_benchmark_total_return_bp"]),
            "candidate_forward_excess_return_total_return_bp": str(values["candidate_forward_excess_return_total_return_bp"]),
            "event_key": "3035:2024-03-12",
            "source_event_id": factor_row["source_event_id"],
            "event_type": factor_row["event_type"],
            "action_label": "權",
            "effective_date": "2024-03-12",
            "terms_kind": "paid_capital_increase_rights_subscription",
            "terms_event_state": "official_twt49u_detail_terms_and_v12_factor_reconciled",
            "terms_package_sha256": raw_sha,
            "historical_pit_qualified": "false",
            "e0_base_label_status": row["label_status"],
            "overlay_semantics": (
                "Official TWT49UDetail terms match the 3035 2024-03-12 event; official factor/reference-price evidence "
                "is rebound from the saved v12 corporate-action sidecar. Candidate-only: TWTSE website reuse rights, "
                "historical feature capture times, action-source completeness, identity, tradability, costs and final holdout remain unqualified."
            ),
        })

    OUTPUT.mkdir(parents=True, exist_ok=True)
    for filename in (
        "rights_resolved_candidate_overlay_v1.csv.gz",
        "known_action_rights_exclusions_v1.csv.gz",
        "rights_6139_rebound_candidate_overlay_v2.csv.gz",
    ):
        with (OUTPUT / filename).open("xb") as stream:
            stream.write((PARENT / filename).read_bytes())
    (OUTPUT / "raw").mkdir()
    with (OUTPUT / "raw/twse_twt49u_3035_20240312.json").open("xb") as stream:
        stream.write(raw_bytes)
    with (OUTPUT / "twt49u_3035_capture_receipt.json").open("xb") as stream:
        stream.write(TERMS_RECEIPT.read_bytes())
    write_gzip_csv_create_only(OUTPUT / OVERLAY_NAME, OVERLAY_COLUMNS, rebound_rows)
    write_gzip_csv_create_only(OUTPUT / DIAGNOSTIC_NAME, tuple(diagnostics_v2[0].keys()), [])

    manifest = json.loads(json.dumps(parent_manifest))
    counts = manifest["counts"]
    counts["rights_candidate_overlay_rows"] = 2023
    counts["unmatched_rights_diagnostics"] = 0
    counts["e0_rights_unknown_not_in_nov11_sidecar"] = 0
    counts["candidate_only_rows_after_overlay_and_exclusions"] = 450339
    for key, field in (
        ("identity_status_counts_candidate_view", "venue_assignment_status"),
        ("source_revision_counts_candidate_view", "candidate_source_revision"),
        ("feature_time_basis_counts_candidate_view", "core_features_available_at_basis"),
        ("cost_policy_status_counts_candidate_view", "cost_policy_status"),
        ("execution_feasibility_status_counts_candidate_view", "execution_feasibility_status"),
    ):
        additions = Counter((identity_rows[sid] if field == "venue_assignment_status" else target_rows[sid]).get(field, "") for sid in target_ids)
        old = Counter(counts[key])
        old.update(additions)
        counts[key] = dict(old)
    counts["action_path_candidate_status_counts_candidate_view"]["no_action_coverage_row"] += 20

    # Recompute candidate cardinalities from the pinned E0 rows and all three overlays.
    included_overlay_ids = covered_ids | target_ids
    excluded_ids = {row["sample_id"] for row in exclusions}
    candidate_symbols: set[str] = set()
    candidate_dates: set[str] = set()
    with zipfile.ZipFile(E0_ZIP) as e0:
        for row in read_gzip_csv_from_zip(e0, "dataset/arena_first_price_e0_candidate_v2.csv.gz"):
            if (
                row["label_status"] == "research_candidate_scoped_action_total_return_excess"
                and row["sample_id"] not in excluded_ids
            ) or row["sample_id"] in included_overlay_ids:
                candidate_symbols.add(row["symbol"])
                candidate_dates.add(row["decision_date"])
    counts["candidate_only_unique_symbols"] = len(candidate_symbols)
    counts["candidate_only_unique_decision_dates"] = len(candidate_dates)
    counts["candidate_only_decision_date_min"] = min(candidate_dates)
    counts["candidate_only_decision_date_max"] = max(candidate_dates)

    manifest["schema_version"] = "baldr.arena.first_price_e0_candidate_overlay.v3"
    manifest["created_local_date"] = "2026-11-17"
    manifest["parent_overlay_v3"] = {
        "path": str(parent_manifest_path.relative_to(ROOT)).replace("\\", "/"),
        "sha256": sha256_file(parent_manifest_path),
        "candidate_only_rows": 450319,
    }
    manifest["source_artifacts"]["3035_twt49u_detail"] = {
        "path": str((OUTPUT / "raw/twse_twt49u_3035_20240312.json").relative_to(ROOT)).replace("\\", "/"),
        "bytes": len(raw_bytes),
        "sha256": raw_sha,
        "url": terms_receipt["url"],
        "received_at_utc": terms_receipt["received_at_utc"],
        "event_key": "3035:2024-03-12",
        "saved_terms": {
            "paid_capital_increase_shares": "12000000",
            "subscription_price_per_share_twd": "310",
            "original_shareholder_ratio_per_1000": "38.62397067",
        },
    }
    manifest["source_artifacts"]["3035_official_factor_v12"] = {
        "path": str(V12_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "bytes": V12_ZIP.stat().st_size,
        "sha256": sha256_file(V12_ZIP),
        "source_event_id": factor_row["source_event_id"],
        "adjustment_factor": factor_row["adjustment_factor"],
        "available_at": factor_row["available_at"],
        "raw_published_right_value": raw_fields["權值+息值"],
    }
    manifest["source_artifacts"]["forward_price_path_zip"] = {
        "path": str(PRICE_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "bytes": PRICE_ZIP.stat().st_size,
        "sha256": sha256_file(PRICE_ZIP),
    }
    manifest["formal_qualification"]["formal_eligible_rows"] = 0
    manifest["formal_qualification"]["source_pit_qualified_overlay_rows"] = 0
    manifest["formal_qualification"]["reason"] += (
        " The 3035 event's exact subscription terms and official factor are now rebound for 20 candidate windows; "
        "source reuse rights, source-time evidence, action-source scope completeness, identity, tradability, costs and final holdout remain unqualified."
    )
    manifest["artifacts"][OVERLAY_NAME] = {
        "rows": 20,
        "formal_eligible": False,
        "event_key": "3035:2024-03-12",
    }
    manifest["artifacts"][DIAGNOSTIC_NAME] = {
        "rows": 0,
        "purpose": "all 35 prior unmatched event windows now have candidate overlays; no formal eligibility implied",
    }
    manifest["counts"]["unmatched_3035_rows_rebound"] = 20
    manifest["counts"]["remaining_unmatched_rights_rows"] = 0
    manifest["build_inputs_sha256"] = {
        str(path.relative_to(ROOT)).replace("\\", "/"): {
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for path in (E0_ZIP, PARENT / "manifest.json", V8_ZIP, PRICE_ZIP, V12_ZIP, RAW_TERMS, TERMS_RECEIPT)
    }

    with (OUTPUT / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    readme = (
        "# E0 v2 candidate overlay v4\n\n"
        "This local-only evidence version preserves the v1 rights overlay and the v3 `6139:2024-01-24` overlay, "
        "and adds 20 candidate labels for `3035:2024-03-12`. Exact TWT49UDetail subscription terms were matched "
        "to the saved official v12 factor/reference-price row. All 35 previously unmatched event windows now have "
        "candidate labels; formal eligible rows remain zero.\n\n"
        "The data is candidate-only. TWSE website reuse rights, historical feature capture times, corporate-action "
        "source-scope completeness, identity, tradability, costs and an untouched final holdout remain unqualified. "
        "No database write, training, backup or cloud upload occurred.\n"
    )
    with (OUTPUT / "README.md").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(readme)

    output_names = [
        "rights_resolved_candidate_overlay_v1.csv.gz", "known_action_rights_exclusions_v1.csv.gz",
        "rights_6139_rebound_candidate_overlay_v2.csv.gz", OVERLAY_NAME, DIAGNOSTIC_NAME,
        "manifest.json", "README.md", "raw/twse_twt49u_3035_20240312.json", "twt49u_3035_capture_receipt.json",
    ]
    receipt = {
        "status": "passed_candidate_3035_rebind",
        "candidate_rows_recomputed": 20,
        "candidate_rows_after_overlay_and_exclusions": 450339,
        "previous_unmatched_rows_resolved": 35,
        "remaining_unmatched_rows": 0,
        "formal_eligible_rows": 0,
        "model_training_performed": False,
        "database_modified": False,
        "backup_created": False,
        "cloud_upload": False,
        "output_hashes": {name: sha256_file(OUTPUT / name) for name in output_names},
    }
    with (OUTPUT / "build_receipt.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps(receipt, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
