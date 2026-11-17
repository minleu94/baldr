#!/usr/bin/env python3
"""
建置 W4 寬候選池與 Top-150 核心因果因子 2024 補丁與增量補充包 v2（全面對齊 E0–E3 v7）：
output/ml_arena_w4_universe_core_factors_2024_increment_20261111_v2/arena_w4_universe_core_factors_2024_increment_v2.zip

嚴格遵守：
1. 完整保留不可變基線 W4 v1（5,293,734 寬池列 / 453,450 Top-150 列 / 3,073 每日摘要）與 W4 增量 v1。
2. 先以修復後全市場日行情（含官方 8 日 8,115 列）＋ v12 行動因子，於乾淨前後窗（2023-10-16..2023-12-29 及 2024-05-03..2024-05-31）與 W4 v1 寬池表及 Top-150 表逐列比對全數 30 欄，確認 0 誤差後才產出 v2。
3. 為何覆蓋 `2024-01-02..2024-05-02`（77 日 / 11,550 列）？
   - 2024-01-02..2024-01-23（16 日 / 2,400 列）：淘汰 v8 僅上櫃 1,866 列（載入 `w4_removed_v1_top150_sample_ids.csv.gz`），改以 E0–E3 v7 重建後之全市場 Top-150 名單與因子覆蓋/補回。
   - 2024-01-24..2024-04-16（50 日 / 7,500 列）：補回 50 日 Top-150 核心 18 因子。
   - 2024-04-17..2024-05-02（11 日 / 1,650 列）：因 `ret60_adj_bp`（61 個收盤價 `[T-60..T]`）於 2024-05-02 仍回看至上櫃缺口 `2024-01-24`，同步覆蓋更新 W4 Top-150 於 `2024-04-17..2024-05-02` 期間所有受影響之 60 日上櫃因子列；`2024-05-03` 起已驗證 0 誤差。
4. 隨附 `w4_e0_e3_v7_top150_membership.csv.gz`（77 日 × 150 = 11,550 列排位表），並維持 `in_v8_top150` 對 v8 名單字面誠實。
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict, deque
import csv
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
RESEARCH_DIR = ROOT / "scripts" / "research"
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

import build_historical_arena_research_dataset as v9


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


v10 = _load_mod("arena_v10_for_w4v2", RESEARCH_DIR / "build_arena_observed_population_matrix_v10.py")
w4v1 = _load_mod("arena_w4v1_schema_for_w4v2", RESEARCH_DIR / "build_arena_w4_universe_core_factors_v1.py")

V12_ZIP = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
W4_V1_ZIP = ROOT / "output/ml_arena_w4_universe_core_factors_20261111_v1/arena_w4_universe_core_factors_v1.zip"
E0_E3_V7_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip"
E0_E3_V7_SHA = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip.sha256"
RECOVERY_V2_DIR = ROOT / "output/ml_arena_2024_full_affected_recovery_v2"
REBUILT_76_GZ = RECOVERY_V2_DIR / "rebuilt_76days_top150_matrix.csv.gz"
RECOVERED_BARS_GZ = ROOT / "output/ml_arena_2024_50days_recovery_v1/recovered_broad_daily_bars_20230501_20240831.csv.gz"

OUT_DIR = ROOT / "output/ml_arena_w4_universe_core_factors_2024_increment_20261111_v2"
OUT_ZIP = OUT_DIR / "arena_w4_universe_core_factors_2024_increment_v2.zip"

PATCH_START = "2024-01-02"
PATCH_END = "2024-05-02"
RETURN_SCALE = 10**10


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    if OUT_ZIP.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUT_ZIP}")
    e7_sha = sha256_file(E0_E3_V7_ZIP)
    assert e7_sha == E0_E3_V7_SHA.read_text(encoding="ascii").strip().split()[0], "e7_sha_mismatch"

    print("Step C2.1: Loading E0-E3 v7 Top-150 spans (77 days: 2024-01-02..2024-05-02) & W4 v1...")
    v7_rank_by_sid: dict[str, str] = {}
    with gzip.open(REBUILT_76_GZ, "rt", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            v7_rank_by_sid[r["sample_id"]] = r["liquidity_rank20_amount"]
    assert len(v7_rank_by_sid) == 11400

    # Add 2024-05-02 Top-150 ranks directly from E0-E3 v7 model matrix
    v7_sids_all: set[str] = set()
    may02_cands: list[tuple[int, str, str]] = []
    with ZipFile(E0_E3_V7_ZIP) as e7:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(e7.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig")):
            sid = r["sample_id"]
            v7_sids_all.add(sid)
            if r["decision_date"] == "2024-05-02":
                may02_cands.append((-int(r["turnover_amount_average20_twd"]), r["symbol"], sid))
    assert len(v7_sids_all) == 460950 and len(may02_cands) == 150
    may02_cands.sort()
    for rank, (_, _, sid) in enumerate(may02_cands, start=1):
        v7_rank_by_sid[sid] = str(rank)
    assert len(v7_rank_by_sid) == 11550

    # Read W4 v1 Top-150 sample set + broad rows in 2023-10-16..2024-05-31
    w4_orig_rows: dict[tuple[str, str], dict[str, str]] = {}
    w4_v1_top150_meta: dict[str, tuple[str, str]] = {}
    with ZipFile(W4_V1_ZIP) as zw4:
        r_broad = csv.DictReader(io.TextIOWrapper(gzip.open(zw4.open("w4_broad_universe_core_factors.csv.gz")), encoding="utf-8-sig"))
        assert tuple(r_broad.fieldnames or []) == w4v1.FACTOR_FIELDS
        for r in r_broad:
            dd = r["decision_date"]
            if "2023-10-16" <= dd <= "2024-05-31":
                w4_orig_rows[(r["symbol"], dd)] = r
        r_top = csv.DictReader(io.TextIOWrapper(gzip.open(zw4.open("w4_top150_core_factors.csv.gz")), encoding="utf-8-sig"))
        for r in r_top:
            w4_v1_top150_meta[r["sample_id"]] = (r["decision_date"], r["symbol"])

    removed_top150_sids = sorted(set(w4_v1_top150_meta.keys()) - v7_sids_all)
    assert len(removed_top150_sids) == 1866, f"expected_1866_removed_got_{len(removed_top150_sids)}"
    for sid in removed_top150_sids:
        assert "2024-01-02" <= w4_v1_top150_meta[sid][0] <= "2024-01-23"
    removed_rows = [
        {"sample_id": sid, "decision_date": w4_v1_top150_meta[sid][0], "symbol": w4_v1_top150_meta[sid][1]}
        for sid in removed_top150_sids
    ]

    print("Step C2.2: Loading v12 TAIEX sessions & corporate action table...")
    with ZipFile(V12_ZIP) as zv12:
        v2_bytes = io.BytesIO(zv12.read("raw/observed_population_inputs_v2.zip"))
        with ZipFile(v2_bytes) as z2:
            all_sessions_compact, _, _, _ = v10._load_taiex_from_bundle(z2)
        sim_sessions_iso = [v9._iso_day(d) for d in all_sessions_compact if "20230501" <= d <= "20240831"]
        sim_sess_idx = {d: i for i, d in enumerate(sim_sessions_iso)}

        actions_w4: dict[str, dict[int, tuple[Decimal | None, bool]]] = defaultdict(dict)
        grouped: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
        records_by_key_v10: dict[tuple[str, str], list[Any]] = defaultdict(list)

        with zv12.open("corporate_action_factors_all_sources.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                eff = w4v1._iso_day(row["effective_date"])
                if eff < sim_sessions_iso[0] or eff > sim_sessions_iso[-1]:
                    continue
                sym = row["symbol"].strip()
                fac = w4v1._dec(row["adjustment_factor"]) if row["factor_status"] == "available" else None
                ru = row["rights_consideration_unknown"].strip().casefold() == "true"

                records_by_key_v10[(sym, eff)].append(
                    v10.ActionRecord(
                        symbol=sym, event_date=eff, event_type=row["event_type"].strip(),
                        factor=fac, factor_status=row["factor_status"].strip(), rights_unknown=ru,
                        venue=row["venue"].strip(), source_name=row["source_name"].strip(),
                        source_event_id=row["source_event_id"].strip(), source_version=row["source_version"].strip(),
                        available_at=row["available_at"].strip(), pre_price=row["pre_event_price"].strip(),
                        reference_price=row["official_reference_price"].strip(), action_label=row["action_label"].strip(),
                        raw_fields_json=row["raw_fields_json"] or "{}",
                    )
                )

                idx = sim_sess_idx.get(eff)
                if idx is None:
                    idx = bisect_left(sim_sessions_iso, eff)
                    if idx >= len(sim_sessions_iso):
                        continue
                grouped[(sym, idx)].append({
                    "event_type": row["event_type"].strip(),
                    "fac": fac,
                    "ru": ru,
                    "venue": row["venue"].strip(),
                    "source_event_id": row["source_event_id"].strip(),
                })

        with localcontext() as ctx:
            ctx.prec = 50
            for (sym, idx), recs in grouped.items():
                seen_ids: set[str] = set()
                venue_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
                any_ru = False
                for r in recs:
                    seid = r["source_event_id"]
                    if seid and seid in seen_ids:
                        continue
                    if seid:
                        seen_ids.add(seid)
                    if r["ru"]:
                        any_ru = True
                    venue_rows[r["venue"]].append(r)
                venue_prods: list[Decimal] = []
                bad = False
                for v_recs in venue_rows.values():
                    by_type: dict[str, set[Decimal | None]] = defaultdict(set)
                    for r in v_recs:
                        by_type[r["event_type"]].add(r["fac"])
                    if any(len({v for v in vs if v is not None}) > 1 for vs in by_type.values()) or any(None in vs for vs in by_type.values()):
                        bad = True
                        continue
                    vp = Decimal("1")
                    for et in sorted(by_type):
                        fv = next(iter(by_type[et]))
                        if fv is None or fv <= 0:
                            bad = True
                        else:
                            vp *= fv
                    if not bad:
                        venue_prods.append(vp)
                if len(set(venue_prods)) > 1:
                    bad = True
                actions_w4[sym][idx] = (None, True) if (bad or any_ru or not venue_prods) else (venue_prods[0], False)

        sim_compact = [d.replace("-", "") for d in sim_sessions_iso]
        actions_v10, _ = v10._resolve_actions_for_sessions(records_by_key_v10, sim_compact)

    print("Step C2.3: Computing W4 factors across repaired bars & verifying clean anchors (incl. 2024-05-03+)...")
    n_sess = len(sim_sessions_iso)
    zero_actions_v10: dict[int, Any] = {}

    anchor_checked = 0
    top77_rows: list[dict[str, str]] = []
    top77_rank_rows: list[dict[str, str]] = []
    broad_patch_rows: list[dict[str, str]] = []
    daily_stats_patch: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0])

    def _compute_symbol(sym: str, sym_rows: list[dict[str, str]]) -> None:
        nonlocal anchor_checked
        bars_h: list[Decimal | None] = [None] * n_sess
        bars_l: list[Decimal | None] = [None] * n_sess
        bars_c: list[Decimal | None] = [None] * n_sess
        bars_amt: list[Decimal | None] = [None] * n_sess
        bars_vol: list[Decimal | None] = [None] * n_sess
        has_row: list[bool] = [False] * n_sess

        for r in sym_rows:
            idx = sim_sess_idx.get(r["decision_date"].strip())
            if idx is None:
                continue
            has_row[idx] = True
            bars_h[idx] = w4v1._dec(r["high"])
            bars_l[idx] = w4v1._dec(r["low"])
            bars_c[idx] = w4v1._dec(r["close"])
            bars_amt[idx] = w4v1._dec(r["amount"])
            bars_vol[idx] = w4v1._dec(r["volume"])

        sym_acts_w4 = actions_w4.get(sym, {})
        bad_prefix = [0] * (n_sess + 1)
        for i in range(n_sess):
            act = sym_acts_w4.get(i)
            bad_prefix[i + 1] = bad_prefix[i] + (1 if (act is not None and act[1]) else 0)

        sym_acts_v10 = actions_v10.get(sym, zero_actions_v10)
        _, rights_p10, conflict_p10, unavail_p10 = v10._prefix_counts(sym_acts_v10, n_sess)
        close21_v10: deque[Decimal | None] = deque(maxlen=21)
        ret_win_v10: deque[int | None] = deque(maxlen=20)
        ret_sum_10 = 0
        ret_sq_10 = 0
        ret_val_10 = 0
        amt_win_10: deque[Decimal | None] = deque(maxlen=21)
        amt_sum_10 = Decimal("0")
        amt_val_10 = 0
        vol_win_10: deque[Decimal | None] = deque(maxlen=21)
        vol_sum_10 = Decimal("0")
        vol_val_10 = 0

        adj_c_win: list[Decimal | None] = []
        adj_h_win: list[Decimal | None] = []
        adj_l_win: list[Decimal | None] = []
        ret_1d_win: list[int | None] = []
        range_bp_win: list[int | None] = []
        illiq_win: list[Decimal | None] = []
        prev_adj_c: Decimal | None = None

        with localcontext() as ctx:
            ctx.prec = 50
            for idx in range(n_sess):
                act = sym_acts_w4.get(idx)
                if act is not None and act[0] is not None and not act[1]:
                    fac = act[0]
                    w4v1._scale_list(adj_c_win, fac)
                    w4v1._scale_list(adj_h_win, fac)
                    w4v1._scale_list(adj_l_win, fac)
                    if prev_adj_c is not None:
                        prev_adj_c *= fac

                a10 = sym_acts_v10.get(idx)
                if a10 and a10.factor is not None and not a10.conflict:
                    close21_v10 = v10._apply_window_factor(close21_v10, a10.factor)
                prior_close_v10 = close21_v10[-1] if close21_v10 else None

                cc = bars_c[idx]
                ch = bars_h[idx]
                cl = bars_l[idx]
                amt = bars_amt[idx]
                vol = bars_vol[idx]

                d_ret_10: int | None = None
                if (
                    cc is not None and cc > 0
                    and prior_close_v10 is not None and prior_close_v10 > 0
                    and not (a10 and (a10.conflict or a10.factor_unavailable))
                ):
                    d_ret_10 = v10._daily_return_units(cc, prior_close_v10)
                if len(ret_win_v10) == 20:
                    old_r = ret_win_v10.popleft()
                    if old_r is not None:
                        ret_sum_10 -= old_r
                        ret_sq_10 -= old_r * old_r
                        ret_val_10 -= 1
                ret_win_v10.append(d_ret_10)
                if d_ret_10 is not None:
                    ret_sum_10 += d_ret_10
                    ret_sq_10 += d_ret_10 * d_ret_10
                    ret_val_10 += 1
                if len(close21_v10) == 21:
                    close21_v10.popleft()
                close21_v10.append(cc)
                amt_sum_10, amt_val_10 = v10._push_decimal_window(amt_win_10, amt_sum_10, amt_val_10, amt)
                vol_sum_10, vol_val_10 = v10._push_decimal_window(vol_win_10, vol_sum_10, vol_val_10, vol)

                daily_ret_u: int | None = None
                if (
                    cc is not None and cc > 0
                    and prev_adj_c is not None and prev_adj_c > 0
                    and not (act is not None and act[1])
                ):
                    daily_ret_u = int((((cc / prev_adj_c) - Decimal("1")) * Decimal(RETURN_SCALE)).to_integral_value(rounding=ROUND_HALF_EVEN))

                rng_bp: int | None = None
                if cc is not None and cc > 0 and ch is not None and cl is not None and ch >= cl and cl > 0:
                    rng_bp = w4v1._int_bp(((ch - cl) / cc) * Decimal("10000"))

                illiq_val: Decimal | None = None
                if daily_ret_u is not None and amt is not None and amt > 0:
                    illiq_val = Decimal(abs(daily_ret_u)) * Decimal("10000000000") / (Decimal(RETURN_SCALE) * amt)

                adj_c_win.append(cc)
                adj_h_win.append(ch)
                adj_l_win.append(cl)
                ret_1d_win.append(daily_ret_u)
                range_bp_win.append(rng_bp)
                illiq_win.append(illiq_val)
                if len(adj_c_win) > 61:
                    adj_c_win.pop(0)
                    adj_h_win.pop(0)
                    adj_l_win.pop(0)
                    ret_1d_win.pop(0)
                    range_bp_win.pop(0)
                    illiq_win.pop(0)
                prev_adj_c = cc

                day = sim_sessions_iso[idx]
                in_check_anchor = ("2023-10-16" <= day <= "2023-12-29") or ("2024-05-03" <= day <= "2024-05-31")
                in_patch = (PATCH_START <= day <= PATCH_END)
                if not has_row[idx] or idx < 60 or not (in_check_anchor or in_patch):
                    continue

                def _win_ok(k: int) -> bool:
                    if len(adj_c_win) < k + 1 or bad_prefix[idx + 1] - bad_prefix[idx - k + 1] > 0:
                        return False
                    return all(v is not None and v > 0 for v in adj_c_win[-(k + 1):])

                def _ret_k(k: int) -> int | None:
                    if not _win_ok(k):
                        return None
                    c0, c1 = adj_c_win[-(k + 1)], adj_c_win[-1]
                    assert c0 is not None and c1 is not None
                    return w4v1._int_bp((c1 / c0 - Decimal("1")) * Decimal("10000"))

                r5, r10, r20, r60 = _ret_k(5), _ret_k(10), _ret_k(20), _ret_k(60)
                rev5 = -r5 if r5 is not None else None

                def _vol_k(k: int) -> int | None:
                    if len(ret_1d_win) < k or bad_prefix[idx + 1] - bad_prefix[idx - k + 1] > 0:
                        return None
                    seg = ret_1d_win[-k:]
                    if any(v is None for v in seg):
                        return None
                    return w4v1._rounded_pop_std_bp([v for v in seg if v is not None])

                v10_val, v20_val, v60_val = _vol_k(10), _vol_k(20), _vol_k(60)

                vs_ma20: int | None = None
                if len(adj_c_win) >= 20 and bad_prefix[idx + 1] - bad_prefix[idx - 19] == 0:
                    seg20 = adj_c_win[-20:]
                    if cc is not None and cc > 0 and all(x is not None and x > 0 for x in seg20):
                        ma20 = sum((x for x in seg20 if x is not None), Decimal("0")) / Decimal(20)
                        vs_ma20 = w4v1._int_bp((cc / ma20 - Decimal("1")) * Decimal("10000"))

                vs_ma60: int | None = None
                rng_pos60: int | None = None
                dd60: int | None = None
                if len(adj_c_win) >= 60 and bad_prefix[idx + 1] - bad_prefix[idx - 59] == 0:
                    seg60c, seg60h, seg60l = adj_c_win[-60:], adj_h_win[-60:], adj_l_win[-60:]
                    if cc is not None and cc > 0 and all(x is not None and x > 0 for x in seg60c):
                        ma60 = sum((x for x in seg60c if x is not None), Decimal("0")) / Decimal(60)
                        vs_ma60 = w4v1._int_bp((cc / ma60 - Decimal("1")) * Decimal("10000"))
                    if all(x is not None and x > 0 for x in seg60h) and all(x is not None and x > 0 for x in seg60l):
                        hi60 = max(x for x in seg60h if x is not None)
                        lo60 = min(x for x in seg60l if x is not None)
                        if cc is not None and cc > 0:
                            dd60 = w4v1._int_bp((cc / hi60 - Decimal("1")) * Decimal("10000"))
                            if hi60 > lo60:
                                rng_pos60 = w4v1._int_bp(((cc - lo60) / (hi60 - lo60)) * Decimal("10000"))

                rng20_mean: int | None = None
                if len(range_bp_win) >= 20 and all(x is not None for x in range_bp_win[-20:]):
                    rng20_mean = w4v1._int_bp(Decimal(sum(x for x in range_bp_win[-20:] if x is not None)) / Decimal(20))

                illiq20: int | None = None
                if len(illiq_win) >= 20 and bad_prefix[idx + 1] - bad_prefix[idx - 19] == 0 and all(x is not None for x in illiq_win[-20:]):
                    illiq20 = w4v1._int_bp(sum((x for x in illiq_win[-20:] if x is not None), Decimal("0")) / Decimal(20))

                price_status = "missing_history"
                if idx >= 20 and len(close21_v10) == 21:
                    if any(v is None or v <= 0 for v in close21_v10):
                        price_status = "missing_price_window"
                    elif conflict_p10[idx + 1] - conflict_p10[idx - 19] > 0:
                        price_status = "action_factor_conflict_in_lookback"
                    elif unavail_p10[idx + 1] - unavail_p10[idx - 19] > 0:
                        price_status = "action_factor_unavailable_in_lookback"
                    elif rights_p10[idx + 1] - rights_p10[idx - 19] > 0:
                        price_status = "degraded_rights_consideration_unknown_in_lookback"
                    else:
                        price_status = "candidate_adjusted_for_captured_result_tables" if (close21_v10[0] is not None and close21_v10[-1] is not None and ret_val_10 == 20) else "missing_return_window"

                amt_avg_s = amt_chg_s = vol_avg_s = vol_chg_s = ""
                volume_status = "missing_history"
                if idx >= 20 and len(amt_win_10) == 21 and amt is not None:
                    p_amt_sum = amt_sum_10 - amt
                    if amt_val_10 - 1 == 20 and p_amt_sum > 0:
                        avg = p_amt_sum / Decimal(20)
                        amt_chg_s = str(v9._integer_bp((amt / avg - Decimal("1")) * Decimal("10000")))
                        amt_avg_s = str(int(avg.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)))
                        volume_status = "research_candidate_traded_value"
                if idx >= 20 and len(vol_win_10) == 21 and vol is not None:
                    p_vol_sum = vol_sum_10 - vol
                    if vol_val_10 - 1 == 20 and p_vol_sum > 0:
                        avg_v = p_vol_sum / Decimal(20)
                        vol_chg_s = str(v9._integer_bp((vol / avg_v - Decimal("1")) * Decimal("10000")))
                        vol_avg_s = str(int(avg_v.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)))
                        volume_status = "research_candidate_share_volume"

                sid = f"observed-{sym}-{day}"
                orig_r = w4_orig_rows.get((sym, day))

                if in_check_anchor:
                    if orig_r is None:
                        raise AssertionError(f"W4_ANCHOR_MISSING_IN_V1:{sid}")
                    is_top = orig_r["in_v8_top150"]
                    v8_rank = orig_r["v8_liquidity_rank20_amount"]
                else:
                    is_top = orig_r["in_v8_top150"] if orig_r else "0"
                    v8_rank = orig_r["v8_liquidity_rank20_amount"] if orig_r else ""

                r5s = "" if r5 is None else str(r5)
                r10s = "" if r10 is None else str(r10)
                r20s = "" if r20 is None else str(r20)
                r60s = "" if r60 is None else str(r60)
                rev5s = "" if rev5 is None else str(rev5)
                v10s = "" if v10_val is None else str(v10_val)
                v20s = "" if v20_val is None else str(v20_val)
                v60s = "" if v60_val is None else str(v60_val)
                ma20s = "" if vs_ma20 is None else str(vs_ma20)
                ma60s = "" if vs_ma60 is None else str(vs_ma60)
                rngp60s = "" if rng_pos60 is None else str(rng_pos60)
                dd60s = "" if dd60 is None else str(dd60)
                rng20s = "" if rng20_mean is None else str(rng20_mean)
                ill20s = "" if illiq20 is None else str(illiq20)

                core20_vals = [r5s, r10s, r20s, v10s, v20s, ma20s, rng20s, amt_avg_s, amt_chg_s, vol_avg_s, vol_chg_s]
                el20 = all(v != "" for v in core20_vals)
                core60_vals = [*core20_vals, r60s, v60s, ma60s, dd60s]
                el60 = el20 and all(v != "" for v in core60_vals)
                is_top_b = (is_top == "1")
                if el60 and is_top_b:
                    elig_status = "eligible_broad60_and_top150"
                elif el60:
                    elig_status = "eligible_broad60_non_top150"
                elif el20 and is_top_b:
                    elig_status = "eligible_broad20_and_top150_missing60d"
                elif el20:
                    elig_status = "eligible_broad20_non_top150_missing60d"
                else:
                    elig_status = "blocked_missing_lookback_or_action_gap"

                out_row = {
                    "sample_id": sid,
                    "symbol": sym,
                    "decision_date": day,
                    "decision_at": f"{day}T15:00:00+08:00",
                    "in_v12_observed_universe": "1",
                    "in_v8_top150": is_top,
                    "v8_liquidity_rank20_amount": v8_rank,
                    "w4_core_20d_eligible": "1" if el20 else "0",
                    "w4_core_60d_eligible": "1" if el60 else "0",
                    "w4_universe_eligibility_status": elig_status,
                    "v12_price_feature_status": price_status,
                    "v12_volume_feature_status": volume_status,
                    "ret5_adj_bp": r5s,
                    "ret10_adj_bp": r10s,
                    "ret20_adj_bp": r20s,
                    "ret60_adj_bp": r60s,
                    "rev5_neg_ret5_bp": rev5s,
                    "vol10_adj_bp": v10s,
                    "vol20_adj_bp": v20s,
                    "vol60_adj_bp": v60s,
                    "close_vs_ma20_bp": ma20s,
                    "close_vs_ma60_bp": ma60s,
                    "close_in_60d_range_bp": rngp60s,
                    "drawdown_from_60d_high_bp": dd60s,
                    "intraday_range20_mean_bp": rng20s,
                    "amihud_illiq20_bp_per_mtwd": ill20s,
                    "turnover_amount_average20_twd": amt_avg_s,
                    "turnover_amount_change20_bp": amt_chg_s,
                    "volume_average20_shares": vol_avg_s,
                    "volume_change20_bp": vol_chg_s,
                }

                if in_check_anchor:
                    for col in w4v1.FACTOR_FIELDS:
                        if out_row[col] != orig_r[col]:
                            raise AssertionError(f"W4_ANCHOR_MISMATCH:{sid}:{col}:rebuilt={out_row[col]}:v1={orig_r[col]}")
                    anchor_checked += 1
                    continue

                ds = daily_stats_patch[day]
                ds[0] += 1
                ds[1] += int(el20)
                ds[2] += int(el60)
                ds[3] += int(is_top_b)
                if sid in v7_rank_by_sid:
                    ds[4] += 1
                    top77_rows.append(out_row)
                    top77_rank_rows.append({
                        "sample_id": sid,
                        "symbol": sym,
                        "decision_date": day,
                        "e0_e3_v7_liquidity_rank20_amount": v7_rank_by_sid[sid],
                    })

                if orig_r is None or any(out_row[col] != orig_r[col] for col in w4v1.FACTOR_FIELDS):
                    broad_patch_rows.append(out_row)

    with gzip.open(RECOVERED_BARS_GZ, "rt", encoding="utf-8-sig") as bf:
        cur_sym: str | None = None
        cur_rows: list[dict[str, str]] = []
        for row in csv.DictReader(bf):
            sym = row["symbol"].strip()
            if cur_sym is None:
                cur_sym = sym
            elif sym != cur_sym:
                _compute_symbol(cur_sym, cur_rows)
                cur_sym, cur_rows = sym, []
            cur_rows.append(row)
        if cur_sym is not None:
            _compute_symbol(cur_sym, cur_rows)

    assert anchor_checked > 100000
    assert len(top77_rows) == 11550, f"expected_11550_got_{len(top77_rows)}"
    assert len(daily_stats_patch) == 77
    assert all(v[4] == 150 for v in daily_stats_patch.values())
    print(f"   Clean anchor parity (incl. 2024-05-03..31) vs W4 v1 PASSED ({anchor_checked:,} broad rows, 0 mismatches).")
    print(f"   Generated top77={len(top77_rows):,}, broad_patch={len(broad_patch_rows):,}, removed_v1={len(removed_rows):,}.")

    top77_rows.sort(key=lambda r: (r["symbol"], r["decision_date"]))
    top77_rank_rows.sort(key=lambda r: (r["symbol"], r["decision_date"]))
    broad_patch_rows.sort(key=lambda r: (r["symbol"], r["decision_date"]))

    summary_fields = [*w4v1.DAILY_SUMMARY_FIELDS, "in_e0_e3_v7_top150_count"]
    summary_rows = [
        {
            "decision_date": d,
            "decision_at": f"{d}T15:00:00+08:00",
            "v12_observed_rows": str(v[0]),
            "w4_core_20d_eligible_count": str(v[1]),
            "w4_core_60d_eligible_count": str(v[2]),
            "in_v8_top150_count": str(v[3]),
            "historical_pit_universe_complete": "0",
            "w4_stage1_oof_scores_ready": "0",
            "in_e0_e3_v7_top150_count": str(v[4]),
        }
        for d, v in sorted(daily_stats_patch.items())
    ]

    def _gz_bytes(fields, rows_iter) -> bytes:
        raw = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
                w = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                w.writeheader()
                w.writerows(rows_iter)
        return raw.getvalue()

    rem_bytes = _gz_bytes(("sample_id", "decision_date", "symbol"), removed_rows)
    top_bytes = _gz_bytes(w4v1.FACTOR_FIELDS, top77_rows)
    rank_bytes = _gz_bytes(("sample_id", "symbol", "decision_date", "e0_e3_v7_liquidity_rank20_amount"), top77_rank_rows)
    broad_bytes = _gz_bytes(w4v1.FACTOR_FIELDS, broad_patch_rows)
    sum_bytes = _gz_bytes(summary_fields, summary_rows)

    manifest = {
        "schema_version": "baldr.arena.w4_universe_core_factors_2024_increment.v2",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "incremental_supplement_and_2024_77d_patch_for_w4_v1_aligned_to_e0_e3_v7",
        "parent_w4_v1_sha256": sha256_file(W4_V1_ZIP),
        "e0_e3_v7_sha256": e7_sha,
        "anchor_parity_checked_broad_rows": anchor_checked,
        "anchor_parity_mismatches": 0,
        "counts": {
            "removed_from_w4_v1_top150_rows": len(removed_rows),
            "top150_77d_patch_and_increment_rows": len(top77_rows),
            "broad_universe_2024_patch_rows": len(broad_patch_rows),
            "daily_eligibility_summary_patch_dates": len(summary_rows),
            "patch_date_range": [PATCH_START, PATCH_END],
        },
        "columns_factor": list(w4v1.FACTOR_FIELDS),
        "columns_summary": summary_fields,
        "artifacts": {
            "w4_removed_v1_top150_sample_ids.csv.gz": {"sha256": sha256_bytes(rem_bytes), "rows": len(removed_rows)},
            "w4_top150_core_factors_2024_77d_patch_and_increment.csv.gz": {"sha256": sha256_bytes(top_bytes), "rows": len(top77_rows)},
            "w4_e0_e3_v7_top150_membership.csv.gz": {"sha256": sha256_bytes(rank_bytes), "rows": len(top77_rank_rows)},
            "w4_broad_universe_core_factors_2024_patch.csv.gz": {"sha256": sha256_bytes(broad_bytes), "rows": len(broad_patch_rows)},
            "w4_daily_universe_eligibility_summary_2024_patch.csv.gz": {"sha256": sha256_bytes(sum_bytes), "rows": len(summary_rows)},
        },
    }
    quality_md = "\n".join([
        "# W4 寬候選池與 Top-150 核心因果因子 2024 增量補丁包 v2 品質報告（對齊 E0–E3 v7）",
        "",
        f"- Clean Anchor Parity：在乾淨前後區間（含 `2024-05-03..2024-05-31`，共 `{anchor_checked:,}` 寬池列）與 `W4 v1` 逐格 **0 誤差**。",
        f"- `w4_removed_v1_top150_sample_ids.csv.gz`：列出 `W4 v1` 於 `2024-01-02..2024-01-23` 僅上櫃舊名單中被淘汰的 **`{len(removed_rows):,}`** 列。",
        f"- `w4_top150_core_factors_2024_77d_patch_and_increment.csv.gz`：全面涵蓋 `2024-01-02..2024-05-02`（**77 日／`{len(top77_rows):,}` 列**：前置 16 日全市場重建 + 補回 50 日 + 後置 10 日 + `2024-05-02` 因 60d 報酬回看至 `2024-01-24` 之受影響日），與 `(W4_v1 - removed)` 合併後 1:1 精確對齊 `E0–E3 v7` 全部 460,950 列。",
        f"- `w4_broad_universe_core_factors_2024_patch.csv.gz`：修復 `2024-01-02..2024-05-02` 全市場寬池 **`{len(broad_patch_rows):,}`** 列（含 8 日 8,115 原始日條）。",
        "- 本包仍未含 W4 第一階段模型 OOF 分數（須待 Colab 實際執行）。",
    ]) + "\n"
    readme_md = "\n".join([
        "# Arena W4 Universe Core Factors 2024 Increment & Patch v2",
        "",
        "對齊 `E0–E3 v7` 之版本化增量與補丁包；完整保留 `W4 v1` 與 `W4 Inc v1` 為歷史版本。",
        "載入時將 `W4 v1` 移除 `w4_removed_v1_top150_sample_ids.csv.gz`（1,866 列）並以 `sample_id` 覆蓋合併 `w4_top150_core_factors_2024_77d_patch_and_increment.csv.gz`（11,550 列），即 1:1 對齊 `E0–E3 v7` 全數 460,950 列。",
    ]) + "\n"

    OUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUT_DIR.name}.", dir=OUT_DIR.parent))
    try:
        z_tmp = staging / OUT_ZIP.name
        members = {
            "w4_removed_v1_top150_sample_ids.csv.gz": rem_bytes,
            "w4_top150_core_factors_2024_77d_patch_and_increment.csv.gz": top_bytes,
            "w4_e0_e3_v7_top150_membership.csv.gz": rank_bytes,
            "w4_broad_universe_core_factors_2024_patch.csv.gz": broad_bytes,
            "w4_daily_universe_eligibility_summary_2024_patch.csv.gz": sum_bytes,
            "manifest.json": (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            "quality_report.md": quality_md.encode("utf-8"),
            "README.md": readme_md.encode("utf-8"),
        }
        with ZipFile(z_tmp, "x", compression=ZIP_DEFLATED, compresslevel=9, allowZip64=True) as zf:
            for name, payload in members.items():
                info = ZipInfo(name, date_time=(2026, 11, 11, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(z_tmp) as chk:
            assert chk.testzip() is None
        out_sha = sha256_file(z_tmp)
        (staging / f"{OUT_ZIP.name}.sha256").write_text(f"{out_sha}  {OUT_ZIP.name}\n", encoding="ascii")
        if OUT_DIR.exists():
            raise FileExistsError(OUT_DIR)
        os.replace(staging, OUT_DIR)
        print(f"Step C2 COMPLETE: {OUT_ZIP} ({OUT_ZIP.stat().st_size:,} bytes, sha256={out_sha})")
        return 0
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
