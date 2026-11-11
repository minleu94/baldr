#!/usr/bin/env python3
"""
建置 E0-E3 R-lane 本機探索輸入包 v5（交付物 A）：
output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip

設計原則：
1. 依 sample_id 載入 E0-E3 v4 固定 30 維特徵矩陣（453,450 列、3,023 決策日）與最新 scoped 候選旁表 v6（5,940 列）。
2. 模型矩陣（model_matrix）維持與 v4 完全一致之 39 欄結構與 30 特徵 allowlist，
   30 個模型特徵數值逐列逐位元不變（流式雜湊驗證），audit 欄絕不混入模型特徵。
3. 明確分離並輸出四種狀態：
   - feature_candidate (e0_e3_features_complete=True): 453,450
   - scoped_label_candidate (exploratory_scoped_label_candidate_present=True): 445,867 (v4 439,927 + v6 5,940)
   - unresolved_sample: 7,583 (rights_blocked=1,753 + zero_event=2,008 + incomplete_open=607 + bucket7_open=65 + tail=3,150)
   - label-eligible (paired_e0_e3_label_eligible=True): 0
4. 強制 historical_pit_qualified=False、source_action_coverage_complete=False、label_comparability_gate_passed=False、
   2025_data_role=development_only、holdout=unavailable。
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "output" / "ml_arena_cross_market_e0_e3_input_bundle_20261111_v5"
OUT_ZIP = OUT_DIR / "arena_cross_market_e0_e3_input_bundle_v5.zip"

FEATURE_ALLOWLIST_30 = [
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
    "gspc_return_1_session_bp",
    "gspc_return_5_session_bp",
    "gspc_return_20_session_bp",
    "gspc_volatility_20_session_bp",
    "ixic_return_1_session_bp",
    "ixic_return_5_session_bp",
    "ixic_return_20_session_bp",
    "ixic_volatility_20_session_bp",
    "sox_return_1_session_bp",
    "sox_return_5_session_bp",
    "sox_return_20_session_bp",
    "sox_volatility_20_session_bp",
    "dji_return_1_session_bp",
    "dji_return_5_session_bp",
    "dji_return_20_session_bp",
    "dji_volatility_20_session_bp",
    "rut_return_1_session_bp",
    "rut_return_5_session_bp",
    "rut_return_20_session_bp",
    "rut_volatility_20_session_bp",
]

PINNED_INPUTS = {
    "v12": (
        ROOT / "output" / "ml_arena_observed_population_20261108_v12" / "arena_observed_population_v12_colab.zip",
        "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb",
    ),
    "v8": (
        ROOT / "output" / "ml_arena_liquid150_open_recovered_20261109_v8" / "arena_liquid150_full_candidate_matrix_v8.zip",
        "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103",
    ),
    "e0_e3_v4": (
        ROOT / "output" / "ml_arena_cross_market_e0_e3_input_bundle_20261109_v4" / "arena_cross_market_e0_e3_input_bundle_v4.zip",
        "a5d41503ebf2c871fb8a8e56f52ee1c6174efff44f1621f206f11f7951b36104",
    ),
    "candidates_v4": (
        ROOT / "output" / "arena_rights_label_candidates_20261111_v4.zip",
        "9338ba57fb635aa207cc310ca64ef3eba56e16be6d856f4121f942c70c32a1b0",
    ),
    "tpex_4743_v2": (
        ROOT / "output" / "arena_tpex_rights_label_candidates_4743_20140825_v2.zip",
        "9780d2725ce556b4d116bcf7cae9ff43f5787502c0c9c3d48a47e7461cf34cec",
    ),
    "twse_twt49u_quan_144_v1": (
        ROOT / "output" / "arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip",
        "5576fc9969b5186b845e08fc911cef2f99871e2d0211fe2e124700dd730b6eb0",
    ),
    "candidates_v5": (
        ROOT / "output" / "arena_rights_label_candidates_20261111_v5.zip",
        "ef01c42fac24784641c47b7280ac64c74a824bada53561999465353633399a8c",
    ),
    "reconciliation_v1": (
        ROOT / "output" / "arena_rights_and_open_status_reconciliation_20261111_v1.zip",
        "b0c52c0280c207ea0d163de077f5aa36fbae04451795f8dac9d1f8f6784dc52d",
    ),
}


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    print("Step 3.1: Verifying pinned baseline SHA-256 + reading v6 sidecar...")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    input_meta: dict[str, dict[str, Any]] = {}
    for k, (path, expected_sha) in PINNED_INPUTS.items():
        actual = file_sha256(path)
        if actual != expected_sha:
            raise ValueError(f"SHA mismatch for {k}: expected {expected_sha}, got {actual}")
        input_meta[k] = {
            "path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "size_bytes": path.stat().st_size,
            "sha256": actual,
        }

    v6_zip = ROOT / "output" / "arena_rights_label_candidates_20261111_v6.zip"
    if not v6_zip.exists():
        raise FileNotFoundError(v6_zip)
    v6_sha = file_sha256(v6_zip)
    input_meta["candidates_v6"] = {
        "path": str(v6_zip.relative_to(ROOT)).replace("\\", "/"),
        "size_bytes": v6_zip.stat().st_size,
        "sha256": v6_sha,
    }

    # Load v6 candidates, v5 set (to label inherited_v5 vs net_new_v6 cleanly), unresolved_pair_rows, and v6 summary
    v6_map: dict[str, dict[str, str]] = {}
    v6_unresolved_by_sid: dict[str, list[str]] = {}
    with zipfile.ZipFile(v6_zip) as z6:
        with z6.open("rights_label_candidates.csv") as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
                v6_map[r["sample_id"]] = r
        with z6.open("unresolved_event_windows.csv") as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
                v6_unresolved_by_sid.setdefault(r["sample_id"], []).append(r["resolution_blocker"])
        v6_scope_summary = json.loads(z6.read("unresolved_scope_summary.json").decode("utf-8"))

    with zipfile.ZipFile(PINNED_INPUTS["candidates_v5"][0]) as z5:
        with z5.open("rights_label_candidates.csv") as f:
            v5_sids = {r["sample_id"] for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))}

    # Load recon_v1 2683 bucket mapping (so unresolved missing-open rows carry exact bucket classification)
    recon_2683_map: dict[str, str] = {}
    with zipfile.ZipFile(PINNED_INPUTS["reconciliation_v1"][0]) as zr:
        with zr.open("missing_open_endpoint_row_status_2683.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                recon_2683_map[r["sample_id"]] = r["disposition_bucket"]

    v4_zip = PINNED_INPUTS["e0_e3_v4"][0]
    with zipfile.ZipFile(v4_zip) as zv4:
        v4_manifest = json.loads(zv4.read("manifest.json").decode("utf-8"))
        v4_build_report = json.loads(zv4.read("build_report.json").decode("utf-8"))
        yahoo_bytes = zv4.read("yahoo_source_audit_by_decision_date.csv.gz")
        overrides_bytes = zv4.read("arena_cross_market_target_revaluation_overrides.csv.gz")

    assert v4_manifest["model_matrix"]["feature_columns"] == FEATURE_ALLOWLIST_30

    # Prepare temporary compressed files inside OUT_DIR to stream-write without bloating RAM
    tmp_dir = OUT_DIR / "_build_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    mm_gz_path = tmp_dir / "arena_cross_market_e0_e3_model_matrix.csv.gz"
    sa_gz_path = tmp_dir / "arena_cross_market_sample_audit.csv.gz"
    mask_gz_path = tmp_dir / "arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz"
    v6_join_gz_path = tmp_dir / "arena_cross_market_v6_scoped_candidate_joins.csv.gz"

    print("Step 3.2: Streaming model_matrix + v6 sample_id joins (preserving 30 allowlist features verbatim)...")
    v4_mm_cols: list[str] = []
    v4_feature_digest = hashlib.sha256()
    v5_feature_digest = hashlib.sha256()
    sid_digest = hashlib.sha256()

    mm_row_count = 0
    decision_dates = set()
    symbols = set()
    v4_label_status_counts = Counter()
    v5_label_status_counts = Counter()
    v6_matched_sids = set()
    v6_matched_from_rights_unknown = 0
    v6_matched_from_missing_open = 0
    target_null_rows = 0
    target_non_null_rows = 0
    feature_missing_cells = 0

    with zipfile.ZipFile(v4_zip) as zv4:
        with zv4.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as gz_in, \
             gzip.open(gz_in, "rt", encoding="utf-8-sig") as f_in, \
             gzip.open(mm_gz_path, "wt", encoding="utf-8", newline="") as f_out:
            reader = csv.DictReader(f_in)
            v4_mm_cols = list(reader.fieldnames or [])
            assert v4_mm_cols[9:] == FEATURE_ALLOWLIST_30
            assert len(v4_mm_cols) == 39
            writer = csv.DictWriter(f_out, fieldnames=v4_mm_cols, lineterminator="\n")
            writer.writeheader()

            for row in reader:
                mm_row_count += 1
                sid = row["sample_id"]
                decision_dates.add(row["decision_date"])
                symbols.add(row["symbol"])
                v4_ls = row["label_status"]
                v4_label_status_counts[v4_ls] += 1

                # Record exact feature vector hash before & after
                feat_vals = [row[c] for c in FEATURE_ALLOWLIST_30]
                for fv in feat_vals:
                    if fv == "" or fv is None:
                        feature_missing_cells += 1
                feat_line = (sid + "|" + "|".join(feat_vals) + "\n").encode("utf-8")
                v4_feature_digest.update(feat_line)
                sid_digest.update((sid + "\n").encode("utf-8"))

                cand = v6_map.get(sid)
                if cand is not None:
                    # Assert v4 had empty target & empty label_available_at prior to join
                    if row["forward_excess_return_total_return_bp"] != "" or row["label_available_at"] != "":
                        raise AssertionError(f"Unexpected pre-populated target on {sid}: {v4_ls}")
                    v6_matched_sids.add(sid)
                    if v4_ls == "excluded_rights_consideration_unknown_in_holding_window":
                        v6_matched_from_rights_unknown += 1
                    elif v4_ls == "missing_stock_open_endpoint":
                        v6_matched_from_missing_open += 1
                    else:
                        raise AssertionError(f"Unexpected v4 label_status for v6 join {sid}: {v4_ls}")

                    row["label_available_at"] = cand["candidate_label_available_at"]
                    row["label_status"] = cand["candidate_label_status"]
                    row["forward_excess_return_total_return_bp"] = cand["candidate_forward_excess_return_total_return_bp"]

                v5_label_status_counts[row["label_status"]] += 1
                if row["forward_excess_return_total_return_bp"] != "":
                    target_non_null_rows += 1
                else:
                    target_null_rows += 1

                out_feat_vals = [row[c] for c in FEATURE_ALLOWLIST_30]
                v5_feature_digest.update((sid + "|" + "|".join(out_feat_vals) + "\n").encode("utf-8"))
                writer.writerow(row)

    assert v4_feature_digest.hexdigest() == v5_feature_digest.hexdigest(), "Feature matrix mutated!"
    assert feature_missing_cells == 0, f"Unexpected missing features: {feature_missing_cells}"
    assert v6_matched_sids == set(v6_map.keys()), f"Unmatched v6 sids: {len(set(v6_map.keys()) - v6_matched_sids)}"
    assert mm_row_count == 453450 and len(decision_dates) == 3023

    print("Step 3.3: Streaming sample_audit + dedicated state_and_missingness_mask...")
    unresolved_category_counts = Counter()
    scoped_origin_counts = Counter()
    eligible_true_count = 0
    feature_candidate_true_count = 0
    scoped_label_present_true_count = 0
    unresolved_true_count = 0

    sa_extra_cols = [
        "e0_e3_feature_candidate_present",
        "exploratory_scoped_label_candidate_present",
        "unresolved_sample_present",
        "unresolved_category",
        "v6_sidecar_joined",
        "v6_sidecar_origin",
        "v6_terms_event_state",
        "v6_terms_package_sha256",
        "v6_candidate_stock_action_factor_product_decimal",
    ]
    mask_cols = [
        "sample_id",
        "symbol",
        "decision_date",
        "entry_date",
        "exit_date",
        "label_available_at",
        "e0_e3_feature_candidate_present",
        "e0_e3_feature_missing_count",
        "exploratory_scoped_label_candidate_present",
        "paired_e0_e3_feature_candidate",
        "scoped_label_origin",
        "unresolved_sample",
        "unresolved_category",
        "unresolved_blocker_detail",
        "target_missing",
        "paired_e0_e3_label_eligible",
        "historical_pit_qualified",
        "global_source_action_coverage_complete",
        "label_comparability_gate_passed",
    ]

    with zipfile.ZipFile(v4_zip) as zv4:
        with zv4.open("arena_cross_market_sample_audit.csv.gz") as gz_in, \
             gzip.open(gz_in, "rt", encoding="utf-8-sig") as f_in, \
             gzip.open(sa_gz_path, "wt", encoding="utf-8", newline="") as f_sa_out, \
             gzip.open(mask_gz_path, "wt", encoding="utf-8", newline="") as f_mask_out:
            reader = csv.DictReader(f_in)
            v4_sa_cols = list(reader.fieldnames or [])
            sa_writer = csv.DictWriter(f_sa_out, fieldnames=v4_sa_cols + sa_extra_cols, lineterminator="\n")
            mask_writer = csv.DictWriter(f_mask_out, fieldnames=mask_cols, lineterminator="\n")
            sa_writer.writeheader()
            mask_writer.writeheader()

            for row in reader:
                sid = row["sample_id"]
                assert row["e0_e3_features_complete"] == "True"
                assert row["paired_e0_e3_label_eligible"] == "False"
                feature_candidate_true_count += 1

                cand = v6_map.get(sid)
                v4_ls = row["label_status"]

                if cand is not None:
                    # Newly populated via v6 sidecar
                    origin = "v6_sidecar_inherited_v5" if sid in v5_sids else "v6_sidecar_net_new"
                    scoped_origin_counts[origin] += 1
                    scoped_label_present_true_count += 1
                    row["label_status"] = cand["candidate_label_status"]
                    row["label_available_at"] = cand["candidate_label_available_at"]
                    row["forward_excess_return_total_return_bp"] = cand["candidate_forward_excess_return_total_return_bp"]
                    row["mature_candidate_status"] = "True"
                    row["target_value_present"] = "True"
                    row["mature_candidate_target_present"] = "True"
                    row["paired_e0_e3_feature_candidate"] = "True"
                    row["paired_eligibility_reason"] = "eligible_for_e0_e3_paired_candidate"
                    row["exploratory_candidate_label_present"] = "true"
                    row["label_disposition"] = f"mature_candidate_{origin}:{cand['terms_event_state']}"
                    row["paired_e0_e3_label_eligible"] = "False"
                    row["label_eligibility_reason"] = "candidate_target_not_label_qualified_global_coverage_and_pit_false"

                    unres_flag = "False"
                    unres_cat = "resolved_scoped_candidate"
                    unres_detail = ""
                    target_miss = "False"
                    sa_ext = {
                        "e0_e3_feature_candidate_present": "True",
                        "exploratory_scoped_label_candidate_present": "True",
                        "unresolved_sample_present": "False",
                        "unresolved_category": unres_cat,
                        "v6_sidecar_joined": "True",
                        "v6_sidecar_origin": origin,
                        "v6_terms_event_state": cand["terms_event_state"],
                        "v6_terms_package_sha256": cand["terms_package_sha256"],
                        "v6_candidate_stock_action_factor_product_decimal": cand["candidate_stock_action_factor_product_decimal"],
                    }
                    lbl_avail_mask = cand["candidate_label_available_at"]
                elif v4_ls == "research_candidate_scoped_action_total_return_excess":
                    origin = "parent_e0_e3_v4"
                    scoped_origin_counts[origin] += 1
                    scoped_label_present_true_count += 1
                    row["paired_e0_e3_label_eligible"] = "False"
                    unres_flag = "False"
                    unres_cat = "resolved_scoped_candidate"
                    unres_detail = ""
                    target_miss = "False"
                    sa_ext = {
                        "e0_e3_feature_candidate_present": "True",
                        "exploratory_scoped_label_candidate_present": "True",
                        "unresolved_sample_present": "False",
                        "unresolved_category": unres_cat,
                        "v6_sidecar_joined": "False",
                        "v6_sidecar_origin": origin,
                        "v6_terms_event_state": "",
                        "v6_terms_package_sha256": "",
                        "v6_candidate_stock_action_factor_product_decimal": "",
                    }
                    lbl_avail_mask = row["label_available_at"]
                else:
                    # Unresolved sample (1,753 rights_unknown + 2,680 missing_open + 3,150 tail = 7,583)
                    unresolved_true_count += 1
                    target_miss = "True"
                    unres_flag = "True"
                    origin = "unresolved"
                    scoped_origin_counts[origin] += 1
                    row["paired_e0_e3_label_eligible"] = "False"
                    if v4_ls == "excluded_rights_consideration_unknown_in_holding_window":
                        unres_cat = "unresolved_rights_terms_or_endpoint_blocked"
                        blockers = sorted(set(v6_unresolved_by_sid.get(sid, [])))
                        assert blockers, f"Missing unresolved blocker for {sid}"
                        unres_detail = "|".join(blockers)
                    elif v4_ls == "missing_stock_open_endpoint":
                        unres_cat = recon_2683_map[sid]
                        unres_detail = unres_cat
                    elif v4_ls == "label_tail_not_mature":
                        unres_cat = "label_tail_not_mature"
                        unres_detail = "label_tail_not_mature"
                    else:
                        raise AssertionError(f"Unexpected unresolved label_status {v4_ls} on {sid}")
                    unresolved_category_counts[unres_cat] += 1
                    sa_ext = {
                        "e0_e3_feature_candidate_present": "True",
                        "exploratory_scoped_label_candidate_present": "False",
                        "unresolved_sample_present": "True",
                        "unresolved_category": unres_cat,
                        "v6_sidecar_joined": "False",
                        "v6_sidecar_origin": "not_resolved",
                        "v6_terms_event_state": "",
                        "v6_terms_package_sha256": "",
                        "v6_candidate_stock_action_factor_product_decimal": "",
                    }
                    lbl_avail_mask = ""

                if row["paired_e0_e3_label_eligible"] == "True":
                    eligible_true_count += 1

                row.update(sa_ext)
                sa_writer.writerow(row)
                mask_writer.writerow({
                    "sample_id": sid,
                    "symbol": row["symbol"],
                    "decision_date": row["decision_date"],
                    "entry_date": row["entry_date"],
                    "exit_date": row["exit_date"],
                    "label_available_at": lbl_avail_mask,
                    "e0_e3_feature_candidate_present": "True",
                    "e0_e3_feature_missing_count": "0",
                    "exploratory_scoped_label_candidate_present": sa_ext["exploratory_scoped_label_candidate_present"],
                    "paired_e0_e3_feature_candidate": sa_ext["exploratory_scoped_label_candidate_present"],
                    "scoped_label_origin": origin,
                    "unresolved_sample": unres_flag,
                    "unresolved_category": unres_cat,
                    "unresolved_blocker_detail": unres_detail,
                    "target_missing": target_miss,
                    "paired_e0_e3_label_eligible": "False",
                    "historical_pit_qualified": "False",
                    "global_source_action_coverage_complete": "False",
                    "label_comparability_gate_passed": "False",
                })

    assert feature_candidate_true_count == 453450
    assert scoped_label_present_true_count == 439927 + len(v6_map) == 445867
    assert unresolved_true_count == 453450 - 445867 == 7583
    assert eligible_true_count == 0
    assert target_non_null_rows == 445867 and target_null_rows == 7583

    # Write v6 scoped join table (5,940 rows) compressed cleanly
    with zipfile.ZipFile(v6_zip) as z6:
        v6_cand_bytes = z6.read("rights_label_candidates.csv")
    with gzip.open(v6_join_gz_path, "wb") as gz_out:
        gz_out.write(v6_cand_bytes)

    min_dd, max_dd = min(decision_dates), max(decision_dates)

    join_report = {
        "schema_version": "baldr.arena.e0_e3_sample_id_join_report.v5",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "join_key": "sample_id",
        "e0_e3_v4_total_rows": mm_row_count,
        "e0_e3_v4_unique_sample_ids": mm_row_count,
        "e0_e3_v4_sample_id_sha256": sid_digest.hexdigest(),
        "v4_to_v5_feature_matrix_allowlist_30_sha256_before": v4_feature_digest.hexdigest(),
        "v4_to_v5_feature_matrix_allowlist_30_sha256_after": v5_feature_digest.hexdigest(),
        "features_byte_identical_verified": True,
        "audit_columns_in_model_matrix": 0,
        "v6_sidecar_rows": len(v6_map),
        "v6_matched_rows": len(v6_matched_sids),
        "v6_unmatched_rows": len(v6_map) - len(v6_matched_sids),
        "v6_matched_breakdown": {
            "from_v4_excluded_rights_unknown": v6_matched_from_rights_unknown,
            "from_v4_missing_stock_open_endpoint_bucket9_tpex": v6_matched_from_missing_open,
            "from_v5_inherited": len(v5_sids),
            "from_v6_net_new": len(v6_map) - len(v5_sids),
        },
        "target_counts_before_v4": dict(v4_label_status_counts),
        "target_counts_after_v5": dict(v5_label_status_counts),
        "four_state_partition": {
            "feature_candidate_present_rows": feature_candidate_true_count,
            "scoped_label_candidate_present_rows": scoped_label_present_true_count,
            "unresolved_sample_rows": unresolved_true_count,
            "unresolved_sample_breakdown": dict(sorted(unresolved_category_counts.items())),
            "formal_label_eligible_rows": eligible_true_count,
        },
        "scoped_label_origin_counts": dict(scoped_origin_counts),
    }

    build_report = {
        "schema_version": "baldr.arena.cross_market_experiment_input.v5",
        "created_at_utc": join_report["generated_at_utc"],
        "lane": "R_exploratory_date_aligned_not_pit",
        "row_count": mm_row_count,
        "unique_decision_dates": len(decision_dates),
        "decision_date_range": {"min": min_dd, "max": max_dd},
        "unique_symbols": len(symbols),
        "feature_allowlist_count": len(FEATURE_ALLOWLIST_30),
        "all_model_feature_columns": FEATURE_ALLOWLIST_30,
        "contains_audit_only_fields": False,
        "feature_missing_cells": feature_missing_cells,
        "join_summary": join_report["four_state_partition"],
        "v6_sidecar_summary": v6_scope_summary,
        "qualification": {
            "2025_data_role": "development_only",
            "holdout": "unavailable",
            "historical_pit_qualified": False,
            "source_action_coverage_complete": False,
            "label_comparability_gate_passed": False,
            "paired_label_eligible_rows": 0,
            "daily_tradability_status_complete": False,
            "portfolio_path_qualified": False,
            "p1_portfolio_performance_eligible": False,
            "net_return_computable": False,
            "cloud_upload_performed": False,
            "training_performed": False,
            "formal_database_written": False,
        },
        "parent_v4_target_revaluation_preserved": v4_build_report.get("target_revaluation"),
    }

    quality_md = f"""# E0–E3 R-lane 本機探索輸入包 v5 品質報告

