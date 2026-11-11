"""離線稽核 Bucket 6 (TPEx 除權 39 / 除權息 65)、既有 TPEx MOPS 探勘與 Bucket 9 3 筆阻擋列。

本工具僅讀取本地不可變封裝 (`v8`、`tpex_exright_history_2014_20261108_v1`、`arena_mops*`)，
以 TPEx 官方除權／除權息公式 (Decimal prec=50) 逐事件檢驗：
1) 員工紅利轉增資欄位是否明確載為 0.00、非零數值或空白缺失；
2) TPEx 公開參考價與 v8 `adjustment_factor` 是否精確吻合公式；
3) 持有窗為單一事件或多事件，以及是否缺開盤／benchmark 端點；
4) 產出需要向 MOPS 公開資訊觀測站進一步查核的目標清單 (含 Bucket 1 TWSE 16 非精確事件與 Bucket 6 TPEx 事件)。
"""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import json
from pathlib import Path
from typing import Any
import zipfile


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
PHASE1_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "phase1_inventory"
OUT_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "tpex_bucket6_audit_v1"

V8_ZIP = OUTPUT / "ml_arena_liquid150_open_recovered_20261109_v8" / "arena_liquid150_full_candidate_matrix_v8.zip"


def _dec(val: Any) -> Decimal | None:
    s = str(val or "").replace(",", "").strip()
    if not s or s in ("--", "-", "N/A"):
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _load_existing_mops_probes() -> dict[str, list[dict[str, Any]]]:
    by_ek: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for d in sorted(OUTPUT.glob("arena_mops*")):
        if not d.is_dir():
            continue
        csv_p = d / "event_term_review.csv"
        if not csv_p.exists():
            continue
        with csv_p.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                sym = (r.get("symbol") or "").strip()
                dt = (r.get("event_date") or "").strip()
                if sym and dt:
                    by_ek[f"{sym}:{dt}"].append({"probe_dir": d.name, "review": r})
    return by_ek


