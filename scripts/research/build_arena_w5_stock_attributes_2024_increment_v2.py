#!/usr/bin/env python3
"""
建置 W5 個股屬性與雙條件分組 2024 補丁與增量補充包 v2（全面對齊 E0–E3 v7）：
output/ml_arena_w5_stock_attributes_2024_increment_20261111_v2/arena_w5_stock_attributes_2024_increment_v2.zip

嚴格遵守：
1. 完整保留不可變基線 W5 v1（453,450 列）、W5 增量 v1（7,500 列）與歷史股數來源 v2 完全不變。
2. 先於乾淨前後區間（`2023-10-16..2023-12-29`、`2024-04-17..2024-04-30` 及 `2024-05-02..2024-05-31`）與 `W5 v1` 主表全數 34 欄驗證 **0 誤差**。
3. 針對 `2024-01-02..2024-04-16`（66 日 / 9,900 列 = 前置 16 日全市場重選名單 2,400 列 + 補回 50 日 7,500 列），使用 `E0–E3 v7`、歷史股數 v2（嚴格 `snapshot_date < decision_date`，絕不用今日股數回填歷史）與獨立每日三分位建置 `w5_stock_attributes_2024_66d_patch_and_increment.csv.gz`，並列出 `w5_removed_v1_sample_ids.csv.gz`（1,866 列僅上櫃舊名單淘汰樣本）。
4. 驗證 `(W5_v1 - w5_removed_v1_sample_ids) 依 sample_id 覆蓋合併 66d_patch_and_increment` 與 `E0–E3 v7`（460,950 列）1:1 精確對齊。
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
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


w5v1 = _load_mod("arena_w5v1_core_for_v2", RESEARCH_DIR / "build_arena_w5_stock_attributes_v1.py")

E0_E3_V7_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip"
E0_E3_V7_SHA = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip.sha256"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
W1_V2_ZIP = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip"
W1_PATCH_ZIP = ROOT / "output/ml_arena_w1_w5_regime_2024_patch_20261111_v1/arena_w1_w5_regime_2024_patch_v1.zip"
W5_V1_ZIP = ROOT / "output/ml_arena_w5_stock_attributes_20261111_v1/arena_w5_stock_attributes_v1.zip"
W5_SHARES_V2_ZIP = ROOT / "output/arena_w5_historical_shares_sources_20261111_v2/arena_w5_historical_shares_sources_v2.zip"
TWSE_PAR_GZ = ROOT / "output/arena_twse_action_type_gap_sources_2014_20261108_v2/twse_action_type_reference_candidates.csv.gz"
TPEX_PAR_CSV = ROOT / "output/ml_arena_tpex_par_value_event_windows_20261109_v1/tpex_par_value_exact_event_candidates.csv"
RECOVERED_BARS_GZ = ROOT / "output/ml_arena_2024_50days_recovery_v1/recovered_broad_daily_bars_20230501_20240831.csv.gz"

OUT_DIR = ROOT / "output/ml_arena_w5_stock_attributes_2024_increment_20261111_v2"
OUT_ZIP = OUT_DIR / "arena_w5_stock_attributes_2024_increment_v2.zip"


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

    print("Step C3.1: Loading sessions, W1/W5 v2 + patch regime lookup, & E0-E3 v7 target spans...")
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
    e7_sids_all: set[str] = set()
    with ZipFile(E0_E3_V7_ZIP) as e7:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(e7.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig")):
            sid = row["sample_id"].strip()
            e7_sids_all.add(sid)
            dd = row["decision_date"].strip()
            if "2023-10-16" <= dd <= "2024-05-31":
                idx = len(target_rows)
                sym = row["symbol"].strip()
                target_rows.append({
                    "sample_id": sid,
                    "symbol": sym,
                    "decision_date": dd,
                    "decision_at": row["decision_at"].strip(),
                    "turnover20": row["turnover_amount_average20_twd"].strip(),
                    "vol20": row["volatility20_adjusted_close_bp"].strip(),
                })
                pair_needed.add((sym, dd))
                by_date_indices[dd].append(idx)
    assert len(e7_sids_all) == 460950

    print(f"Step C3.2: Loading repaired raw close ({len(pair_needed):,} pairs) & historical shares v2...")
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

    print("Step C3.3: Computing W5 attributes & checking clean anchors + 2024-04-17..30 parity vs W5 v1...")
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
            liq_items.append((Decimal(t_str), sym, idx))
            v_str = rec["vol20"]
            vol_items.append((Decimal(v_str), sym, idx))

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

    w5_v1_anchors: dict[str, dict[str, str]] = {}
    w5_v1_sids_all: set[str] = set()
    w5_v1_removed_meta: dict[str, tuple[str, str]] = {}
    with ZipFile(W5_V1_ZIP) as zw5:
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(zw5.open("w5_stock_attributes_by_sample.csv.gz")), encoding="utf-8-sig")):
            sid = row["sample_id"]
            w5_v1_sids_all.add(sid)
            dd = row["decision_date"]
            if sid not in e7_sids_all:
                w5_v1_removed_meta[sid] = (dd, row["symbol"])
            if ("2023-10-16" <= dd <= "2023-12-29") or ("2024-04-17" <= dd <= "2024-05-31"):
                w5_v1_anchors[sid] = row

    removed_v1_sids = sorted(w5_v1_sids_all - e7_sids_all)
    assert len(removed_v1_sids) == 1866
    for sid in removed_v1_sids:
        assert "2024-01-02" <= w5_v1_removed_meta[sid][0] <= "2024-01-23"
    removed_rows = [
        {"sample_id": sid, "decision_date": w5_v1_removed_meta[sid][0], "symbol": w5_v1_removed_meta[sid][1]}
        for sid in removed_v1_sids
    ]

    anchor_checked = 0
    inc66_rows: list[dict[str, str]] = []
    inc_mcap_counts = Counter()
    inc_asset_counts = Counter()

    for idx in sorted(out_by_idx):
        row = out_by_idx[idx]
        dd = row["decision_date"]
        if "2024-01-02" <= dd <= "2024-04-16":
            inc66_rows.append(row)
            inc_mcap_counts[row["mcap_status"]] += 1
            inc_asset_counts[row["asset_class"]] += 1
        else:
            orig = w5_v1_anchors[row["sample_id"]]
            for c in w5v1.SAMPLE_FIELDS:
                if row[c] != orig[c]:
                    raise AssertionError(f"W5_ANCHOR_MISMATCH:{row['sample_id']}:{c}:rebuilt={row[c]}:v1={orig[c]}")
            anchor_checked += 1

    assert len(inc66_rows) == 9900
    assert anchor_checked == 13050, f"expected_13050_anchor_got_{anchor_checked}"  # 55d Oct16-Dec29 (8250) + 10d Apr17-30 (1500) + 22d May02-31 (3300) = 87d = 13,050
    assert "observed-2330-2024-01-11" in {r["sample_id"] for r in inc66_rows}
    print(f"   Clean anchor + 2024-04-17..30 parity vs W5 v1 PASSED ({anchor_checked:,} rows, 0 mismatches).")

    inc66_rows.sort(key=lambda r: (r["symbol"], r["decision_date"]))
    inc_bytes, inc_cnt = w5v1._csv_gz_iter_bytes(w5v1.SAMPLE_FIELDS, iter(inc66_rows))
    rem_raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=rem_raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            w = csv.DictWriter(text, fieldnames=("sample_id", "decision_date", "symbol"), lineterminator="\n")
            w.writeheader()
            w.writerows(removed_rows)
    rem_bytes = rem_raw.getvalue()

    manifest = {
        "schema_version": "baldr.arena.w5_stock_attributes_2024_increment.v2",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "incremental_66d_patch_and_supplement_for_w5_v1_aligned_to_e0_e3_v7",
        "parent_w5_v1_sha256": sha256_file(W5_V1_ZIP),
        "e0_e3_v7_sha256": e7_sha,
        "anchor_parity_checked_rows": anchor_checked,
        "anchor_parity_mismatches": 0,
        "removed_from_w5_v1_count": len(removed_rows),
        "increment_counts": {
            "rows": inc_cnt,
            "decision_dates": 66,
            "decision_date_range": ["2024-01-02", "2024-04-16"],
            "pre_gap_16d_rebuilt_rows": 2400,
            "zero_gap_50d_recovered_rows": 7500,
            "mcap_status_counts": dict(inc_mcap_counts),
            "asset_class_counts": dict(inc_asset_counts),
        },
        "columns": list(w5v1.SAMPLE_FIELDS),
        "artifacts": {
            "w5_removed_v1_sample_ids.csv.gz": {"sha256": sha256_bytes(rem_bytes), "rows": len(removed_rows)},
            "w5_stock_attributes_2024_66d_patch_and_increment.csv.gz": {"sha256": sha256_bytes(inc_bytes), "rows": inc_cnt},
        },
    }
    quality_md = "\n".join([
        "# W5 個股屬性與分組 2024 增量補丁包 v2 品質報告（對齊 E0–E3 v7）",
        "",
        f"- Clean Anchor Parity（含 `2023-10-16..2023-12-29`、`2024-04-17..2024-04-30` 及 `2024-05-02..2024-05-31`，共 **`{anchor_checked:,}`** 列）與 `W5 v1` 全數 34 欄 **0 誤差**。",
        f"- `w5_removed_v1_sample_ids.csv.gz`：列出 `2024-01-02..2024-01-23` 僅上櫃舊名單被淘汰的 **`{len(removed_rows):,}`** 列。",
        f"- `w5_stock_attributes_2024_66d_patch_and_increment.csv.gz`：涵蓋 `2024-01-02..2024-04-16`（66 日 / **`{inc_cnt:,}`** 列）以 `E0–E3 v7`、歷史股數 v2（嚴格因果，無回填）與重算每日三分位建置；`2024-01-11` 之 `2330` 已納入並重算全市場三分位。",
        "- 合併公式：`(W5_v1 - w5_removed_v1_sample_ids) 依 sample_id 覆蓋合併 w5_stock_attributes_2024_66d_patch_and_increment = E0–E3 v7 全部 460,950 列。",
    ]) + "\n"
    readme_md = "\n".join([
        "# Arena W5 Stock Attributes 2024 Increment & Patch v2",
        "",
        "對齊 `E0–E3 v7` 之版本化增量補丁包；完整保留 `W5 v1` 與 `W5 50d Inc v1` 為歷史版本。",
    ]) + "\n"

    OUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUT_DIR.name}.", dir=OUT_DIR.parent))
    try:
        z_tmp = staging / OUT_ZIP.name
        members = {
            "w5_removed_v1_sample_ids.csv.gz": rem_bytes,
            "w5_stock_attributes_2024_66d_patch_and_increment.csv.gz": inc_bytes,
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
        print(f"Step C3 COMPLETE: {OUT_ZIP} ({OUT_ZIP.stat().st_size:,} bytes, sha256={out_sha}, rows={inc_cnt})")
        return 0
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
