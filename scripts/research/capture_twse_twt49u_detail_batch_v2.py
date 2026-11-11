"""擷取並稽核 TWSE TWT49UDetail 官方明細：Bucket 5 (250 權息)、Bucket 4 (4 無鍵權) 與 Bucket 2 (6 併發純息)。

嚴格唯讀基線資料，將原始 HTTP JSON 位元組存於獨立工作目錄，並以 Decimal(prec=50)
核對 TWSE 官方參考價、權值+息值與員工紅利轉增資欄位 (`B_employee_bonus`)。
支援斷點續傳：已成功擷取 (`http_status==200` 且 `stat=="ok"`) 之鍵值會直接讀取本地快取驗證。
"""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
PHASE1_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "phase1_inventory"
OUT_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "twt49u_detail_batch_v2"
RAW_DIR = OUT_DIR / "raw"
JOURNAL_PATH = OUT_DIR / "capture_records.jsonl"

V12_ZIP = OUTPUT / "ml_arena_observed_population_20261108_v12" / "arena_observed_population_v12_colab.zip"
V8_ZIP = OUTPUT / "ml_arena_liquid150_open_recovered_20261109_v8" / "arena_liquid150_full_candidate_matrix_v8.zip"
FA_DATA_TWT49U = Path(
    r"F:\Min\Python\Project\FA_Data\output\release_v4\official_market_events\runs"
    r"\official-market-events-7f720e66aa7a1001a2b8f014\raw\twse.TWT49U.ex_right_dividend_result"
)

TWT49U_DETAIL_URL = "https://www.twse.com.tw/rwd/zh/exRight/TWT49UDetail"
USER_AGENT = "Mozilla/5.0"
MAX_NEW_FETCH_PER_RUN = 120
DELAY_SEC = 1.25
NUM_PREFIX_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
ROC_YMD_RE = re.compile(r"^(\d{2,3})年(\d{2})月(\d{2})日$")


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _parse_roc_ymd(s: str) -> str:
    m = ROC_YMD_RE.match(str(s or "").strip())
    if m:
        return f"{int(m.group(1)) + 1911:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return str(s or "").strip()