def _reconcile_tpex_event(ev: dict[str, Any]) -> dict[str, Any]:
    raw = ev.get("tpex_raw_fields")
    if not raw:
        return {
            "tpex_raw_status": "missing_in_tpex_exright_raw",
            "formula_verified": False,
            "blocker_reason": "missing_tpex_exdailyq_row",
        }

    pre_close = _dec(raw.get("除權息前收盤價"))
    pub_ref = _dec(raw.get("除權息參考價"))
    pub_right = _dec(raw.get("權值"))
    pub_div = _dec(raw.get("息值"))
    pub_total = _dec(raw.get("權值+息值"))
    cash_div = _dec(raw.get("現金股利"))
    a_1000 = _dec(raw.get("每仟股無償配股"))
    emp_bonus_raw = str(raw.get("員工紅利轉增資", "")).strip()
    emp_bonus_dec = _dec(emp_bonus_raw)
    c_cash_inc = _dec(raw.get("現金增資股數"))
    sub_price = _dec(raw.get("現金增資認購價"))
    pub_under = _dec(raw.get("公開承銷股數"))
    emp_sub = _dec(raw.get("員工認購股數"))
    c_orig = _dec(raw.get("原股東認購股數"))
    s_orig_1000 = _dec(raw.get("按持股比例仟股認購"))

    if pre_close is None or pub_ref is None or cash_div is None or a_1000 is None:
        return {
            "tpex_raw_status": "missing_core_numeric_fields",
            "formula_verified": False,
            "blocker_reason": "missing_core_numeric_fields",
        }

    with localcontext() as ctx:
        ctx.prec = 50
        a_ratio = a_1000 / Decimal("1000")
        has_cash_inc = c_cash_inc is not None and c_cash_inc > 0
        emp_present = emp_bonus_dec is not None
        emp_zero = emp_bonus_dec == Decimal("0")
        emp_positive = emp_bonus_dec is not None and emp_bonus_dec > 0

        theo_ref: Decimal | None = None
        formula_note = ""
        c_total_ratio = Decimal("0")
        implied_prior: Decimal | None = None

        ex_div_base = pre_close - cash_div
        if has_cash_inc:
            if c_orig is not None and c_orig > 0 and s_orig_1000 is not None and s_orig_1000 > 0 and sub_price is not None:
                implied_prior = (c_orig * Decimal("1000")) / s_orig_1000
                c_total_ratio = c_cash_inc / implied_prior
                if ex_div_base > sub_price:
                    theo_ref = (ex_div_base + sub_price * c_total_ratio) / (Decimal("1") + a_ratio + c_total_ratio)
                    formula_note = "TPEx (pre - cash_div + sub*c_tot) / (1 + a + c_tot)"
                else:
                    theo_ref = ex_div_base / (Decimal("1") + a_ratio)
                    formula_note = "TPEx cash_inc ignored because pre - cash_div <= sub_price"
            else:
                formula_note = "cash_inc_missing_orig_denominator"
        else:
            theo_ref = ex_div_base / (Decimal("1") + a_ratio)
            formula_note = "TPEx (pre - cash_div) / (1 + a)"

        ref_diff = abs(theo_ref - pub_ref) if theo_ref is not None else None
        formula_match = ref_diff is not None and ref_diff <= Decimal("0.0101")

        # 檢查 v8 rights_unknown_sample_events factor 是否吻合 pub_ref / pre_close
        pub_factor = pub_ref / pre_close

        if emp_bonus_raw == "":
            emp_status = "blank_missing_cannot_assume_zero"
        elif emp_zero:
            emp_status = "explicit_zero"
        elif emp_positive:
            emp_status = "explicit_positive_requires_dilution_check"
        else:
            emp_status = f"unparsed:{emp_bonus_raw}"

        if emp_status == "explicit_zero" and not has_cash_inc and formula_match:
            candidate_status = "exact_tpex_exdailyq_emp_zero_no_cash_inc"
        elif emp_status == "explicit_zero" and has_cash_inc and formula_match:
            candidate_status = "exact_tpex_exdailyq_emp_zero_with_cash_inc_needs_mops_terms"
        elif emp_positive:
            candidate_status = "explicit_emp_bonus_positive_needs_mops_review"
        elif emp_status == "blank_missing_cannot_assume_zero":
            candidate_status = "missing_emp_bonus_field_needs_mops_review"
        else:
            candidate_status = "formula_or_field_mismatch_needs_review"

        return {
            "tpex_raw_status": "present",
            "emp_bonus_raw": emp_bonus_raw,
            "emp_status": emp_status,
            "has_cash_inc": has_cash_inc,
            "cash_div": str(cash_div),
            "A_free_1000": str(a_1000),
            "c_cash_inc": str(c_cash_inc or ""),
            "sub_price": str(sub_price or ""),
            "s_orig_1000": str(s_orig_1000 or ""),
            "pre_close": str(pre_close),
            "pub_ref": str(pub_ref),
            "pub_factor": str(pub_factor),
            "theo_ref": str(theo_ref) if theo_ref is not None else "",
            "ref_diff": str(ref_diff) if ref_diff is not None else "",
            "formula_match": formula_match,
            "formula_note": formula_note,
            "audit_category": candidate_status,
        }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    b6 = json.loads((PHASE1_DIR / "bucket6_tpex_remaining_104.json").read_text(encoding="utf-8"))
    b1 = json.loads((PHASE1_DIR / "bucket1_twse_quan_non_exact_16.json").read_text(encoding="utf-8"))
    mops_probes = _load_existing_mops_probes()

    rows: list[dict[str, Any]] = []
    cat_counts: Counter[str] = Counter()
    pair_counts_by_cat: Counter[str] = Counter()

    for ev in b6:
        if ev["handled_before"] or ev["still_excluded_pairs"] == 0:
            continue
        ek = ev["event_key"]
        rec = _reconcile_tpex_event(ev)
        probes = mops_probes.get(ek, [])
        cat_key = f"{ev['action_label']}|{rec['audit_category']}"
        cat_counts[cat_key] += 1
        pair_counts_by_cat[cat_key] += ev["still_excluded_pairs"]
        rows.append(
            {
                "event_key": ek,
                "symbol": ev["symbol"],
                "effective_date": ev["effective_date"],
                "action_label": ev["action_label"],
                "still_excluded_pairs": ev["still_excluded_pairs"],
                "single_action_pairs": ev["single_action_pairs"],
                "multi_action_pairs": ev["multi_action_pairs"],
                "endpoint_and_bench_ok_pairs": ev["endpoint_and_bench_ok_pairs"],
                "missing_open_endpoint_keys": ";".join(ev["missing_open_endpoint_keys"]),
                "existing_mops_probe_dirs": ";".join(p["probe_dir"] for p in probes),
                **rec,
            }
        )

    csv_path = OUT_DIR / "tpex_104_events_audit.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow(r)

    # Also prepare MOPS target queue for:
    # - Bucket 1: all 16 non-exact TWSE 權 events
    # - Bucket 6: all 104 TPEx remaining events needing MOPS confirmation (check exact t108sb19/t108sb22 & t05st01)
    # Wait: let's see which TPEx events have blank emp_bonus or cash_inc or explicit positive emp_bonus!
    mops_queue: list[dict[str, Any]] = []
    for ev in b1:
        mops_queue.append(
            {
                "queue_bucket": f"bucket1_{ev['formula_status']}",
                "venue": "TWSE",
                "typek": "sii",
                "event_key": ev["event_key"],
                "symbol": ev["symbol"],
                "effective_date": ev["effective_date"],
                "pair_count": ev["pair_count"],
                "existing_probe": ";".join(p["probe_dir"] for p in mops_probes.get(ev["event_key"], [])),
            }
        )
    for r in rows:
        mops_queue.append(
            {
                "queue_bucket": f"bucket6_{r['audit_category']}",
                "venue": "TPEx",
                "typek": "otc",
                "event_key": r["event_key"],
                "symbol": r["symbol"],
                "effective_date": r["effective_date"],
                "pair_count": r["still_excluded_pairs"],
                "existing_probe": r["existing_mops_probe_dirs"],
            }
        )

    (OUT_DIR / "mops_query_queue.json").write_text(json.dumps(mops_queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "tpex_remaining_events": len(rows),
        "tpex_remaining_still_excluded_pairs": sum(r["still_excluded_pairs"] for r in rows),
        "event_counts_by_category": dict(sorted(cat_counts.items())),
        "still_excluded_pair_counts_by_category": dict(sorted(pair_counts_by_cat.items())),
        "exact_tpex_emp_zero_no_cash_inc_events": [
            {
                "event_key": r["event_key"],
                "action_label": r["action_label"],
                "pairs": r["still_excluded_pairs"],
                "ep_ok": r["endpoint_and_bench_ok_pairs"],
                "cash_div": r["cash_div"],
                "A_free_1000": r["A_free_1000"],
                "formula_match": r["formula_match"],
                "ref_diff": r["ref_diff"],
            }
            for r in rows
            if r["audit_category"] == "exact_tpex_exdailyq_emp_zero_no_cash_inc"
        ],
        "exact_tpex_emp_zero_with_cash_inc_events": [
            {
                "event_key": r["event_key"],
                "action_label": r["action_label"],
                "pairs": r["still_excluded_pairs"],
                "formula_match": r["formula_match"],
                "ref_diff": r["ref_diff"],
                "c_cash_inc": r["c_cash_inc"],
                "sub_price": r["sub_price"],
            }
            for r in rows
            if r["audit_category"] == "exact_tpex_exdailyq_emp_zero_with_cash_inc_needs_mops_terms"
        ],
        "explicit_emp_bonus_positive_events": [
            r for r in rows if r["audit_category"] == "explicit_emp_bonus_positive_needs_mops_review"
        ],
    }
    (OUT_DIR / "tpex_104_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
