"""建置 W1／W5 市場狀態與三大法人側寫資料包 v2。

沿用不可變基線 v12、Top-150 v8、E0-E3 v5 與 W1/W5 v1，擴充涵蓋全部 3,073 個
v12 決策日（含 3,023 個 Top-150 決策日與 50 個無 Top-150 決策日）、完整 BFI82U
分制不拼接欄位、TAIEX 多期間報酬／波動／回撤、全市場截面等權與離散度指標，
以及嚴格因果（僅用 <= T 歷史）滾動分位數與 W5 2x2／6 象限狀態標記。
不覆寫任何既有資料包，不寫入正式資料庫，不宣稱 BFI82U 具備盤中 15:00 PIT 資格。
"""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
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
V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
V12_ARCHIVE = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
E0_E3_V5_ARCHIVE = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
SIDECAR_V1_ARCHIVE = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261109_v1/arena_w1_w5_market_regime_sidecar_v1.zip"

EXPECTED_V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_V12_SHA256 = "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb"
EXPECTED_E0_E3_V5_SHA256 = "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74"
EXPECTED_SIDECAR_V1_SHA256 = "39e9203328ce66be050d6af7eea040be005593c282ceb3754569cc06a7d60e6d"

OUTPUT_DIR = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2"
OUTPUT_ZIP = OUTPUT_DIR / "arena_w1_w5_market_regime_sidecar_v2.zip"

NULL_TOKENS = {"", "null", "none", "na", "nan"}

OUTPUT_COLUMNS = (
    "decision_date",
    "decision_date_yyyymmdd",
    "decision_at",
    "in_v8_top150_decision_dates",
    "in_v12_matrix_decision_dates",
    "market_feature_status",
    "taiex_price_index_close",
    "taiex_total_return_index_close",
    "taiex_price_return5_bp",
    "taiex_price_return10_bp",
    "taiex_price_return20_bp",
    "taiex_price_return60_bp",
    "taiex_price_return120_bp",
    "taiex_total_return20_bp",
    "taiex_total_return60_bp",
    "taiex_realized_volatility10_bp",
    "taiex_realized_volatility20_bp",
    "taiex_realized_volatility60_bp",
    "taiex_close_vs_ma20_bp",
    "taiex_close_vs_ma60_bp",
    "taiex_drawdown_from_60d_high_bp",
    "taiex_drawdown_from_252d_high_bp",
    "market_breadth_60ma_bp",
    "market_breadth_60ma_above_count",
    "market_breadth_60ma_eligible_count",
    "v12_observed_symbol_count",
    "v12_candidate_price_valid_count",
    "observed_ew_momentum20_mean_bp",
    "observed_ew_momentum20_median_bp",
    "observed_positive_mom20_breadth_bp",
    "observed_momentum20_iqr_bp",
    "taiex_ret60_causal_pct_rank_252d_bp",
    "taiex_vol20_causal_pct_rank_252d_bp",
    "breadth60_causal_pct_rank_252d_bp",
    "taiex_ret20_winsor_252d_bp",
    "taiex_vol20_winsor_252d_bp",
    "w5_regime_2x2_causal",
    "w5_regime_6quad_causal",
    "w5_regime_status",
    "bfi_source_report_date",
    "bfi_available_session_date",
    "bfi_source_regime",
    "bfi_observation_status",
    "bfi_foreign_label",
    "bfi_source_schema_sha256",
    "bfi_cutoff_eligibility",
    "bfi_pit_qualified",
    "market_foreign_legacy_buy_amount_twd_lag1",
    "market_foreign_legacy_sell_amount_twd_lag1",
    "market_foreign_legacy_net_amount_twd_lag1",
    "market_foreign_ex_dealer_buy_amount_twd_lag1",
    "market_foreign_ex_dealer_sell_amount_twd_lag1",
    "market_foreign_ex_dealer_net_amount_twd_lag1",
    "market_foreign_dealer_buy_amount_twd_lag1",
    "market_foreign_dealer_sell_amount_twd_lag1",
    "market_foreign_dealer_net_amount_twd_lag1",
    "market_investment_trust_buy_amount_twd_lag1",
    "market_investment_trust_sell_amount_twd_lag1",
    "market_investment_trust_net_amount_twd_lag1",
    "market_dealer_proprietary_buy_amount_twd_lag1",
    "market_dealer_proprietary_sell_amount_twd_lag1",
    "market_dealer_proprietary_net_amount_twd_lag1",
    "market_dealer_hedging_buy_amount_twd_lag1",
    "market_dealer_hedging_sell_amount_twd_lag1",
    "market_dealer_hedging_net_amount_twd_lag1",
    "market_market_total_buy_amount_twd_lag1",
    "market_market_total_sell_amount_twd_lag1",
    "market_market_total_net_amount_twd_lag1",
    "market_foreign_legacy_net_amount_20d_z_milli_lag1",
    "market_foreign_ex_dealer_net_amount_20d_z_milli_lag1",
    "market_investment_trust_net_amount_20d_z_milli_lag1",
    "market_market_total_net_amount_20d_z_milli_lag1",
)

