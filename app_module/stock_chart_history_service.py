"""個股圖表專用的唯讀長歷史價格讀取。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from collections.abc import Callable, Mapping
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Final, TypedDict
from zoneinfo import ZoneInfo

from utils.numeric_text import normalize_grouped_numeric_text

from app_module.sqlite_read_only import (
    ReadOnlySQLiteManager,
    cooperative_read_cancellation,
)
from app_module.stock_research_report_provider_adapters import (
    stock_price_row_fingerprint_sha256,
)
from app_module.stock_research_report_dtos import (
    stock_technical_history_row_fingerprint_sha256,
    technical_history_saved_scope_limitation,
)

_TAIPEI: Final = ZoneInfo("Asia/Taipei")
_SOURCE_ID: Final = "sqlite.daily_prices"
_MAX_EXPLICIT_LIMIT: Final = 50000
_MAX_WARMUP_POINTS: Final = 250
_MIN_WARMUP_POINTS: Final = 100
_DEFAULT_WARMUP_POINTS: Final = 250


class _TechnicalFields(TypedDict, total=False):
    ma20: Decimal | None
    ma60: Decimal | None
    technical_source_id: str
    technical_row_identity_sha256: str
    technical_available_at_raw: str


class StockChartHistoryReadError(RuntimeError):
    """圖表歷史讀取失敗，`code` 為穩定的機器可讀原因。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class StockChartHistoryPoint:
    """單日圖表觀測；價格維持 Decimal，來源可得時間不明。"""

    data_date: str
    open_price: Decimal | None
    high_price: Decimal | None
    low_price: Decimal | None
    close_price: Decimal | None
    volume: int | None
    turnover: Decimal | None
    source_id: str
    row_identity_sha256: str
    quality: str
    ohlc_completeness: str
    ma20: Decimal | None = None
    ma60: Decimal | None = None
    technical_source_id: str = ""
    technical_row_identity_sha256: str = ""
    technical_available_at_raw: str = ""


@dataclass(frozen=True)
class StockChartHistoryResult:
    """顯示列與圖表計算專用暖機列，兩者皆非保存研究結果。"""

    stock_code: str
    cutoff_date: str
    points: tuple[StockChartHistoryPoint, ...]
    warmup_points: tuple[StockChartHistoryPoint, ...]
    source_id: str
    technical_source_id: str
    source_identity_sha256: str
    data_as_of: str
    quality: str
    available_at: None
    freshness: str
    historical_pit_eligible: bool
    limitations: tuple[str, ...]
    comparison_index_status: str = "unavailable"
    comparison_index_dates: tuple[str, ...] = ()
    comparison_gap_dates: tuple[str, ...] = ()
    comparison_index_identity_sha256: str = ""