- 建立時間（UTC）：`{build_report['created_at_utc']}`
- 性質標記：**`exploratory / not PIT`（嚴禁視為已獲 PIT 核准之正式基準）**
- 列數／決策日／標的數：`{mm_row_count:,}` 列 / `{len(decision_dates):,}` 決策日 (`{min_dd}` 至 `{max_dd}`) / `{len(symbols):,}` 標的
- 模型特徵白名單：維持 `30` 個特徵不變，缺值儲存格 `0`，且 `v4 -> v5` 逐列雜湊完全一致 (`{v5_feature_digest.hexdigest()}`)，`model_matrix` 含 `0` 個 audit 欄位。

## 四種樣本狀態明確切分（互不重複、合計 453,450 列）

1. `feature_candidate` (`e0_e3_feature_candidate_present == True`)：**`{feature_candidate_true_count:,}`** 列
2. `scoped_label_candidate` (`exploratory_scoped_label_candidate_present == True`)：**`{scoped_label_present_true_count:,}`** 列
   - 承襲自 `E0-E3 v4`：`439,927` 列（含 `5314` 面額變更重估 7 列）
   - 依 `sample_id` 併入 `v6` scoped sidecar：**`5,940`** 列（`v5` 承襲 `1,988` + 本輪實證新增 `3,952`）
