"""從公開資訊觀測站 (MOPS) 官方端點擷取並核對 Bucket 1 (TWSE 16 非精確) 與 Bucket 6 (TPEx) 精確股數／條款／員工酬勞公告。

僅使用 `curl.exe` 查詢官方 `mopsov.twse.com.tw` (`ajax_t108sb19`, `ajax_t108sb22`, `ajax_t05st01`)，
保留完整原始 HTML 與 SHA-256，嚴格依 `除權/除息交易日` 與精確股數驗證條款；
對於缺乏員工紅利／酬勞證據或公告語意不明確者，不推定為 0，嚴格保留具體阻塞原因。
"""

from __future__ import annotations

from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
PHASE1_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "phase1_inventory"
TPEX_AUDIT_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "tpex_bucket6_audit_v1"
OUT_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "mops_capture_v1"
RAW_DIR = OUT_DIR / "raw"
JOURNAL_PATH = OUT_DIR / "capture_records.jsonl"

MOPS_T108_LIST = "https://mopsov.twse.com.tw/mops/web/ajax_t108sb19"
MOPS_T108_DETAIL = "https://mopsov.twse.com.tw/mops/web/ajax_t108sb22"
MOPS_T05_LIST = "https://mopsov.twse.com.tw/mops/web/ajax_t05st01"
TWT49U_BATCH_CSV = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "twt49u_detail_batch_v2" / "twt49u_detail_batch_v2_audit.csv"
MAX_NEW_EVENTS_PER_RUN = 25

