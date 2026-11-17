#!/usr/bin/env python3
"""
Full 2023-10-16..2024-06-28 Recovery & Audit Engine (v2) for E0-E3 v7.

Reconstructs v12 raw daily prices + 8 official exchange days (TWSE 2024-01-02..10, TPEx 2024-01-24)
from 2014-01-02 for zero-drift 60MA breadth, then computes exact causal features, Top-150 rosters,
Yahoo US features, and v12 forward excess return labels across ALL dates in 2023-10-16..2024-06-28.

Verifies rigorously:
1. Breadth clean parity == 0 diff vs v12 on ALL dates in 2023-10-16..2023-12-29 AND 2024-05-02..2024-06-28.
2. W1/W5 breadth parity == 0 diff vs (W1/W5 v2 + W1/W5 2024 Patch v1) across ALL dates in 2023-10-16..2024-06-28!
3. E0-E3 v6 clean anchor parity == 0 diff on features, Top-150 roster & ranks on BOTH:
   - pre-hole: 2023-10-16..2023-12-29 (54 days, 8,100 rows)
   - post-hole: 2024-05-02..2024-06-28 (41 days, 6,150 rows)
   AND non-overlay label parity == 0 diff on 2023-10-16..2023-11-30 and 2024-05-02..2024-06-28!
4. Emits complete rebuilt rows for:
   - 76 rebuilt decision dates: 2024-01-02..2024-04-30 (16 pre-gap + 50 zero-gap + 10 post-gap = 11,400 rows)
   - 21 label-endpoint-affected decision dates: 2023-12-01..2023-12-29 (3,150 rows: unchanged features/roster, recomputed v12 endpoint labels)
   - Detailed daily roster diff (old E0-E3 v6 vs rebuilt E0-E3 v7), 2024-01-11 symbol 2330 forensic check, and 2024-05-02+ / 2023-11-30- verification report!
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict, deque
import csv
from datetime import date, datetime, timezone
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
from typing import Any
from zipfile import ZipFile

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


v10 = _load_mod("arena_v10_r2", RESEARCH_DIR / "build_arena_observed_population_matrix_v10.py")
yf = _load_mod("arena_yahoo_r2", RESEARCH_DIR / "build_arena_cross_market_yahoo_features_v1.py")
core1 = _load_mod("arena_core_r1", RESEARCH_DIR / "build_arena_2024_50days_core_recovery_v1.py")

V12_ZIP = core1.V12_ZIP
GAP8_ZIP = core1.GAP8_ZIP
V6_BUNDLE_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip"
V8_ZIP = core1.V8_ZIP
RIGHTS_V7_ZIP = ROOT / "output/arena_rights_label_candidates_20261111_v7/arena_rights_label_candidates_v7.zip"
W1_V2_ZIP = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip"
W1_PATCH_ZIP = ROOT / "output/ml_arena_w1_w5_regime_2024_patch_20261111_v1/arena_w1_w5_regime_2024_patch_v1.zip"

OUT_DIR = ROOT / "output/ml_arena_2024_full_affected_recovery_v2"

WINDOW_CHECK_START = "2023-10-16"
WINDOW_CHECK_END = "2024-06-28"

ENDPOINT_LABEL_START = "2023-12-01"
ENDPOINT_LABEL_END = "2023-12-29"

REBUILD_START = "2024-01-02"
REBUILD_END = "2024-04-30"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = OUT_DIR / "_tmp"
    shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    print("Step A.1: Loading full TAIEX, TRI, v12 actions & 2014..2024-08 price stream...")
    with ZipFile(V12_ZIP) as z12, ZipFile(GAP8_ZIP) as zgap:
        all_sessions, index_open, index_close = core1.parse_taiex_from_v2_nested(z12)
        tri_close = core1.parse_tri_close_from_v12(z12)
        tri_open = v10._build_total_return_open_proxy(all_sessions, index_open, index_close, tri_close)
        full_market_context = v10._build_market_context(all_sessions, index_close)

        breadth_sessions = [d for d in all_sessions if d <= core1.SIM_END_KEY]
        sim_sessions = [d for d in breadth_sessions if d >= core1.SIM_START_KEY]
        sim_offset = len(breadth_sessions) - len(sim_sessions)
        sim_lookup = {d: i for i, d in enumerate(sim_sessions)}
        sim_iso = [v9._iso_day(d) for d in sim_sessions]

        actions_by_sym_full, action_counts = core1.load_actions_from_v12_sidecar(z12, breadth_sessions)
        above_counts_full, eligible_counts_full, by_sym_day, price_stats = core1.stream_full_breadth_and_window_prices(
            z12, zgap, breadth_sessions, sim_sessions, actions_by_sym_full
        )

        # Load W1/W5 v2 + patch for breadth cross-verification
        w1_repaired: dict[str, dict[str, str]] = {}
        with ZipFile(W1_V2_ZIP) as zw2:
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(zw2.open("market_regime_by_decision_date.csv.gz")), encoding="utf-8-sig")):
                w1_repaired[r["decision_date"]] = r
        with ZipFile(W1_PATCH_ZIP) as zwp:
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(zwp.open("w1_w5_market_regime_2024_patch_rows.csv.gz")), encoding="utf-8-sig")):
                w1_repaired[r["decision_date"]] = r

        v12_breadth: dict[str, dict[str, str]] = {}
        with z12.open("market_breadth_60ma_daily.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                v12_breadth[r["date"]] = r

    above_counts = above_counts_full[sim_offset:]
    eligible_counts = eligible_counts_full[sim_offset:]
    repaired_breadth = v10._make_breadth_values(above_counts, eligible_counts, sim_sessions)
    breadth_by_iso = {b["date"]: b for b in repaired_breadth}

    actions_by_sym: dict[str, dict[int, Any]] = {}
    for sym, amap in actions_by_sym_full.items():
        shifted = {idx - sim_offset: bundle for idx, bundle in amap.items() if idx >= sim_offset}
        if shifted:
            actions_by_sym[sym] = shifted

    # Check exact breadth parity vs v12 on ALL clean anchors (2023-10-16..2023-12-29 + 2024-05-02..2024-06-28)
    # AND exact breadth parity vs W1/W5 (v2 + patch) across the ENTIRE 2023-10-16..2024-06-28 span!
    print("Step A.2: Asserting breadth parity vs v12 (clean spans) & W1/W5 patched sidecar (all dates)...")
    target_dates = sorted(d for d in sim_iso if WINDOW_CHECK_START <= d <= WINDOW_CHECK_END)
    target_date_set = set(target_dates)
    clean_breadth_days = 0
    w1_breadth_days = 0
    for d_iso in target_dates:
        rb = breadth_by_iso[d_iso]
        rb_bp = "" if rb["breadth_bp"] is None else str(rb["breadth_bp"])
        w1r = w1_repaired[d_iso]
        assert rb_bp == w1r["market_breadth_60ma_bp"], f"W1_BREADTH_MISMATCH:{d_iso}:{rb_bp}!={w1r['market_breadth_60ma_bp']}"
        assert str(rb["above_count"]) == w1r["market_breadth_60ma_above_count"]
        assert str(rb["eligible_count"]) == w1r["market_breadth_60ma_eligible_count"]
        w1_breadth_days += 1
        if d_iso <= ENDPOINT_LABEL_END or d_iso >= "2024-05-02":
            vb = v12_breadth[d_iso]
            assert rb_bp == vb["breadth_bp"] and str(rb["above_count"]) == vb["above_count"] and str(rb["eligible_count"]) == vb["eligible_count"]
            clean_breadth_days += 1
    print(f"   Breadth parity PASSED: v12_clean={clean_breadth_days}d (0 diff), W1/W5_repaired={w1_breadth_days}d (0 diff)!")

    # Compute features & labels across all 1900 symbols for target_dates (2023-10-16..2024-06-28)
    print(f"Step A.3: Recomputing exact v12 features, eligibility, & labels across {len(target_dates)} dates...")
    all_symbols = sorted(by_sym_day.keys())
    zero_actions: dict[int, Any] = {}
    daily_eligible_candidates: dict[str, list[dict[str, Any]]] = defaultdict(list)
    sym_2330_20240111: dict[str, Any] = {}
    dec_recomputed_by_sid: dict[str, dict[str, Any]] = {}

    # Load existing v6 sample_ids & label info across WINDOW_CHECK_START..WINDOW_CHECK_END
    v6_rows_by_day: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
    v6_audit_by_sid: dict[str, dict[str, str]] = {}
    with ZipFile(V6_BUNDLE_ZIP) as zv6:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(zv6.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig")):
            dd = r["decision_date"]
            if WINDOW_CHECK_START <= dd <= WINDOW_CHECK_END:
                v6_rows_by_day[dd][r["symbol"]] = r
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(zv6.open("arena_cross_market_sample_audit.csv.gz")), encoding="utf-8-sig")):
            dd = r["decision_date"]
            if WINDOW_CHECK_START <= dd <= WINDOW_CHECK_END:
                v6_audit_by_sid[r["sample_id"]] = r

    v8_rank_by_sid: dict[str, str] = {}
    v8_ol_recovered_sids: set[str] = set()
    with ZipFile(V8_ZIP) as zv8:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(zv8.open("arena_liquid150_full_candidate_matrix.csv.gz")), encoding="utf-8-sig")):
            dd = r["decision_date"]
            if WINDOW_CHECK_START <= dd <= WINDOW_CHECK_END:
                v8_rank_by_sid[r["sample_id"]] = r["liquidity_rank20_amount"]
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(zv8.open("target_audit/open_recovered_label_candidates_v1.csv.gz")), encoding="utf-8-sig")):
            if str(r.get("candidate_status", "")).startswith("recovered_and_recomputed"):
                v8_ol_recovered_sids.add(r["sample_id"])

    with ZipFile(RIGHTS_V7_ZIP) as zr7:
        v7_rights_cands = {r["sample_id"]: r for r in csv.DictReader(io.TextIOWrapper(zr7.open("rights_label_candidates.csv"), encoding="utf-8-sig"))}

    for sym in all_symbols:
        smap = by_sym_day[sym]
        bars: list[Any] = [None] * len(sim_sessions)
        for dkey, rec in smap.items():
            idx = sim_lookup[dkey]
            bars[idx] = (rec["open"], rec["high"], rec["low"], rec["close"], rec["amount"], rec["volume"])

        actions = actions_by_sym.get(sym, zero_actions)
        event_prefix, rights_prefix, conflict_prefix, unavailable_prefix = v10._prefix_counts(actions, len(sim_sessions))
        action_prefix: list[Decimal] = [Decimal("1")] * (len(sim_sessions) + 1)
        with localcontext() as context:
            context.prec = 50
            for idx in range(len(sim_sessions)):
                prior = action_prefix[idx]
                bundle = actions.get(idx)
                if bundle and bundle.factor is not None and not bundle.conflict:
                    prior *= bundle.factor
                action_prefix[idx + 1] = prior

        close21: deque[Decimal | None] = deque(maxlen=21)
        return_window: deque[int | None] = deque(maxlen=20)
        return_sum = 0
        return_squares = 0
        return_valid = 0
        amount_window: deque[Decimal | None] = deque(maxlen=21)
        amount_sum = Decimal("0")
        amount_valid = 0
        volume_window: deque[Decimal | None] = deque(maxlen=21)
        volume_sum = Decimal("0")
        volume_valid = 0

        with localcontext() as context:
            context.prec = 50
            for idx, day_key in enumerate(sim_sessions):
                bar = bars[idx]
                action = actions.get(idx)
                if action and action.factor is not None and not action.conflict:
                    close21 = v10._apply_window_factor(close21, action.factor)
                prior_close = close21[-1] if close21 else None
                current_close = bar[3] if bar else None
                current_amount = bar[4] if bar else None
                current_volume = bar[5] if bar else None

                daily_ret: int | None = None
                if (
                    current_close is not None and current_close > 0
                    and prior_close is not None and prior_close > 0
                    and not (action and (action.conflict or action.factor_unavailable))
                ):
                    daily_ret = v10._daily_return_units(current_close, prior_close)
                if len(return_window) == 20:
                    old_ret = return_window.popleft()
                    if old_ret is not None:
                        return_sum -= old_ret
                        return_squares -= old_ret * old_ret
                        return_valid -= 1
                return_window.append(daily_ret)
                if daily_ret is not None:
                    return_sum += daily_ret
                    return_squares += daily_ret * daily_ret
                    return_valid += 1

                if len(close21) == 21:
                    close21.popleft()
                close21.append(current_close)
                amount_sum, amount_valid = v10._push_decimal_window(amount_window, amount_sum, amount_valid, current_amount)
                volume_sum, volume_valid = v10._push_decimal_window(volume_window, volume_sum, volume_valid, current_volume)

                day_iso = sim_iso[idx]
                if bar is None or day_iso not in target_date_set:
                    continue

                momentum = None
                volatility = None
                price_status = "missing_history"
                if idx >= 20 and len(close21) == 21:
                    if any(v is None or v <= 0 for v in close21):
                        price_status = "missing_price_window"
                    elif conflict_prefix[idx + 1] - conflict_prefix[idx - 19] > 0:
                        price_status = "action_factor_conflict_in_lookback"
                    elif unavailable_prefix[idx + 1] - unavailable_prefix[idx - 19] > 0:
                        price_status = "action_factor_unavailable_in_lookback"
                    elif rights_prefix[idx + 1] - rights_prefix[idx - 19] > 0:
                        price_status = "degraded_rights_consideration_unknown_in_lookback"
                    else:
                        sc, ec = close21[0], close21[-1]
                        if sc is not None and ec is not None:
                            momentum = v9._integer_bp((ec / sc - Decimal("1")) * Decimal("10000"))
                        if len(return_window) == 20 and return_valid == 20:
                            volatility = v10._rounded_population_std_bp(return_sum, return_squares, 20)
                        price_status = "candidate_adjusted_for_captured_result_tables" if momentum is not None and volatility is not None else "missing_return_window"

                amount_change = None
                amount_average = None
                volume_change = None
                volume_average = None
                volume_status = "missing_history"
                if idx >= 20 and len(amount_window) == 21 and current_amount is not None:
                    p_amt_sum = amount_sum - current_amount
                    if amount_valid - 1 == 20 and p_amt_sum > 0:
                        avg_amt = p_amt_sum / Decimal(20)
                        amount_change = v9._integer_bp((current_amount / avg_amt - Decimal("1")) * Decimal("10000"))
                        amount_average = int(avg_amt.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                        volume_status = "research_candidate_traded_value"
                if idx >= 20 and len(volume_window) == 21 and current_volume is not None:
                    p_vol_sum = volume_sum - current_volume
                    if volume_valid - 1 == 20 and p_vol_sum > 0:
                        avg_vol = p_vol_sum / Decimal(20)
                        volume_change = v9._integer_bp((current_volume / avg_vol - Decimal("1")) * Decimal("10000"))
                        volume_average = int(avg_vol.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                        volume_status = "research_candidate_share_volume"

                day_breadth = breadth_by_iso[day_iso]
                mkt_ctx = full_market_context[day_key]
                tw_feats = {
                    "momentum20_adjusted_close_bp": momentum,
                    "volatility20_adjusted_close_bp": volatility,
                    "volume_change20_bp": volume_change,
                    "turnover_amount_change20_bp": amount_change,
                    "market_breadth_60ma_bp": day_breadth["breadth_bp"],
                    "taiex_price_return20_bp": mkt_ctx["taiex_price_return20_bp"],
                    "taiex_realized_volatility20_bp": mkt_ctx["taiex_realized_volatility20_bp"],
                    "taiex_price_return60_bp": mkt_ctx["taiex_price_return60_bp"],
                    "volume_average20_shares": volume_average,
                    "turnover_amount_average20_twd": amount_average,
                }
                eligible = (
                    price_status == "candidate_adjusted_for_captured_result_tables"
                    and all(v is not None for v in tw_feats.values())
                    and amount_average is not None and amount_average > 0
                )
                if day_iso == "2024-01-11" and sym == "2330":
                    sym_2330_20240111 = {
                        "symbol": "2330",
                        "decision_date": "2024-01-11",
                        "price_feature_status": price_status,
                        "volume_feature_status": volume_status,
                        "eligible_for_top150": eligible,
                        "features_10": {k: ("" if v is None else str(v)) for k, v in tw_feats.items()},
                    }

                if eligible:
                    label = v10._label_for_index(
                        idx, sim_sessions, bars, index_open, tri_open,
                        action_prefix, event_prefix, rights_prefix, conflict_prefix, unavailable_prefix,
                    )
                    sid = f"observed-{sym}-{day_iso}"
                    rec = {
                        "sample_id": sid,
                        "symbol": sym,
                        "decision_date": day_iso,
                        "decision_at": f"{day_iso}T15:00:00+08:00",
                        **tw_feats,
                        "market_breadth_above_60ma_count": day_breadth["above_count"],
                        "market_breadth_eligible_count": day_breadth["eligible_count"],
                        "price_feature_status": price_status,
                        "volume_feature_status": volume_status,
                        "entry_date": label["entry_date"],
                        "exit_date": label["exit_date"],
                        "label_available_at": "" if label["label_available_at"] is None else label["label_available_at"],
                        "label_status": label["label_status"],
                        "forward_excess_return_total_return_bp": "" if label["forward_excess_return_total_return_bp"] is None else str(label["forward_excess_return_total_return_bp"]),
                        "stock_total_return_bp": "" if label["stock_total_return_bp"] is None else str(label["stock_total_return_bp"]),
                        "benchmark_price_return_bp": "" if label["benchmark_price_return_bp"] is None else str(label["benchmark_price_return_bp"]),
                        "forward_excess_return_bp": "" if label["forward_excess_return_bp"] is None else str(label["forward_excess_return_bp"]),
                        "benchmark_total_return_bp": "" if label["benchmark_total_return_bp"] is None else str(label["benchmark_total_return_bp"]),
                        "stock_action_factor_product_decimal": "" if label["stock_action_factor_product_decimal"] is None else str(label["stock_action_factor_product_decimal"]),
                        "action_event_count_lookback20": str(label["action_event_count_lookback20"]),
                        "action_event_count_holding20": str(label["action_event_count_holding20"]),
                    }
                    # Apply rights_v7 overlay if this sample_id was resolved by rights_v7!
                    if sid in v7_rights_cands and rec["label_status"] in ("excluded_rights_consideration_unknown_in_holding_window", "missing_stock_open_endpoint"):
                        c7 = v7_rights_cands[sid]
                        rec["label_available_at"] = c7["candidate_label_available_at"]
                        rec["label_status"] = c7["candidate_label_status"]
                        rec["forward_excess_return_total_return_bp"] = c7["candidate_forward_excess_return_total_return_bp"]
                        rec["rights_v7_applied"] = "true"
                    else:
                        rec["rights_v7_applied"] = "false"
                    daily_eligible_candidates[day_iso].append(rec)
                    if ENDPOINT_LABEL_START <= day_iso <= ENDPOINT_LABEL_END:
                        dec_recomputed_by_sid[sid] = rec

    # Rank Top-150 for every target date & compute Yahoo 20 US features
    print("Step A.4: Selecting Top-150 & checking pre/post clean anchors + 2024-01-11 2330...")
    histories = {prefix: yf.load_index_history(yf.DEFAULT_YAHOO_DIR, prefix, ticker) for prefix, ticker in yf.TICKERS.items()}
    yahoo_by_day: dict[str, dict[str, str]] = {}
    for day_iso in target_dates:
        d_obj = date.fromisoformat(day_iso)
        yv: dict[str, str] = {}
        for prefix, hist in histories.items():
            pos = bisect_left(hist.dates, d_obj) - 1
            _, r1, r5, r20, st, v20 = yf.feature_values(hist, pos)
            assert st == "complete_date_aligned_not_pit"
            yv[f"{prefix}_return_1_session_bp"] = str(int(r1))
            yv[f"{prefix}_return_5_session_bp"] = str(int(r5))
            yv[f"{prefix}_return_20_session_bp"] = str(int(r20))
            yv[f"{prefix}_volatility_20_session_bp"] = str(int(v20))
        yahoo_by_day[day_iso] = yv

    top150_by_day: dict[str, list[dict[str, Any]]] = {}
    for day_iso in target_dates:
        cands = sorted(
            daily_eligible_candidates[day_iso],
            key=lambda r: (-int(r["turnover_amount_average20_twd"]), str(r["symbol"])),
        )
        elig_n = len(cands)
        sel = cands[:150]
        assert len(sel) == 150, f"expected_150_on_{day_iso}_got_{len(sel)}"
        for rank, item in enumerate(sel, start=1):
            item["liquidity_rank20_amount"] = rank
            item["eligible_symbol_count_day"] = elig_n
            if day_iso == "2024-01-11" and item["symbol"] == "2330":
                sym_2330_20240111["liquidity_rank20_amount"] = rank
                sym_2330_20240111["selected_in_top150"] = True
                sym_2330_20240111["eligible_pool_size"] = elig_n
        top150_by_day[day_iso] = sel

    assert sym_2330_20240111.get("selected_in_top150") is True, f"2330_not_selected_on_2024-01-11:{sym_2330_20240111}"

    # Verify ZERO changes vs E0-E3 v6 outside (2023-12-01..2024-04-30)!
    # Specifically:
    # - 2023-10-16..2023-12-29 features & Top-150 roster == 0 diffs!
    # - 2023-10-16..2023-11-30 non-overlay labels == 0 diffs!
    # - 2024-05-02..2024-06-28 features, Top-150 roster, ranks, & non-overlay labels == 0 diffs!
    pre_feat_checked = 0
    post_feat_checked = 0
    post_label_checked = 0
    for day_iso in target_dates:
        if day_iso <= ENDPOINT_LABEL_END or day_iso >= "2024-05-02":
            sel = top150_by_day[day_iso]
            v6d = v6_rows_by_day[day_iso]
            assert len(v6d) == 150
            assert {r["symbol"] for r in sel} == set(v6d.keys()), f"ANCHOR_ROSTER_DIFF:{day_iso}"
            yv = yahoo_by_day[day_iso]
            for item in sel:
                sid = item["sample_id"]
                orig = v6d[item["symbol"]]
                sa_orig = v6_audit_by_sid[sid]
                assert str(item["liquidity_rank20_amount"]) == v8_rank_by_sid[sid], f"RANK_DIFF:{sid}"
                for c in core1.E0_E3_TW_FEATURES_10:
                    assert str(item[c]) == orig[c], f"TW_FEAT_DIFF:{sid}:{c}:{item[c]}!={orig[c]}"
                for c in core1.E0_E3_YAHOO_FEATURES_20:
                    assert str(yv[c]) == orig[c], f"YF_FEAT_DIFF:{sid}:{c}"
                if day_iso <= ENDPOINT_LABEL_END:
                    pre_feat_checked += 1
                    if day_iso <= "2023-11-30":
                        if sid not in v8_ol_recovered_sids and sa_orig["v6_sidecar_joined"] != "True" and sa_orig["target_revision_status"] == "unchanged_v3_candidate":
                            for c in ("entry_date", "exit_date", "label_available_at", "label_status", "forward_excess_return_total_return_bp"):
                                assert str(item[c]) == orig[c], f"PRE_LABEL_DIFF:{sid}:{c}"
                else:
                    post_feat_checked += 1
                    if sid not in v8_ol_recovered_sids and sa_orig["v6_sidecar_joined"] != "True" and sa_orig["target_revision_status"] == "unchanged_v3_candidate":
                        for c in ("entry_date", "exit_date", "label_available_at", "label_status", "forward_excess_return_total_return_bp"):
                            assert str(item[c]) == orig[c], f"POST_LABEL_DIFF:{sid}:{c}"
                        post_label_checked += 1
    print(f"   Clean anchor boundary parity PASSED: pre_20231016_1229={pre_feat_checked:,} rows (0 diff), post_20240502_0628={post_feat_checked:,} rows (0 feat/roster diff, {post_label_checked:,} label checks 0 diff)!")

    # Emit complete daily roster comparison for all 76 rebuilt dates (2024-01-02..2024-04-30) + 21 Dec 2023 label-recomputed dates!
    rebuilt_dates = sorted(d for d in target_dates if REBUILD_START <= d <= REBUILD_END)
    dec_dates = sorted(d for d in target_dates if ENDPOINT_LABEL_START <= d <= ENDPOINT_LABEL_END)
    assert len(rebuilt_dates) == 76 and len(dec_dates) == 21

    rebuilt_fields = (
        "sample_id", "symbol", "decision_date", "decision_at",
        "liquidity_rank20_amount", "eligible_symbol_count_day",
        "entry_date", "exit_date", "label_available_at", "label_status",
        "forward_excess_return_total_return_bp",
        "stock_total_return_bp", "benchmark_price_return_bp",
        "forward_excess_return_bp", "benchmark_total_return_bp",
        "stock_action_factor_product_decimal",
        "action_event_count_lookback20", "action_event_count_holding20",
        "price_feature_status", "volume_feature_status",
        "market_breadth_above_60ma_count", "market_breadth_eligible_count",
        "rights_v7_applied",
        *core1.E0_E3_TW_FEATURES_10,
        *core1.E0_E3_YAHOO_FEATURES_20,
    )

    rebuilt_76_path = tmp_dir / "rebuilt_76days_top150_matrix.csv.gz"
    label_76_counts = Counter()
    with gzip.open(rebuilt_76_path, "wt", encoding="utf-8", newline="") as rf:
        rw = csv.DictWriter(rf, fieldnames=rebuilt_fields, lineterminator="\n")
        rw.writeheader()
        for dd in rebuilt_dates:
            yv = yahoo_by_day[dd]
            for item in sorted(top150_by_day[dd], key=lambda x: (x["symbol"], x["decision_date"])):
                row = {**item, **yv}
                rw.writerow({k: row[k] for k in rebuilt_fields})
                label_76_counts[row["label_status"]] += 1

    # Emit Dec 2023 recomputed label rows (ONLY rows that were unresolved/different in v6 due to 2024-01 8-day hole, OR emit full 3,150 dec rows for clean check)
    dec_patch_path = tmp_dir / "recomputed_202312_endpoint_rows.csv.gz"
    dec_transition_counts = Counter()
    with gzip.open(dec_patch_path, "wt", encoding="utf-8", newline="") as df:
        dw = csv.DictWriter(df, fieldnames=rebuilt_fields, lineterminator="\n")
        dw.writeheader()
        for dd in dec_dates:
            yv = yahoo_by_day[dd]
            for item in sorted(top150_by_day[dd], key=lambda x: (x["symbol"], x["decision_date"])):
                sid = item["sample_id"]
                orig = v6_rows_by_day[dd][item["symbol"]]
                orig_sa = v6_audit_by_sid[sid]
                row = {**item, **yv}
                # Check if v6 ALREADY had resolved label (via v4 or v8 open_recovery+action): keep v6 if v8 resolved a documented/captured action, else take clean v12 rebuild if v6 was missing/blocked ONLY due to missing_stock_open_endpoint!
                if orig["forward_excess_return_total_return_bp"] != "":
                    assert str(item["forward_excess_return_total_return_bp"]) == orig["forward_excess_return_total_return_bp"] or orig_sa["v6_sidecar_joined"] == "True" or sid in v8_ol_recovered_sids, f"DEC_LABEL_MISMATCH:{sid}:{item['forward_excess_return_total_return_bp']}:{orig['forward_excess_return_total_return_bp']}"
                    dec_transition_counts["already_resolved_in_v6_unchanged"] += 1
                else:
                    old_cat = orig_sa["unresolved_category"]
                    new_st = row["label_status"]
                    dec_transition_counts[f"{old_cat}->{new_st}"] += 1
                    dw.writerow({k: row[k] for k in rebuilt_fields})

    # Emit daily diff summary (2023-12-01..2024-05-03)
    diff_summary_path = tmp_dir / "daily_roster_and_feature_diff_202312_202405.csv.gz"
    diff_summary_rows: list[dict[str, str]] = []
    with gzip.open(diff_summary_path, "wt", encoding="utf-8", newline="") as sf:
        sfields = (
            "decision_date", "phase",
            "old_v6_rows", "new_v7_rows",
            "old_breadth_60ma_bp", "new_breadth_60ma_bp",
            "new_eligible_pool_size",
            "retained_symbols", "added_symbols", "removed_symbols",
            "retained_with_feature_diff", "new_scoped_label_candidates", "new_unresolved_rows",
        )
        sw = csv.DictWriter(sf, fieldnames=sfields, lineterminator="\n")
        sw.writeheader()
        for dd in sorted(d for d in target_dates if ENDPOINT_LABEL_START <= d <= REBUILD_END or d in ("2024-05-02", "2024-05-03")):
            if ENDPOINT_LABEL_START <= dd <= ENDPOINT_LABEL_END:
                phase = "dec_2023_endpoint_labels"
            elif "2024-01-02" <= dd <= "2024-01-23":
                phase = "pre_gap_16d_tpex_only_fixed"
            elif "2024-01-24" <= dd <= "2024-04-16":
                phase = "zero_gap_50d_recovered"
            elif "2024-04-17" <= dd <= "2024-04-30":
                phase = "post_gap_10d_twse_breadth_fixed"
            else:
                phase = "clean_post_anchor_check"

            v6d = v6_rows_by_day.get(dd, {})
            new_list = top150_by_day[dd]
            old_syms = set(v6d.keys())
            new_syms = {r["symbol"] for r in new_list}
            retained = old_syms & new_syms
            added = new_syms - old_syms
            removed = old_syms - new_syms

            feat_diff_cnt = 0
            yv = yahoo_by_day[dd]
            for r in new_list:
                sym = r["symbol"]
                if sym in retained:
                    o = v6d[sym]
                    if any(str(r[c]) != o[c] for c in core1.E0_E3_TW_FEATURES_10) or any(str(yv[c]) != o[c] for c in core1.E0_E3_YAHOO_FEATURES_20):
                        feat_diff_cnt += 1

            old_br = ""
            if v6d:
                old_br = next(iter(v6d.values()))["market_breadth_60ma_bp"]
            new_br = str(breadth_by_iso[dd]["breadth_bp"])
            new_scoped = sum(1 for r in new_list if r["label_status"] == "research_candidate_scoped_action_total_return_excess")
            new_unres = len(new_list) - new_scoped
            rec = {
                "decision_date": dd,
                "phase": phase,
                "old_v6_rows": str(len(v6d)),
                "new_v7_rows": str(len(new_list)),
                "old_breadth_60ma_bp": old_br,
                "new_breadth_60ma_bp": new_br,
                "new_eligible_pool_size": str(new_list[0]["eligible_symbol_count_day"]),
                "retained_symbols": str(len(retained)),
                "added_symbols": str(len(added)),
                "removed_symbols": str(len(removed)),
                "retained_with_feature_diff": str(feat_diff_cnt),
                "new_scoped_label_candidates": str(new_scoped),
                "new_unresolved_rows": str(new_unres),
            }
            sw.writerow(rec)
            diff_summary_rows.append(rec)

    # Also build Yahoo audit for the 76 rebuilt dates cleanly via yf.build_sidecar (only needed if missing any date? All 76 dates are ALREADY in v6's 3,073 dates! Wait: let's still verify v6 has all 76 dates in yahoo audit!).
    with ZipFile(V6_BUNDLE_ZIP) as zv6:
        y_v6_dates = {r["decision_date"] for r in csv.DictReader(io.TextIOWrapper(gzip.open(zv6.open("yahoo_source_audit_by_decision_date.csv.gz")), encoding="utf-8-sig"))}
        assert set(rebuilt_dates).issubset(y_v6_dates)

    # Promote files cleanly out of _tmp
    artifacts = {}
    for fname in ("rebuilt_76days_top150_matrix.csv.gz", "recomputed_202312_endpoint_rows.csv.gz", "daily_roster_and_feature_diff_202312_202405.csv.gz"):
        src = tmp_dir / fname
        dst = OUT_DIR / fname
        os.replace(src, dst)
        artifacts[fname] = {"size_bytes": dst.stat().st_size, "sha256": sha256_file(dst)}
    shutil.rmtree(tmp_dir, ignore_errors=True)

    # Compute aggregate summary stats per phase
    phase_stats: dict[str, dict[str, int]] = {}
    for ph in ("dec_2023_endpoint_labels", "pre_gap_16d_tpex_only_fixed", "zero_gap_50d_recovered", "post_gap_10d_twse_breadth_fixed", "clean_post_anchor_check"):
        sub = [r for r in diff_summary_rows if r["phase"] == ph]
        phase_stats[ph] = {
            "days": len(sub),
            "old_v6_rows": sum(int(r["old_v6_rows"]) for r in sub),
            "new_v7_rows": sum(int(r["new_v7_rows"]) for r in sub),
            "added_symbols": sum(int(r["added_symbols"]) for r in sub),
            "removed_symbols": sum(int(r["removed_symbols"]) for r in sub),
            "retained_with_feature_diff": sum(int(r["retained_with_feature_diff"]) for r in sub),
            "new_scoped_label_candidates": sum(int(r["new_scoped_label_candidates"]) for r in sub),
            "new_unresolved_rows": sum(int(r["new_unresolved_rows"]) for r in sub),
        }

    report = {
        "status": "passed_full_affected_2024_recovery_v2",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "clean_boundary_checks": {
            "v12_breadth_clean_days_checked": clean_breadth_days,
            "w1_w5_patched_breadth_days_checked_0_diff": w1_breadth_days,
            "pre_hole_20231016_20231229_feature_roster_rows_0_diff": pre_feat_checked,
            "post_hole_20240502_20240628_feature_roster_rows_0_diff": post_feat_checked,
            "post_hole_20240502_20240628_non_overlay_labels_0_diff": post_label_checked,
        },
        "forensic_20240111_2330": sym_2330_20240111,
        "phase_summary": phase_stats,
        "rebuilt_76days_label_status_counts": dict(label_76_counts),
        "dec_2023_endpoint_label_transitions": dict(dec_transition_counts),
        "artifacts": artifacts,
    }
    (OUT_DIR / "full_affected_recovery_report_v2.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("Step A COMPLETE! Phase summary:", json.dumps(phase_stats, ensure_ascii=False))
    print("2024-01-11 2330:", json.dumps(sym_2330_20240111, ensure_ascii=False))
    print("Dec 2023 transitions:", json.dumps(dict(dec_transition_counts), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