def _parse_decimal_prefix(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s in ("--", "-", "N/A", "不適用"):
        return None
    m = NUM_PREFIX_RE.search(s)
    if not m:
        return None
    try:
        return Decimal(m.group(0).replace(",", ""))
    except InvalidOperation:
        return None


def _load_all_twt49u_rows() -> dict[tuple[str, str], dict[str, Any]]:
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for ydir in sorted(FA_DATA_TWT49U.glob("year=*")):
        rp = ydir / "response.json"
        if not rp.exists():
            continue
        payload = json.loads(rp.read_text(encoding="utf-8"))
        for rec in payload.get("data", []):
            iso = _parse_roc_ymd(rec[0])
            sym = str(rec[1]).strip()
            rows[(sym, iso)] = {"source": f"FA_Data/{ydir.name}", "row": rec}
    with zipfile.ZipFile(V12_ZIP) as z12:
        payload26 = json.loads(z12.read("raw/twse_action_refresh_2026/twt49u_2026.json").decode("utf-8"))
        for rec in payload26.get("data", []):
            iso = _parse_roc_ymd(rec[0])
            sym = str(rec[1]).strip()
            rows[(sym, iso)] = {"source": "v12/twt49u_2026.json", "row": rec}
    return rows


def _collect_targets(twt49u_map: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    targets: dict[tuple[str, str], dict[str, Any]] = {}

    # 1. Bucket 5: 250 remaining TWSE 權息 events
    b5 = json.loads((PHASE1_DIR / "bucket5_twse_quanxi_250.json").read_text(encoding="utf-8"))
    for ev in b5:
        if ev["handled_in_v4"]:
            continue
        sym, eff = ev["symbol"], ev["effective_date"]
        t_rec = twt49u_map[(sym, eff)]
        dk = ev["detail_query_key"]
        stk_no, t1 = dk.split(",")
        targets[(sym, eff)] = {
            "bucket": "bucket5_twse_quanxi",
            "event_key": ev["event_key"],
            "symbol": sym,
            "effective_date": eff,
            "action_label": "權息",
            "detail_key": dk,
            "query_stk_no": stk_no.strip(),
            "query_t1": t1.strip(),
            "twt49u_source": t_rec["source"],
            "twt49u_row": t_rec["row"],
            "v8_adjustment_factor": ev["v8_adjustment_factor"],
            "pair_count": ev["pair_count"],
        }

    # 2. Bucket 4: 4 baseline keyless TWSE 權 events present in twt49u_2026.json
    b4 = json.loads((PHASE1_DIR / "bucket4_twse_baseline_keyless_4.json").read_text(encoding="utf-8"))
    for ev in b4:
        sym, eff = ev["symbol"], ev["effective_date"]
        t_rec = twt49u_map[(sym, eff)]
        dk = str(t_rec["row"][11]).strip()
        stk_no, t1 = dk.split(",")
        targets[(sym, eff)] = {
            "bucket": "bucket4_baseline_keyless_quan",
            "event_key": ev["event_key"],
            "symbol": sym,
            "effective_date": eff,
            "action_label": "權",
            "detail_key": dk,
            "query_stk_no": stk_no.strip(),
            "query_t1": t1.strip(),
            "twt49u_source": t_rec["source"],
            "twt49u_row": t_rec["row"],
            "v8_adjustment_factor": ev["v8_adjustment_factor"],
            "pair_count": ev["pair_count"],
        }

    # 3. Bucket 2 co-occurring pure 息 events (6 events)
    b2 = json.loads((PHASE1_DIR / "bucket2_twse_quan_multi_action_44.json").read_text(encoding="utf-8"))
    co_xi_keys: set[tuple[str, str]] = set()
    for ev in b2:
        sym = ev["symbol"]
        for pr in ev["pairs"]:
            for wa in pr["window_actions_from_action_path_v2"]:
                if '"息"' in wa["action_label"]:
                    co_xi_keys.add((sym, wa["effective_date"]))
    for sym, eff in sorted(co_xi_keys):
        t_rec = twt49u_map[(sym, eff)]
        dk = str(t_rec["row"][11]).strip()
        stk_no, t1 = dk.split(",")
        targets[(sym, eff)] = {
            "bucket": "bucket2_co_occurring_xi",
            "event_key": f"{sym}:{eff}",
            "symbol": sym,
            "effective_date": eff,
            "action_label": "息",
            "detail_key": dk,
            "query_stk_no": stk_no.strip(),
            "query_t1": t1.strip(),
            "twt49u_source": t_rec["source"],
            "twt49u_row": t_rec["row"],
            "v8_adjustment_factor": "",
            "pair_count": 0,
        }

    return [targets[k] for k in sorted(targets.keys())]


def _fetch_detail(stk_no: str, t1: str, max_retries: int = 4) -> tuple[int, str, bytes, str | None]:
    qs = urllib.parse.urlencode({"STK_NO": stk_no, "T1": t1, "response": "json"})
    url = f"{TWT49U_DETAIL_URL}?{qs}"
    for attempt in range(1, max_retries + 1):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json, text/plain, */*",
                "Referer": "https://www.twse.com.tw/zh/announcement/ex-right/twt49u-detail.html",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                status = getattr(resp, "status", 200)
                body = resp.read()
                if b"FOR SECURITY REASONS" in body:
                    if attempt < max_retries:
                        time.sleep(15.0 * attempt)
                        continue
                    return 307, url, body, "twse_security_block_page"
                return status, url, body, None
        except urllib.error.HTTPError as exc:
            body = exc.read()
            if exc.code == 307 and attempt < max_retries:
                print(f"  [{stk_no},{t1}] HTTP 307 WAF 節流，冷卻 {15 * attempt} 秒後重試...")
                time.sleep(15.0 * attempt)
                continue
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                time.sleep(3.0 * attempt)
                continue
            return exc.code, url, body, str(exc)
        except Exception as exc:
            if attempt < max_retries:
                time.sleep(3.0 * attempt)
                continue
            return 0, url, b"", str(exc)
    return 0, url, b"", "unreachable"


def _reconcile_detail(target: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    stat = payload.get("stat")
    data = payload.get("data") or []
    fields = payload.get("fields") or []
    if stat != "ok" or len(data) != 1 or len(data[0]) < 12:
        return {
            "term_completeness_status": "unexpected_payload_or_empty",
            "formula_status": "fetch_or_payload_invalid",
            "formula_verified": False,
            "stat": stat,
            "data_row_count": len(data),
        }

    r = data[0]
    twt = target["twt49u_row"]
    pre_close_dec = _parse_decimal_prefix(twt[3])
    pub_ref_dec = _parse_decimal_prefix(twt[4])
    pub_val_dec = _parse_decimal_prefix(twt[5])

    cash_div = _parse_decimal_prefix(r[2])
    a_free_1000 = _parse_decimal_prefix(r[4])
    b_emp_bonus = _parse_decimal_prefix(r[5])
    c_cash_tot = _parse_decimal_prefix(r[6])
    sub_price = _parse_decimal_prefix(r[7])
    a_pub = _parse_decimal_prefix(r[8])
    b_emp = _parse_decimal_prefix(r[9])
    c_orig = _parse_decimal_prefix(r[10])
    s_orig_1000 = _parse_decimal_prefix(r[11])

    parsed_fields = {
        "symbol_raw": str(r[0]).strip(),
        "name_raw": str(r[1]).strip(),
        "cash_dividend_per_share_raw": str(r[2]).strip(),
        "stock_right_note_raw": str(r[3]).strip(),
        "A_free_stock_per_1000_raw": str(r[4]).strip(),
        "B_employee_bonus_raw": str(r[5]).strip(),
        "C_cash_increase_shares_raw": str(r[6]).strip(),
        "subscription_price_raw": str(r[7]).strip(),
        "a_public_underwriting_raw": str(r[8]).strip(),
        "b_employee_subscription_raw": str(r[9]).strip(),
        "c_existing_holder_subscription_raw": str(r[10]).strip(),
        "s_existing_holder_sub_per_1000_raw": str(r[11]).strip(),
    }

    missing = [
        k
        for k, v in [
            ("cash_div", cash_div),
            ("a_free_1000", a_free_1000),
            ("b_emp_bonus", b_emp_bonus),
            ("c_cash_tot", c_cash_tot),
            ("sub_price", sub_price),
            ("a_pub", a_pub),
            ("b_emp", b_emp),
            ("c_orig", c_orig),
            ("s_orig_1000", s_orig_1000),
            ("pre_close", pre_close_dec),
            ("pub_ref", pub_ref_dec),
            ("pub_val", pub_val_dec),
        ]
        if v is None
    ]
    if missing:
        return {
            "term_completeness_status": "missing_numeric_fields",
            "missing_required_fields": missing,
            "parsed_fields": parsed_fields,
            "formula_status": "missing_numeric_fields",
            "formula_verified": False,
        }

    assert (
        cash_div is not None
        and a_free_1000 is not None
        and b_emp_bonus is not None
        and c_cash_tot is not None
        and sub_price is not None
        and a_pub is not None
        and b_emp is not None
        and c_orig is not None
        and s_orig_1000 is not None
        and pre_close_dec is not None
        and pub_ref_dec is not None
        and pub_val_dec is not None
    )

    with localcontext() as ctx:
        ctx.prec = 50
        a_ratio = a_free_1000 / Decimal("1000")
        has_cash_div = cash_div > 0
        has_free_stock = a_free_1000 > 0
        has_emp_bonus = b_emp_bonus > 0
        has_cash_inc = c_cash_tot > 0

        formula_status = "unverified"
        formula_note = ""
        theo_ref: Decimal | None = None
        theo_val: Decimal | None = None
        c_total_ratio = Decimal("0")
        implied_prior_shares: Decimal | None = None
        ref_abs_diff: Decimal | None = None
        val_abs_diff: Decimal | None = None
        ex_div_base = pre_close_dec - cash_div

        if has_emp_bonus:
            formula_status = "contains_emp_bonus_requires_separate_review"
            formula_note = "TWT49UDetail B. 員工紅利轉增資 > 0，必須另行核實股數分母與配股稀釋。"
        elif has_cash_inc:
            if c_orig > 0 and s_orig_1000 > 0:
                implied_prior_shares = (c_orig * Decimal("1000")) / s_orig_1000
                c_total_ratio = c_cash_tot / implied_prior_shares
                if ex_div_base > sub_price:
                    theo_ref = (ex_div_base + sub_price * c_total_ratio) / (Decimal("1") + a_ratio + c_total_ratio)
                    formula_note = "TWSE 除權息複合公式: (前收 - 現金股利 + 認購價*總現金增資比率) / (1 + 無償配股率 + 總現金增資比率)"
                else:
                    theo_ref = ex_div_base / (Decimal("1") + a_ratio)
                    formula_note = "TWSE 除權息公式（現金增資認購價>=除息基準，現金增資不計入參考價調整）"
                theo_val = pre_close_dec - theo_ref
            else:
                formula_status = "cash_increase_missing_orig_holder_denominator"
                formula_note = "現金增資原股東認購股數或比率為 0，無法反推發行前股數。"
        elif has_free_stock or has_cash_div:
            theo_ref = ex_div_base / (Decimal("1") + a_ratio)
            theo_val = pre_close_dec - theo_ref
            if has_cash_div and has_free_stock:
                formula_note = "TWSE 除權息公式: (前收 - 現金股利) / (1 + 無償配股率)"
            elif has_cash_div:
                formula_note = "TWSE 純除息公式: 前收 - 現金股利"
            else:
                formula_note = "TWSE 純無償配股除權公式: 前收 / (1 + 無償配股率)"
        else:
            formula_status = "all_zero_terms_unexpected"
            formula_note = "所有權息條款皆為 0。"

        formula_verified = False
        pub_factor = pub_ref_dec / pre_close_dec
        v8_factor_str = target.get("v8_adjustment_factor", "")
        v8_factor_matches = (
            abs(Decimal(v8_factor_str) - pub_factor) <= Decimal("1e-18") if v8_factor_str else None
        )

        if theo_ref is not None and theo_val is not None:
            ref_abs_diff = abs(theo_ref - pub_ref_dec)
            val_abs_diff = abs(theo_val - pub_val_dec)
            if ref_abs_diff <= Decimal("0.0101") and val_abs_diff <= Decimal("0.00001"):
                formula_status = "exact_reconciled"
                formula_verified = True
            elif ref_abs_diff <= Decimal("0.015") and has_free_stock:
                formula_status = "reconciled_within_detail_1dp_display_rounding_needs_exact_notice"
                formula_verified = False
            else:
                formula_status = "formula_mismatch_requires_issuer_review"
                formula_verified = False

        if has_cash_div and has_free_stock and has_cash_inc and not has_emp_bonus:
            terms_kind = "cash_div_and_free_stock_and_cash_inc"
        elif has_cash_div and has_free_stock and not has_cash_inc and not has_emp_bonus:
            terms_kind = "cash_div_and_free_stock"
        elif has_cash_div and has_cash_inc and not has_free_stock and not has_emp_bonus:
            terms_kind = "cash_div_and_cash_inc"
        elif has_cash_div and not has_free_stock and not has_cash_inc and not has_emp_bonus:
            terms_kind = "pure_cash_dividend"
        elif has_cash_inc and not has_free_stock and not has_cash_div and not has_emp_bonus:
            terms_kind = "pure_cash_capital_increase"
        elif has_free_stock and not has_cash_inc and not has_cash_div and not has_emp_bonus:
            terms_kind = "pure_free_stock_allotment"
        else:
            terms_kind = "other_or_emp_bonus"

        return {
            "term_completeness_status": "all_12_twt49u_detail_fields_present_and_parsed",
            "terms_kind": terms_kind,
            "formula_status": formula_status,
            "formula_note": formula_note,
            "formula_verified": formula_verified,
            "v8_factor_matches_twt49u_ratio": v8_factor_matches,
            "pre_event_close": str(pre_close_dec),
            "published_reference_price": str(pub_ref_dec),
            "published_right_val": str(pub_val_dec),
            "published_price_factor": str(pub_factor),
            "cash_dividend_per_share": str(cash_div),
            "A_free_stock_per_1000": str(a_free_1000),
            "B_employee_bonus": str(b_emp_bonus),
            "C_cash_increase_shares": str(c_cash_tot),
            "subscription_price_per_share": str(sub_price),
            "c_existing_holder_subscription_shares": str(c_orig),
            "s_existing_holder_sub_per_1000": str(s_orig_1000),
            "theoretical_reference_price_decimal": str(theo_ref) if theo_ref is not None else "",
            "theoretical_right_val_decimal": str(theo_val) if theo_val is not None else "",
            "ref_price_abs_diff": str(ref_abs_diff) if ref_abs_diff is not None else "",
            "val_abs_diff": str(val_abs_diff) if val_abs_diff is not None else "",
            "parsed_fields": parsed_fields,
            "fields": fields,
        }


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    twt49u_map = _load_all_twt49u_rows()
    targets = _collect_targets(twt49u_map)
    print(f"總待擷取 TWT49UDetail 目標數: {len(targets)}")

    existing_ok: dict[str, dict[str, Any]] = {}
    if JOURNAL_PATH.exists():
        for line in JOURNAL_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("http_status") == 200 and rec.get("stat") == "ok":
                p = OUT_DIR / rec["raw_response_path"]
                if p.exists():
                    existing_ok[rec["event_key"]] = rec

    audit_rows: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    new_fetches = 0

    for idx, t in enumerate(targets, 1):
        ek = t["event_key"]
        raw_rel = f"raw/twt49u_detail_{t['query_stk_no']}_{t['query_t1']}.json"
        raw_path = OUT_DIR / raw_rel

        if ek in existing_ok and raw_path.exists():
            raw_bytes = raw_path.read_bytes()
            http_status = existing_ok[ek]["http_status"]
            req_url = existing_ok[ek]["request_url"]
            err_msg = None
            from_cache = True
        elif new_fetches >= MAX_NEW_FETCH_PER_RUN:
            raw_bytes = raw_path.read_bytes() if raw_path.exists() else b""
            http_status = 0
            req_url = ""
            err_msg = "deferred_to_next_batch"
            from_cache = False
        else:
            http_status, req_url, raw_bytes, err_msg = _fetch_detail(t["query_stk_no"], t["query_t1"])
            raw_path.write_bytes(raw_bytes)
            from_cache = False
            new_fetches += 1
            time.sleep(DELAY_SEC)

        if err_msg == "deferred_to_next_batch":
            status_counts[f"{t['bucket']}|deferred_to_next_batch"] += 1
            continue
        sha = _sha256_bytes(raw_bytes)
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            payload = {"stat": f"json_decode_error:{exc}", "data": []}

        recon = _reconcile_detail(t, payload)
        journal_entry = {
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "bucket": t["bucket"],
            "event_key": ek,
            "symbol": t["symbol"],
            "effective_date": t["effective_date"],
            "action_label": t["action_label"],
            "detail_key": t["detail_key"],
            "request_url": req_url,
            "http_status": http_status,
            "error": err_msg,
            "stat": payload.get("stat"),
            "raw_response_path": raw_rel,
            "raw_response_bytes": len(raw_bytes),
            "raw_response_sha256": sha,
            "from_cache": from_cache,
            "formula_status": recon["formula_status"],
            "formula_verified": recon["formula_verified"],
        }
        if not from_cache:
            with JOURNAL_PATH.open("a", encoding="utf-8") as jf:
                jf.write(json.dumps(journal_entry, ensure_ascii=False) + "\n")

        row_out = {
            "bucket": t["bucket"],
            "event_key": ek,
            "symbol": t["symbol"],
            "effective_date": t["effective_date"],
            "action_label": t["action_label"],
            "pair_count": t["pair_count"],
            "twt49u_source": t["twt49u_source"],
            "detail_key": t["detail_key"],
            "request_url": req_url,
            "http_status": http_status,
            "raw_response_path": raw_rel,
            "raw_response_bytes": len(raw_bytes),
            "raw_response_sha256": sha,
            "term_completeness_status": recon.get("term_completeness_status", ""),
            "terms_kind": recon.get("terms_kind", ""),
            "formula_status": recon["formula_status"],
            "formula_verified": recon["formula_verified"],
            "v8_factor_matches_twt49u_ratio": recon.get("v8_factor_matches_twt49u_ratio", ""),
            "pre_event_close": recon.get("pre_event_close", ""),
            "published_reference_price": recon.get("published_reference_price", ""),
            "published_right_val": recon.get("published_right_val", ""),
            "published_price_factor": recon.get("published_price_factor", ""),
            "cash_dividend_per_share": recon.get("cash_dividend_per_share", ""),
            "A_free_stock_per_1000": recon.get("A_free_stock_per_1000", ""),
            "B_employee_bonus": recon.get("B_employee_bonus", ""),
            "C_cash_increase_shares": recon.get("C_cash_increase_shares", ""),
            "subscription_price_per_share": recon.get("subscription_price_per_share", ""),
            "c_existing_holder_subscription_shares": recon.get("c_existing_holder_subscription_shares", ""),
            "s_existing_holder_sub_per_1000": recon.get("s_existing_holder_sub_per_1000", ""),
            "theoretical_reference_price_decimal": recon.get("theoretical_reference_price_decimal", ""),
            "theoretical_right_val_decimal": recon.get("theoretical_right_val_decimal", ""),
            "ref_price_abs_diff": recon.get("ref_price_abs_diff", ""),
            "val_abs_diff": recon.get("val_abs_diff", ""),
            "formula_note": recon.get("formula_note", ""),
        }
        audit_rows.append(row_out)
        status_counts[f"{t['bucket']}|{recon['formula_status']}"] += 1
        if idx % 25 == 0 or idx == len(targets):
            print(f"進度 {idx}/{len(targets)} ...")

    csv_path = OUT_DIR / "twt49u_detail_batch_v2_audit.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(audit_rows[0].keys()))
        w.writeheader()
        for r in audit_rows:
            w.writerow(r)

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_targets": len(targets),
        "status_counts": dict(sorted(status_counts.items())),
        "bucket_pair_breakdown": {
            st: sum(r["pair_count"] for r in audit_rows if f"{r['bucket']}|{r['formula_status']}" == st)
            for st in sorted(status_counts.keys())
        },
    }
    (OUT_DIR / "audit_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("完成 TWT49UDetail 批次稽核! 摘要：")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
