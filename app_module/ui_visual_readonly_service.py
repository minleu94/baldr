"""UI 視覺化元件共用唯讀查詢服務。

集中管理四組唯讀 SQLite 查詢，避免 UI 層直接連線資料庫或硬編碼資料根路徑：
1. Regime 與市場廣度歷史（decision_desk_snapshots）
2. 自選／持倉產業分布與最新漲跌幅（company_master / daily_prices）
3. 覆盤績效統計（evidence_outcomes / evidence_events，依 window_days 與 return_basis 分組）
4. 多期產業強弱輪動（industry_indices）

所有資料庫讀取一律經由 ``connect_read_only_sqlite``（``mode=ro`` + ``PRAGMA query_only=ON``），
所有日期排序先正規化為標準 ``YYYY-MM-DD``，價格與報酬率運算一律使用 ``Decimal``。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import sqlite3
from statistics import median
from typing import Callable, Sequence

from app_module.sqlite_read_only import (
    ReadOperationCancelled,
    connect_read_only_sqlite,
    cooperative_read_cancellation,
)
from data_module.config import TWStockConfig

SUPPORTED_OUTCOME_WINDOWS: tuple[int, ...] = (5, 10, 20, 60)
DEFAULT_OUTCOME_WINDOW_PRIORITY: tuple[int, ...] = (20, 10, 5, 60)
DEFAULT_RETURN_BASIS = "close_to_close_event_date"


def resolve_twstock_db_path(
    db_path: Path | str | None = None,
    *,
    config: TWStockConfig | None = None,
) -> Path:
    """依序從顯式路徑、設定物件、環境變數與 TWStockConfig 解析唯讀 SQLite 路徑。"""
    if db_path is not None:
        return Path(db_path)
    if config is not None:
        return Path(config.data_root) / "sqlite" / "twstock.db"
    explicit = os.environ.get("BALDR_TWSTOCK_DB_PATH", "").strip()
    if explicit:
        return Path(explicit)
    cfg = TWStockConfig()
    return Path(cfg.data_root) / "sqlite" / "twstock.db"


def normalize_trade_date_iso(raw: object) -> str | None:
    """將 YYYYMMDD（數字或字串）、YYYY-MM-DD、YYYY/MM/DD 正規化為 ISO YYYY-MM-DD。"""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, date):
        return raw.isoformat()
    text = str(raw).strip()
    if not text:
        return None
    # 去除時間部分（例如 '2026-12-03 00:00:00'）
    if " " in text:
        text = text.split(" ", 1)[0].strip()
    if "T" in text:
        text = text.split("T", 1)[0].strip()
    # 處理浮點字串如 '20261203.0'
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    if len(text) == 8 and text.isdigit():
        yyyy, mm, dd = int(text[:4]), int(text[4:6]), int(text[6:8])
        try:
            return date(yyyy, mm, dd).isoformat()
        except ValueError:
            return None
    normalized = text.replace("/", "-")
    parts = normalized.split("-")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        try:
            return date(int(parts[0]), int(parts[1]), int(parts[2])).isoformat()
        except ValueError:
            return None
    return None


def parse_decimal_value(raw: object) -> Decimal | None:
    """安全轉換為有限 Decimal；無效值或布林值回傳 None。"""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, Decimal):
        return raw if raw.is_finite() else None
    text = str(raw).strip().replace(",", "").replace("%", "")
    if not text or text in {"--", "-", "N/A", "nan", "NaN", "None"}:
        return None
    try:
        val = Decimal(text)
    except (InvalidOperation, ValueError, TypeError):
        return None
    return val if val.is_finite() else None


# ---------------------------------------------------------------------------
# 1. Regime 與市場廣度歷史
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RegimeBreadthPoint:
    """單日 Regime 與市場廣度快照點。"""

    decision_date: str
    regime_label: str
    regime_category: str  # bull | breakout | neutral | bear | unknown
    breadth_pct: Decimal | None


@dataclass(frozen=True)
class RegimeBreadthReadResult:
    points: tuple[RegimeBreadthPoint, ...]
    status: str = "ok"  # ok | missing_db | missing_table | error
    error_message: str | None = None


def classify_regime_label(label: str) -> str:
    txt = label.strip()
    if not txt or txt == "未知":
        return "unknown"
    if any(k in txt for k in ("趨勢追蹤", "偏多", "多頭", "牛", "強勢", "上行")):
        return "bull"
    if any(k in txt for k in ("突破準備", "突破", "轉強")):
        return "breakout"
    if any(k in txt for k in ("偏空", "空頭", "熊", "弱勢", "下行", "防守")):
        return "bear"
    if any(k in txt for k in ("震盪", "均值", "盤整", "中性")):
        return "neutral"
    return "neutral"


def read_regime_breadth_history(
    db_path: Path | str | None = None,
    *,
    config: TWStockConfig | None = None,
    limit: int = 75,
    cancelled: Callable[[], bool] | None = None,
) -> RegimeBreadthReadResult:
    """唯讀讀取 decision_desk_snapshots 最近 limit 筆 Regime 與廣度歷史。"""
    target = resolve_twstock_db_path(db_path, config=config)
    if not target.is_file():
        return RegimeBreadthReadResult((), status="missing_db", error_message=f"找不到資料庫：{target}")

    try:
        with cooperative_read_cancellation(cancelled):
            conn = connect_read_only_sqlite(target)
            conn.row_factory = sqlite3.Row
            try:
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_desk_snapshots'"
                ).fetchone()
                if not has_tbl:
                    return RegimeBreadthReadResult((), status="missing_table")
                rows = conn.execute(
                    "SELECT decision_date, market_regime_json, market_breadth_json "
                    "FROM decision_desk_snapshots"
                ).fetchall()
            finally:
                conn.close()
    except ReadOperationCancelled:
        return RegimeBreadthReadResult((), status="cancelled")
    except Exception as exc:
        return RegimeBreadthReadResult((), status="error", error_message=str(exc))

    by_date: dict[str, RegimeBreadthPoint] = {}
    for r in rows:
        d_iso = normalize_trade_date_iso(r["decision_date"])
        if not d_iso:
            continue
        reg_label = "未知"
        try:
            reg_obj = json.loads(r["market_regime_json"] or "{}")
            if isinstance(reg_obj, dict) and reg_obj.get("regime_label"):
                reg_label = str(reg_obj["regime_label"])
        except Exception:
            pass

        breadth_pct: Decimal | None = None
        try:
            br_obj = json.loads(r["market_breadth_json"] or "{}")
            if isinstance(br_obj, dict):
                q_str = str(br_obj.get("quality") or "").strip().lower()
                bp = parse_decimal_value(br_obj.get("breadth_ratio_bp"))
                if q_str == "degraded" or (bp is not None and bp >= Decimal("9900")):
                    breadth_pct = None
                elif bp is not None:
                    breadth_pct = (bp / Decimal("100")).quantize(Decimal("0.1"))
                else:
                    adv = parse_decimal_value(br_obj.get("advancing"))
                    dec = parse_decimal_value(br_obj.get("declining"))
                    if adv is not None and dec is not None and (adv + dec) > Decimal("0"):
                        breadth_pct = (adv * Decimal("100") / (adv + dec)).quantize(Decimal("0.1"))
        except Exception:
            pass

        by_date[d_iso] = RegimeBreadthPoint(
            decision_date=d_iso,
            regime_label=reg_label,
            regime_category=classify_regime_label(reg_label),
            breadth_pct=breadth_pct,
        )

    sorted_dates = sorted(by_date)[-max(1, int(limit)) :]
    return RegimeBreadthReadResult(tuple(by_date[d] for d in sorted_dates), status="ok")


# ---------------------------------------------------------------------------
# 2. 自選／持倉產業分布與最新漲跌幅（Decimal 量化運算）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WatchlistVisualReadResult:
    industries: dict[str, str]
    changes_pct: dict[str, Decimal]
    latest_trade_date: str | None = None
    status: str = "ok"  # ok | missing_db | error
    error_message: str | None = None


def read_watchlist_visual_snapshot(
    stock_codes: Sequence[str],
    db_path: Path | str | None = None,
    *,
    config: TWStockConfig | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> WatchlistVisualReadResult:
    """唯讀查詢 company_master 產業別與 daily_prices 最新日漲跌幅（Decimal）。

    正確處理 YYYYMMDD 與 YYYY-MM-DD 混用排序、缺值與零價（收盤價 <= 0 不回填 0%）。
    """
    codes = [str(c).strip() for c in stock_codes if str(c).strip()]
    if not codes:
        return WatchlistVisualReadResult({}, {}, status="ok")
    target = resolve_twstock_db_path(db_path, config=config)
    if not target.is_file():
        return WatchlistVisualReadResult({}, {}, status="missing_db", error_message=f"找不到資料庫：{target}")

    industries: dict[str, str] = {}
    changes: dict[str, Decimal] = {}
    latest_overall: str | None = None

    try:
        with cooperative_read_cancellation(cancelled):
            conn = connect_read_only_sqlite(target)
            conn.row_factory = sqlite3.Row
            try:
                chunks = [codes[i : i + 500] for i in range(0, len(codes), 500)]
                has_cm = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='company_master'"
                ).fetchone()
                if has_cm:
                    cm_cols = [r[1] for r in conn.execute("PRAGMA table_info(company_master)").fetchall()]
                    sc = "stock_code" if "stock_code" in cm_cols else ("證券代號" if "證券代號" in cm_cols else None)
                    ic = next((c for c in ("industry", "產業別", "sector", "industry_name") if c in cm_cols), None)
                    if sc and ic:
                        for chunk in chunks:
                            ph = ",".join("?" for _ in chunk)
                            for r in conn.execute(
                                f'SELECT "{sc}" AS c, "{ic}" AS ind FROM company_master WHERE "{sc}" IN ({ph})',
                                tuple(chunk),
                            ).fetchall():
                                ind_val = str(r["ind"] or "").strip()
                                if ind_val:
                                    industries[str(r["c"]).strip()] = ind_val

                has_dp = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_prices'"
                ).fetchone()
                if has_dp:
                    dp_cols = [r[1] for r in conn.execute("PRAGMA table_info(daily_prices)").fetchall()]
                    sc = next((c for c in ("證券代號", "stock_code", "Code") if c in dp_cols), None)
                    dc = next((c for c in ("日期", "date", "trade_date") if c in dp_cols), None)
                    cc = next((c for c in ("收盤價", "close", "Close") if c in dp_cols), None)
                    chg_c = next((c for c in ("漲跌幅(%)", "漲跌幅", "change_pct") if c in dp_cols), None)
                    if sc and dc and (cc or chg_c):
                        # 分開取常見日期儲存格式的近期鍵，避免以 SQLite 型別順序比較交易日。
                        recent_raw_dates: list[object] = []
                        for cond in (
                            f'typeof("{dc}") IN (\'integer\', \'real\')',
                            f'"{dc}" GLOB \'[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*\'',
                            f'"{dc}" GLOB \'[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*\'',
                            f'"{dc}" GLOB \'[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]*\'',
                        ):
                            for drow in conn.execute(
                                f'SELECT DISTINCT "{dc}" AS d FROM daily_prices WHERE {cond} '
                                f'ORDER BY "{dc}" DESC LIMIT 5'
                            ).fetchall():
                                if drow["d"] is not None:
                                    recent_raw_dates.append(drow["d"])
                        if not recent_raw_dates:
                            for drow in conn.execute(
                                f'SELECT DISTINCT "{dc}" AS d FROM daily_prices ORDER BY "{dc}" DESC LIMIT 6'
                            ).fetchall():
                                if drow["d"] is not None:
                                    recent_raw_dates.append(drow["d"])

                        # 依標準 ISO 日期排序，保留最新兩個市場交易日的原始鍵。
                        iso_to_raws: dict[str, list[object]] = {}
                        for raw_d in recent_raw_dates:
                            iso = normalize_trade_date_iso(raw_d)
                            if iso is not None:
                                iso_to_raws.setdefault(iso, []).append(raw_d)
                        top_isos = sorted(iso_to_raws)[-2:]
                        latest_overall = top_isos[-1] if top_isos else None
                        pick_raw_dates = [raw for iso in top_isos for raw in iso_to_raws[iso]]

                        select_cols = [f'"{sc}" AS c', f'"{dc}" AS d']
                        if cc:
                            select_cols.append(f'"{cc}" AS cl')
                        if chg_c:
                            select_cols.append(f'"{chg_c}" AS chg')
                        per_stock: dict[str, dict[str, tuple[Decimal | None, Decimal | None]]] = {}
                        if pick_raw_dates:
                            d_ph = ",".join("?" for _ in pick_raw_dates)
                            for chunk in chunks:
                                ph = ",".join("?" for _ in chunk)
                                sql = (
                                    f'SELECT {", ".join(select_cols)} FROM daily_prices '
                                    f'WHERE "{dc}" IN ({d_ph}) AND "{sc}" IN ({ph})'
                                )
                                for r in conn.execute(sql, (*pick_raw_dates, *chunk)).fetchall():
                                    code = str(r["c"] or "").strip()
                                    d_iso = normalize_trade_date_iso(r["d"])
                                    if not code or not d_iso:
                                        continue
                                    cl_val = parse_decimal_value(r["cl"]) if cc else None
                                    chg_val = parse_decimal_value(r["chg"]) if chg_c else None
                                    existing = per_stock.setdefault(code, {}).get(d_iso)
                                    if existing is not None:
                                        cl_val = existing[0] if existing[0] is not None else cl_val
                                        chg_val = existing[1] if existing[1] is not None else chg_val
                                    per_stock[code][d_iso] = (cl_val, chg_val)

                        for code, date_map in per_stock.items():
                            if latest_overall is None or latest_overall not in date_map:
                                continue
                            last_close, last_chg = date_map[latest_overall]
                            if last_chg is not None:
                                changes[code] = last_chg.quantize(Decimal("0.01"))
                                continue
                            if last_close is None or last_close <= Decimal("0"):
                                continue
                            # 只用上一個市場交易日，避免跨缺件日期冒充單日漲跌。
                            prev_close, _ = date_map.get(top_isos[0], (None, None)) if len(top_isos) == 2 else (None, None)
                            if prev_close is not None and prev_close > Decimal("0"):
                                pct = ((last_close - prev_close) / prev_close) * Decimal("100")
                                changes[code] = pct.quantize(Decimal("0.01"))
            finally:
                conn.close()
    except ReadOperationCancelled:
        return WatchlistVisualReadResult({}, {}, status="cancelled")
    except Exception as exc:
        return WatchlistVisualReadResult({}, {}, status="error", error_message=str(exc))

    return WatchlistVisualReadResult(
        industries=industries,
        changes_pct=changes,
        latest_trade_date=latest_overall,
        status="ok",
    )


# ---------------------------------------------------------------------------
# 3. 覆盤績效統計（依 window_days / return_basis / data_quality 分組）
# ---------------------------------------------------------------------------

_OUTCOME_SOURCE_LABELS = {
    "recommendation_result": "推薦分析",
    "watchlist_event": "觀察清單",
    "portfolio_entry": "持倉追蹤",
    "stock_research": "個股研究",
}

_RETURN_BASIS_LABELS = {
    "close_to_close_event_date": "事件日收盤→到期收盤",
    "next_open_to_close": "次日開盤→到期收盤",
    "next_close_to_close": "次日收盤→到期收盤",
}


def format_return_basis_label(return_basis: str | None) -> str:
    if not return_basis:
        return "未標示口徑"
    return _RETURN_BASIS_LABELS.get(return_basis, return_basis)


@dataclass(frozen=True)
class OutcomesSourceSummary:
    source_type: str
    total_count: int
    matured_count: int
    win_rate_pct: Decimal | None


@dataclass(frozen=True)
class OutcomesStatsSummary:
    matured_count: int
    pending_count: int
    win_rate_pct: Decimal | None
    avg_return_pct: Decimal | None
    median_return_pct: Decimal | None
    # 平均盈虧比（Payoff Ratio = 平均獲利 / |平均虧損|）；欄位名保留相容性
    profit_factor_ratio: Decimal | None
    returns_pct: tuple[Decimal, ...]
    sources: tuple[OutcomesSourceSummary, ...]
    # 新增分組與品質／基準可用性欄位（均具預設值維持向後相容）
    selected_window_days: int | None = None
    selected_return_basis: str | None = None
    available_windows: tuple[int, ...] = ()
    available_bases: tuple[str, ...] = ()
    total_profit_factor: Decimal | None = None  # 總獲利因子 = sum(獲利) / |sum(虧損)|
    observed_count: int = 0
    degraded_count: int = 0
    benchmark_available_count: int = 0
    benchmark_missing_count: int = 0
    avg_benchmark_excess_pct: Decimal | None = None
    industry_excess_available_count: int = 0
    industry_excess_missing_count: int = 0
    avg_industry_excess_pct: Decimal | None = None
    status: str = "ok"  # ok | missing_db | missing_table | error
    error_message: str | None = None


def read_outcomes_stats(
    db_path: Path | str | None = None,
    *,
    config: TWStockConfig | None = None,
    window_days: int | None = None,
    return_basis: str | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> OutcomesStatsSummary:
    """唯讀彙總 evidence_outcomes，嚴格依 window_days 與 return_basis 分組不混算。

    - 同事件跨天期（如 H5 / H10 / H20 / H60）與同天期不同口徑（return_basis）絕不混算。
    - 基準缺失時，原始報酬（forward_return_bp）仍獨立統計；超額報酬僅以具基準列計算，
      不以 0 補缺並回報 benchmark_missing_count / industry_excess_missing_count。
    """
    target = resolve_twstock_db_path(db_path, config=config)
    if not target.is_file():
        return OutcomesStatsSummary(
            0, 0, None, None, None, None, (), (),
            status="missing_db", error_message=f"找不到資料庫：{target}",
        )

    try:
        with cooperative_read_cancellation(cancelled):
            conn = connect_read_only_sqlite(target)
            conn.row_factory = sqlite3.Row
            try:
                has_out = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_outcomes'"
                ).fetchone()
                if not has_out:
                    return OutcomesStatsSummary(
                        0, 0, None, None, None, None, (), (),
                        status="missing_table",
                    )
                out_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(evidence_outcomes)").fetchall()}
                has_ev = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_events'"
                ).fetchone()

                if not {"window_days", "return_basis"}.issubset(out_cols):
                    return OutcomesStatsSummary(
                        0, 0, None, None, None, None, (), (),
                        status="error", error_message="覆盤資料缺少天期或報酬口徑欄位。",
                    )
                sel_window = "o.window_days"
                sel_basis = "NULLIF(TRIM(o.return_basis), '') AS return_basis"
                sel_quality = "COALESCE(o.data_quality, 'unknown') AS data_quality" if "data_quality" in out_cols else "'unknown' AS data_quality"
                sel_bench_ex = "o.benchmark_excess_bp" if "benchmark_excess_bp" in out_cols else "NULL AS benchmark_excess_bp"
                sel_ind_ex = "o.industry_excess_bp" if "industry_excess_bp" in out_cols else "NULL AS industry_excess_bp"

                if has_ev:
                    rows = conn.execute(
                        f"SELECT o.outcome_status, o.forward_return_bp, {sel_window}, {sel_basis}, "
                        f"{sel_quality}, {sel_bench_ex}, {sel_ind_ex}, "
                        "COALESCE(e.source_type, 'other') AS src "
                        "FROM evidence_outcomes o "
                        "LEFT JOIN evidence_events e ON o.event_id = e.event_id"
                    ).fetchall()
                else:
                    rows = conn.execute(
                        f"SELECT o.outcome_status, o.forward_return_bp, {sel_window}, {sel_basis}, "
                        f"{sel_quality}, {sel_bench_ex}, {sel_ind_ex}, "
                        "'other' AS src "
                        "FROM evidence_outcomes o"
                    ).fetchall()
            finally:
                conn.close()
    except ReadOperationCancelled:
        return OutcomesStatsSummary(0, 0, None, None, None, None, (), (), status="cancelled")
    except Exception as exc:
        return OutcomesStatsSummary(
            0, 0, None, None, None, None, (), (),
            status="error", error_message=str(exc),
        )

    if not rows:
        return OutcomesStatsSummary(0, 0, None, None, None, None, (), (), status="ok")

    # 盤點所有存在的天期（優先保留標準 H5/H10/H20/H60 順序）
    rows_by_window: dict[int, list[sqlite3.Row]] = {}
    for r in rows:
        w = r["window_days"]
        if w is None or r["return_basis"] is None:
            continue
        try:
            rows_by_window.setdefault(int(w), []).append(r)
        except (TypeError, ValueError):
            pass
    available_windows = tuple(sorted(rows_by_window))

    if window_days is not None:
        selected_window = int(window_days)
    else:
        selected_window = next(
            (w for w in DEFAULT_OUTCOME_WINDOW_PRIORITY if w in rows_by_window),
            available_windows[0] if available_windows else 20,
        )

    window_rows = rows_by_window.get(selected_window, [])

    # 盤點此天期內存在的 return_basis 口徑
    basis_counts: dict[str, int] = {}
    for r in window_rows:
        b = str(r["return_basis"])
        basis_counts[b] = basis_counts.get(b, 0) + 1
    available_bases = tuple(
        sorted(basis_counts.keys(), key=lambda b: (0 if b == DEFAULT_RETURN_BASIS else 1, -basis_counts[b], b))
    )

    if return_basis is not None:
        selected_basis = str(return_basis).strip() or DEFAULT_RETURN_BASIS
    else:
        selected_basis = available_bases[0] if available_bases else DEFAULT_RETURN_BASIS

    filtered_rows = [
        r for r in window_rows
        if r["return_basis"] == selected_basis
    ]

    matured_vals: list[Decimal] = []
    pending_count = 0
    observed_count = 0
    degraded_count = 0
    bench_excess_vals: list[Decimal] = []
    ind_excess_vals: list[Decimal] = []
    by_src_total: dict[str, int] = {}
    by_src_vals: dict[str, list[Decimal]] = {}

    for r in filtered_rows:
        src = str(r["src"] or "other")
        by_src_total[src] = by_src_total.get(src, 0) + 1
        vals_list = by_src_vals.setdefault(src, [])
        status = str(r["outcome_status"] or "").strip().lower()
        bp = parse_decimal_value(r["forward_return_bp"])
        if status == "ready" and bp is not None:
            pct = (bp / Decimal("100")).quantize(Decimal("0.01"))
            matured_vals.append(pct)
            vals_list.append(pct)

            q = str(r["data_quality"] or "").strip().lower()
            if q == "observed":
                observed_count += 1
            elif q == "degraded":
                degraded_count += 1

            b_ex = parse_decimal_value(r["benchmark_excess_bp"])
            if b_ex is not None:
                bench_excess_vals.append((b_ex / Decimal("100")).quantize(Decimal("0.01")))

            i_ex = parse_decimal_value(r["industry_excess_bp"])
            if i_ex is not None:
                ind_excess_vals.append((i_ex / Decimal("100")).quantize(Decimal("0.01")))
        else:
            pending_count += 1

    matured_count = len(matured_vals)
    if matured_count == 0:
        return OutcomesStatsSummary(
            0, pending_count, None, None, None, None, (), (),
            selected_window_days=selected_window,
            selected_return_basis=selected_basis,
            available_windows=available_windows,
            available_bases=available_bases,
            status="ok",
        )

    wins = [v for v in matured_vals if v > Decimal("0")]
    losses = [v for v in matured_vals if v < Decimal("0")]
    win_rate = (Decimal(len(wins)) * Decimal("100") / Decimal(matured_count)).quantize(Decimal("0.1"))
    avg_ret = (sum(matured_vals, Decimal("0")) / Decimal(matured_count)).quantize(Decimal("0.01"))
    med_ret = Decimal(str(median(matured_vals))).quantize(Decimal("0.01"))

    payoff_ratio: Decimal | None = None
    total_pf: Decimal | None = None
    if wins and losses:
        sum_win = sum(wins, Decimal("0"))
        sum_loss_abs = abs(sum(losses, Decimal("0")))
        avg_win = sum_win / Decimal(len(wins))
        avg_loss_abs = sum_loss_abs / Decimal(len(losses))
        if avg_loss_abs > Decimal("0"):
            payoff_ratio = (avg_win / avg_loss_abs).quantize(Decimal("0.01"))
        if sum_loss_abs > Decimal("0"):
            total_pf = (sum_win / sum_loss_abs).quantize(Decimal("0.01"))

    avg_bench_ex = (
        (sum(bench_excess_vals, Decimal("0")) / Decimal(len(bench_excess_vals))).quantize(Decimal("0.01"))
        if bench_excess_vals
        else None
    )
    avg_ind_ex = (
        (sum(ind_excess_vals, Decimal("0")) / Decimal(len(ind_excess_vals))).quantize(Decimal("0.01"))
        if ind_excess_vals
        else None
    )

    src_summaries: list[OutcomesSourceSummary] = []
    for src, total_cnt in by_src_total.items():
        vals_list = by_src_vals.get(src, [])
        mc = len(vals_list)
        wr = (
            (Decimal(sum(1 for v in vals_list if v > Decimal("0"))) * Decimal("100") / Decimal(mc)).quantize(Decimal("0.1"))
            if mc > 0
            else None
        )
        src_summaries.append(
            OutcomesSourceSummary(
                source_type=_OUTCOME_SOURCE_LABELS.get(src, src),
                total_count=total_cnt,
                matured_count=mc,
                win_rate_pct=wr,
            )
        )

    return OutcomesStatsSummary(
        matured_count=matured_count,
        pending_count=pending_count,
        win_rate_pct=win_rate,
        avg_return_pct=avg_ret,
        median_return_pct=med_ret,
        profit_factor_ratio=payoff_ratio,
        returns_pct=tuple(matured_vals),
        sources=tuple(src_summaries),
        selected_window_days=selected_window,
        selected_return_basis=selected_basis,
        available_windows=available_windows,
        available_bases=available_bases,
        total_profit_factor=total_pf,
        observed_count=observed_count,
        degraded_count=degraded_count,
        benchmark_available_count=len(bench_excess_vals),
        benchmark_missing_count=matured_count - len(bench_excess_vals),
        avg_benchmark_excess_pct=avg_bench_ex,
        industry_excess_available_count=len(ind_excess_vals),
        industry_excess_missing_count=matured_count - len(ind_excess_vals),
        avg_industry_excess_pct=avg_ind_ex,
        status="ok",
    )


# ---------------------------------------------------------------------------
# 4. 多期產業強弱輪動（industry_indices）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IndustryRotationItem:
    industry: str
    return_pct: Decimal
    rank: int
    rank_delta: int | None  # +N = 上升 N 名, -N = 下降 N 名, None = 無前期對照


@dataclass(frozen=True)
class IndustryRotationReadResult:
    items: tuple[IndustryRotationItem, ...]
    start_date: str
    end_date: str
    status: str = "ok"  # ok | missing_db | missing_table | error | cancelled
    error_message: str | None = None


_EXCLUDED_INDUSTRY_MARKERS = (
    "報酬指數",
    "兩倍",
    "反向",
    "槓桿",
    "加權",
    "寶島",
    "臺灣50",
    "中型100",
    "高股息",
    "公司治理",
)


def read_industry_rotation_windows(
    db_path: Path | str | None = None,
    window_key: str = "1M",
    *,
    config: TWStockConfig | None = None,
    as_of_date: str | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> IndustryRotationReadResult:
    """唯讀讀取 industry_indices 計算區間漲跌幅與前期排名變化。"""
    target = resolve_twstock_db_path(db_path, config=config)
    if not target.is_file():
        return IndustryRotationReadResult(
            (), "", "", status="missing_db", error_message=f"找不到資料庫：{target}"
        )

    bars_map = {"1W": 5, "1M": 21, "3M": 63, "1Y": 250}
    span_bars = bars_map.get(window_key, 21)
    cutoff_iso = normalize_trade_date_iso(as_of_date) if as_of_date else None

    try:
        with cooperative_read_cancellation(cancelled):
            conn = connect_read_only_sqlite(target)
            conn.row_factory = sqlite3.Row
            try:
                cols = {str(r["name"]) for r in conn.execute('PRAGMA table_info("industry_indices")').fetchall()}
                if not cols:
                    return IndustryRotationReadResult((), "", "", status="missing_table")
                d_col = next((c for c in ("日期", "Date", "data_date") if c in cols), None)
                n_col = next((c for c in ("指數名稱", "產業別", "industry_name", "name") if c in cols), None)
                v_col = next((c for c in ("收盤指數", "收盤價", "Close", "close") if c in cols), None)
                if not d_col or not n_col or not v_col:
                    return IndustryRotationReadResult((), "", "", status="missing_table")

                raw_date_rows = conn.execute(f'SELECT DISTINCT "{d_col}" AS d FROM industry_indices').fetchall()
                iso_to_raws: dict[str, list[object]] = {}
                for r in raw_date_rows:
                    iso = normalize_trade_date_iso(r["d"])
                    if iso is None:
                        continue
                    if cutoff_iso is not None and iso > cutoff_iso:
                        continue
                    iso_to_raws.setdefault(iso, []).append(r["d"])

                dates = sorted(iso_to_raws.keys())
                if len(dates) < 2:
                    return IndustryRotationReadResult((), "", "", status="ok")

                end_d = dates[-1]
                start_idx = max(0, len(dates) - 1 - span_bars)
                start_d = dates[start_idx]
                prior_start_idx = max(0, start_idx - span_bars)
                prior_start_d = dates[prior_start_idx] if start_idx > 0 else None

                pick_isos = [d for d in (prior_start_d, start_d, end_d) if d is not None]
                pick_raws = [raw for iso in pick_isos for raw in iso_to_raws.get(iso, ())]
                ph = ",".join("?" for _ in pick_raws)
                by_ind: dict[str, dict[str, Decimal]] = {}
                for r in conn.execute(
                    f'SELECT "{d_col}" AS d, "{n_col}" AS ind, "{v_col}" AS val '
                    f'FROM industry_indices WHERE "{d_col}" IN ({ph})',
                    tuple(pick_raws),
                ).fetchall():
                    ind = str(r["ind"] or "").strip()
                    if not ind or any(m in ind for m in _EXCLUDED_INDUSTRY_MARKERS):
                        continue
                    iso = normalize_trade_date_iso(r["d"])
                    val = parse_decimal_value(r["val"])
                    if ind and iso and val is not None and val > Decimal("0"):
                        by_ind.setdefault(ind, {})[iso] = val
            finally:
                conn.close()
    except ReadOperationCancelled:
        return IndustryRotationReadResult((), "", "", status="cancelled")
    except Exception as exc:
        return IndustryRotationReadResult((), "", "", status="error", error_message=str(exc))

    cur_returns: list[tuple[str, Decimal]] = []
    prior_returns: list[tuple[str, Decimal]] = []
    for ind, dmap in by_ind.items():
        if start_d in dmap and end_d in dmap and dmap[start_d] > Decimal("0"):
            ret = (dmap[end_d] - dmap[start_d]) / dmap[start_d] * Decimal("100")
            cur_returns.append((ind, ret))
        if prior_start_d and prior_start_d in dmap and start_d in dmap and dmap[prior_start_d] > Decimal("0"):
            pret = (dmap[start_d] - dmap[prior_start_d]) / dmap[prior_start_d] * Decimal("100")
            prior_returns.append((ind, pret))

    cur_returns.sort(key=lambda x: x[1], reverse=True)
    prior_returns.sort(key=lambda x: x[1], reverse=True)
    prior_rank_map = {ind: idx + 1 for idx, (ind, _r) in enumerate(prior_returns)}

    items: list[IndustryRotationItem] = []
    for idx, (ind, ret) in enumerate(cur_returns):
        rank = idx + 1
        prev_rank = prior_rank_map.get(ind)
        delta = (prev_rank - rank) if prev_rank is not None else None
        items.append(IndustryRotationItem(ind, ret, rank, delta))

    return IndustryRotationReadResult(tuple(items), start_d, end_d, status="ok")


def read_industry_rotation_series(
    db_path: Path | str | None,
    industry: str,
    start_date: str,
    end_date: str,
    *,
    config: TWStockConfig | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[tuple[str, Decimal | None], ...]:
    """以來源表收錄的日期為索引唯讀讀取產業指數，缺列維持 None。"""
    target = resolve_twstock_db_path(db_path, config=config)
    start_iso = normalize_trade_date_iso(start_date)
    end_iso = normalize_trade_date_iso(end_date)
    if not target.is_file() or not industry or not start_iso or not end_iso:
        return ()

    try:
        with cooperative_read_cancellation(cancelled):
            conn = connect_read_only_sqlite(target)
            try:
                cols = {str(r[1]) for r in conn.execute('PRAGMA table_info("industry_indices")')}
                d_col = next((c for c in ("日期", "Date", "data_date") if c in cols), None)
                n_col = next((c for c in ("指數名稱", "產業別", "industry_name", "name") if c in cols), None)
                v_col = next((c for c in ("收盤指數", "收盤價", "Close", "close") if c in cols), None)
                if not d_col or not n_col or not v_col:
                    return ()

                raw_date_rows = conn.execute(f'SELECT DISTINCT "{d_col}" FROM industry_indices').fetchall()
                iso_to_raws: dict[str, list[object]] = {}
                for (raw_d,) in raw_date_rows:
                    iso = normalize_trade_date_iso(raw_d)
                    if iso is not None and start_iso <= iso <= end_iso:
                        iso_to_raws.setdefault(iso, []).append(raw_d)
                dates = sorted(iso_to_raws.keys())
                if not dates:
                    return ()

                pick_raws = [raw for iso in dates for raw in iso_to_raws[iso]]
                ph = ",".join("?" for _ in pick_raws)
                values: dict[str, Decimal | None] = {}
                duplicates: set[str] = set()
                for raw_day, value in conn.execute(
                    f'SELECT "{d_col}", "{v_col}" FROM industry_indices '
                    f'WHERE "{n_col}"=? AND "{d_col}" IN ({ph})',
                    (industry, *pick_raws),
                ):
                    iso = normalize_trade_date_iso(raw_day)
                    if iso is None:
                        continue
                    if iso in values:
                        duplicates.add(iso)
                    values[iso] = parse_decimal_value(value)
                for dup in duplicates:
                    values[dup] = None

                points: list[tuple[str, Decimal | None]] = []
                for iso in dates:
                    val = values.get(iso)
                    if val is not None and val <= Decimal("0"):
                        val = None
                    points.append((iso, val))
                return tuple(points)
            finally:
                conn.close()
    except (ReadOperationCancelled, sqlite3.Error, OSError):
        return ()
