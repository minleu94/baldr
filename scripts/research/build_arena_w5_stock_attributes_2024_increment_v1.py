#!/usr/bin/env python3
"""
建置 W5 個股屬性與雙條件分組 2024 50 日增量補充包 v1：
output/ml_arena_w5_stock_attributes_2024_50d_increment_20261111_v1/arena_w5_stock_attributes_2024_50d_increment_v1.zip

嚴格遵守：
1. 完整保留不可變基線 W5 v1（453,450 列）與歷史股數來源 v2 完全不變。
2. 沿用 `W5 v1` 完全一致的因果股數（嚴格 snapshot_date < decision_date，絕不以今日股數回填歷史）與獨立三分位（市值／流動性／波動率互不混用）：
   - 先驗證 clean anchor（`2023-10-16..2023-11-30` & `2024-05-06..2024-05-31`，8,100 列）與 `W5 v1` 主表全數 34 欄 0 誤差。
   - 依 `E0–E3 v6` 補回之 50 個交易日（2024-01-24..2024-04-16，7,500 列）產生精確對齊 `W5 v1` 34 欄之 `w5_stock_attributes_50d_increment.csv.gz`，並對接 `W1/W5 補丁`（其 `w5_regime_2x2_causal` / `w5_regime_6quad_causal` 完全一致）。
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
import gzip
import hashlib
import importlib.util
import io
import json
import math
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


w5v1 = _load_mod("arena_w5v1_core", RESEARCH_DIR / "build_arena_w5_stock_attributes_v1.py")

E0_E3_V6_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
W1_V2_ZIP = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip"
W1_PATCH_ZIP = ROOT / "output/ml_arena_w1_w5_regime_2024_patch_20261111_v1/arena_w1_w5_regime_2024_patch_v1.zip"
W5_V1_ZIP = ROOT / "output/ml_arena_w5_stock_attributes_20261111_v1/arena_w5_stock_attributes_v1.zip"
W5_SHARES_V2_ZIP = ROOT / "output/arena_w5_historical_shares_sources_20261111_v2/arena_w5_historical_shares_sources_v2.zip"
TWSE_PAR_GZ = ROOT / "output/arena_twse_action_type_gap_sources_2014_20261108_v2/twse_action_type_reference_candidates.csv.gz"
TPEX_PAR_CSV = ROOT / "output/ml_arena_tpex_par_value_event_windows_20261109_v1/tpex_par_value_exact_event_candidates.csv"
RECOVERED_BARS_GZ = ROOT / "output/ml_arena_2024_50days_recovery_v1/recovered_broad_daily_bars_20230501_20240831.csv.gz"

OUT_DIR = ROOT / "output/ml_arena_w5_stock_attributes_2024_50d_increment_20261111_v1"
OUT_ZIP = OUT_DIR / "arena_w5_stock_attributes_2024_50d_increment_v1.zip"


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

    print("Step 3D.1: Loading sessions, W1/W5 v2 + patch regime lookup, & E0-E3 v6 target spans...")
    sessions: list[str] = ["2013-12-31"]
    with ZipFile(V8_ZIP) as z8:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(z8.open("benchmark_daily_endpoints.csv.gz")), encoding="utf-8-sig")):
            sessions.append(row["session_date"].strip())
    sessions = sorted(set(sessions))
    sess_idx = {d: i for i, d in enumerate(sessions)}

    regime_by_date: dict[str, tuple[str, str, str]] = {}
    with ZipFile(W1_V2_ZIP) as zw2:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(zw2.open("market_regime_by_decision_date.csv.gz")), encoding="utf-8-sig")):
            regime_by_date[row["decision_date"].strip()] = (
                row["w5_regime_2x2_causal"].strip(),
                row["w5_regime_6quad_causal"].strip(),
                row["w5_regime_status"].strip(),
            )
    with ZipFile(W1_PATCH_ZIP) as zwp:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(zwp.open("w1_w5_market_regime_2024_patch_rows.csv.gz")), encoding="utf-8-sig")):
            regime_by_date[row["decision_date"].strip()] = (
                row["w5_regime_2x2_causal"].strip(),
                row["w5_regime_6quad_causal"].strip(),
                row["w5_regime_status"].strip(),
            )

    target_rows: list[dict[str, str]] = []
    pair_needed: set[tuple[str, str]] = set()
    by_date_indices: dict[str, list[int]] = defaultdict(list)
    with ZipFile(E0_E3_V6_ZIP) as e6:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(e6.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig")):
            dd = row["decision_date"].strip()
            if (
                ("2023-10-16" <= dd <= "2023-11-30")
                or ("2024-01-24" <= dd <= "2024-04-16")
                or ("2024-05-06" <= dd <= "2024-05-31")
            ):
                idx = len(target_rows)
                sym = row["symbol"].strip()
                target_rows.append({
                    "sample_id": row["sample_id"].strip(),
                    "symbol": sym,
                    "decision_date": dd,
                    "decision_at": row["decision_at"].strip(),
                    "turnover20": row["turnover_amount_average20_twd"].strip(),
                    "vol20": row["volatility20_adjusted_close_bp"].strip(),
                })
                pair_needed.add((sym, dd))
                by_date_indices[dd].append(idx)

    print(f"Step 3D.2: Loading repaired raw close ({len(pair_needed):,} pairs) & historical shares v2...")
    close_raw_map: dict[tuple[str, str], str] = {}
    with gzip.open(RECOVERED_BARS_GZ, "rt", encoding="utf-8-sig") as bf:
        for row in csv.DictReader(bf):
            key = (row["symbol"].strip(), row["decision_date"].strip())
            if key in pair_needed:
                cls = row["close"].replace(",", "").strip()
                if cls not in {"", "-", "--", "---"}:
                    close_raw_map[key] = cls

    par_splits_by_sym: dict[str, dict[str, tuple[Decimal, str]]] = defaultdict(dict)
    with gzip.open(TWSE_PAR_GZ, "rt", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["event_type"].strip() == "common_stock_par_value_change":
                ratio = Decimal(row["price_scale_ratio_candidate"])
                par_splits_by_sym[row["symbol"].strip()][row["event_date"].strip()] = (Decimal("1") / ratio, "twse_twtb8u_par_change")
    with TPEX_PAR_CSV.open("r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            par_splits_by_sym[row["symbol"].strip()][row["event_date"].strip()] = (Decimal(row["share_factor_from_exact_par_ratio"]), "tpex_par_change")

    snaps_by_sym: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
    snap_dates_by_sym: dict[str, list[str]] = {}
    with ZipFile(W5_SHARES_V2_ZIP) as w5s:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(w5s.open("normalized/tpex_monthend_issued_shares.csv.gz")), encoding="utf-8-sig")):
            snaps_by_sym[row["symbol"].strip()].append((row["quote_date"].strip(), int(row["issued_shares"]), "official_tpex_daily_quotes"))
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(w5s.open("normalized/twse_mi_qfiis_issued_shares.csv.gz")), encoding="utf-8-sig")):
            snaps_by_sym[row["symbol"].strip()].append((row["quote_date"].strip(), int(row["issued_shares"]), "official_twse_mi_qfiis"))
    for sym, arr in snaps_by_sym.items():
        arr.sort(key=lambda x: (x[0], x[2]))
        snap_dates_by_sym[sym] = [x[0] for x in arr]

    print("Step 3D.3: Computing W5 attributes & checking anchor parity vs W5 v1 (8,100 rows)...")
    out_by_idx: dict[int, dict[str, str]] = {}
    for day in sorted(by_date_indices):
        indices = by_date_indices[day]
        d_sess_idx = sess_idx[day]
        reg2x2, reg6, reg_status = regime_by_date[day]

        mcap_all_items: list[tuple[Decimal, str, int]] = []
        mcap_common_items: list[tuple[Decimal, str, int]] = []
        liq_items: list[tuple[Decimal, str, int]] = []
        vol_items: list[tuple[Decimal, str, int]] = []
        per_idx_base: dict[int, dict[str, Any]] = {}

        for idx in indices:
            rec = target_rows[idx]
            sym = rec["symbol"]
            a_cls, unit = w5v1._asset_class(sym)
            cls_str = close_raw_map.get((sym, day), "")

            sdates = snap_dates_by_sym.get(sym)
            sh_val: int | None = None
            sh_tier = "missing_no_causal_snapshot"
            sh_snap_d = ""
            sh_avail_at = ""
            sh_stale = ""
            if sdates:
                pos = bisect_left(sdates, day)
                if pos > 0:
                    qd, raw_sh, raw_tier = snaps_by_sym[sym][pos - 1]
                    sh_snap_d = qd
                    split_mult = Decimal("1")
                    split_used = False
                    for ev_d, (mult, _) in sorted(par_splits_by_sym.get(sym, {}).items()):
                        if qd < ev_d <= day:
                            split_mult *= mult
                            split_used = True
                    if split_used:
                        sh_val = w5v1._round_half_even_int(Decimal(raw_sh) * split_mult)
                        sh_tier = "degraded_pre_market_par_split_propagated"
                        sh_avail_at = f"{day}T08:30:00+08:00"
                    else:
                        sh_val = raw_sh
                        sh_tier = raw_tier
                        q_sidx = sess_idx.get(qd)
                        avail_d = sessions[q_sidx + 1] if (q_sidx is not None and q_sidx + 1 < len(sessions)) else day
                        sh_avail_at = f"{avail_d}T08:00:00+08:00"
                    q_sidx = sess_idx.get(qd)
                    sh_stale = str(d_sess_idx - q_sidx) if q_sidx is not None else ""

            mcap_str = ""
            mcap_log_str = ""
            mcap_stat = "missing_shares_or_close"
            if sh_val is not None and sh_val > 0 and cls_str:
                try:
                    mcap_int = w5v1._round_half_even_int(Decimal(cls_str) * Decimal(sh_val))
                    mcap_str = str(mcap_int)
                    mcap_log_str = str(int(round(math.log(float(mcap_int)) * 1000.0)))
                    if sh_tier == "degraded_pre_market_par_split_propagated":
                        mcap_stat = "degraded_pre_market_par_split_propagated"
                    elif a_cls == "etf":
                        mcap_stat = f"observed_{sh_tier.replace('official_', '')}_etf_aum"
                    elif a_cls == "tdr":
                        mcap_stat = f"observed_{sh_tier.replace('official_', '')}_tdr_local_mcap"
                    else:
                        mcap_stat = f"observed_{sh_tier.replace('official_', '')}_common_mcap"
                    mcap_all_items.append((Decimal(mcap_int), sym, idx))
                    if a_cls == "common_stock":
                        mcap_common_items.append((Decimal(mcap_int), sym, idx))
                except InvalidOperation:
                    mcap_stat = "missing_invalid_close_decimal"
            elif sh_val is None:
                mcap_stat = "missing_no_causal_shares_snapshot"
            else:
                mcap_stat = "missing_raw_close_twd"

            t_str = rec["turnover20"]
            liq_dec = Decimal(t_str)
            liq_items.append((liq_dec, sym, idx))
            v_str = rec["vol20"]
            vol_dec = Decimal(v_str)
            vol_items.append((vol_dec, sym, idx))

            per_idx_base[idx] = {
                "sample_id": rec["sample_id"],
                "symbol": sym,
                "decision_date": day,
                "decision_at": rec["decision_at"],
                "asset_class": a_cls,
                "close_raw_twd": cls_str,
                "historical_shares_candidate": str(sh_val) if sh_val is not None else "",
                "shares_basis_unit": unit,
                "shares_source_tier": sh_tier,
                "shares_snapshot_date": sh_snap_d,
                "shares_available_at": sh_avail_at,
                "shares_actual_publication_timestamp": "unknown_exchange_post_close_time" if sh_val is not None else "",
                "shares_staleness_trading_days": sh_stale,
                "historical_mcap_twd": mcap_str,
                "mcap_log_e_milli": mcap_log_str,
                "mcap_status": mcap_stat,
                "turnover_amount_average20_twd": t_str,
                "liquidity_status": "observed_e5_turnover20_twd",
                "volatility20_adjusted_close_bp": v_str,
                "volatility_status": "observed_e5_volatility20_bp",
                "w5_regime_2x2_causal": reg2x2,
                "w5_regime_6quad_causal": reg6,
                "w5_regime_status": reg_status,
            }

        def _rank_map(items: list[tuple[Decimal, str, int]]) -> dict[int, tuple[int, int, int]]:
            items_sorted = sorted(items, key=lambda x: (x[0], x[1]))
            n = len(items_sorted)
            res: dict[int, tuple[int, int, int]] = {}
            for i, (_, _, orig_idx) in enumerate(items_sorted):
                pct = w5v1._round_half_even_int(Decimal(i * 10000) / Decimal(n - 1)) if n > 1 else 5000
                tercile = (i * 3) // n + 1
                desc_rank = n - i
                res[orig_idx] = (desc_rank, pct, tercile)
            return res

        mcap_all_r = _rank_map(mcap_all_items)
        mcap_com_r = _rank_map(mcap_common_items)
        liq_r = _rank_map(liq_items)
        vol_r = _rank_map(vol_items)

        for idx in indices:
            b = per_idx_base[idx]
            mr = mcap_all_r.get(idx)
            mcr = mcap_com_r.get(idx)
            lr = liq_r.get(idx)
            vr = vol_r.get(idx)
            m_ter = str(mr[2]) if mr else ""
            l_ter = str(lr[2]) if lr else ""
            v_ter = str(vr[2]) if vr else ""
            out_by_idx[idx] = {
                **b,
                "mcap_rank_desc": str(mr[0]) if mr else "",
                "mcap_pct_rank_daily_bp": str(mr[1]) if mr else "",
                "mcap_tercile": m_ter,
                "mcap_tercile_common_stock_only": str(mcr[2]) if mcr else "",
                "liquidity_pct_rank_daily_bp": str(lr[1]) if lr else "",
                "liquidity_tercile": l_ter,
                "volatility_pct_rank_daily_bp": str(vr[1]) if vr else "",
                "volatility_tercile": v_ter,
                "w5_grid_2x2_x_mcap_tercile": f"{reg2x2}__mcap{m_ter}" if (reg2x2 and m_ter) else "",
                "w5_grid_2x2_x_liquidity_tercile": f"{reg2x2}__liq{l_ter}" if (reg2x2 and l_ter) else "",
                "w5_grid_2x2_x_volatility_tercile": f"{reg2x2}__vol{v_ter}" if (reg2x2 and v_ter) else "",
            }

    # Verify clean anchor parity vs W5 v1
    w5_v1_anchors: dict[str, dict[str, str]] = {}
    with ZipFile(W5_V1_ZIP) as zw5:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(zw5.open("w5_stock_attributes_by_sample.csv.gz")), encoding="utf-8-sig")):
            dd = row["decision_date"]
            if ("2023-10-16" <= dd <= "2023-11-30") or ("2024-05-06" <= dd <= "2024-05-31"):
                w5_v1_anchors[row["sample_id"]] = row

    anchor_checked = 0
    inc50_rows: list[dict[str, str]] = []
    inc_mcap_counts = Counter()
    inc_asset_counts = Counter()

    for idx in sorted(out_by_idx):
        row = out_by_idx[idx]
        dd = row["decision_date"]
        if "2024-01-24" <= dd <= "2024-04-16":
            inc50_rows.append(row)
            inc_mcap_counts[row["mcap_status"]] += 1
            inc_asset_counts[row["asset_class"]] += 1
        else:
            orig = w5_v1_anchors[row["sample_id"]]
            for c in w5v1.SAMPLE_FIELDS:
                if row[c] != orig[c]:
                    raise AssertionError(f"W5_ANCHOR_MISMATCH:{row['sample_id']}:{c}:rebuilt={row[c]}:v1={orig[c]}")
            anchor_checked += 1

    assert anchor_checked == 8100 and len(inc50_rows) == 7500
    print(f"   Clean anchor parity vs W5 v1 PASSED ({anchor_checked:,} rows, 0 mismatches).")

    inc_bytes, inc_cnt = w5v1._csv_gz_iter_bytes(w5v1.SAMPLE_FIELDS, iter(inc50_rows))
    manifest = {
        "schema_version": "baldr.arena.w5_stock_attributes_2024_increment.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "incremental_50d_supplement_for_w5_v1_keeping_v1_immutable",
        "parent_w5_v1_sha256": sha256_file(W5_V1_ZIP),
        "anchor_parity_checked_rows": anchor_checked,
        "anchor_parity_mismatches": 0,
        "increment_counts": {
            "rows": inc_cnt,
            "decision_dates": 50,
            "decision_date_range": ["2024-01-24", "2024-04-16"],
            "mcap_status_counts": dict(inc_mcap_counts),
            "asset_class_counts": dict(inc_asset_counts),
        },
        "unaffected_baseline_note": "W5 v1 existing 453,450 rows need zero modification because W5 2x2 / 6quad market regime (TAIEX only), shares v2 snapshots, and close_raw on Top-150 v8 dates were completely unaffected by the 2024 breadth gap.",
        "columns": list(w5v1.SAMPLE_FIELDS),
        "artifacts": {
            "w5_stock_attributes_50d_increment.csv.gz": {"sha256": sha256_bytes(inc_bytes), "rows": inc_cnt},
        },
    }
    quality_md = "\n".join([
        "# W5 個股屬性與分組 2024 50 日增量補充包 v1 品質報告",
        "",
        f"- Clean Anchor Parity（`8,100` 列）與 `W5 v1` 全數 34 欄 0 誤差。",
        f"- 針對 `E0–E3 v6` 補回之 `2024-01-24..2024-04-16`（50 日、`{inc_cnt:,}` 列）建置歷史市值、獨立流動性三分位與獨立波動三分位：`{dict(inc_mcap_counts)}`。",
        "- 既有 `W5 v1` 之 453,450 列完全不受影響可直接沿用；本增量包串接後即 1:1 對齊 `E0–E3 v6` 全部 460,950 列。",
    ]) + "\n"
    readme_md = "\n".join([
        "# Arena W5 Stock Attributes 2024 50-Day Increment v1",
        "",
        "將 `W5 v1` 主表與本包 `w5_stock_attributes_50d_increment.csv.gz`（完全相同 34 欄、7,500 列）合併即可完整對接 `E0–E3 v6` 全數 460,950 列。",
    ]) + "\n"

    OUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUT_DIR.name}.", dir=OUT_DIR.parent))
    try:
        z_tmp = staging / OUT_ZIP.name
        members = {
            "w5_stock_attributes_50d_increment.csv.gz": inc_bytes,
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
        print(f"Step 3D COMPLETE: {OUT_ZIP} ({OUT_ZIP.stat().st_size:,} bytes, sha256={out_sha}, rows={inc_cnt})")
        return 0
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