3. `unresolved_sample`（無有效目標、維持空值）：**`{unresolved_true_count:,}`** 列
   - 權益分派／發行人條款或端點阻塞 (`excluded_rights_consideration_unknown` 剩餘)：`{unresolved_category_counts['unresolved_rights_terms_or_endpoint_blocked']:,}` 列
   - 無捕獲行動視窗不可推定因子=1 (`blocked_zero_event_count_does_not_prove_factor_one`)：`{unresolved_category_counts['blocked_zero_event_count_does_not_prove_factor_one']:,}` 列
   - 其他不完整開盤 (`not_recomputed_incomplete_stock_open_endpoints`)：`{unresolved_category_counts['not_recomputed_incomplete_stock_open_endpoints']:,}` 列
   - 缺失開盤確認清單 (`blocked_stock_open_endpoint_missing`，64 唯一鍵)：`{unresolved_category_counts['blocked_stock_open_endpoint_missing']:,}` 列
   - 尾端持有期未成熟 (`label_tail_not_mature`)：`{unresolved_category_counts['label_tail_not_mature']:,}` 列
4. `label-eligible` (`paired_e0_e3_label_eligible == True`)：**`0` 列**

## 資格門檻與使用界線

- `historical_pit_qualified`: `False`
- `source_action_coverage_complete`: `False`
- `label_comparability_gate_passed`: `False`
- `2025_data_role`: `development_only`
- `holdout`: `unavailable`
"""

    readme_md = f"""# Arena Cross-Market E0-E3 Input Bundle v5 (Local R-Lane Exploratory / Not PIT)

