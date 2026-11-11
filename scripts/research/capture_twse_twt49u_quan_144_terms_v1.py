#!/usr/bin/env python3
"""分批擷取並稽核 TWSE TWT49U「權」類 144 個有鍵事件詳細條款 (TWT49UDetail)。

本腳本從唯讀的 v8 候選矩陣與官方 TWT49U 歷史快照建立決定性 144/4 事件分割索引，
逐批查詢 TWSE 官方 `https://www.twse.com.tw/rwd/zh/exRight/TWT49UDetail` 端點，
以只附加 (append-only) 與續接安全方式保存每次請求的原始位元組、HTTP 狀態、SHA-256、
12 個條款欄位解析結果、Decimal(prec=50) 官方參考價與調整因子核對、以及對應樣本配對。
4 個排除範圍事件 (42 組配對) 與 251 個「權息」事件 (3,957 組配對) 嚴格列為未解範圍，不查詢亦不推估。
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V8_ZIP = ROOT / "output" / "ml_arena_liquid150_open_recovered_20261109_v8" / "arena_liquid150_full_candidate_matrix_v8.zip"
FWD_ZIP = ROOT / "output" / "ml_arena_liquid150_forward_price_path_20261109_v1" / "arena_liquid150_forward_price_path_v1.zip"
OLD_TWT49U_ROOT = Path(
    r"F:\Min\Python\Project\FA_Data\output\release_v4\official_market_events\runs"
    r"\official-market-events-7f720e66aa7a1001a2b8f014\raw\twse.TWT49U.ex_right_dividend_result"
)
TWT49U_DETAIL_URL = "https://www.twse.com.tw/rwd/zh/exRight/TWT49UDetail"
OUT_DIR = ROOT / "output" / "arena_twse_twt49u_quan_144_terms_audit_20261111_v1"
RAW_DIR = OUT_DIR / "raw"
LOG_PATH = OUT_DIR / "capture_records.jsonl"

EXPECTED_OLD_KEYED_EVENTS = 144
EXPECTED_OLD_KEYED_PAIRS = 2268
EXPECTED_EXCLUDED_KEYLESS_EVENTS = 4
EXPECTED_EXCLUDED_KEYLESS_PAIRS = 42
EXPECTED_QUANXI_EVENTS = 251
EXPECTED_QUANXI_PAIRS = 3957


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _roc_to_iso(text: str) -> str:
    cleaned = text.strip().replace("年", "-").replace("月", "-").replace("日", "")
    parts = cleaned.split("-")
    if len(parts) != 3:
        raise ValueError(f"無法解析民國日期: {text!r}")
    return f"{int(parts[0]) + 1911:04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"


def _parse_decimal_prefix(raw: str) -> Decimal | None:
    """從含單位字串 (例如 '29.8 元／股' 或 '30,000,000 股') 萃取精確 Decimal。"""
    s = str(raw).strip().replace(",", "")
    if not s:
        return None
    m = re.match(r"^([-+]?\d+(?:\.\d+)?)", s)
    if not m:
        return None
    try:
        return Decimal(m.group(1))
    except InvalidOperation:
        return None


def _is_positive_decimal(raw: str | None) -> bool:
    if not raw:
        return False
    try:
        return Decimal(str(raw).replace(",", "").strip()) > 0
    except InvalidOperation:
        return False


def build_scope_index() -> dict:
    """從 v8 唯讀檔與官方 TWT49U 快照建置決定性事件分割索引。"""
    if not V8_ZIP.exists() or not FWD_ZIP.exists() or not OLD_TWT49U_ROOT.exists():
        raise FileNotFoundError("必要唯讀輸入檔不存在。")

    old_twt49u: dict[tuple[str, str], dict] = {}
    for ydir in sorted(OLD_TWT49U_ROOT.glob("year=*")):
        resp_path = ydir / "response.json"
        if not resp_path.exists():
            continue
        raw_bytes = resp_path.read_bytes()
        raw_sha = _sha256_bytes(raw_bytes)
        payload = json.loads(raw_bytes.decode("utf-8"))
        for row in payload.get("data", []):
            sym = str(row[1]).strip()
            iso = _roc_to_iso(row[0])
            old_twt49u[(sym, iso)] = {
                "row": row,
                "source_path": str(resp_path),
                "source_sha256": raw_sha,
            }

    fwd_opens: dict[tuple[str, str], str] = {}
    with zipfile.ZipFile(FWD_ZIP) as zf:
        with gzip.open(zf.open("daily_prices_raw.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                fwd_opens[(row["symbol"], row["date"])] = row["open_raw_unadjusted"]

    with zipfile.ZipFile(V8_ZIP) as zf:
        with gzip.open(zf.open("benchmark_daily_endpoints.csv.gz"), "rt", encoding="utf-8-sig") as f:
            bench_dates = {
                r["session_date"]
                for r in csv.DictReader(f)
                if r.get("taiex_price_index_open") and r.get("total_return_index_open_proxy")
            }
        rec_opens: dict[tuple[str, str], str] = {}
        with gzip.open(zf.open("target_audit/source_stock_open_endpoints_v1.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("stock_open"):
                    rec_opens[(r["symbol"], r["session_date"])] = r["stock_open"]
        with io.TextIOWrapper(zf.open("source_recovery/open_capture_endpoint_candidates.csv"), encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("candidate_stock_open"):
                    rec_opens[(r["symbol"], r["session_date"])] = r["candidate_stock_open"]
        with gzip.open(zf.open("rights_unknown_sample_events.csv.gz"), "rt", encoding="utf-8-sig") as f:
            rights_rows = list(csv.DictReader(f))
        matrix_info: dict[str, dict] = {}
        needed_sids = {r["sample_id"] for r in rights_rows if r["venue"] == "TWSE"}
        with gzip.open(zf.open("arena_liquid150_full_candidate_matrix.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["sample_id"] in needed_sids:
                    matrix_info[r["sample_id"]] = {
                        "label_status": r["label_status"],
                        "action_event_count_holding20": r["action_event_count_holding20"],
                        "decision_at": r["decision_at"],
                    }

    quan_groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    quanxi_groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rights_rows:
        if r["venue"] != "TWSE":
            continue
        k = (r["symbol"], r["effective_date"])
        if r["action_label"] == "權":
            quan_groups[k].append(r)
        elif r["action_label"] == "權息":
            quanxi_groups[k].append(r)

    active_events = []
    excluded_4_events = []
    for k in sorted(quan_groups):
        pairs = sorted(quan_groups[k], key=lambda x: x["sample_id"])
        sample_entries = []
        for p in pairs:
            sid = p["sample_id"]
            mi = matrix_info[sid]
            kin = (p["symbol"], p["entry_date"])
            kout = (p["symbol"], p["exit_date"])
            has_in = _is_positive_decimal(fwd_opens.get(kin)) or _is_positive_decimal(rec_opens.get(kin))
            has_out = _is_positive_decimal(fwd_opens.get(kout)) or _is_positive_decimal(rec_opens.get(kout))
            has_bench = (p["entry_date"] in bench_dates) and (p["exit_date"] in bench_dates)
            sample_entries.append(
                {
                    "sample_id": sid,
                    "decision_date": p["decision_date"],
                    "decision_at": mi["decision_at"],
                    "entry_date": p["entry_date"],
                    "exit_date": p["exit_date"],
                    "effective_date": p["effective_date"],
                    "sample_event_count": int(p["sample_event_count"]),
                    "action_event_count_holding20": int(mi["action_event_count_holding20"]),
                    "parent_label_status": mi["label_status"],
                    "source_event_id": p["source_event_id"],
                    "parent_adjustment_factor": p["adjustment_factor"],
                    "entry_open_present": has_in,
                    "exit_open_present": has_out,
                    "benchmark_present": has_bench,
                }
            )

        if k in old_twt49u:
            twt_entry = old_twt49u[k]
            row = twt_entry["row"]
            detail_key = str(row[11]).strip() if len(row) > 11 else ""
            if not detail_key or "," not in detail_key:
                raise ValueError(f"預期有詳細資料查詢鍵但缺漏: {k} -> {row}")
            stk_no, t1_date = [x.strip() for x in detail_key.split(",", 1)]
            active_events.append(
                {
                    "event_key": f"{k[0]}:{k[1]}",
                    "symbol": k[0],
                    "effective_date": k[1],
                    "detail_key": detail_key,
                    "query_stk_no": stk_no,
                    "query_t1": t1_date,
                    "source_event_id": pairs[0]["source_event_id"],
                    "parent_twt49u_source_path": twt_entry["source_path"],
                    "parent_twt49u_source_sha256": twt_entry["source_sha256"],
                    "twt49u_row": row,
                    "pair_count": len(sample_entries),
                    "samples": sample_entries,
                }
            )
        else:
            excluded_4_events.append(
                {
                    "event_key": f"{k[0]}:{k[1]}",
                    "symbol": k[0],
                    "effective_date": k[1],
                    "source_event_id": pairs[0]["source_event_id"],
                    "pair_count": len(sample_entries),
                    "unresolved_reason": "absent_from_release_v4_twt49u_year_response_json_baseline_kept_in_unresolved_scope",
                    "v8_raw_source_name": pairs[0]["source_name"],
                    "samples": [s["sample_id"] for s in sample_entries],
                }
            )

    quanxi_summary = [
        {
            "event_key": f"{k[0]}:{k[1]}",
            "symbol": k[0],
            "effective_date": k[1],
            "pair_count": len(v),
            "source_event_id": v[0]["source_event_id"],
        }
        for k, v in sorted(quanxi_groups.items())
    ]

    assert len(active_events) == EXPECTED_OLD_KEYED_EVENTS, len(active_events)
    assert sum(e["pair_count"] for e in active_events) == EXPECTED_OLD_KEYED_PAIRS
    assert len(excluded_4_events) == EXPECTED_EXCLUDED_KEYLESS_EVENTS, len(excluded_4_events)
    assert sum(e["pair_count"] for e in excluded_4_events) == EXPECTED_EXCLUDED_KEYLESS_PAIRS
    assert len(quanxi_summary) == EXPECTED_QUANXI_EVENTS, len(quanxi_summary)
    assert sum(e["pair_count"] for e in quanxi_summary) == EXPECTED_QUANXI_PAIRS

    return {
        "schema_version": "baldr.arena.twse_twt49u_quan_scope_index.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "active_144_events": len(active_events),
            "active_144_pairs": sum(e["pair_count"] for e in active_events),
            "excluded_4_keyless_baseline_events": len(excluded_4_events),
            "excluded_4_keyless_baseline_pairs": sum(e["pair_count"] for e in excluded_4_events),
            "excluded_251_quanxi_events": len(quanxi_summary),
            "excluded_251_quanxi_pairs": sum(e["pair_count"] for e in quanxi_summary),
        },
        "active_144_events": active_events,
        "excluded_4_events": excluded_4_events,
        "excluded_251_quanxi_events": quanxi_summary,
    }


def _reconcile_twt49u_detail(event: dict, payload: dict) -> dict:
    """解析 TWT49UDetail 12 欄條款並以 Decimal(prec=50) 核對官方除權參考價與因子。"""
    stat = payload.get("stat")
    data = payload.get("data") or []
    fields = payload.get("fields") or []
    if stat != "ok" or len(data) != 1 or len(data[0]) < 12:
        return {
            "fetch_ok": False,
            "term_completeness_status": "unexpected_payload_or_empty",
            "formula_verified": False,
            "stat": stat,
            "data_row_count": len(data),
        }

    r = data[0]
    twt = event["twt49u_row"]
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
        "symbol_raw": r[0].strip(),
        "name_raw": r[1].strip(),
        "cash_dividend_per_share_raw": r[2].strip(),
        "stock_right_note_raw": r[3].strip(),
        "A_free_stock_per_1000_raw": r[4].strip(),
        "B_employee_bonus_raw": r[5].strip(),
        "C_cash_increase_shares_raw": r[6].strip(),
        "subscription_price_raw": r[7].strip(),
        "a_public_underwriting_raw": r[8].strip(),
        "b_employee_subscription_raw": r[9].strip(),
        "c_existing_holder_subscription_raw": r[10].strip(),
        "s_existing_holder_sub_per_1000_raw": r[11].strip(),
    }

    missing_required = []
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
    ]:
        if v is None:
            missing_required.append(k)

    if missing_required:
        return {
            "fetch_ok": True,
            "term_completeness_status": "missing_numeric_fields",
            "missing_required_fields": missing_required,
            "parsed_fields": parsed_fields,
            "formula_verified": False,
        }

    with localcontext() as ctx:
        ctx.prec = 50
        a_ratio = a_free_1000 / Decimal("1000")
        has_cash_div = cash_div > 0
        has_free_stock = a_free_1000 > 0
        has_emp_bonus = b_emp_bonus > 0
        has_cash_inc = c_cash_tot > 0

        # 分類與公式推導
        formula_status = "unverified"
        formula_note = ""
        theo_ref: Decimal | None = None
        theo_val: Decimal | None = None
        c_total_ratio = Decimal("0")
        implied_prior_shares: Decimal | None = None
        ref_abs_diff: Decimal | None = None
        val_abs_diff: Decimal | None = None

        if has_cash_div or has_emp_bonus:
            formula_status = "contains_cash_div_or_emp_bonus_requires_separate_review"
            formula_note = "「權」類別出現非零現金股利或員工紅利轉增資欄位，留待人工／額外公告覆核。"
        elif has_cash_inc and not has_free_stock:
            if c_orig > 0 and s_orig_1000 > 0:
                implied_prior_shares = (c_orig * Decimal("1000")) / s_orig_1000
                c_total_ratio = c_cash_tot / implied_prior_shares
                # TWSE 除權參考價規範：只有當 pre_close > sub_price 時現金增資才具權值稀釋；否則不含現金增資項目
                if pre_close_dec > sub_price:
                    theo_ref = (pre_close_dec + sub_price * c_total_ratio) / (Decimal("1") + c_total_ratio)
                    formula_note = "TWSE 現金增資除權公式: (前收 + 認購價 * 總增資比率) / (1 + 總增資比率)"
                else:
                    theo_ref = pre_close_dec
                    formula_note = "前收<=認購價（無填權息價值），理論參考價維持前收"
                theo_val = pre_close_dec - theo_ref
            else:
                formula_status = "cash_increase_missing_orig_holder_denominator"
                formula_note = "現金增資原股東認購股數或每千股認購比率為 0，無法由 TWT49UDetail 反推發行前股數分母。"
        elif has_free_stock and not has_cash_inc:
            theo_ref = pre_close_dec / (Decimal("1") + a_ratio)
            theo_val = pre_close_dec - theo_ref
            formula_note = "TWSE 純無償配股除權公式: 前收 / (1 + 每千股無償配股/1000)"
        elif has_free_stock and has_cash_inc:
            if c_orig > 0 and s_orig_1000 > 0:
                implied_prior_shares = (c_orig * Decimal("1000")) / s_orig_1000
                c_total_ratio = c_cash_tot / implied_prior_shares
                if pre_close_dec > sub_price:
                    theo_ref = (pre_close_dec + sub_price * c_total_ratio) / (Decimal("1") + a_ratio + c_total_ratio)
                else:
                    theo_ref = pre_close_dec / (Decimal("1") + a_ratio)
                theo_val = pre_close_dec - theo_ref
                formula_note = "TWSE 無償配股兼現金增資複合公式"
            else:
                formula_status = "mixed_free_and_cash_inc_missing_orig_denominator"
                formula_note = "複合無償配股與現金增資但原股東認購分母為 0。"
        else:
            formula_status = "all_zero_terms_unexpected"
            formula_note = "所有權值條款欄位皆為 0。"

        formula_verified = False
        pub_factor = pub_ref_dec / pre_close_dec
        parent_factors = sorted({s["parent_adjustment_factor"] for s in event["samples"]})
        parent_factor_match = len(parent_factors) == 1 and abs(Decimal(parent_factors[0]) - pub_factor) <= Decimal("1e-18")

        if theo_ref is not None and theo_val is not None:
            ref_abs_diff = abs(theo_ref - pub_ref_dec)
            val_abs_diff = abs(theo_val - pub_val_dec)
            # TWSE 除權息參考價截斷/四捨五入至 0.01，權值顯示 6 位小數；
            # 若 A. 無償配股在 Detail 僅顯示到小數 1 位 (例如 20.8)，理論價差可能達 ~0.05 元，
            # 我們嚴格標記精確吻合 (ref_abs_diff <= 0.01 且 val_abs_diff <= 0.00001) 與 1dp 顯示四捨五入誤差！
            if ref_abs_diff <= Decimal("0.0101") and val_abs_diff <= Decimal("0.00001"):
                formula_status = "exact_reconciled"
                formula_verified = True
            elif ref_abs_diff <= Decimal("0.015") and has_free_stock:
                formula_status = "reconciled_within_detail_1dp_display_rounding_needs_exact_notice"
                formula_verified = False
            else:
                formula_status = "formula_mismatch_requires_issuer_review"
                formula_verified = False

        # 分類條款完整度：即使公式吻合，現金增資／無償配股在 TWT49UDetail 已載明 B=0, D=0, A, C, a, b, c, s, sub_price
        if has_cash_inc and not has_free_stock and not has_emp_bonus and not has_cash_div:
            terms_kind = "pure_cash_capital_increase"
        elif has_free_stock and not has_cash_inc and not has_emp_bonus and not has_cash_div:
            terms_kind = "pure_free_stock_allotment"
        elif has_free_stock and has_cash_inc and not has_emp_bonus and not has_cash_div:
            terms_kind = "mixed_free_stock_and_cash_increase"
        else:
            terms_kind = "other_or_employee_bonus"

        return {
            "fetch_ok": True,
            "fields": fields,
            "parsed_fields": parsed_fields,
            "numeric_terms": {
                "pre_event_close": str(pre_close_dec),
                "published_reference_price": str(pub_ref_dec),
                "published_right_value": str(pub_val_dec),
                "published_price_factor": str(pub_factor),
                "cash_dividend_per_share": str(cash_div),
                "A_free_stock_per_1000": str(a_free_1000),
                "B_employee_bonus": str(b_emp_bonus),
                "C_cash_increase_shares": str(c_cash_tot),
                "subscription_price_per_share": str(sub_price),
                "a_public_underwriting_shares": str(a_pub),
                "b_employee_subscription_shares": str(b_emp),
                "c_existing_holder_subscription_shares": str(c_orig),
                "s_existing_holder_sub_per_1000": str(s_orig_1000),
                "implied_prior_shares": str(implied_prior_shares) if implied_prior_shares is not None else "",
                "total_cash_increase_ratio": str(c_total_ratio),
            },
            "terms_kind": terms_kind,
            "term_completeness_status": "all_12_twt49u_detail_fields_present_and_parsed",
            "formula_status": formula_status,
            "formula_note": formula_note,
            "theoretical_reference_price_decimal": str(theo_ref) if theo_ref is not None else "",
            "theoretical_right_value_decimal": str(theo_val) if theo_val is not None else "",
            "ref_price_abs_diff": str(ref_abs_diff) if ref_abs_diff is not None else "",
            "right_value_abs_diff": str(val_abs_diff) if val_abs_diff is not None else "",
            "parent_factor_matches_twt49u_ratio": parent_factor_match,
            "formula_verified": formula_verified,
        }


def _fetch_detail_with_retry(stk_no: str, t1: str, max_retries: int = 3) -> tuple[int, dict[str, str], bytes, str]:
    qs = urllib.parse.urlencode({"STK_NO": stk_no, "T1": t1, "response": "json"})
    url = f"{TWT49U_DETAIL_URL}?{qs}"
    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://www.twse.com.tw/zh/announcement/ex-right/twt49u-detail.html",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw_bytes = resp.read()
                return resp.status, dict(resp.headers), raw_bytes, url
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            last_err = exc
            time.sleep(1.5 * attempt)
    raise RuntimeError(f"查詢 {stk_no},{t1} 失敗 (已重試 {max_retries} 次): {last_err!r}")


def _load_existing_records() -> dict[str, dict]:
    existing: dict[str, dict] = {}
    if LOG_PATH.exists():
        with LOG_PATH.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                existing[rec["event_key"]] = rec
    return existing


def _write_final_summary(scope_index: dict, records_by_key: dict[str, dict]) -> None:
    """依目前所有已記錄事件彙整 JSON 與逐事件 CSV 稽核報告。"""
    active = scope_index["active_144_events"]
    rows_out = []
    status_counts = Counter()
    kind_counts = Counter()
    formula_counts = Counter()
    reconciled_pairs = 0

    for idx, ev in enumerate(active, start=1):
        ek = ev["event_key"]
        rec = records_by_key.get(ek)
        if not rec:
            status_counts["pending"] += 1
            continue
        audit = rec["audit"]
        status_counts[audit.get("term_completeness_status", "unknown")] += 1
        kind_counts[audit.get("terms_kind", "unknown")] += 1
        f_st = audit.get("formula_status", "unknown")
        formula_counts[f_st] += 1
        if audit.get("formula_verified"):
            reconciled_pairs += ev["pair_count"]
        rows_out.append(
            {
                "event_ordinal": idx,
                "event_key": ek,
                "symbol": ev["symbol"],
                "effective_date": ev["effective_date"],
                "detail_key": ev["detail_key"],
                "source_event_id": ev["source_event_id"],
                "pair_count": ev["pair_count"],
                "single_action_holding20_pairs": sum(1 for s in ev["samples"] if s["action_event_count_holding20"] == 1),
                "multi_action_holding20_pairs": sum(1 for s in ev["samples"] if s["action_event_count_holding20"] > 1),
                "all_endpoints_present_pairs": sum(
                    1 for s in ev["samples"] if s["entry_open_present"] and s["exit_open_present"] and s["benchmark_present"]
                ),
                "http_status": rec["http_status"],
                "raw_response_path": rec["raw_path"],
                "raw_response_bytes": rec["bytes"],
                "raw_response_sha256": rec["sha256"],
                "term_completeness_status": audit.get("term_completeness_status", ""),
                "terms_kind": audit.get("terms_kind", ""),
                "formula_status": f_st,
                "formula_verified": audit.get("formula_verified", False),
                "parent_factor_matches_twt49u_ratio": audit.get("parent_factor_matches_twt49u_ratio", False),
                "pre_event_close": audit.get("numeric_terms", {}).get("pre_event_close", ""),
                "published_reference_price": audit.get("numeric_terms", {}).get("published_reference_price", ""),
                "published_right_value": audit.get("numeric_terms", {}).get("published_right_value", ""),
                "theoretical_reference_price_decimal": audit.get("theoretical_reference_price_decimal", ""),
                "theoretical_right_value_decimal": audit.get("theoretical_right_value_decimal", ""),
                "ref_price_abs_diff": audit.get("ref_price_abs_diff", ""),
                "right_value_abs_diff": audit.get("right_value_abs_diff", ""),
                "cash_dividend_per_share": audit.get("numeric_terms", {}).get("cash_dividend_per_share", ""),
                "A_free_stock_per_1000": audit.get("numeric_terms", {}).get("A_free_stock_per_1000", ""),
                "B_employee_bonus": audit.get("numeric_terms", {}).get("B_employee_bonus", ""),
                "C_cash_increase_shares": audit.get("numeric_terms", {}).get("C_cash_increase_shares", ""),
                "subscription_price_per_share": audit.get("numeric_terms", {}).get("subscription_price_per_share", ""),
                "c_existing_holder_subscription_shares": audit.get("numeric_terms", {}).get("c_existing_holder_subscription_shares", ""),
                "s_existing_holder_sub_per_1000": audit.get("numeric_terms", {}).get("s_existing_holder_sub_per_1000", ""),
                "sample_ids_json": json.dumps([s["sample_id"] for s in ev["samples"]], ensure_ascii=False),
            }
        )

    csv_path = OUT_DIR / "twt49u_quan_144_event_audit.csv"
    if rows_out:
        with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()))
            writer.writeheader()
            writer.writerows(rows_out)

    manifest = {
        "schema_version": "baldr.arena.twse_twt49u_quan_144_audit.v1",
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope_counts": scope_index["counts"],
        "captured_events": len(rows_out),
        "captured_pairs": sum(r["pair_count"] for r in rows_out),
        "formula_verified_pairs": reconciled_pairs,
        "term_completeness_counts": dict(status_counts),
        "terms_kind_counts": dict(kind_counts),
        "formula_status_counts": dict(formula_counts),
        "unresolved_scope": {
            "excluded_4_baseline_keyless_events": scope_index["excluded_4_events"],
            "excluded_251_quanxi_events_count": scope_index["counts"]["excluded_251_quanxi_events"],
            "excluded_251_quanxi_pairs_count": scope_index["counts"]["excluded_251_quanxi_pairs"],
        },
    }
    (OUT_DIR / "audit_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-size", type=int, default=24)
    parser.add_argument("--batch-index", type=int, default=0, help="1-based batch index; 0 runs all remaining batches.")
    parser.add_argument("--delay-sec", type=float, default=0.45)
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    index_path = OUT_DIR / "twt49u_quan_scope_index.json"
    if index_path.exists():
        scope_index = json.loads(index_path.read_text(encoding="utf-8"))
    else:
        scope_index = build_scope_index()
        index_path.write_text(json.dumps(scope_index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    active = scope_index["active_144_events"]
    if args.batch_index > 0:
        start = (args.batch_index - 1) * args.batch_size
        end = min(len(active), start + args.batch_size)
        target_slice = active[start:end]
        batch_label = f"batch_{args.batch_index:02d}"
    else:
        target_slice = active
        batch_label = "all_remaining"

    existing = _load_existing_records()
    fetched_now = 0
    for idx, ev in enumerate(target_slice, start=1):
        ek = ev["event_key"]
        if ek in existing and existing[ek].get("audit", {}).get("fetch_ok"):
            continue
        status, headers, raw_bytes, req_url = _fetch_detail_with_retry(ev["query_stk_no"], ev["query_t1"])
        raw_name = f"twt49u_detail_{ev['query_stk_no']}_{ev['query_t1']}.json"
        raw_path = RAW_DIR / raw_name
        raw_path.write_bytes(raw_bytes)
        payload = json.loads(raw_bytes.decode("utf-8"))
        audit = _reconcile_twt49u_detail(ev, payload)
        rec = {
            "schema_version": "baldr.arena.twse_twt49u_detail_capture_record.v1",
            "batch_label": batch_label,
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "event_key": ek,
            "symbol": ev["symbol"],
            "effective_date": ev["effective_date"],
            "detail_key": ev["detail_key"],
            "source_event_id": ev["source_event_id"],
            "pair_count": ev["pair_count"],
            "sample_ids": [s["sample_id"] for s in ev["samples"]],
            "request_url": req_url,
            "http_status": status,
            "content_type": headers.get("Content-Type", ""),
            "bytes": len(raw_bytes),
            "sha256": _sha256_bytes(raw_bytes),
            "raw_path": f"raw/{raw_name}",
            "audit": audit,
        }
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        existing[ek] = rec
        fetched_now += 1
        time.sleep(args.delay_sec)

    _write_final_summary(scope_index, existing)
    manifest = json.loads((OUT_DIR / "audit_manifest.json").read_text(encoding="utf-8"))
    print(f"[{batch_label}] fetched_now={fetched_now} total_captured={manifest['captured_events']}/144")
    print("terms_kind_counts:", manifest["terms_kind_counts"])
    print("formula_status_counts:", manifest["formula_status_counts"])
    print("formula_verified_pairs:", manifest["formula_verified_pairs"], "/", manifest["captured_pairs"])


if __name__ == "__main__":
    main()
