"""建置 W4 寬候選池（v12 全 2,215 標的／5,293,734 列）與 Top-150 約 18 核心穩健因果因子包 v1。

串流同步讀取不可變基線 v12（含 observed_population_inputs_v2）、Top-150 v8 與 E0-E3 v5，
以嚴格僅用 <= T 歷史之 Decimal(prec=50) 與公司行動窗口遮罩產生：
1. `w4_broad_universe_core_factors.csv.gz`：與 v12 逐列對齊之 5,293,734 列約 18 個因果核心因子與寬池資格狀態；
2. `w4_top150_core_factors.csv.gz`：453,450 列 Top-150 子集方便 Colab 秒級載入對照；
3. `w4_daily_universe_eligibility_summary.csv.gz`：3,073 個決策日寬池 vs Top-150 覆蓋統計。
本包不包含 W4 第一階段模型 OOF 分數（須待 Colab 實際訓練產生），不宣稱歷史 PIT universe 完整。
"""

from __future__ import annotations

import csv
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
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
V12_ARCHIVE = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
E0_E3_V5_ARCHIVE = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"

EXPECTED_SHAS = {
    V12_ARCHIVE: "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb",
    V8_ARCHIVE: "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103",
    E0_E3_V5_ARCHIVE: "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74",
}

OUTPUT_DIR = ROOT / "output/ml_arena_w4_universe_core_factors_20261111_v1"
OUTPUT_ZIP = OUTPUT_DIR / "arena_w4_universe_core_factors_v1.zip"

RETURN_SCALE = 10**10

FACTOR_FIELDS = (
    "sample_id",
    "symbol",
    "decision_date",
    "decision_at",
    "in_v12_observed_universe",
    "in_v8_top150",
    "v8_liquidity_rank20_amount",
    "w4_core_20d_eligible",
    "w4_core_60d_eligible",
    "w4_universe_eligibility_status",
    "v12_price_feature_status",
    "v12_volume_feature_status",
    # 18 核心穩健因果價量因子 (<= T)
    "ret5_adj_bp",
    "ret10_adj_bp",
    "ret20_adj_bp",
    "ret60_adj_bp",
    "rev5_neg_ret5_bp",
    "vol10_adj_bp",
    "vol20_adj_bp",
    "vol60_adj_bp",
    "close_vs_ma20_bp",
    "close_vs_ma60_bp",
    "close_in_60d_range_bp",
    "drawdown_from_60d_high_bp",
    "intraday_range20_mean_bp",
    "amihud_illiq20_bp_per_mtwd",
    "turnover_amount_average20_twd",
    "turnover_amount_change20_bp",
    "volume_average20_shares",
    "volume_change20_bp",
)