class StockChartHistoryReadService:
    """從現有 SQLite `daily_prices` 只讀取得圖表長歷史。"""

    def __init__(self, db_path: str | Path) -> None:
        self._db = ReadOnlySQLiteManager(Path(db_path))

    def read_history(
        self,
        stock_code: str,
        *,
        research_context: Mapping[str, object] | None,
        saved_projection_snapshot: bool,
        cutoff_date: date | str | None = None,
        limit: int | None = None,
        warmup_points: int = _DEFAULT_WARMUP_POINTS,
        cancel_callback: Callable[[], bool] | None = None,
    ) -> StockChartHistoryResult:
        """讀取截止日前的圖表歷史；`limit=None` 代表全部可讀列。

        明確傳入 `limit` 時最多讀 50,000 筆，另帶最多 `warmup_points` 前置列。
        全歷史模式會顯示所有來源列，不另切暖機列。有限暖機預設 250 且至少
        100 筆，供 RSI(14)/MACD(12,26,9) 計算；有限暖機不保證遞迴指標完全
        收斂。暖機列不得被當成額外顯示歷史或 PIT 證據。
        """

        code = str(stock_code or "").strip()
        if not code:
            raise StockChartHistoryReadError("invalid_stock_code", "股票代號不可為空")
        if not isinstance(research_context, Mapping):
            raise StockChartHistoryReadError(
                "scope_context_missing", "必須提供目前報告的 research_context 才能讀取圖表歷史"
            )
        saved_scope_limitation = technical_history_saved_scope_limitation(research_context)
        if saved_scope_limitation:
            raise StockChartHistoryReadError("saved_source_scope", saved_scope_limitation)
        if any(
            str(research_context.get(key, "") or "").strip()
            for key in ("result_id", "source_snapshot_id", "source_snapshot_hash")
        ):
            raise StockChartHistoryReadError(
                "saved_identity_present", "research_context 含保存結果身份，不能使用目前 SQLite 圖表歷史"
            )
        if not isinstance(saved_projection_snapshot, bool):
            raise StockChartHistoryReadError(
                "scope_flag_invalid", "saved_projection_snapshot 必須明確提供布林值"
            )
        if saved_projection_snapshot:
            raise StockChartHistoryReadError(
                "saved_projection_forbidden", "保存視圖不可使用目前 SQLite 的圖表歷史"
            )
        source_kind = str(research_context.get("source_kind", "") or "").strip()
        scope_mode = str(research_context.get("ml_scope_mode", "") or "").strip()
        if source_kind != "explicit_latest_stock_research" and scope_mode != "current_stock_research":
            raise StockChartHistoryReadError(
                "scope_unrecognized",
                "只接受明示 current_stock_research 或 explicit_latest_stock_research 範圍",
            )
        if limit is not None and (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= _MAX_EXPLICIT_LIMIT
        ):
            raise StockChartHistoryReadError("invalid_limit", "limit 必須為 None 或介於 1 至 50000")
        if (
            isinstance(warmup_points, bool)
            or not isinstance(warmup_points, int)
            or not _MIN_WARMUP_POINTS <= warmup_points <= _MAX_WARMUP_POINTS
        ):
            raise StockChartHistoryReadError("invalid_warmup", "warmup_points 必須介於 100 至 250")

        cutoff = _parse_date(cutoff_date) if cutoff_date is not None else datetime.now(_TAIPEI).date()
        if cutoff is None:
            raise StockChartHistoryReadError("invalid_cutoff", "cutoff_date 必須是 YYYY-MM-DD 或 YYYYMMDD")
        if cutoff > datetime.now(_TAIPEI).date():
            raise StockChartHistoryReadError("future_cutoff", "cutoff_date 不可晚於目前台北日期")

        try:
            with cooperative_read_cancellation(cancel_callback):
                with self._db.connect() as connection:
                    # 價格 SELECT 開啟 read transaction 快照；MA 讀取沿用同一連線／快照。
                    connection.execute("BEGIN")
                    columns = _sqlite_table_columns(connection, "daily_prices")
                    if not columns:
                        raise StockChartHistoryReadError("table_missing", "SQLite 缺少 daily_prices 表")
                    date_col = _pick(columns, "日期", "Date")
                    code_col = _pick(columns, "證券代號", "stock_code", "Code")
                    if date_col is None or code_col is None:
                        raise StockChartHistoryReadError(
                            "schema_missing_key", "daily_prices 缺少股票代號或日期欄位"
                        )
                    projection = (
                        (_pick(columns, "證券名稱", "stock_name"), "stock_name"),
                        (_pick(columns, "開盤價", "Open"), "open_price"),
                        (_pick(columns, "最高價", "High"), "high_price"),
                        (_pick(columns, "最低價", "Low"), "low_price"),
                        (_pick(columns, "收盤價", "Close"), "close_price"),
                        (_pick(columns, "成交股數", "Volume"), "volume"),
                        (_pick(columns, "成交金額"), "turnover"),
                    )
                    selections = [
                        f"{_quote(column)} AS {_quote(alias)}" if column
                        else f"NULL AS {_quote(alias)}"
                        for column, alias in projection
                    ]
                    date_sql = _quote(date_col)
                    code_sql = _quote(code_col)
                    date_key = _date_key_expr(date_sql)
                    sql = (
                        f"SELECT {', '.join(selections)}, {date_sql} AS raw_date "
                        f"FROM daily_prices WHERE {code_sql} = ? "
                        f"AND NULLIF(TRIM(CAST({date_sql} AS TEXT)), '') IS NOT NULL "
                        f"AND {date_key} <= ? ORDER BY {date_key} DESC"
                    )
                    params: tuple[object, ...] = (code, cutoff.strftime("%Y%m%d"))
                    if limit is not None:
                        sql += " LIMIT ?"
                        params += (limit + warmup_points + 1,)
                    raw_rows = connection.execute(sql, params).fetchall()
                    parsed = _parse_price_rows(code, raw_rows)
                    warmup: tuple[StockChartHistoryPoint, ...]
                    if limit is None:
                        warmup = ()
                        display_points = tuple(parsed)
                    else:
                        if len(parsed) > limit + warmup_points:
                            parsed = parsed[-(limit + warmup_points):]
                        warmup = tuple(parsed[:-limit])
                        display_points = tuple(parsed[-limit:])
                    technical_rows = _read_technical_rows(
                        connection, code, cutoff, display_points
                    )
                    points = tuple(
                        replace(point, **technical_rows.get(point.data_date, {}))
                        for point in display_points
                    )
                    try:
                        comparison = _read_comparison_index(connection, display_points)
                    except sqlite3.Error:
                        # 對照來源不可用時保留已讀取的價格，不推定缺行情。
                        comparison = ("unavailable", (), ())
        except StockChartHistoryReadError:
            raise
        except (sqlite3.Error, OSError, ValueError) as exc:
            raise StockChartHistoryReadError("read_failed", f"讀取 daily_prices 失敗：{exc}") from exc

        identity = _source_identity(code, cutoff.isoformat(), (*warmup, *points))
        return StockChartHistoryResult(
            stock_code=code,
            cutoff_date=cutoff.isoformat(),
            points=points,
            warmup_points=warmup,
            source_id=_SOURCE_ID,
            technical_source_id="sqlite.technical_indicators",
            source_identity_sha256=identity,
            data_as_of=points[-1].data_date if points else "",
            quality="unknown",
            available_at=None,
            freshness="unknown",
            historical_pit_eligible=False,
            limitations=(
                "daily_prices 未提供列級 available_at；可得時間未知，歷史 PIT 不合格。",
                "daily_prices 沒有列級品質／來源接受欄位；來源品質保持 unknown，僅另列 OHLC 欄位完整度。",
                "限量歷史讀取時暖機最多採 250 筆；缺值後由圖表重新暖機，有限歷史不保證 RSI/MACD 遞迴結果完全收斂。",
                "價格資料只供此圖表讀取結果；不回填或改寫保存研究結果、codec 或 hash。",
                "MA20／MA60 只投影同一 SQLite 讀取快照中價格日期相符的既有 technical_indicators 列，不新增計算；缺列或缺欄維持 None。",
                "technical_indicators 的 available_at 欄即使存在也只是原始欄值，未核可得時間語義，不構成 PIT 證據。",
                "未核驗交易日曆；資料庫沒有日期列不代表停牌或缺行情，UI 不應插入 0。",
                "資料庫數值欄為 SQLite REAL；以 Decimal(str(value)) 轉換，不推定超出來源精度。",
            ),
            comparison_index_status=comparison[0],
            comparison_index_dates=comparison[1],
            comparison_gap_dates=comparison[2],
            comparison_index_identity_sha256=stock_chart_comparison_index_identity_sha256(
                comparison[0], comparison[1], comparison[2],
                display_points[0].data_date if display_points else "",
                display_points[-1].data_date if display_points else "",
            ),
        )


