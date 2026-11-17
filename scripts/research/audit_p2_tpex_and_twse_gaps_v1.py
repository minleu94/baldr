"""P2 首輪缺口對帳與 71／73／76／81／1,037 稽核及 MOPS 既得證據盤點腳本（唯讀不改原包）。"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
import io
import json
from pathlib import Path
import re
from typing import Any
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
V6_ZIP = ROOT / "output/arena_rights_label_candidates_20261111_v6.zip"
V5_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
EVIDENCE_ZIP = ROOT / "output/arena_e0_e3_source_and_gap_evidence_20261111_v1.zip"
MOPS_WORK = ROOT / "output/arena_e0_e3_gap_audit_work_20261111_v1/mops_capture_v1"
OUT_JSON = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/p2_reconciliation_and_mops_audit.json"


def _iter_csv(zf: ZipFile, member: str) -> list[dict[str, str]]:
    with zf.open(member) as raw:
        return list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")))


def _strip_html(raw: bytes) -> str:
    txt = raw.decode("utf-8", errors="replace")
    txt = re.sub(r"<script.*?</script>", " ", txt, flags=re.S | re.I)
    txt = re.sub(r"<style.*?</style>", " ", txt, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt).replace("&nbsp;", " ")
    return " ".join(txt.split())


def main() -> int:
    with ZipFile(V6_ZIP) as v6:
        unres_rows = _iter_csv(v6, "unresolved_event_windows.csv")
        cov_rows = _iter_csv(v6, "event_coverage_summary.csv")
        cand_rows = _iter_csv(v6, "rights_label_candidates.csv")

    with ZipFile(EVIDENCE_ZIP) as evz:
        disp_rows = _iter_csv(evz, "dispositions/per_event_disposition_table.csv")

    # 1. Unresolved window-level exact counts (from v6/unresolved_event_windows.csv)
    unres_by_venue_blocker_pairs: Counter[tuple[str, str]] = Counter()
    unres_by_venue_blocker_events: dict[tuple[str, str], set[str]] = defaultdict(set)
    tpex_events_all: set[str] = set()
    twse_events_all: set[str] = set()
    tpex_76_pairs: Counter[str] = Counter()

    for r in unres_rows:
        src_id = r["source_event_id"].strip()
        venue = "TPEx" if src_id.startswith("tpex-exdailyq:") else "TWSE"
        blocker = r["resolution_blocker"].strip()
        ek = r["event_key"].strip()
        unres_by_venue_blocker_pairs[(venue, blocker)] += 1
        unres_by_venue_blocker_events[(venue, blocker)].add(ek)
        if venue == "TPEx":
            tpex_events_all.add(ek)
            if blocker == "tpex_missing_explicit_employee_stock_bonus_zero_proof":
                tpex_76_pairs[ek] += 1
        else:
            twse_events_all.add(ek)

    # 2. v6/event_coverage_summary.csv reconciliation (71/73/76/81/112)
    cov_by_ek = {r["event_key"].strip(): r for r in cov_rows}
    cov_tpex_rows = [
        r for r in cov_rows
        if "tpex" in r["bucket"].lower() or "tpex" in r["terms_event_state"].lower()
    ]
    cov_tpex_missing_emp_rows = [
        r for r in cov_rows if r["terms_event_state"].strip() == "tpex_missing_explicit_employee_stock_bonus_zero_proof"
    ]
    cov_extra_5_resolved = [
        r for r in cov_tpex_missing_emp_rows if int(r["remaining_blocked_pairs"]) == 0
    ]

    # Map candidate sample pairs by event_key in v6/rights_label_candidates.csv
    cand_pairs_by_ek: Counter[str] = Counter()
    cand_statuses_by_ek: dict[str, Counter[str]] = defaultdict(Counter)
    for r in cand_rows:
        for ek in [e.strip() for e in r["event_key"].split("|") if e.strip()]:
            cand_pairs_by_ek[ek] += 1
            cand_statuses_by_ek[ek][r["terms_event_state"].strip()] += 1

    extra_5_detail = []
    for r in cov_extra_5_resolved:
        ek = r["event_key"].strip()
        extra_5_detail.append({
            "event_key": ek,
            "terms_event_state": r["terms_event_state"],
            "already_in_v4_tpex_pure_bonus_pairs": int(r["already_in_v4_tpex_pure_bonus_pairs"]),
            "v6_net_new_pairs": int(r["v6_net_new_pairs"]),
            "v5_inherited_rows": int(r["v5_inherited_rows"]),
            "total_pairs_in_v8_rights_unknown": int(r["total_pairs_in_v8_rights_unknown"]),
            "remaining_blocked_pairs_in_cov": int(r["remaining_blocked_pairs"]),
            "v6_rights_candidate_pairs": cand_pairs_by_ek[ek],
            "candidate_terms_states": dict(cand_statuses_by_ek[ek]),
        })

    # Also check evidence_v1 dispositions/per_event_disposition_table.csv
    disp_tpex_blocked = [
        r for r in disp_rows
        if r.get("audit_bucket", "").startswith(("bucket6_tpex", "bucket9_tpex")) and int(r.get("pairs_remaining_blocked") or 0) > 0
    ]
    disp_tpex_missing_emp = [
        r for r in disp_tpex_blocked if r.get("blocker_reason") == "tpex_missing_explicit_employee_stock_bonus_zero_proof"
    ]

    # 3. Inspect existing t05st01_employee_comp_details.json & mops_exact_terms_results.json across the 76 TPEx events
    t05_details = json.loads((MOPS_WORK / "t05st01_employee_comp_details.json").read_text(encoding="utf-8"))
    t05_by_ek: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for n in t05_details["notices"]:
        t05_by_ek[n["event_key"]].append({
            "co_id": n["co_id"],
            "spoke_date": n["spoke_date"],
            "seq_no": n["seq_no"],
            "classification": n["classification"],
            "raw_path": n["raw_path"],
            "snippet": n["list_snippet"],
            "plain_text": n["plain_text"],
        })

    mops_res = json.loads((MOPS_WORK / "mops_exact_terms_results.json").read_text(encoding="utf-8"))
    mops_tpex_by_ek = {r["event_key"]: r for r in mops_res if r["venue"] == "TPEx"}

    # Check raw t05st01 list HTML for dividend / AGM / emp hits on the 76 events
    tpex_76_audit_rows = []
    status_buckets = Counter()
    pairs_by_bucket = Counter()
    for ek in sorted(tpex_76_pairs):
        pairs_cnt = tpex_76_pairs[ek]
        sym, eff = ek.split(":", 1)
        m = mops_tpex_by_ek.get(ek, {})
        md = m.get("matched_detail") or {}
        det_list = t05_by_ek.get(ek, [])
        t05_list_path = m.get("t05st01_list_path") or ""
        agm_div_titles: list[str] = []
        if t05_list_path and (MOPS_WORK / t05_list_path).is_file():
            raw_txt = _strip_html((MOPS_WORK / t05_list_path).read_bytes())
            for kw in ("股東常會重要決議", "股利", "盈餘", "員工酬勞", "員工紅利"):
                if kw in raw_txt:
                    agm_div_titles.append(kw)
        if det_list:
            cls_set = sorted({d["classification"] for d in det_list})
            bucket = f"has_t05_detail|{'+'.join(cls_set)}"
        elif md.get("parsed", {}).get("parsed_ok"):
            bucket = f"has_t108sb22_ex_date|no_t05_emp_hit"
        else:
            bucket = f"mops_t108_{m.get('match_status', 'absent')}|no_t05_emp_hit"
        status_buckets[bucket] += 1
        pairs_by_bucket[bucket] += pairs_cnt
        tpex_76_audit_rows.append({
            "event_key": ek,
            "symbol": sym,
            "effective_date": eff,
            "blocked_pairs": pairs_cnt,
            "t108_match_status": m.get("match_status", ""),
            "t05_details": [{"classification": d["classification"], "spoke_date": d["spoke_date"], "raw_path": d["raw_path"]} for d in det_list],
            "t05_list_keywords": agm_div_titles,
            "bucket": bucket,
        })

    # 4. Also summarize ALL blocked TWSE events in v6
    twse_blocked_summary = []
    for (venue, blocker), eks in sorted(unres_by_venue_blocker_events.items()):
        if venue != "TWSE":
            continue
        twse_blocked_summary.append({
            "blocker": blocker,
            "events": len(eks),
            "pairs": unres_by_venue_blocker_pairs[(venue, blocker)],
            "event_keys": sorted(eks),
        })

    out = {
        "v6_unresolved_summary": {
            "total_rows": len(unres_rows),
            "by_venue_and_blocker": [
                {
                    "venue": v,
                    "blocker": b,
                    "events": len(eks),
                    "pairs": unres_by_venue_blocker_pairs[(v, b)],
                }
                for (v, b), eks in sorted(unres_by_venue_blocker_events.items())
            ],
            "tpex_unique_blocked_events": len(tpex_events_all),
            "tpex_total_blocked_pairs": sum(v for (vn, _), v in unres_by_venue_blocker_pairs.items() if vn == "TPEx"),
            "twse_unique_blocked_events": len(twse_events_all),
            "twse_total_blocked_pairs": sum(v for (vn, _), v in unres_by_venue_blocker_pairs.items() if vn == "TWSE"),
        },
        "reconciliation_71_73_76_81_1037": {
            "v6_unresolved_missing_emp_events": len(tpex_76_pairs),
            "v6_unresolved_missing_emp_pairs": sum(tpex_76_pairs.values()),
            "v6_event_coverage_summary_tpex_total_rows": len(cov_tpex_rows),
            "v6_event_coverage_summary_missing_emp_rows": len(cov_tpex_missing_emp_rows),
            "evidence_v1_disp_tpex_blocked_events": len(disp_tpex_blocked),
            "evidence_v1_disp_tpex_missing_emp_events": len(disp_tpex_missing_emp),
            "extra_5_already_resolved_events_tagged_in_cov_summary": extra_5_detail,
            "four_v7_events_pair_sum": sum(
                x["already_in_v4_tpex_pure_bonus_pairs"] for x in extra_5_detail if x["event_key"] != "4123:2015-09-07"
            ),
            "five_extra_events_pair_sum": sum(x["already_in_v4_tpex_pure_bonus_pairs"] + x["v6_net_new_pairs"] for x in extra_5_detail),
            "tpex_all_blocked_events_by_blocker": {
                b: {"events": len(eks), "pairs": unres_by_venue_blocker_pairs[("TPEx", b)]}
                for (vn, b), eks in sorted(unres_by_venue_blocker_events.items())
                if vn == "TPEx"
            },
            "note": "雙重81對帳：(A) v6/unresolved_event_windows.csv 實際未解TPEx事件=76(missing_emp,1037組)+3(emp>0,24組)+1(underwater,20組)+1(4130缺參與股數,19組)=81事件(1100組)；(B) v6/event_coverage_summary.csv 中標註 terms_event_state=missing_emp 共76+5=81列，其中5件(4123[2]+6469[15]+6472×2[20+20]+6547[18]=75組；後4件即v7所稱73組)已於v4純配股候選覆蓋且remaining_blocked_pairs=0；71則是誤把該5件從未解76(而非81)重複扣除所致。",
        },
        "tpex_76_mops_breakdown": {
            "event_counts_by_bucket": dict(status_buckets),
            "pair_counts_by_bucket": dict(pairs_by_bucket),
            "events": tpex_76_audit_rows,
        },
        "twse_blocked_breakdown": twse_blocked_summary,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "tpex_76_mops_breakdown"}, ensure_ascii=False, indent=2))
    print("\ntpex_76_mops_breakdown events:", dict(status_buckets))
    print("tpex_76_mops_breakdown pairs:", dict(pairs_by_bucket))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
