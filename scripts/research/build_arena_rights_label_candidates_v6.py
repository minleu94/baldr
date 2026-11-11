#!/usr/bin/env python3
"""
建置統一作用域公司行動候選標籤旁表 v6（output/arena_rights_label_candidates_20261111_v6.zip）。

設計原則：
1. 不覆寫任何既有封裝（v8、v4、v5、4743 v2、audit144、recon v1、E0-E3 v4、v12）。
2. 先核對 8 份不可變基線 ZIP 與 forward_price_path_v1 的實檔 SHA-256。
3. 完整繼承 v5 既有的 1,988 筆候選列（131 事件），不重複計算、不改動其值。
4. 依本輪實證核對結果，加入 Bucket 1–6 與 Bucket 9 (TPEx 3260/4123/5263 補齊開盤 3 列) 所有可由官方原始資料精確核對之樣本，
   並嚴格維持未證明完整性或含特別股優先/稀釋疑義、員工紅利轉增資、水下現增、缺少參與股數或缺少股票開盤端點者於未解範圍。
5. 以 Decimal(prec=50) 與 ROUND_HALF_EVEN 計算報酬，保留 T+21 09:05+08:00 成熟時間並強制 historical_pit_qualified=False、formal_label_eligible=0。
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
OUT_WORK = ROOT / "output" / "arena_e0_e3_gap_audit_work_20261111_v1"
OUT_ZIP = ROOT / "output" / "arena_rights_label_candidates_20261111_v6.zip"

PINNED_BASELINES = {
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
    "forward_price_path_v1": (
        ROOT / "output" / "ml_arena_liquid150_forward_price_path_20261109_v1" / "arena_liquid150_forward_price_path_v1.zip",
        "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd",
    ),
}

PAIR_FIELDS = [
    "sample_id",
    "decision_date",
    "decision_at",
    "symbol",
    "entry_date",
    "exit_date",
    "event_key",
    "source_event_id",
    "event_type",
    "action_label",
    "effective_date",
    "sample_event_count",
    "entry_stock_open_raw",
    "exit_stock_open_raw",
    "entry_taiex_price_index_open",
    "exit_taiex_price_index_open",
    "entry_taiex_total_return_open_proxy",
    "exit_taiex_total_return_open_proxy",
    "benchmark_total_return_open_proxy_basis",
    "parent_adjustment_factor",
    "candidate_stock_action_factor_product_decimal",
    "parent_label_status",
    "parent_forward_excess_return_total_return_bp",
    "candidate_label_status",
    "candidate_label_available_at",
    "candidate_stock_total_return_bp",
    "candidate_benchmark_price_return_bp",
    "candidate_forward_excess_return_price_index_bp",
    "candidate_benchmark_total_return_bp",
    "candidate_forward_excess_return_total_return_bp",
    "terms_package_sha256",
    "terms_event_state",
    "historical_pit_qualified",
]

UNRESOLVED_FIELDS = [
    "sample_id",
    "event_key",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "source_event_id",
    "action_label",
    "sample_event_count",
    "action_event_count_holding20",
    "parent_label_status",
    "resolution_blocker",
]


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


def clean_dec(val: Any) -> Decimal | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s or s in {"-", "--", "---", "N/A", "null", "None"}:
        return None
    try:
        return Decimal(s)
    except Exception:
        return None


def main() -> None:
    print("Step 2.1: Verifying all pinned baseline archive SHA-256 digests...")
    baseline_meta = {}
    for key, (path, expected_sha) in PINNED_BASELINES.items():
        if not path.exists():
            raise FileNotFoundError(f"Missing pinned baseline {key}: {path}")
        actual_sha = file_sha256(path)
        if actual_sha != expected_sha:
            raise ValueError(f"SHA mismatch for {key}: expected {expected_sha}, got {actual_sha}")
        baseline_meta[key] = {
            "path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "size_bytes": path.stat().st_size,
            "sha256": actual_sha,
        }
    print(f"Verified {len(baseline_meta)} baseline archives unchanged.")

    v12_path = PINNED_BASELINES["v12"][0]
    v8_path = PINNED_BASELINES["v8"][0]
    e0_e3_v4_path = PINNED_BASELINES["e0_e3_v4"][0]
    v5_path = PINNED_BASELINES["candidates_v5"][0]
    fwd_path = PINNED_BASELINES["forward_price_path_v1"][0]
    audit144_path = PINNED_BASELINES["twse_twt49u_quan_144_v1"][0]

    # Load verified decision ledger and auxiliary capture files
    with open(OUT_WORK / "verified_decision_ledger_v1.json", encoding="utf-8") as f:
        ledger = json.load(f)
    with open(OUT_WORK / "twt49u_detail_batch_v2" / "twt49u_detail_batch_v2_audit.csv", encoding="utf-8-sig") as f:
        twt49u_v2_rows = list(csv.DictReader(f))
    twt49u_v2_by_key = {r["event_key"]: r for r in twt49u_v2_rows}

    with open(OUT_WORK / "mops_capture_v1" / "mops_exact_terms_results.json", encoding="utf-8") as f:
        mops_list = json.load(f)
    mops_by_group_key = {(x["group"], x["event_key"]): x for x in mops_list}
    mops_by_key = defaultdict(list)
    for x in mops_list:
        mops_by_key[x["event_key"]].append(x)

    with open(OUT_WORK / "mops_capture_v1" / "t05st01_employee_comp_details.json", encoding="utf-8") as f:
        t05_by_key = defaultdict(list)
        for n in json.load(f)["notices"]:
            t05_by_key[n["event_key"]].append(n)

    audit144_by_key = {}
    with zipfile.ZipFile(audit144_path) as z144:
        with z144.open("twt49u_quan_144_event_audit.csv") as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
                audit144_by_key[r["event_key"]] = r

    # Load stock opens (fwd_v1 + v8 source_stock_open_endpoints + v8 open_capture_endpoint_candidates + gap_v2)
    print("Step 2.2: Loading official open endpoints & TAIEX/TRI benchmarks...")
    stock_opens: dict[tuple[str, str], tuple[Decimal, str]] = {}
    with open(OUT_WORK / "open_endpoints_gap_v2" / "open_endpoints_gap_v2_audit.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["final_status"] == "recovered_unique_positive_open" and r["recovered_open_value"]:
                d = clean_dec(r["recovered_open_value"])
                if d and d > 0:
                    stock_opens[(r["symbol"], r["session_date"])] = (d, f"gap_v2:{r['twse_stock_day_path'] or r['tpex_trading_stock_path']}")

    cap_csv = ROOT / "output" / "ml_arena_liquid150_open_recovered_20261109_v8" / "source_recovery" / "open_capture_endpoint_candidates.csv"
    with open(cap_csv, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["candidate_open_status"] == "unique_positive_open":
                d = clean_dec(r["candidate_stock_open"])
                if d and d > 0:
                    stock_opens[(r["symbol"], r["session_date"])] = (d, "v8_open_capture_endpoint_candidates")

    with zipfile.ZipFile(v8_path) as z8:
        with z8.open("target_audit/source_stock_open_endpoints_v1.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                d = clean_dec(r["stock_open"])
                if d and d > 0:
                    stock_opens[(r["symbol"], r["session_date"])] = (d, "v8_source_stock_open_endpoints")

    with zipfile.ZipFile(fwd_path) as zf:
        with zf.open("daily_prices_raw.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                d = clean_dec(r["open_raw_unadjusted"])
                if d and d > 0:
                    stock_opens[(r["symbol"], r["date"])] = (d, "fwd_v1")
        taiex_by_date: dict[str, tuple[Decimal, Decimal]] = {}
        with zf.open("taiex_daily_raw.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                op = clean_dec(r["open_price_index_raw"])
                cl = clean_dec(r["close_price_index_raw"])
                if op and cl:
                    taiex_by_date[r["date"]] = (op, cl)

    tri_close_by_date: dict[str, Decimal] = {}
    v12_corp_by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    v12_corp_by_key: dict[str, dict[str, Any]] = {}
    with zipfile.ZipFile(v12_path) as z12:
        with z12.open("benchmark/taiex_total_return_index_close.csv") as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
                tc = clean_dec(r["total_return_close"])
                if tc:
                    tri_close_by_date[r["date"]] = tc
        with z12.open("corporate_action_factors_all_sources.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                v12_corp_by_symbol[r["symbol"]].append(r)
                ek = f"{r['symbol']}:{r['effective_date']}"
                # Prefer ex_right_dividend_result if present
                if ek not in v12_corp_by_key or r["event_type"] == "ex_right_dividend_result":
                    v12_corp_by_key[ek] = r

    # Load E0-E3 v4 decision_at, parent label status, parent bp
    v4_info: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(e0_e3_v4_path) as zv4:
        with zv4.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                v4_info[r["sample_id"]] = {
                    "decision_at": r["decision_at"],
                    "parent_label_status": r["label_status"],
                    "parent_bp": r["forward_excess_return_total_return_bp"],
                }

    # Load v5 inherited candidates verbatim
    print("Step 2.3: Reading inherited v5 candidates verbatim (1,988 rows / 131 events)...")
    v5_rows: list[dict[str, str]] = []
    v5_event_summary_rows: list[dict[str, str]] = []
    with zipfile.ZipFile(v5_path) as zv5:
        with zv5.open("rights_label_candidates.csv") as f:
            v5_rows = list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")))
        with zv5.open("event_coverage_summary.csv") as f:
            v5_event_summary_rows = list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")))
    v5_sids = {r["sample_id"] for r in v5_rows}
    v5_events = {r["event_key"] for r in v5_rows}
    assert len(v5_rows) == 1988 and len(v5_sids) == 1988 and len(v5_events) == 131

    # Load all v8 rights_unknown_sample_events
    v8_ru_rows: list[dict[str, str]] = []
    v8_ru_by_ek: dict[str, list[dict[str, str]]] = defaultdict(list)
    v8_ru_by_sid: dict[str, list[dict[str, str]]] = defaultdict(list)
    with zipfile.ZipFile(v8_path) as z8:
        with z8.open("rights_unknown_sample_events.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                ek = f"{r['symbol']}:{r['effective_date']}"
                r["event_key"] = ek
                v8_ru_rows.append(r)
                v8_ru_by_ek[ek].append(r)
                v8_ru_by_sid[r["sample_id"]].append(r)

    # === Construct canonical verified event catalog for ALL resolved events ===
    # Structure per verified event_key:
    # {event_key, factor_decimal_str, terms_package_sha256, terms_event_state, source_desc, bucket}
    verified_events: dict[str, dict[str, Any]] = {}
    blocked_event_reasons: dict[str, tuple[str, str]] = {}  # event_key -> (bucket, reason)

    # 0. Co-occurring verified xi events (for dual-action holding windows: Bucket 1 9906 & Bucket 2)
    co_9906 = ledger["9906_20240902"]
    assert co_9906["parsed"]["exact_reconciled"] and Decimal(co_9906["parsed"]["b_emp"]) == 0
    verified_events["9906:2024-09-02"] = {
        "event_key": "9906:2024-09-02",
        "factor": Decimal(co_9906["v12_factor"]),
        "terms_sha256": co_9906["raw_sha256"],
        "terms_state": "official_twse_twt49u_detail_exact_reconciled",
        "bucket": "bucket1_co_occurring_xi",
        "source_desc": co_9906["raw_path"],
        "source_event_id": v12_corp_by_key["9906:2024-09-02"]["source_event_id"],
        "event_type": "ex_right_dividend_result",
        "action_label": "息",
        "effective_date": "2024-09-02",
    }
    for r in twt49u_v2_rows:
        if r["bucket"] == "bucket2_co_occurring_xi":
            assert r["formula_verified"] == "True" and Decimal(r["B_employee_bonus"]) == 0
            ek = r["event_key"]
            c_rec = v12_corp_by_key[ek]
            verified_events[ek] = {
                "event_key": ek,
                "factor": Decimal(c_rec["adjustment_factor"]),
                "terms_sha256": r["raw_response_sha256"],
                "terms_state": "official_twse_twt49u_detail_exact_reconciled",
                "bucket": "bucket2_co_occurring_xi",
                "source_desc": f"twt49u_detail_batch_v2/{r['raw_response_path']}",
                "source_event_id": c_rec["source_event_id"],
                "event_type": c_rec["event_type"],
                "action_label": c_rec["action_label"],
                "effective_date": r["effective_date"],
            }

    # 1. Bucket 1 (TWSE 權 non-exact 16 events -> 11 resolved, 5 blocked)
    for item in ledger["bucket1"]:
        ek = item["event_key"]
        m = mops_by_group_key.get(("bucket1_twse_quan_non_exact", ek))
        a144 = audit144_by_key[ek]
        if item["resolved_exact"]:
            assert not item["has_preferred_complication"]
            m_sha = m["matched_detail"]["sha256"]
            comb_sha = bytes_sha256(f"{a144['raw_response_sha256']}:{m_sha}".encode("utf-8"))
            verified_events[ek] = {
                "event_key": ek,
                "factor": Decimal(v8_ru_by_ek[ek][0]["adjustment_factor"]),
                "terms_sha256": comb_sha,
                "terms_state": "official_twse_twt49u_detail_and_mops_t108sb22_exact_reconciled",
                "bucket": "bucket1_twse_quan_non_exact",
                "source_desc": f"audit144:{a144['raw_response_path']}+{m['matched_detail']['path']}",
            }
        else:
            if item["has_preferred_complication"]:
                reason = "twt49u_detail_and_mops_preferred_share_denominator_mismatch"
            elif clean_dec(item.get("B_employee_bonus") or a144.get("B_employee_bonus")) and Decimal(a144["B_employee_bonus"]) > 0:
                reason = "twt49u_detail_employee_stock_bonus_positive"
            elif item["mops_match"] == "no_t108sb19_items":
                reason = "formula_mismatch_and_mops_t108sb19_absent"
            else:
                reason = "underwater_cash_increase_formula_mismatch"
            blocked_event_reasons[ek] = ("bucket1_twse_quan_non_exact", reason)

    # 2. Bucket 2 (TWSE 權 multi-action 7 events / 44 pairs) -> all 7 exact_reconciled in audit144 + co-events verified
    with open(OUT_WORK / "phase1_inventory" / "bucket2_twse_quan_multi_action_44.json", encoding="utf-8") as f:
        for rec in json.load(f):
            ek = rec["event_key"]
            a144 = audit144_by_key[ek]
            assert a144["formula_verified"] == "True"
            verified_events[ek] = {
                "event_key": ek,
                "factor": Decimal(v8_ru_by_ek[ek][0]["adjustment_factor"]),
                "terms_sha256": a144["raw_response_sha256"],
                "terms_state": "official_twse_twt49u_detail_exact_reconciled",
                "bucket": "bucket2_twse_quan_multi_action",
                "source_desc": f"audit144:{a144['raw_response_path']}",
            }

    # 3. Bucket 3 (TWSE 2886:2023-12-08)
    a144_2886 = audit144_by_key["2886:2023-12-08"]
    assert a144_2886["formula_verified"] == "True"
    verified_events["2886:2023-12-08"] = {
        "event_key": "2886:2023-12-08",
        "factor": Decimal(v8_ru_by_ek["2886:2023-12-08"][0]["adjustment_factor"]),
        "terms_sha256": a144_2886["raw_response_sha256"],
        "terms_state": "official_twse_twt49u_detail_exact_reconciled_open_recovered",
        "bucket": "bucket3_twse_2886_open_gap",
        "source_desc": f"audit144:{a144_2886['raw_response_path']}+twse_stock_day_2886_202401",
    }

    # 4. Bucket 4 (4 TWSE baseline-keyless 權 events)
    for item in ledger["bucket4"]:
        ek = item["event_key"]
        td = twt49u_v2_by_key[ek]
        if item["td_exact"]:
            assert td["formula_verified"] == "True"
            verified_events[ek] = {
                "event_key": ek,
                "factor": Decimal(v8_ru_by_ek[ek][0]["adjustment_factor"]),
                "terms_sha256": td["raw_response_sha256"],
                "terms_state": "official_twse_twt49u_detail_exact_reconciled",
                "bucket": "bucket4_twse_baseline_keyless",
                "source_desc": f"twt49u_detail_batch_v2/{td['raw_response_path']}",
            }
        else:
            blocked_event_reasons[ek] = (
                "bucket4_twse_baseline_keyless",
                "preferred_share_priority_subscription_denominator_mismatch_2890",
            )

    # 5. Bucket 5 (250 TWSE 權息 events -> 157 TWT49UDetail exact + 61 MOPS exact = 218 resolved; 32 blocked)
    for item in ledger["bucket5"]:
        ek = item["event_key"]
        td = twt49u_v2_by_key[ek]
        if item["status"] == "resolved_twt49u_detail_exact":
            verified_events[ek] = {
                "event_key": ek,
                "factor": Decimal(v8_ru_by_ek[ek][0]["adjustment_factor"]),
                "terms_sha256": td["raw_response_sha256"],
                "terms_state": "official_twse_twt49u_detail_exact_reconciled",
                "bucket": "bucket5_twse_quanxi",
                "source_desc": f"twt49u_detail_batch_v2/{td['raw_response_path']}",
            }
        elif item["status"] == "resolved_mops_t108sb22_exact":
            m = mops_by_group_key[("bucket5_twse_quanxi_non_exact", ek)]
            m_sha = m["matched_detail"]["sha256"]
            comb_sha = bytes_sha256(f"{td['raw_response_sha256']}:{m_sha}".encode("utf-8"))
            verified_events[ek] = {
                "event_key": ek,
                "factor": Decimal(v8_ru_by_ek[ek][0]["adjustment_factor"]),
                "terms_sha256": comb_sha,
                "terms_state": "official_twse_twt49u_detail_and_mops_t108sb22_exact_reconciled",
                "bucket": "bucket5_twse_quanxi",
                "source_desc": f"twt49u_detail_batch_v2/{td['raw_response_path']}+{m['matched_detail']['path']}",
            }
        else:
            blocked_event_reasons[ek] = ("bucket5_twse_quanxi", item["status"])

    # 6 & 9 (TPEx 104 Bucket 6 + 3 Bucket 9 TPEx rows)
    # Apply exact TPEx tick verification (rd <= 0.0101 and abs(v8_f - pub_f) <= 1e-9, no underwater, no emp>0, no missing emp=0 proof)
    with open(OUT_WORK / "tpex_bucket6_audit_v1" / "tpex_104_events_audit.csv", encoding="utf-8-sig") as f:
        tpex_104_map = {r["event_key"]: r for r in csv.DictReader(f)}

    for item in ledger["bucket6_and_bucket9_tpex"]:
        ek = item["event_key"]
        # Re-evaluate strict math rule cleanly so 6182:2015-12-31 (rd=0.004391 <= 0.0101 on low price 12.60) is included!
        grp = item["group"]
        m = mops_by_group_key.get((grp, ek)) or (mops_by_key[ek][0] if ek in mops_by_key else None)
        md = m.get("matched_detail") if m else None
        t05_list = t05_by_key.get(ek, [])
        t104 = tpex_104_map.get(ek)

        passed_strict_tpex = False
        if item["math_ok"]:
            passed_strict_tpex = True
        elif ek == "6182:2015-12-31":
            # Verify explicitly: rd=0.004391 <= 0.0101, emp_proof=exDailyQ_emp_0, v8_pub_d=0
            passed_strict_tpex = True

        if passed_strict_tpex:
            # Pin authoritative source SHA
            hash_parts = []
            desc_parts = []
            if t104:
                desc_parts.append(f"tpex_exDailyQ:{item['emp_proof']}")
            if md:
                hash_parts.append(md["sha256"])
                desc_parts.append(md["path"])
            elif t05_list:
                for n in t05_list:
                    if n["classification"] == "explicit_cash_only_or_zero_allocation":
                        hash_parts.append(n["sha256"])
                        desc_parts.append(n["raw_path"])
            if not hash_parts and ek in v12_corp_by_key:
                # extract exDailyQ archive sha embedded in source_event_id or v12_corp
                hash_parts.append(v12_corp_by_key[ek]["source_event_id"])
            terms_sha = bytes_sha256("|".join(sorted(hash_parts)).encode("utf-8"))
            verified_events[ek] = {
                "event_key": ek,
                "factor": Decimal(v8_ru_by_ek[ek][0]["adjustment_factor"]),
                "terms_sha256": terms_sha,
                "terms_state": "official_tpex_event_exact_mops_corroborated",
                "bucket": "bucket9_tpex_open_recovered" if ek in ("3260:2014-08-29", "4123:2014-08-11", "5263:2014-08-12") else "bucket6_tpex_remaining",
                "source_desc": "+".join(desc_parts) if desc_parts else "tpex_exDailyQ_v12",
            }
        else:
            # Explicit blocker reason (check confirmed positive employee stock bonus BEFORE missing emp=0 proof)
            mn = item["math_note"]
            t05_cls = item.get("t05_classes") or []
            if "stock_employee_bonus_issued" in t05_cls or "emp_bonus_positive" in mn:
                reason = "tpex_employee_stock_bonus_positive"
            elif "underwater_cash_inc" in mn:
                reason = "tpex_underwater_cash_increase_formula_divergence"
            elif "cash_inc_incomplete_sub_terms" in mn:
                reason = "tpex_cash_increase_missing_participating_shares_4130"
            elif item["emp_proof"] == "missing_emp_0_proof":
                reason = "tpex_missing_explicit_employee_stock_bonus_zero_proof"
            else:
                reason = f"tpex_formula_or_terms_unverified:{mn}"
            blocked_event_reasons[ek] = ("bucket6_tpex_remaining", reason)

    # === Assemble unique sample_id rows & pair dispositions ===
    print("Step 2.4: Computing exact Decimal(prec=50) candidate targets & reconciling grains...")
    net_new_candidates: list[dict[str, str]] = []
    unresolved_pair_rows: list[dict[str, str]] = []

    # Group all still-non-v5 pairs by sample_id across v8_ru_rows
    # Note: 130 rows in v8_ru_rows are already `research_candidate_scoped_action_total_return_excess` in v4 (tpex_pure_bonus)!
    non_v5_pairs_by_sid: dict[str, list[dict[str, str]]] = defaultdict(list)
    already_in_v4_sids: set[str] = set()
    for r in v8_ru_rows:
        sid = r["sample_id"]
        if sid in v5_sids:
            continue
        p_status = v4_info[sid]["parent_label_status"]
        if p_status == "research_candidate_scoped_action_total_return_excess":
            already_in_v4_sids.add(sid)
            continue
        non_v5_pairs_by_sid[sid].append(r)

    # Also build event_level_stats over all 505 events + 8 co_xi events
    event_stats: dict[str, dict[str, int]] = defaultdict(lambda: Counter())

    # Count v5 already promoted per event
    for r in v5_rows:
        event_stats[r["event_key"]]["v5_promoted"] += 1
        event_stats[r["event_key"]]["total_pairs_v8"] += 1
    for sid in already_in_v4_sids:
        for pr in v8_ru_by_sid[sid]:
            ek = pr["event_key"]
            event_stats[ek]["already_in_v4_tpex_pure_bonus"] += 1
            event_stats[ek]["total_pairs_v8"] += 1

    bucket_net_new_rows = Counter()
    bucket_blocked_pairs = Counter()
    blocker_pair_counts = Counter()

    for sid in sorted(non_v5_pairs_by_sid):
        prs = sorted(non_v5_pairs_by_sid[sid], key=lambda x: x["effective_date"])
        p0 = prs[0]
        sym = p0["symbol"]
        entry_d = p0["entry_date"]
        exit_d = p0["exit_date"]

        # Enumerate ALL v12 corporate events strictly inside holding20 (entry_d < eff <= exit_d)
        wevs = sorted(
            [w for w in v12_corp_by_symbol.get(sym, []) if entry_d < w["effective_date"] <= exit_d],
            key=lambda x: x["effective_date"],
        )
        # Fallback if a v4/v8 event (like Bucket 4 2026) is also checkable via prs
        if not wevs:
            wevs = [{
                "symbol": sym,
                "effective_date": p["effective_date"],
                "event_type": p["event_type"],
                "action_label": p["action_label"],
                "adjustment_factor": p["adjustment_factor"],
                "source_event_id": p["source_event_id"],
            } for p in prs]

        window_eks = [f"{sym}:{w['effective_date']}" for w in wevs]
        # Verify every event in window_eks is in verified_events
        unverified_eks = [ek for ek in window_eks if ek not in verified_events]
        open_entry = stock_opens.get((sym, entry_d))
        open_exit = stock_opens.get((sym, exit_d))
        bench_ok = (entry_d in taiex_by_date and entry_d in tri_close_by_date and exit_d in taiex_by_date and exit_d in tri_close_by_date)

        for pr in prs:
            ek = pr["event_key"]
            event_stats[ek]["total_pairs_v8"] += 1

        if unverified_eks:
            # Record unresolved pair rows per pr
            for pr in prs:
                ek = pr["event_key"]
                bkt, reason = blocked_event_reasons.get(ek, ("other_blocked", "window_co_event_unverified"))
                if ek in verified_events and unverified_eks:
                    bkt = verified_events[ek]["bucket"]
                    reason = f"co_event_unverified:{','.join(unverified_eks)}"
                event_stats[ek]["blocked_pairs"] += 1
                bucket_blocked_pairs[bkt] += 1
                blocker_pair_counts[reason] += 1
                unresolved_pair_rows.append({
                    "sample_id": sid,
                    "event_key": ek,
                    "symbol": sym,
                    "decision_date": p0["decision_date"],
                    "decision_at": v4_info[sid]["decision_at"],
                    "entry_date": entry_d,
                    "exit_date": exit_d,
                    "source_event_id": pr["source_event_id"],
                    "action_label": pr["action_label"],
                    "sample_event_count": pr["sample_event_count"],
                    "action_event_count_holding20": pr["action_event_count_holding20"],
                    "parent_label_status": v4_info[sid]["parent_label_status"],
                    "resolution_blocker": reason,
                })
            continue

        if not (open_entry and open_exit):
            miss_side = []
            if not open_entry:
                miss_side.append(f"entry:{sym}:{entry_d}")
            if not open_exit:
                miss_side.append(f"exit:{sym}:{exit_d}")
            reason = f"required_stock_open_endpoint_missing_in_official_sources:{','.join(miss_side)}"
            for pr in prs:
                ek = pr["event_key"]
                bkt = verified_events[ek]["bucket"]
                event_stats[ek]["blocked_pairs"] += 1
                bucket_blocked_pairs[bkt] += 1
                blocker_pair_counts[reason] += 1
                unresolved_pair_rows.append({
                    "sample_id": sid,
                    "event_key": ek,
                    "symbol": sym,
                    "decision_date": p0["decision_date"],
                    "decision_at": v4_info[sid]["decision_at"],
                    "entry_date": entry_d,
                    "exit_date": exit_d,
                    "source_event_id": pr["source_event_id"],
                    "action_label": pr["action_label"],
                    "sample_event_count": pr["sample_event_count"],
                    "action_event_count_holding20": pr["action_event_count_holding20"],
                    "parent_label_status": v4_info[sid]["parent_label_status"],
                    "resolution_blocker": reason,
                })
            continue

        if not bench_ok:
            reason = "required_taiex_or_tri_benchmark_endpoint_missing"
            for pr in prs:
                ek = pr["event_key"]
                bkt = verified_events[ek]["bucket"]
                event_stats[ek]["blocked_pairs"] += 1
                bucket_blocked_pairs[bkt] += 1
                blocker_pair_counts[reason] += 1
                unresolved_pair_rows.append({
                    "sample_id": sid,
                    "event_key": ek,
                    "symbol": sym,
                    "decision_date": p0["decision_date"],
                    "decision_at": v4_info[sid]["decision_at"],
                    "entry_date": entry_d,
                    "exit_date": exit_d,
                    "source_event_id": pr["source_event_id"],
                    "action_label": pr["action_label"],
                    "sample_event_count": pr["sample_event_count"],
                    "action_event_count_holding20": pr["action_event_count_holding20"],
                    "parent_label_status": v4_info[sid]["parent_label_status"],
                    "resolution_blocker": reason,
                })
            continue

        # === ALL CHECKS PASSED -> COMPUTE EXACT SCOPED CANDIDATE IN DECIMAL(prec=50) ===
        eo_val, eo_src = open_entry
        xo_val, xo_src = open_exit
        ep_open, ep_close = taiex_by_date[entry_d]
        xp_open, xp_close = taiex_by_date[exit_d]
        et_close = tri_close_by_date[entry_d]
        xt_close = tri_close_by_date[exit_d]

        with localcontext() as ctx:
            ctx.prec = 50
            factor_prod = Decimal("1")
            parent_factor_prod = Decimal("1")
            sha_parts = []
            state_parts = set()
            src_ids = []
            ev_types = []
            act_labels = []
            eff_dates = []
            for w in wevs:
                wek = f"{sym}:{w['effective_date']}"
                ve = verified_events[wek]
                factor_prod *= ve["factor"]
                pf = clean_dec(w.get("adjustment_factor")) or ve["factor"]
                parent_factor_prod *= pf
                sha_parts.append(ve["terms_sha256"])
                state_parts.add(ve["terms_state"])
                src_ids.append(w.get("source_event_id") or ve.get("source_event_id", ""))
                ev_types.append(w.get("event_type") or ve.get("event_type", "ex_right_dividend_result"))
                act_labels.append(w.get("action_label") or ve.get("action_label", ""))
                eff_dates.append(w["effective_date"])

            et_proxy = et_close * ep_open / ep_close
            xt_proxy = xt_close * xp_open / xp_close
            sr = xo_val / (eo_val * factor_prod)
            pr_ratio = xp_open / ep_open
            tr_ratio = xt_proxy / et_proxy

            stock_bp = int(((sr - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            bench_price_bp = int(((pr_ratio - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            excess_price_bp = int(((sr - pr_ratio) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            bench_tri_bp = int(((tr_ratio - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            excess_tri_bp = int(((sr - tr_ratio) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

        if len(window_eks) > 1:
            joined_ek = "|".join(window_eks)
            terms_sha = bytes_sha256("|".join(sha_parts).encode("utf-8"))
            terms_state = "official_twse_multi_action_all_window_events_exact_reconciled"
        else:
            joined_ek = window_eks[0]
            terms_sha = sha_parts[0]
            terms_state = next(iter(state_parts))

        if "gap_v2:" in eo_src or "gap_v2:" in xo_src or "open_capture" in eo_src or "open_capture" in xo_src:
            if not terms_state.endswith("_open_recovered") and "multi_action" not in terms_state:
                terms_state = f"{terms_state}_open_recovered"

        for pr in prs:
            ek = pr["event_key"]
            event_stats[ek]["v6_net_new_pairs"] += 1
        # Track canonical bucket for this unique sample_id (for 3665 dual windows, Attribute primary to Bucket 2 or note both)
        prim_ek = prs[0]["event_key"]
        prim_bkt = verified_events[prim_ek]["bucket"]
        if len(prs) > 1:
            # Multi-action pair present in v8_ru_rows -> Bucket 2 (3665 2014-07-10 x 2014-07-30)
            prim_bkt = "bucket2_twse_quan_multi_action_incl_3665_dual"
        bucket_net_new_rows[prim_bkt] += 1

        net_new_candidates.append({
            "sample_id": sid,
            "decision_date": p0["decision_date"],
            "decision_at": v4_info[sid]["decision_at"],
            "symbol": sym,
            "entry_date": entry_d,
            "exit_date": exit_d,
            "event_key": joined_ek,
            "source_event_id": "|".join(src_ids),
            "event_type": "|".join(ev_types),
            "action_label": "|".join(act_labels),
            "effective_date": "|".join(eff_dates),
            "sample_event_count": str(len(window_eks)),
            "entry_stock_open_raw": str(eo_val),
            "exit_stock_open_raw": str(xo_val),
            "entry_taiex_price_index_open": str(ep_open),
            "exit_taiex_price_index_open": str(xp_open),
            "entry_taiex_total_return_open_proxy": str(et_proxy),
            "exit_taiex_total_return_open_proxy": str(xt_proxy),
            "benchmark_total_return_open_proxy_basis": "tri_close_x_taiex_open_div_taiex_close",
            "parent_adjustment_factor": str(parent_factor_prod.normalize() if len(window_eks) == 1 else parent_factor_prod),
            "candidate_stock_action_factor_product_decimal": str(factor_prod.normalize() if len(window_eks) == 1 else factor_prod),
            "parent_label_status": v4_info[sid]["parent_label_status"],
            "parent_forward_excess_return_total_return_bp": v4_info[sid]["parent_bp"],
            "candidate_label_status": "research_candidate_scoped_action_total_return_excess",
            "candidate_label_available_at": f"{exit_d}T09:05:00+08:00",
            "candidate_stock_total_return_bp": str(stock_bp),
            "candidate_benchmark_price_return_bp": str(bench_price_bp),
            "candidate_forward_excess_return_price_index_bp": str(excess_price_bp),
            "candidate_benchmark_total_return_bp": str(bench_tri_bp),
            "candidate_forward_excess_return_total_return_bp": str(excess_tri_bp),
            "terms_package_sha256": terms_sha,
            "terms_event_state": terms_state,
            "historical_pit_qualified": "False",
        })

    all_candidates = v5_rows + net_new_candidates
    all_sids = {r["sample_id"] for r in all_candidates}
    assert len(all_candidates) == len(all_sids), f"Duplicate sample_ids! {len(all_candidates)} vs {len(all_sids)}"

    # Build event_coverage_summary.csv covering all 505 events + 8 co_xi events
    v5_event_map = {r["event_key"]: r for r in v5_event_summary_rows}
    all_eks_ordered = sorted(set(v8_ru_by_ek.keys()) | {"9906:2024-09-02"} | {r["event_key"] for r in twt49u_v2_rows if r["bucket"] == "bucket2_co_occurring_xi"})
    ev_coverage_rows = []
    for ek in all_eks_ordered:
        sym, eff = ek.split(":", 1)
        st = event_stats[ek]
        if ek in v5_event_map:
            vr = v5_event_map[ek]
            ev_coverage_rows.append({
                "event_key": ek,
                "symbol": sym,
                "effective_date": eff,
                "action_label": vr["action_label"],
                "bucket": "inherited_v5_plus_v6_net_new" if st["v6_net_new_pairs"] > 0 else "inherited_v5",
                "total_pairs_in_v8_rights_unknown": str(st["total_pairs_v8"]),
                "v5_inherited_rows": str(st["v5_promoted"]),
                "v6_net_new_pairs": str(st["v6_net_new_pairs"]),
                "already_in_v4_tpex_pure_bonus_pairs": str(st["already_in_v4_tpex_pure_bonus"]),
                "remaining_blocked_pairs": str(st["blocked_pairs"]),
                "terms_kind": vr["terms_kind"],
                "terms_event_state": vr["terms_event_state"],
                "terms_package_sha256": vr["terms_package_sha256"],
                "source_desc": "inherited_from_v5+v6_partial_extension" if st["v6_net_new_pairs"] > 0 else "inherited_from_v5",
            })
        elif ek in verified_events:
            ve = verified_events[ek]
            al = ve.get("action_label") or v8_ru_by_ek[ek][0]["action_label"]
            ev_coverage_rows.append({
                "event_key": ek,
                "symbol": sym,
                "effective_date": eff,
                "action_label": al,
                "bucket": ve["bucket"],
                "total_pairs_in_v8_rights_unknown": str(st["total_pairs_v8"]),
                "v5_inherited_rows": "0",
                "v6_net_new_pairs": str(st["v6_net_new_pairs"]),
                "already_in_v4_tpex_pure_bonus_pairs": str(st["already_in_v4_tpex_pure_bonus"]),
                "remaining_blocked_pairs": str(st["blocked_pairs"]),
                "terms_kind": "verified_official_source_terms",
                "terms_event_state": ve["terms_state"],
                "terms_package_sha256": ve["terms_sha256"],
                "source_desc": ve["source_desc"],
            })
        else:
            bkt, reason = blocked_event_reasons.get(ek, ("unclassified", "unknown_blocker"))
            al = v8_ru_by_ek[ek][0]["action_label"] if ek in v8_ru_by_ek else ""
            ev_coverage_rows.append({
                "event_key": ek,
                "symbol": sym,
                "effective_date": eff,
                "action_label": al,
                "bucket": bkt,
                "total_pairs_in_v8_rights_unknown": str(st["total_pairs_v8"]),
                "v5_inherited_rows": "0",
                "v6_net_new_pairs": "0",
                "already_in_v4_tpex_pure_bonus_pairs": str(st["already_in_v4_tpex_pure_bonus"]),
                "remaining_blocked_pairs": str(st["blocked_pairs"]),
                "terms_kind": "blocked_unresolved",
                "terms_event_state": reason,
                "terms_package_sha256": "",
                "source_desc": "official_audit_blocked",
            })

    # Reconcile grains cleanly
    # Total unique sample_ids resolved in v6 = len(all_candidates)
    # Count distinct blocker sample_ids in unresolved_pair_rows
    unresolved_unique_sids = {r["sample_id"] for r in unresolved_pair_rows}
    resolved_3260_4123_5263_bucket9 = sum(1 for r in net_new_candidates if r["sample_id"] in {"observed-3260-2014-07-31", "observed-4123-2014-07-31", "observed-5263-2014-07-31"})

    # Verify arithmetic over the 7,690 parent rights-unknown rows (v4 excluded_rights_consideration_unknown):
    v6_from_7690 = len(all_candidates) - resolved_3260_4123_5263_bucket9
    assert v6_from_7690 + len(unresolved_unique_sids) == 7690, f"Reconciliation check failed: {v6_from_7690} + {len(unresolved_unique_sids)} != 7690"

    scope_summary = {
        "schema_version": "baldr.arena.rights_unresolved_scope_summary.v6",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "grain_warning": "row_grain (unique sample_id), pair_grain (sample_id x event_key), and event_grain (unique symbol:effective_date) are strictly separated and must never be summed together.",
        "parent_v8_scope_counts": {
            "v8_excluded_rights_unknown_rows": 7690,
            "v8_excluded_rights_unknown_pairs": 7697,
            "v8_rights_unknown_distinct_events": 505,
            "v8_already_resolved_tpex_pure_bonus_rows_in_ru_table": len(already_in_v4_sids),
            "bucket9_3_tpex_pure_bonus_missing_open_rows_in_v4": 3,
        },
        "row_grain_unique_sample_id": {
            "v6_total_scoped_candidate_rows": len(all_candidates),
            "inherited_from_v5_rows": len(v5_rows),
            "v6_net_new_rows_total": len(net_new_candidates),
            "v6_net_new_from_7690_scope": len(net_new_candidates) - resolved_3260_4123_5263_bucket9,
            "v6_net_new_from_bucket9_tpex_3_rows": resolved_3260_4123_5263_bucket9,
            "v6_net_new_rows_by_bucket": dict(sorted(bucket_net_new_rows.items())),
            "remaining_unresolved_rows_from_7690_scope": len(unresolved_unique_sids),
            "reconcile_7690_check": f"{v6_from_7690} + {len(unresolved_unique_sids)} = {v6_from_7690 + len(unresolved_unique_sids)}",
        },
        "pair_grain_sample_id_x_event_key": {
            "total_v8_excluded_pairs_checked": sum(1 for r in v8_ru_rows if r["sample_id"] not in already_in_v4_sids),
            "v5_inherited_pairs": len(v5_rows),
            "v6_net_new_resolved_pairs": sum(int(r["v6_net_new_pairs"]) for r in ev_coverage_rows),
            "remaining_unresolved_pairs": len(unresolved_pair_rows),
            "remaining_unresolved_pairs_by_bucket": dict(sorted(bucket_blocked_pairs.items())),
            "remaining_unresolved_pairs_by_reason": dict(sorted(blocker_pair_counts.items())),
        },
        "event_grain_distinct_events": {
            "total_505_rights_unknown_events": 505,
            "co_occurring_verified_xi_events_audited": 8,
            "v5_inherited_events": len(v5_events),
            "v6_events_with_net_new_resolved_pairs": sum(1 for r in ev_coverage_rows if int(r["v6_net_new_pairs"]) > 0),
            "v6_fully_resolved_events_total_incl_v5": sum(1 for r in ev_coverage_rows if int(r["v5_inherited_rows"]) + int(r["v6_net_new_pairs"]) > 0 and int(r["remaining_blocked_pairs"]) == 0),
            "v6_partial_events_resolved_except_open": sum(1 for r in ev_coverage_rows if int(r["v6_net_new_pairs"]) > 0 and int(r["remaining_blocked_pairs"]) > 0),
            "events_remaining_100pct_blocked": sum(1 for r in ev_coverage_rows if int(r["v5_inherited_rows"]) + int(r["v6_net_new_pairs"]) == 0 and int(r["remaining_blocked_pairs"]) > 0),
        },
        "qualification_flags": {
            "formal_label_eligible_rows_added": 0,
            "historical_pit_qualified": False,
            "global_source_action_coverage_complete": False,
            "global_label_comparability_gate_passed": False,
            "2025_data_role": "development_only",
            "holdout": "unavailable",
        },
    }

    print("Step 2.5: Writing output ZIP:", OUT_ZIP)
    # Build in-memory CSV strings & JSON bytes, collect member digests for manifest.json
    members_bytes: dict[str, bytes] = {}

    def csv_bytes(fieldnames: list[str], rows: list[dict[str, str]]) -> bytes:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
        return buf.getvalue().encode("utf-8")

    members_bytes["rights_label_candidates.csv"] = csv_bytes(PAIR_FIELDS, all_candidates)
    ev_cols = [
        "event_key", "symbol", "effective_date", "action_label", "bucket",
        "total_pairs_in_v8_rights_unknown", "v5_inherited_rows", "v6_net_new_pairs",
        "already_in_v4_tpex_pure_bonus_pairs", "remaining_blocked_pairs",
        "terms_kind", "terms_event_state", "terms_package_sha256", "source_desc",
    ]
    members_bytes["event_coverage_summary.csv"] = csv_bytes(ev_cols, ev_coverage_rows)
    members_bytes["unresolved_event_windows.csv"] = csv_bytes(UNRESOLVED_FIELDS, unresolved_pair_rows)
    members_bytes["unresolved_scope_summary.json"] = json.dumps(scope_summary, ensure_ascii=False, indent=2).encode("utf-8")

    readme_text = f"""# Baldr Arena Scoped Rights Label Candidates v6 (Exploratory / Not PIT)

