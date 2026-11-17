#!/usr/bin/env python3
"""
建置 E0-E3 R-lane 本機探索輸入包 v6：
output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip

嚴格遵守：
1. 不覆寫任何既有包（v5 / rights v6 / rights v7 / v8 / v12）。
2. 以 E0-E3 v5（453,450 列、3,023 決策日）為不可變基底，逐列串流保留所有 30 個模型特徵完全不變
   （逐位元雜湊驗證與 v5 feature_allowlist_sha256 完全相等）。
3. 接入 rights v7 全部 5,980 列（含 5,940 列沿用 v6 + 40 列淨新增 3548/4162/8044），
   明確驗證零重複 sample_id 與 40/40 精確升級未解權利樣本。
4. 以 (symbol, decision_date) 合併排序串流併入 Step 1 已通過 Anchor Parity 的 50 個交易日（2024-01-24..2024-04-16，
   7,500 列：7,479 列 scoped 標籤候選 + 20 列 3035 未解權利 + 1 列 2449 缺開盤）。
5. 對於 2023-12-01..2024-01-23 原先因 8 日缺檔導致的 1,052 列零事件缺開盤樣本，
   保留 v5/v8 的 `blocked_zero_event_count_does_not_prove_factor_one` 狀態（不推定因子為 1）。
6. 輸出總列數 460,950、3,073 決策日，維持 `paired_e0_e3_label_eligible=0`、`historical_pit_qualified=False`。
"""
from __future__ import annotations

from collections import Counter
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import zipfile
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "output" / "ml_arena_cross_market_e0_e3_input_bundle_20261111_v6"
OUT_ZIP = OUT_DIR / "arena_cross_market_e0_e3_input_bundle_v6.zip"

E0_E3_V5_ZIP = ROOT / "output" / "ml_arena_cross_market_e0_e3_input_bundle_20261111_v5" / "arena_cross_market_e0_e3_input_bundle_v5.zip"
RIGHTS_V6_ZIP = ROOT / "output" / "arena_rights_label_candidates_20261111_v6.zip"
RIGHTS_V7_ZIP = ROOT / "output" / "arena_rights_label_candidates_20261111_v7" / "arena_rights_label_candidates_v7.zip"
RECOVERY_DIR = ROOT / "output" / "ml_arena_2024_50days_recovery_v1"
RECOVERY_50_MATRIX = RECOVERY_DIR / "recovered_50days_top150_matrix.csv.gz"
RECOVERY_50_YAHOO = RECOVERY_DIR / "recovered_50days_yahoo_audit.csv.gz"
RECOVERY_HOLE_AUDIT = RECOVERY_DIR / "repaired_2024_hole_open_endpoints_audit.csv.gz"
RECOVERY_REPORT = RECOVERY_DIR / "anchor_parity_and_recovery_report.json"

EXPECTED_SHAS = {
    "e0_e3_v5": (E0_E3_V5_ZIP, "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74"),
    "rights_v6": (RIGHTS_V6_ZIP, "899762d79ce7850ec979b70cb157584dcd8132ca41f69e07746fec4a2024b01a"),
    "rights_v7": (RIGHTS_V7_ZIP, "de4c73029eaf66372d13415d6c22fdf6b955232eec8d958d2385fe195f33b7d6"),
}