BFI_PASSTHROUGH_AMOUNT_COLS = (
    "market_foreign_legacy_buy_amount_twd_lag1",
    "market_foreign_legacy_sell_amount_twd_lag1",
    "market_foreign_legacy_net_amount_twd_lag1",
    "market_foreign_ex_dealer_buy_amount_twd_lag1",
    "market_foreign_ex_dealer_sell_amount_twd_lag1",
    "market_foreign_ex_dealer_net_amount_twd_lag1",
    "market_foreign_dealer_buy_amount_twd_lag1",
    "market_foreign_dealer_sell_amount_twd_lag1",
    "market_foreign_dealer_net_amount_twd_lag1",
    "market_investment_trust_buy_amount_twd_lag1",
    "market_investment_trust_sell_amount_twd_lag1",
    "market_investment_trust_net_amount_twd_lag1",
    "market_dealer_proprietary_buy_amount_twd_lag1",
    "market_dealer_proprietary_sell_amount_twd_lag1",
    "market_dealer_proprietary_net_amount_twd_lag1",
    "market_dealer_hedging_buy_amount_twd_lag1",
    "market_dealer_hedging_sell_amount_twd_lag1",
    "market_dealer_hedging_net_amount_twd_lag1",
    "market_market_total_buy_amount_twd_lag1",
    "market_market_total_sell_amount_twd_lag1",
    "market_market_total_net_amount_twd_lag1",
    "market_foreign_legacy_net_amount_20d_z_milli_lag1",
    "market_foreign_ex_dealer_net_amount_20d_z_milli_lag1",
)


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_member(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member) as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _norm(value: str | None) -> str:
    text = (value or "").strip()
    return "" if text.casefold() in NULL_TOKENS else text


def _iso_day(value: str) -> str:
    clean = value.replace("-", "").strip()
    if len(clean) != 8 or not clean.isdigit():
        raise ValueError(f"invalid_date:{value!r}")
    return f"{clean[:4]}-{clean[4:6]}-{clean[6:]}"


def _int_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _iter_gzip_csv(archive: ZipFile, member: str):
    binary = archive.open(member)
    gzip_stream = gzip.GzipFile(fileobj=binary, mode="rb")
    text = io.TextIOWrapper(gzip_stream, encoding="utf-8-sig", newline="")
    return csv.DictReader(text)


def _linear_quantile_decimal(sorted_vals: list[int], q_num: int, q_den: int) -> Decimal:
    n = len(sorted_vals)
    if n == 0:
        raise ValueError("empty_quantile_input")
    if n == 1:
        return Decimal(sorted_vals[0])
    with localcontext() as ctx:
        ctx.prec = 50
        pos = Decimal(n - 1) * Decimal(q_num) / Decimal(q_den)
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        frac = pos - Decimal(lo)
        return Decimal(sorted_vals[lo]) * (Decimal("1") - frac) + Decimal(sorted_vals[hi]) * frac


def _rolling_z_20d_milli(ordered_values: list[int | None]) -> list[int | None]:
    out: list[int | None] = []
    for i in range(len(ordered_values)):
        if i < 19:
            out.append(None)
            continue
        window = ordered_values[i - 19 : i + 1]
        if any(v is None for v in window):
            out.append(None)
            continue
        vals = [Decimal(v) for v in window if v is not None]
        with localcontext() as ctx:
            ctx.prec = 60
            mean = sum(vals, Decimal("0")) / Decimal(20)
            var = sum(((v - mean) ** 2 for v in vals), Decimal("0")) / Decimal(20)
            std = var.sqrt()
            if std == 0:
                out.append(None)
            else:
                out.append(int(((vals[-1] - mean) / std * Decimal(1000)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)))
    return out