DAILY_SUMMARY_FIELDS = (
    "decision_date",
    "decision_at",
    "v12_observed_rows",
    "w4_core_20d_eligible_count",
    "w4_core_60d_eligible_count",
    "in_v8_top150_count",
    "historical_pit_universe_complete",
    "w4_stage1_oof_scores_ready",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dec(val: object) -> Decimal | None:
    s = str(val or "").strip().replace(",", "")
    if not s or s in {"--", "-", "null", "none", "NA", "nan"}:
        return None
    try:
        d = Decimal(s)
        return d if d.is_finite() else None
    except InvalidOperation:
        return None


def _int_bp(val: Decimal) -> int:
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _rounded_pop_std_bp(rets: list[int]) -> int:
    # 與 build_arena_observed_population_matrix_v10.py 完全一致的 Decimal/isqrt 無精度誤差標準差 (RETURN_SCALE=1e6)
    cnt = len(rets)
    sum_u = sum(rets)
    sum_sq = sum(r * r for r in rets)
    var_num = cnt * sum_sq - sum_u * sum_u
    if var_num <= 0:
        return 0
    scaled_num = var_num * (10_000**2)
    denom = cnt * RETURN_SCALE
    floor_v = math.isqrt(scaled_num) // denom
    mid_sq = ((2 * floor_v + 1) * denom) ** 2
    cmp = 4 * scaled_num - mid_sq
    if cmp > 0 or (cmp == 0 and floor_v % 2 == 1):
        floor_v += 1
    return floor_v


def _iso_day(compact: str) -> str:
    c = compact.replace("-", "").strip()
    if len(c) != 8 or not c.isdigit():
        raise ValueError(f"invalid_date:{compact!r}")
    return f"{c[:4]}-{c[4:6]}-{c[6:]}"


def _scale_list(vals: list[Decimal | None], factor: Decimal) -> None:
    for i, v in enumerate(vals):
        if v is not None:
            vals[i] = v * factor


def build() -> dict[str, Any]:
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")
    for path, exp in EXPECTED_SHAS.items():
        if not path.is_file():
            raise FileNotFoundError(path)
        act = _sha256_file(path)
        if act != exp:
            raise ValueError(f"hash_mismatch:{path.name}:{act}!={exp}")

    # 1. 讀取 Top-150 集合與流動性排名
    top150_rank: dict[str, str] = {}
    with ZipFile(V8_ARCHIVE) as v8:
        with v8.open("arena_liquid150_full_candidate_matrix.csv.gz") as raw:
            with gzip.GzipFile(fileobj=raw, mode="rb") as gz:
                for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                    top150_rank[row["sample_id"]] = (row.get("liquidity_rank20_amount") or "").strip()
    if len(top150_rank) != 453450:
        raise ValueError(f"unexpected_top150_count:{len(top150_rank)}")

    # 檢查 E0-E3 v5 sample_id 一致
    e5_sids: set[str] = set()
    with ZipFile(E0_E3_V5_ARCHIVE) as e5:
        with e5.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as raw:
            with gzip.GzipFile(fileobj=raw, mode="rb") as gz:
                for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                    e5_sids.add(row["sample_id"])
    if e5_sids != set(top150_rank):
        raise ValueError("e5_v8_sample_id_mismatch")
    del e5_sids

    # 2. 從 v12/raw/observed_population_inputs_v2.zip 讀取 TAIEX sessions 與公司行動因子
    sessions: list[str] = []
    session_idx: dict[str, int] = {}
    # actions[sym][idx] = (factor | None, bad_bool)
    actions_by_sym: dict[str, dict[int, tuple[Decimal | None, bool]]] = defaultdict(dict)

    with ZipFile(V12_ARCHIVE) as v12:
        with ZipFile(v12.open("raw/observed_population_inputs_v2.zip")) as rz:
            with rz.open("taiex_daily_raw.csv.gz") as raw:
                with gzip.GzipFile(fileobj=raw, mode="rb") as gz:
                    for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                        d = _iso_day(row.get("日期") or row.get("date") or "")
                        if d not in session_idx:
                            session_idx[d] = len(sessions)
                            sessions.append(d)
        if sessions != sorted(sessions):
            raise ValueError("v12_sessions_not_sorted")

        # 讀取 v12 已整合全來源行動因子表（比照 v10 _resolve_actions_for_sessions 精確去重與同場別異型態相乘）
        with v12.open("corporate_action_factors_all_sources.csv.gz") as raw:
            with gzip.GzipFile(fileobj=raw, mode="rb") as gz:
                grouped: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
                for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                    sym = row["symbol"].strip()
                    ed = _iso_day(row["effective_date"])
                    idx = session_idx.get(ed)
                    if idx is None:
                        idx = bisect_left(sessions, ed)
                        if idx >= len(sessions):
                            continue
                    fac = _dec(row["adjustment_factor"]) if row["factor_status"] == "available" else None
                    ru = row["rights_consideration_unknown"].strip().casefold() == "true"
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
                            sid_ev = r["source_event_id"]
                            if sid_ev and sid_ev in seen_ids:
                                continue
                            if sid_ev:
                                seen_ids.add(sid_ev)
                            if r["ru"]:
                                any_ru = True
                            venue_rows[r["venue"]].append(r)
                        venue_prods: list[Decimal] = []
                        bad = False
                        for v_recs in venue_rows.values():
                            by_type: dict[str, set[Decimal | None]] = defaultdict(set)
                            for r in v_recs:
                                by_type[r["event_type"]].add(r["fac"])
                            if any(len({v for v in vs if v is not None}) > 1 for vs in by_type.values()):
                                bad = True
                                continue
                            if any(None in vs for vs in by_type.values()):
                                bad = True
                                continue
                            v_prod = Decimal("1")
                            for et in sorted(by_type):
                                fv = next(iter(by_type[et]))
                                if fv is None or fv <= 0:
                                    bad = True
                                else:
                                    v_prod *= fv
                            if not bad:
                                venue_prods.append(v_prod)
                        if len(set(venue_prods)) > 1:
                            bad = True
                        if bad or any_ru or not venue_prods:
                            actions_by_sym[sym][idx] = (None, True)
                        else:
                            actions_by_sym[sym][idx] = (venue_prods[0], False)

    n_sessions = len(sessions)
    print(f"loaded sessions={n_sessions:,}, action symbols={len(actions_by_sym):,}", flush=True)

    # 3. 同步串流 v2_inputs daily_prices_raw 與 v12 arena_dataset.csv.gz（逐檔計算 18 核心因子，僅佔極低 RAM）
    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=OUTPUT_DIR.parent))
    try:
        zip_path = staging / OUTPUT_ZIP.name
        daily_stats: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])  # total, el20, el60, top150
        elig_status_counts: Counter[str] = Counter()
        parity_checked_20d = 0
        parity_1bp_ties = 0
        parity_1bp_tie_examples: list[dict[str, object]] = []
        broad_cnt = 0
        top150_cnt = 0

        # 預先打開臨時 gzip 檔寫入 broad 與 top150 以避免雙檔案 ZipFile 交錯佔 memory
        broad_tmp = staging / "w4_broad_universe_core_factors.csv.gz"
        top_tmp = staging / "w4_top150_core_factors.csv.gz"
        summary_tmp = staging / "w4_daily_universe_eligibility_summary.csv.gz"

        with ZipFile(V12_ARCHIVE) as v12:
            rz = ZipFile(v12.open("raw/observed_population_inputs_v2.zip"))
            raw_price_iter = csv.DictReader(
                io.TextIOWrapper(gzip.GzipFile(fileobj=rz.open("daily_prices_raw.csv.gz"), mode="rb"), encoding="utf-8-sig", newline="")
            )
            v12_iter = csv.DictReader(
                io.TextIOWrapper(gzip.GzipFile(fileobj=v12.open("arena_dataset.csv.gz"), mode="rb"), encoding="utf-8-sig", newline="")
            )

            # 輔助生成器：依 symbol 批次吐出 raw_price_iter
            def _next_price_symbol_gen():
                cur_sym: str | None = None
                cur_rows: list[dict[str, str]] = []
                for row in raw_price_iter:
                    s = row["證券代號"].strip()
                    if cur_sym is None:
                        cur_sym = s
                    elif s != cur_sym:
                        yield cur_sym, cur_rows
                        cur_sym, cur_rows = s, []
                    cur_rows.append(row)
                if cur_sym is not None:
                    yield cur_sym, cur_rows

            price_gen = _next_price_symbol_gen()
            next_price_item = next(price_gen, None)

            def _compute_sym_feature_map(sym: str, raw_rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
                # 建置與 v10 完全一致的還原視窗以精確算出 5/10/20/60d 因子
                bars_h: list[Decimal | None] = [None] * n_sessions
                bars_l: list[Decimal | None] = [None] * n_sessions
                bars_c: list[Decimal | None] = [None] * n_sessions
                bars_amt: list[Decimal | None] = [None] * n_sessions
                for r in raw_rows:
                    idx = session_idx.get(_iso_day(r["日期"]))
                    if idx is None:
                        continue
                    bars_h[idx] = _dec(r["最高價"])
                    bars_l[idx] = _dec(r["最低價"])
                    bars_c[idx] = _dec(r["收盤價"])
                    bars_amt[idx] = _dec(r["成交金額"])

                sym_actions = actions_by_sym.get(sym, {})
                bad_prefix = [0] * (n_sessions + 1)
                for idx in range(n_sessions):
                    act = sym_actions.get(idx)
                    bad_prefix[idx + 1] = bad_prefix[idx] + (1 if (act is not None and act[1]) else 0)

                # 維護長度 <= 61 之還原歷史滑動陣列（idx=0..t）
                adj_c_win: list[Decimal | None] = []
                adj_h_win: list[Decimal | None] = []
                adj_l_win: list[Decimal | None] = []
                ret_1d_win: list[int | None] = []
                range_bp_win: list[int | None] = []
                illiq_win: list[Decimal | None] = []
                prev_adj_c: Decimal | None = None

                out_by_day: dict[str, dict[str, str]] = {}
                with localcontext() as ctx:
                    ctx.prec = 50
                    for idx in range(n_sessions):
                        act = sym_actions.get(idx)
                        if act is not None and act[0] is not None and not act[1]:
                            fac = act[0]
                            _scale_list(adj_c_win, fac)
                            _scale_list(adj_h_win, fac)
                            _scale_list(adj_l_win, fac)
                            if prev_adj_c is not None:
                                prev_adj_c *= fac

                        cc = bars_c[idx]
                        ch = bars_h[idx]
                        cl = bars_l[idx]
                        amt = bars_amt[idx]

                        daily_ret_u: int | None = None
                        if (
                            cc is not None and cc > 0
                            and prev_adj_c is not None and prev_adj_c > 0
                            and not (act is not None and act[1])
                        ):
                            daily_ret_u = int((((cc / prev_adj_c) - Decimal("1")) * Decimal(RETURN_SCALE)).to_integral_value(rounding=ROUND_HALF_EVEN))

                        rng_bp: int | None = None
                        if cc is not None and cc > 0 and ch is not None and cl is not None and ch >= cl and cl > 0:
                            rng_bp = _int_bp(((ch - cl) / cc) * Decimal("10000"))

                        illiq_val: Decimal | None = None
                        if daily_ret_u is not None and amt is not None and amt > 0:
                            # |ret| * 10000 / (amt / 1e6) = |ret_u| / RETURN_SCALE * 1e10 / amt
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

                        if cc is None or idx < 60:
                            continue

                        def _win_ok(k: int) -> bool:
                            # 檢查回看 k 日報酬與波形之收盤價及無未解行動（(idx-k .. idx]）
                            if len(adj_c_win) < k + 1 or bad_prefix[idx + 1] - bad_prefix[idx - k + 1] > 0:
                                return False
                            return all(v is not None and v > 0 for v in adj_c_win[-(k + 1) :])

                        def _ret_k(k: int) -> int | None:
                            if not _win_ok(k):
                                return None
                            c0 = adj_c_win[-(k + 1)]
                            c1 = adj_c_win[-1]
                            assert c0 is not None and c1 is not None
                            return _int_bp((c1 / c0 - Decimal("1")) * Decimal("10000"))

                        r5 = _ret_k(5)
                        r10 = _ret_k(10)
                        r20 = _ret_k(20)
                        r60 = _ret_k(60)
                        rev5 = -r5 if r5 is not None else None

                        def _vol_k(k: int) -> int | None:
                            if len(ret_1d_win) < k or bad_prefix[idx + 1] - bad_prefix[idx - k + 1] > 0:
                                return None
                            seg = ret_1d_win[-k:]
                            if any(v is None for v in seg):
                                return None
                            return _rounded_pop_std_bp([v for v in seg if v is not None])

                        v10 = _vol_k(10)
                        v20 = _vol_k(20)
                        v60 = _vol_k(60)

                        vs_ma20: int | None = None
                        if len(adj_c_win) >= 20 and bad_prefix[idx + 1] - bad_prefix[idx - 19] == 0:
                            seg20 = adj_c_win[-20:]
                            if all(x is not None and x > 0 for x in seg20):
                                ma20 = sum((x for x in seg20 if x is not None), Decimal("0")) / Decimal(20)
                                assert cc > 0
                                vs_ma20 = _int_bp((cc / ma20 - Decimal("1")) * Decimal("10000"))

                        vs_ma60: int | None = None
                        rng_pos60: int | None = None
                        dd60: int | None = None
                        if len(adj_c_win) >= 60 and bad_prefix[idx + 1] - bad_prefix[idx - 59] == 0:
                            seg60c = adj_c_win[-60:]
                            seg60h = adj_h_win[-60:]
                            seg60l = adj_l_win[-60:]
                            if all(x is not None and x > 0 for x in seg60c):
                                ma60 = sum((x for x in seg60c if x is not None), Decimal("0")) / Decimal(60)
                                vs_ma60 = _int_bp((cc / ma60 - Decimal("1")) * Decimal("10000"))
                            if all(x is not None and x > 0 for x in seg60h) and all(x is not None and x > 0 for x in seg60l):
                                hi60 = max(x for x in seg60h if x is not None)
                                lo60 = min(x for x in seg60l if x is not None)
                                dd60 = _int_bp((cc / hi60 - Decimal("1")) * Decimal("10000"))
                                if hi60 > lo60:
                                    rng_pos60 = _int_bp(((cc - lo60) / (hi60 - lo60)) * Decimal("10000"))

                        rng20_mean: int | None = None
                        if len(range_bp_win) >= 20:
                            segr = range_bp_win[-20:]
                            if all(x is not None for x in segr):
                                rng20_mean = _int_bp(Decimal(sum(x for x in segr if x is not None)) / Decimal(20))

                        illiq20: int | None = None
                        if len(illiq_win) >= 20 and bad_prefix[idx + 1] - bad_prefix[idx - 19] == 0:
                            segi = illiq_win[-20:]
                            if all(x is not None for x in segi):
                                illiq20 = _int_bp(sum((x for x in segi if x is not None), Decimal("0")) / Decimal(20))

                        out_by_day[sessions[idx]] = {
                            "ret5_adj_bp": "" if r5 is None else str(r5),
                            "ret10_adj_bp": "" if r10 is None else str(r10),
                            "ret20_adj_bp": "" if r20 is None else str(r20),
                            "ret60_adj_bp": "" if r60 is None else str(r60),
                            "rev5_neg_ret5_bp": "" if rev5 is None else str(rev5),
                            "vol10_adj_bp": "" if v10 is None else str(v10),
                            "vol20_adj_bp": "" if v20 is None else str(v20),
                            "vol60_adj_bp": "" if v60 is None else str(v60),
                            "close_vs_ma20_bp": "" if vs_ma20 is None else str(vs_ma20),
                            "close_vs_ma60_bp": "" if vs_ma60 is None else str(vs_ma60),
                            "close_in_60d_range_bp": "" if rng_pos60 is None else str(rng_pos60),
                            "drawdown_from_60d_high_bp": "" if dd60 is None else str(dd60),
                            "intraday_range20_mean_bp": "" if rng20_mean is None else str(rng20_mean),
                            "amihud_illiq20_bp_per_mtwd": "" if illiq20 is None else str(illiq20),
                        }
                return out_by_day

            cur_feat_sym = ""
            cur_feat_map: dict[str, dict[str, str]] = {}

            with (
                gzip.GzipFile(broad_tmp, "wb", mtime=0) as gz_broad,
                io.TextIOWrapper(gz_broad, encoding="utf-8", newline="", write_through=True) as tb,
                gzip.GzipFile(top_tmp, "wb", mtime=0) as gz_top,
                io.TextIOWrapper(gz_top, encoding="utf-8", newline="", write_through=True) as tt,
            ):
                wb = csv.DictWriter(tb, fieldnames=FACTOR_FIELDS, lineterminator="\n")
                wt = csv.DictWriter(tt, fieldnames=FACTOR_FIELDS, lineterminator="\n")
                wb.writeheader()
                wt.writeheader()

                for row in v12_iter:
                    sym = row["symbol"].strip()
                    day = row["decision_date"].strip()
                    sid = row["sample_id"]
                    if sym != cur_feat_sym:
                        while next_price_item is not None and next_price_item[0] < sym:
                            next_price_item = next(price_gen, None)
                        if next_price_item is not None and next_price_item[0] == sym:
                            cur_feat_map = _compute_sym_feature_map(sym, next_price_item[1])
                            next_price_item = next(price_gen, None)
                        else:
                            cur_feat_map = {}
                        cur_feat_sym = sym

                    calc = cur_feat_map.get(day, {})
                    # 驗證 20d 動能／波動與 v12 一致（同缺同有、允許 <= 1 bp .5 半偶捨入邊界，超過 1 bp 或過多立即中止）
                    v12_m20 = (row.get("momentum20_adjusted_close_bp") or "").strip()
                    v12_v20 = (row.get("volatility20_adjusted_close_bp") or "").strip()
                    w4_m20 = calc.get("ret20_adj_bp", "")
                    w4_v20 = calc.get("vol20_adj_bp", "")
                    if (v12_m20 == "") != (w4_m20 == "") or (v12_v20 == "") != (w4_v20 == ""):
                        raise ValueError(f"v12_feature_presence_mismatch:{sid}:m20={v12_m20}/{w4_m20}:v20={v12_v20}/{w4_v20}")
                    if v12_m20:
                        dm = abs(int(v12_m20) - int(w4_m20))
                        dv = abs(int(v12_v20) - int(w4_v20))
                        if dm > 1 or dv > 1:
                            raise ValueError(f"v12_feature_parity_mismatch:{sid}:m20={v12_m20}/{w4_m20}:v20={v12_v20}/{w4_v20}")
                        if dm == 1 or dv == 1:
                            parity_1bp_ties += 1
                            if len(parity_1bp_tie_examples) < 20:
                                parity_1bp_tie_examples.append(
                                    {"sample_id": sid, "v12_m20": int(v12_m20), "w4_m20": int(w4_m20), "v12_v20": int(v12_v20), "w4_v20": int(w4_v20)}
                                )
                            if parity_1bp_ties > 50:
                                raise ValueError(f"v12_feature_excess_1bp_ties:{parity_1bp_ties}:{sid}")
                        parity_checked_20d += 1

                    is_top = sid in top150_rank
                    amt_avg = (row.get("turnover_amount_average20_twd") or "").strip()
                    amt_chg = (row.get("turnover_amount_change20_bp") or "").strip()
                    vol_avg = (row.get("volume_average20_shares") or "").strip()
                    vol_chg = (row.get("volume_change20_bp") or "").strip()

                    core20_vals = [
                        calc.get("ret5_adj_bp", ""), calc.get("ret10_adj_bp", ""), calc.get("ret20_adj_bp", ""),
                        calc.get("vol10_adj_bp", ""), calc.get("vol20_adj_bp", ""), calc.get("close_vs_ma20_bp", ""),
                        calc.get("intraday_range20_mean_bp", ""), amt_avg, amt_chg, vol_avg, vol_chg,
                    ]
                    el20 = all(v != "" for v in core20_vals)
                    core60_vals = [
                        *core20_vals,
                        calc.get("ret60_adj_bp", ""), calc.get("vol60_adj_bp", ""),
                        calc.get("close_vs_ma60_bp", ""), calc.get("drawdown_from_60d_high_bp", ""),
                    ]
                    el60 = el20 and all(v != "" for v in core60_vals)

                    if el60 and is_top:
                        elig_status = "eligible_broad60_and_top150"
                    elif el60:
                        elig_status = "eligible_broad60_non_top150"
                    elif el20 and is_top:
                        elig_status = "eligible_broad20_and_top150_missing60d"
                    elif el20:
                        elig_status = "eligible_broad20_non_top150_missing60d"
                    else:
                        elig_status = "blocked_missing_lookback_or_action_gap"

                    elig_status_counts[elig_status] += 1
                    ds = daily_stats[day]
                    ds[0] += 1
                    ds[1] += int(el20)
                    ds[2] += int(el60)
                    ds[3] += int(is_top)

                    out_row = {
                        "sample_id": sid,
                        "symbol": sym,
                        "decision_date": day,
                        "decision_at": row["decision_at"].strip(),
                        "in_v12_observed_universe": "1",
                        "in_v8_top150": "1" if is_top else "0",
                        "v8_liquidity_rank20_amount": top150_rank.get(sid, ""),
                        "w4_core_20d_eligible": "1" if el20 else "0",
                        "w4_core_60d_eligible": "1" if el60 else "0",
                        "w4_universe_eligibility_status": elig_status,
                        "v12_price_feature_status": row["price_feature_status"].strip(),
                        "v12_volume_feature_status": row["volume_feature_status"].strip(),
                        "ret5_adj_bp": calc.get("ret5_adj_bp", ""),
                        "ret10_adj_bp": calc.get("ret10_adj_bp", ""),
                        "ret20_adj_bp": calc.get("ret20_adj_bp", ""),
                        "ret60_adj_bp": calc.get("ret60_adj_bp", ""),
                        "rev5_neg_ret5_bp": calc.get("rev5_neg_ret5_bp", ""),
                        "vol10_adj_bp": calc.get("vol10_adj_bp", ""),
                        "vol20_adj_bp": calc.get("vol20_adj_bp", ""),
                        "vol60_adj_bp": calc.get("vol60_adj_bp", ""),
                        "close_vs_ma20_bp": calc.get("close_vs_ma20_bp", ""),
                        "close_vs_ma60_bp": calc.get("close_vs_ma60_bp", ""),
                        "close_in_60d_range_bp": calc.get("close_in_60d_range_bp", ""),
                        "drawdown_from_60d_high_bp": calc.get("drawdown_from_60d_high_bp", ""),
                        "intraday_range20_mean_bp": calc.get("intraday_range20_mean_bp", ""),
                        "amihud_illiq20_bp_per_mtwd": calc.get("amihud_illiq20_bp_per_mtwd", ""),
                        "turnover_amount_average20_twd": amt_avg,
                        "turnover_amount_change20_bp": amt_chg,
                        "volume_average20_shares": vol_avg,
                        "volume_change20_bp": vol_chg,
                    }
                    wb.writerow(out_row)
                    broad_cnt += 1
                    if is_top:
                        wt.writerow(out_row)
                        top150_cnt += 1
            rz.close()

        # 寫入每日覆蓋摘要
        with gzip.GzipFile(summary_tmp, "wb", mtime=0) as gzs:
            with io.TextIOWrapper(gzs, encoding="utf-8", newline="", write_through=True) as ts:
                ws = csv.DictWriter(ts, fieldnames=DAILY_SUMMARY_FIELDS, lineterminator="\n")
                ws.writeheader()
                for d in sorted(daily_stats):
                    tot, e20, e60, t150 = daily_stats[d]
                    ws.writerow({
                        "decision_date": d,
                        "decision_at": f"{d}T15:00:00+08:00",
                        "v12_observed_rows": str(tot),
                        "w4_core_20d_eligible_count": str(e20),
                        "w4_core_60d_eligible_count": str(e60),
                        "in_v8_top150_count": str(t150),
                        "historical_pit_universe_complete": "false",
                        "w4_stage1_oof_scores_ready": "false",
                    })

        if broad_cnt != 5293734 or top150_cnt != 453450:
            raise ValueError(f"row_count_mismatch:broad={broad_cnt}:top150={top150_cnt}")

        broad_sha = _sha256_file(broad_tmp)
        top_sha = _sha256_file(top_tmp)
        sum_sha = _sha256_file(summary_tmp)

        manifest = {
            "schema_version": "baldr.arena.w4_universe_core_factors.v1",
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": "research_candidate_features_and_universe_only_oof_pending",
            "historical_pit_universe_complete": False,
            "w4_stage1_oof_scores_ready": False,
            "counts": {
                "broad_universe_rows": broad_cnt,
                "top150_rows": top150_cnt,
                "decision_dates": len(daily_stats),
                "v12_20d_parity_checked_rows": parity_checked_20d,
                "v12_20d_parity_1bp_tie_count": parity_1bp_ties,
                "v12_20d_parity_1bp_tie_examples": parity_1bp_tie_examples,
                "eligibility_status_counts": dict(elig_status_counts),
            },
            "inputs": {k.name: v for k, v in EXPECTED_SHAS.items()},
            "artifacts": {
                "w4_broad_universe_core_factors.csv.gz": {"sha256": broad_sha, "rows": broad_cnt, "columns": list(FACTOR_FIELDS)},
                "w4_top150_core_factors.csv.gz": {"sha256": top_sha, "rows": top150_cnt, "columns": list(FACTOR_FIELDS)},
                "w4_daily_universe_eligibility_summary.csv.gz": {"sha256": sum_sha, "rows": len(daily_stats), "columns": list(DAILY_SUMMARY_FIELDS)},
            },
        }
        manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        quality_md = "\n".join([
            "# W4 寬候選池與約 18 核心穩健因子包 v1 品質報告",
            "",
            f"- 寬候選池 (`v12` 曾觀測 2,215 標的)：`{broad_cnt:,}` 列、`{len(daily_stats):,}` 個決策日；Top-150 子集 `{top150_cnt:,}` 列。",
            f"- 20 日核心動能／波動與 `v12` 逐列一致核對通過：`{parity_checked_20d:,}` 列（0 筆缺值不一致或 >1 bp 偏差；`.5 bp` 半偶捨入邊界 1 bp 差異共 `{parity_1bp_ties:,}` 筆）。",
            f"- 資格分佈：`{dict(elig_status_counts)}`。",
            "- `historical_pit_universe_complete=false`：此池反映本機曾觀測股票母體與因果價量完整度，不等於完整歷史上櫃上市主檔 PIT 名單。",
            "- `w4_stage1_oof_scores_ready=false`：第一階段粗篩 OOF 分數與門檻級聯必須待 Colab 實驗後產出。",
        ]) + "\n"
        readme_md = "\n".join([
            "# Arena W4 Candidate Universe & Core Factors v1",
            "",
            "- 快速對照 / Top-150 實驗請讀 `w4_top150_core_factors.csv.gz`（453,450 列）。",
            "- 寬候選池第一階段粗篩請讀 `w4_broad_universe_core_factors.csv.gz`（5,293,734 列）。",
            "- 均透過 `sample_id` 或 `(symbol, decision_date)` 對接，無未來函數（嚴格 <= T）。",
        ]) + "\n"

        manifest_p = staging / "manifest.json"
        quality_p = staging / "quality_report.md"
        readme_p = staging / "README.md"
        manifest_p.write_bytes(manifest_bytes)
        quality_p.write_text(quality_md, encoding="utf-8", newline="\n")
        readme_p.write_text(readme_md, encoding="utf-8", newline="\n")

        with ZipFile(zip_path, "x", compression=ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
            for p, arc in (
                (broad_tmp, broad_tmp.name),
                (top_tmp, top_tmp.name),
                (summary_tmp, summary_tmp.name),
                (manifest_p, "manifest.json"),
                (quality_p, "quality_report.md"),
                (readme_p, "README.md"),
            ):
                zf.write(p, arcname=arc)
        # 移除 staging 中間大 gzip 檔，僅留 zip 與 manifest/docs/receipt
        for tmp_f in (broad_tmp, top_tmp, summary_tmp):
            tmp_f.unlink()

        with ZipFile(zip_path) as check_zf:
            bad = check_zf.testzip()
            if bad is not None:
                raise RuntimeError(f"zip_crc_error:{bad}")
        zip_sha = _sha256_file(zip_path)
        (staging / f"{OUTPUT_ZIP.name}.sha256").write_text(f"{zip_sha}  {OUTPUT_ZIP.name}\n", encoding="ascii", newline="\n")
        receipt = {
            "status": "built_w4_universe_core_factors_v1",
            "output_zip": str(OUTPUT_ZIP.relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": zip_sha,
            "output_zip_bytes": zip_path.stat().st_size,
            "broad_universe_rows": broad_cnt,
            "top150_rows": top150_cnt,
            "v12_20d_parity_checked_rows": parity_checked_20d,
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