def _pick(columns: list[str], *names: str) -> str | None:
    return next((name for name in names if name in columns), None)


def _read_comparison_index(
    connection: sqlite3.Connection,
    price_points: tuple[StockChartHistoryPoint, ...],
) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    """讀同一快照中的 TAIEX 日期列；僅作日期對照，不推論交易日。"""
    if not price_points:
        return "unavailable", (), ()
    columns = _sqlite_table_columns(connection, "market_indices")
    if not {"日期", "指數名稱", "收盤指數"}.issubset(columns):
        return "unavailable", (), ()
    first, last = price_points[0].data_date, price_points[-1].data_date
    sql = (
        'SELECT "日期" AS raw_date, "收盤指數" AS close_index FROM "market_indices" '
        'WHERE "指數名稱" = ? AND '
        f'{_date_key_expr(chr(34) + "日期" + chr(34))} BETWEEN ? AND ? '
        f'ORDER BY {_date_key_expr(chr(34) + "日期" + chr(34))}, "日期"'
    )
    rows = connection.execute(
        sql, ("TAIEX", first.replace("-", ""), last.replace("-", ""))
    ).fetchall()
    dates: set[str] = set()
    invalid = False
    for row in rows:
        value = _decimal(row["close_index"])
        day = _parse_date(row["raw_date"], allow_datetime=True)
        if value is not None and value > 0 and day is not None:
            dates.add(day.isoformat())
        else:
            invalid = True
    if not dates:
        return "empty", (), ()
    observed = tuple(sorted(dates))
    price_dates = {point.data_date for point in price_points}
    gaps = tuple(day for day in observed if day not in price_dates)
    status = "partial" if invalid else "observed"
    return status, observed, gaps


