#!/usr/bin/env python3
"""
打包 E0-E3 來源與缺口證據包（交付物 B）：
output/arena_e0_e3_source_and_gap_evidence_20261111_v1.zip

包含內容：
1. 官方原始 HTTP 回應（TWSE TWT49UDetail 262 份、TWSE/TPEx 開盤補抓月報 150 份與日報 118 份、
   MOPS t108sb19 / t108sb22 / t05st01 / t05st01_detail 共 717 份 HTML）。
2. 條款對照與稽核成果（twt49u_detail_batch_v2_audit.csv、tpex_104_events_audit.csv、mops_exact_terms_results.json、
   t05st01_employee_comp_details.json、verified_decision_ledger_v1.json、phase1_inventory_summary.json）。
3. 逐事件處置表（per_event_disposition_table.csv，含 520 列事件之代碼、事件日、樣本配對數、來源鍵、是否取得條款、
   原始路徑與 SHA-256、欄位完整度、進出場端點、benchmark、結果狀態、阻塞理由）。
4. 逐鍵開盤端點處置表（per_key_open_endpoint_disposition_table.csv，含 Bucket 3 4 鍵、Bucket 7 64 鍵［與 2886 去重後 68 鍵］、
   Bucket 6 TPEx 12 鍵等原始回應與 SHA-256 + 公司停牌脈絡）、Bucket 8 (2,008 無行動視窗)、Bucket 9 (607 不完整開盤 / 572 鍵)。
5. 跨粒度未解範圍總報告（行／配對／事件三粒度嚴格分離）。
6. 針對 v6、交付物 A 與全部基線包的可重現讀回收據與完整成員 SHA-256 清單。
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
import re
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
OUT_WORK = ROOT / "output" / "arena_e0_e3_gap_audit_work_20261111_v1"
OUT_ZIP = ROOT / "output" / "arena_e0_e3_source_and_gap_evidence_20261111_v1.zip"

DELIVERABLE_V6 = ROOT / "output" / "arena_rights_label_candidates_20261111_v6.zip"
DELIVERABLE_A = ROOT / "output" / "ml_arena_cross_market_e0_e3_input_bundle_20261111_v5" / "arena_cross_market_e0_e3_input_bundle_v5.zip"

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


def csv_to_bytes(fieldnames: list[str], rows: list[dict[str, str]]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def gzip_bytes(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write(raw)
    return buf.getvalue()


def verify_v6_and_a(archive_meta: dict[str, Any]) -> dict[str, Any]:
    """對已建置的 v6 旁表與交付物 A 執行流式讀回查核，作為 Deliverable B 的可重現讀回收據。"""
    with zipfile.ZipFile(DELIVERABLE_V6) as z6:
        assert z6.testzip() is None
        m6 = json.loads(z6.read("manifest.json").decode("utf-8"))
        for mem_name, minfo in m6["members"].items():
            raw = z6.read(mem_name)
            assert len(raw) == minfo["bytes"] and bytes_sha256(raw) == minfo["sha256"], f"v6 member hash mismatch: {mem_name}"
        with z6.open("rights_label_candidates.csv") as f:
            v6_rows = list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")))
        assert len(v6_rows) == len({r["sample_id"] for r in v6_rows}) == 5940
        for r in v6_rows:
            assert r["historical_pit_qualified"] == "False"
            assert r["candidate_label_available_at"] == f"{r['exit_date']}T09:05:00+08:00"
            with localcontext() as ctx:
                ctx.prec = 50
                sr = Decimal(r["exit_stock_open_raw"]) / (Decimal(r["entry_stock_open_raw"]) * Decimal(r["candidate_stock_action_factor_product_decimal"]))
                pr = Decimal(r["exit_taiex_price_index_open"]) / Decimal(r["entry_taiex_price_index_open"])
                tr = Decimal(r["exit_taiex_total_return_open_proxy"]) / Decimal(r["entry_taiex_total_return_open_proxy"])
                assert str(int(((sr - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))) == r["candidate_stock_total_return_bp"]
                assert str(int(((tr - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))) == r["candidate_benchmark_total_return_bp"]
                assert str(int(((sr - pr) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))) == r["candidate_forward_excess_return_price_index_bp"]
                assert str(int(((sr - tr) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))) == r["candidate_forward_excess_return_total_return_bp"]

    # Check Deliverable A
    with zipfile.ZipFile(DELIVERABLE_A) as za, zipfile.ZipFile(PINNED_BASELINES["e0_e3_v4"][0]) as zv4:
        assert za.testzip() is None
        ma = json.loads(za.read("manifest.json").decode("utf-8"))
        for mem_name, minfo in ma["members"].items():
            # Stream check sha256 & byte size without holding uncompressed giant buffer if large
            h = hashlib.sha256()
            sz = 0
            with za.open(mem_name) as mf:
                while True:
                    chunk = mf.read(1024 * 1024)
                    if not chunk:
                        break
                    sz += len(chunk)
                    h.update(chunk)
            assert sz == minfo["bytes"] and h.hexdigest() == minfo["sha256"], f"Deliverable A member mismatch: {mem_name}"

        feat_cols = ma["model_matrix"]["feature_columns"]
        assert len(feat_cols) == 30
        h_a = hashlib.sha256()
        h_v4 = hashlib.sha256()
        cnt_a = 0
        with za.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as gza, gzip.open(gza, "rt", encoding="utf-8-sig") as fa:
            ra = csv.DictReader(fa)
            assert list(ra.fieldnames or [])[9:] == feat_cols and len(ra.fieldnames or []) == 39
            for row in ra:
                cnt_a += 1
                h_a.update((row["sample_id"] + "|" + "|".join(row[c] for c in feat_cols) + "\n").encode("utf-8"))
        with zv4.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as gzv4, gzip.open(gzv4, "rt", encoding="utf-8-sig") as fv4:
            for row in csv.DictReader(fv4):
                h_v4.update((row["sample_id"] + "|" + "|".join(row[c] for c in feat_cols) + "\n").encode("utf-8"))
        assert cnt_a == 453450 and h_a.hexdigest() == h_v4.hexdigest()

        elig_true = 0
        with za.open("arena_cross_market_sample_audit.csv.gz") as gzs, gzip.open(gzs, "rt", encoding="utf-8-sig") as fs:
            for row in csv.DictReader(fs):
                if row["paired_e0_e3_label_eligible"] != "False":
                    elig_true += 1
        assert elig_true == 0

    return {
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "archives_checked": archive_meta,
        "v6_crc_testzip_ok": True,
        "v6_all_members_sha256_ok": True,
        "v6_rows_recomputed_exact_decimal50": len(v6_rows),
        "deliverable_a_crc_testzip_ok": True,
        "deliverable_a_all_members_sha256_ok": True,
        "deliverable_a_row_count": cnt_a,
        "deliverable_a_features_30_byte_identical_to_v4": True,
        "deliverable_a_feature_allowlist_sha256": h_a.hexdigest(),
        "deliverable_a_formal_label_eligible_rows": elig_true,
    }


def main() -> None:
    print("Step 4.1: Checking pinned baselines + v6 + Deliverable A digests...")
    archive_meta: dict[str, dict[str, Any]] = {}
    for k, (p, exp) in PINNED_BASELINES.items():
        act = file_sha256(p)
        if act != exp:
            raise ValueError(f"Baseline SHA mismatch for {k}: {act} != {exp}")
        archive_meta[k] = {"path": str(p.relative_to(ROOT)).replace("\\", "/"), "size_bytes": p.stat().st_size, "sha256": act}

    for k, p in [("candidates_v6", DELIVERABLE_V6), ("deliverable_a_e0_e3_v5", DELIVERABLE_A)]:
        archive_meta[k] = {"path": str(p.relative_to(ROOT)).replace("\\", "/"), "size_bytes": p.stat().st_size, "sha256": file_sha256(p)}

    print("Step 4.2: Running reproducible readback check on v6 and Deliverable A...")
    readback_receipt = verify_v6_and_a(archive_meta)

    print("Step 4.3: Assembling per-event and per-key disposition tables...")
    # Load v6 event_coverage_summary + audit helper tables
    with zipfile.ZipFile(DELIVERABLE_V6) as z6:
        v6_events = list(csv.DictReader(io.TextIOWrapper(z6.open("event_coverage_summary.csv"), encoding="utf-8-sig")))
        v6_scope_summary = json.loads(z6.read("unresolved_scope_summary.json").decode("utf-8"))
        with z6.open("rights_label_candidates.csv") as f:
            v6_cands_by_sid = {r["sample_id"]: r for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))}

    with open(OUT_WORK / "twt49u_detail_batch_v2" / "twt49u_detail_batch_v2_audit.csv", encoding="utf-8-sig") as f:
        tw_v2_map = {r["event_key"]: r for r in csv.DictReader(f)}

    audit144_map = {}
    with zipfile.ZipFile(PINNED_BASELINES["twse_twt49u_quan_144_v1"][0]) as z144:
        with z144.open("twt49u_quan_144_event_audit.csv") as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
                audit144_map[r["event_key"]] = r

    with open(OUT_WORK / "mops_capture_v1" / "mops_exact_terms_results.json", encoding="utf-8") as f:
        mops_by_ek = defaultdict(list)
        for item in json.load(f):
            mops_by_ek[item["event_key"]].append(item)

    with open(OUT_WORK / "mops_capture_v1" / "t05st01_employee_comp_details.json", encoding="utf-8") as f:
        t05_by_ek = defaultdict(list)
        for n in json.load(f)["notices"]:
            t05_by_ek[n["event_key"]].append(n)

    with open(OUT_WORK / "verified_decision_ledger_v1.json", encoding="utf-8") as f:
        ledger = json.load(f)

    with open(OUT_WORK / "tpex_bucket6_audit_v1" / "tpex_104_events_audit.csv", encoding="utf-8-sig") as f:
        tpex_104_map = {r["event_key"]: r for r in csv.DictReader(f)}

    # Load v8 open/bench lookup per event
    with open(OUT_WORK / "phase1_inventory" / "inventory_summary.json", encoding="utf-8") as f:
        phase1_summary = json.load(f)

    with zipfile.ZipFile(PINNED_BASELINES["v8"][0]) as z8:
        ru_by_ek = defaultdict(list)
        with z8.open("rights_unknown_sample_events.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                ru_by_ek[f"{r['symbol']}:{r['effective_date']}"].append(r)

    per_event_rows: list[dict[str, str]] = []
    for er in v6_events:
        ek = er["event_key"]
        sym = er["symbol"]
        eff = er["effective_date"]
        t1 = eff.replace("-", "")
        a144 = audit144_map.get(ek)
        tw2 = tw_v2_map.get(ek)
        m_items = mops_by_ek.get(ek, [])
        t05_items = t05_by_ek.get(ek, [])
        tp104 = tpex_104_map.get(ek)

        # Build raw paths & sha256s
        raw_paths = []
        raw_shas = []
        src_keys = []
        if ek == "9906:2024-09-02":
            c99 = ledger["9906_20240902"]
            raw_paths.append("raw/twt49u_detail/twt49u_detail_9906_20240902.json")
            raw_shas.append(c99["raw_sha256"])
            src_keys.append("STK_NO=9906&T1=20240902")
        if tw2 and tw2["raw_response_path"]:
            fname = Path(tw2["raw_response_path"]).name
            raw_paths.append(f"raw/twt49u_detail/{fname}")
            raw_shas.append(tw2["raw_response_sha256"])
            src_keys.append(tw2["detail_key"])
        elif a144 and a144["raw_response_path"]:
            raw_paths.append(f"audit144:{a144['raw_response_path']}")
            raw_shas.append(a144["raw_response_sha256"])
            src_keys.append(a144["detail_key"])

        for mi in m_items:
            if mi.get("t108_list_path"):
                raw_paths.append(f"raw/mops/{mi['t108_list_path'].replace('raw/', '')}")
                raw_shas.append(mi["t108_list_sha256"])
            if mi.get("matched_detail"):
                md = mi["matched_detail"]
                raw_paths.append(f"raw/mops/{md['path'].replace('raw/', '')}")
                raw_shas.append(md["sha256"])
                src_keys.append(f"mops_t108sb22:{md['comp']}:{md['date1']}:{md['seq_no']}")
            if mi.get("t05st01_list_path"):
                raw_paths.append(f"raw/mops/{mi['t05st01_list_path'].replace('raw/', '')}")
                raw_shas.append(mi["t05st01_list_sha256"])
        for n in t05_items:
            raw_paths.append(f"raw/mops/{n['raw_path'].replace('raw/', '')}")
            raw_shas.append(n["sha256"])
            src_keys.append(f"mops_t05st01:{n['co_id']}:{n['spoke_date']}:{n['seq_no']}")

        if not src_keys and ek in ru_by_ek:
            src_keys.append(ru_by_ek[ek][0]["source_event_id"])

        terms_obtained = bool(raw_paths)
        tot_p = int(er["total_pairs_in_v8_rights_unknown"])
        v5_p = int(er["v5_inherited_rows"])
        v6_p = int(er["v6_net_new_pairs"])
        v4pb_p = int(er["already_in_v4_tpex_pure_bonus_pairs"])
        blk_p = int(er["remaining_blocked_pairs"])

        # Open & benchmark summary
        if tot_p == 0:
            open_st = "co_occurring_xi_window_checked"
            bench_st = "co_occurring_xi_window_checked"
        elif ek == "5469:2019-07-16":
            open_st = "17/18_complete_exit_5469:2019-07-30_dash_zero_trade"
            bench_st = "18/18_complete"
        elif ek == "2886:2023-12-08":
            open_st = "20/20_complete_4_recovered_twse_stock_day_20240102_05"
            bench_st = "20/20_complete"
        elif ek in ("3260:2014-08-29", "4123:2014-08-11", "5263:2014-08-12"):
            open_st = f"{tot_p}/{tot_p}_complete_incl_v8_open_capture_2014-08-29"
            bench_st = f"{tot_p}/{tot_p}_complete"
        else:
            open_st = f"{tot_p}/{tot_p}_checked"
            bench_st = f"{tot_p}/{tot_p}_complete"

        # Completeness & final status
        if blk_p == 0 and (v5_p + v6_p + v4pb_p > 0 or tot_p == 0):
            if v5_p > 0 and v6_p == 0:
                res_st = "inherited_v5"
            elif v4pb_p > 0 and v6_p == 0 and v5_p == 0:
                res_st = "already_in_v4_tpex_pure_bonus"
            else:
                res_st = "resolved_scoped_candidate_complete"
            blk_reason = ""
            comp_st = er["terms_event_state"]
        elif (v5_p + v6_p + v4pb_p) > 0 and blk_p > 0:
            res_st = "partial_resolved_open_endpoint_blocked"
            blk_reason = "required_stock_open_endpoint_missing_in_official_sources:exit:5469:2019-07-30"
            comp_st = er["terms_event_state"]
        else:
            res_st = "blocked_unresolved"
            blk_reason = er["terms_event_state"]
            comp_st = er["terms_event_state"]

        # Deduplicate paths/shas preserving order
        seen_p = {}
        for rp, rs in zip(raw_paths, raw_shas):
            if rp not in seen_p:
                seen_p[rp] = rs

        per_event_rows.append({
            "event_key": ek,
            "symbol": sym,
            "effective_date": eff,
            "action_label": er["action_label"],
            "audit_bucket": er["bucket"],
            "source_key": ";".join(dict.fromkeys(src_keys)),
            "total_pairs_v8_rights_unknown": str(tot_p),
            "pairs_v5_inherited": str(v5_p),
            "pairs_v6_net_new_resolved": str(v6_p),
            "pairs_already_in_v4_tpex_pure_bonus": str(v4pb_p),
            "pairs_remaining_blocked": str(blk_p),
            "terms_actually_obtained": str(terms_obtained),
            "raw_response_paths": ";".join(seen_p.keys()),
            "raw_response_sha256s": ";".join(seen_p.values()),
            "field_completeness_status": comp_st,
            "entry_exit_open_endpoints_status": open_st,
            "benchmark_endpoints_status": bench_st,
            "result_status": res_st,
            "blocker_reason": blk_reason,
        })

    # Per-key open endpoint table (83 keys from open_endpoints_gap_v2_audit.csv)
    with open(OUT_WORK / "open_endpoints_gap_v2" / "open_endpoints_gap_v2_audit.csv", encoding="utf-8-sig") as f:
        gap_v2_rows = list(csv.DictReader(f))

    # Extract exact TPEx cap_red 停止買賣日期 & 恢復買賣日期 from v12 tpex_capital_reduction_history_candidates.zip
    tpex_cap_red_halts: dict[tuple[str, str], str] = {}
    with zipfile.ZipFile(PINNED_BASELINES["v12"][0]) as z12:
        with z12.open("raw/tpex_capital_reduction_history_candidates.zip") as zib:
            with zipfile.ZipFile(io.BytesIO(zib.read())) as zcr:
                for fn in zcr.namelist():
                    if fn.endswith(".json") and "capital_reduction" in fn:
                        data = json.loads(zcr.read(fn).decode("utf-8"))
                        for tb in (data.get("tables") or [] if isinstance(data, dict) else []):
                            for row in tb.get("data") or []:
                                sym_cr = str(row[1]).strip()
                                detail_html = str(row[-1])
                                m_halt = re.search(r"停止買賣日期:</th><td>(\d{3})/(\d{2})/(\d{2})</td>", detail_html)
                                m_res = re.search(r"恢復買賣日期:</th><td>(\d{3})/(\d{2})/(\d{2})</td>", detail_html)
                                if m_halt:
                                    h_iso = f"{int(m_halt.group(1))+1911:04d}-{m_halt.group(2)}-{m_halt.group(3)}"
                                    r_iso = f"{int(m_res.group(1))+1911:04d}-{m_res.group(2)}-{m_res.group(3)}" if m_res else ""
                                    tpex_cap_red_halts[(sym_cr, h_iso)] = f"TPEx資本額變動/減資停止買賣起日={h_iso},恢復買賣日={r_iso}"

    per_key_rows = []
    for r in gap_v2_rows:
        r_out = dict(r)
        for col in ("twse_stock_day_path", "tpex_trading_stock_path", "twse_mi_index_path", "tpex_otc_path"):
            val = r_out.get(col, "")
            if val.startswith("raw_monthly/"):
                r_out[col] = "raw/open_endpoints_monthly/" + val.split("/", 1)[1]
            elif val.startswith("raw_daily/"):
                r_out[col] = "raw/open_endpoints_daily/" + val.split("/", 1)[1]
        r_out["tpex_cap_reduction_halt_verified"] = tpex_cap_red_halts.get((r_out["symbol"], r_out["session_date"]), "")
        per_key_rows.append(r_out)

    # Load bucket7 dedup csv, bucket8 rows, bucket9 incomplete keys & rows
    with open(OUT_WORK / "phase1_inventory" / "bucket7_missing_open_64_keys.csv", encoding="utf-8-sig") as f:
        b7_64_bytes = f.read().encode("utf-8")

    with open(OUT_WORK / "phase1_inventory" / "bucket8_2008_zero_event_windows_audit.json", encoding="utf-8") as f:
        b8_json = json.load(f)
    b8_rows = b8_json["rows"]
    b8_cols = list(b8_rows[0].keys()) if b8_rows else []
    b8_csv_gz = gzip_bytes(csv_to_bytes(b8_cols, b8_rows))

    with open(OUT_WORK / "phase1_inventory" / "bucket9_607_incomplete_and_3_blocked.json", encoding="utf-8") as f:
        b9_json = json.load(f)
    b9_inc_rows = b9_json["incomplete_rows"]
    b9_inc_cols = list(b9_inc_rows[0].keys()) if b9_inc_rows else []
    b9_inc_gz = gzip_bytes(csv_to_bytes(b9_inc_cols, b9_inc_rows))
    b9_572_keys = [
        {
            "symbol": k["symbol"],
            "session_date": k["session_date"],
            "key_str": f"{k['symbol']}:{k['session_date']}",
            "row_occurrences": str(k["count"]),
            "overlaps_bucket7_64_keys": str(k["in_b7_64"]),
            "overlaps_bucket3_2886_4_keys": str(k["in_2886_4"]),
        }
        for k in b9_json["incomplete_missing_keys"]
    ]

    # Collect raw HTTP response files on disk -> map archive_path -> Path
    raw_file_map: dict[str, Path] = {}
    for p in sorted((OUT_WORK / "twt49u_detail_batch_v2" / "raw").glob("*.json")):
        raw_file_map[f"raw/twt49u_detail/{p.name}"] = p
    for p in sorted((OUT_WORK / "open_endpoints_gap_v2" / "raw_monthly").glob("*.json")):
        raw_file_map[f"raw/open_endpoints_monthly/{p.name}"] = p
    for p in sorted((OUT_WORK / "open_endpoints_gap_v2" / "raw_daily").glob("*.json")):
        raw_file_map[f"raw/open_endpoints_daily/{p.name}"] = p
    for sub in ("t108sb19", "t108sb22", "t05st01", "t05st01_detail"):
        for p in sorted((OUT_WORK / "mops_capture_v1" / "raw" / sub).glob("*")):
            if p.is_file():
                raw_file_map[f"raw/mops/{sub}/{p.name}"] = p

    print(f"Step 4.4: Collected {len(raw_file_map)} official raw HTTP response files. Computing hashes & writing ZIP...")
    inmem_members: dict[str, bytes] = {}
    event_cols = [
        "event_key", "symbol", "effective_date", "action_label", "audit_bucket", "source_key",
        "total_pairs_v8_rights_unknown", "pairs_v5_inherited", "pairs_v6_net_new_resolved",
        "pairs_already_in_v4_tpex_pure_bonus", "pairs_remaining_blocked",
        "terms_actually_obtained", "raw_response_paths", "raw_response_sha256s",
        "field_completeness_status", "entry_exit_open_endpoints_status", "benchmark_endpoints_status",
        "result_status", "blocker_reason",
    ]
    inmem_members["dispositions/per_event_disposition_table.csv"] = csv_to_bytes(event_cols, per_event_rows)
    per_key_cols = list(per_key_rows[0].keys())
    inmem_members["dispositions/per_key_open_endpoint_disposition_table.csv"] = csv_to_bytes(per_key_cols, per_key_rows)
    inmem_members["dispositions/bucket7_dedup_missing_open_64_keys.csv"] = b7_64_bytes
    inmem_members["dispositions/bucket9_incomplete_open_572_keys.csv"] = csv_to_bytes(
        ["symbol", "session_date", "key_str", "row_occurrences", "overlaps_bucket7_64_keys", "overlaps_bucket3_2886_4_keys"],
        b9_572_keys,
    )
    inmem_members["dispositions/bucket9_incomplete_open_607_rows.csv.gz"] = b9_inc_gz
    inmem_members["dispositions/bucket8_zero_action_windows_2008.csv.gz"] = b8_csv_gz
    inmem_members["dispositions/bucket8_summary.json"] = json.dumps(
        {k: v for k, v in b8_json.items() if k != "rows"}, ensure_ascii=False, indent=2
    ).encode("utf-8")

    cross_grain_report = {
        "schema_version": "baldr.arena.e0_e3_cross_grain_source_and_gap_evidence_summary.v1",
        "generated_at_utc": readback_receipt["verified_at_utc"],
        "grain_isolation_rule": "Row, pair, event, and missing-open-key counts are kept strictly separate and never mixed.",
        "rights_sidecar_v6_summary": v6_scope_summary,
        "missing_open_endpoints_summary": {
            "total_v8_missing_open_rows": 2683,
            "bucket8_zero_event_windows_rows": 2008,
            "bucket8_hits_across_all_captured_corporate_action_sources": 0,
            "bucket9_incomplete_open_rows": 607,
            "bucket9_incomplete_open_unique_keys": 572,
            "bucket9_tpex_pure_bonus_blocked_rows": 3,
            "bucket9_tpex_pure_bonus_resolved_in_v6": 3,
            "bucket7_rows": 65,
            "bucket7_unique_keys": 64,
            "bucket3_2886_unique_keys": 4,
            "bucket7_plus_2886_dedup_unique_keys": 68,
            "bucket3_recovered_open_keys": 4,
            "bucket6_tpex_recovered_open_keys": 12,
            "bucket7_recovered_open_keys": 0,
            "bucket7_confirmed_official_no_trade_or_halt_keys": 64,
        },
        "e0_e3_v5_bundle_row_totals": {
            "total_rows": 453450,
            "feature_candidate_rows": 453450,
            "scoped_label_candidate_rows": 445867,
            "unresolved_sample_rows": 7583,
            "formal_label_eligible_rows": 0,
        },
    }
    inmem_members["dispositions/cross_grain_unresolved_scope_report.json"] = json.dumps(
        cross_grain_report, ensure_ascii=False, indent=2
    ).encode("utf-8")

    # Crosswalk & ledger files
    for arc, src in [
        ("crosswalks/twt49u_detail_batch_v2_audit.csv", OUT_WORK / "twt49u_detail_batch_v2" / "twt49u_detail_batch_v2_audit.csv"),
        ("crosswalks/tpex_104_events_audit.csv", OUT_WORK / "tpex_bucket6_audit_v1" / "tpex_104_events_audit.csv"),
        ("crosswalks/mops_exact_terms_results.json", OUT_WORK / "mops_capture_v1" / "mops_exact_terms_results.json"),
        ("crosswalks/t05st01_employee_comp_details.json", OUT_WORK / "mops_capture_v1" / "t05st01_employee_comp_details.json"),
        ("crosswalks/verified_decision_ledger_v1.json", OUT_WORK / "verified_decision_ledger_v1.json"),
        ("crosswalks/phase1_inventory_summary.json", OUT_WORK / "phase1_inventory" / "inventory_summary.json"),
    ]:
        inmem_members[arc] = src.read_bytes()

    inmem_members["readback/reproducible_readback_verification.json"] = json.dumps(
        readback_receipt, ensure_ascii=False, indent=2
    ).encode("utf-8")

    # Build source_and_member_hashes.csv.gz over all raw files + crosswalks + dispositions + pinned archives
    hash_rows = []
    members_meta = {}
    for arc, data in sorted(inmem_members.items()):
        sha = bytes_sha256(data)
        sz = len(data)
        members_meta[arc] = {"bytes": sz, "sha256": sha}
        hash_rows.append({"category": "bundle_generated_member", "path": arc, "bytes": str(sz), "sha256": sha})
    for arc, p in sorted(raw_file_map.items()):
        sha = file_sha256(p)
        sz = p.stat().st_size
        members_meta[arc] = {"bytes": sz, "sha256": sha}
        hash_rows.append({"category": "official_raw_http_response", "path": arc, "bytes": str(sz), "sha256": sha})
    for k, meta in sorted(archive_meta.items()):
        hash_rows.append({"category": f"external_archive:{k}", "path": meta["path"], "bytes": str(meta["size_bytes"]), "sha256": meta["sha256"]})

    sm_hashes_gz = gzip_bytes(csv_to_bytes(["category", "path", "bytes", "sha256"], hash_rows))
    inmem_members["source_and_member_hashes.csv.gz"] = sm_hashes_gz
    members_meta["source_and_member_hashes.csv.gz"] = {"bytes": len(sm_hashes_gz), "sha256": bytes_sha256(sm_hashes_gz)}

    readme_md = f"""# Baldr E0–E3 來源與缺口證據包 v1

