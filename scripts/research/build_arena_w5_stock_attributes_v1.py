"""建置 W5 個股屬性與市場雙條件分組包 v1（歷史市值候選＋獨立流動性 3 分位＋歷史波動 3 分位＋市場 2×2 象限對接）。

嚴格遵守：
1. 不覆寫任何既有包（v5/v8/v12/W1-W5 v2/W5 shares v1/v2）；
2. 絕不用今日股數回填歷史：歷史股數主源為官方逐月月底＋基準日前一日＋面額/分割日盤後報表
   （TWSE MI_QFIIS 與 TPEx dailyQuotes，均對齊下一交易日決策使用，含已下市／合併股、排除特別股之普通股與 ETF）；
3. 不將流動性或波動率冒稱市值：市值／流動性／波動率三組完全獨立成欄；
4. 嚴格區分 asset_class（common_stock / etf / tdr）與 mcap_status / liquidity_status / volatility_status；
5. 本包不含 W5 模型 OOF 殘差縮尾／等調校準係數（須待 Colab 實際訓練產生）。
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[2]
E0_E3_V5_ARCHIVE = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
V12_ARCHIVE = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
W1_W5_V2_ARCHIVE = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip"
W5_SHARES_V2_ARCHIVE = ROOT / "output/arena_w5_historical_shares_sources_20261111_v2/arena_w5_historical_shares_sources_v2.zip"
TWSE_PAR_GZ = ROOT / "output/arena_twse_action_type_gap_sources_2014_20261108_v2/twse_action_type_reference_candidates.csv.gz"
TPEX_PAR_CSV = ROOT / "output/ml_arena_tpex_par_value_event_windows_20261109_v1/tpex_par_value_exact_event_candidates.csv"

EXPECTED_SHAS = {
    E0_E3_V5_ARCHIVE: "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74",
    V12_ARCHIVE: "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb",
    V8_ARCHIVE: "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103",
    W1_W5_V2_ARCHIVE: "fb63a9c1e12d96833bc5be7213be1569114fd4514da5aa1932d4e006de35d4b3",
    W5_SHARES_V2_ARCHIVE: "4aa8771af07f796a172804cee14cdcc21d4cbbd7b6990b84fa68c89ff35b7c86",
    TPEX_PAR_CSV: "979344a45c97bb7f09ea1d07097f15c498b7e947e0b9205500c5b1dfd38dc244",
}

OUTPUT_DIR = ROOT / "output/ml_arena_w5_stock_attributes_20261111_v1"
OUTPUT_ZIP = OUTPUT_DIR / "arena_w5_stock_attributes_v1.zip"

SAMPLE_FIELDS = (
    "sample_id",
    "symbol",
    "decision_date",
    "decision_at",
    "asset_class",
    "close_raw_twd",
    "historical_shares_candidate",
    "shares_basis_unit",
    "shares_source_tier",
    "shares_snapshot_date",
    "shares_available_at",
    "shares_actual_publication_timestamp",
    "shares_staleness_trading_days",
    "historical_mcap_twd",
    "mcap_log_e_milli",
    "mcap_status",
    "mcap_rank_desc",
    "mcap_pct_rank_daily_bp",
    "mcap_tercile",
    "mcap_tercile_common_stock_only",
    "turnover_amount_average20_twd",
    "liquidity_status",
    "liquidity_pct_rank_daily_bp",
    "liquidity_tercile",
    "volatility20_adjusted_close_bp",
    "volatility_status",
    "volatility_pct_rank_daily_bp",
    "volatility_tercile",
    "w5_regime_2x2_causal",
    "w5_regime_6quad_causal",
    "w5_regime_status",
    "w5_grid_2x2_x_mcap_tercile",
    "w5_grid_2x2_x_liquidity_tercile",
    "w5_grid_2x2_x_volatility_tercile",
)

PANEL_REF_FIELDS = (
    "source_system",
    "market",
    "symbol",
    "snapshot_date",
    "statutory_or_causal_available_date",
    "actual_publication_timestamp",
    "issued_shares",
    "mops_capital_stock_twd",
    "mops_owner_equity_twd",
    "mops_nav_per_share",
    "raw_member",
    "raw_sha256",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _verify_inputs() -> dict[str, str]:
    shas: dict[str, str] = {}
    for p, expected in EXPECTED_SHAS.items():
        actual = _sha256_file(p)
        if actual != expected:
            raise ValueError(f"input_sha_mismatch:{p.name}:{actual}!={expected}")
        shas[p.name] = actual
    shas[TWSE_PAR_GZ.name] = _sha256_file(TWSE_PAR_GZ)
    return shas


def _asset_class(sym: str) -> tuple[str, str]:
    if sym.startswith("00"):
        return "etf", "etf_units"
    if sym.startswith("91"):
        return "tdr", "tdr_units"
    return "common_stock", "common_shares"


def _round_half_even_int(val: Decimal) -> int:
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _csv_gz_iter_bytes(fieldnames: tuple[str, ...], rows_iter) -> tuple[bytes, int]:
    raw = io.BytesIO()
    cnt = 0
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            w = csv.DictWriter(text, fieldnames=fieldnames, lineterminator="\n")
            w.writeheader()
            for r in rows_iter:
                w.writerow(r)
                cnt += 1
    return raw.getvalue(), cnt


def main() -> int:
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")

    input_shas = _verify_inputs()

    # 1. Session calendar from v8 (2014-01-02..2026-11-06 + prepend 2013-12-31)
    sessions: list[str] = ["2013-12-31"]
    with ZipFile(V8_ARCHIVE) as v8:
        with gzip.GzipFile(fileobj=v8.open("benchmark_daily_endpoints.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                sessions.append(row["session_date"].strip())
    sessions = sorted(set(sessions))
    sess_idx = {d: i for i, d in enumerate(sessions)}

    # 2. Load W1/W5 v2 regime lookup by decision_date
    regime_by_date: dict[str, tuple[str, str, str]] = {}
    with ZipFile(W1_W5_V2_ARCHIVE) as w2:
        with gzip.GzipFile(fileobj=w2.open("market_regime_by_decision_date.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                regime_by_date[row["decision_date"].strip()] = (
                    row["w5_regime_2x2_causal"].strip(),
                    row["w5_regime_6quad_causal"].strip(),
                    row["w5_regime_status"].strip(),
                )

    # 3. Load E0-E3 v5 all 453,450 rows (order preserved!)
    e5_rows: list[dict[str, str]] = []
    pair_needed: set[tuple[str, str]] = set()
    by_date_indices: dict[str, list[int]] = defaultdict(list)
    with ZipFile(E0_E3_V5_ARCHIVE) as e5:
        with gzip.GzipFile(fileobj=e5.open("arena_cross_market_e0_e3_model_matrix.csv.gz"), mode="rb") as gz:
            for idx, row in enumerate(csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline=""))):
                sym = row["symbol"].strip()
                day = row["decision_date"].strip()
                rec = {
                    "sample_id": row["sample_id"].strip(),
                    "symbol": sym,
                    "decision_date": day,
                    "decision_at": row["decision_at"].strip(),
                    "turnover20": row["turnover_amount_average20_twd"].strip(),
                    "vol20": row["volatility20_adjusted_close_bp"].strip(),
                }
                e5_rows.append(rec)
                pair_needed.add((sym, day))
                by_date_indices[day].append(idx)
    print(f"loaded E5 rows={len(e5_rows):,}, dates={len(by_date_indices):,}", flush=True)

    # 4. Load raw unadjusted close_raw from v12 ONLY for required Top-150 (sym, day) keys
    close_raw_map: dict[tuple[str, str], str] = {}
    with ZipFile(V12_ARCHIVE) as v12:
        rz = ZipFile(v12.open("raw/observed_population_inputs_v2.zip"))
        with gzip.GzipFile(fileobj=rz.open("daily_prices_raw.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                sym = row["證券代號"].strip()
                d_raw = row["日期"].strip()
                day = f"{d_raw[:4]}-{d_raw[4:6]}-{d_raw[6:8]}"
                key = (sym, day)
                if key in pair_needed:
                    cls = row["收盤價"].replace(",", "").strip()
                    if cls not in {"", "-", "--", "---"}:
                        close_raw_map[key] = cls
    print(f"loaded raw closes for Top-150={len(close_raw_map):,}/{len(pair_needed):,}", flush=True)

    # 5. Load W5 historical shares v2 snapshots (TWSE MI_QFIIS + TPEx dailyQuotes) and par split multipliers
    par_splits_by_sym: dict[str, dict[str, tuple[Decimal, str]]] = defaultdict(dict)
    with gzip.GzipFile(fileobj=TWSE_PAR_GZ.open("rb"), mode="rb") as gz:
        for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
            et = row["event_type"].strip()
            if et == "common_stock_par_value_change":
                ratio = Decimal(row["price_scale_ratio_candidate"])
                par_splits_by_sym[row["symbol"].strip()][row["event_date"].strip()] = (Decimal("1") / ratio, "twse_twtb8u_par_change")
    with TPEX_PAR_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            par_splits_by_sym[row["symbol"].strip()][row["event_date"].strip()] = (Decimal(row["share_factor_from_exact_par_ratio"]), "tpex_par_change")

    # Snapshots sorted chronologically per symbol: list of (quote_date, issued_shares, tier)
    snaps_by_sym: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
    snap_dates_by_sym: dict[str, list[str]] = {}
    panel_ref_rows: list[dict[str, str]] = []

    with ZipFile(W5_SHARES_V2_ARCHIVE) as w5s:
        with gzip.GzipFile(fileobj=w5s.open("normalized/tpex_monthend_issued_shares.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                sym = row["symbol"].strip()
                qd = row["quote_date"].strip()
                sh = int(row["issued_shares"])
                snaps_by_sym[sym].append((qd, sh, "official_tpex_daily_quotes"))
                idx_q = sess_idx.get(qd)
                avail_d = sessions[idx_q + 1] if (idx_q is not None and idx_q + 1 < len(sessions)) else qd
                panel_ref_rows.append({
                    "source_system": "tpex_daily_quotes",
                    "market": "tpex",
                    "symbol": sym,
                    "snapshot_date": qd,
                    "statutory_or_causal_available_date": avail_d,
                    "actual_publication_timestamp": "unknown_exchange_post_close_time",
                    "issued_shares": str(sh),
                    "mops_capital_stock_twd": "",
                    "mops_owner_equity_twd": "",
                    "mops_nav_per_share": "",
                    "raw_member": row["raw_member"],
                    "raw_sha256": row["raw_sha256"],
                })
        with gzip.GzipFile(fileobj=w5s.open("normalized/twse_mi_qfiis_issued_shares.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                sym = row["symbol"].strip()
                qd = row["quote_date"].strip()
                sh = int(row["issued_shares"])
                snaps_by_sym[sym].append((qd, sh, "official_twse_mi_qfiis"))
                idx_q = sess_idx.get(qd)
                avail_d = sessions[idx_q + 1] if (idx_q is not None and idx_q + 1 < len(sessions)) else qd
                panel_ref_rows.append({
                    "source_system": "twse_mi_qfiis",
                    "market": "twse",
                    "symbol": sym,
                    "snapshot_date": qd,
                    "statutory_or_causal_available_date": avail_d,
                    "actual_publication_timestamp": "unknown_exchange_post_close_time",
                    "issued_shares": str(sh),
                    "mops_capital_stock_twd": "",
                    "mops_owner_equity_twd": "",
                    "mops_nav_per_share": "",
                    "raw_member": row["raw_member"],
                    "raw_sha256": row["raw_sha256"],
                })
        with gzip.GzipFile(fileobj=w5s.open("normalized/mops_t163sb05_quarterly_capital.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                panel_ref_rows.append({
                    "source_system": "mops_t163sb05_balance_sheet",
                    "market": row["market"].strip(),
                    "symbol": row["symbol"].strip(),
                    "snapshot_date": row["as_of_date"].strip(),
                    "statutory_or_causal_available_date": row["statutory_safe_available_date"].strip(),
                    "actual_publication_timestamp": "unknown_statutory_cutoff_assumed",
                    "issued_shares": "",
                    "mops_capital_stock_twd": row["capital_stock_twd"].strip(),
                    "mops_owner_equity_twd": row["owner_equity_twd"].strip(),
                    "mops_nav_per_share": row["nav_per_share"].strip(),
                    "raw_member": row["raw_member"],
                    "raw_sha256": row["raw_sha256"],
                })

    for sym, arr in snaps_by_sym.items():
        # If exact same date appeared in both TPEx and TWSE (virtually impossible), prefer latter stably after sort
        arr.sort(key=lambda x: (x[0], x[2]))
        snap_dates_by_sym[sym] = [x[0] for x in arr]
    panel_ref_rows.sort(key=lambda r: (r["snapshot_date"], r["symbol"], r["source_system"]))
    print(f"loaded share snapshots symbols={len(snaps_by_sym):,}, panel ref rows={len(panel_ref_rows):,}", flush=True)

    # 6. Compute per-row raw values + daily cross-sectional terciles / pct-ranks + W5 grids
    out_rows: list[dict[str, str] | None] = [None] * len(e5_rows)
    mcap_status_counts: Counter[str] = Counter()
    liq_status_counts: Counter[str] = Counter()
    vol_status_counts: Counter[str] = Counter()
    asset_class_counts: Counter[str] = Counter()
    par_split_propagated_rows = 0

    for day in sorted(by_date_indices):
        indices = by_date_indices[day]
        d_sess_idx = sess_idx[day]
        reg2x2, reg6, reg_status = regime_by_date.get(day, ("", "", "missing_regime"))

        # First pass for this decision date: resolve causal shares, mcap, liquidity, volatility
        mcap_all_items: list[tuple[Decimal, str, int]] = []
        mcap_common_items: list[tuple[Decimal, str, int]] = []
        liq_items: list[tuple[Decimal, str, int]] = []
        vol_items: list[tuple[Decimal, str, int]] = []

        per_idx_base: dict[int, dict[str, Any]] = {}
        for idx in indices:
            rec = e5_rows[idx]
            sym = rec["symbol"]
            a_cls, unit = _asset_class(sym)
            asset_class_counts[a_cls] += 1
            cls_str = close_raw_map.get((sym, day), "")

            # Causal snapshot strictly BEFORE decision_date (`qd < day`)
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
                    # Apply any par-value split strictly AFTER qd up to and including day
                    split_mult = Decimal("1")
                    split_used = False
                    for ev_d, (mult, _) in sorted(par_splits_by_sym.get(sym, {}).items()):
                        if qd < ev_d <= day:
                            split_mult *= mult
                            split_used = True
                    if split_used:
                        sh_val = _round_half_even_int(Decimal(raw_sh) * split_mult)
                        sh_tier = "degraded_pre_market_par_split_propagated"
                        sh_avail_at = f"{day}T08:30:00+08:00"
                        par_split_propagated_rows += 1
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
                    mcap_dec = Decimal(cls_str) * Decimal(sh_val)
                    mcap_int = _round_half_even_int(mcap_dec)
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
            mcap_status_counts[mcap_stat] += 1

            # Liquidity (separate family!)
            t_str = rec["turnover20"]
            liq_stat = "missing_turnover20"
            if t_str:
                try:
                    t_dec = Decimal(t_str)
                    liq_items.append((t_dec, sym, idx))
                    liq_stat = "observed_e5_turnover20_twd"
                except InvalidOperation:
                    pass
            liq_status_counts[liq_stat] += 1

            # Volatility (separate family!)
            v_str = rec["vol20"]
            vol_stat = "missing_volatility20"
            if v_str:
                try:
                    v_dec = Decimal(v_str)
                    vol_items.append((v_dec, sym, idx))
                    vol_stat = "observed_e5_volatility20_bp"
                except InvalidOperation:
                    pass
            vol_status_counts[vol_stat] += 1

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
                "liquidity_status": liq_stat,
                "volatility20_adjusted_close_bp": v_str,
                "volatility_status": vol_stat,
                "w5_regime_2x2_causal": reg2x2,
                "w5_regime_6quad_causal": reg6,
                "w5_regime_status": reg_status,
            }

        # Assign cross-sectional ranks & terciles for day
        def _rank_map(items: list[tuple[Decimal, str, int]]) -> dict[int, tuple[int, int, int]]:
            # Returns idx -> (desc_rank, pct_rank_bp, tercile 1..3)
            items_sorted = sorted(items, key=lambda x: (x[0], x[1]))
            n = len(items_sorted)
            res: dict[int, tuple[int, int, int]] = {}
            for i, (_, _, orig_idx) in enumerate(items_sorted):
                pct = _round_half_even_int(Decimal(i * 10000) / Decimal(n - 1)) if n > 1 else 5000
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
            out_rows[idx] = {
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

    # 7. Package into immutable versioned ZIP
    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=OUTPUT_DIR.parent))
    try:
        zip_path = staging / OUTPUT_ZIP.name
        with ZipFile(zip_path, "x", compression=ZIP_DEFLATED, compresslevel=9) as zf:
            def _write_member(arcname: str, payload: bytes) -> str:
                info = ZipInfo(arcname, date_time=(2026, 11, 11, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
                return _sha256_bytes(payload)

            sample_bytes, sample_cnt = _csv_gz_iter_bytes(SAMPLE_FIELDS, (r for r in out_rows if r is not None))
            if sample_cnt != len(e5_rows):
                raise RuntimeError(f"row_count_mismatch:{sample_cnt}!={len(e5_rows)}")
            sample_sha = _write_member("w5_stock_attributes_by_sample.csv.gz", sample_bytes)

            panel_bytes, panel_cnt = _csv_gz_iter_bytes(PANEL_REF_FIELDS, iter(panel_ref_rows))
            panel_sha = _write_member("w5_historical_shares_panel_reference.csv.gz", panel_bytes)

            manifest = {
                "schema_version": "baldr.arena.w5_stock_attributes.v1",
                "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "status": "research_candidate_attributes_only_w5_calibration_oof_pending",
                "w5_model_calibration_ready": False,
                "today_shares_backfill_prohibited": True,
                "liquidity_volatility_separate_from_mcap": True,
                "counts": {
                    "top150_sample_rows": sample_cnt,
                    "panel_reference_rows": panel_cnt,
                    "asset_class_counts": dict(asset_class_counts),
                    "mcap_status_counts": dict(mcap_status_counts),
                    "liquidity_status_counts": dict(liq_status_counts),
                    "volatility_status_counts": dict(vol_status_counts),
                    "par_split_propagated_rows": par_split_propagated_rows,
                },
                "inputs": input_shas,
                "pit_and_causality_assumptions": {
                    "twse_mi_qfiis_and_tpex_daily_quotes": "盤後官方發行股數（實際公告鐘點為 unknown），嚴格對齊 snapshot_date < decision_date（即下一交易日 08:00+08:00 起可供 15:00+08:00 決策使用），未對歷史盲用今日股數。",
                    "etf_and_tdr_handling": "00 開頭 ETF 標記為 asset_class=etf（台灣掛牌單位數×未還原收盤價計算 ETF AUM，另供 mcap_tercile_common_stock_only 排除 ETF/TDR）；91 開頭 TDR 標記為 asset_class=tdr（僅反映台灣存託憑證掛牌規模，非母公司全球市值）。",
                    "between_month_end_staleness": "月底間若遇非面額變更之除權新股上市或現金增減資，於下次月底快照前沿用最近一期官方發行股數並於 shares_staleness_trading_days 揭露距今交易日數。",
                },
                "artifacts": {
                    "w5_stock_attributes_by_sample.csv.gz": {"sha256": sample_sha, "rows": sample_cnt, "columns": list(SAMPLE_FIELDS)},
                    "w5_historical_shares_panel_reference.csv.gz": {"sha256": panel_sha, "rows": panel_cnt, "columns": list(PANEL_REF_FIELDS)},
                },
            }
            manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
            _write_member("manifest.json", manifest_bytes)

            quality_md = "\n".join([
                "# W5 個股屬性與雙條件分組包 v1 品質報告",
                "",
                f"- Top-150 樣本總列數：`{sample_cnt:,}` 列（與 `E0-E3 v5` `sample_id` 1:1 對齊）。",
                f"- 歷史市值狀態分佈：`{dict(mcap_status_counts)}`。",
                f"- 資產類別分佈：`{dict(asset_class_counts)}`（ETF/TDR 已明示區分，並另附 `mcap_tercile_common_stock_only`）。",
                f"- 獨立流動性狀態：`{dict(liq_status_counts)}`；獨立歷史波動狀態：`{dict(vol_status_counts)}`。",
                f"- 寬池與季度資本輔助參照表 (`w5_historical_shares_panel_reference.csv.gz`)：`{panel_cnt:,}` 列。",
                "- 嚴禁以流動性/波動率冒充市值，亦不以今日股數回填歷史；`w5_model_calibration_ready=false` 須待 Colab 產出真實 OOF。",
            ]) + "\n"
            _write_member("quality_report.md", quality_md.encode("utf-8"))

            readme_md = "\n".join([
                "# Arena W5 Stock Attributes Pack v1",
                "",
                "1. 主表 `w5_stock_attributes_by_sample.csv.gz` 以 `sample_id` 及 `(symbol, decision_date)` 對齊 `E0-E3 v5` 全部 `453,450` 列。",
                "2. 三個分組家族完全獨立：`mcap_tercile`（含 ETF/TDR 之全市值／`mcap_tercile_common_stock_only` 純普通股）、`liquidity_tercile`（20日均成交額）、`volatility_tercile`（20日還原報酬波動），並銜接 `W1/W5 v2` 2×2 大盤象限。",
                "3. 附表 `w5_historical_shares_panel_reference.csv.gz` 彙整 TWSE MI_QFIIS、TPEx dailyQuotes 與 MOPS t163sb05 供寬池研究查考。",
            ]) + "\n"
            _write_member("README.md", readme_md.encode("utf-8"))

        with ZipFile(zip_path) as check_zf:
            bad = check_zf.testzip()
            if bad is not None:
                raise RuntimeError(f"zip_crc_error:{bad}")

        zip_sha = _sha256_file(zip_path)
        (staging / f"{OUTPUT_ZIP.name}.sha256").write_text(f"{zip_sha}  {OUTPUT_ZIP.name}\n", encoding="ascii", newline="\n")
        (staging / "manifest.json").write_bytes(manifest_bytes)
        (staging / "quality_report.md").write_text(quality_md, encoding="utf-8")
        (staging / "README.md").write_text(readme_md, encoding="utf-8")
        build_receipt = {
            "status": "built_w5_stock_attributes_v1",
            "output_zip": str(OUTPUT_ZIP.relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": zip_sha,
            "output_zip_bytes": zip_path.stat().st_size,
            "top150_sample_rows": sample_cnt,
            "panel_reference_rows": panel_cnt,
            "mcap_status_counts": dict(mcap_status_counts),
        }
        (staging / "build_receipt.json").write_text(json.dumps(build_receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        if OUTPUT_DIR.exists():
            raise FileExistsError(OUTPUT_DIR)
        os.replace(staging, OUTPUT_DIR)
        print(json.dumps(build_receipt, ensure_ascii=False), flush=True)
        return 0
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
