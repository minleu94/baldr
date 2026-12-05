"""04 綜合選股｜四維統一條件積木與雙層分離漏斗之唯讀查詢引擎。

嚴格遵守：
1. 僅以 sqlite mode=ro 唯讀查詢，不寫入正式資料庫。
2. 缺件資料不補 0、不混入「條件不符合」，而是獨立於資料母體涵蓋條中標示。
3. 核心數值計算與比較使用 Decimal。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sqlite3
from typing import Any, Mapping, Sequence


def _to_decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    try:
        text = str(value).strip().replace(",", "")
        if not text:
            return None
        d = Decimal(text)
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


@dataclass(frozen=True)
class FilterCriterionSpec:
    """單條篩選條件規格（與 UI FilterCriterionRow 一一對應）。"""

    key: str
    dimension: str  # "price_tech" | "fundamental" | "chips" | "risk"
    label: str
    operator: str  # ">=" | "<=" | "between" | "choice" | "flag"
    value: Decimal | None = None
    max_value: Decimal | None = None
    choice_value: str = ""
    unit: str = ""


@dataclass(frozen=True)
class DataUniverseStats:
    """第一層：資料母體涵蓋統計（區分缺件與條件不符合）。"""

    as_of_date: str
    total_stocks: int
    price_available: int
    revenue_available: int | None
    chips_available: int | None
    starting_universe: int
    missing_notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class EliminationStep:
    """第二層：逐條條件淘汰漏斗的一列。"""

    step_label: str
    surviving_count: int
    pct_of_start: Decimal
    is_bottleneck: bool = False


@dataclass(frozen=True)
class ScreenerResultRow:
    """綜合選股結果表單列。"""

    stock_code: str
    stock_name: str
    industry: str
    close_price: Decimal | None
    change_pct: Decimal | None
    momentum_20d_pct: Decimal | None
    volume_lots: Decimal | None
    volume_ratio: Decimal | None
    rsi14: Decimal | None
    revenue_yoy_pct: Decimal | None
    pe: Decimal | None
    pb: Decimal | None
    inst_5d_net_lots: Decimal | None


@dataclass(frozen=True)
class CustomScreenerQueryResult:
    """完整查詢結果（母體條 + 淘汰漏斗 + 結果列）。"""

    as_of_date: str
    source_label: str
    universe: DataUniverseStats
    funnel: tuple[EliminationStep, ...]
    rows: tuple[ScreenerResultRow, ...]


def _connect_ro(db_path: Path) -> sqlite3.Connection:
    uri = f"file:{db_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    try:
        rows = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
        return {str(r["name"]) for r in rows}
    except sqlite3.Error:
        return set()


def _pick(cols: set[str], *candidates: str) -> str | None:
    for c in candidates:
        if c in cols:
            return c
    return None


def _iso_date(raw: object) -> str:
    text = str(raw or "").strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text[:10]


def query_latest_screener_snapshot_date(db_path: Path) -> str | None:
    """唯讀偵測 twstock.db 最新可用日線行情日（YYYY-MM-DD）。"""
    if not db_path.exists():
        return None
    try:
        conn = _connect_ro(db_path)
    except sqlite3.Error:
        return None
    try:
        cols = _table_columns(conn, "daily_prices")
        date_col = _pick(cols, "日期", "Date", "data_date")
        if not date_col:
            return None
        row = conn.execute(
            f'SELECT MAX("{date_col}") AS max_d FROM daily_prices WHERE "{date_col}" IS NOT NULL'
        ).fetchone()
        if row is None or not row["max_d"]:
            return None
        return _iso_date(row["max_d"])
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _matches_numeric(val: Decimal | None, spec: FilterCriterionSpec) -> bool:
    if val is None:
        return False
    if spec.operator == ">=":
        return spec.value is None or val >= spec.value
    if spec.operator == "<=":
        return spec.value is None or val <= spec.value
    if spec.operator == "between":
        lo_ok = spec.value is None or val >= spec.value
        hi_ok = spec.max_value is None or val <= spec.max_value
        return lo_ok and hi_ok
    return True


def run_custom_screener_query(
    db_path: Path,
    criteria: Sequence[FilterCriterionSpec],
    *,
    as_of_date: str | None = None,
) -> CustomScreenerQueryResult:
    """執行四維統一條件篩選（唯讀、分離資料缺件與條件淘汰）。"""
    resolved_date = as_of_date or query_latest_screener_snapshot_date(db_path)
    if not resolved_date or not db_path.exists():
        empty_u = DataUniverseStats(
            as_of_date=resolved_date or "",
            total_stocks=0,
            price_available=0,
            revenue_available=None,
            chips_available=None,
            starting_universe=0,
            missing_notes=("找不到可用資料庫或行情快照",),
        )
        return CustomScreenerQueryResult(
            as_of_date=resolved_date or "",
            source_label="正式資料庫（不可讀）",
            universe=empty_u,
            funnel=(),
            rows=(),
        )

    compact_date = resolved_date.replace("-", "")
    conn = _connect_ro(db_path)
    try:
        # 1. 母體名錄（company_master ＋ meta_data/companies.csv 補齊中文名稱與產業別）
        cm_cols = _table_columns(conn, "company_master")
        stock_meta: dict[str, tuple[str, str]] = {}
        if cm_cols:
            c_code = _pick(cm_cols, "symbol", "stock_code", "證券代號")
            c_name = _pick(cm_cols, "abbreviation", "stock_name", "股票名稱", "公司名稱", "name")
            c_ind = _pick(cm_cols, "industry_name", "industry", "產業別")
            if c_code:
                sel = [f'"{c_code}" AS code']
                sel.append(f'"{c_name}" AS name' if c_name else "'' AS name")
                sel.append(f'"{c_ind}" AS ind' if c_ind else "'' AS ind")
                for r in conn.execute(f"SELECT {', '.join(sel)} FROM company_master").fetchall():
                    code = str(r["code"] or "").strip()
                    if code:
                        ind_val = str(r["ind"] or "").strip()
                        if ind_val.isdigit():
                            ind_val = ""
                        stock_meta[code] = (str(r["name"] or "").strip(), ind_val)
        companies_csv = db_path.parent.parent / "meta_data" / "companies.csv"
        if companies_csv.exists():
            try:
                import csv
                with companies_csv.open("r", encoding="utf-8-sig", newline="") as f:
                    for row in csv.DictReader(f):
                        code = str(row.get("stock_id") or "").strip()
                        if not code:
                            continue
                        nm = str(row.get("stock_name") or "").strip()
                        ind_cat = str(row.get("industry_category") or "").strip()
                        prev_nm, prev_ind = stock_meta.get(code, ("", ""))
                        stock_meta[code] = (nm or prev_nm, ind_cat or prev_ind)
            except Exception:
                pass

        # 2. 日線行情 (取 <= resolved_date 最近 22 個交易日，算當日收盤/漲跌%/20日動能/20日均量/量增倍數)
        dp_cols = _table_columns(conn, "daily_prices")
        dp_code = _pick(dp_cols, "證券代號", "stock_code", "Code")
        dp_date = _pick(dp_cols, "日期", "Date", "data_date")
        dp_close = _pick(dp_cols, "收盤價", "Close", "close_price")
        dp_vol = _pick(dp_cols, "成交股數", "Volume", "volume")
        dp_chg = _pick(dp_cols, "漲跌價差", "change")
        price_history: dict[str, list[tuple[str, Decimal, Decimal | None, Decimal | None]]] = {}
        if dp_code and dp_date and dp_close:
            # 找出最近 25 個 distinct 日期（走索引）
            recent_dates = [
                str(r[0])
                for r in conn.execute(
                    f'SELECT DISTINCT "{dp_date}" FROM daily_prices '
                    f'WHERE "{dp_date}" <= ? OR "{dp_date}" <= ? '
                    f'ORDER BY "{dp_date}" DESC LIMIT 25',
                    (compact_date, resolved_date),
                ).fetchall()
            ]
            if recent_dates:
                placeholders = ",".join("?" for _ in recent_dates)
                vol_sel = f'"{dp_vol}" AS vol' if dp_vol else "NULL AS vol"
                chg_sel = f'"{dp_chg}" AS chg' if dp_chg else "NULL AS chg"
                sql_dp = (
                    f'SELECT "{dp_code}" AS code, "{dp_date}" AS dt, "{dp_close}" AS cls, {vol_sel}, {chg_sel} '
                    f'FROM daily_prices WHERE "{dp_date}" IN ({placeholders}) '
                    f'ORDER BY REPLACE(TRIM(CAST("{dp_date}" AS TEXT)), "-", "") ASC'
                )
                for r in conn.execute(sql_dp, tuple(recent_dates)).fetchall():
                    code = str(r["code"] or "").strip()
                    cls = _to_decimal(r["cls"])
                    if not code or cls is None:
                        continue
                    price_history.setdefault(code, []).append(
                        (_iso_date(r["dt"]), cls, _to_decimal(r["vol"]), _to_decimal(r["chg"]))
                    )
                    stock_meta.setdefault(code, ("", ""))

        # 3. 技術指標 (MA5, MA20, MA60, RSI) on resolved_date
        ti_cols = _table_columns(conn, "technical_indicators")
        ti_data: dict[str, tuple[Decimal | None, Decimal | None, Decimal | None, Decimal | None]] = {}
        if ti_cols:
            ti_code = _pick(ti_cols, "證券代號", "stock_code", "Code")
            ti_date = _pick(ti_cols, "日期", "Date", "data_date")
            c_ma5 = _pick(ti_cols, "MA5")
            c_ma20 = _pick(ti_cols, "MA20")
            c_ma60 = _pick(ti_cols, "MA60")
            c_rsi = _pick(ti_cols, "RSI_14", "RSI14", "RSI")
            if ti_code and ti_date:
                sel = [
                    f'"{ti_code}" AS code',
                    f'"{c_ma5}" AS ma5' if c_ma5 else "NULL AS ma5",
                    f'"{c_ma20}" AS ma20' if c_ma20 else "NULL AS ma20",
                    f'"{c_ma60}" AS ma60' if c_ma60 else "NULL AS ma60",
                    f'"{c_rsi}" AS rsi' if c_rsi else "NULL AS rsi",
                ]
                for r in conn.execute(
                    f'SELECT {", ".join(sel)} FROM technical_indicators '
                    f'WHERE REPLACE(TRIM(CAST("{ti_date}" AS TEXT)), "-", "") = ?',
                    (compact_date,),
                ).fetchall():
                    code = str(r["code"] or "").strip()
                    if code:
                        ti_data[code] = (
                            _to_decimal(r["ma5"]),
                            _to_decimal(r["ma20"]),
                            _to_decimal(r["ma60"]),
                            _to_decimal(r["rsi"]),
                        )

        # 4. 月營收 YoY% / 累計 YoY% / 連增月數（只在有啟用基本面條件或固定顯示時讀取）
        need_rev = any(c.dimension == "fundamental" and c.key in {"rev_yoy", "ytd_rev_yoy", "rev_streak"} for c in criteria)
        need_val = any(c.dimension == "fundamental" and c.key in {"pe", "pb"} for c in criteria)
        need_chips = any(c.dimension == "chips" for c in criteria)

        rev_metrics: dict[str, tuple[Decimal | None, Decimal | None, Decimal | None]] = {}
        fmr_cols = _table_columns(conn, "fundamental_monthly_revenues")
        if fmr_cols and "stock_code" in fmr_cols and "period" in fmr_cols and "revenue" in fmr_cols:
            avail_f = f" AND REPLACE(TRIM(CAST(available_date AS TEXT)), '-', '') <= ?" if "available_date" in fmr_cols else ""
            params_r: list[Any] = [compact_date] if avail_f else []
            by_stock_period: dict[str, dict[str, Decimal]] = {}
            for r in conn.execute(
                f"SELECT stock_code, period, revenue FROM fundamental_monthly_revenues "
                f"WHERE revenue IS NOT NULL{avail_f} ORDER BY period ASC",
                tuple(params_r),
            ).fetchall():
                sc = str(r["stock_code"] or "").strip()
                per = str(r["period"] or "").strip()
                rv = _to_decimal(r["revenue"])
                if sc and len(per) == 7 and rv is not None:
                    by_stock_period.setdefault(sc, {})[per] = rv
            for sc, pmap in by_stock_period.items():
                periods = sorted(pmap)
                if not periods:
                    continue
                latest_p = periods[-1]
                yr, mo = int(latest_p[:4]), int(latest_p[5:])
                prior_p = f"{yr - 1:04d}-{mo:02d}"
                yoy = None
                if prior_p in pmap and pmap[prior_p] > 0:
                    yoy = (pmap[latest_p] - pmap[prior_p]) / pmap[prior_p] * Decimal("100")
                cur_ytd = [pmap[f"{yr:04d}-{m:02d}"] for m in range(1, mo + 1) if f"{yr:04d}-{m:02d}" in pmap]
                prv_ytd = [pmap[f"{yr - 1:04d}-{m:02d}"] for m in range(1, mo + 1) if f"{yr - 1:04d}-{m:02d}" in pmap]
                ytd_yoy = None
                if len(cur_ytd) == mo and len(prv_ytd) == mo and sum(prv_ytd, Decimal("0")) > 0:
                    ytd_yoy = (sum(cur_ytd, Decimal("0")) - sum(prv_ytd, Decimal("0"))) / sum(prv_ytd, Decimal("0")) * Decimal("100")
                streak = 0
                for p in reversed(periods):
                    py, pm = int(p[:4]), int(p[5:])
                    pp = f"{py - 1:04d}-{pm:02d}"
                    if pp in pmap and pmap[pp] > 0 and pmap[p] > pmap[pp]:
                        streak += 1
                    else:
                        break
                rev_metrics[sc] = (yoy, ytd_yoy, Decimal(streak))

        # 5. 估值 PE / PB
        val_metrics: dict[str, tuple[Decimal | None, Decimal | None]] = {}
        fvm_cols = _table_columns(conn, "fundamental_valuation_metrics")
        if fvm_cols and "stock_code" in fvm_cols and "metric_name" in fvm_cols and "value" in fvm_cols:
            pe_map: dict[str, Decimal] = {}
            pb_map: dict[str, Decimal] = {}
            for r in conn.execute(
                "SELECT stock_code, metric_name, value FROM fundamental_valuation_metrics ORDER BY as_of_date ASC"
            ).fetchall():
                sc = str(r["stock_code"] or "").strip()
                mn = str(r["metric_name"] or "").strip()
                vv = _to_decimal(r["value"])
                if sc and vv is not None:
                    if mn == "pe":
                        pe_map[sc] = vv
                    elif mn == "pb":
                        pb_map[sc] = vv
            for sc in set(pe_map) | set(pb_map):
                val_metrics[sc] = (pe_map.get(sc), pb_map.get(sc))

        # 6. 三大法人近 5 日淨買超（張）與連買天數
        inst_metrics: dict[str, tuple[Decimal, Decimal]] = {}
        if_cols = _table_columns(conn, "institutional_flows")
        if if_cols and "stock_code" in if_cols and "decision_date" in if_cols:
            recent_if_dates = [
                str(r[0])
                for r in conn.execute(
                    "SELECT DISTINCT decision_date FROM institutional_flows "
                    "WHERE REPLACE(TRIM(CAST(decision_date AS TEXT)), '-', '') <= ? "
                    "ORDER BY REPLACE(TRIM(CAST(decision_date AS TEXT)), '-', '') DESC LIMIT 20",
                    (compact_date,),
                ).fetchall()
            ]
            if recent_if_dates:
                ph = ",".join("?" for _ in recent_if_dates)
                by_sc_if: dict[str, list[tuple[Decimal, Decimal]]] = {}
                for r in conn.execute(
                    f"SELECT stock_code, decision_date, foreign_investor_net, investment_trust_net, dealer_net "
                    f"FROM institutional_flows WHERE decision_date IN ({ph}) "
                    f"ORDER BY REPLACE(TRIM(CAST(decision_date AS TEXT)), '-', '') ASC",
                    tuple(recent_if_dates),
                ).fetchall():
                    sc = str(r["stock_code"] or "").strip()
                    fn = _to_decimal(r["foreign_investor_net"]) or Decimal("0")
                    tn = _to_decimal(r["investment_trust_net"]) or Decimal("0")
                    dn = _to_decimal(r["dealer_net"]) or Decimal("0")
                    if sc:
                        by_sc_if.setdefault(sc, []).append((fn + tn + dn, max(fn, tn)))
                for sc, seq in by_sc_if.items():
                    last5_lots = sum((x[0] for x in seq[-5:]), Decimal("0")) / Decimal("1000")
                    streak = 0
                    for _tot, ft in reversed(seq):
                        if ft > 0:
                            streak += 1
                        else:
                            break
                    inst_metrics[sc] = (last5_lots, Decimal(streak))

        # 組裝每檔候選股特徵快照
        total_stocks = len(stock_meta)
        price_universe: list[tuple[str, dict[str, Any]]] = []
        for code in sorted(stock_meta):
            hist = price_history.get(code)
            if not hist or hist[-1][0] != resolved_date:
                continue
            latest_dt, latest_cls, latest_vol, latest_chg = hist[-1]
            prev_cls = hist[-2][1] if len(hist) >= 2 else None
            chg_pct = None
            if prev_cls is not None and prev_cls > 0:
                chg_pct = (latest_cls - prev_cls) / prev_cls * Decimal("100")
            elif latest_chg is not None and (latest_cls - latest_chg) > 0:
                chg_pct = latest_chg / (latest_cls - latest_chg) * Decimal("100")

            mom20 = None
            if len(hist) >= 20 and hist[-20][1] > 0:
                mom20 = (latest_cls - hist[-20][1]) / hist[-20][1] * Decimal("100")

            vols = [h[2] for h in hist[-20:] if h[2] is not None]
            avg_vol_lots = (sum(vols, Decimal("0")) / Decimal(len(vols)) / Decimal("1000")) if vols else None
            latest_vol_lots = (latest_vol / Decimal("1000")) if latest_vol is not None else None
            vol_ratio = (
                (latest_vol_lots / avg_vol_lots)
                if (latest_vol_lots is not None and avg_vol_lots is not None and avg_vol_lots > 0)
                else None
            )

            ma5, ma20, ma60, rsi14 = ti_data.get(code, (None, None, None, None))
            rev_yoy, ytd_rev_yoy, rev_streak = rev_metrics.get(code, (None, None, None))
            pe, pb = val_metrics.get(code, (None, None))
            inst_5d, inst_streak = inst_metrics.get(code, (None, None))
            name, ind = stock_meta[code]
            price_universe.append((
                code,
                {
                    "name": name,
                    "industry": ind,
                    "close": latest_cls,
                    "chg_pct": chg_pct,
                    "mom20": mom20,
                    "vol_lots": latest_vol_lots,
                    "avg_vol_lots": avg_vol_lots,
                    "vol_ratio": vol_ratio,
                    "ma5": ma5,
                    "ma20": ma20,
                    "ma60": ma60,
                    "rsi14": rsi14,
                    "rev_yoy": rev_yoy,
                    "ytd_rev_yoy": ytd_rev_yoy,
                    "rev_streak": rev_streak,
                    "pe": pe,
                    "pb": pb,
                    "inst_5d": inst_5d,
                    "inst_streak": inst_streak,
                },
            ))

        # 第一層｜資料母體涵蓋條（只針對有啟用的維度扣除缺件並明確揭露）
        price_available = len(price_universe)
        eligible = list(price_universe)
        rev_avail: int | None = None
        chips_avail: int | None = None
        missing_notes: list[str] = []

        if need_rev:
            with_rev = [(c, f) for c, f in eligible if f["rev_yoy"] is not None]
            rev_avail = len(with_rev)
            missing_rev = len(eligible) - rev_avail
            if missing_rev > 0:
                missing_notes.append(f"月營收缺件 {missing_rev} 檔不參與比對")
            eligible = with_rev
        if need_val:
            with_val = [(c, f) for c, f in eligible if f["pe"] is not None or f["pb"] is not None]
            missing_val = len(eligible) - len(with_val)
            if missing_val > 0:
                missing_notes.append(f"估值缺件 {missing_val} 檔不參與比對")
            eligible = with_val
        if need_chips:
            with_chips = [(c, f) for c, f in eligible if f["inst_5d"] is not None]
            chips_avail = len(with_chips)
            missing_chips = len(eligible) - chips_avail
            if missing_chips > 0:
                missing_notes.append(f"法人缺件 {missing_chips} 檔不參與比對")
            eligible = with_chips

        start_count = len(eligible)
        universe_stats = DataUniverseStats(
            as_of_date=resolved_date,
            total_stocks=total_stocks,
            price_available=price_available,
            revenue_available=rev_avail,
            chips_available=chips_avail,
            starting_universe=start_count,
            missing_notes=tuple(missing_notes),
        )

        # 第二層｜逐條條件淘汰漏斗
        funnel: list[EliminationStep] = [
            EliminationStep("起始可用母體", start_count, Decimal("100") if start_count > 0 else Decimal("0"), False)
        ]

        def _eval_criterion(feat: dict[str, Any], spec: FilterCriterionSpec) -> bool:
            k = spec.key
            if k == "close":
                return _matches_numeric(feat["close"], spec)
            if k == "mom20":
                return _matches_numeric(feat["mom20"], spec)
            if k == "ma_align":
                c, m5, m20, m60 = feat["close"], feat["ma5"], feat["ma20"], feat["ma60"]
                if spec.choice_value == "above_ma20":
                    return c is not None and m20 is not None and c >= m20
                if spec.choice_value == "above_ma60":
                    return c is not None and m60 is not None and c >= m60
                return c is not None and m5 is not None and m20 is not None and m60 is not None and m5 >= m20 >= m60
            if k == "avg_vol":
                return _matches_numeric(feat["avg_vol_lots"], spec)
            if k == "vol_ratio":
                return _matches_numeric(feat["vol_ratio"], spec)
            if k == "rsi14":
                return _matches_numeric(feat["rsi14"], spec)
            if k == "rev_yoy":
                return _matches_numeric(feat["rev_yoy"], spec)
            if k == "ytd_rev_yoy":
                return _matches_numeric(feat["ytd_rev_yoy"], spec)
            if k == "rev_streak":
                return _matches_numeric(feat["rev_streak"], spec)
            if k == "pe":
                return _matches_numeric(feat["pe"], spec)
            if k == "pb":
                return _matches_numeric(feat["pb"], spec)
            if k == "inst_5d":
                return _matches_numeric(feat["inst_5d"], spec)
            if k == "inst_streak":
                return _matches_numeric(feat["inst_streak"], spec)
            if k == "exclude_low_liq":
                return _matches_numeric(feat["avg_vol_lots"], FilterCriterionSpec(k, "risk", spec.label, ">=", spec.value))
            # 注意／處置排除：若無處置清單欄位預設不誤殺，保留通過
            return True

        _CHOICE_LABELS = {
            "above_ma20": "站上 MA20",
            "above_ma60": "站上 MA60",
            "bull_align": "多頭排列",
        }

        def _fmt_num(v: Decimal | None) -> str:
            if v is None:
                return ""
            s = f"{v:f}"
            return s.rstrip("0").rstrip(".") if "." in s else s

        current = eligible
        for idx, spec in enumerate(criteria, start=1):
            prev_n = len(current)
            current = [(c, f) for c, f in current if _eval_criterion(f, spec)]
            new_n = len(current)
            pct = (Decimal(new_n) / Decimal(start_count) * Decimal("100")) if start_count > 0 else Decimal("0")
            unit_part = f" {spec.unit}" if spec.unit and spec.unit != "%" else spec.unit
            op_txt = (
                _CHOICE_LABELS.get(str(spec.choice_value or ""), str(spec.choice_value or ""))
                if spec.operator == "choice"
                else "啟用" if spec.operator == "flag"
                else f"{spec.operator} {_fmt_num(spec.value)}{unit_part}" if spec.operator != "between"
                else f"{_fmt_num(spec.value)}~{_fmt_num(spec.max_value)}{unit_part}"
            )
            bottleneck = prev_n > 0 and new_n == 0
            funnel.append(
                EliminationStep(
                    f"條件 {idx}｜{spec.label} {op_txt}",
                    new_n,
                    pct,
                    is_bottleneck=bottleneck,
                )
            )

        rows_out = [
            ScreenerResultRow(
                stock_code=c,
                stock_name=f["name"] or c,
                industry=f["industry"] or "—",
                close_price=f["close"],
                change_pct=f["chg_pct"],
                momentum_20d_pct=f["mom20"],
                volume_lots=f["avg_vol_lots"] or f["vol_lots"],
                volume_ratio=f["vol_ratio"],
                rsi14=f["rsi14"],
                revenue_yoy_pct=f["rev_yoy"],
                pe=f["pe"],
                pb=f["pb"],
                inst_5d_net_lots=f["inst_5d"],
            )
            for c, f in sorted(
                current,
                key=lambda item: item[1]["mom20"] if item[1]["mom20"] is not None else Decimal("-9999"),
                reverse=True,
            )
        ]

        return CustomScreenerQueryResult(
            as_of_date=resolved_date,
            source_label="正式資料庫（已就緒）",
            universe=universe_stats,
            funnel=tuple(funnel),
            rows=tuple(rows_out),
        )
    finally:
        conn.close()