- 建立時間（UTC）：`{readback_receipt['verified_at_utc']}`
- 官方原始 HTTP 回應總檔數：**`{len(raw_file_map):,}`**（TWSE `TWT49UDetail`、`TWSE STOCK_DAY / MI_INDEX`、`TPEx tradingStock / otc`、`MOPS t108sb19 / t108sb22 / t05st01`）
- 逐事件處置表：`dispositions/per_event_disposition_table.csv`（`{len(per_event_rows)}` 列）
- 逐鍵開盤端點處置表：`dispositions/per_key_open_endpoint_disposition_table.csv`（`{len(per_key_rows)}` 鍵 + Bucket 9 `572` 鍵附表）
- Reproducible readback receipt：`readback/reproducible_readback_verification.json`
- 資格聲明：`formal_label_eligible = 0`、`historical_pit_qualified = False`、`2025 = development_only`、`holdout = unavailable`。
"""
    inmem_members["README.md"] = readme_md.encode("utf-8")
    members_meta["README.md"] = {"bytes": len(inmem_members["README.md"]), "sha256": bytes_sha256(inmem_members["README.md"])}

    manifest = {
        "schema_version": "baldr.arena.e0_e3_source_and_gap_evidence.v1",
        "created_at_utc": readback_receipt["verified_at_utc"],
        "referenced_archives": archive_meta,
        "counts": {
            "official_raw_http_response_files": len(raw_file_map),
            "per_event_disposition_rows": len(per_event_rows),
            "per_key_open_endpoint_rows": len(per_key_rows),
            "bucket8_zero_event_window_rows": len(b8_rows),
            "bucket9_incomplete_open_rows": len(b9_inc_rows),
            "total_zip_members_excluding_manifest": len(members_meta),
        },
        "qualification": {
            "formal_label_eligible_rows": 0,
            "historical_pit_qualified": False,
            "global_source_action_coverage_complete": False,
            "global_label_comparability_gate_passed": False,
            "2025_data_role": "development_only",
            "holdout": "unavailable",
        },
        "members": dict(sorted(members_meta.items())),
    }
    inmem_members["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    tmp_zip = OUT_ZIP.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        all_names = sorted(list(inmem_members.keys()) + list(raw_file_map.keys()))
        for name in all_names:
            if name in inmem_members:
                zf.writestr(name, inmem_members[name])
            else:
                zf.write(raw_file_map[name], arcname=name)
    os.replace(tmp_zip, OUT_ZIP)

    out_sha = file_sha256(OUT_ZIP)
    print(f"Wrote {OUT_ZIP} ({OUT_ZIP.stat().st_size} bytes, sha256={out_sha})")
    print("Readback receipt:", json.dumps(readback_receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