def stock_chart_comparison_index_identity_sha256(
    status: str, dates: tuple[str, ...], gaps: tuple[str, ...], first: str, last: str
) -> str:
    """以 canonical JSON 綁定 TAIEX、價格區間、狀態、觀測日期及缺價日期。

    `empty`／`unavailable` 仍產生穩定 SHA-256，日期與 gaps 均為空 tuple；
    status 及區間仍納入身份，因此兩者不會互相混淆。
    """
    return hashlib.sha256(_canonical_json({
        "schema": "stock-chart-comparison-index.v1",
        "source": "TAIEX",
        "range": [first, last],
        "status": status,
        "observed_dates": dates,
        "gap_dates": gaps,
    })).hexdigest()


def _sqlite_table_columns(connection: sqlite3.Connection, table_name: str) -> list[str]:
    return [str(row[1]) for row in connection.execute(f"PRAGMA table_info({_quote(table_name)})")]


def _parse_price_rows(stock_code: str, raw_rows: list[sqlite3.Row]) -> list[StockChartHistoryPoint]:
    points: list[StockChartHistoryPoint] = []
    seen_dates: set[str] = set()
    for row in reversed(raw_rows):
        day = _parse_date(row["raw_date"], allow_datetime=True)
        if day is None:
            raise StockChartHistoryReadError("invalid_source_date", "daily_prices 含無法解析的日期")
        day_text = day.isoformat()
        if day_text in seen_dates:
            raise StockChartHistoryReadError(
                "duplicate_source_date", f"daily_prices 同一股票日期重複：{day_text}"
            )
        seen_dates.add(day_text)
        open_price, high_price, low_price, close_price = (
            _decimal(normalize_grouped_numeric_text(row[key]))
            for key in ("open_price", "high_price", "low_price", "close_price")
        )
        volume = _integer(row["volume"])
        turnover = _decimal(row["turnover"])
        try:
            row_hash = stock_price_row_fingerprint_sha256(
                stock_code=stock_code,
                data_date=day_text,
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
                turnover=turnover,
            )
        except ValueError:
            row_hash = _row_identity_hash(
                stock_code, day_text, open_price, high_price, low_price,
                close_price, volume, turnover,
            )
        missing = sum(value is None for value in (open_price, high_price, low_price, close_price))
        points.append(
            StockChartHistoryPoint(
                data_date=day_text,
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
                turnover=turnover,
                source_id=_SOURCE_ID,
                row_identity_sha256=row_hash,
                quality="unknown",
                ohlc_completeness=(
                    "complete" if missing == 0 else "missing" if missing == 4 else "partial"
                ),
            )
        )
    return points