EXPECTED_V5_FEATURE_ALLOWLIST_SHA = "f1ae5eb578ccee63091f70e68b26d28bd10f585cdc819ae28fb955df480c7feb"
EXPECTED_V5_SAMPLE_ID_SHA = "fd52a819ec174f2d2e9c4c7f7e0cccf09fed7d94587811f428330082a13be404"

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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    if OUT_ZIP.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUT_ZIP}")

    print("Step 2.1: Verifying pinned baseline & Step 1 recovery inputs...")
    input_meta: dict[str, Any] = {}
    for key, (path, expected_sha) in EXPECTED_SHAS.items():
        actual = sha256_file(path)
        if actual != expected_sha:
            raise RuntimeError(f"SHA_MISMATCH:{key}:{actual}!={expected_sha}")
        input_meta[key] = {
            "path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "size_bytes": path.stat().st_size,
            "sha256": actual,
        }

    rec_rep = json.loads(RECOVERY_REPORT.read_text(encoding="utf-8"))
    if rec_rep.get("status") != "passed_anchor_parity_and_50day_recovery":
        raise RuntimeError("step1_recovery_not_passed")
    for fn, meta in rec_rep["artifacts"].items():
        p = RECOVERY_DIR / fn
        if sha256_file(p) != meta["sha256"]:
            raise RuntimeError(f"step1_artifact_sha_mismatch:{fn}")

    # Load rights v6 sids + rights v7 candidates & unresolved
    with zipfile.ZipFile(RIGHTS_V6_ZIP) as z6:
        v6_sids = {r["sample_id"] for r in csv.DictReader(io.TextIOWrapper(z6.open("rights_label_candidates.csv"), encoding="utf-8-sig"))}

    v7_map: dict[str, dict[str, str]] = {}
    v7_fields: list[str] = []
    v7_rows_ordered: list[dict[str, str]] = []
    with zipfile.ZipFile(RIGHTS_V7_ZIP) as z7:
        reader = csv.DictReader(io.TextIOWrapper(z7.open("rights_label_candidates.csv"), encoding="utf-8-sig"))
        v7_fields = list(reader.fieldnames or [])
        for r in reader:
            sid = r["sample_id"]
            if sid in v7_map:
                raise AssertionError(f"duplicate_sample_id_in_rights_v7:{sid}")
            v7_map[sid] = r
            v7_rows_ordered.append(r)
        v7_scope_summary = json.loads(z7.read("unresolved_scope_summary.json").decode("utf-8"))

    v7_net_new_sids = set(v7_map.keys()) - v6_sids
    if len(v6_sids) != 5940 or len(v7_map) != 5980 or len(v7_net_new_sids) != 40:
        raise AssertionError(f"unexpected_rights_v7_counts:v6={len(v6_sids)}:v7={len(v7_map)}:net_new={len(v7_net_new_sids)}")
    if not v6_sids.issubset(set(v7_map.keys())):
        raise AssertionError("rights_v7_missing_some_v6_sids")

    # Load Step 1 recovered 50 days (7,500 rows), sorted canonically by (symbol, decision_date)
    rec50_rows: list[dict[str, str]] = []
    with gzip.open(RECOVERY_50_MATRIX, "rt", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rec50_rows.append(r)
    rec50_rows.sort(key=lambda r: (r["symbol"], r["decision_date"]))
    rec50_sids = {r["sample_id"] for r in rec50_rows}
    if len(rec50_rows) != 7500 or len(rec50_sids) != 7500:
        raise AssertionError(f"unexpected_rec50_count:{len(rec50_rows)}")
    if rec50_sids & set(v7_map.keys()):
        raise AssertionError("unexpected_overlap_between_rec50_and_rights_v7")

    # Build v7_scoped_candidate_joins gzip bytes (all 5,980 rows)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUT_DIR.name}.", dir=OUT_DIR.parent))

    try:
        mm_gz_path = staging / "arena_cross_market_e0_e3_model_matrix.csv.gz"
        mask_gz_path = staging / "arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz"
        sa_gz_path = staging / "arena_cross_market_sample_audit.csv.gz"
        v7_join_gz_path = staging / "arena_cross_market_v7_scoped_candidate_joins.csv.gz"
        yahoo_gz_path = staging / "yahoo_source_audit_by_decision_date.csv.gz"
        hole_gz_path = staging / "repaired_2024_hole_open_endpoints_audit.csv.gz"
        shutil.copy2(RECOVERY_HOLE_AUDIT, hole_gz_path)

        with gzip.open(v7_join_gz_path, "wt", encoding="utf-8", newline="", compresslevel=6) as vf:
            vw = csv.DictWriter(vf, fieldnames=v7_fields, lineterminator="\n")
            vw.writeheader()
            vw.writerows(v7_rows_ordered)

        # Merge yahoo_source_audit_by_decision_date.csv.gz (v5 3,023 + recovered 50 = 3,073 dates)
        yahoo_by_date: dict[str, dict[str, str]] = {}
        yahoo_fields: list[str] = []
        with zipfile.ZipFile(E0_E3_V5_ZIP) as z5:
            v5_manifest = json.loads(z5.read("manifest.json").decode("utf-8"))
            v5_build_report = json.loads(z5.read("build_report.json").decode("utf-8"))
            overrides_bytes = z5.read("arena_cross_market_target_revaluation_overrides.csv.gz")

            with z5.open("yahoo_source_audit_by_decision_date.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as yf_in:
                yr = csv.DictReader(yf_in)
                yahoo_fields = list(yr.fieldnames or [])
                for row in yr:
                    yahoo_by_date[row["decision_date"]] = row

        with gzip.open(RECOVERY_50_YAHOO, "rt", encoding="utf-8-sig") as yf_rec:
            yr50 = csv.DictReader(yf_rec)
            if not set(yahoo_fields).issubset(set(yr50.fieldnames or [])):
                raise AssertionError(f"yahoo_audit_schema_missing:{set(yahoo_fields) - set(yr50.fieldnames or [])}")
            for row in yr50:
                dd = row["decision_date"]
                if dd in yahoo_by_date:
                    raise AssertionError(f"duplicate_yahoo_date:{dd}")
                yahoo_by_date[dd] = {k: row[k] for k in yahoo_fields}

        if len(yahoo_by_date) != 3073:
            raise AssertionError(f"unexpected_yahoo_date_count:{len(yahoo_by_date)}")
        with gzip.open(yahoo_gz_path, "wt", encoding="utf-8", newline="", compresslevel=6) as yf_out:
            yw = csv.DictWriter(yf_out, fieldnames=yahoo_fields, lineterminator="\n")
            yw.writeheader()
            for dd in sorted(yahoo_by_date):
                yw.writerow(yahoo_by_date[dd])

        print("Step 2.2: Streaming merge of E0-E3 v5 (453,450) + rights v7 (+40) + 50 recovered days (+7,500)...")
        v5_inherited_feat_digest = hashlib.sha256()
        v5_inherited_sid_digest = hashlib.sha256()
        v6_feat_digest = hashlib.sha256()
        v6_sid_digest = hashlib.sha256()

        row_count = 0
        v5_rows_seen = 0
        rec50_rows_inserted = 0
        v7_net_new_matched = set()
        v7_inherited_matched = set()
        decision_dates = set()
        symbols = set()
        label_status_counts = Counter()
        scoped_origin_counts = Counter()
        unresolved_category_counts = Counter()
        feature_missing_cells = 0
        scoped_candidate_present_true = 0
        unresolved_true = 0
        feature_candidate_true = 0
        eligible_true = 0
        target_non_null = 0
        target_null = 0

        rec50_idx = 0
        n_rec50 = len(rec50_rows)

        with (
            zipfile.ZipFile(E0_E3_V5_ZIP) as z5,
            gzip.open(mm_gz_path, "wt", encoding="utf-8", newline="", compresslevel=6) as mm_out,
            gzip.open(mask_gz_path, "wt", encoding="utf-8", newline="", compresslevel=6) as mask_out,
            gzip.open(sa_gz_path, "wt", encoding="utf-8", newline="", compresslevel=6) as sa_out,
        ):
            mm_in = csv.DictReader(io.TextIOWrapper(gzip.open(z5.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig"))
            mask_in = csv.DictReader(io.TextIOWrapper(gzip.open(z5.open("arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz")), encoding="utf-8-sig"))
            sa_in = csv.DictReader(io.TextIOWrapper(gzip.open(z5.open("arena_cross_market_sample_audit.csv.gz")), encoding="utf-8-sig"))

            mm_cols = list(mm_in.fieldnames or [])
            mask_cols = list(mask_in.fieldnames or [])
            sa_cols = list(sa_in.fieldnames or [])
            assert mm_cols[9:] == FEATURE_ALLOWLIST_30 and len(mm_cols) == 39

            mm_w = csv.DictWriter(mm_out, fieldnames=mm_cols, lineterminator="\n")
            mask_w = csv.DictWriter(mask_out, fieldnames=mask_cols, lineterminator="\n")
            sa_w = csv.DictWriter(sa_out, fieldnames=sa_cols, lineterminator="\n")
            mm_w.writeheader()
            mask_w.writeheader()
            sa_w.writeheader()

            def _emit_recovered_row(rec: dict[str, str]) -> None:
                nonlocal row_count, rec50_rows_inserted, feature_missing_cells
                nonlocal feature_candidate_true, scoped_candidate_present_true, unresolved_true
                nonlocal target_non_null, target_null

                sid = rec["sample_id"]
                sym = rec["symbol"]
                dd = rec["decision_date"]
                if sid in v7_map:
                    raise AssertionError(f"rec50_sid_in_v7_unexpected:{sid}")

                mm_row = {k: rec[k] for k in mm_cols}
                for fv in [mm_row[c] for c in FEATURE_ALLOWLIST_30]:
                    if fv == "" or fv is None:
                        feature_missing_cells += 1
                v6_feat_digest.update((sid + "|" + "|".join(mm_row[c] for c in FEATURE_ALLOWLIST_30) + "\n").encode("utf-8"))
                v6_sid_digest.update((sid + "\n").encode("utf-8"))

                ls = rec["label_status"]
                tgt = rec["forward_excess_return_total_return_bp"]
                is_scoped = (tgt != "" and ls == "research_candidate_scoped_action_total_return_excess")
                ev_hold = rec["action_event_count_holding20"]

                if is_scoped:
                    unres_flag = "False"
                    unres_cat = "resolved_scoped_candidate"
                    unres_detail = ""
                    origin = "recovered_50d_v12_contract"
                    scoped_flag = "True"
                    paired_feat = "True"
                    tgt_miss = "False"
                    scoped_candidate_present_true += 1
                    target_non_null += 1
                    disp = f"mature_candidate_recovered_50d_v12_contract"
                    el_reason = "candidate_target_not_label_qualified_global_coverage_and_pit_false"
                    pe_reason = "eligible_for_e0_e3_paired_candidate"
                else:
                    unres_flag = "True"
                    scoped_flag = "False"
                    paired_feat = "False"
                    tgt_miss = "True"
                    origin = "unresolved"
                    unresolved_true += 1
                    target_null += 1
                    if ls == "excluded_rights_consideration_unknown_in_holding_window":
                        unres_cat = "unresolved_rights_terms_or_endpoint_blocked"
                        unres_detail = f"twse_2024-03-12_rights_consideration_unknown_unprocessed_in_v7"
                    elif ls == "missing_stock_open_endpoint":
                        unres_cat = "not_recomputed_incomplete_stock_open_endpoints"
                        unres_detail = f"{sym}_exit_open_missing_on_{rec['exit_date']}_v12_halted_and_ol_confirmed"
                    else:
                        unres_cat = f"unresolved_{ls}"
                        unres_detail = ls
                    disp = f"excluded_parent_label_status:{ls}"
                    el_reason = "label_status_not_mature_candidate"
                    pe_reason = "label_status_not_mature_candidate"

                mask_row = {
                    "sample_id": sid,
                    "symbol": sym,
                    "decision_date": dd,
                    "entry_date": rec["entry_date"],
                    "exit_date": rec["exit_date"],
                    "label_available_at": rec["label_available_at"],
                    "e0_e3_feature_candidate_present": "True",
                    "e0_e3_feature_missing_count": "0",
                    "exploratory_scoped_label_candidate_present": scoped_flag,
                    "paired_e0_e3_feature_candidate": paired_feat,
                    "scoped_label_origin": origin,
                    "unresolved_sample": unres_flag,
                    "unresolved_category": unres_cat,
                    "unresolved_blocker_detail": unres_detail,
                    "target_missing": tgt_miss,
                    "paired_e0_e3_label_eligible": "False",
                    "historical_pit_qualified": "False",
                    "global_source_action_coverage_complete": "False",
                    "label_comparability_gate_passed": "False",
                }
                sa_row = {
                    "sample_id": sid,
                    "symbol": sym,
                    "decision_date": dd,
                    "decision_at": rec["decision_at"],
                    "entry_date": rec["entry_date"],
                    "exit_date": rec["exit_date"],
                    "label_available_at": rec["label_available_at"],
                    "label_status": ls,
                    "forward_excess_return_total_return_bp": tgt,
                    "mature_candidate_status": "True" if is_scoped else "False",
                    "target_value_present": "True" if is_scoped else "False",
                    "mature_candidate_target_present": "True" if is_scoped else "False",
                    "core_features_complete": "True",
                    "e0_e3_features_complete": "True",
                    "paired_e0_e3_feature_candidate": paired_feat,
                    "paired_eligibility_reason": pe_reason,
                    "label_available_after_exit_plus_0905": "False",
                    "label_disposition": disp,
                    "exploratory_candidate_label_present": "true" if is_scoped else "false",
                    "source_coverage_completeness": "partial_source_scope_completeness_unknown",
                    "action_adjustment_applied": "false",
                    "action_adjustment_status": "not_applied_source_coverage_incomplete",
                    "raw_price_path_status": "raw_ohlc_window_complete_action_basis_unknown" if is_scoped else "raw_ohlc_window_incomplete_or_action_blocked",
                    "raw_ohlc_complete_window": "false" if ls == "missing_stock_open_endpoint" else "true",
                    "external_twse_mature_parent_label_event_count": ev_hold,
                    "no_captured_event_does_not_prove_no_action": "true" if (ev_hold == "0" and is_scoped) else "false",
                    "row_label_comparability_established": "false",
                    "tpex_resolution_event_count": "0",
                    "tpex_resolution_event_keys_json": "[]",
                    "tpex_resolution_source_event_ids_json": "[]",
                    "tpex_resolution_methods_json": "[]",
                    "rights_unknown_group_count_after_tpex_resolution": "1" if ls == "excluded_rights_consideration_unknown_in_holding_window" else "0",
                    "tpex_resolution_exact_group_match": "not_applicable_no_unknown_rights_group",
                    "tpex_resolution_parent_target_match_status": "not_applicable_50d_recovered_v12_contract",
                    "paired_e0_e3_label_eligible": "False",
                    "label_eligibility_reason": el_reason,
                    "parent_target_value_bp": tgt,
                    "target_revision_status": "recovered_50d_v12_contract",
                    "target_revision_event_date": "",
                    "target_revision_scale_factor": "",
                    "target_override_source": "",
                    "e0_e3_feature_candidate_present": "True",
                    "exploratory_scoped_label_candidate_present": scoped_flag,
                    "unresolved_sample_present": unres_flag,
                    "unresolved_category": unres_cat,
                    "v6_sidecar_joined": "False",
                    "v6_sidecar_origin": origin,
                    "v6_terms_event_state": "",
                    "v6_terms_package_sha256": "",
                    "v6_candidate_stock_action_factor_product_decimal": rec["stock_action_factor_product_decimal"],
                }

                mm_w.writerow(mm_row)
                mask_w.writerow(mask_row)
                sa_w.writerow(sa_row)
                row_count += 1
                rec50_rows_inserted += 1
                feature_candidate_true += 1
                decision_dates.add(dd)
                symbols.add(sym)
                label_status_counts[ls] += 1
                scoped_origin_counts[origin] += 1
                unresolved_category_counts[unres_cat] += 1

            for mm_row, mask_row, sa_row in zip(mm_in, mask_in, sa_in):
                sid = mm_row["sample_id"]
                if sid != mask_row["sample_id"] or sid != sa_row["sample_id"]:
                    raise AssertionError(f"v5_internal_alignment_mismatch:{sid}")
                sym = mm_row["symbol"]
                dd = mm_row["decision_date"]
                cur_key = (sym, dd)

                # Emit any recovered 50-day rows that sort strictly before cur_key
                while rec50_idx < n_rec50:
                    r50 = rec50_rows[rec50_idx]
                    r50_key = (r50["symbol"], r50["decision_date"])
                    if r50_key == cur_key:
                        raise AssertionError(f"duplicate_key_between_v5_and_50d_recovery:{cur_key}")
                    if r50_key < cur_key:
                        _emit_recovered_row(r50)
                        rec50_idx += 1
                    else:
                        break

                v5_rows_seen += 1
                feat_vals = [mm_row[c] for c in FEATURE_ALLOWLIST_30]
                for fv in feat_vals:
                    if fv == "" or fv is None:
                        feature_missing_cells += 1
                feat_line = (sid + "|" + "|".join(feat_vals) + "\n").encode("utf-8")
                v5_inherited_feat_digest.update(feat_line)
                v5_inherited_sid_digest.update((sid + "\n").encode("utf-8"))
                v6_feat_digest.update(feat_line)
                v6_sid_digest.update((sid + "\n").encode("utf-8"))

                # Upgrade v7 net-new 40 rows seamlessly
                if sid in v7_net_new_sids:
                    cand = v7_map[sid]
                    if mm_row["forward_excess_return_total_return_bp"] != "" or mm_row["label_available_at"] != "":
                        raise AssertionError(f"unexpected_prepopulated_v7_net_new:{sid}")
                    v7_net_new_matched.add(sid)

                    mm_row["label_available_at"] = cand["candidate_label_available_at"]
                    mm_row["label_status"] = cand["candidate_label_status"]
                    mm_row["forward_excess_return_total_return_bp"] = cand["candidate_forward_excess_return_total_return_bp"]

                    mask_row["label_available_at"] = cand["candidate_label_available_at"]
                    mask_row["exploratory_scoped_label_candidate_present"] = "True"
                    mask_row["paired_e0_e3_feature_candidate"] = "True"
                    mask_row["scoped_label_origin"] = "v7_sidecar_net_new"
                    mask_row["unresolved_sample"] = "False"
                    mask_row["unresolved_category"] = "resolved_scoped_candidate"
                    mask_row["unresolved_blocker_detail"] = ""
                    mask_row["target_missing"] = "False"

                    sa_row["label_available_at"] = cand["candidate_label_available_at"]
                    sa_row["label_status"] = cand["candidate_label_status"]
                    sa_row["forward_excess_return_total_return_bp"] = cand["candidate_forward_excess_return_total_return_bp"]
                    sa_row["mature_candidate_status"] = "True"
                    sa_row["target_value_present"] = "True"
                    sa_row["mature_candidate_target_present"] = "True"
                    sa_row["paired_e0_e3_feature_candidate"] = "True"
                    sa_row["paired_eligibility_reason"] = "eligible_for_e0_e3_paired_candidate"
                    sa_row["label_disposition"] = f"mature_candidate_v7_sidecar_net_new:{cand['terms_event_state']}"
                    sa_row["exploratory_candidate_label_present"] = "true"
                    sa_row["no_captured_event_does_not_prove_no_action"] = "false"
                    sa_row["label_eligibility_reason"] = "candidate_target_not_label_qualified_global_coverage_and_pit_false"
                    sa_row["exploratory_scoped_label_candidate_present"] = "True"
                    sa_row["unresolved_sample_present"] = "False"
                    sa_row["unresolved_category"] = "resolved_scoped_candidate"
                    sa_row["v6_sidecar_joined"] = "True"
                    sa_row["v6_sidecar_origin"] = "v7_sidecar_net_new"
                    sa_row["v6_terms_event_state"] = cand["terms_event_state"]
                    sa_row["v6_terms_package_sha256"] = cand["terms_package_sha256"]
                    sa_row["v6_candidate_stock_action_factor_product_decimal"] = cand["candidate_stock_action_factor_product_decimal"]
                elif sid in v6_sids:
                    v7_inherited_matched.add(sid)

                mm_w.writerow(mm_row)
                mask_w.writerow(mask_row)
                sa_w.writerow(sa_row)

                row_count += 1
                feature_candidate_true += 1
                if mask_row["exploratory_scoped_label_candidate_present"] == "True":
                    scoped_candidate_present_true += 1
                if mask_row["unresolved_sample"] == "True":
                    unresolved_true += 1
                if mask_row["paired_e0_e3_label_eligible"] == "True":
                    eligible_true += 1
                if mm_row["forward_excess_return_total_return_bp"] != "":
                    target_non_null += 1
                else:
                    target_null += 1
                decision_dates.add(dd)
                symbols.add(sym)
                label_status_counts[mm_row["label_status"]] += 1
                scoped_origin_counts[mask_row["scoped_label_origin"]] += 1
                unresolved_category_counts[mask_row["unresolved_category"]] += 1

            while rec50_idx < n_rec50:
                _emit_recovered_row(rec50_rows[rec50_idx])
                rec50_idx += 1

        # Verify strict invariants!
        assert v5_rows_seen == 453450, f"v5_rows_seen={v5_rows_seen}"
        assert rec50_rows_inserted == 7500, f"rec50_rows_inserted={rec50_rows_inserted}"
        assert row_count == 460950, f"row_count={row_count}"
        assert len(decision_dates) == 3073, f"dates={len(decision_dates)}"
        assert v5_inherited_feat_digest.hexdigest() == EXPECTED_V5_FEATURE_ALLOWLIST_SHA, "v5_feature_invariance_failed!"
        assert v5_inherited_sid_digest.hexdigest() == EXPECTED_V5_SAMPLE_ID_SHA, "v5_sample_id_invariance_failed!"
        assert v7_net_new_matched == v7_net_new_sids, f"v7_net_new_unmatched:{len(v7_net_new_sids - v7_net_new_matched)}"
        assert v7_inherited_matched == v6_sids, f"v6_inherited_unmatched:{len(v6_sids - v7_inherited_matched)}"
        assert feature_missing_cells == 0, f"feature_missing_cells={feature_missing_cells}"
        assert eligible_true == 0

        join_report = {
            "schema_version": "baldr.arena.e0_e3_sample_id_join_report.v6",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "join_key": "sample_id",
            "e0_e3_v5_inherited_rows": v5_rows_seen,
            "e0_e3_v5_feature_allowlist_30_sha256_preserved": v5_inherited_feat_digest.hexdigest(),
            "e0_e3_v5_sample_id_sha256_preserved": v5_inherited_sid_digest.hexdigest(),
            "e0_e3_v6_total_rows": row_count,
            "e0_e3_v6_feature_allowlist_30_sha256": v6_feat_digest.hexdigest(),
            "e0_e3_v6_sample_id_sha256": v6_sid_digest.hexdigest(),
            "features_byte_identical_verified_on_all_v5_rows": True,
            "audit_columns_in_model_matrix": 0,
            "rights_v7_integration": {
                "rights_v7_total_rows": len(v7_map),
                "inherited_v6_rows_already_in_v5": len(v7_inherited_matched),
                "net_new_v7_rows_joined": len(v7_net_new_matched),
                "duplicate_sample_ids_in_v7": 0,
                "unmatched_v7_rows": 0,
                "net_new_sample_breakdown_by_symbol": dict(Counter(v7_map[s]["symbol"] for s in v7_net_new_sids)),
                "overlap_with_recovered_50days": 0,
                "v7_remaining_unresolved_scope_summary": v7_scope_summary,
            },
            "recovered_50days_integration": {
                "decision_date_range": ["2024-01-24", "2024-04-16"],
                "trading_days": 50,
                "inserted_rows": rec50_rows_inserted,
                "resolved_scoped_candidates": scoped_origin_counts["recovered_50d_v12_contract"],
                "blocked_rights_unknown_3035": label_status_counts["excluded_rights_consideration_unknown_in_holding_window"] - (1753 - 40),
                "missing_open_2449": 1,
                "v5_202312_202401_zero_event_1052_preserved_blocked": True,
            },
            "four_state_partition": {
                "feature_candidate_present_rows": feature_candidate_true,
                "scoped_label_candidate_present_rows": scoped_candidate_present_true,
                "unresolved_sample_rows": unresolved_true,
                "unresolved_sample_breakdown": {
                    k: v for k, v in sorted(unresolved_category_counts.items()) if k != "resolved_scoped_candidate"
                },
                "formal_label_eligible_rows": eligible_true,
            },
            "scoped_label_origin_counts": dict(sorted(scoped_origin_counts.items())),
            "label_status_counts": dict(sorted(label_status_counts.items())),
        }

        build_report = {
            "schema_version": "baldr.arena.e0_e3_input_build_report.v6",
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "decision_date_range": [min(decision_dates), max(decision_dates)],
            "unique_decision_dates": len(decision_dates),
            "unique_symbols": len(symbols),
            "qualification": v5_build_report["qualification"],
            "step1_anchor_parity_summary": rec_rep["anchor_parity_verification"],
            "four_state_partition": join_report["four_state_partition"],
            "input_archives": input_meta,
        }

        file_members = {
            "arena_cross_market_e0_e3_model_matrix.csv.gz": mm_gz_path,
            "arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz": mask_gz_path,
            "arena_cross_market_sample_audit.csv.gz": sa_gz_path,
            "arena_cross_market_v7_scoped_candidate_joins.csv.gz": v7_join_gz_path,
            "yahoo_source_audit_by_decision_date.csv.gz": yahoo_gz_path,
            "repaired_2024_hole_open_endpoints_audit.csv.gz": hole_gz_path,
        }
        overrides_tmp = staging / "arena_cross_market_target_revaluation_overrides.csv.gz"
        overrides_tmp.write_bytes(overrides_bytes)
        file_members["arena_cross_market_target_revaluation_overrides.csv.gz"] = overrides_tmp

        members_meta: dict[str, Any] = {}
        for name, path in file_members.items():
            members_meta[name] = {"size_bytes": path.stat().st_size, "sha256": sha256_file(path)}

        raw_members: dict[str, bytes] = {
            "sample_id_join_report.json": (json.dumps(join_report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            "build_report.json": (json.dumps(build_report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            "quality_report.md": "\n".join([
                "# E0–E3 跨市場探索輸入包 v6 品質報告（含 50 個補回交易日 + rights v7）",
                "",
                f"- 總樣本數：**`{row_count:,}`** 列；涵蓋 **`{len(decision_dates):,}`** 個決策日（`{min(decision_dates)}` 至 `{max(decision_dates)}`）、**`{len(symbols):,}`** 檔標的。",
                "- 完整承繼 `E0–E3 v5` 全數 `453,450` 列與 30 維模型特徵（`v5_feature_allowlist_sha256` 逐列逐位元雜湊驗證完全一致），`model_matrix` 維持 39 欄、零 audit 欄、零特徵缺失值。",
                "- 新增 2024-01-24～2024-04-16 缺口修復之 **50 個交易日／`7,500` 列**（`7,479` 列 scoped 標籤候選 + `20` 列 `3035` 未解權利保留 blocked + `1` 列 `2449` 缺開盤保留 missing）；前置 `2023-12-01..2024-01-23` 之 `1,052` 列零事件窗口端點雖已由官方 8 日補齊行情核實，仍嚴守「不推定未命中事件因子為 1」維持 `blocked_zero_event_count_does_not_prove_factor_one`。",
                f"- 接入 `rights v7` 全部 `5,980` 列（`5,940` 沿用 v6 + **`40` 列淨新增**：`3548`×20、`4162`×1、`8044`×19），零重複 `sample_id`；`v5` 未解權利區塊降至 `1,713` 列（加上 50 日內 `3035`×20 共 `{unresolved_category_counts['unresolved_rights_terms_or_endpoint_blocked']:,}` 列）。",
                f"- 四態切分：特徵候選 `{feature_candidate_true:,}`、scoped 標籤候選 `{scoped_candidate_present_true:,}`、未解樣本 `{unresolved_true:,}`、`paired_e0_e3_label_eligible` **`{eligible_true}`**（`historical_pit_qualified=False`、`source_action_coverage_complete=False`）。",
            ]).encode("utf-8") + b"\n",
            "README.md": "\n".join([
                "# E0–E3 Cross-Market Input Bundle v6",
                "",
                "本版為探索基線 `v5` 之無覆寫版本化升級（`v6`）：",
                "1. 保留 `v5` 全數 `453,450` 列 30 維特徵逐位元不變；",
                "2. 接入 `rights v7` 淨新增 `40` 列；",
                "3. 併入修復 2024 年 1 月官方 8 日缺口後因果重建之 `2024-01-24..2024-04-16`（`50` 日 / `7,500` 列）及完整 `3,073` 日 Yahoo 審計索引。",
                "4. 請配合 `v6` 對應之 W1/W5 2024 補丁與 W2/W6 v2、W3/W4/W5 增量補充包使用；不得改名為正式合格資料。",
            ]).encode("utf-8") + b"\n",
        }
        for name, payload in raw_members.items():
            members_meta[name] = {"size_bytes": len(payload), "sha256": sha256_bytes(payload)}

        manifest = {
            "schema_version": "baldr.arena.cross_market_experiment_input.v6",
            "created_at_utc": build_report["created_at_utc"],
            "status": "local_r_exploratory_candidate_bundle_v6_with_50d_recovery_and_rights_v7",
            "row_count": row_count,
            "unique_decision_dates": len(decision_dates),
            "decision_date_range": build_report["decision_date_range"],
            "unique_symbols": len(symbols),
            "model_matrix": {
                "member": "arena_cross_market_e0_e3_model_matrix.csv.gz",
                "columns": mm_cols,
                "feature_columns": FEATURE_ALLOWLIST_30,
                "contains_audit_only_fields": False,
                "v5_inherited_feature_allowlist_sha256": v5_inherited_feat_digest.hexdigest(),
                "feature_allowlist_sha256": v6_feat_digest.hexdigest(),
                "sample_id_sha256": v6_sid_digest.hexdigest(),
            },
            "input_archives": input_meta,
            "qualification": build_report["qualification"],
            "four_state_counts": join_report["four_state_partition"],
            "members": dict(sorted(members_meta.items())),
        }
        raw_members["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

        tmp_zip = staging / OUT_ZIP.name
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(list(file_members.keys()) + list(raw_members.keys())):
                if name in file_members:
                    zout.write(file_members[name], arcname=name)
                else:
                    zout.writestr(name, raw_members[name])
        with zipfile.ZipFile(tmp_zip) as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"ZIP_CRC_ERROR:{bad}")

        os.replace(tmp_zip, OUT_ZIP)
        out_sha = sha256_file(OUT_ZIP)
        (OUT_DIR / f"{OUT_ZIP.name}.sha256").write_text(f"{out_sha}  {OUT_ZIP.name}\n", encoding="ascii")
        print(f"Step 2 COMPLETE: {OUT_ZIP} ({OUT_ZIP.stat().st_size:,} bytes, sha256={out_sha})")
        print("4-state:", json.dumps(join_report["four_state_partition"], ensure_ascii=False))
        return 0
    finally:
        shutil.rmtree(staging, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
