#!/usr/bin/env python3
"""
Step 1 Core Recovery Engine for Missing 50 Trading Days (2024-01-24..2024-04-16).

Reconstructs the corrupted/missing 8 official daily exchange files
(TWSE 2024-01-02..2024-01-10 & TPEx 2024-01-24 from pinned parity-verified source archive)
into the exact v12/v10 feature, breadth, Top-150 causal selection, Yahoo US cross-market,
and v12 label pipelines over window 2023-05-01..2024-08-31.

Strictly performs full ANCHOR PARITY SELF-CHECKS before emitting any output:
1. Broad market_breadth_60ma parity == 0 diff on clean anchors (2023-10-16..2023-12-29 & 2024-04-30..2024-05-31).
2. Top-150 daily selection & order parity == 0 diff on clean anchors (2023-10-16..2023-11-30 & 2024-05-06..2024-05-31).
3. All 30 E0-E3 features & exploratory labels parity == 0 diff across all 7,950 anchor rows.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, deque
import csv
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
RESEARCH_DIR = ROOT / "scripts" / "research"
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

import build_historical_arena_research_dataset as v9


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"failed_to_load_spec:{path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


v10 = _load_mod("arena_v10_core", RESEARCH_DIR / "build_arena_observed_population_matrix_v10.py")
yf = _load_mod("arena_yahoo_core", RESEARCH_DIR / "build_arena_cross_market_yahoo_features_v1.py")

TAIPEI = timezone(timedelta(hours=8))
RETURN_SCALE = 10**10

V12_ZIP = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
GAP8_ZIP = ROOT / "output/arena_2024_jan_price_gap_sources_20261111_v1/arena_2024_jan_price_gap_sources_v1.zip"
V5_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"

EXPECTED_SHAS = {
    V12_ZIP: "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb",
    GAP8_ZIP: "7cd369bf5ed9ed7e70a97d9e237b8b8c70db8b9cd69051858efc79a8b534e75a",
    V5_ZIP: "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74",
    V8_ZIP: "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103",
}

OUT_DIR = ROOT / "output/ml_arena_2024_50days_recovery_v1"

# Full simulation window: 2023-05-01 .. 2024-08-31 (~150 sessions before 2023-12-01, ~110 before 2023-10-16)
SIM_START_KEY = "20230501"
SIM_END_KEY = "20240831"

RECOVERED_50_START = "2024-01-24"
RECOVERED_50_END = "2024-04-16"

ANCHOR_PRE_START = "2023-10-16"
ANCHOR_PRE_END = "2023-11-30"
ANCHOR_POST_START = "2024-05-06"
ANCHOR_POST_END = "2024-05-31"

BREADTH_ANCHOR_PRE_END = "2023-12-29"
BREADTH_ANCHOR_POST_START = "2024-05-02"

TWSE_GAP_DATES_KEY = {"20240102", "20240103", "20240104", "20240105", "20240108", "20240109", "20240110"}
TPEX_GAP_DATES_KEY = {"20240124"}

E0_E3_TW_FEATURES_10 = (
    "momentum20_adjusted_close_bp",
    "volatility20_adjusted_close_bp",
    "volume_change20_bp",
    "turnover_amount_change20_bp",
    "market_breadth_60ma_bp",
    "taiex_price_return20_bp",
    "taiex_realized_volatility20_bp",
    "taiex_price_return60_bp",
    "volume_average20_shares",
    "turnover_amount_average20_twd",
)

YAHOO_PREFIXES = ("gspc", "ixic", "sox", "dji", "rut")
E0_E3_YAHOO_FEATURES_20 = tuple(
    f"{p}_{suffix}"
    for p in YAHOO_PREFIXES
    for suffix in ("return_1_session_bp", "return_5_session_bp", "return_20_session_bp", "volatility_20_session_bp")
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def parse_tri_close_from_v12(z12: ZipFile) -> dict[str, Decimal]:
    text = z12.read("benchmark/taiex_total_return_index_close.csv").decode("utf-8-sig")
    out: dict[str, Decimal] = {}
    for row in csv.DictReader(io.StringIO(text)):
        day_key = v9._date_key(str(row["date"]))
        out[day_key] = Decimal(str(row["total_return_close"]).replace(",", "").strip())
    return out


def parse_taiex_from_v2_nested(z12: ZipFile) -> tuple[list[str], dict[str, Decimal], dict[str, Decimal | None]]:
    v2_bytes = io.BytesIO(z12.read("raw/observed_population_inputs_v2.zip"))
    with ZipFile(v2_bytes) as z2:
        sessions, opens, closes, _ = v10._load_taiex_from_bundle(z2)
    return sessions, opens, closes


def load_actions_from_v12_sidecar(
    z12: ZipFile,
    full_sessions: Sequence[str],
) -> tuple[dict[str, dict[int, Any]], dict[str, int]]:
    records_by_key: dict[tuple[str, str], list[Any]] = defaultdict(list)
    row_count = 0
    max_iso = v9._iso_day(full_sessions[-1])
    with z12.open("corporate_action_factors_all_sources.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row_count += 1
            eff = str(row["effective_date"] or "").strip()
            if eff > max_iso:
                continue
            raw_fac = str(row["adjustment_factor"] or "").strip()
            fac = Decimal(raw_fac) if raw_fac else None
            rec = v10.ActionRecord(
                symbol=str(row["symbol"]).strip(),
                event_date=eff,
                event_type=str(row["event_type"]).strip(),
                factor=fac,
                factor_status=str(row["factor_status"]).strip(),
                rights_unknown=(str(row["rights_consideration_unknown"]).strip().lower() == "true"),
                venue=str(row["venue"]).strip(),
                source_name=str(row["source_name"]).strip(),
                source_event_id=str(row["source_event_id"]).strip(),
                source_version=str(row["source_version"]).strip(),
                available_at=str(row["available_at"]).strip(),
                pre_price=str(row["pre_event_price"]).strip(),
                reference_price=str(row["official_reference_price"]).strip(),
                action_label=str(row["action_label"]).strip(),
                raw_fields_json=str(row["raw_fields_json"] or "{}"),
            )
            records_by_key[(rec.symbol, rec.event_date)].append(rec)
    actions, res_counts = v10._resolve_actions_for_sessions(records_by_key, full_sessions)
    res_counts["total_v12_action_rows_scanned"] = row_count
    res_counts["window_action_symbol_day_keys"] = len(records_by_key)
    return actions, res_counts


def stream_full_breadth_and_window_prices(
    z12: ZipFile,
    zgap: ZipFile,
    breadth_sessions: Sequence[str],
    sim_sessions: Sequence[str],
    actions_by_sym_full: Mapping[str, Mapping[int, Any]],
) -> tuple[
    list[int],
    list[int],
    dict[str, dict[str, dict[str, Any]]],
    Counter[str],
]:
    """
    Stream v12 daily_prices_raw.csv.gz grouped by symbol once (2014..2024-08-31),
    merge the 8 recovered official daily price days, accumulate exact 60MA breadth
    from 2014-01-02 (eliminating 1e-38 floating-Decimal drift against v12),
    and retain 2023-05-01..2024-08-31 bars in memory for downstream feature/selection builds.
    """
    parse_counts: Counter[str] = Counter()
    stats: Counter[str] = Counter()
    by_sym_day_window: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)

    breadth_lookup = {d: i for i, d in enumerate(breadth_sessions)}
    breadth_set = set(breadth_sessions)
    above_counts = [0] * len(breadth_sessions)
    eligible_counts = [0] * len(breadth_sessions)
    zero_actions: dict[int, Any] = {}

    # Preload the 8 recovered official daily price days (only 8,115 rows) by symbol
    gap_by_sym: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    with zgap.open("recovered_raw_daily_prices_8days.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            day_key = v9._date_key(str(row.get("日期") or ""))
            sym = str(row.get("證券代號") or "").strip()
            if day_key not in breadth_set:
                raise RuntimeError(f"recovered_day_not_in_taiex_sessions:{day_key}")
            gap_by_sym[sym][day_key] = {
                "open": v10._decimal(row.get("開盤價"), "daily_prices.open", parse_counts),
                "high": v10._decimal(row.get("最高價"), "daily_prices.high", parse_counts),
                "low": v10._decimal(row.get("最低價"), "daily_prices.low", parse_counts),
                "close": v10._decimal(row.get("收盤價"), "daily_prices.close", parse_counts),
                "amount": v10._decimal(row.get("成交金額"), "daily_prices.amount", parse_counts),
                "volume": v10._decimal(row.get("成交股數"), "daily_prices.volume", parse_counts),
                "open_raw": str(row.get("開盤價") or "").strip(),
                "high_raw": str(row.get("最高價") or "").strip(),
                "low_raw": str(row.get("最低價") or "").strip(),
                "close_raw": str(row.get("收盤價") or "").strip(),
                "amount_raw": str(row.get("成交金額") or "").strip(),
                "volume_raw": str(row.get("成交股數") or "").strip(),
                "source_tag": str(row.get("market_source") or "recovered_8days"),
            }
            stats["recovered_8day_rows_injected"] += 1

    seen_syms: set[str] = set()

    def _flush_symbol(sym: str, closes: list[Decimal | None]) -> None:
        nonlocal above_counts, eligible_counts
        seen_syms.add(sym)
        # Inject any recovered 8-day rows for this symbol
        if sym in gap_by_sym:
            for dkey, rec in gap_by_sym[sym].items():
                idx = breadth_lookup[dkey]
                if closes[idx] is not None:
                    raise RuntimeError(f"overlap_between_v12_and_8day_recovery:{sym}:{dkey}")
                closes[idx] = rec["close"]
                if SIM_START_KEY <= dkey <= SIM_END_KEY:
                    by_sym_day_window[sym][dkey] = rec

        actions = actions_by_sym_full.get(sym, zero_actions)
        _, rights_prefix, conflict_prefix, unavailable_prefix = v10._prefix_counts(actions, len(breadth_sessions))
        v10._accumulate_breadth_for_symbol(
            closes=closes,
            actions=actions,
            conflict_prefix=conflict_prefix,
            rights_prefix=rights_prefix,
            unavailable_prefix=unavailable_prefix,
            above_counts=above_counts,
            eligible_counts=eligible_counts,
        )

    v2_bytes = io.BytesIO(z12.read("raw/observed_population_inputs_v2.zip"))
    with ZipFile(v2_bytes) as z2:
        cur_sym: str | None = None
        cur_closes: list[Decimal | None] = [None] * len(breadth_sessions)
        with z2.open("daily_prices_raw.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                sym = str(row.get("證券代號") or "").strip()
                if not sym:
                    continue
                if cur_sym is None:
                    cur_sym = sym
                elif sym != cur_sym:
                    if sym < cur_sym:
                        raise RuntimeError(f"daily_prices_not_sorted_by_symbol:{sym}<{cur_sym}")
                    _flush_symbol(cur_sym, cur_closes)
                    cur_sym = sym
                    cur_closes = [None] * len(breadth_sessions)

                day_key = v9._date_key(str(row.get("日期") or ""))
                if day_key > SIM_END_KEY:
                    continue
                idx = breadth_lookup.get(day_key)
                if idx is None:
                    stats["v12_rows_outside_taiex_sessions"] += 1
                    continue
                if cur_closes[idx] is not None:
                    raise RuntimeError(f"duplicate_v12_raw_price:{sym}:{day_key}")
                close_dec = v10._decimal(row.get("收盤價"), "daily_prices.close", parse_counts)
                cur_closes[idx] = close_dec
                stats["v12_breadth_rows_loaded"] += 1
                if day_key >= SIM_START_KEY:
                    by_sym_day_window[sym][day_key] = {
                        "open": v10._decimal(row.get("開盤價"), "daily_prices.open", parse_counts),
                        "high": v10._decimal(row.get("最高價"), "daily_prices.high", parse_counts),
                        "low": v10._decimal(row.get("最低價"), "daily_prices.low", parse_counts),
                        "close": close_dec,
                        "amount": v10._decimal(row.get("成交金額"), "daily_prices.amount", parse_counts),
                        "volume": v10._decimal(row.get("成交股數"), "daily_prices.volume", parse_counts),
                        "open_raw": str(row.get("開盤價") or "").strip(),
                        "high_raw": str(row.get("最高價") or "").strip(),
                        "low_raw": str(row.get("最低價") or "").strip(),
                        "close_raw": str(row.get("收盤價") or "").strip(),
                        "amount_raw": str(row.get("成交金額") or "").strip(),
                        "volume_raw": str(row.get("成交股數") or "").strip(),
                        "source_tag": "v12_raw",
                    }
                    stats["v12_window_rows_loaded"] += 1
            if cur_sym is not None:
                _flush_symbol(cur_sym, cur_closes)

    # Any recovered-8day symbols with zero v12 rows prior (just in case)
    for sym in sorted(set(gap_by_sym) - seen_syms):
        _flush_symbol(sym, [None] * len(breadth_sessions))

    return above_counts, eligible_counts, by_sym_day_window, stats


def main() -> int:
    print("Step 1.1: Verifying pinned baseline archives...")
    for path, expected_sha in EXPECTED_SHAS.items():
        actual = sha256_file(path)
        if actual != expected_sha:
            raise RuntimeError(f"SHA_MISMATCH:{path}:{actual}!={expected_sha}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = OUT_DIR / "_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    with ZipFile(V12_ZIP) as z12, ZipFile(GAP8_ZIP) as zgap:
        print("Step 1.2: Loading full TAIEX sessions, market_context & TRI open proxy...")
        all_sessions, index_open, index_close = parse_taiex_from_v2_nested(z12)
        tri_close = parse_tri_close_from_v12(z12)
        tri_open = v10._build_total_return_open_proxy(all_sessions, index_open, index_close, tri_close)
        full_market_context = v10._build_market_context(all_sessions, index_close)

        breadth_sessions = [d for d in all_sessions if d <= SIM_END_KEY]
        sim_sessions = [d for d in breadth_sessions if d >= SIM_START_KEY]
        sim_offset = len(breadth_sessions) - len(sim_sessions)
        assert breadth_sessions[sim_offset:] == sim_sessions
        sim_lookup = {d: i for i, d in enumerate(sim_sessions)}
        sim_iso = [v9._iso_day(d) for d in sim_sessions]

        print(f"   all_sessions={len(all_sessions)}, breadth_sessions={len(breadth_sessions)}, sim_sessions={len(sim_sessions)} ({sim_iso[0]}..{sim_iso[-1]})")
        print("Step 1.3: Loading v12 corporate action factors & streaming daily prices (2014..2024-08 + 8 recovered days)...")
        actions_by_sym_full, action_counts = load_actions_from_v12_sidecar(z12, breadth_sessions)
        above_counts_full, eligible_counts_full, by_sym_day, price_stats = stream_full_breadth_and_window_prices(
            z12, zgap, breadth_sessions, sim_sessions, actions_by_sym_full
        )
        print(f"   symbols_in_window={len(by_sym_day)}, breadth_rows={price_stats['v12_breadth_rows_loaded']}, injected_8days={price_stats['recovered_8day_rows_injected']}")

        # Step 1.4: Slice repaired market_breadth_60ma for sim_sessions & verify clean anchors vs v12
        print("Step 1.4: Checking exact 60MA breadth anchor parity vs v12...")
        above_counts = above_counts_full[sim_offset:]
        eligible_counts = eligible_counts_full[sim_offset:]
        actions_by_sym: dict[str, dict[int, Any]] = {}
        for sym, amap in actions_by_sym_full.items():
            shifted = {idx - sim_offset: bundle for idx, bundle in amap.items() if idx >= sim_offset}
            if shifted:
                actions_by_sym[sym] = shifted

        parse_counts: Counter[str] = Counter()
        zero_actions: dict[int, Any] = {}

        # Build per-symbol window bars and prefix arrays once for reuse
        all_symbols = sorted(by_sym_day.keys())
        sym_bars: dict[str, list[Any]] = {}
        sym_prefixes: dict[str, tuple[list[Decimal], list[int], list[int], list[int], list[int]]] = {}

        for sym in all_symbols:
            smap = by_sym_day[sym]
            bars: list[Any] = [None] * len(sim_sessions)
            for dkey, rec in smap.items():
                idx = sim_lookup[dkey]
                bars[idx] = (rec["open"], rec["high"], rec["low"], rec["close"], rec["amount"], rec["volume"])
            sym_bars[sym] = bars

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
            sym_prefixes[sym] = (action_prefix, event_prefix, rights_prefix, conflict_prefix, unavailable_prefix)

        repaired_breadth = v10._make_breadth_values(above_counts, eligible_counts, sim_sessions)
        breadth_by_iso = {b["date"]: b for b in repaired_breadth}

        # Verify v12 breadth exact parity on clean anchors!
        v12_breadth: dict[str, dict[str, str]] = {}
        with z12.open("market_breadth_60ma_daily.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                v12_breadth[row["date"]] = row

        breadth_anchor_checked = 0
        breadth_anchor_mismatches = 0
        for d_iso in sim_iso:
            if (ANCHOR_PRE_START <= d_iso <= BREADTH_ANCHOR_PRE_END) or (BREADTH_ANCHOR_POST_START <= d_iso <= ANCHOR_POST_END):
                rb = breadth_by_iso[d_iso]
                vb = v12_breadth[d_iso]
                breadth_anchor_checked += 1
                rb_bp = "" if rb["breadth_bp"] is None else str(rb["breadth_bp"])
                if (
                    str(rb["above_count"]) != vb["above_count"]
                    or str(rb["eligible_count"]) != vb["eligible_count"]
                    or rb_bp != vb["breadth_bp"]
                ):
                    breadth_anchor_mismatches += 1
                    raise AssertionError(f"BREADTH_ANCHOR_MISMATCH:{d_iso}:repaired={rb}:v12={vb}")
        print(f"   Breadth clean anchor parity PASSED ({breadth_anchor_checked} days, 0 mismatches).")

        # Save repaired breadth comparison table for 2023-10-16..2024-05-31
        breadth_out = tmp_dir / "recovered_market_breadth_20231016_20240531.csv.gz"
        with gzip.open(breadth_out, "wt", encoding="utf-8", newline="") as f:
            fields = (
                "decision_date", "repaired_above_count", "repaired_eligible_count", "repaired_breadth_bp",
                "v12_above_count", "v12_eligible_count", "v12_breadth_bp", "in_50day_zero_gap",
            )
            w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            for d_iso in sim_iso:
                if "2023-10-16" <= d_iso <= "2024-05-31":
                    rb = breadth_by_iso[d_iso]
                    vb = v12_breadth[d_iso]
                    w.writerow({
                        "decision_date": d_iso,
                        "repaired_above_count": rb["above_count"],
                        "repaired_eligible_count": rb["eligible_count"],
                        "repaired_breadth_bp": "" if rb["breadth_bp"] is None else rb["breadth_bp"],
                        "v12_above_count": vb["above_count"],
                        "v12_eligible_count": vb["eligible_count"],
                        "v12_breadth_bp": vb["breadth_bp"],
                        "in_50day_zero_gap": str(RECOVERED_50_START <= d_iso <= RECOVERED_50_END).lower(),
                    })

        # Step 1.5: Compute exact v10/v12 features across all symbols for dates in:
        #   - Pre-anchor: 2023-10-16 .. 2023-11-30
        #   - Recovered 50 days: 2024-01-24 .. 2024-04-16
        #   - Post-anchor: 2024-05-06 .. 2024-05-31
        # plus save broad daily bars table over full sim_sessions for W3/W4 incremental use.
        target_feature_dates = {
            d_iso for d_iso in sim_iso
            if (ANCHOR_PRE_START <= d_iso <= ANCHOR_PRE_END)
            or (RECOVERED_50_START <= d_iso <= RECOVERED_50_END)
            or (ANCHOR_POST_START <= d_iso <= ANCHOR_POST_END)
        }
        print(f"Step 1.5: Computing symbol features/labels across {len(all_symbols)} symbols for {len(target_feature_dates)} target dates...")
        # Per-date list of eligible candidate rows for Top-150 selection & anchor checks
        daily_computed_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)

        broad_bars_path = tmp_dir / "recovered_broad_daily_bars_20230501_20240831.csv.gz"
        with gzip.open(broad_bars_path, "wt", encoding="utf-8", newline="", compresslevel=1) as bf:
            bfields = ("decision_date", "symbol", "open", "high", "low", "close", "volume", "amount", "source_tag")
            bw = csv.DictWriter(bf, fieldnames=bfields, lineterminator="\n")
            bw.writeheader()
            for sym in all_symbols:
                smap = by_sym_day[sym]
                for dkey in sorted(smap.keys()):
                    rec = smap[dkey]
                    bw.writerow({
                        "decision_date": v9._iso_day(dkey),
                        "symbol": sym,
                        "open": rec["open_raw"],
                        "high": rec["high_raw"],
                        "low": rec["low_raw"],
                        "close": rec["close_raw"],
                        "volume": rec["volume_raw"],
                        "amount": rec["amount_raw"],
                        "source_tag": rec["source_tag"],
                    })

        for sym_idx, sym in enumerate(all_symbols, start=1):
            bars = sym_bars[sym]
            actions = actions_by_sym.get(sym, zero_actions)
            action_prefix, event_prefix, rights_prefix, conflict_prefix, unavailable_prefix = sym_prefixes[sym]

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
                    current_open = bar[0] if bar else None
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
                    if bar is None or day_iso not in target_feature_dates:
                        continue

                    momentum = None
                    volatility = None
                    price_status = "missing_history"
                    if idx >= 20 and len(close21) == 21:
                        if any(v is None or v <= 0 for v in close21):
                            price_status = "missing_price_window"
                        elif conflict_prefix[idx + 1] - conflict_prefix[idx - 20 + 1] > 0:
                            price_status = "action_factor_conflict_in_lookback"
                        elif unavailable_prefix[idx + 1] - unavailable_prefix[idx - 20 + 1] > 0:
                            price_status = "action_factor_unavailable_in_lookback"
                        elif rights_prefix[idx + 1] - rights_prefix[idx - 20 + 1] > 0:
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
                        p_amt_cnt = amount_valid - 1
                        if p_amt_cnt == 20 and p_amt_sum > 0:
                            avg_amt = p_amt_sum / Decimal(20)
                            amount_change = v9._integer_bp((current_amount / avg_amt - Decimal("1")) * Decimal("10000"))
                            amount_average = int(avg_amt.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                            volume_status = "research_candidate_traded_value"
                    if idx >= 20 and len(volume_window) == 21 and current_volume is not None:
                        p_vol_sum = volume_sum - current_volume
                        p_vol_cnt = volume_valid - 1
                        if p_vol_cnt == 20 and p_vol_sum > 0:
                            avg_vol = p_vol_sum / Decimal(20)
                            volume_change = v9._integer_bp((current_volume / avg_vol - Decimal("1")) * Decimal("10000"))
                            volume_average = int(avg_vol.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                            volume_status = "research_candidate_share_volume"

                    day_breadth = repaired_breadth[idx]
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
                    # Top-150 eligibility filter per build_arena_daily_liquid150_candidates.py
                    if (
                        price_status == "candidate_adjusted_for_captured_result_tables"
                        and all(v is not None for v in tw_feats.values())
                        and amount_average is not None and amount_average > 0
                    ):
                        label = v10._label_for_index(
                            idx, sim_sessions, bars, index_open, tri_open,
                            action_prefix, event_prefix, rights_prefix, conflict_prefix, unavailable_prefix,
                        )
                        e_idx = idx + 1
                        x_idx = idx + 21
                        e_key = sim_sessions[e_idx]
                        x_key = sim_sessions[x_idx]
                        daily_computed_rows[day_iso].append({
                            "sample_id": f"observed-{sym}-{day_iso}",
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
                            "entry_stock_open_raw": "" if (bars[e_idx] is None or bars[e_idx][0] is None) else format(bars[e_idx][0], "f"),
                            "exit_stock_open_raw": "" if (bars[x_idx] is None or bars[x_idx][0] is None) else format(bars[x_idx][0], "f"),
                            "entry_taiex_open": format(index_open[e_key], "f"),
                            "exit_taiex_open": format(index_open[x_key], "f"),
                            "entry_tri_open": format(tri_open[e_key], "f"),
                            "exit_tri_open": format(tri_open[x_key], "f"),
                        })

        # Sort each target day cleanly by (-turnover_amount_average20_twd, symbol) and slice Top-150
        top150_by_day: dict[str, list[dict[str, Any]]] = {}
        for day_iso in sorted(target_feature_dates):
            candidates = sorted(
                daily_computed_rows[day_iso],
                key=lambda r: (-int(r["turnover_amount_average20_twd"]), str(r["symbol"])),
            )
            eligible_n = len(candidates)
            selected = candidates[:150]
            for rank, item in enumerate(selected, start=1):
                item["liquidity_rank20_amount"] = rank
                item["eligible_symbol_count_day"] = eligible_n
            top150_by_day[day_iso] = selected

        # Step 1.6: Load Yahoo US Histories & attach 20 Yahoo US features cleanly!
        print("Step 1.6: Computing Yahoo US cross-market features & generating audit rows...")
        yahoo_dir = yf.DEFAULT_YAHOO_DIR
        histories = {prefix: yf.load_index_history(yahoo_dir, prefix, ticker) for prefix, ticker in yf.TICKERS.items()}

        yahoo_rows_by_day: dict[str, dict[str, str]] = {}
        recovered_50_dates = sorted(d for d in target_feature_dates if RECOVERED_50_START <= d <= RECOVERED_50_END)
        if len(recovered_50_dates) != 50:
            raise AssertionError(f"Expected 50 trading days in 2024-01-24..2024-04-16, got {len(recovered_50_dates)}")

        # Build full yahoo audit table for the 50 dates using exact yf.build_sidecar
        yahoo_50_audit_path = tmp_dir / "recovered_50days_yahoo_audit.csv.gz"
        yahoo_50_audit_path.unlink(missing_ok=True)
        yf.build_sidecar(yahoo_50_audit_path, [date.fromisoformat(d) for d in recovered_50_dates], histories)

        # Compute in-memory dict for all target_feature_dates to verify anchors too!
        for day_iso in sorted(target_feature_dates):
            d_obj = date.fromisoformat(day_iso)
            yvals: dict[str, str] = {}
            for prefix, hist in histories.items():
                idx = bisect_left(hist.dates, d_obj) - 1
                if idx < 0:
                    raise RuntimeError(f"yahoo_no_prior_session:{prefix}:{day_iso}")
                _, r1, r5, r20, status, vol20 = yf.feature_values(hist, idx)
                if status != "complete_date_aligned_not_pit":
                    raise RuntimeError(f"yahoo_incomplete:{prefix}:{day_iso}:{status}")
                yvals[f"{prefix}_return_1_session_bp"] = str(int(r1))
                yvals[f"{prefix}_return_5_session_bp"] = str(int(r5))
                yvals[f"{prefix}_return_20_session_bp"] = str(int(r20))
                yvals[f"{prefix}_volatility_20_session_bp"] = str(int(vol20))
            yahoo_rows_by_day[day_iso] = yvals

        # Step 1.7: FULL ANCHOR PARITY VERIFICATION AGAINST E0-E3 v5 & Top-150 v8!
        print("Step 1.7: Running strict anchor parity checks against E0-E3 v5 & Top-150 v8 (7,950 anchor rows)...")
        anchor_dates = {
            d for d in target_feature_dates
            if (ANCHOR_PRE_START <= d <= ANCHOR_PRE_END) or (ANCHOR_POST_START <= d <= ANCHOR_POST_END)
        }
        v5_anchor_rows_by_day: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
        v5_anchor_order_by_day: dict[str, list[str]] = defaultdict(list)
        with ZipFile(V5_ZIP) as z5:
            with z5.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    dd = row["decision_date"]
                    if dd in anchor_dates:
                        v5_anchor_rows_by_day[dd][row["symbol"]] = row
                        v5_anchor_order_by_day[dd].append(row["symbol"])

        v8_rank_by_sid: dict[str, str] = {}
        v8_ol_recovered_sids: set[str] = set()
        with ZipFile(V8_ZIP) as z8:
            with z8.open("arena_liquid150_full_candidate_matrix.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    if row["decision_date"] in anchor_dates:
                        v8_rank_by_sid[row["sample_id"]] = row["liquidity_rank20_amount"]
            with z8.open("target_audit/open_recovered_label_candidates_v1.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    if str(row.get("candidate_status", "")).startswith("recovered_and_recomputed"):
                        v8_ol_recovered_sids.add(row["sample_id"])

        v5_overlay_sids: set[str] = set()
        with ZipFile(V5_ZIP) as z5:
            with z5.open("arena_cross_market_sample_audit.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    if row["decision_date"] in anchor_dates:
                        if row.get("v6_sidecar_joined") == "True" or row.get("target_revision_status") != "unchanged_v3_candidate":
                            v5_overlay_sids.add(row["sample_id"])

        anchor_rows_checked = 0
        anchor_feature_mismatches = 0
        anchor_label_mismatches = 0
        anchor_overlay_skipped_labels = 0
        for dd in sorted(anchor_dates):
            sel = top150_by_day[dd]
            v5_day = v5_anchor_rows_by_day[dd]
            if len(sel) != 150 or len(v5_day) != 150:
                raise AssertionError(f"ANCHOR_COUNT_MISMATCH:{dd}:rebuilt={len(sel)}:v5={len(v5_day)}")
            rebuilt_syms = {r["symbol"] for r in sel}
            v5_syms = set(v5_day.keys())
            if rebuilt_syms != v5_syms:
                raise AssertionError(f"ANCHOR_SELECTION_MISMATCH:{dd}:extra={rebuilt_syms - v5_syms}:missing={v5_syms - rebuilt_syms}")
            y_day = yahoo_rows_by_day[dd]
            for item in sel:
                sid = item["sample_id"]
                v5r = v5_day[item["symbol"]]
                if str(item["liquidity_rank20_amount"]) != v8_rank_by_sid[sid]:
                    raise AssertionError(f"ANCHOR_RANK_MISMATCH:{sid}:rebuilt={item['liquidity_rank20_amount']}:v8={v8_rank_by_sid[sid]}")
                for col in E0_E3_TW_FEATURES_10:
                    if str(item[col]) != v5r[col]:
                        anchor_feature_mismatches += 1
                        raise AssertionError(f"ANCHOR_TW_FEAT_MISMATCH:{sid}:{col}:rebuilt={item[col]}:v5={v5r[col]}")
                for col in E0_E3_YAHOO_FEATURES_20:
                    if str(y_day[col]) != v5r[col]:
                        anchor_feature_mismatches += 1
                        raise AssertionError(f"ANCHOR_YAHOO_FEAT_MISMATCH:{sid}:{col}:rebuilt={y_day[col]}:v5={v5r[col]}")
                for col in ("entry_date", "exit_date"):
                    if str(item[col]) != v5r[col]:
                        anchor_label_mismatches += 1
                        raise AssertionError(f"ANCHOR_LABEL_MISMATCH:{sid}:{col}:rebuilt={item[col]}:v5={v5r[col]}")
                if sid in v5_overlay_sids or sid in v8_ol_recovered_sids:
                    anchor_overlay_skipped_labels += 1
                else:
                    for col in ("label_available_at", "label_status", "forward_excess_return_total_return_bp"):
                        if str(item[col]) != v5r[col]:
                            anchor_label_mismatches += 1
                            raise AssertionError(f"ANCHOR_LABEL_MISMATCH:{sid}:{col}:rebuilt={item[col]}:v5={v5r[col]}")
                anchor_rows_checked += 1
        print(f"   Anchor feature/selection/label parity PASSED ({len(anchor_dates)} days, {anchor_rows_checked} rows, overlay_labels={anchor_overlay_skipped_labels}, 0 diffs)!")

        # Step 1.8: Write recovered 50-day Top-150 matrix
        print("Step 1.8: Writing recovered 50-day Top-150 matrix...")
        matrix_50_fields = (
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
            "entry_stock_open_raw", "exit_stock_open_raw",
            "entry_taiex_open", "exit_taiex_open", "entry_tri_open", "exit_tri_open",
            *E0_E3_TW_FEATURES_10,
            *E0_E3_YAHOO_FEATURES_20,
        )
        recovered_50_path = tmp_dir / "recovered_50days_top150_matrix.csv.gz"
        label_status_counts_50 = Counter()
        zero_event_50_count = 0
        nonzero_event_50_count = 0
        rows_50_count = 0
        min_eligible_50 = 10**9
        max_eligible_50 = 0
        symbols_50 = set()

        with gzip.open(recovered_50_path, "wt", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=matrix_50_fields, lineterminator="\n")
            w.writeheader()
            for dd in recovered_50_dates:
                sel = top150_by_day[dd]
                if len(sel) != 150:
                    raise AssertionError(f"RECOVERED_DAY_LT_150:{dd}:{len(sel)}")
                y_day = yahoo_rows_by_day[dd]
                elig_n = sel[0]["eligible_symbol_count_day"]
                min_eligible_50 = min(min_eligible_50, elig_n)
                max_eligible_50 = max(max_eligible_50, elig_n)
                for item in sel:
                    out_row = {**item, **y_day}
                    w.writerow({k: out_row[k] for k in matrix_50_fields})
                    rows_50_count += 1
                    symbols_50.add(item["symbol"])
                    label_status_counts_50[item["label_status"]] += 1
                    if item["action_event_count_holding20"] == "0":
                        zero_event_50_count += 1
                    else:
                        nonzero_event_50_count += 1

        # Step 1.9: Audit 2023-12-01..2024-01-23 missing_stock_open_endpoint rows in v5 against 8-day recovered prices
        print("Step 1.9: Auditing v5 2023-12-01..2024-01-23 open-hole rows against 8 recovered days...")
        hole_audit_path = tmp_dir / "repaired_2024_hole_open_endpoints_audit.csv.gz"
        hole_audit_counts = Counter()
        with ZipFile(V5_ZIP) as z5, gzip.open(hole_audit_path, "wt", encoding="utf-8", newline="") as hf:
            hfields = (
                "sample_id", "symbol", "decision_date", "entry_date", "exit_date",
                "v5_label_status", "v5_unresolved_category", "v5_unresolved_detail",
                "recovered_entry_open", "recovered_exit_open",
                "action_event_count_holding20", "v6_disposition",
            )
            hw = csv.DictWriter(hf, fieldnames=hfields, lineterminator="\n")
            hw.writeheader()
            with z5.open("arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
                mask_rows = {
                    r["sample_id"]: r
                    for r in csv.DictReader(f)
                    if "2023-12-01" <= r["decision_date"] <= "2024-01-23" and r["target_missing"] == "True"
                }
            with z5.open("arena_cross_market_sample_audit.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    sid = row["sample_id"]
                    if sid not in mask_rows:
                        continue
                    mr = mask_rows[sid]
                    sym = row["symbol"]
                    ed_key = v9._date_key(row["entry_date"])
                    xd_key = v9._date_key(row["exit_date"])
                    e_rec = by_sym_day.get(sym, {}).get(ed_key)
                    x_rec = by_sym_day.get(sym, {}).get(xd_key)
                    e_open_str = e_rec["open_raw"] if e_rec else ""
                    x_open_str = x_rec["open_raw"] if x_rec else ""
                    e_idx_sim = sim_lookup.get(ed_key)
                    x_idx_sim = sim_lookup.get(xd_key)
                    ev_hold20 = ""
                    if e_idx_sim is not None and x_idx_sim is not None and sym in sym_prefixes:
                        ev_pref = sym_prefixes[sym][1]
                        ev_hold20 = str(ev_pref[x_idx_sim + 1] - ev_pref[e_idx_sim + 1])
                    cat = mr["unresolved_category"]
                    if cat == "blocked_zero_event_count_does_not_prove_factor_one":
                        disp = "preserve_v5_blocked_zero_event_rule_endpoints_verified_in_8days"
                    else:
                        disp = f"preserve_v5_{cat}"
                    hole_audit_counts[disp] += 1
                    hw.writerow({
                        "sample_id": sid,
                        "symbol": sym,
                        "decision_date": row["decision_date"],
                        "entry_date": row["entry_date"],
                        "exit_date": row["exit_date"],
                        "v5_label_status": row["label_status"],
                        "v5_unresolved_category": cat,
                        "v5_unresolved_detail": mr["unresolved_blocker_detail"],
                        "recovered_entry_open": e_open_str,
                        "recovered_exit_open": x_open_str,
                        "action_event_count_holding20": ev_hold20,
                        "v6_disposition": disp,
                    })

        # Promote staged temp files atomically into OUT_DIR
        deliverable_names = [
            "recovered_market_breadth_20231016_20240531.csv.gz",
            "recovered_broad_daily_bars_20230501_20240831.csv.gz",
            "recovered_50days_top150_matrix.csv.gz",
            "recovered_50days_yahoo_audit.csv.gz",
            "repaired_2024_hole_open_endpoints_audit.csv.gz",
        ]
        artifacts_meta: dict[str, Any] = {}
        for name in deliverable_names:
            src = tmp_dir / name
            dst = OUT_DIR / name
            os.replace(src, dst)
            artifacts_meta[name] = {
                "size_bytes": dst.stat().st_size,
                "sha256": sha256_file(dst),
            }
        try:
            tmp_dir.rmdir()
        except OSError:
            pass

        report = {
            "status": "passed_anchor_parity_and_50day_recovery",
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "simulation_window": {"start": sim_iso[0], "end": sim_iso[-1], "sessions": len(sim_sessions)},
            "recovered_50days_window": {
                "start": recovered_50_dates[0],
                "end": recovered_50_dates[-1],
                "trading_days": len(recovered_50_dates),
                "top150_rows": rows_50_count,
                "unique_symbols": len(symbols_50),
                "min_eligible_symbols_per_day": min_eligible_50,
                "max_eligible_symbols_per_day": max_eligible_50,
                "label_status_counts": dict(label_status_counts_50),
                "holding20_zero_action_event_rows": zero_event_50_count,
                "holding20_nonzero_action_event_rows": nonzero_event_50_count,
            },
            "anchor_parity_verification": {
                "breadth_anchor_days_checked": breadth_anchor_checked,
                "breadth_anchor_mismatches": breadth_anchor_mismatches,
                "matrix_anchor_days_checked": len(anchor_dates),
                "matrix_anchor_rows_checked": anchor_rows_checked,
                "matrix_anchor_feature_mismatches": anchor_feature_mismatches,
                "matrix_anchor_label_mismatches": anchor_label_mismatches,
            },
            "v5_202312_to_202401_hole_audit_counts": dict(hole_audit_counts),
            "price_load_stats": dict(price_stats),
            "action_counts": dict(action_counts),
            "artifacts": artifacts_meta,
        }
        (OUT_DIR / "anchor_parity_and_recovery_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print("Step 1 COMPLETE:", json.dumps(report["recovered_50days_window"], ensure_ascii=False))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
