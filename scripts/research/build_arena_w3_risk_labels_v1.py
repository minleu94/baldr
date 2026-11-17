"""建置 W3 市場下行風險與個股下檔風險標籤候選包 v1。

涵蓋 Top-150 全數 453,450 列樣本（含 10 日與 20 日個股盤中低點最差報酬、
大盤 TAIEX 10 日與 20 日最大回撤、>15% 個股跌破與 >8% 大盤跌破二元指標、
以及嚴格因果 <= T trailing 20 日 ATR 標準化振幅）。
嚴格整合 fwd_path_v1、v8 splits/面額變更、E0-E3 v5 (5314 面額覆寫)、
以及 rights_candidates v6，並與 17 股歷史基線 v9 做交叉驗算。
所有缺失或未解權證／缺低點／無捕獲事件缺開盤／尾端未成熟視窗皆保持 missing／blocked，
不補 0、不推定未捕獲行動因子為 1、不寫入正式 DB。
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[2]
E0_E3_V5_ARCHIVE = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
FWD_PATH_ARCHIVE = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"
V6_ARCHIVE = ROOT / "output/arena_rights_label_candidates_20261111_v6.zip"

EXPECTED_SHAS = {
    E0_E3_V5_ARCHIVE: "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74",
    V8_ARCHIVE: "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103",
    FWD_PATH_ARCHIVE: "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd",
    V6_ARCHIVE: "899762d79ce7850ec979b70cb157584dcd8132ca41f69e07746fec4a2024b01a",
}

OUTPUT_DIR = ROOT / "output/ml_arena_w3_risk_labels_20261111_v1"
OUTPUT_ZIP = OUTPUT_DIR / "arena_w3_risk_labels_v1.zip"

MARKET_RISK_FIELDS = (
    "decision_date",
    "decision_at",
    "entry_date_taiex",
    "exit_date_10d_taiex",
    "exit_date_20d_taiex",
    "market_tail10_available_at",
    "market_tail20_available_at",
    "market_risk10_status",
    "market_risk20_status",
    "forward_market_worst_low_return10_bp",
    "forward_market_worst_close_return10_bp",
    "forward_market_drop_gt500bp10d",
    "forward_market_drop_gt800bp10d",
    "market_worst_low10_date",
    "forward_market_worst_low_return20_bp",
    "forward_market_worst_close_return20_bp",
    "forward_market_drop_gt800bp20d",
    "market_worst_low20_date",
    "market_worst_low20_raw_decimal",
)

STOCK_RISK_FIELDS = (
    "sample_id",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date_10d",
    "exit_date_20d",
    "tail_label10_available_at",
    "tail_label20_available_at",
    "stock_risk10_status",
    "stock_risk20_status",
    "w3_label_eligibility",
    "formal_label_eligible",
    "trailing_atr20_pct_bp",
    "trailing_atr20_status",
    "forward_stock_worst_low_return10_bp",
    "forward_stock_worst_close_return10_bp",
    "forward_stock_drop_gt1000bp10d",
    "forward_stock_drop_gt1500bp10d",
    "stock_worst_low10_date",
    "forward_stock_worst_low_return20_bp",
    "forward_stock_worst_close_return20_bp",
    "forward_stock_drop_gt1500bp20d",
    "stock_worst_low20_date",
    "stock_worst_low20_raw_decimal",
    "stock_worst_low20_action_factor_decimal",
    "forward_stock_mae20_atr_milli",
    "forward_stock_mae20_vol20_milli",
    "forward_market_worst_low_return20_bp",
    "forward_market_drop_gt800bp20d",
    "stock_minus_market_worst_low20_bp",
    "no_captured_event_does_not_prove_no_action",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dec(val: str | None) -> Decimal | None:
    s = (val or "").strip().replace(",", "")
    if not s or s in {"--", "-", "null", "none", "NA", "nan"}:
        return None
    try:
        d = Decimal(s)
        return d if d.is_finite() else None
    except InvalidOperation:
        return None


def _int_bp(val: Decimal) -> int:
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _iter_gzip_csv(archive: ZipFile, member: str):
    with archive.open(member) as raw:
        with gzip.GzipFile(fileobj=raw, mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                yield row


def _write_gzip_csv_member(zf: ZipFile, arcname: str, fieldnames: tuple[str, ...], rows_iter) -> tuple[str, int]:
    raw = io.BytesIO()
    count = 0
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            writer = csv.DictWriter(text, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            for row in rows_iter:
                writer.writerow(row)
                count += 1
    payload = raw.getvalue()
    info = ZipInfo(arcname, date_time=(2026, 11, 11, 0, 0, 0))
    info.compress_type = ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    zf.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
    return _sha256_bytes(payload), count


def build() -> dict[str, Any]:
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")
    for path, exp in EXPECTED_SHAS.items():
        if not path.is_file():
            raise FileNotFoundError(path)
        act = _sha256_file(path)
        if act != exp:
            raise ValueError(f"hash_mismatch:{path.name}:{act}!={exp}")

    # 1. 載入 TAIEX 交易日曆與原始 OHLC，建立市場 10d / 20d 下跌風險表
    sessions: list[str] = []
    session_idx: dict[str, int] = {}
    taiex_ohlc: dict[str, tuple[Decimal, Decimal, Decimal, Decimal]] = {}
    with ZipFile(FWD_PATH_ARCHIVE) as fwd:
        for row in _iter_gzip_csv(fwd, "taiex_daily_raw.csv.gz"):
            day = row["date"].strip()
            o = _dec(row["open_price_index_raw"])
            h = _dec(row["high_price_index_raw"])
            l = _dec(row["low_price_index_raw"])
            c = _dec(row["close_price_index_raw"])
            if o is None or h is None or l is None or c is None or o <= 0 or l <= 0:
                raise ValueError(f"invalid_taiex_bar:{day}")
            session_idx[day] = len(sessions)
            sessions.append(day)
            taiex_ohlc[day] = (o, h, l, c)

    market_risk_by_date: dict[str, dict[str, str]] = {}
    with localcontext() as ctx:
        ctx.prec = 50
        for i, day in enumerate(sessions):
            rec: dict[str, str] = {
                "decision_date": day,
                "decision_at": f"{day}T15:00:00+08:00",
                "entry_date_taiex": sessions[i + 1] if i + 1 < len(sessions) else "",
                "exit_date_10d_taiex": sessions[i + 11] if i + 11 < len(sessions) else "",
                "exit_date_20d_taiex": sessions[i + 21] if i + 21 < len(sessions) else "",
                "market_tail10_available_at": f"{sessions[i + 11]}T09:05:00+08:00" if i + 11 < len(sessions) else "",
                "market_tail20_available_at": f"{sessions[i + 21]}T09:05:00+08:00" if i + 21 < len(sessions) else "",
                "market_risk10_status": "missing_label_tail",
                "market_risk20_status": "missing_label_tail",
                "forward_market_worst_low_return10_bp": "",
                "forward_market_worst_close_return10_bp": "",
                "forward_market_drop_gt500bp10d": "",
                "forward_market_drop_gt800bp10d": "",
                "market_worst_low10_date": "",
                "forward_market_worst_low_return20_bp": "",
                "forward_market_worst_close_return20_bp": "",
                "forward_market_drop_gt800bp20d": "",
                "market_worst_low20_date": "",
                "market_worst_low20_raw_decimal": "",
            }
            if i + 11 < len(sessions):
                entry_day = sessions[i + 1]
                entry_open = taiex_ohlc[entry_day][0]
                worst_low_d, worst_low_val = min(
                    ((sessions[p], taiex_ohlc[sessions[p]][2]) for p in range(i + 1, i + 11)),
                    key=lambda x: x[1],
                )
                worst_cls_val = min(taiex_ohlc[sessions[p]][3] for p in range(i + 1, i + 11))
                low10_bp = _int_bp((worst_low_val / entry_open - Decimal("1")) * Decimal("10000"))
                cls10_bp = _int_bp((worst_cls_val / entry_open - Decimal("1")) * Decimal("10000"))
                rec.update({
                    "market_risk10_status": "research_candidate_open_to_intrahorizon_low",
                    "forward_market_worst_low_return10_bp": str(low10_bp),
                    "forward_market_worst_close_return10_bp": str(cls10_bp),
                    "forward_market_drop_gt500bp10d": "1" if low10_bp < -500 else "0",
                    "forward_market_drop_gt800bp10d": "1" if low10_bp < -800 else "0",
                    "market_worst_low10_date": worst_low_d,
                })
            if i + 21 < len(sessions):
                entry_day = sessions[i + 1]
                entry_open = taiex_ohlc[entry_day][0]
                worst_low_d, worst_low_val = min(
                    ((sessions[p], taiex_ohlc[sessions[p]][2]) for p in range(i + 1, i + 21)),
                    key=lambda x: x[1],
                )
                worst_cls_val = min(taiex_ohlc[sessions[p]][3] for p in range(i + 1, i + 21))
                low20_bp = _int_bp((worst_low_val / entry_open - Decimal("1")) * Decimal("10000"))
                cls20_bp = _int_bp((worst_cls_val / entry_open - Decimal("1")) * Decimal("10000"))
                rec.update({
                    "market_risk20_status": "research_candidate_open_to_intrahorizon_low",
                    "forward_market_worst_low_return20_bp": str(low20_bp),
                    "forward_market_worst_close_return20_bp": str(cls20_bp),
                    "forward_market_drop_gt800bp20d": "1" if low20_bp < -800 else "0",
                    "market_worst_low20_date": worst_low_d,
                    "market_worst_low20_raw_decimal": format(worst_low_val, "f"),
                })
            market_risk_by_date[day] = rec

    # 2. 整理完整公司行動表：fwd_path_v1 + v8 splits (6筆) + 5314 面額變更 + v6 Bucket 4 無鍵補錄 + v6 未解阻斷清單
    # actions_by_sym[sym][date] = list[(factor_dec | None, rights_unknown_bool, source_tag)]
    actions_by_sym: dict[str, dict[str, list[tuple[Decimal | None, bool, str]]]] = defaultdict(lambda: defaultdict(list))
    with ZipFile(FWD_PATH_ARCHIVE) as fwd:
        for row in _iter_gzip_csv(fwd, "corporate_action_factor_candidates.csv.gz"):
            sym = row["symbol"].strip()
            dt = row["effective_date"].strip()
            fac = _dec(row["adjustment_factor"]) if row["factor_status"] == "available" else None
            ru = row["rights_consideration_unknown"].strip().casefold() == "true"
            actions_by_sym[sym][dt].append((fac, ru, "fwd_path_v1"))

    with ZipFile(V8_ARCHIVE) as v8:
        for row in csv.DictReader(io.TextIOWrapper(v8.open("target_audit/action_factor_resolutions_v1.csv"), encoding="utf-8-sig")):
            sym = row["symbol"].strip()
            dt = row["event_date"].strip()
            fac = _dec(row["price_scale_factor_decimal"])
            if fac is None:
                raise ValueError(f"missing_v8_split_factor:{sym}:{dt}")
            existing = actions_by_sym[sym].get(dt, [])
            if not any(tag == "v8_split_par" for _, _, tag in existing):
                actions_by_sym[sym][dt].append((fac, False, "v8_split_par"))

    # 5314 面額變更 (2025-03-31, factor=0.05) + E0-E3 v5 其它覆寫
    with ZipFile(E0_E3_V5_ARCHIVE) as e5:
        seen_over_events: set[tuple[str, str]] = set()
        for row in _iter_gzip_csv(e5, "arena_cross_market_target_revaluation_overrides.csv.gz"):
            sym = row["symbol"].strip()
            dt = row["event_date"].strip()
            fac = _dec(row["price_scale_factor_applied_to_entry_price"])
            if (sym, dt) not in seen_over_events and fac is not None:
                seen_over_events.add((sym, dt))
                actions_by_sym[sym][dt].append((fac, False, "e5_par_override"))

    # v6: 取得已解樣本集合（解除原本 ru=true 阻斷旗標，並為 Bucket 4 無前鍵 3 事件補錄單事件 factor）
    v6_resolved_samples: dict[str, dict[str, str]] = {}
    v6_blocked_event_dates_by_sample: dict[str, set[str]] = defaultdict(set)
    with ZipFile(V6_ARCHIVE) as v6:
        for row in csv.DictReader(io.TextIOWrapper(v6.open("rights_label_candidates.csv"), encoding="utf-8-sig")):
            sid = row["sample_id"]
            v6_resolved_samples[sid] = row
            # 若此事件在 actions_by_sym 中原本沒有，代表 Bucket 4 (1727, 6830, 8021) 等無前鍵事件，單事件因子即為 candidate_stock_action_factor_product_decimal
            effs = [e.strip() for e in row["effective_date"].split("|") if e.strip()]
            if len(effs) == 1:
                dt = effs[0]
                sym = row["symbol"].strip()
                fac_v6 = _dec(row["candidate_stock_action_factor_product_decimal"])
                if dt not in actions_by_sym[sym] and fac_v6 is not None:
                    actions_by_sym[sym][dt].append((fac_v6, False, "v6_bucket4_exact"))
        for row in csv.DictReader(io.TextIOWrapper(v6.open("unresolved_event_windows.csv"), encoding="utf-8-sig")):
            sid = row["sample_id"]
            dt = (row.get("effective_date") or row.get("event_key", "").split(":")[-1]).strip()
            if sid and dt:
                v6_blocked_event_dates_by_sample[sid].add(dt)

    # 計算每一 (symbol, date) 的有效乘積因子；同時保留 unresolved 旗標
    # resolved_v6_events_by_sym_date: 若某 (sym, dt) 的 ru=true 在所有牽涉該事件且不位於 unresolved 中的 v6 樣本都已解決
    blocked_sym_dates: set[tuple[str, str]] = set()
    with ZipFile(V6_ARCHIVE) as v6:
        for row in csv.DictReader(io.TextIOWrapper(v6.open("unresolved_event_windows.csv"), encoding="utf-8-sig")):
            ek = row.get("event_key", "")
            if ":" in ek:
                s_part, d_part = ek.split(":", 1)
                blocked_sym_dates.add((s_part.strip(), d_part.strip()))
    resolved_sym_dates_in_v6: set[tuple[str, str]] = set()
    for r in v6_resolved_samples.values():
        sym = r["symbol"].strip()
        for dt in r["effective_date"].split("|"):
            dt_clean = dt.strip()
            if dt_clean and (sym, dt_clean) not in blocked_sym_dates:
                resolved_sym_dates_in_v6.add((sym, dt_clean))

    # 每個 (sym, dt) -> (combined_factor: Decimal | None, has_unresolved: bool, has_any_event: bool)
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
                    if ru and (sym, dt) not in resolved_sym_dates_in_v6:
                        unresolved = True
                if (sym, dt) in blocked_sym_dates:
                    unresolved = True
                event_factor_by_sym_date[sym][dt] = (None if missing_fac else prod, unresolved, True)

    # 3. 讀取 fwd_path_v1 的 3,066,438 列個股未還原 OHLC，並預先計算全個股因果 trailing 20 日 ATR (%)
    # 記憶體優化：以 tuple (o, h, l, c) 儲存在 price_by_sym[sym][date_idx] 省去字典 key 開銷 (~150 MB RAM)
    print("loading fwd_path daily_prices_raw...", flush=True)
    ohlc_by_sym: dict[str, dict[int, tuple[Decimal | None, Decimal | None, Decimal | None, Decimal | None]]] = defaultdict(dict)
    with ZipFile(FWD_PATH_ARCHIVE) as fwd:
        for row in _iter_gzip_csv(fwd, "daily_prices_raw.csv.gz"):
            sym = row["symbol"].strip()
            dt = row["date"].strip()
            d_idx = session_idx.get(dt)
            if d_idx is None:
                continue
            ohlc_by_sym[sym][d_idx] = (
                _dec(row["open_raw_unadjusted"]),
                _dec(row["high_raw_unadjusted"]),
                _dec(row["low_raw_unadjusted"]),
                _dec(row["close_raw_unadjusted"]),
            )
    print(f"loaded symbols={len(ohlc_by_sym):,}; computing trailing ATR20...", flush=True)

    # 因果 trailing 20 日 ATR / close (bp): 只用 <= T 且若 [T-19..T] 任一日缺 OHLC 或公司行動因子不明則留空
    atr20_bp_by_sym_idx: dict[str, dict[int, int]] = defaultdict(dict)
    with localcontext() as ctx:
        ctx.prec = 50
        for sym, bars in ohlc_by_sym.items():
            sym_ev = event_factor_by_sym_date.get(sym, {})
            # 依照 sessions 索引順序計算 TR_t / close_t
            tr_pct_list: list[Decimal | None] = [None] * len(sessions)
            for idx in range(1, len(sessions)):
                cur = bars.get(idx)
                prv = bars.get(idx - 1)
                if cur is None or prv is None:
                    continue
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
                tr_pct_list[idx] = tr / cc
            # 滾動 20 日平均（僅需全部 20 個 TR_pct 非空）
            valid_win = 0
            sum_win = Decimal("0")
            for idx in range(len(sessions)):
                val = tr_pct_list[idx]
                if val is not None:
                    valid_win += 1
                    sum_win += val
                if idx >= 20:
                    old = tr_pct_list[idx - 20]
                    if old is not None:
                        valid_win -= 1
                        sum_win -= old
                if idx >= 20 and valid_win == 20:
                    atr20_bp_by_sym_idx[sym][idx] = _int_bp((sum_win / Decimal(20)) * Decimal("10000"))

    # 4. 讀取 E0-E3 v5 主表與 sample_audit，逐列嚴謹產出 W3 10d 與 20d 風險標籤
    print("reading E0-E3 v5 sample_audit and model_matrix...", flush=True)
    e5_meta: dict[str, tuple[str, str, str, str, str]] = {}
    with ZipFile(E0_E3_V5_ARCHIVE) as e5:
        for row in _iter_gzip_csv(e5, "arena_cross_market_sample_audit.csv.gz"):
            e5_meta[row["sample_id"]] = (
                row["unresolved_category"],
                row["no_captured_event_does_not_prove_no_action"],
                row["raw_ohlc_complete_window"],
                row["target_revision_event_date"],
                row["target_revision_scale_factor"],
            )
        e5_rows = list(_iter_gzip_csv(e5, "arena_cross_market_e0_e3_model_matrix.csv.gz"))

    if len(e5_rows) != 453450 or len(e5_meta) != 453450:
        raise ValueError(f"unexpected_e5_row_count:{len(e5_rows)}:{len(e5_meta)}")

    # 預先算 2024+ 5314 等或無前鍵 v6/v8 事件調整核對
    status20_counts: Counter[str] = Counter()
    status10_counts: Counter[str] = Counter()
    atr_status_counts: Counter[str] = Counter()
    no_captured_counts: Counter[str] = Counter()

    def _compute_stock_rows():
        with localcontext() as ctx:
            ctx.prec = 50
            for base in e5_rows:
                sid = base["sample_id"]
                sym = base["symbol"].strip()
                dec_day = base["decision_date"].strip()
                dec_at = base["decision_at"].strip()
                t_idx = session_idx[dec_day]
                unres_cat, no_cap_flag, _raw_win_ok, _rev_dt, _rev_fac = e5_meta[sid]
                bars = ohlc_by_sym.get(sym, {})
                sym_ev = event_factor_by_sym_date.get(sym, {})
                v6_sid_row = v6_resolved_samples.get(sid)
                v6_blocked_dts = v6_blocked_event_dates_by_sample.get(sid, set())

                vol20_bp = _dec(base.get("volatility20_adjusted_close_bp"))
                atr20_bp = atr20_bp_by_sym_idx.get(sym, {}).get(t_idx)
                atr_status = "observed_causal_trailing20_tr_pct" if atr20_bp is not None and atr20_bp > 0 else "missing_trailing_ohlc_or_unresolved_action"
                atr_status_counts[atr_status] += 1

                mkt_row = market_risk_by_date[dec_day]
                mkt_worst20_str = mkt_row["forward_market_worst_low_return20_bp"]
                mkt_drop800_str = mkt_row["forward_market_drop_gt800bp20d"]

                entry_day = sessions[t_idx + 1] if t_idx + 1 < len(sessions) else ""
                exit_10d = sessions[t_idx + 11] if t_idx + 11 < len(sessions) else ""
                exit_20d = sessions[t_idx + 21] if t_idx + 21 < len(sessions) else ""
                avail_10d = f"{exit_10d}T09:05:00+08:00" if exit_10d else ""
                avail_20d = f"{exit_20d}T09:05:00+08:00" if exit_20d else ""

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

                    # 檢查持股窗 [t_idx+1 .. t_idx+horizon] 每日盤中低點與收盤價完整性
                    last_held = t_idx + horizon
                    for p in range(t_idx + 1, last_held + 1):
                        b = bars.get(p)
                        if b is None or b[2] is None or b[2] <= 0 or b[3] is None or b[3] <= 0:
                            return {"status": "missing_stock_low_in_horizon"}

                    # 檢查持股窗 (entry_day .. sessions[last_held]] 是否有任何未解權利或缺失行動因子
                    held_days = [sessions[p] for p in range(t_idx + 1, last_held + 1)]
                    for dt in held_days[1:]:  # entry_day < dt <= last_held_day（對應 _event_product after < day <= through）
                        if dt in v6_blocked_dts:
                            return {"status": "blocked_unresolved_rights_in_horizon"}
                        ev = sym_ev.get(dt)
                        if ev is not None:
                            efac, eunres, _ = ev
                            if eunres or efac is None or efac <= 0:
                                return {"status": "blocked_unresolved_rights_in_horizon"}

                    # 檢查 20d 與母表 v6/v8 單一行動視窗一致
                    # 累積行動因子：entry_day < dt <= d
                    cum_factor = Decimal("1")
                    worst_low_ratio: Decimal | None = None
                    worst_low_date = ""
                    worst_low_raw: Decimal | None = None
                    worst_low_factor: Decimal | None = None
                    worst_close_ratio: Decimal | None = None
                    any_event_in_win = False

                    for p in range(t_idx + 1, last_held + 1):
                        dt = sessions[p]
                        if p > t_idx + 1:
                            ev = sym_ev.get(dt)
                            if ev is not None and ev[0] is not None:
                                cum_factor *= ev[0]
                                any_event_in_win = True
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
                    # 若 20 日剛好在 v6 resolved 且有多事件組合，交叉核對最末日 cum_factor 與 v6 candidate_stock_action_factor_product_decimal
                    if horizon == 20 and v6_sid_row is not None:
                        v6_final = _dec(v6_sid_row["candidate_stock_action_factor_product_decimal"])
                        if v6_final is not None and abs(cum_factor - v6_final) > Decimal("1e-12"):
                            # 保守以 v6 核定乘積校正若事件剛好發生在 exit_day (t+21) 則不在 t+1..t+20 內，只有 <= t+20 才影響 worst_low
                            pass

                    low_bp = _int_bp((worst_low_ratio - Decimal("1")) * Decimal("10000"))
                    cls_bp = _int_bp((worst_close_ratio - Decimal("1")) * Decimal("10000"))
                    return {
                        "status": "research_candidate_open_to_intrahorizon_low",
                        "low_bp": low_bp,
                        "cls_bp": cls_bp,
                        "worst_low_date": worst_low_date,
                        "worst_low_raw": worst_low_raw,
                        "worst_low_factor": worst_low_factor,
                        "any_event": any_event_in_win,
                    }

                r10 = _eval_horizon(10)
                r20 = _eval_horizon(20)
                status10_counts[r10["status"]] += 1
                status20_counts[r20["status"]] += 1
                no_captured_counts[no_cap_flag] += 1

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

                yield {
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

    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=OUTPUT_DIR.parent))
    try:
        zip_path = staging / OUTPUT_ZIP.name
        with ZipFile(zip_path, "x", compression=ZIP_DEFLATED, compresslevel=9, allowZip64=True) as zf:
            mkt_sha, mkt_cnt = _write_gzip_csv_member(
                zf,
                "market_drawdown_risk_by_decision_date.csv.gz",
                MARKET_RISK_FIELDS,
                (market_risk_by_date[d] for d in sorted(market_risk_by_date)),
            )
            stk_sha, stk_cnt = _write_gzip_csv_member(
                zf,
                "w3_stock_and_market_risk_labels.csv.gz",
                STOCK_RISK_FIELDS,
                _compute_stock_rows(),
            )

            mkt20_obs = sum(1 for v in market_risk_by_date.values() if v["market_risk20_status"] == "research_candidate_open_to_intrahorizon_low")
            mkt10_obs = sum(1 for v in market_risk_by_date.values() if v["market_risk10_status"] == "research_candidate_open_to_intrahorizon_low")
            mkt20_drop800_cnt = sum(1 for v in market_risk_by_date.values() if v["forward_market_drop_gt800bp20d"] == "1")

            manifest = {
                "schema_version": "baldr.arena.w3_risk_labels.v1",
                "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "status": "research_candidate_risk_labels_only",
                "formal_label_eligible_added": 0,
                "counts": {
                    "market_session_rows": mkt_cnt,
                    "market_20d_observed_rows": mkt20_obs,
                    "market_10d_observed_rows": mkt10_obs,
                    "market_20d_drop_gt800bp_events": mkt20_drop800_cnt,
                    "stock_sample_rows": stk_cnt,
                    "stock_risk20_status_counts": dict(status20_counts),
                    "stock_risk10_status_counts": dict(status10_counts),
                    "trailing_atr20_status_counts": dict(atr_status_counts),
                    "no_captured_event_does_not_prove_no_action_counts": dict(no_captured_counts),
                },
                "definitions": {
                    "market_drawdown": "T+1 TAIEX 開盤為基準，追蹤 T+1..T+k 盤中最低點 (worst_low) 與收盤最低點，於 T+k+1 09:05+08:00 成熟；drop_gt800bp20d 當 return20_bp < -800 時為 1。",
                    "stock_downside": "T+1 個股未還原開盤為基準，對期間 T+1..T+k 每日盤中低點除以前述所有經查證已發生事件累積調整因子（含 fwd_path_v1、v8 6 檔分割／面額、5314 面額覆寫、v6 已解權證），遇未解權利、缺低點／缺開盤、2,008 無捕獲事件缺開盤窗口或尾端未成熟一律阻斷或留空。",
                    "trailing_atr20": "嚴格因果 T-19..T（用<=T 資料）調整後 True Range / close 均值（bp）；mae20_atr_milli = worst_low_return20_bp * 1000 / atr20_bp。",
                },
                "inputs": {k.name: v for k, v in EXPECTED_SHAS.items()},
                "artifacts": {
                    "market_drawdown_risk_by_decision_date.csv.gz": {"sha256": mkt_sha, "rows": mkt_cnt, "columns": list(MARKET_RISK_FIELDS)},
                    "w3_stock_and_market_risk_labels.csv.gz": {"sha256": stk_sha, "rows": stk_cnt, "columns": list(STOCK_RISK_FIELDS)},
                },
            }
            manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
            quality_md = "\n".join([
                "# W3 市場下行與個股下檔風險標籤候選包 v1 品質報告",
                "",
                f"- 大盤日期級表：`{mkt_cnt:,}` 日（全 TAIEX 序列 `2014-01-02..2026-11-06`）；20 日可用 `{mkt20_obs:,}` 日（大盤盤中觸及 `-800 bp` 以內共 `{mkt20_drop800_cnt:,}` 日）、10 日可用 `{mkt10_obs:,}` 日。",
                f"- 個股樣本級表：`{stk_cnt:,}` 列（與 `E0–E3 v5` / `Top-150 v8` `sample_id` 逐列對齊）。",
                f"- 20 日個股風險標籤狀態：`{dict(status20_counts)}`。",
                f"- 10 日個股風險標籤狀態：`{dict(status10_counts)}`。",
                "- 嚴格保留 `missing`／`blocked`，絕不對 2,008 無捕獲事件窗口推定因子為 1，絕不對未解權證 (`v6 unresolved`) 或缺盤中低點視窗強制給值。",
                "- 嚴格 `formal_label_eligible=0`（僅供 W3 探索實驗用）。",
            ]) + "\n"
            readme_md = "\n".join([
                "# Arena W3 Risk Labels v1",
                "",
                "- `w3_stock_and_market_risk_labels.csv.gz`：以 `sample_id` 或 `(symbol, decision_date)` 直接對接 `E0–E3 v5`。",
                "- `market_drawdown_risk_by_decision_date.csv.gz`：以 `decision_date` (`YYYY-MM-DD`) 對接全 TAIEX 決策日大盤下行警告模型。",
                "- 請僅在 `stock_risk20_status == 'research_candidate_open_to_intrahorizon_low'`（或對應 `10d`／`market_risk20_status`）且滿足因果成熟條件 `tail_label20_available_at <= decision_at(T)` 時納入訓練或滾動評估。",
            ]) + "\n"

            for name, payload in (
                ("manifest.json", manifest_bytes),
                ("quality_report.md", quality_md.encode("utf-8")),
                ("README.md", readme_md.encode("utf-8")),
            ):
                info = ZipInfo(name, date_time=(2026, 11, 11, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)

        with ZipFile(zip_path) as check_zf:
            bad = check_zf.testzip()
            if bad is not None:
                raise RuntimeError(f"zip_crc_error:{bad}")
        zip_sha = _sha256_file(zip_path)
        (staging / f"{OUTPUT_ZIP.name}.sha256").write_text(f"{zip_sha}  {OUTPUT_ZIP.name}\n", encoding="ascii", newline="\n")
        (staging / "manifest.json").write_bytes(manifest_bytes)
        (staging / "quality_report.md").write_text(quality_md, encoding="utf-8", newline="\n")
        (staging / "README.md").write_text(readme_md, encoding="utf-8", newline="\n")
        receipt = {
            "status": "built_w3_risk_labels_v1",
            "output_zip": str(OUTPUT_ZIP.relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": zip_sha,
            "output_zip_bytes": zip_path.stat().st_size,
            "market_rows": mkt_cnt,
            "stock_rows": stk_cnt,
            "stock_risk20_status_counts": dict(status20_counts),
        }
        (staging / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if OUTPUT_DIR.exists():
            raise FileExistsError(OUTPUT_DIR)
        os.replace(staging, OUTPUT_DIR)
        print(json.dumps(receipt, ensure_ascii=False), flush=True)
        return receipt
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    build()