def _csv_gzip_bytes(rows: list[dict[str, str]]) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            writer = csv.DictWriter(text, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    return raw.getvalue()


def _deterministic_zip(path: Path, members: dict[str, bytes]) -> None:
    with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in members.items():
            info = ZipInfo(name, date_time=(2026, 11, 11, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content, compress_type=ZIP_DEFLATED, compresslevel=9)


def build() -> dict[str, Any]:
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")
    for p, exp in (
        (V8_ARCHIVE, EXPECTED_V8_SHA256),
        (V12_ARCHIVE, EXPECTED_V12_SHA256),
        (E0_E3_V5_ARCHIVE, EXPECTED_E0_E3_V5_SHA256),
        (SIDECAR_V1_ARCHIVE, EXPECTED_SIDECAR_V1_SHA256),
    ):
        if not p.is_file():
            raise FileNotFoundError(p)
        actual = _sha256_path(p)
        if actual != exp:
            raise ValueError(f"hash_mismatch:{p.name}:{actual}!={exp}")

    # 1. 讀取 v8 基準指數、BFI82U 與 Top-150 決策日覆蓋
    sessions: list[str] = []
    taiex_close: dict[str, Decimal] = {}
    tri_close: dict[str, Decimal] = {}
    bfi_rows: dict[str, dict[str, str]] = {}
    top150_dates: set[str] = set()
    with ZipFile(V8_ARCHIVE) as v8:
        bfi_member_sha = _sha256_member(v8, "bfi82u/market_bfi82u_features.csv.gz")
        bench_member_sha = _sha256_member(v8, "benchmark_daily_endpoints.csv.gz")
        for row in _iter_gzip_csv(v8, "benchmark_daily_endpoints.csv.gz"):
            day = _iso_day(row["session_date"])
            sessions.append(day)
            taiex_close[day] = Decimal(row["taiex_price_index_close"])
            tri_close[day] = Decimal(row["total_return_index_close"])
        if sessions != sorted(sessions) or len(set(sessions)) != len(sessions):
            raise ValueError("benchmark_sessions_not_strictly_sorted_unique")
        for row in _iter_gzip_csv(v8, "bfi82u/market_bfi82u_features.csv.gz"):
            day = _iso_day(row["decision_date"])
            if day in bfi_rows:
                raise ValueError(f"duplicate_bfi_date:{day}")
            bfi_rows[day] = {k: _norm(v) for k, v in row.items()}
        for row in _iter_gzip_csv(v8, "daily_liquid150_coverage.csv.gz"):
            day = _iso_day(row["decision_date"])
            if int(_norm(row["selected_symbol_count"]) or "0") > 0:
                top150_dates.add(day)

    # 2. 驗證 E0-E3 v5 決策日集合完全等於 Top-150 3,023 日
    e5_dates: set[str] = set()
    with ZipFile(E0_E3_V5_ARCHIVE) as e5:
        for row in _iter_gzip_csv(e5, "arena_cross_market_e0_e3_model_matrix.csv.gz"):
            e5_dates.add(_iso_day(row["decision_date"]))
    if e5_dates != top150_dates or len(e5_dates) != 3023:
        raise ValueError(f"top150_e5_date_mismatch:{len(e5_dates)}:{len(top150_dates)}")

    # 3. 讀取 W1/W5 v1 以供後續嚴格比對共線 6 個市場／外資欄
    v1_by_date: dict[str, dict[str, str]] = {}
    with ZipFile(SIDECAR_V1_ARCHIVE) as v1:
        for row in _iter_gzip_csv(v1, "market_regime_by_decision_date.csv.gz"):
            day = _iso_day(row["decision_date"])
            v1_by_date[day] = {k: _norm(v) for k, v in row.items()}
    if set(v1_by_date) != top150_dates:
        raise ValueError("v1_dates_mismatch_top150")

    # 4. 讀取 v12 全市場寬度 + 串流統計全體觀測標的 20d 動能等權與離散度
    breadth_by_date: dict[str, dict[str, str]] = {}
    obs_total_counts: dict[str, int] = defaultdict(int)
    obs_mom20_vals: dict[str, list[int]] = defaultdict(list)
    v12_dates: set[str] = set()
    with ZipFile(V12_ARCHIVE) as v12:
        breadth_member_sha = _sha256_member(v12, "market_breadth_60ma_daily.csv.gz")
        for row in _iter_gzip_csv(v12, "market_breadth_60ma_daily.csv.gz"):
            day = _iso_day(row["date"])
            breadth_by_date[day] = {k: _norm(v) for k, v in row.items()}
        with v12.open("arena_dataset.csv.gz") as raw_bin:
            with gzip.GzipFile(fileobj=raw_bin, mode="rb") as gz:
                with io.TextIOWrapper(gz, encoding="utf-8-sig", newline="") as text:
                    reader = csv.DictReader(text)
                    for row in reader:
                        day = row["decision_date"]
                        v12_dates.add(day)
                        obs_total_counts[day] += 1
                        if row["price_feature_status"] == "candidate_adjusted_for_captured_result_tables":
                            m20 = _norm(row.get("momentum20_adjusted_close_bp"))
                            if m20:
                                obs_mom20_vals[day].append(int(m20))

    decision_dates = sorted(v12_dates)
    if set(decision_dates) != set(bfi_rows) or len(decision_dates) != 3073:
        raise ValueError(f"v12_bfi_date_mismatch:{len(decision_dates)}:{len(bfi_rows)}")

    # 5. 計算全 TAIEX 交易日之因果趨勢、波動與回撤指標（精確對齊 v9/v12 Decimal prec=40/50 口徑）
    taiex_metrics: dict[str, dict[str, int | None]] = {}
    with localcontext() as ctx:
        ctx.prec = 50
        for idx, day in enumerate(sessions):
            cur = taiex_close[day]
            cur_tri = tri_close[day]
            rec: dict[str, int | None] = {
                "ret5": None, "ret10": None, "ret20": None, "ret60": None, "ret120": None,
                "tri_ret20": None, "tri_ret60": None,
                "vol10": None, "vol20": None, "vol60": None,
                "vs_ma20": None, "vs_ma60": None,
                "dd60": None, "dd252": None,
            }
            if idx >= 5:
                rec["ret5"] = _int_bp((cur / taiex_close[sessions[idx - 5]] - Decimal("1")) * Decimal("10000"))
            if idx >= 10:
                rec["ret10"] = _int_bp((cur / taiex_close[sessions[idx - 10]] - Decimal("1")) * Decimal("10000"))
                rets10 = [
                    taiex_close[sessions[p]] / taiex_close[sessions[p - 1]] - Decimal("1")
                    for p in range(idx - 9, idx + 1)
                ]
                mean10 = sum(rets10, Decimal("0")) / Decimal(10)
                var10 = sum(((r - mean10) ** 2 for r in rets10), Decimal("0")) / Decimal(10)
                rec["vol10"] = _int_bp(var10.sqrt() * Decimal("10000"))
            if idx >= 20:
                rec["ret20"] = _int_bp((cur / taiex_close[sessions[idx - 20]] - Decimal("1")) * Decimal("10000"))
                rec["tri_ret20"] = _int_bp((cur_tri / tri_close[sessions[idx - 20]] - Decimal("1")) * Decimal("10000"))
                rets20 = [
                    taiex_close[sessions[p]] / taiex_close[sessions[p - 1]] - Decimal("1")
                    for p in range(idx - 19, idx + 1)
                ]
                mean20 = sum(rets20, Decimal("0")) / Decimal(20)
                var20 = sum(((r - mean20) ** 2 for r in rets20), Decimal("0")) / Decimal(20)
                rec["vol20"] = _int_bp(var20.sqrt() * Decimal("10000"))
                ma20 = sum((taiex_close[sessions[p]] for p in range(idx - 19, idx + 1)), Decimal("0")) / Decimal(20)
                rec["vs_ma20"] = _int_bp((cur / ma20 - Decimal("1")) * Decimal("10000"))
            if idx >= 60:
                rec["ret60"] = _int_bp((cur / taiex_close[sessions[idx - 60]] - Decimal("1")) * Decimal("10000"))
                rec["tri_ret60"] = _int_bp((cur_tri / tri_close[sessions[idx - 60]] - Decimal("1")) * Decimal("10000"))
                rets60 = [
                    taiex_close[sessions[p]] / taiex_close[sessions[p - 1]] - Decimal("1")
                    for p in range(idx - 59, idx + 1)
                ]
                mean60 = sum(rets60, Decimal("0")) / Decimal(60)
                var60 = sum(((r - mean60) ** 2 for r in rets60), Decimal("0")) / Decimal(60)
                rec["vol60"] = _int_bp(var60.sqrt() * Decimal("10000"))
                ma60 = sum((taiex_close[sessions[p]] for p in range(idx - 59, idx + 1)), Decimal("0")) / Decimal(60)
                rec["vs_ma60"] = _int_bp((cur / ma60 - Decimal("1")) * Decimal("10000"))
                hi60 = max(taiex_close[sessions[p]] for p in range(idx - 59, idx + 1))
                rec["dd60"] = _int_bp((cur / hi60 - Decimal("1")) * Decimal("10000"))
            if idx >= 120:
                rec["ret120"] = _int_bp((cur / taiex_close[sessions[idx - 120]] - Decimal("1")) * Decimal("10000"))
            if idx >= 252:
                hi252 = max(taiex_close[sessions[p]] for p in range(idx - 251, idx + 1))
                rec["dd252"] = _int_bp((cur / hi252 - Decimal("1")) * Decimal("10000"))
            taiex_metrics[day] = rec

    # 6. 計算投信與市場總額 20 日滾動 Z (milli, 嚴格用已滯後序列 `lag1`)
    trust_series = [
        int(bfi_rows[d]["market_investment_trust_net_amount_twd_lag1"])
        if bfi_rows[d].get("market_investment_trust_net_amount_twd_lag1")
        else None
        for d in decision_dates
    ]
    total_series = [
        int(bfi_rows[d]["market_market_total_net_amount_twd_lag1"])
        if bfi_rows[d].get("market_market_total_net_amount_twd_lag1")
        else None
        for d in decision_dates
    ]
    trust_z_list = _rolling_z_20d_milli(trust_series)
    total_z_list = _rolling_z_20d_milli(total_series)

    # 7. 計算嚴格因果（<= T, 最多回看 252 決策日、至少需 60 筆歷史＋當日觀測）滾動分位數與 W5 象限
    ret60_hist: list[int] = []
    ret20_hist: list[int] = []
    vol20_hist: list[int] = []
    breadth_hist: list[int] = []
    output_rows: list[dict[str, str]] = []
    v1_compare_checked = 0
    regime_2x2_counts: dict[str, int] = defaultdict(int)
    regime_6quad_counts: dict[str, int] = defaultdict(int)

    for i, day in enumerate(decision_dates):
        tm = taiex_metrics[day]
        br = breadth_by_date[day]
        bfi = bfi_rows[day]
        ret20 = tm["ret20"]
        vol20 = tm["vol20"]
        ret60 = tm["ret60"]
        breadth_bp = int(br["breadth_bp"]) if br.get("breadth_bp") else None
        if ret20 is None or vol20 is None or ret60 is None:
            raise ValueError(f"missing_core_taiex_metric_on_decision_date:{day}")

        ret60_hist.append(ret60)
        ret20_hist.append(ret20)
        vol20_hist.append(vol20)
        if breadth_bp is not None:
            breadth_hist.append(breadth_bp)

        w_ret60 = ret60_hist[-252:]
        w_ret20 = ret20_hist[-252:]
        w_vol20 = vol20_hist[-252:]
        w_br = breadth_hist[-252:]

        if len(w_vol20) < 60:
            ret60_pct_str = ""
            vol20_pct_str = ""
            br_pct_str = ""
            ret20_win_str = ""
            vol20_win_str = ""
            reg_2x2 = "missing_warmup"
            reg_6quad = "missing_warmup"
            w5_status = "missing_warmup"
        else:
            with localcontext() as ctx:
                ctx.prec = 50
                def _pct_rank_bp(win: list[int], val: int) -> int:
                    le_cnt = sum(1 for x in win if x <= val)
                    return _int_bp(Decimal(le_cnt) * Decimal("10000") / Decimal(len(win)))

                def _winsor_5_95_bp(win: list[int], val: int) -> int:
                    sw = sorted(win)
                    lo = _linear_quantile_decimal(sw, 5, 100)
                    hi = _linear_quantile_decimal(sw, 95, 100)
                    clipped = min(max(Decimal(val), lo), hi)
                    return _int_bp(clipped)

                ret60_pct = _pct_rank_bp(w_ret60, ret60)
                vol20_pct = _pct_rank_bp(w_vol20, vol20)
                br_pct_str = str(_pct_rank_bp(w_br, breadth_bp)) if (breadth_bp is not None and len(w_br) >= 60) else ""
                ret20_win = _winsor_5_95_bp(w_ret20, ret20)
                vol20_win = _winsor_5_95_bp(w_vol20, vol20)

            ret60_pct_str = str(ret60_pct)
            vol20_pct_str = str(vol20_pct)
            ret20_win_str = str(ret20_win)
            vol20_win_str = str(vol20_win)
            trend_side = "bull" if ret60 > 0 else "bear"
            vol_2_side = "high_vol" if vol20_pct >= 5000 else "low_vol"
            vol_3_side = "low_vol" if vol20_pct < 3333 else ("mid_vol" if vol20_pct < 6667 else "high_vol")
            reg_2x2 = f"{trend_side}_{vol_2_side}"
            reg_6quad = f"{trend_side}_{vol_3_side}"
            w5_status = "causal_rolling_252d_min60"

        regime_2x2_counts[reg_2x2] += 1
        regime_6quad_counts[reg_6quad] += 1

        # 截面 v12 等權與離散度
        moms = sorted(obs_mom20_vals.get(day, []))
        if moms:
            with localcontext() as ctx:
                ctx.prec = 50
                ew_mean = _int_bp(Decimal(sum(moms)) / Decimal(len(moms)))
                ew_median = _int_bp(_linear_quantile_decimal(moms, 1, 2))
                q75 = _linear_quantile_decimal(moms, 3, 4)
                q25 = _linear_quantile_decimal(moms, 1, 4)
                iqr = _int_bp(q75 - q25)
                pos_cnt = sum(1 for x in moms if x > 0)
                pos_breadth = _int_bp(Decimal(pos_cnt) * Decimal("10000") / Decimal(len(moms)))
            ew_mean_s, ew_med_s, pos_br_s, iqr_s = str(ew_mean), str(ew_median), str(pos_breadth), str(iqr)
        else:
            ew_mean_s = ew_med_s = pos_br_s = iqr_s = ""

        # 若在 Top-150 v1 內，強制逐位對齊檢查 6 欄共享數值與 regime metadata
        if day in v1_by_date:
            v1_row = v1_by_date[day]
            checks = {
                "taiex_price_return20_bp": str(ret20),
                "taiex_realized_volatility20_bp": str(vol20),
                "market_breadth_60ma_bp": "" if breadth_bp is None else str(breadth_bp),
                "taiex_price_return60_bp": str(ret60),
                "market_foreign_legacy_net_amount_20d_z_milli_lag1": bfi["market_foreign_legacy_net_amount_20d_z_milli_lag1"],
                "market_foreign_ex_dealer_net_amount_20d_z_milli_lag1": bfi["market_foreign_ex_dealer_net_amount_20d_z_milli_lag1"],
                "bfi_source_regime": bfi["source_regime"],
            }
            for k, actual_val in checks.items():
                if v1_row[k] != actual_val:
                    raise ValueError(f"v1_consistency_mismatch:{day}:{k}:{v1_row[k]}!={actual_val}")
            v1_compare_checked += 1

        row_out = {
            "decision_date": day,
            "decision_date_yyyymmdd": day.replace("-", ""),
            "decision_at": f"{day}T15:00:00+08:00",
            "in_v8_top150_decision_dates": "1" if day in top150_dates else "0",
            "in_v12_matrix_decision_dates": "1",
            "market_feature_status": "observed_all_market_sources" if breadth_bp is not None else "observed_taiex_bfi_missing_breadth",
            "taiex_price_index_close": format(taiex_close[day], "f"),
            "taiex_total_return_index_close": format(tri_close[day], "f"),
            "taiex_price_return5_bp": "" if tm["ret5"] is None else str(tm["ret5"]),
            "taiex_price_return10_bp": "" if tm["ret10"] is None else str(tm["ret10"]),
            "taiex_price_return20_bp": str(ret20),
            "taiex_price_return60_bp": str(ret60),
            "taiex_price_return120_bp": "" if tm["ret120"] is None else str(tm["ret120"]),
            "taiex_total_return20_bp": "" if tm["tri_ret20"] is None else str(tm["tri_ret20"]),
            "taiex_total_return60_bp": "" if tm["tri_ret60"] is None else str(tm["tri_ret60"]),
            "taiex_realized_volatility10_bp": "" if tm["vol10"] is None else str(tm["vol10"]),
            "taiex_realized_volatility20_bp": str(vol20),
            "taiex_realized_volatility60_bp": "" if tm["vol60"] is None else str(tm["vol60"]),
            "taiex_close_vs_ma20_bp": "" if tm["vs_ma20"] is None else str(tm["vs_ma20"]),
            "taiex_close_vs_ma60_bp": "" if tm["vs_ma60"] is None else str(tm["vs_ma60"]),
            "taiex_drawdown_from_60d_high_bp": "" if tm["dd60"] is None else str(tm["dd60"]),
            "taiex_drawdown_from_252d_high_bp": "" if tm["dd252"] is None else str(tm["dd252"]),
            "market_breadth_60ma_bp": "" if breadth_bp is None else str(breadth_bp),
            "market_breadth_60ma_above_count": br["above_count"],
            "market_breadth_60ma_eligible_count": br["eligible_count"],
            "v12_observed_symbol_count": str(obs_total_counts[day]),
            "v12_candidate_price_valid_count": str(len(moms)),
            "observed_ew_momentum20_mean_bp": ew_mean_s,
            "observed_ew_momentum20_median_bp": ew_med_s,
            "observed_positive_mom20_breadth_bp": pos_br_s,
            "observed_momentum20_iqr_bp": iqr_s,
            "taiex_ret60_causal_pct_rank_252d_bp": ret60_pct_str,
            "taiex_vol20_causal_pct_rank_252d_bp": vol20_pct_str,
            "breadth60_causal_pct_rank_252d_bp": br_pct_str,
            "taiex_ret20_winsor_252d_bp": ret20_win_str,
            "taiex_vol20_winsor_252d_bp": vol20_win_str,
            "w5_regime_2x2_causal": reg_2x2,
            "w5_regime_6quad_causal": reg_6quad,
            "w5_regime_status": w5_status,
            "bfi_source_report_date": bfi["source_report_date"],
            "bfi_available_session_date": bfi["available_session_date"],
            "bfi_source_regime": bfi["source_regime"],
            "bfi_observation_status": bfi["observation_status"],
            "bfi_foreign_label": bfi["foreign_label"],
            "bfi_source_schema_sha256": bfi["source_schema_sha256"],
            "bfi_cutoff_eligibility": "unknown_intraday_publication_time",
            "bfi_pit_qualified": "false",
            **{col: bfi.get(col, "") for col in BFI_PASSTHROUGH_AMOUNT_COLS},
            "market_investment_trust_net_amount_20d_z_milli_lag1": "" if trust_z_list[i] is None else str(trust_z_list[i]),
            "market_market_total_net_amount_20d_z_milli_lag1": "" if total_z_list[i] is None else str(total_z_list[i]),
        }
        output_rows.append(row_out)

    csv_bytes = _csv_gzip_bytes(output_rows)
    csv_member_sha256 = hashlib.sha256(csv_bytes).hexdigest()

    missing_counts = {
        col: sum(1 for row in output_rows if row[col] == "")
        for col in OUTPUT_COLUMNS
    }
    coverage_rates = {
        col: round((len(output_rows) - missing_counts[col]) / len(output_rows), 6)
        for col in OUTPUT_COLUMNS
    }
    manifest = {
        "schema_version": "baldr.arena.w1_w5_market_regime_date_sidecar.v2",
        "status": "research_candidate_optional_date_level_feature_sidecar",
        "candidate_only": True,
        "row_count": len(output_rows),
        "unique_decision_dates": len(output_rows),
        "decision_date_range": [decision_dates[0], decision_dates[-1]],
        "top150_decision_date_count": len(top150_dates),
        "v12_only_zero_top150_date_count": len(output_rows) - len(top150_dates),
        "join_keys": ["decision_date (YYYY-MM-DD, E0-E3 v5 / v8 / v12)", "decision_date_yyyymmdd (YYYYMMDD, sidecar v1)"],
        "columns": list(OUTPUT_COLUMNS),
        "v1_exact_parity_checked_dates": v1_compare_checked,
        "bfi_regime_separation": {
            "rule": "foreign_legacy and foreign_split_ex_dealer remain strictly separate columns; inactive regime cells remain blank.",
            "regime_counts": {
                reg: sum(1 for r in output_rows if r["bfi_source_regime"] == reg)
                for reg in sorted({r["bfi_source_regime"] for r in output_rows})
            },
            "bfi_intraday_publication_time": "unknown",
            "bfi_cutoff_eligibility": "unknown_intraday_publication_time",
            "bfi_pit_qualified": False,
        },
        "causal_window_spec": {
            "taiex_features": "嚴格使用 <= T 收盤（benchmark_daily_endpoints）",
            "cross_sectional_v12": "嚴格使用 T 日 v12 截面候選動能，不含未來欄",
            "quantile_and_w5_buckets": "僅使用 [T-251 .. T] 因果視窗（至少 60 個決策日觀測；前 59 日標記 missing_warmup）",
        },
        "w5_regime_2x2_counts": dict(regime_2x2_counts),
        "w5_regime_6quad_counts": dict(regime_6quad_counts),
        "missing_counts": missing_counts,
        "coverage_rates": coverage_rates,
        "qualification": {
            "formal_label_eligible_added": 0,
            "pit_qualified": False,
            "training_performed": False,
            "formal_database_written": False,
        },
        "inputs": {
            "v8": {"path": str(V8_ARCHIVE.relative_to(ROOT)).replace("\\", "/"), "sha256": EXPECTED_V8_SHA256, "bfi_member_sha256": bfi_member_sha, "benchmark_member_sha256": bench_member_sha},
            "v12": {"path": str(V12_ARCHIVE.relative_to(ROOT)).replace("\\", "/"), "sha256": EXPECTED_V12_SHA256, "breadth_member_sha256": breadth_member_sha},
            "e0_e3_v5": {"path": str(E0_E3_V5_ARCHIVE.relative_to(ROOT)).replace("\\", "/"), "sha256": EXPECTED_E0_E3_V5_SHA256},
            "sidecar_v1": {"path": str(SIDECAR_V1_ARCHIVE.relative_to(ROOT)).replace("\\", "/"), "sha256": EXPECTED_SIDECAR_V1_SHA256},
        },
        "artifact": {
            "member": "market_regime_by_decision_date.csv.gz",
            "sha256": csv_member_sha256,
            "bytes": len(csv_bytes),
        },
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    quality_report = "\n".join([
        "# W1／W5 市場狀態側寫資料包 v2 品質報告",
        "",
        f"- 涵蓋決策日：`{len(output_rows):,}` 日（`{decision_dates[0]}` 至 `{decision_dates[-1]}`），含 Top-150 `{len(top150_dates):,}` 日與僅 `v12` 無 Top-150 `{len(output_rows) - len(top150_dates):,}` 日。",
        f"- 與 `sidecar v1` 共同 `3,023` 個決策日之核心 6 欄與 BFI regime 逐日一致性比對通過：`{v1_compare_checked:,}/{len(top150_dates):,}`。",
        "- BFI82U 嚴格保留 `foreign_legacy` 與 `foreign_split_ex_dealer` 分欄，未跨制度拼接；非活躍制度及暖機期間欄位均保留空白不補 0。",
        "- `bfi_cutoff_eligibility=unknown_intraday_publication_time`、`bfi_pit_qualified=false`：BFI 僅依下一交易日對齊，無法證明當日 15:00+08:00 前可得。",
        "- W5 2×2 與 6 象限狀態均採用嚴格因果 `<= T`（最多 252 交易日、至少 60 筆觀測）分位數；前 59 決策日明確標記 `missing_warmup`。",
        "- 本包僅含日期級市場候選特徵與狀態輔助欄，無目標標籤、無正式資料庫寫入、無模型訓練。",
    ]) + "\n"
    readme = "\n".join([
        "# W1／W5 Market Regime Sidecar v2",
        "",
        "以 `decision_date` (`YYYY-MM-DD`) 或 `decision_date_yyyymmdd` (`YYYYMMDD`) 關聯 `E0–E3 v5`、`Top-150 v8` 或 `v12`。",
        "涵蓋全數 `3,073` 個 `v12` 決策日；`in_v8_top150_decision_dates=1` 對應 `E0–E3 v5` 之 `3,023` 日。",
        "請勿跨制度直接合併 `foreign_legacy` 與 `foreign_split_ex_dealer`；所有空白皆代表缺值或暖機未滿，非 0。",
    ]) + "\n"

    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=OUTPUT_DIR.parent))
    try:
        (staging / "manifest.json").write_bytes(manifest_bytes)
        (staging / "quality_report.md").write_text(quality_report, encoding="utf-8", newline="\n")
        (staging / "README.md").write_text(readme, encoding="utf-8", newline="\n")
        zip_path = staging / OUTPUT_ZIP.name
        _deterministic_zip(
            zip_path,
            {
                "market_regime_by_decision_date.csv.gz": csv_bytes,
                "manifest.json": manifest_bytes,
                "quality_report.md": quality_report.encode("utf-8"),
                "README.md": readme.encode("utf-8"),
            },
        )
        zip_sha = _sha256_path(zip_path)
        (staging / f"{OUTPUT_ZIP.name}.sha256").write_text(f"{zip_sha}  {OUTPUT_ZIP.name}\n", encoding="ascii", newline="\n")
        receipt = {
            "status": "built_w1_w5_sidecar_v2",
            "output_zip": str(OUTPUT_ZIP.relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": zip_sha,
            "output_zip_bytes": zip_path.stat().st_size,
            "csv_member_sha256": csv_member_sha256,
            "row_count": len(output_rows),
            "v1_exact_parity_checked_dates": v1_compare_checked,
        }
        (staging / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if OUTPUT_DIR.exists():
            raise FileExistsError(OUTPUT_DIR)
        os.replace(staging, OUTPUT_DIR)
        print(json.dumps(receipt, ensure_ascii=False))
        return receipt
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    build()
