"""04 綜合選股｜四維統一條件積木與雙層分離漏斗之唯讀查詢引擎。

嚴格遵守：
1. 僅以 sqlite mode=ro 唯讀查詢，不寫入正式資料庫。
2. 缺件資料不補 0、不混入「條件不符合」，而是獨立於資料母體涵蓋條中標示。
3. 核心數值計算與比較使用 Decimal。
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sqlite3
import threading
from typing import Any, Mapping, Sequence


_COMPANIES_CSV_CACHE_LOCK = threading.Lock()
_COMPANIES_CSV_CACHE: dict[str, tuple[tuple[int, int, int, int], tuple[tuple[str, str, str], ...]]] = {}


def _to_decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, int):
        return Decimal(value)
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


def _calendar_day(raw: object) -> str | None:
    text = str(raw or "").strip()
    try:
        normalized = date.fromisoformat(text).isoformat()
    except ValueError:
        return None
    if text in (normalized, normalized.replace("-", "")):
        return normalized
    return None


def _load_companies_csv_rows(companies_csv: Path) -> tuple[tuple[str, str, str], ...]:
    """依檔案 stat 簽章快取 companies.csv，檔案更新時自動失效。"""
    try:
        st = companies_csv.stat()
    except OSError:
        return ()
    key = str(companies_csv.resolve(strict=False))
    sig = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    with _COMPANIES_CSV_CACHE_LOCK:
        cached = _COMPANIES_CSV_CACHE.get(key)
        if cached is not None and cached[0] == sig:
            return cached[1]
    rows: list[tuple[str, str, str]] = []
    try:
        with companies_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                code = str(row.get("stock_id") or "").strip()
                if not code:
                    continue
                nm = str(row.get("stock_name") or "").strip()
                ind_cat = str(row.get("industry_category") or "").strip()
                rows.append((code, nm, ind_cat))
    except Exception:
        return ()
    frozen = tuple(rows)
    with _COMPANIES_CSV_CACHE_LOCK:
        _COMPANIES_CSV_CACHE[key] = (sig, frozen)
    return frozen


def _has_binary_leading_date_index(conn: sqlite3.Connection, table: str, date_col: str) -> bool:
    """檢查日期欄是否有非 partial 的 BINARY 前導索引，且型別為 TEXT 或無親和性（避免型別轉換迴圈）。"""
    try:
        row = conn.execute(
            """
            SELECT 1
            FROM pragma_table_info(?) AS column_info
            JOIN pragma_index_list(?) AS index_info ON index_info.partial = 0
            JOIN pragma_index_xinfo(index_info.name) AS key_info ON key_info.seqno = 0
            WHERE column_info.name = ?
              AND upper(column_info.type) IN ('TEXT', '')
              AND key_info.name = column_info.name
              AND key_info.coll = 'BINARY'
            LIMIT 1
            """,
            (table, table, date_col),
        ).fetchone()
    except sqlite3.Error:
        return False
    return row is not None


def _indexed_dates_cte(conn: sqlite3.Connection, table: str, date_col: str) -> str | None:
    """有 BINARY 前導索引時，讓 SQLite 直接跳到下一種日期鍵。"""
    if not _has_binary_leading_date_index(conn, table, date_col):
        return None
    col_expr = f'"{date_col}" COLLATE BINARY'
    return f"""
        WITH RECURSIVE candidate_dates(value) AS (
            SELECT MIN({col_expr}) FROM "{table}"
            UNION ALL
            SELECT (
                SELECT MIN({col_expr}) FROM "{table}" WHERE {col_expr} > previous.value
            )
            FROM candidate_dates AS previous WHERE previous.value IS NOT NULL
        )
    """


def _daily_price_date_keys(conn: sqlite3.Connection, date_col: str) -> dict[str, list[object]]:
    """按交易日分組原始日期鍵，保留 SQLite 查日線所需的儲存型別。"""
    keys_by_day: dict[str, list[object]] = {}
    prefix = _indexed_dates_cte(conn, "daily_prices", date_col)
    sql = (
        prefix + "SELECT value FROM candidate_dates WHERE value IS NOT NULL"
        if prefix is not None
        else f'SELECT DISTINCT "{date_col}" FROM daily_prices WHERE "{date_col}" IS NOT NULL'
    )
    for (raw_key,) in conn.execute(sql):
        day = _calendar_day(_iso_date(raw_key))
        if day is not None:
            keys_by_day.setdefault(day, []).append(raw_key)
    return keys_by_day


def _technical_rows_for_date(
    conn: sqlite3.Connection, projection: str, date_col: str, compact_date: str,
) -> list[sqlite3.Row]:
    prefix = _indexed_dates_cte(conn, "technical_indicators", date_col)
    if prefix is not None:
        keys = conn.execute(
            prefix + "SELECT value FROM candidate_dates WHERE "
            "REPLACE(TRIM(CAST(value AS TEXT)), '-', '') = ?",
            (compact_date,),
        ).fetchall()
        if not keys:
            return []
        if len(keys) == 1:
            rows = conn.execute(
                f'SELECT {projection} FROM technical_indicators WHERE "{date_col}" COLLATE BINARY = ?',
                (keys[0][0],),
            ).fetchall()
            codes = {str(row["code"] or "").strip() for row in rows}
            if len(codes) == len(rows):
                return rows
    # 重複的歷史日期鍵或代碼沿用舊路徑的列順序。
    return conn.execute(
        f'SELECT {projection} FROM technical_indicators '
        f'WHERE REPLACE(TRIM(CAST("{date_col}" AS TEXT)), \'-\', \'\') = ?',
        (compact_date,),
    ).fetchall()


def _recent_institutional_dates(conn: sqlite3.Connection, compact_date: str) -> list[str]:
    prefix = _indexed_dates_cte(conn, "institutional_flows", "decision_date")
    if prefix is not None:
        rows = conn.execute(
            prefix + "SELECT value, REPLACE(TRIM(CAST(value AS TEXT)), '-', '') AS date_key "
            "FROM candidate_dates WHERE date_key <= ? ORDER BY date_key DESC LIMIT 21",
            (compact_date,),
        ).fetchall()
        if len({row[1] for row in rows}) == len(rows):
            return [str(row[0]) for row in rows[:20]]
    # 同日異格式會影響 LIMIT 邊界及連買順序，保留原本的查詢。
    return [
        str(row[0])
        for row in conn.execute(
            "SELECT DISTINCT decision_date FROM institutional_flows "
            "WHERE REPLACE(TRIM(CAST(decision_date AS TEXT)), '-', '') <= ? "
            "ORDER BY REPLACE(TRIM(CAST(decision_date AS TEXT)), '-', '') DESC LIMIT 20",
            (compact_date,),
        )
    ]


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
        return max(_daily_price_date_keys(conn, date_col), default=None)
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


_REVENUE_KEYS = frozenset({"rev_yoy", "ytd_rev_yoy", "rev_streak"})
_VALUATION_KEYS = frozenset({"pe", "pb"})


def _stock_key_aliases(
    conn: sqlite3.Connection, table: str, codes: set[str],
) -> dict[str, list[object]]:
    # 複合索引以原始代號為前導鍵。先列舉異體，再以原值搜尋，避免對歷史列逐筆 TRIM。
    prefix = _indexed_dates_cte(conn, table, "stock_code")
    sql = (
        prefix + "SELECT value FROM candidate_dates WHERE value IS NOT NULL"
        if prefix is not None else f'SELECT DISTINCT stock_code COLLATE BINARY FROM "{table}"'
    )
    aliases: dict[str, list[object]] = {}
    for (raw,) in conn.execute(sql):
        code = str(raw or "").strip()
        if code in codes:
            aliases.setdefault(code, []).append(raw)
    return aliases


def _calendar_at_cutoff(raw: object, cutoff: str) -> bool:
    day = _calendar_day(raw)
    return day is not None and day <= cutoff


def _uses_rowid_scan_order(
    conn: sqlite3.Connection, table: str, sql: str, params: tuple[str, ...],
) -> bool:
    plan = [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql, params)]
    return plan == [f"SCAN {table}", "USE TEMP B-TREE FOR ORDER BY"] and any(
        row[1] == table and not row[4] for row in conn.execute(f"PRAGMA table_list('{table}')")
    )


def _monthly_revenue_metrics(
    conn: sqlite3.Connection, codes: set[str], cutoff: str, keys: frozenset[str],
) -> dict[str, dict[str, Decimal | None]]:
    table = "fundamental_monthly_revenues"
    if not codes or not {"stock_code", "period", "revenue", "available_date"} <= _table_columns(conn, table):
        return {}
    compact = cutoff.replace("-", "")
    select = f"SELECT stock_code, period, revenue, available_date FROM {table}"
    where = "revenue IS NOT NULL AND REPLACE(TRIM(CAST(available_date AS TEXT)), '-', '') <= ?"
    original = f"{select} WHERE {where} ORDER BY period ASC"
    # 舊版同一期修訂按查詢列序覆蓋。確認原計畫以 rowid 掃表後才改走代號索引，
    # 並以 rowid 明確重現同一期的先後。其他索引布局與無 rowid 的舊表沿用原查詢。
    has_rowid_scan_order = _uses_rowid_scan_order(conn, table, original, (compact,))
    by_stock_period: dict[str, dict[str, Decimal]] = {}

    def collect(rows: sqlite3.Cursor) -> None:
        for raw_code, raw_period, raw_revenue, available in rows:
            code = str(raw_code or "").strip()
            if code not in codes or not _calendar_at_cutoff(available, cutoff):
                continue
            period = str(raw_period or "").strip()
            revenue = _to_decimal(raw_revenue)
            if len(period) == 7 and revenue is not None:
                by_stock_period.setdefault(code, {})[period] = revenue

    if has_rowid_scan_order and _has_binary_leading_date_index(conn, table, "stock_code"):
        for aliases in _stock_key_aliases(conn, table, codes).values():
            marks = ",".join("?" for _ in aliases)
            collect(conn.execute(
                f"{select} WHERE stock_code COLLATE BINARY IN ({marks}) AND {where} "
                "ORDER BY period ASC, rowid ASC",
                (*aliases, compact),
            ))
    else:
        collect(conn.execute(original, (compact,)))

    metrics: dict[str, dict[str, Decimal | None]] = {}
    for code, pmap in by_stock_period.items():
        latest = max(pmap)
        year, month = int(latest[:4]), int(latest[5:])
        prior = pmap.get(f"{year - 1:04d}-{month:02d}")
        values = {
            "rev_yoy": (pmap[latest] - prior) / prior * Decimal("100") if prior is not None and prior > 0 else None,
        }
        if "ytd_rev_yoy" in keys:
            current = [pmap.get(f"{year:04d}-{m:02d}") for m in range(1, month + 1)]
            previous = [pmap.get(f"{year - 1:04d}-{m:02d}") for m in range(1, month + 1)]
            current_sum = sum((v for v in current if v is not None), Decimal("0"))
            previous_sum = sum((v for v in previous if v is not None), Decimal("0"))
            values["ytd_rev_yoy"] = (
                (current_sum - previous_sum) / previous_sum * Decimal("100")
                if None not in current and None not in previous and previous_sum > 0 else None
            )
        if "rev_streak" in keys:
            streak = 0
            for period in sorted(pmap, reverse=True):
                prior = pmap.get(f"{int(period[:4]) - 1:04d}-{int(period[5:]):02d}")
                if prior is None or prior <= 0 or pmap[period] <= prior:
                    break
                streak += 1
            values["rev_streak"] = Decimal(streak)
        metrics[code] = values
    return metrics


def _latest_valuation_metrics(
    conn: sqlite3.Connection, codes: set[str], cutoff: str,
) -> dict[str, dict[str, Decimal]]:
    table = "fundamental_valuation_metrics"
    cols = _table_columns(conn, table) if codes else set()
    if not {"stock_code", "metric_name", "value", "as_of_date", "available_date"} <= cols:
        return {}
    compact = cutoff.replace("-", "")
    valuation_key = "REPLACE(TRIM(CAST(as_of_date AS TEXT)), '-', '')"
    availability_key = "REPLACE(TRIM(CAST(available_date AS TEXT)), '-', '')"
    version = ", source_version" if "source_version" in cols else ""
    where = f"{valuation_key} <= ? AND {availability_key} <= ?"
    select = f"SELECT stock_code, metric_name, value, as_of_date, available_date FROM {table}"
    original = (
        f"{select} WHERE TRIM(metric_name) IN ('pe', 'pb') AND {where} "
        f"ORDER BY {valuation_key} ASC, {availability_key} ASC{version}"
    )
    has_rowid_scan_order = _uses_rowid_scan_order(conn, table, original, (compact, compact))
    metrics: dict[str, dict[str, Decimal]] = {}
    indexed = has_rowid_scan_order and _has_binary_leading_date_index(conn, table, "stock_code")
    if not indexed:
        for raw_code, raw_metric, raw_value, as_of, available in conn.execute(original, (compact, compact)):
            code = str(raw_code or "").strip()
            if code in codes and _calendar_at_cutoff(as_of, cutoff) and _calendar_at_cutoff(available, cutoff):
                value = _to_decimal(raw_value)
                if value is not None:
                    metrics.setdefault(code, {})[str(raw_metric).strip()] = value
        return metrics

    aliases_by_code = _stock_key_aliases(conn, table, codes)
    recent_floor = cutoff[:4]
    for code, aliases in aliases_by_code.items():
        marks = ",".join("?" for _ in aliases)
        stock_where = f"stock_code COLLATE BINARY IN ({marks})"
        # ISO 與緊湊日期的前四碼均為年份。前置空白鍵可能落在年份區間前，
        # 該代號沿用完整歷史查詢。新區間無有效值時才回查更早年份。
        has_leading_alias = conn.execute(
            f"SELECT 1 FROM {table} WHERE {stock_where} AND as_of_date COLLATE BINARY < '0000' LIMIT 1",
            aliases,
        ).fetchone() is not None

        def newest(metric: str, lower_bound: str | None) -> bool:
            date_range = " AND as_of_date COLLATE BINARY >= ?" if lower_bound is not None else ""
            rows = conn.execute(
                f"SELECT value, as_of_date, available_date "
                f"FROM {table} WHERE {stock_where} AND TRIM(metric_name) = ? AND {where}{date_range} "
                f"ORDER BY {valuation_key} DESC, {availability_key} DESC"
                + (", source_version DESC" if version else "")
                + ", rowid DESC",
                (*aliases, metric, compact, compact, *((lower_bound,) if lower_bound is not None else ())),
            )
            # 由新至舊找第一筆有效值，同順位以舊掃表最後覆蓋的列為準。
            try:
                for raw_value, as_of, available in rows:
                    if not (_calendar_at_cutoff(as_of, cutoff) and _calendar_at_cutoff(available, cutoff)):
                        continue
                    value = _to_decimal(raw_value)
                    if value is not None:
                        metrics.setdefault(code, {})[metric] = value
                        return True
            finally:
                rows.close()
            return False

        for metric in ("pe", "pb"):
            if has_leading_alias or not newest(metric, recent_floor):
                newest(metric, None)

    return metrics


def run_custom_screener_query(
    db_path: Path,
    criteria: Sequence[FilterCriterionSpec],
    *,
    as_of_date: str | None = None,
) -> CustomScreenerQueryResult:
    """執行四維統一條件篩選（唯讀、分離資料缺件與條件淘汰）。"""
    requested_date: str | None = _calendar_day(as_of_date) if as_of_date else None
    if (as_of_date and not requested_date) or not db_path.exists():
        empty_u = DataUniverseStats(
            as_of_date=requested_date or "",
            total_stocks=0,
            price_available=0,
            revenue_available=None,
            chips_available=None,
            starting_universe=0,
            missing_notes=("資料基準日格式不正確" if as_of_date and not requested_date else "找不到可用資料庫或行情快照",),
        )
        return CustomScreenerQueryResult(
            as_of_date=requested_date or "",
            source_label="正式資料庫（不可讀）",
            universe=empty_u,
            funnel=(),
            rows=(),
        )

    try:
        conn = _connect_ro(db_path)
    except sqlite3.Error:
        empty_u = DataUniverseStats(
            as_of_date=requested_date or "",
            total_stocks=0,
            price_available=0,
            revenue_available=None,
            chips_available=None,
            starting_universe=0,
            missing_notes=("找不到可用資料庫或行情快照",),
        )
        return CustomScreenerQueryResult(
            as_of_date=requested_date or "",
            source_label="正式資料庫（不可讀）",
            universe=empty_u,
            funnel=(),
            rows=(),
        )
    try:
        # 分段查詢共用同一份 SQLite 讀取快照。
        conn.execute("BEGIN")
        # 2a. 先用同一條唯讀連線取得 daily_prices 日期鍵，避免 as_of_date=None 時重開連線與重掃日線日期。
        dp_cols = _table_columns(conn, "daily_prices")
        dp_code = _pick(dp_cols, "證券代號", "stock_code", "Code")
        dp_date = _pick(dp_cols, "日期", "Date", "data_date")
        dp_close = _pick(dp_cols, "收盤價", "Close", "close_price")
        dp_vol = _pick(dp_cols, "成交股數", "Volume", "volume")
        dp_chg = _pick(dp_cols, "漲跌價差", "change")
        keys_by_day: dict[str, list[object]] = (
            _daily_price_date_keys(conn, dp_date) if dp_date else {}
        )
        resolved_date = requested_date if requested_date is not None else max(keys_by_day, default=None)
        if not resolved_date:
            empty_u = DataUniverseStats(
                as_of_date="",
                total_stocks=0,
                price_available=0,
                revenue_available=None,
                chips_available=None,
                starting_universe=0,
                missing_notes=("找不到可用資料庫或行情快照",),
            )
            return CustomScreenerQueryResult(
                as_of_date="",
                source_label="正式資料庫（不可讀）",
                universe=empty_u,
                funnel=(),
                rows=(),
            )
        compact_date = resolved_date.replace("-", "")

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
        for code, nm, ind_cat in _load_companies_csv_rows(companies_csv):
            prev_nm, prev_ind = stock_meta.get(code, ("", ""))
            stock_meta[code] = (nm or prev_nm, ind_cat or prev_ind)

        # 2b. 取截止日以前最近 25 個交易日，以同次日線計算價格及成交量指標。
        price_history: dict[str, dict[str, tuple[Decimal, Decimal | None, Decimal | None]]] = {}
        if dp_code and dp_date and dp_close:
            recent_days = sorted(day for day in keys_by_day if day <= resolved_date)[-25:]
            day_by_key = {raw_key: day for day in recent_days for raw_key in keys_by_day[day]}
            if day_by_key:
                placeholders = ",".join("?" for _ in day_by_key)
                vol_sel = f'"{dp_vol}" AS vol' if dp_vol else "NULL AS vol"
                chg_sel = f'"{dp_chg}" AS chg' if dp_chg else "NULL AS chg"
                sql_dp = (
                    f'SELECT "{dp_code}" AS code, "{dp_date}" AS dt, "{dp_close}" AS cls, {vol_sel}, {chg_sel} '
                    f'FROM daily_prices WHERE "{dp_date}" IN ({placeholders}) '
                    f'ORDER BY "{dp_date}" ASC'
                )
                for r in conn.execute(sql_dp, tuple(day_by_key)):
                    code = str(r["code"] or "").strip()
                    cls = _to_decimal(r["cls"])
                    if not code or cls is None:
                        continue
                    day = day_by_key[r["dt"]]
                    price_history.setdefault(code, {})[day] = (cls, _to_decimal(r["vol"]), _to_decimal(r["chg"]))
                    stock_meta.setdefault(code, ("", ""))

        # 3. 技術指標 (MA5, MA20, MA60, RSI) on resolved_date（走索引日期鍵 IN 查詢，保留混合格式相容）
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
                for r in _technical_rows_for_date(conn, ", ".join(sel), ti_date, compact_date):
                    code = str(r["code"] or "").strip()
                    if code:
                        ti_data[code] = (
                            _to_decimal(r["ma5"]),
                            _to_decimal(r["ma20"]),
                            _to_decimal(r["ma60"]),
                            _to_decimal(r["rsi"]),
                        )

        criterion_keys = frozenset(c.key for c in criteria)
        need_rev = any(c.dimension == "fundamental" and c.key in _REVENUE_KEYS for c in criteria)
        need_val = any(c.dimension == "fundamental" and c.key in _VALUATION_KEYS for c in criteria)
        need_chips = any(c.dimension == "chips" for c in criteria)

        # 4. 三大法人近 5 日淨買超（張）與連買天數（走索引日期鍵，避免全表掃描）
        inst_metrics: dict[str, tuple[Decimal, Decimal]] = {}
        if_cols = _table_columns(conn, "institutional_flows")
        if if_cols and "stock_code" in if_cols and "decision_date" in if_cols:
            recent_if_dates = _recent_institutional_dates(conn, compact_date)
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
            by_day = price_history.get(code)
            if not by_day or resolved_date not in by_day:
                continue
            hist = [values for _, values in sorted(by_day.items())]
            latest_cls, latest_vol, latest_chg = hist[-1]
            prev_cls = hist[-2][0] if len(hist) >= 2 else None
            chg_pct = None
            if prev_cls is not None and prev_cls > 0:
                chg_pct = (latest_cls - prev_cls) / prev_cls * Decimal("100")
            elif latest_chg is not None and (latest_cls - latest_chg) > 0:
                chg_pct = latest_chg / (latest_cls - latest_chg) * Decimal("100")

            mom20 = None
            if len(hist) >= 20 and hist[-20][0] > 0:
                mom20 = (latest_cls - hist[-20][0]) / hist[-20][0] * Decimal("100")

            vols = [vol for _, vol, _ in hist[-20:] if vol is not None]
            avg_vol_lots = (sum(vols, Decimal("0")) / Decimal(len(vols)) / Decimal("1000")) if vols else None
            latest_vol_lots = (latest_vol / Decimal("1000")) if latest_vol is not None else None
            vol_ratio = (
                (latest_vol_lots / avg_vol_lots)
                if (latest_vol_lots is not None and avg_vol_lots is not None and avg_vol_lots > 0)
                else None
            )

            ma5, ma20, ma60, rsi14 = ti_data.get(code, (None, None, None, None))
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
                    "inst_5d": inst_5d,
                    "inst_streak": inst_streak,
                },
            ))

        # 有條件時先讀有有效日線的母體，缺件仍在套用任何條件前統計。
        def load_revenue(rows: list[tuple[str, dict[str, Any]]]) -> None:
            metrics = _monthly_revenue_metrics(conn, {code for code, _ in rows}, resolved_date, criterion_keys)
            for code, features in rows:
                values = metrics.get(code, {})
                for key in _REVENUE_KEYS:
                    features[key] = values.get(key)

        def load_valuation(rows: list[tuple[str, dict[str, Any]]]) -> None:
            metrics = _latest_valuation_metrics(conn, {code for code, _ in rows}, resolved_date)
            for code, features in rows:
                values = metrics.get(code, {})
                for key in _VALUATION_KEYS:
                    features[key] = values.get(key)

        revenue_for_filter = bool(criterion_keys & _REVENUE_KEYS)
        valuation_for_filter = bool(criterion_keys & _VALUATION_KEYS)
        if revenue_for_filter:
            load_revenue(price_universe)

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
        if valuation_for_filter:
            load_valuation(eligible)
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

        # 結果表的固定欄位在沒有啟用對應條件時，只補最後入選股。
        if not revenue_for_filter:
            load_revenue(current)
        if not valuation_for_filter:
            load_valuation(current)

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