def _read_technical_rows(
    connection: sqlite3.Connection,
    stock_code: str,
    cutoff: date,
    price_points: tuple[StockChartHistoryPoint, ...],
) -> dict[str, _TechnicalFields]:
    if not price_points:
        return {}
    columns = _sqlite_table_columns(connection, "technical_indicators")
    if not columns:
        return {}
    date_col = _pick(columns, "日期", "Date")
    code_col = _pick(columns, "證券代號", "stock_code", "Code")
    if date_col is None or code_col is None:
        return {}
    ma20_col, ma60_col = _pick(columns, "MA20"), _pick(columns, "MA60")
    available_col = _pick(columns, "available_at", "available_date")
    date_sql, code_sql = _quote(date_col), _quote(code_col)
    date_key = _date_key_expr(date_sql)
    selections = (
        f"{date_sql} AS data_date",
        f"{_quote(ma20_col)} AS ma20" if ma20_col else 'NULL AS "ma20"',
        f"{_quote(ma60_col)} AS ma60" if ma60_col else 'NULL AS "ma60"',
        f"{_quote(available_col)} AS available_at" if available_col else 'NULL AS "available_at"',
    )
    dates = tuple(point.data_date.replace("-", "") for point in price_points)
    result: dict[str, _TechnicalFields] = {}
    for offset in range(0, len(dates), 400):
        batch = dates[offset:offset + 400]
        placeholders = ", ".join("?" for _ in batch)
        sql = (
            f"SELECT {', '.join(selections)} FROM technical_indicators "
            f"WHERE {code_sql} = ? AND {date_key} <= ? "
            f"AND {date_key} IN ({placeholders}) ORDER BY {date_key}"
        )
        for row in connection.execute(
            sql, (stock_code, cutoff.strftime("%Y%m%d"), *batch)
        ).fetchall():
            day = _parse_date(row["data_date"], allow_datetime=True)
            if day is None:
                continue
            data_date = day.isoformat()
            if data_date in result:
                raise StockChartHistoryReadError(
                    "duplicate_technical_date", f"technical_indicators 同一股票日期重複：{data_date}"
                )
            ma20, ma60 = _decimal(row["ma20"]), _decimal(row["ma60"])
            available_at = str(row["available_at"] or "").strip()
            row_hash = stock_technical_history_row_fingerprint_sha256(
                stock_code=stock_code,
                source_id="sqlite.technical_indicators",
                data_date=data_date,
                ma20=ma20,
                ma60=ma60,
                available_at=available_at,
            )
            result[data_date] = {
                "ma20": ma20,
                "ma60": ma60,
                "technical_source_id": "sqlite.technical_indicators",
                "technical_row_identity_sha256": row_hash,
                "technical_available_at_raw": available_at,
            }
    return result


def _quote(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _date_key_expr(quoted_column: str) -> str:
    return f"substr(replace(replace(CAST({quoted_column} AS TEXT), '-', ''), '/', ''), 1, 8)"


def _parse_date(value: object, *, allow_datetime: bool = False) -> date | None:
    if isinstance(value, datetime):
        return value.date() if allow_datetime else None
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    try:
        if re.fullmatch(r"\d{8}", text):
            return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text)
        if re.fullmatch(r"\d{4}/\d{2}/\d{2}", text):
            return date(int(text[:4]), int(text[5:7]), int(text[8:10]))
        if allow_datetime and re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T].+", text):
            return datetime.fromisoformat(text).date()
    except ValueError:
        return None
    return None


def _decimal(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _integer(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    if not parsed.is_finite() or parsed != parsed.to_integral_value():
        return None
    return int(parsed)


def _row_identity_hash(
    code: str,
    day: str,
    open_price: Decimal | None,
    high_price: Decimal | None,
    low_price: Decimal | None,
    close_price: Decimal | None,
    volume: int | None,
    turnover: Decimal | None,
) -> str:
    payload = {
        "schema": "stock-chart-history-row.v1",
        "stock_code": code,
        "data_date": day,
        "open_price": _decimal_text(open_price),
        "high_price": _decimal_text(high_price),
        "low_price": _decimal_text(low_price),
        "close_price": _decimal_text(close_price),
        "volume": volume,
        "turnover": _decimal_text(turnover),
    }
    return hashlib.sha256(_canonical_json(payload)).hexdigest()


def _source_identity(
    code: str, cutoff: str, points: tuple[StockChartHistoryPoint, ...]
) -> str:
    return hashlib.sha256(
        _canonical_json(
            {
                "schema": "stock-chart-history-source.v1",
                "source_id": _SOURCE_ID,
                "stock_code": code,
                "cutoff_date": cutoff,
                "rows": [
                    [
                        point.data_date,
                        point.row_identity_sha256,
                        point.ohlc_completeness,
                        point.technical_source_id or "unknown",
                        point.technical_row_identity_sha256 or "unknown",
                    ]
                    for point in points
                ],
                "available_at": None,
                "historical_pit_eligible": False,
            }
        )
    ).hexdigest()


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return "0" if value == 0 else format(value.normalize(), "f")


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
