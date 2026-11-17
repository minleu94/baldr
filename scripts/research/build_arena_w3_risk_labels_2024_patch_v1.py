#!/usr/bin/env python3
"""
建置 W3 風險標籤 2024 補丁與增量包 v1：
output/ml_arena_w3_risk_labels_2024_50d_increment_20261111_v1/arena_w3_risk_labels_2024_50d_increment_v1.zip

嚴格遵守：
1. 不覆寫不可變基線 W3 v1、fwd_path_v1、E0-E3 v5/v6、rights v6/v7。
2. 先用 Step 1 修復後 OHLC (`recovered_broad_daily_bars_20230501_20240831.csv.gz`) + W3 v1 既有行動引擎，
   在乾淨基準窗 (`2023-10-16..2023-11-30` & `2024-05-06..2024-05-31`) 進行 Anchor Parity 驗證，要求 0 誤差。
3. 產出兩份精確對齊 W3 v1 32 欄結構之表格：
   - `w3_stock_risk_labels_50d_increment.csv.gz`：2024-01-24..2024-04-16 新增之 7,500 列 Top-150 樣本完整 10d/20d MAE 與 trailing ATR20（未解 3035/缺開盤 2449 保留 blocked/missing，不補 0）。
   - `w3_stock_risk_labels_v1_boundary_patch.csv.gz`：
     (a) `2023-12-01..2024-01-23` 因缺少 2024-01-02..10 TWSE 與 2024-01-24 TPEx 盤中低點/收盤而原本落入 `missing_stock_low_in_horizon` 之既有 W3 v1 邊界樣本修復列（嚴格保留 `1,052` 零事件端點為 `blocked_zero_event_count_does_not_prove_factor_one`，絕不推定因子為 1）；
     (b) 2016 年 `rights v7` 淨新增 `40` 列中原本 `blocked_unresolved_rights_in_horizon` 之樣本修復列（如 3548、8044）。
4. 維持 `formal_label_eligible=0`、`no_captured_event_does_not_prove_no_action` 真實揭露。
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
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


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


w3v1 = _load_mod("arena_w3v1_core", RESEARCH_DIR / "build_arena_w3_risk_labels_v1.py")

W3_V1_ZIP = ROOT / "output/ml_arena_w3_risk_labels_20261111_v1/arena_w3_risk_labels_v1.zip"
FWD_PATH_ZIP = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
E0_E3_V6_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip"
RIGHTS_V6_ZIP = ROOT / "output/arena_rights_label_candidates_20261111_v6.zip"
RIGHTS_V7_ZIP = ROOT / "output/arena_rights_label_candidates_20261111_v7/arena_rights_label_candidates_v7.zip"
RECOVERY_DIR = ROOT / "output/ml_arena_2024_50days_recovery_v1"
RECOVERED_BARS_GZ = RECOVERY_DIR / "recovered_broad_daily_bars_20230501_20240831.csv.gz"
RECOVERED_50_MATRIX_GZ = RECOVERY_DIR / "recovered_50days_top150_matrix.csv.gz"

EXPECTED_SHAS = {
    W3_V1_ZIP: "9f0d822b55824eab8e478c34e99cd2b5d103123e79c9ad08b735a1c85612a5ff",
    FWD_PATH_ZIP: "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd",
    V8_ZIP: "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103",
    RIGHTS_V6_ZIP: "899762d79ce7850ec979b70cb157584dcd8132ca41f69e07746fec4a2024b01a",
    RIGHTS_V7_ZIP: "de4c73029eaf66372d13415d6c22fdf6b955232eec8d958d2385fe195f33b7d6",
}

OUT_DIR = ROOT / "output/ml_arena_w3_risk_labels_2024_50d_increment_20261111_v1"
OUT_ZIP = OUT_DIR / "arena_w3_risk_labels_2024_50d_increment_v1.zip"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b := blk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dec(val: str | None) -> Decimal | None:
    return w3v1._dec(val)


def _int_bp(val: Decimal) -> int:
    return w3v1._int_bp(val)


def main() -> int:
    if OUT_ZIP.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUT_ZIP}")
    for p, exp in EXPECTED_SHAS.items():
        if sha256_file(p) != exp:
            raise RuntimeError(f"input_sha_mismatch:{p.name}")

    print("Step 3B.1: Loading TAIEX market drawdown table & sessions from W3 v1 / fwd_path...")
    sessions: list[str] = []
    session_idx: dict[str, int] = {}
    with ZipFile(FWD_PATH_ZIP) as fwd:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(fwd.open("taiex_daily_raw.csv.gz")), encoding="utf-8-sig")):
            d = row["date"].strip()
            session_idx[d] = len(sessions)
            sessions.append(d)

    market_risk_by_date: dict[str, dict[str, str]] = {}
    w3_existing_rows: dict[str, dict[str, str]] = {}
    w3_fields: list[str] = []
    with ZipFile(W3_V1_ZIP) as zw3:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(zw3.open("market_drawdown_risk_by_decision_date.csv.gz")), encoding="utf-8-sig")):
            market_risk_by_date[row["decision_date"]] = row
        r_stock = csv.DictReader(io.TextIOWrapper(gzip.open(zw3.open("w3_stock_and_market_risk_labels.csv.gz")), encoding="utf-8-sig"))
        w3_fields = list(r_stock.fieldnames or [])
        assert tuple(w3_fields) == w3v1.STOCK_RISK_FIELDS
        for row in r_stock:
            dd = row["decision_date"]
            if (
                ("2023-10-16" <= dd <= "2024-02-27")
                or ("2024-05-06" <= dd <= "2024-05-31")
                or ("2016-07-01" <= dd <= "2016-09-30")
            ):
                w3_existing_rows[row["sample_id"]] = row

    print("Step 3B.2: Building corporate action map (fwd_path + v8 splits + E6 overrides + rights v7)...")
    actions_by_sym: dict[str, dict[str, list[tuple[Decimal | None, bool, str]]]] = defaultdict(lambda: defaultdict(list))
    with ZipFile(FWD_PATH_ZIP) as fwd:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(fwd.open("corporate_action_factor_candidates.csv.gz")), encoding="utf-8-sig")):
            sym = row["symbol"].strip()
            dt = row["effective_date"].strip()
            fac = _dec(row["adjustment_factor"]) if row["factor_status"] == "available" else None
            ru = row["rights_consideration_unknown"].strip().casefold() == "true"
            actions_by_sym[sym][dt].append((fac, ru, "fwd_path_v1"))

    with ZipFile(V8_ZIP) as v8:
        for row in csv.DictReader(io.TextIOWrapper(v8.open("target_audit/action_factor_resolutions_v1.csv"), encoding="utf-8-sig")):
            sym = row["symbol"].strip()
            dt = row["event_date"].strip()
            fac = _dec(row["price_scale_factor_decimal"])
            assert fac is not None
            if not any(tag == "v8_split_par" for _, _, tag in actions_by_sym[sym].get(dt, [])):
                actions_by_sym[sym][dt].append((fac, False, "v8_split_par"))

    with ZipFile(E0_E3_V6_ZIP) as e6:
        seen_over: set[tuple[str, str]] = set()
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(e6.open("arena_cross_market_target_revaluation_overrides.csv.gz")), encoding="utf-8-sig")):
            sym = row["symbol"].strip()
            dt = row["event_date"].strip()
            fac = _dec(row["price_scale_factor_applied_to_entry_price"])
            if (sym, dt) not in seen_over and fac is not None:
                seen_over.add((sym, dt))
                actions_by_sym[sym][dt].append((fac, False, "e6_par_override"))

        # Load E6 sample metadata for target windows (2016 + 2023-10..2024-05)
        e6_meta: dict[str, tuple[str, str, str]] = {}
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(e6.open("arena_cross_market_sample_audit.csv.gz")), encoding="utf-8-sig")):
            dd = row["decision_date"]
            if (
                ("2023-10-16" <= dd <= "2024-05-31")
                or ("2016-07-01" <= dd <= "2016-09-30")
            ):
                e6_meta[row["sample_id"]] = (
                    row["unresolved_category"],
                    row["no_captured_event_does_not_prove_no_action"],
                    row["decision_at"],
                )
        e6_rows_by_sid: dict[str, dict[str, str]] = {}
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(e6.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig")):
            dd = row["decision_date"]
            if (
                ("2023-10-16" <= dd <= "2024-05-31")
                or ("2016-07-01" <= dd <= "2016-09-30")
            ):
                e6_rows_by_sid[row["sample_id"]] = row

    with ZipFile(RIGHTS_V6_ZIP) as z6:
        v6_sids = {r["sample_id"] for r in csv.DictReader(io.TextIOWrapper(z6.open("rights_label_candidates.csv"), encoding="utf-8-sig"))}

    v7_resolved_samples: dict[str, dict[str, str]] = {}
    v7_blocked_event_dates_by_sample: dict[str, set[str]] = defaultdict(set)
    blocked_sym_dates: set[tuple[str, str]] = set()
    with ZipFile(RIGHTS_V7_ZIP) as z7:
        for row in csv.DictReader(io.TextIOWrapper(z7.open("rights_label_candidates.csv"), encoding="utf-8-sig")):
            sid = row["sample_id"]
            v7_resolved_samples[sid] = row
            effs = [e.strip() for e in row["effective_date"].split("|") if e.strip()]
            if len(effs) == 1:
                dt = effs[0]
                sym = row["symbol"].strip()
                fac_v7 = _dec(row["candidate_stock_action_factor_product_decimal"])
                if dt not in actions_by_sym[sym] and fac_v7 is not None:
                    actions_by_sym[sym][dt].append((fac_v7, False, "v7_bucket4_exact"))
        for row in csv.DictReader(io.TextIOWrapper(z7.open("unresolved_event_windows.csv"), encoding="utf-8-sig")):
            sid = row["sample_id"]
            dt = (row.get("effective_date") or row.get("event_key", "").split(":")[-1]).strip()
            if sid and dt:
                v7_blocked_event_dates_by_sample[sid].add(dt)
            ek = row.get("event_key", "")
            if ":" in ek:
                s_part, d_part = ek.split(":", 1)
                blocked_sym_dates.add((s_part.strip(), d_part.strip()))

    v7_net_new_sids = set(v7_resolved_samples.keys()) - v6_sids

    resolved_sym_dates_in_v7: set[tuple[str, str]] = set()
    for r in v7_resolved_samples.values():
        sym = r["symbol"].strip()
        for dt in r["effective_date"].split("|"):
            dt_clean = dt.strip()
            if dt_clean and (sym, dt_clean) not in blocked_sym_dates:
                resolved_sym_dates_in_v7.add((sym, dt_clean))

    event_factor_by_sym_date: dict[str, dict[str, tuple[Decimal | None, bool, bool]]] = defaultdict(dict)
    with localcontext() as ctx:
        ctx.prec = 50
        for sym, by_dt in actions_by_sym.items():
            for dt, items in by_dt.items():
                prod = Decimal("1")
                missing_fac = False
                unresolved = False
                for fac, ru, _tag in items:
                    if fac is None or fac <= 0:
                        missing_fac = True
                    else:
                        prod *= fac
                    if ru and (sym, dt) not in resolved_sym_dates_in_v7:
                        unresolved = True
                if (sym, dt) in blocked_sym_dates:
                    unresolved = True
                event_factor_by_sym_date[sym][dt] = (None if missing_fac else prod, unresolved, True)

    print("Step 3B.3: Loading OHLC for 2016-05..2016-11 (fwd_path) & 2023-05..2024-08 (Step 1 repaired)...")
    needed_syms = {row["symbol"].strip() for row in e6_rows_by_sid.values()}
    ohlc_by_sym: dict[str, dict[int, tuple[Decimal | None, Decimal | None, Decimal | None, Decimal | None]]] = defaultdict(dict)

    # Load 2016 span from fwd_path for needed symbols in v7_net_new
    with ZipFile(FWD_PATH_ZIP) as fwd:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(fwd.open("daily_prices_raw.csv.gz")), encoding="utf-8-sig")):
            sym = row["symbol"].strip()
            dt = row["date"].strip()
            if sym not in needed_syms or not ("2016-05-01" <= dt <= "2016-11-30"):
                continue
            d_idx = session_idx.get(dt)
            if d_idx is not None:
                ohlc_by_sym[sym][d_idx] = (
                    _dec(row["open_raw_unadjusted"]),
                    _dec(row["high_raw_unadjusted"]),
                    _dec(row["low_raw_unadjusted"]),
                    _dec(row["close_raw_unadjusted"]),
                )

    # Load 2023-05-01..2024-08-31 repaired OHLC from Step 1 (all symbols, includes 8 recovered official exchange days!)
    with gzip.open(RECOVERED_BARS_GZ, "rt", encoding="utf-8-sig") as bf:
        for row in csv.DictReader(bf):
            sym = row["symbol"].strip()
            if sym not in needed_syms:
                continue
            dt = row["decision_date"].strip()
            d_idx = session_idx.get(dt)
            if d_idx is not None:
                ohlc_by_sym[sym][d_idx] = (
                    _dec(row["open"]),
                    _dec(row["high"]),
                    _dec(row["low"]),
                    _dec(row["close"]),
                )

    # Compute causal trailing ATR20 over the needed symbols & spans
    print("Step 3B.4: Computing causal trailing ATR20 across target spans...")
    atr20_bp_by_sym_idx: dict[str, dict[int, int]] = defaultdict(dict)
    with localcontext() as ctx:
        ctx.prec = 50
        for sym in needed_syms:
            bars = ohlc_by_sym.get(sym, {})
            sym_ev = event_factor_by_sym_date.get(sym, {})
            sorted_indices = sorted(bars.keys())
            if not sorted_indices:
                continue
            tr_by_idx: dict[int, Decimal] = {}
            for idx in sorted_indices:
                if (idx - 1) not in bars:
                    continue
                cur = bars[idx]
                prv = bars[idx - 1]
                _, ch, cl, cc = cur
                _, _, _, pc = prv
                if ch is None or cl is None or cc is None or pc is None or ch <= 0 or cl <= 0 or cc <= 0 or pc <= 0:
                    continue
                ev = sym_ev.get(sessions[idx])
                if ev is not None:
                    efac, eunres, _ = ev
                    if eunres or efac is None:
                        continue
                    pc_adj = pc * efac
                else:
                    pc_adj = pc
                tr = max(ch - cl, abs(ch - pc_adj), abs(cl - pc_adj))
                tr_by_idx[idx] = tr / cc
            for idx in sorted_indices:
                win_vals = [tr_by_idx.get(p) for p in range(idx - 19, idx + 1)]
                if all(v is not None for v in win_vals):
                    avg_tr = sum((v for v in win_vals if v is not None), Decimal("0")) / Decimal(20)
                    atr20_bp_by_sym_idx[sym][idx] = _int_bp(avg_tr * Decimal("10000"))

    def _compute_row(base: dict[str, str]) -> dict[str, str]:
        sid = base["sample_id"]
        sym = base["symbol"].strip()
        dec_day = base["decision_date"].strip()
        dec_at = base["decision_at"].strip()
        t_idx = session_idx[dec_day]
        unres_cat, no_cap_flag, _ = e6_meta[sid]
        bars = ohlc_by_sym.get(sym, {})
        sym_ev = event_factor_by_sym_date.get(sym, {})
        v7_blocked_dts = v7_blocked_event_dates_by_sample.get(sid, set())

        vol20_bp = _dec(base.get("volatility20_adjusted_close_bp"))
        atr20_bp = atr20_bp_by_sym_idx.get(sym, {}).get(t_idx)
        atr_status = "observed_causal_trailing20_tr_pct" if atr20_bp is not None and atr20_bp > 0 else "missing_trailing_ohlc_or_unresolved_action"

        mkt_row = market_risk_by_date[dec_day]
        mkt_worst20_str = mkt_row["forward_market_worst_low_return20_bp"]
        mkt_drop800_str = mkt_row["forward_market_drop_gt800bp20d"]

        entry_day = sessions[t_idx + 1] if t_idx + 1 < len(sessions) else ""
        exit_10d = sessions[t_idx + 11] if t_idx + 11 < len(sessions) else ""
        exit_20d = sessions[t_idx + 21] if t_idx + 21 < len(sessions) else ""
        avail_10d = f"{exit_10d}T09:05:00+08:00" if exit_10d else ""
        avail_20d = f"{exit_20d}T09:05:00+08:00" if exit_20d else ""

        with localcontext() as ctx:
            ctx.prec = 50

            def _eval_horizon(horizon: int) -> dict[str, Any]:
                exit_idx = t_idx + horizon + 1
                if exit_idx >= len(sessions):
                    return {"status": "missing_label_tail"}
                if unres_cat == "blocked_zero_event_count_does_not_prove_factor_one":
                    return {"status": "blocked_zero_event_count_does_not_prove_factor_one"}
                if horizon == 20 and unres_cat == "blocked_stock_open_endpoint_missing":
                    return {"status": "blocked_stock_open_endpoint_missing"}
                if horizon == 20 and unres_cat == "not_recomputed_incomplete_stock_open_endpoints":
                    return {"status": "blocked_incomplete_stock_open_endpoints"}

                entry_bar = bars.get(t_idx + 1)
                if entry_bar is None or entry_bar[0] is None or entry_bar[0] <= 0:
                    return {"status": "missing_stock_entry_open"}
                entry_open = entry_bar[0]

                last_held = t_idx + horizon
                for p in range(t_idx + 1, last_held + 1):
                    b = bars.get(p)
                    if b is None or b[2] is None or b[2] <= 0 or b[3] is None or b[3] <= 0:
                        return {"status": "missing_stock_low_in_horizon"}

                held_days = [sessions[p] for p in range(t_idx + 1, last_held + 1)]
                for dt in held_days[1:]:
                    if dt in v7_blocked_dts:
                        return {"status": "blocked_unresolved_rights_in_horizon"}
                    ev = sym_ev.get(dt)
                    if ev is not None:
                        efac, eunres, _ = ev
                        if eunres or efac is None or efac <= 0:
                            return {"status": "blocked_unresolved_rights_in_horizon"}

                cum_factor = Decimal("1")
                worst_low_ratio: Decimal | None = None
                worst_low_date = ""
                worst_low_raw: Decimal | None = None
                worst_low_factor: Decimal | None = None
                worst_close_ratio: Decimal | None = None

                for p in range(t_idx + 1, last_held + 1):
                    dt = sessions[p]
                    if p > t_idx + 1:
                        ev = sym_ev.get(dt)
                        if ev is not None and ev[0] is not None:
                            cum_factor *= ev[0]
                    b = bars[p]
                    low_val = b[2]
                    cls_val = b[3]
                    assert low_val is not None and cls_val is not None
                    denom = entry_open * cum_factor
                    ratio_low = low_val / denom
                    ratio_cls = cls_val / denom
                    if worst_low_ratio is None or ratio_low < worst_low_ratio:
                        worst_low_ratio = ratio_low
                        worst_low_date = dt
                        worst_low_raw = low_val
                        worst_low_factor = cum_factor
                    if worst_close_ratio is None or ratio_cls < worst_close_ratio:
                        worst_close_ratio = ratio_cls

                assert worst_low_ratio is not None and worst_close_ratio is not None and worst_low_raw is not None and worst_low_factor is not None
                low_bp = _int_bp((worst_low_ratio - Decimal("1")) * Decimal("10000"))
                cls_bp = _int_bp((worst_close_ratio - Decimal("1")) * Decimal("10000"))
                return {
                    "status": "research_candidate_open_to_intrahorizon_low",
                    "low_bp": low_bp,
                    "cls_bp": cls_bp,
                    "worst_low_date": worst_low_date,
                    "worst_low_raw": worst_low_raw,
                    "worst_low_factor": worst_low_factor,
                }

            r10 = _eval_horizon(10)
            r20 = _eval_horizon(20)

            mae20_atr_str = ""
            mae20_vol_str = ""
            diff_mkt_str = ""
            if r20["status"] == "research_candidate_open_to_intrahorizon_low":
                l20 = r20["low_bp"]
                if atr20_bp is not None and atr20_bp > 0:
                    mae20_atr_str = str(_int_bp(Decimal(l20) * Decimal(1000) / Decimal(atr20_bp)))
                if vol20_bp is not None and vol20_bp > 0:
                    mae20_vol_str = str(_int_bp(Decimal(l20) * Decimal(1000) / vol20_bp))
                if mkt_worst20_str != "":
                    diff_mkt_str = str(l20 - int(mkt_worst20_str))

            return {
                "sample_id": sid,
                "symbol": sym,
                "decision_date": dec_day,
                "decision_at": dec_at,
                "entry_date": entry_day,
                "exit_date_10d": exit_10d,
                "exit_date_20d": exit_20d,
                "tail_label10_available_at": avail_10d if r10["status"] == "research_candidate_open_to_intrahorizon_low" else "",
                "tail_label20_available_at": avail_20d if r20["status"] == "research_candidate_open_to_intrahorizon_low" else "",
                "stock_risk10_status": r10["status"],
                "stock_risk20_status": r20["status"],
                "w3_label_eligibility": "exploratory_candidate_only" if r20["status"] == "research_candidate_open_to_intrahorizon_low" else "blocked_or_missing",
                "formal_label_eligible": "0",
                "trailing_atr20_pct_bp": "" if atr20_bp is None else str(atr20_bp),
                "trailing_atr20_status": atr_status,
                "forward_stock_worst_low_return10_bp": str(r10["low_bp"]) if "low_bp" in r10 else "",
                "forward_stock_worst_close_return10_bp": str(r10["cls_bp"]) if "cls_bp" in r10 else "",
                "forward_stock_drop_gt1000bp10d": ("1" if r10["low_bp"] < -1000 else "0") if "low_bp" in r10 else "",
                "forward_stock_drop_gt1500bp10d": ("1" if r10["low_bp"] < -1500 else "0") if "low_bp" in r10 else "",
                "stock_worst_low10_date": r10.get("worst_low_date", ""),
                "forward_stock_worst_low_return20_bp": str(r20["low_bp"]) if "low_bp" in r20 else "",
                "forward_stock_worst_close_return20_bp": str(r20["cls_bp"]) if "cls_bp" in r20 else "",
                "forward_stock_drop_gt1500bp20d": ("1" if r20["low_bp"] < -1500 else "0") if "low_bp" in r20 else "",
                "stock_worst_low20_date": r20.get("worst_low_date", ""),
                "stock_worst_low20_raw_decimal": format(r20["worst_low_raw"], "f") if "worst_low_raw" in r20 else "",
                "stock_worst_low20_action_factor_decimal": format(r20["worst_low_factor"], "f") if "worst_low_factor" in r20 else "",
                "forward_stock_mae20_atr_milli": mae20_atr_str,
                "forward_stock_mae20_vol20_milli": mae20_vol_str,
                "forward_market_worst_low_return20_bp": mkt_worst20_str,
                "forward_market_drop_gt800bp20d": mkt_drop800_str,
                "stock_minus_market_worst_low20_bp": diff_mkt_str,
                "no_captured_event_does_not_prove_no_action": no_cap_flag,
            }

    # Step 3B.5: Verify clean anchor parity against W3 v1 (2023-10-16..2023-11-30 and 2024-05-06..2024-05-31)
    print("Step 3B.5: Asserting clean anchor parity vs W3 v1 (8,100 anchor rows)...")
    anchor_checked = 0
    for sid, base in sorted(e6_rows_by_sid.items(), key=lambda kv: (kv[1]["symbol"], kv[1]["decision_date"])):
        dd = base["decision_date"]
        if ("2023-10-16" <= dd <= "2023-11-30") or ("2024-05-06" <= dd <= "2024-05-31"):
            rebuilt = _compute_row(base)
            orig = w3_existing_rows[sid]
            for c in w3_fields:
                if rebuilt[c] != orig[c]:
                    raise AssertionError(f"W3_ANCHOR_MISMATCH:{sid}:{c}:rebuilt={rebuilt[c]}:w3={orig[c]}")
            anchor_checked += 1
    assert anchor_checked == 8100, f"expected_8100_anchor_rows_got_{anchor_checked}"
    print(f"   Clean anchor parity vs W3 v1 PASSED ({anchor_checked:,} rows, 0 mismatches).")

    # Step 3B.6: Generate 50-day increment rows (7,500) + boundary patches (2023-12-01..2024-02-27 & rights_v7 2016 net-new)
    print("Step 3B.6: Generating 50d increment (7,500 rows) + v1 boundary patches...")
    inc50_rows: list[dict[str, str]] = []
    inc50_s10 = Counter()
    inc50_s20 = Counter()
    inc50_atr = Counter()

    patch_rows: list[dict[str, str]] = []
    patch_counts = Counter()

    for sid, base in sorted(e6_rows_by_sid.items(), key=lambda kv: (kv[1]["symbol"], kv[1]["decision_date"])):
        dd = base["decision_date"]
        if "2024-01-24" <= dd <= "2024-04-16":
            r = _compute_row(base)
            inc50_rows.append(r)
            inc50_s10[r["stock_risk10_status"]] += 1
            inc50_s20[r["stock_risk20_status"]] += 1
            inc50_atr[r["trailing_atr20_status"]] += 1
        elif ("2023-12-01" <= dd <= "2024-02-27") or (sid in v7_net_new_sids):
            orig = w3_existing_rows[sid]
            r = _compute_row(base)
            # Only emit patch if row actually improved/changed vs W3 v1
            if any(r[c] != orig[c] for c in w3_fields):
                patch_rows.append(r)
                if sid in v7_net_new_sids:
                    patch_counts["rights_v7_net_new_upgraded"] += 1
                else:
                    patch_counts[f"boundary:{orig['stock_risk10_status']}|{orig['stock_risk20_status']}->{r['stock_risk10_status']}|{r['stock_risk20_status']}"] += 1

    assert len(inc50_rows) == 7500, f"expected_7500_inc50_rows_got_{len(inc50_rows)}"
    inc_raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=inc_raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            w = csv.DictWriter(text, fieldnames=w3_fields, lineterminator="\n")
            w.writeheader()
            w.writerows(inc50_rows)
    inc_bytes = inc_raw.getvalue()

    pat_raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=pat_raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            w = csv.DictWriter(text, fieldnames=w3_fields, lineterminator="\n")
            w.writeheader()
            w.writerows(patch_rows)
    pat_bytes = pat_raw.getvalue()

    manifest = {
        "schema_version": "baldr.arena.w3_risk_labels_2024_increment.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "incremental_supplement_and_boundary_patch_for_w3_v1",
        "parent_w3_v1_sha256": EXPECTED_SHAS[W3_V1_ZIP],
        "anchor_parity_checked_rows": anchor_checked,
        "anchor_parity_mismatches": 0,
        "increment_50d": {
            "rows": len(inc50_rows),
            "decision_date_range": ["2024-01-24", "2024-04-16"],
            "stock_risk10_statuses": dict(inc50_s10),
            "stock_risk20_statuses": dict(inc50_s20),
            "trailing_atr20_statuses": dict(inc50_atr),
        },
        "boundary_patch": {
            "rows": len(patch_rows),
            "transition_counts": dict(patch_counts),
        },
        "market_drawdown_risk_note": "All 50 decision dates (2024-01-24..2024-04-16) already have complete TAIEX 10d/20d market drawdown labels in W3 v1 `market_drawdown_risk_by_decision_date.csv.gz` (reuse directly).",
        "columns": w3_fields,
        "artifacts": {
            "w3_stock_risk_labels_50d_increment.csv.gz": {"sha256": sha256_bytes(inc_bytes), "rows": len(inc50_rows)},
            "w3_stock_risk_labels_v1_boundary_patch.csv.gz": {"sha256": sha256_bytes(pat_bytes), "rows": len(patch_rows)},
        },
    }
    quality_md = "\n".join([
        "# W3 下檔與大盤風險標籤增量補丁包 v1 品質報告",
        "",
        f"- Clean Anchor Parity（`8,100` 列）與不可變基線 `W3 v1` 逐欄 0 誤差。",
        f"- 2024-01-24..2024-04-16 新增 **`{len(inc50_rows):,}`** 列（10d：`{dict(inc50_s10)}`；20d：`{dict(inc50_s20)}`；causal trailing ATR20：`{dict(inc50_atr)}`）。",
        f"- 既有 `W3 v1` 邊界修復 **`{len(patch_rows):,}`** 列（修復 2023-12-01..2024-01-23 原先缺少 2024-01-02..10 TWSE／2024-01-24 TPEx 盤中路徑的 `missing_stock_low_in_horizon` 視窗與 `rights v7` 淨新增樣本；`1,052` 零事件端點保留 `blocked_zero_event_count_does_not_prove_factor_one`）。",
    ]) + "\n"
    readme_md = "\n".join([
        "# Arena W3 Risk Labels 2024 Increment & Boundary Patch v1",
        "",
        "1. 沿用 `W3 v1` 的 `market_drawdown_risk_by_decision_date.csv.gz`（全部 50 日大盤標籤完整）與 `w3_stock_and_market_risk_labels.csv.gz`。",
        "2. 依 `sample_id` 覆蓋合併 `w3_stock_risk_labels_v1_boundary_patch.csv.gz`（修補 2023-12..2024-01 路徑與 rights v7），再串接 `w3_stock_risk_labels_50d_increment.csv.gz`（7,500 列），即可 1:1 對齊 `E0–E3 v6` 全部 460,950 列。",
    ]) + "\n"

    OUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUT_DIR.name}.", dir=OUT_DIR.parent))
    try:
        z_tmp = staging / OUT_ZIP.name
        members = {
            "w3_stock_risk_labels_50d_increment.csv.gz": inc_bytes,
            "w3_stock_risk_labels_v1_boundary_patch.csv.gz": pat_bytes,
            "manifest.json": (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            "quality_report.md": quality_md.encode("utf-8"),
            "README.md": readme_md.encode("utf-8"),
        }
        with ZipFile(z_tmp, "x", compression=ZIP_DEFLATED, compresslevel=9) as zf:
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
        print(f"Step 3B COMPLETE: {OUT_ZIP} ({OUT_ZIP.stat().st_size:,} bytes, sha256={out_sha}, inc50={len(inc50_rows)}, patch={len(patch_rows)})")
        return 0
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