- Schema: `baldr.arena.cross_market_experiment_input.v5`
- Created UTC: `{build_report['created_at_utc']}`
- Formal `label-eligible` rows: **0**
- Scoped label candidate rows: **{scoped_label_present_true_count:,}** / {mm_row_count:,} (`+{len(v6_map):,}` joined via `v6` over `v4`)
- 2025 role: `development_only`; `holdout`: `unavailable`
- See `quality_report.md`, `sample_id_join_report.json`, `build_report.json`, and `arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz`.
"""

    # Collect member map (files + in-memory bytes) to build manifest cleanly
    file_members = {
        "arena_cross_market_e0_e3_model_matrix.csv.gz": mm_gz_path,
        "arena_cross_market_sample_audit.csv.gz": sa_gz_path,
        "arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz": mask_gz_path,
        "arena_cross_market_v6_scoped_candidate_joins.csv.gz": v6_join_gz_path,
    }
    raw_members: dict[str, bytes] = {
        "yahoo_source_audit_by_decision_date.csv.gz": yahoo_bytes,
        "arena_cross_market_target_revaluation_overrides.csv.gz": overrides_bytes,
        "sample_id_join_report.json": json.dumps(join_report, ensure_ascii=False, indent=2).encode("utf-8"),
        "build_report.json": json.dumps(build_report, ensure_ascii=False, indent=2).encode("utf-8"),
        "quality_report.md": quality_md.encode("utf-8"),
        "README.md": readme_md.encode("utf-8"),
    }

    members_meta = {}
    for name, p in file_members.items():
        members_meta[name] = {"bytes": p.stat().st_size, "sha256": file_sha256(p)}
    for name, b in raw_members.items():
        members_meta[name] = {"bytes": len(b), "sha256": bytes_sha256(b)}

    manifest = {
        "schema_version": "baldr.arena.cross_market_experiment_input.v5",
        "created_at_utc": build_report["created_at_utc"],
        "status": "local_r_exploratory_candidate_bundle_not_pit_and_label_gates_false",
        "row_count": mm_row_count,
        "unique_decision_dates": len(decision_dates),
        "decision_date_range": build_report["decision_date_range"],
        "unique_symbols": len(symbols),
        "model_matrix": {
            "member": "arena_cross_market_e0_e3_model_matrix.csv.gz",
            "columns": v4_mm_cols,
            "feature_columns": FEATURE_ALLOWLIST_30,
            "contains_audit_only_fields": False,
            "feature_allowlist_sha256": v5_feature_digest.hexdigest(),
            "sample_id_sha256": sid_digest.hexdigest(),
        },
        "input_archives": input_meta,
        "qualification": build_report["qualification"],
        "four_state_counts": join_report["four_state_partition"],
        "members": dict(sorted(members_meta.items())),
    }
    raw_members["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    print("Step 3.4: Packaging Deliverable A ZIP:", OUT_ZIP)
    tmp_zip = OUT_ZIP.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for name in sorted(list(file_members.keys()) + list(raw_members.keys())):
            if name in file_members:
                zf.write(file_members[name], arcname=name)
            else:
                zf.writestr(name, raw_members[name])
    os.replace(tmp_zip, OUT_ZIP)

    # Clean up temporary files
    for p in file_members.values():
        p.unlink(missing_ok=True)
    tmp_dir.rmdir()

    out_sha = file_sha256(OUT_ZIP)
    print(f"Wrote {OUT_ZIP} ({OUT_ZIP.stat().st_size} bytes, sha256={out_sha})")
    print("4-state partition:", json.dumps(join_report["four_state_partition"], ensure_ascii=False))
    print("label_status counts after v5:", json.dumps(dict(v5_label_status_counts), ensure_ascii=False))


if __name__ == "__main__":
    main()