ROC_DATE_RE = re.compile(r"(\d{2,3})年(\d{1,2})月(\d{1,2})日")
ROC_SLASH_RE = re.compile(r"(\d{2,3})/(\d{1,2})/(\d{1,2})")


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _strip_html(html: str) -> str:
    txt = re.sub(r"<script[^>]*>.*?</script>", " ", html, flags=re.S | re.I)
    txt = re.sub(r"<style[^>]*>.*?</style>", " ", txt, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = txt.replace("&nbsp;", " ")
    return " ".join(txt.split())


def _curl_post(url: str, body: str, referer: str) -> tuple[int, bytes, str | None]:
    for attempt in range(1, 4):
        try:
            res = subprocess.run(
                [
                    "curl.exe",
                    "-sS",
                    "--max-time",
                    "25",
                    "-H",
                    f"Referer: {referer}",
                    "-H",
                    "Content-Type: application/x-www-form-urlencoded; charset=UTF-8",
                    "-d",
                    body,
                    url,
                ],
                capture_output=True,
            )
            if res.returncode == 0 and len(res.stdout) > 200:
                return 200, res.stdout, None
            err = res.stderr.decode("utf-8", errors="replace") if res.stderr else f"rc={res.returncode},bytes={len(res.stdout)}"
            if attempt < 3:
                time.sleep(1.5 * attempt)
                continue
            return 0, res.stdout, err
        except Exception as exc:
            if attempt < 3:
                time.sleep(1.5 * attempt)
                continue
            return 0, b"", str(exc)
    return 0, b"", "unreachable"


def _curl_get(url: str, referer: str) -> tuple[int, bytes, str | None]:
    for attempt in range(1, 4):
        try:
            res = subprocess.run(
                ["curl.exe", "-sS", "--max-time", "25", "-H", f"Referer: {referer}", url],
                capture_output=True,
            )
            if res.returncode == 0 and len(res.stdout) > 200:
                return 200, res.stdout, None
            err = res.stderr.decode("utf-8", errors="replace") if res.stderr else f"rc={res.returncode}"
            if attempt < 3:
                time.sleep(1.5 * attempt)
                continue
            return 0, res.stdout, err
        except Exception as exc:
            if attempt < 3:
                time.sleep(1.5 * attempt)
                continue
            return 0, b"", str(exc)
    return 0, b"", "unreachable"


def _fetch_cached(rel_path: str, kind: str, url: str, body_or_none: str | None, referer: str) -> dict[str, Any]:
    p = RAW_DIR / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and p.stat().st_size > 200:
        b = p.read_bytes()
        return {"path": f"raw/{rel_path}", "sha256": _sha256_bytes(b), "bytes": len(b), "from_cache": True, "text": b.decode("utf-8", errors="replace")}
    if body_or_none is not None:
        code, b, err = _curl_post(url, body_or_none, referer)
    else:
        code, b, err = _curl_get(url, referer)
    p.write_bytes(b)
    rec = {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "url": url,
        "body": body_or_none or "",
        "http_status": code,
        "error": err,
        "path": f"raw/{rel_path}",
        "bytes": len(b),
        "sha256": _sha256_bytes(b),
    }
    with JOURNAL_PATH.open("a", encoding="utf-8") as jf:
        jf.write(json.dumps(rec, ensure_ascii=False) + "\n")
    time.sleep(0.35)
    return {"path": rec["path"], "sha256": rec["sha256"], "bytes": len(b), "from_cache": False, "text": b.decode("utf-8", errors="replace"), "error": err}


def _parse_t108sb19_items(html: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    # Match t108sb22_fm1 forms or DATE1/SEQ_NO/COMP buttons
    typek_m = re.search(r"name=['\"]?TYPEK['\"]?\s+value=['\"]([^'\"]*)['\"]", html, re.I)
    default_typek = typek_m.group(1) if typek_m else "sii"
    skind_m = re.search(r"name=['\"]?SKIND['\"]?\s+value=['\"]([^'\"]*)['\"]", html, re.I)
    default_skind = skind_m.group(1) if skind_m else "G"
    for tr in re.findall(r"<tr[^>]*class=['\"]?(?:even|odd)['\"]?[^>]*>(.*?)</tr>", html, re.S | re.I):
        m_btn = re.search(r"DATE1\.value=[\"'](\d+)[\"'].*?SEQ_NO\.value=[\"'](\d+)[\"'].*?COMP\.value=[\"']([^\"']+)[\"']", tr, re.S)
        if not m_btn:
            continue
        tds = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", td)).replace("&nbsp;", " ").strip() for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        items.append(
            {
                "ann_date_roc": tds[0] if len(tds) > 0 else "",
                "seq_no": m_btn.group(2),
                "date1": m_btn.group(1),
                "comp": m_btn.group(3),
                "title": tds[2] if len(tds) > 2 else "",
                "typek": default_typek,
                "skind": default_skind,
            }
        )
    return items


def _dec_num(s: str) -> Decimal | None:
    c = s.replace(",", "").strip()
    if not c:
        return None
    try:
        return Decimal(c)
    except InvalidOperation:
        return None


def _parse_t108sb22_detail(html: str) -> dict[str, Any]:
    txt = _strip_html(html)
    if "交易日" not in txt and "公告事項" not in txt:
        return {"parsed_ok": False, "plain_text_head": txt[:400]}

    def roc_to_iso(match_str: str | None) -> str:
        if not match_str:
            return ""
        m = ROC_DATE_RE.search(match_str)
        if not m:
            return ""
        return f"{int(m.group(1)) + 1911:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

    ex_trade_m = re.search(r"除權[／/]?除?息?交易日[：:]\s*(\d{2,3}年\d{1,2}月\d{1,2}日)", txt)
    if not ex_trade_m:
        ex_trade_m = re.search(r"(?:除權|除息)(?:（息）|\(息\))?交易日[：:]\s*(\d{2,3}年\d{1,2}月\d{1,2}日)", txt)
    rec_date_m = re.search(r"權利分派基準日[：:]\s*(\d{2,3}年\d{1,2}月\d{1,2}日)", txt)
    issued_m = re.search(r"已\s*發行\([^)]*\)[：:]\s*([\d,]+)\s*股", txt)
    part_m = re.search(r"可參與權利分派之(?:普通股|股數[^：:]*?計普通股)\s*([\d,]+)\s*股", txt)
    pref_part_m = re.search(r"可參與權利分派係包含普通股\s*([\d,]+)\s*股及特別股\s*([\d,]+)\s*股", txt)
    non_part_m = re.search(r"本公司(?:普通股)?計有\s*([\d,]+)\s*股不參與除權除息", txt)
    earn_cap_m = re.search(r"(?:不含員工紅利轉增資\)\s*)?盈餘轉增資[：:]\s*([\d,]+\.\d+|[\d,]+)\s*股", txt)
    cap_res_m = re.search(r"法定盈餘公積、資本公積轉增資[：:]\s*([\d,]+\.\d+|[\d,]+)\s*股", txt)
    emp_bonus_m = re.search(r"員工(?:紅利|酬勞)轉增資[：:]\s*([\d,]+\.\d+|[\d,]+)\s*股", txt)
    cash_inc_m = re.search(r"[\(（]有償[\)）]現金增資：[^：:]*?[：:]\s*([\d,]+)\s*股[，,]\s*每股認購金額[：:]\s*([\d,.]*)\s*元/股", txt)
    orig_sub_m = re.search(r"c\.原股東認購[：:]\s*([\d,]+)\s*股", txt)
    free_earn_1000_m = re.search(r"無償配發盈餘轉增資\s*([\d,.]+)\s*股", txt)
    free_res_1000_m = re.search(r"無償配發法定盈餘公積、資本公積轉增資\s*([\d,.]+)\s*股", txt)
    sub_1000_m = re.search(r"每壹仟股以每股新台幣\s*([\d,.]+)\s*元認購[^股]*?([\d,.]+)\s*股", txt)
    cash_div_m = re.search(r"※除息--普通股：每壹股配發現金\(?股利\)?\s*([\d,.]*)\s*元", txt)

    issued_shares = _dec_num(issued_m.group(1)) if issued_m else None
    part_shares = _dec_num(part_m.group(1)) if part_m else None
    pref_shares = _dec_num(pref_part_m.group(2)) if pref_part_m else None
    non_part = _dec_num(non_part_m.group(1)) if non_part_m else None
    if part_shares is None and issued_shares is not None and non_part is not None:
        part_shares = issued_shares - non_part

    return {
        "parsed_ok": True,
        "ex_trade_date": roc_to_iso(ex_trade_m.group(1)) if ex_trade_m else "",
        "record_date": roc_to_iso(rec_date_m.group(1)) if rec_date_m else "",
        "issued_shares": str(issued_shares) if issued_shares is not None else "",
        "non_participating_shares": str(non_part) if non_part is not None else "",
        "participating_shares": str(part_shares) if part_shares is not None else "",
        "preferred_participating_shares": str(pref_shares) if pref_shares is not None else "",
        "earnings_cap_shares": earn_cap_m.group(1).replace(",", "") if earn_cap_m else "",
        "cap_reserve_shares": cap_res_m.group(1).replace(",", "") if cap_res_m else "",
        "emp_bonus_cap_shares": emp_bonus_m.group(1).replace(",", "") if emp_bonus_m else "",
        "cash_increase_shares": cash_inc_m.group(1).replace(",", "") if cash_inc_m else "",
        "cash_increase_sub_price": cash_inc_m.group(2).replace(",", "") if cash_inc_m else "",
        "orig_holder_sub_shares": orig_sub_m.group(1).replace(",", "") if orig_sub_m else "",
        "free_earn_per_1000": free_earn_1000_m.group(1).replace(",", "") if free_earn_1000_m else "",
        "free_res_per_1000": free_res_1000_m.group(1).replace(",", "") if free_res_1000_m else "",
        "sub_price_in_rights_sec": sub_1000_m.group(1).replace(",", "") if sub_1000_m else "",
        "sub_per_1000": sub_1000_m.group(2).replace(",", "") if sub_1000_m else "",
        "cash_div_per_share": cash_div_m.group(1).replace(",", "") if cash_div_m else "",
        "plain_text_excerpt": txt[:2500],
    }


def _parse_t05st01_employee_comp_hits(html: str) -> list[dict[str, str]]:
    txt_rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I):
        plain = _strip_html(tr)
        if any(k in plain for k in ("員工酬勞", "員工紅利", "不提撥", "轉增資", "除權", "基準日", "現金增資", "反稀釋")):
            m_btn = re.search(r"spoke_time\.value=['\"](\d+)['\"].*?spoke_date\.value=['\"](\d+)['\"].*?seq_no\.value=['\"](\d+)['\"]", tr, re.S)
            if not m_btn:
                m_btn = re.search(r"seq_no\.value=['\"](\d+)['\"].*?spoke_time\.value=['\"](\d+)['\"].*?spoke_date\.value=['\"](\d+)['\"]", tr, re.S)
                if m_btn:
                    seq, stime, sdate = m_btn.group(1), m_btn.group(2), m_btn.group(3)
                else:
                    seq, stime, sdate = "", "", ""
            else:
                stime, sdate, seq = m_btn.group(1), m_btn.group(2), m_btn.group(3)
            txt_rows.append({"spoke_date": sdate, "spoke_time": stime, "seq_no": seq, "snippet": plain[:240]})
    return txt_rows


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    b1 = json.loads((PHASE1_DIR / "bucket1_twse_quan_non_exact_16.json").read_text(encoding="utf-8"))
    b6_all = json.loads((PHASE1_DIR / "bucket6_tpex_remaining_104.json").read_text(encoding="utf-8"))
    b6_tpex = [ev for ev in b6_all if not ev["handled_before"] and ev["still_excluded_pairs"] > 0]

    # Build target event list: Bucket 1 (16 TWSE) + Bucket 6 TPEx (104 remaining) + Bucket 9 (3 TPEx: 3260/4123/5263)
    b6_extra_3 = [
        ev for ev in b6_all if ev["event_key"] in ("3260:2014-08-29", "4123:2014-08-11", "5263:2014-08-12")
    ]

    b4_non_exact: list[dict[str, Any]] = []
    b5_non_exact: list[dict[str, Any]] = []
    if TWT49U_BATCH_CSV.exists():
        with TWT49U_BATCH_CSV.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r["bucket"] == "bucket4_baseline_keyless_quan" and r["formula_status"] != "exact_reconciled":
                    b4_non_exact.append(
                        {
                            "event_key": r["event_key"],
                            "symbol": r["symbol"],
                            "effective_date": r["effective_date"],
                            "formula_status": r["formula_status"],
                        }
                    )
                elif r["bucket"] == "bucket5_twse_quanxi" and r["formula_status"] in (
                    "reconciled_within_detail_1dp_display_rounding_needs_exact_notice",
                    "formula_mismatch_requires_issuer_review",
                ):
                    b5_non_exact.append(
                        {
                            "event_key": r["event_key"],
                            "symbol": r["symbol"],
                            "effective_date": r["effective_date"],
                            "formula_status": r["formula_status"],
                        }
                    )

    events_to_query: list[dict[str, Any]] = []
    for ev in b1:
        events_to_query.append({"group": "bucket1_twse_quan_non_exact", "venue": "TWSE", "typek": "sii", **ev})
    for ev in b4_non_exact:
        events_to_query.append({"group": "bucket4_baseline_keyless_non_exact", "venue": "TWSE", "typek": "sii", **ev})
    for ev in b5_non_exact:
        events_to_query.append({"group": "bucket5_twse_quanxi_non_exact", "venue": "TWSE", "typek": "sii", **ev})
    for ev in b6_tpex:
        events_to_query.append({"group": "bucket6_tpex_remaining", "venue": "TPEx", "typek": "otc", **ev})
    for ev in b6_extra_3:
        events_to_query.append({"group": "bucket9_3_tpex_rows", "venue": "TPEx", "typek": "otc", **ev})

    print(
        f"MOPS 查核總事件數: {len(events_to_query)} "
        f"(Bucket 1={len(b1)}, Bucket 4 non-exact={len(b4_non_exact)}, Bucket 5 non-exact={len(b5_non_exact)}, Bucket 6={len(b6_tpex)}, Bucket 9 3={len(b6_extra_3)})"
    )

    results: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    new_live_events = 0

    for idx, ev in enumerate(events_to_query, 1):
        sym = ev["symbol"]
        eff = ev["effective_date"]
        roc_year = int(eff[:4]) - 1911
        typek = ev["typek"]
        need_t05 = ev["group"] in ("bucket1_twse_quan_non_exact", "bucket6_tpex_remaining", "bucket9_3_tpex_rows")
        l_path_check = RAW_DIR / f"t108sb19/{sym}_roc{roc_year}_{typek}.html"
        t05_path_check = RAW_DIR / f"t05st01/{sym}_roc{roc_year}.html"
        needs_live = (not l_path_check.exists()) or (need_t05 and not t05_path_check.exists())
        if needs_live and new_live_events >= MAX_NEW_EVENTS_PER_RUN:
            status_counts[f"{ev['group']}|deferred_to_next_batch"] += 1
            continue
        if needs_live:
            new_live_events += 1

        # 1. Fetch ajax_t108sb19 list for (sym, roc_year)
        l_rel = f"t108sb19/{sym}_roc{roc_year}_{typek}.html"
        l_body = f"encodeURIComponent=1&run=Y&step=1&TYPEK={typek}&YEAR={roc_year}&CO_ID={sym}&MONTH=all&isnew=false&firstin=1"
        l_res = _fetch_cached(l_rel, "t108sb19_list", MOPS_T108_LIST, l_body, "https://mopsov.twse.com.tw/mops/web/t108sb19")
        list_items = _parse_t108sb19_items(l_res["text"])

        # Fetch EVERY t108sb22 detail in that symbol-year; if none or not matched and Jan date, check roc_year - 1; also check alternate TYPEK if empty
        if not list_items:
            alt_typek = "otc" if typek == "sii" else "sii"
            l_rel_alt = f"t108sb19/{sym}_roc{roc_year}_{alt_typek}.html"
            l_body_alt = f"encodeURIComponent=1&run=Y&step=1&TYPEK={alt_typek}&YEAR={roc_year}&CO_ID={sym}&MONTH=all&isnew=false&firstin=1"
            l_res_alt = _fetch_cached(l_rel_alt, "t108sb19_list_alt", MOPS_T108_LIST, l_body_alt, "https://mopsov.twse.com.tw/mops/web/t108sb19")
            alt_items = _parse_t108sb19_items(l_res_alt["text"])
            if alt_items:
                list_items = alt_items
                l_res = l_res_alt
        if not list_items or eff[5:7] == "01":
            prev_year = roc_year - 1
            l_rel_p = f"t108sb19/{sym}_roc{prev_year}_{typek}.html"
            l_body_p = f"encodeURIComponent=1&run=Y&step=1&TYPEK={typek}&YEAR={prev_year}&CO_ID={sym}&MONTH=all&isnew=false&firstin=1"
            l_res_p = _fetch_cached(l_rel_p, "t108sb19_list_prev", MOPS_T108_LIST, l_body_p, "https://mopsov.twse.com.tw/mops/web/t108sb19")
            prev_items = _parse_t108sb19_items(l_res_p["text"])
            if prev_items:
                list_items = list_items + prev_items

        matched_details = []
        all_parsed_details = []
        for it in list_items:
            d_rel = f"t108sb22/{sym}_{it['date1']}_seq{it['seq_no']}_{it['typek']}.html"
            d_body = (
                f"encodeURIComponent=1&firstin=true&colorchg=&TYPEK={it['typek']}&isnew=false&id="
                f"&DATE1={it['date1']}&SEQ_NO={it['seq_no']}&COMP={it['comp']}&kind=&SKIND={it['skind']}&step=2"
            )
            d_res = _fetch_cached(d_rel, "t108sb22_detail", MOPS_T108_DETAIL, d_body, "https://mopsov.twse.com.tw/mops/web/t108sb19")
            parsed = _parse_t108sb22_detail(d_res["text"])
            detail_entry = {**it, "path": d_res["path"], "sha256": d_res["sha256"], "parsed": parsed}
            all_parsed_details.append(detail_entry)
            if parsed.get("ex_trade_date") == eff:
                matched_details.append(detail_entry)
        # Prefer common-stock notices over preferred-stock-only notices when sharing ex_trade_date,
        # and prefer notices with non-blank cash_inc_sub_price or non-zero stock allotment.
        def _detail_rank(d: dict[str, Any]) -> tuple[int, int, int, str]:
            title = d.get("title", "")
            is_pref_only = 1 if ("特別股" in title and "普通股" not in title) else 0
            p = d.get("parsed", {})
            has_stock_or_inc = 1 if (
                (p.get("earnings_cap_shares") and p.get("earnings_cap_shares") != "0")
                or (p.get("cap_reserve_shares") and p.get("cap_reserve_shares") != "0")
                or (p.get("cash_increase_shares") and p.get("cash_increase_shares") != "0")
            ) else 0
            has_subp = 1 if p.get("cash_increase_sub_price") else 0
            return (1 - is_pref_only, has_stock_or_inc, has_subp, d.get("date1", ""))

        matched_detail = max(matched_details, key=_detail_rank) if matched_details else None

        # 2. Fetch t05st01 list only for groups needing employee-comp corroboration or cached
        t05_rel = f"t05st01/{sym}_roc{roc_year}.html"
        if need_t05 or (RAW_DIR / t05_rel).exists():
            t05_url = (
                f"{MOPS_T05_LIST}?TYPEK=all&co_id={sym}&encodeURIComponent=1&firstin=1&inpuType=co_id&off=1&step=1&year={roc_year}"
            )
            t05_res = _fetch_cached(t05_rel, "t05st01_list", t05_url, None, "https://mopsov.twse.com.tw/mops/web/t05st01")
            t05_hits = _parse_t05st01_employee_comp_hits(t05_res["text"])
            t05_path_str, t05_sha_str = t05_res["path"], t05_res["sha256"]
        else:
            t05_hits = []
            t05_path_str, t05_sha_str = "", ""

        match_status = "matched_exact_ex_trade_date" if matched_detail else ("no_t108sb19_items" if not list_items else "t108_items_present_date_not_matched")
        status_counts[f"{ev['group']}|{match_status}"] += 1

        results.append(
            {
                "group": ev["group"],
                "event_key": ev["event_key"],
                "venue": ev["venue"],
                "symbol": sym,
                "effective_date": eff,
                "roc_year": roc_year,
                "t108_list_path": l_res["path"],
                "t108_list_sha256": l_res["sha256"],
                "t108_item_count": len(list_items),
                "match_status": match_status,
                "matched_detail": matched_detail,
                "all_year_details_summary": [
                    {
                        "date1": x["date1"],
                        "seq_no": x["seq_no"],
                        "title": x["title"],
                        "ex_trade_date": x["parsed"].get("ex_trade_date", ""),
                        "path": x["path"],
                        "sha256": x["sha256"],
                    }
                    for x in all_parsed_details
                ],
                "t05st01_list_path": t05_path_str,
                "t05st01_list_sha256": t05_sha_str,
                "t05st01_keyword_hits": t05_hits,
            }
        )

        if idx % 15 == 0 or idx == len(events_to_query):
            print(f"MOPS 進度 {idx}/{len(events_to_query)} ...")

    (OUT_DIR / "mops_exact_terms_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_events": len(results),
        "status_counts": dict(sorted(status_counts.items())),
    }
    (OUT_DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("完成 MOPS 查核! 摘要：")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
