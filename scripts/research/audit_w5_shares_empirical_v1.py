"""W5 歷史股數與市值重建方法之全市場／Top-150 實證稽核腳本（唯讀不產包）。"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
import csv
from decimal import Decimal, InvalidOperation
import gzip
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
E5_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
V12_ZIP = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
W5_SRC_ZIP = ROOT / "output/arena_w5_historical_shares_sources_20261111_v1/arena_w5_historical_shares_sources_v1.zip"
TWSE_PAR_GZ = ROOT / "output/arena_twse_action_type_gap_sources_2014_20261108_v2/twse_action_type_reference_candidates.csv.gz"
TPEX_PAR_CSV = ROOT / "output/ml_arena_tpex_par_value_event_windows_20261109_v1/tpex_par_value_exact_event_candidates.csv"
OUT_JSON = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/w5_shares_empirical_audit.json"


def _parse_par_twd(text: str) -> Decimal | None:
    s = (text or "").strip()
    m = re.search(r"新台幣\s*([0-9]+(?:\.[0-9]+)?)\s*元", s)
    if m:
        return Decimal(m.group(1))
    return None


def main() -> int:
    # 1. Top-150 symbol-date universe & v8 venue hints
    top_syms: Counter[str] = Counter()
    top_venue_hints: dict[str, Counter[str]] = defaultdict(Counter)
    top_pairs: dict[str, set[str]] = defaultdict(set)
    with ZipFile(V8_ZIP) as v8:
        with gzip.GzipFile(fileobj=v8.open("arena_liquid150_full_candidate_matrix.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                sym = row["symbol"].strip()
                day = row["decision_date"].strip()
                top_syms[sym] += 1
                top_pairs[sym].add(day)
                v = row["issuer_identity_venue_at_decision_candidate"].strip() or row["issuer_identity_current_roster_market"].strip()
                if v:
                    top_venue_hints[sym][v] += 1

    # 2. Load W5 sources
    with ZipFile(W5_SRC_ZIP) as w5:
        t187l = {r["公司代號"].strip(): r for r in json.loads(w5.read("raw/twse_t187ap03_L.json").decode("utf-8")) if r.get("公司代號")}
        t187o = {r["SecuritiesCompanyCode"].strip(): r for r in json.loads(w5.read("raw/tpex_mopsfin_t187ap03_O.json").decode("utf-8")) if r.get("SecuritiesCompanyCode")}

        mops_rows_by_sym: dict[str, list[dict[str, str]]] = defaultdict(list)
        with gzip.GzipFile(fileobj=w5.open("normalized/mops_t163sb05_quarterly_capital.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                mops_rows_by_sym[row["symbol"].strip()].append(row)

        tpex_q_by_sym: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
        with gzip.GzipFile(fileobj=w5.open("normalized/tpex_monthend_issued_shares.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                tpex_q_by_sym[row["symbol"].strip()].append((row["quote_date"].strip(), int(row["issued_shares"]), row["close_raw"].strip()))
        for sym in tpex_q_by_sym:
            tpex_q_by_sym[sym].sort()

    # 3. Par value events (TWSE + TPEx)
    twse_par_events: dict[str, list[tuple[str, Decimal]]] = defaultdict(list)
    with gzip.GzipFile(fileobj=TWSE_PAR_GZ.open("rb"), mode="rb") as gz:
        for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
            if row["event_type"] == "common_stock_par_value_change":
                twse_par_events[row["symbol"].strip()].append((row["event_date"].strip(), Decimal(row["price_scale_ratio_candidate"])))
    tpex_par_events: dict[str, list[tuple[str, Decimal, Decimal]]] = defaultdict(list)
    with TPEX_PAR_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            tpex_par_events[row["symbol"].strip()].append(
                (row["event_date"].strip(), Decimal(row["par_value_before"]), Decimal(row["par_value_after"]))
            )

    # 4. Inspect non-10 par, preferred shares, ETFs, missing-from-t187 in Top-150
    non10_par_top = []
    pref_top = []
    missing_t187_top = []
    etf_top = []
    for sym in sorted(top_syms):
        if sym.startswith("00"):
            etf_top.append({"symbol": sym, "rows": top_syms[sym]})
            continue
        rec_l = t187l.get(sym)
        rec_o = t187o.get(sym)
        par_str = ""
        pref = 0
        src_r = ""
        if rec_l:
            src_r = "L"
            par_str = rec_l.get("普通股每股面額", "").strip()
            pref = int((rec_l.get("特別股") or "0").replace(",", "") or 0)
        elif rec_o:
            src_r = "O"
            par_str = rec_o.get("ParValueOfCommonStock", "").strip()
            pref = int((rec_o.get("PreferredStock.shares") or "0").replace(",", "") or 0)
        else:
            missing_t187_top.append({
                "symbol": sym,
                "rows": top_syms[sym],
                "mops_quarters": len(mops_rows_by_sym.get(sym, [])),
                "tpex_quotes": len(tpex_q_by_sym.get(sym, [])),
                "venue_hints": dict(top_venue_hints[sym]),
            })
            continue
        par_dec = _parse_par_twd(par_str)
        if par_dec is None or par_dec != Decimal("10"):
            non10_par_top.append({
                "symbol": sym,
                "roster": src_r,
                "rows": top_syms[sym],
                "par_str": par_str,
                "par_dec": str(par_dec) if par_dec is not None else None,
                "twse_par_events": [(d, str(r)) for d, r in twse_par_events.get(sym, [])],
                "tpex_par_events": [(d, str(b), str(a)) for d, b, a in tpex_par_events.get(sym, [])],
            })
        if pref > 0:
            pref_top.append({"symbol": sym, "roster": src_r, "rows": top_syms[sym], "pref_shares": pref})

    # Helper to compute par value at historical date as_of_date cleanly (backward from t187 par using par events)
    def historical_par(sym: str, as_of: str) -> Decimal | None:
        rec_l = t187l.get(sym)
        rec_o = t187o.get(sym)
        cur_par = _parse_par_twd((rec_l.get("普通股每股面額") if rec_l else rec_o.get("ParValueOfCommonStock")) if (rec_l or rec_o) else "")
        if cur_par is None:
            return None
        # Apply events strictly AFTER as_of backwards
        par = cur_par
        for ev_date, ratio in sorted(twse_par_events.get(sym, []), reverse=True):
            if ev_date > as_of:
                par = par / ratio
        for ev_date, p_before, p_after in sorted(tpex_par_events.get(sym, []), reverse=True):
            if ev_date > as_of:
                # verify chain
                par = p_before if par == p_after else (par * p_before / p_after)
        return par

    # 5. Empirically benchmark MOPS capital/par vs owner_equity/nav_per_share against TPEx official dailyQuotes issued_shares
    cap_err_bins = Counter()
    nav_err_bins = Counter()
    cap_outliers = []
    nav_outliers = []
    for sym, quotes in tpex_q_by_sym.items():
        if sym.startswith("00") or sym not in mops_rows_by_sym:
            continue
        q_dates = [q[0] for q in quotes]
        q_shares = [q[1] for q in quotes]
        for mr in mops_rows_by_sym[sym]:
            if mr["market"] != "tpex":
                continue
            as_of = mr["as_of_date"]
            # Find closest TPEx quote date >= as_of and <= as_of + 7 days (month-end around quarter-end)
            idx = bisect_right(q_dates, as_of) - 1
            if idx < 0:
                idx = 0
            # Actually check both idx (<= as_of) and idx+1 (>= as_of), pick nearest calendar match within 5 days
            best_sh = None
            for cand_i in (idx, idx + 1):
                if 0 <= cand_i < len(q_dates):
                    qd = q_dates[cand_i]
                    if qd[:7] == as_of[:7]:
                        best_sh = q_shares[cand_i]
                        best_qd = qd
                        break
            if best_sh is None or best_sh <= 0:
                continue
            par = historical_par(sym, as_of)
            cap = int(mr["capital_stock_twd"]) if mr["capital_stock_twd"].lstrip("-").isdigit() else None
            if cap and par and par > 0:
                est_cap = Decimal(cap) / par
                rel = abs(est_cap - Decimal(best_sh)) / Decimal(best_sh)
                if rel <= Decimal("0.005"):
                    cap_err_bins["<=0.5%"] += 1
                elif rel <= Decimal("0.02"):
                    cap_err_bins["0.5%-2%"] += 1
                elif rel <= Decimal("0.05"):
                    cap_err_bins["2%-5%"] += 1
                else:
                    cap_err_bins[">5%"] += 1
                    if len(cap_outliers) < 25 and sym in top_syms:
                        cap_outliers.append({"symbol": sym, "period": mr["period"], "as_of": as_of, "qd": best_qd, "official": best_sh, "est_cap": str(int(est_cap)), "par": str(par)})
            eq = int(mr["owner_equity_twd"]) if mr["owner_equity_twd"].lstrip("-").isdigit() else None
            try:
                nav = Decimal(mr["nav_per_share"]) if mr["nav_per_share"] else None
            except InvalidOperation:
                nav = None
            if eq and nav and nav > 0:
                est_nav = Decimal(eq) / nav
                rel = abs(est_nav - Decimal(best_sh)) / Decimal(best_sh)
                if rel <= Decimal("0.005"):
                    nav_err_bins["<=0.5%"] += 1
                elif rel <= Decimal("0.02"):
                    nav_err_bins["0.5%-2%"] += 1
                elif rel <= Decimal("0.05"):
                    nav_err_bins["2%-5%"] += 1
                else:
                    nav_err_bins[">5%"] += 1
                    if len(nav_outliers) < 25 and sym in top_syms:
                        nav_outliers.append({"symbol": sym, "period": mr["period"], "as_of": as_of, "qd": best_qd, "official": best_sh, "est_nav": str(int(est_nav)), "eq": eq, "nav": str(nav)})

    # 6. Empirically benchmark 2026-Q2 MOPS vs twse_t187ap03_L on ALL TWSE stocks!
    twse_2026q2_cap_bins = Counter()
    twse_2026q2_nav_bins = Counter()
    twse_outliers = []
    for sym, mlist in mops_rows_by_sym.items():
        if sym not in t187l:
            continue
        rec = t187l[sym]
        official_str = (rec.get("已發行普通股數或TDR原股發行股數") or "").replace(",", "").strip()
        if not official_str.isdigit():
            continue
        official = int(official_str)
        if official <= 0:
            continue
        q2 = [r for r in mlist if r["period"] == "2026-Q2" and r["market"] == "twse"]
        if not q2:
            continue
        mr = q2[0]
        par = historical_par(sym, mr["as_of_date"])
        cap = int(mr["capital_stock_twd"]) if mr["capital_stock_twd"].lstrip("-").isdigit() else None
        eq = int(mr["owner_equity_twd"]) if mr["owner_equity_twd"].lstrip("-").isdigit() else None
        try:
            nav = Decimal(mr["nav_per_share"]) if mr["nav_per_share"] else None
        except InvalidOperation:
            nav = None
        if cap and par and par > 0:
            est = Decimal(cap) / par
            rel = abs(est - Decimal(official)) / Decimal(official)
            b = "<=0.5%" if rel <= Decimal("0.005") else ("0.5%-2%" if rel <= Decimal("0.02") else ("2%-5%" if rel <= Decimal("0.05") else ">5%"))
            twse_2026q2_cap_bins[b] += 1
            if rel > Decimal("0.02") and sym in top_syms:
                twse_outliers.append({"kind": "cap", "symbol": sym, "official": official, "est": int(est), "par": str(par), "pref": rec.get("特別股", ""), "par_str": rec.get("普通股每股面額", "")})
        if eq and nav and nav > 0:
            est = Decimal(eq) / nav
            rel = abs(est - Decimal(official)) / Decimal(official)
            b = "<=0.5%" if rel <= Decimal("0.005") else ("0.5%-2%" if rel <= Decimal("0.02") else ("2%-5%" if rel <= Decimal("0.05") else ">5%"))
            twse_2026q2_nav_bins[b] += 1
            if rel > Decimal("0.02") and sym in top_syms:
                twse_outliers.append({"kind": "nav", "symbol": sym, "official": official, "est": int(est), "nav": str(nav), "eq": eq, "pref": rec.get("特別股", "")})

    # 7. Check raw close coverage in v12 daily_prices_raw for Top-150 pairs
    top_missing_close = 0
    top_found_close = 0
    with ZipFile(V12_ZIP) as v12:
        rz = ZipFile(v12.open("raw/observed_population_inputs_v2.zip"))
        with gzip.GzipFile(fileobj=rz.open("daily_prices_raw.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                sym = row["證券代號"].strip()
                if sym not in top_pairs:
                    continue
                d_raw = row["日期"].strip()
                day = f"{d_raw[:4]}-{d_raw[4:6]}-{d_raw[6:8]}"
                if day in top_pairs[sym]:
                    cls = row["收盤價"].replace(",", "").strip()
                    if cls in {"", "--", "---", "-"}:
                        top_missing_close += 1
                    else:
                        top_found_close += 1

    out = {
        "top150_unique_symbols": len(top_syms),
        "top150_total_rows": sum(top_syms.values()),
        "top150_close_raw_found": top_found_close,
        "top150_close_raw_missing": top_missing_close,
        "top150_etfs": etf_top,
        "top150_non10_par_symbols": non10_par_top,
        "top150_preferred_stock_symbols": pref_top,
        "top150_missing_from_t187_rosters": missing_t187_top,
        "tpex_validation_capital_div_par_vs_dailyquotes": dict(cap_err_bins),
        "tpex_validation_equity_div_nav_vs_dailyquotes": dict(nav_err_bins),
        "tpex_cap_outliers_top150_sample": cap_outliers,
        "tpex_nav_outliers_top150_sample": nav_outliers,
        "twse_2026q2_capital_div_par_vs_t187L": dict(twse_2026q2_cap_bins),
        "twse_2026q2_equity_div_nav_vs_t187L": dict(twse_2026q2_nav_bins),
        "twse_2026q2_outliers_top150": twse_outliers,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