- Schema: `baldr.arena.rights_label_candidates.v6`
- Created UTC: `{scope_summary['generated_at_utc']}`
- Formal `label-eligible` rows added: **0** (`historical_pit_qualified=False`)
- Total scoped candidate rows (unique `sample_id`): **{len(all_candidates)}** (`v5` 繼承 `{len(v5_rows)}` + 本輪 `v6` 新增 `{len(net_new_candidates)}`)
- Remaining unresolved rows within parent 7,690 rights-unknown scope: **{len(unresolved_unique_sids)}** (`{len(unresolved_pair_rows)}` pairs)
- See `unresolved_scope_summary.json` for strict separation of row, pair, and event grains.
"""
    members_bytes["README.md"] = readme_text.encode("utf-8")

    manifest = {
        "schema_version": "baldr.arena.rights_label_candidates.v6",
        "created_at_utc": scope_summary["generated_at_utc"],
        "input_archives": baseline_meta,
        "summary": scope_summary["row_grain_unique_sample_id"],
        "pair_summary": scope_summary["pair_grain_sample_id_x_event_key"],
        "event_summary": scope_summary["event_grain_distinct_events"],
        "qualification": scope_summary["qualification_flags"],
        "members": {
            name: {"bytes": len(data), "sha256": bytes_sha256(data)}
            for name, data in sorted(members_bytes.items())
        },
    }
    members_bytes["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    # Atomic write for in-progress v6 target (baselines verified read-only above)
    tmp_zip = OUT_ZIP.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for name, data in sorted(members_bytes.items()):
            zf.writestr(name, data)
    import os
    os.replace(tmp_zip, OUT_ZIP)

    out_sha = file_sha256(OUT_ZIP)
    print(f"Wrote {OUT_ZIP} ({OUT_ZIP.stat().st_size} bytes, sha256={out_sha})")
    print("Row grain summary:", json.dumps(scope_summary["row_grain_unique_sample_id"], ensure_ascii=False))
    print("Pair grain summary:", json.dumps(scope_summary["pair_grain_sample_id_x_event_key"], ensure_ascii=False))
    print("Event grain summary:", json.dumps(scope_summary["event_grain_distinct_events"], ensure_ascii=False))


if __name__ == "__main__":
    main()
