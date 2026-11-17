#!/usr/bin/env python3
"""
建置 E0-E3 R-lane 本機探索輸入包 v7（全面修正 2024 年 1 月缺口及其前後 20/60 日窗口）：
output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip

嚴格遵守：
1. 不覆寫任何既有包（v5 / v6 / W1-W6 v1-v2 / rights v6-v7）。
2. 以 E0-E3 v6（460,950 列、3,073 決策日）為基底：
   - 保留 2024-01-02..2024-04-30 以外全部 449,550 列（2,997 日）之 30 維模型特徵逐位元完全不變。
   - 全面以修復官方 8 日行情後之因果重建矩陣（rebuilt_76days_top150_matrix.csv.gz）替換 2024-01-02..2024-04-30（76 日 / 11,400 列）：
     * 2024-01-02..2024-01-23（16 日 / 2,400 列）：修復全市場廣度及重新執行全市場因果 Top-150 選股（如 2024-01-11 之 2330 以 157.3 億元重返第 1 名，淘汰 1,866 列僅上櫃遞補列），resolved scoped 候選由 2,248 升至 2,383（+135）。
     * 2024-01-24..2024-04-16（50 日 / 7,500 列）：與 v6 已補回之 50 日一致（0 誤差）。
     * 2024-04-17..2024-04-30（10 日 / 1,500 列）：名單與目標值不變，全數 1,500 列修復 market_breadth_60ma_bp（納回 60MA 窗口內之上櫃 2024-01-24）。
   - 針對 2023-12-01..2023-12-29（21 日）原先因退出開盤價落於 2024-01 缺口而被阻塞的 905 列 zero-event 樣本，依 v12 契約重算為 research_candidate_scoped_action_total_return_excess；真正停牌無開盤之 6472-2023-12-15 維持未解，其餘 956 列非 2024 缺口之 blocked_zero_event 完全保留未解。
3. 驗證所有 3,073 個決策日之 market_breadth_60ma_bp 與 W1/W5 v2 + W1/W5 2024 Patch v1 完全一致（0 誤差）。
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
E0_E3_V6_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip"
RIGHTS_V7_ZIP = ROOT / "output/arena_rights_label_candidates_20261111_v7/arena_rights_label_candidates_v7.zip"
W1_V2_ZIP = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip"
W1_PATCH_ZIP = ROOT / "output/ml_arena_w1_w5_regime_2024_patch_20261111_v1/arena_w1_w5_regime_2024_patch_v1.zip"

RECOVERY_V2_DIR = ROOT / "output/ml_arena_2024_full_affected_recovery_v2"
REBUILT_76_GZ = RECOVERY_V2_DIR / "rebuilt_76days_top150_matrix.csv.gz"
RECOMP_DEC23_GZ = RECOVERY_V2_DIR / "recomputed_202312_endpoint_rows.csv.gz"
DAILY_DIFF_GZ = RECOVERY_V2_DIR / "daily_roster_and_feature_diff_202312_202405.csv.gz"
RECOVERY_V2_REPORT = RECOVERY_V2_DIR / "full_affected_recovery_report_v2.json"

OUT_DIR = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7"
OUT_ZIP = OUT_DIR / "arena_cross_market_e0_e3_input_bundle_v7.zip"

EXPECTED_SHAS = {
    "e0_e3_v6": (E0_E3_V6_ZIP, "68c55bdb52e25292dd653f2d78d02daf0a3352a57c7f57de20f5ac9d94d8b562"),
    "rights_v7": (RIGHTS_V7_ZIP, "de4c73029eaf66372d13415d6c22fdf6b955232eec8d958d2385fe195f33b7d6"),
    "w1_w5_v2": (W1_V2_ZIP, "fb63a9c1e12d96833bc5be7213be1569114fd4514da5aa1932d4e006de35d4b3"),
    "w1_w5_patch_v1": (W1_PATCH_ZIP, "689dada494c3d2324625744f834c07ef665ac4c330c18d7d44bf2e3610641172"),
}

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

REBUILD_START = "2024-01-02"
REBUILD_END = "2024-04-30"
DEC23_START = "2023-12-01"
DEC23_END = "2023-12-29"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _origin_for_rebuilt_date(dd: str) -> tuple[str, str, str]:
    if dd <= "2024-01-23":
        return (
            "rebuilt_2024_16d_pre_gap_v12_contract",
            "mature_candidate_rebuilt_2024_16d_v12_contract",
            "rebuilt_2024_16d_v12_contract",
        )
    if dd <= "2024-04-16":
        return (
            "recovered_50d_v12_contract",
            "mature_candidate_recovered_50d_v12_contract",
            "recovered_50d_v12_contract",
        )
    return (
        "rebuilt_2024_10d_post_gap_breadth_v12_contract",
        "mature_candidate_rebuilt_2024_10d_breadth_v12_contract",
        "rebuilt_2024_10d_breadth_v12_contract",
    )


def main() -> int:
    if OUT_ZIP.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUT_ZIP}")

    print("Step B.1: Verifying pinned v6/v7/W1 inputs & Step A recovery v2 artifacts...")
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

    rec_rep = json.loads(RECOVERY_V2_REPORT.read_text(encoding="utf-8"))
    if rec_rep.get("status") != "passed_full_affected_2024_recovery_v2":
        raise RuntimeError("recovery_v2_report_not_passed")
    for fn, meta in rec_rep["artifacts"].items():
        p = RECOVERY_V2_DIR / fn
        if sha256_file(p) != meta["sha256"]:
            raise RuntimeError(f"recovery_v2_artifact_sha_mismatch:{fn}")

    # Load repaired W1/W5 market_breadth_60ma_bp across ALL 3,073 dates!
    w1_breadth_by_date: dict[str, str] = {}
    with zipfile.ZipFile(W1_V2_ZIP) as zw1:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(zw1.open("market_regime_by_decision_date.csv.gz")), encoding="utf-8-sig")):
            w1_breadth_by_date[row["decision_date"].strip()] = row["market_breadth_60ma_bp"].strip()
    with zipfile.ZipFile(W1_PATCH_ZIP) as zwp:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(zwp.open("w1_w5_market_regime_2024_patch_rows.csv.gz")), encoding="utf-8-sig")):
            w1_breadth_by_date[row["decision_date"].strip()] = row["market_breadth_60ma_bp"].strip()
    assert len(w1_breadth_by_date) == 3073

    # Load rights v7 sample set (must still join all 5,980 cleanly outside 2024-01-02..2024-04-30)
    with zipfile.ZipFile(RIGHTS_V7_ZIP) as z7:
        v7_sids = {r["sample_id"] for r in csv.DictReader(io.TextIOWrapper(z7.open("rights_label_candidates.csv"), encoding="utf-8-sig"))}
        v7_scope_summary = json.loads(z7.read("unresolved_scope_summary.json").decode("utf-8"))
    assert len(v7_sids) == 5980

    # Load rebuilt 76 days (2024-01-02..2024-04-30, 11,400 rows), sorted canonically by (symbol, decision_date)
    rebuilt_76: list[dict[str, str]] = []
    with gzip.open(REBUILT_76_GZ, "rt", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rebuilt_76.append(r)
    rebuilt_76.sort(key=lambda r: (r["symbol"], r["decision_date"]))
    rebuilt_76_by_sid = {r["sample_id"]: r for r in rebuilt_76}
    assert len(rebuilt_76) == 11400 and len(rebuilt_76_by_sid) == 11400
    assert not (set(rebuilt_76_by_sid.keys()) & v7_sids), "unexpected_rights_v7_overlap_in_rebuilt76"

    # Load recomputed Dec 2023 rows
    recomp_dec23_by_sid: dict[str, dict[str, str]] = {}
    with gzip.open(RECOMP_DEC23_GZ, "rt", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            recomp_dec23_by_sid[r["sample_id"]] = r

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUT_DIR.name}.", dir=OUT_DIR.parent))

    try:
        mm_gz_path = staging / "arena_cross_market_e0_e3_model_matrix.csv.gz"
        mask_gz_path = staging / "arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz"
        sa_gz_path = staging / "arena_cross_market_sample_audit.csv.gz"
        changelog_gz_path = staging / "v6_to_v7_replaced_and_removed_samples.csv.gz"
        daily_diff_gz_path = staging / "daily_roster_and_feature_diff_v6_to_v7.csv.gz"
        shutil.copy2(DAILY_DIFF_GZ, daily_diff_gz_path)

        with zipfile.ZipFile(E0_E3_V6_ZIP) as z6:
            v6_manifest = json.loads(z6.read("manifest.json").decode("utf-8"))
            v6_build_report = json.loads(z6.read("build_report.json").decode("utf-8"))
            v6_join_report = json.loads(z6.read("sample_id_join_report.json").decode("utf-8"))
            passthrough_files = {
                "arena_cross_market_v7_scoped_candidate_joins.csv.gz": z6.read("arena_cross_market_v7_scoped_candidate_joins.csv.gz"),
                "arena_cross_market_target_revaluation_overrides.csv.gz": z6.read("arena_cross_market_target_revaluation_overrides.csv.gz"),
                "yahoo_source_audit_by_decision_date.csv.gz": z6.read("yahoo_source_audit_by_decision_date.csv.gz"),
                "repaired_2024_hole_open_endpoints_audit.csv.gz": z6.read("repaired_2024_hole_open_endpoints_audit.csv.gz"),
            }

        print("Step B.2: Streaming E0-E3 v6 -> E0-E3 v7 (replacing 76d rebuild & upgrading 905 Dec-2023 blocked rows)...")
        v6_unaff_feat_digest = hashlib.sha256()
        v7_unaff_feat_digest = hashlib.sha256()
        v6_unaff_sid_digest = hashlib.sha256()
        v7_unaff_sid_digest = hashlib.sha256()
        v7_all_feat_digest = hashlib.sha256()
        v7_all_sid_digest = hashlib.sha256()

        row_count = 0
        unaffected_rows_seen = 0
        v6_76d_skipped = 0
        v7_76d_inserted = 0
        dec23_upgraded = 0
        dec23_already_resolved = 0
        dec23_unchanged_halted = 0
        rights_v7_matched = set()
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
        v7_breadth_by_date: dict[str, set[str]] = {}
        seen_sids_v7: set[str] = set()
        v6_skipped_meta: dict[str, tuple[str, str, str, str]] = {}

        rec_idx = 0
        n_rec = len(rebuilt_76)

        with (
            zipfile.ZipFile(E0_E3_V6_ZIP) as z6,
            gzip.open(mm_gz_path, "wt", encoding="utf-8", newline="", compresslevel=6) as mm_out,
            gzip.open(mask_gz_path, "wt", encoding="utf-8", newline="", compresslevel=6) as mask_out,
            gzip.open(sa_gz_path, "wt", encoding="utf-8", newline="", compresslevel=6) as sa_out,
        ):
            mm_in = csv.DictReader(io.TextIOWrapper(gzip.open(z6.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig"))
            mask_in = csv.DictReader(io.TextIOWrapper(gzip.open(z6.open("arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz")), encoding="utf-8-sig"))
            sa_in = csv.DictReader(io.TextIOWrapper(gzip.open(z6.open("arena_cross_market_sample_audit.csv.gz")), encoding="utf-8-sig"))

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

            def _record_written(mm_row: dict[str, str], mask_row: dict[str, str], sa_row: dict[str, str], is_unaffected: bool) -> None:
                nonlocal row_count, feature_missing_cells, feature_candidate_true
                nonlocal scoped_candidate_present_true, unresolved_true, eligible_true
                sid = mm_row["sample_id"]
                assert sid not in seen_sids_v7, f"duplicate_sid_in_v7:{sid}"
                seen_sids_v7.add(sid)
                sym = mm_row["symbol"]
                dd = mm_row["decision_date"]
                feat_vals = [mm_row[c] for c in FEATURE_ALLOWLIST_30]
                for fv in feat_vals:
                    if fv == "" or fv is None:
                        feature_missing_cells += 1
                feat_line = (sid + "|" + "|".join(feat_vals) + "\n").encode("utf-8")
                v7_all_feat_digest.update(feat_line)
                v7_all_sid_digest.update((sid + "\n").encode("utf-8"))
                if is_unaffected:
                    v7_unaff_feat_digest.update(feat_line)
                    v7_unaff_sid_digest.update((sid + "\n").encode("utf-8"))
                v7_breadth_by_date.setdefault(dd, set()).add(mm_row["market_breadth_60ma_bp"])
                if sid in v7_sids:
                    rights_v7_matched.add(sid)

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
                decision_dates.add(dd)
                symbols.add(sym)
                label_status_counts[mm_row["label_status"]] += 1
                scoped_origin_counts[mask_row["scoped_label_origin"]] += 1
                unresolved_category_counts[mask_row["unresolved_category"]] += 1

            def _emit_rebuilt_row(rec: dict[str, str]) -> None:
                nonlocal v7_76d_inserted
                sid = rec["sample_id"]
                sym = rec["symbol"]
                dd = rec["decision_date"]
                mm_row = {k: rec[k] for k in mm_cols}
                ls = rec["label_status"]
                tgt = rec["forward_excess_return_total_return_bp"]
                is_scoped = (tgt != "" and ls == "research_candidate_scoped_action_total_return_excess")
                ev_hold = rec["action_event_count_holding20"]
                origin_scoped, disp_scoped, rev_scoped = _origin_for_rebuilt_date(dd)

                if is_scoped:
                    unres_flag = "False"
                    unres_cat = "resolved_scoped_candidate"
                    unres_detail = ""
                    origin = origin_scoped
                    scoped_flag = "True"
                    paired_feat = "True"
                    tgt_miss = "False"
                    disp = disp_scoped
                    el_reason = "candidate_target_not_label_qualified_global_coverage_and_pit_false"
                    pe_reason = "eligible_for_e0_e3_paired_candidate"
                    rev_st = rev_scoped
                else:
                    unres_flag = "True"
                    scoped_flag = "False"
                    paired_feat = "False"
                    tgt_miss = "True"
                    origin = "unresolved"
                    if ls == "excluded_rights_consideration_unknown_in_holding_window":
                        unres_cat = "unresolved_rights_terms_or_endpoint_blocked"
                        unres_detail = f"{sym}_rights_consideration_unknown_unprocessed_in_v7"
                    elif ls == "missing_stock_open_endpoint":
                        unres_cat = "not_recomputed_incomplete_stock_open_endpoints"
                        unres_detail = f"{sym}_open_endpoint_missing_in_{rec['entry_date']}_{rec['exit_date']}_v12"
                    else:
                        unres_cat = f"unresolved_{ls}"
                        unres_detail = ls
                    disp = f"excluded_parent_label_status:{ls}"
                    el_reason = "label_status_not_mature_candidate"
                    pe_reason = "label_status_not_mature_candidate"
                    rev_st = rev_scoped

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
                    "tpex_resolution_parent_target_match_status": f"not_applicable_{rev_st}",
                    "paired_e0_e3_label_eligible": "False",
                    "label_eligibility_reason": el_reason,
                    "parent_target_value_bp": tgt,
                    "target_revision_status": rev_st,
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
                _record_written(mm_row, mask_row, sa_row, is_unaffected=False)
                v7_76d_inserted += 1

            for mm_row, mask_row, sa_row in zip(mm_in, mask_in, sa_in):
                sid = mm_row["sample_id"]
                if sid != mask_row["sample_id"] or sid != sa_row["sample_id"]:
                    raise AssertionError(f"v6_internal_alignment_mismatch:{sid}")
                sym = mm_row["symbol"]
                dd = mm_row["decision_date"]
                cur_key = (sym, dd)

                # Emit rebuilt rows that sort strictly before cur_key
                while rec_idx < n_rec:
                    r76 = rebuilt_76[rec_idx]
                    r76_key = (r76["symbol"], r76["decision_date"])
                    if r76_key < cur_key:
                        _emit_rebuilt_row(r76)
                        rec_idx += 1
                    else:
                        break

                if REBUILD_START <= dd <= REBUILD_END:
                    v6_76d_skipped += 1
                    v6_skipped_meta[sid] = (
                        dd,
                        sym,
                        mm_row["market_breadth_60ma_bp"],
                        sa_row["unresolved_category"],
                    )
                    # If same key is next in rebuilt_76, emit now in canonical position
                    if rec_idx < n_rec and (rebuilt_76[rec_idx]["symbol"], rebuilt_76[rec_idx]["decision_date"]) == cur_key:
                        _emit_rebuilt_row(rebuilt_76[rec_idx])
                        rec_idx += 1
                    continue

                # Unaffected 449,550 rows: hash v6 features & sample_ids for exact bit-identity check
                unaffected_rows_seen += 1
                v6_unaff_feat_digest.update((sid + "|" + "|".join(mm_row[c] for c in FEATURE_ALLOWLIST_30) + "\n").encode("utf-8"))
                v6_unaff_sid_digest.update((sid + "\n").encode("utf-8"))

                # Upgrade ONLY Dec 2023 rows that were blocked_zero_event_count_does_not_prove_factor_one due to 2024-01 hole!
                if DEC23_START <= dd <= DEC23_END:
                    if sa_row["unresolved_category"] == "blocked_zero_event_count_does_not_prove_factor_one":
                        rec = recomp_dec23_by_sid[sid]
                        assert rec["label_status"] == "research_candidate_scoped_action_total_return_excess"
                        assert rec["forward_excess_return_total_return_bp"] != ""
                        tgt = rec["forward_excess_return_total_return_bp"]
                        ev_hold = rec["action_event_count_holding20"]

                        mm_row["entry_date"] = rec["entry_date"]
                        mm_row["exit_date"] = rec["exit_date"]
                        mm_row["label_available_at"] = rec["label_available_at"]
                        mm_row["label_status"] = rec["label_status"]
                        mm_row["forward_excess_return_total_return_bp"] = tgt

                        mask_row["entry_date"] = rec["entry_date"]
                        mask_row["exit_date"] = rec["exit_date"]
                        mask_row["label_available_at"] = rec["label_available_at"]
                        mask_row["exploratory_scoped_label_candidate_present"] = "True"
                        mask_row["paired_e0_e3_feature_candidate"] = "True"
                        mask_row["scoped_label_origin"] = "recomputed_202312_hole_endpoint_v12_contract"
                        mask_row["unresolved_sample"] = "False"
                        mask_row["unresolved_category"] = "resolved_scoped_candidate"
                        mask_row["unresolved_blocker_detail"] = ""
                        mask_row["target_missing"] = "False"

                        sa_row["entry_date"] = rec["entry_date"]
                        sa_row["exit_date"] = rec["exit_date"]
                        sa_row["label_available_at"] = rec["label_available_at"]
                        sa_row["label_status"] = rec["label_status"]
                        sa_row["forward_excess_return_total_return_bp"] = tgt
                        sa_row["mature_candidate_status"] = "True"
                        sa_row["target_value_present"] = "True"
                        sa_row["mature_candidate_target_present"] = "True"
                        sa_row["paired_e0_e3_feature_candidate"] = "True"
                        sa_row["paired_eligibility_reason"] = "eligible_for_e0_e3_paired_candidate"
                        sa_row["label_disposition"] = "mature_candidate_recomputed_202312_hole_endpoint_v12"
                        sa_row["exploratory_candidate_label_present"] = "true"
                        sa_row["raw_price_path_status"] = "raw_ohlc_window_complete_action_basis_unknown"
                        sa_row["raw_ohlc_complete_window"] = "true"
                        sa_row["external_twse_mature_parent_label_event_count"] = ev_hold
                        sa_row["no_captured_event_does_not_prove_no_action"] = "true" if ev_hold == "0" else "false"
                        sa_row["label_eligibility_reason"] = "candidate_target_not_label_qualified_global_coverage_and_pit_false"
                        sa_row["parent_target_value_bp"] = tgt
                        sa_row["target_revision_status"] = "recomputed_202312_hole_endpoint_v12"
                        sa_row["exploratory_scoped_label_candidate_present"] = "True"
                        sa_row["unresolved_sample_present"] = "False"
                        sa_row["unresolved_category"] = "resolved_scoped_candidate"
                        sa_row["v6_sidecar_origin"] = "recomputed_202312_hole_endpoint_v12_contract"
                        sa_row["v6_candidate_stock_action_factor_product_decimal"] = rec["stock_action_factor_product_decimal"]

                        dec23_upgraded += 1
                    elif mm_row["forward_excess_return_total_return_bp"] != "":
                        dec23_already_resolved += 1
                    else:
                        dec23_unchanged_halted += 1

                _record_written(mm_row, mask_row, sa_row, is_unaffected=True)

            while rec_idx < n_rec:
                _emit_rebuilt_row(rebuilt_76[rec_idx])
                rec_idx += 1

        # Build sample changelog CSV (v6 -> v7)
        removed_sids = sorted(set(v6_skipped_meta.keys()) - set(rebuilt_76_by_sid.keys()))
        added_sids = sorted(set(rebuilt_76_by_sid.keys()) - set(v6_skipped_meta.keys()))
        retained_76_sids = sorted(set(v6_skipped_meta.keys()) & set(rebuilt_76_by_sid.keys()))
        assert len(removed_sids) == 1866 and len(added_sids) == 1866 and len(retained_76_sids) == 9534

        with gzip.open(changelog_gz_path, "wt", encoding="utf-8", newline="", compresslevel=6) as clf:
            cw = csv.DictWriter(
                clf,
                fieldnames=(
                    "sample_id", "decision_date", "symbol", "change_type",
                    "old_v6_breadth_bp", "new_v7_breadth_bp",
                    "old_v6_status_or_cat", "new_v7_status_or_cat",
                ),
                lineterminator="\n",
            )
            cw.writeheader()
            for sid in removed_sids:
                dd, sym, old_b, old_cat = v6_skipped_meta[sid]
                cw.writerow({
                    "sample_id": sid, "decision_date": dd, "symbol": sym,
                    "change_type": "removed_from_v6_tpex_only_roster",
                    "old_v6_breadth_bp": old_b, "new_v7_breadth_bp": w1_breadth_by_date[dd],
                    "old_v6_status_or_cat": old_cat, "new_v7_status_or_cat": "not_in_v7_top150",
                })
            for sid in added_sids:
                r = rebuilt_76_by_sid[sid]
                cw.writerow({
                    "sample_id": sid, "decision_date": r["decision_date"], "symbol": r["symbol"],
                    "change_type": "added_in_v7_full_universe_roster",
                    "old_v6_breadth_bp": "", "new_v7_breadth_bp": r["market_breadth_60ma_bp"],
                    "old_v6_status_or_cat": "not_in_v6_top150", "new_v7_status_or_cat": r["label_status"],
                })
            for sid in retained_76_sids:
                dd, sym, old_b, old_cat = v6_skipped_meta[sid]
                r = rebuilt_76_by_sid[sid]
                if dd <= "2024-01-23" or dd >= "2024-04-17":
                    cw.writerow({
                        "sample_id": sid, "decision_date": dd, "symbol": sym,
                        "change_type": "retained_breadth_rebuilt",
                        "old_v6_breadth_bp": old_b, "new_v7_breadth_bp": r["market_breadth_60ma_bp"],
                        "old_v6_status_or_cat": old_cat, "new_v7_status_or_cat": r["label_status"],
                    })
            for sid, rec in sorted(recomp_dec23_by_sid.items()):
                if rec["label_status"] == "research_candidate_scoped_action_total_return_excess":
                    cw.writerow({
                        "sample_id": sid, "decision_date": rec["decision_date"], "symbol": rec["symbol"],
                        "change_type": "dec2023_endpoint_label_upgraded",
                        "old_v6_breadth_bp": rec["market_breadth_60ma_bp"],
                        "new_v7_breadth_bp": rec["market_breadth_60ma_bp"],
                        "old_v6_status_or_cat": "blocked_zero_event_count_does_not_prove_factor_one",
                        "new_v7_status_or_cat": rec["label_status"],
                    })

        # Strict assertions
        assert unaffected_rows_seen == 449550, f"unaff={unaffected_rows_seen}"
        assert v6_76d_skipped == 11400 and v7_76d_inserted == 11400
        assert row_count == 460950
        assert len(decision_dates) == 3073
        assert dec23_upgraded == 905 and dec23_already_resolved == 2244 and dec23_unchanged_halted == 1
        assert v7_unaff_feat_digest.hexdigest() == v6_unaff_feat_digest.hexdigest(), "unaffected_features_changed!"
        assert v7_unaff_sid_digest.hexdigest() == v6_unaff_sid_digest.hexdigest(), "unaffected_sids_changed!"
        assert feature_missing_cells == 0 and eligible_true == 0
        assert rights_v7_matched == v7_sids, f"rights_v7_unmatched:{len(v7_sids - rights_v7_matched)}"

        # Assert 0 diff breadth against W1/W5 v2 + W1/W5 Patch v1 on ALL 3,073 dates!
        breadth_mismatches = []
        for dd in sorted(decision_dates):
            vals = v7_breadth_by_date[dd]
            assert len(vals) == 1, f"multiple_breadth_on_{dd}:{vals}"
            b_val = next(iter(vals))
            if b_val != w1_breadth_by_date[dd]:
                breadth_mismatches.append((dd, b_val, w1_breadth_by_date[dd]))
        assert not breadth_mismatches, f"breadth_mismatch_vs_w1w5:{breadth_mismatches[:5]}"

        join_report = {
            "schema_version": "baldr.arena.e0_e3_sample_id_join_report.v7",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "join_key": "sample_id",
            "unaffected_2997d_rows_preserved": unaffected_rows_seen,
            "unaffected_2997d_feature_allowlist_30_sha256_preserved": v6_unaff_feat_digest.hexdigest(),
            "unaffected_2997d_sample_id_sha256_preserved": v6_unaff_sid_digest.hexdigest(),
            "e0_e3_v7_total_rows": row_count,
            "e0_e3_v7_feature_allowlist_30_sha256": v7_all_feat_digest.hexdigest(),
            "e0_e3_v7_sample_id_sha256": v7_all_sid_digest.hexdigest(),
            "breadth_60ma_parity_vs_w1_w5_patched_dates": len(decision_dates),
            "breadth_60ma_parity_vs_w1_w5_mismatches": 0,
            "audit_columns_in_model_matrix": 0,
            "rebuilt_76days_summary": {
                "date_range": [REBUILD_START, REBUILD_END],
                "total_rows": v7_76d_inserted,
                "pre_gap_16d_added_symbols": len(added_sids),
                "pre_gap_16d_removed_tpex_only_symbols": len(removed_sids),
                "pre_gap_16d_retained_with_breadth_fix": 534,
                "zero_gap_50d_verified_identical_to_v6": 7500,
                "post_gap_10d_retained_with_breadth_fix": 1500,
                "dec_2023_endpoint_labels_upgraded_from_blocked": dec23_upgraded,
                "dec_2023_unchanged_resolved": dec23_already_resolved,
                "dec_2023_unchanged_genuinely_halted_6472": dec23_unchanged_halted,
            },
            "rights_v7_integration": {
                **v6_join_report["rights_v7_integration"],
                "v7_all_5980_still_matched_in_e0_e3_v7": len(rights_v7_matched),
                "unresolved_4147_tpex_dropped_from_top150": 4,
                "unresolved_6139_twse_entered_top150": 15,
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
            "schema_version": "baldr.arena.e0_e3_input_build_report.v7",
            "created_at_utc": join_report["generated_at_utc"],
            "decision_date_range": [min(decision_dates), max(decision_dates)],
            "unique_decision_dates": len(decision_dates),
            "unique_symbols": len(symbols),
            "qualification": v6_build_report["qualification"],
            "stepA_full_recovery_v2_checks": rec_rep["clean_boundary_checks"],
            "forensic_20240111_2330": rec_rep["forensic_20240111_2330"],
            "four_state_partition": join_report["four_state_partition"],
            "input_archives": input_meta,
        }

        file_members = {
            "arena_cross_market_e0_e3_model_matrix.csv.gz": mm_gz_path,
            "arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz": mask_gz_path,
            "arena_cross_market_sample_audit.csv.gz": sa_gz_path,
            "v6_to_v7_replaced_and_removed_samples.csv.gz": changelog_gz_path,
            "daily_roster_and_feature_diff_v6_to_v7.csv.gz": daily_diff_gz_path,
        }
        for name, payload in passthrough_files.items():
            p = staging / name
            p.write_bytes(payload)
            file_members[name] = p

        members_meta: dict[str, Any] = {}
        for name, path in file_members.items():
            members_meta[name] = {"size_bytes": path.stat().st_size, "sha256": sha256_file(path)}

        raw_members: dict[str, bytes] = {
            "sample_id_join_report.json": (json.dumps(join_report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            "build_report.json": (json.dumps(build_report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            "quality_report.md": "\n".join([
                "# E0–E3 跨市場探索輸入包 v7 品質報告（全面修復 2024 缺口前後窗口與名單）",
                "",
                f"- 總樣本數：**`{row_count:,}`** 列；涵蓋 **`{len(decision_dates):,}`** 個決策日（`{min(decision_dates)}` 至 `{max(decision_dates)}`）、**`{len(symbols):,}`** 檔標的。",
                f"- **無干擾日期保護**：`2024-01-02..2024-04-30` 以外全部 `{unaffected_rows_seen:,}` 列（2,997 日）30 維特徵與 `v6` 逐位元一致（SHA-256=`{v6_unaff_feat_digest.hexdigest()}`）。",
                "- **全面重算 76 日 (`2024-01-02..2024-04-30`，11,400 列)**：",
                "  - `2024-01-02..2024-01-23`（16 日 / 2,400 列）：納回 TWSE 2024-01-02..10 與完整 60MA/20d 窗口後重算市場廣度與 Top-150 名單（新增 1,866 列權值/上市標的、移除 1,866 列僅上櫃遞補標的、更新 534 列保留標的廣度特徵；`2330` 於 `2024-01-11` 以 20 日均成交額 `15,732,064,184` TWD 重返第 1 名），scoped 標籤候選由 `2,248` 升至 **`2,383`**（+135）。",
                "  - `2024-01-24..2024-04-16`（50 日 / 7,500 列）：與 `v6` 一致（`7,479` scoped + `20` `3035` + `1` `2449` 缺開盤）。",
                "  - `2024-04-17..2024-04-30`（10 日 / 1,500 列）：名單與標籤維持不變，全面修復全 1,500 列 `market_breadth_60ma_bp`。",
                f"- **2023 年 12 月端點標籤升級**：`2023-12-01..2023-12-29` 共 **`{dec23_upgraded}`** 列原落於 `blocked_zero_event_count_does_not_prove_factor_one` 樣本依 v12 契約升級為 scoped 標籤候選；真正停牌 `6472-2023-12-15` 保留 `not_recomputed_incomplete_stock_open_endpoints`，非 2024 缺口之 `956` 列 `blocked_zero_event_count_does_not_prove_factor_one` 完全保留未解。",
                f"- **W1/W5 廣度一致驗證**：全 **`{len(decision_dates):,}`** 個決策日 `market_breadth_60ma_bp` 與 `W1/W5 v2 + 2024 Patch v1` **0 誤差**。",
                f"- **四態切分**：特徵候選 `{feature_candidate_true:,}`、scoped 標籤候選 **`{scoped_candidate_present_true:,}`**、未解樣本 **`{unresolved_true:,}`**、`paired_e0_e3_label_eligible` **`{eligible_true}`**（`historical_pit_qualified=False`）。",
            ]).encode("utf-8") + b"\n",
            "README.md": "\n".join([
                "# E0–E3 Cross-Market Input Bundle v7",
                "",
                "本版（`v7`）全面修復 `v6` 於 `2024-01-02..2024-04-30`（特別是前置 16 日僅上櫃名單與後置 10 日缺失上櫃之 60MA 廣度）及 `2023-12` 905 列端點阻塞，完整保留 `v5`/`v6` 作為歷史版本。",
                "Colab 組應載入本版 `v7`（`arena_cross_market_e0_e3_input_bundle_v7.zip`）搭配 `W1/W5 v2 + W1/W5 Patch v1`、`W3 v1 + W3 Inc v2`、`W4 v1 + W4 Inc v2`、`W5 v1 + W5 Inc v2` 及 `W2/W6 Wiring v3`。",
            ]).encode("utf-8") + b"\n",
        }
        for name, payload in raw_members.items():
            members_meta[name] = {"size_bytes": len(payload), "sha256": sha256_bytes(payload)}

        manifest = {
            "schema_version": "baldr.arena.cross_market_experiment_input.v7",
            "created_at_utc": build_report["created_at_utc"],
            "status": "local_r_exploratory_candidate_bundle_v7_full_2024_hole_and_boundary_fixed",
            "row_count": row_count,
            "unique_decision_dates": len(decision_dates),
            "decision_date_range": build_report["decision_date_range"],
            "unique_symbols": len(symbols),
            "model_matrix": {
                "member": "arena_cross_market_e0_e3_model_matrix.csv.gz",
                "columns": mm_cols,
                "feature_columns": FEATURE_ALLOWLIST_30,
                "contains_audit_only_fields": False,
                "unaffected_2997d_feature_allowlist_sha256": v6_unaff_feat_digest.hexdigest(),
                "feature_allowlist_sha256": v7_all_feat_digest.hexdigest(),
                "sample_id_sha256": v7_all_sid_digest.hexdigest(),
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
        print(f"Step B COMPLETE: {OUT_ZIP} ({OUT_ZIP.stat().st_size:,} bytes, sha256={out_sha})")
        print("4-state:", json.dumps(join_report["four_state_partition"], ensure_ascii=False))
        print("Label statuses:", json.dumps(join_report["label_status_counts"], ensure_ascii=False))
        return 0
    finally:
        shutil.rmtree(staging, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
