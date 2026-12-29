"""唯讀 SQLite 日價 OHLC 非空覆蓋稽核。"""

from typing import Any, Dict
from app_module.sqlite_read_only import ReadOnlySQLiteManager


def check_daily_prices_ohlc_completeness(*, use_sqlite, database_exists, status_manager,
                                         annotate, first_column, quote_identifier, now) -> Dict[str, Any]:
    """手動唯讀盤點 SQLite daily_prices 全表 OHLC 欄位非 NULL 覆蓋。

    此檢查會掃描整張表，刻意不併入輕量 overview 或 freshness receipt。
    統計只代表欄位非 NULL，不驗證價格數值有效性、來源資格或市場覆蓋。
    """
    field_candidates = {
        "open": ("開盤價", "Open", "open", "open_price"),
        "high": ("最高價", "High", "high", "high_price"),
        "low": ("最低價", "Low", "low", "low_price"),
        "close": ("收盤價", "Close", "close", "close_price"),
    }
    payload: Dict[str, Any] = {
        "status": "unknown",
        "scope": "all_existing_rows_in_sqlite_daily_prices",
        "checked_at": now(),
        "latest_date": None,
        "total_records": None,
        "complete_records": None,
        "partial_records": None,
        "all_ohlc_null_records": None,
        "missing_field_counts": {field: None for field in field_candidates},
        "basis": "non_null_presence_only",
        "read_only": True,
    }
    if not use_sqlite:
        payload["reason"] = "目前未啟用 SQLite；此檢查不會改讀大型 CSV。"
        return payload
    if not database_exists():
        payload["reason"] = "SQLite 資料庫不存在；未執行 OHLC 掃描。"
        return payload

    db: ReadOnlySQLiteManager | None = None
    try:
        db = status_manager()
        columns = db.get_table_columns("daily_prices")
        if not columns:
            payload["reason"] = "SQLite 缺少 daily_prices 資料表。"
            return annotate(payload, db)

        resolved_columns = {
            field: first_column(columns, list(candidates))
            for field, candidates in field_candidates.items()
        }
        missing_schema = [
            field for field, column in resolved_columns.items() if column is None
        ]
        if missing_schema:
            payload["reason"] = (
                "daily_prices 缺少必要 OHLC 欄位：" + ", ".join(missing_schema)
            )
            return annotate(payload, db)

        quoted = {
            field: quote_identifier(str(column))
            for field, column in resolved_columns.items()
        }
        date_column = first_column(
            columns,
            ["日期", "date", "Date", "trade_date", "trading_date"],
        )
        select_parts = ["COUNT(*) AS total_rows"]
        if date_column is not None:
            select_parts.append(
                f"MAX({quote_identifier(date_column)}) AS latest_date"
            )
        for field, column_sql in quoted.items():
            select_parts.append(
                f"SUM(CASE WHEN {column_sql} IS NULL THEN 1 ELSE 0 END) "
                f"AS missing_{field}"
            )
        all_present = " AND ".join(
            f"{column_sql} IS NOT NULL" for column_sql in quoted.values()
        )
        all_null = " AND ".join(
            f"{column_sql} IS NULL" for column_sql in quoted.values()
        )
        select_parts.extend(
            (
                f"SUM(CASE WHEN {all_present} THEN 1 ELSE 0 END) AS complete_rows",
                f"SUM(CASE WHEN {all_null} THEN 1 ELSE 0 END) AS all_ohlc_null_rows",
            )
        )
        query = (
            "SELECT " + ", ".join(select_parts)
            + ' FROM "daily_prices"'
        )
        frame = db.execute_query(query)
        if frame.empty:
            payload["reason"] = "OHLC 彙總查詢沒有回傳結果。"
            return annotate(payload, db)

        row = frame.iloc[0]
        total_rows = int(row["total_rows"])
        if total_rows < 0:
            payload["reason"] = "OHLC 彙總回傳無效的總列數。"
            return annotate(payload, db)
        if date_column is not None:
            latest_value = row.get("latest_date")
            if latest_value is not None:
                from pandas import isna

                if not isna(latest_value):
                    latest_date = str(latest_value)
                    if len(latest_date) == 8 and latest_date.isdigit():
                        latest_date = (
                            f"{latest_date[:4]}-{latest_date[4:6]}-"
                            f"{latest_date[6:]}"
                        )
                    payload["latest_date"] = latest_date

        if total_rows == 0:
            payload.update(
                status="empty",
                total_records=0,
                complete_records=0,
                partial_records=0,
                all_ohlc_null_records=0,
                missing_field_counts={field: 0 for field in field_candidates},
                reason="daily_prices 是空表；沒有可計算的 OHLC 列。",
            )
            return annotate(payload, db)

        complete_rows = int(row["complete_rows"])
        all_null_rows = int(row["all_ohlc_null_rows"])
        partial_rows = total_rows - complete_rows - all_null_rows
        missing_counts = {
            field: int(row[f"missing_{field}"]) for field in field_candidates
        }
        if (
            min(complete_rows, all_null_rows, partial_rows, *missing_counts.values()) < 0
            or complete_rows + partial_rows + all_null_rows != total_rows
            or any(count > total_rows for count in missing_counts.values())
        ):
            payload["reason"] = "OHLC 彙總計數不一致；保留 unknown。"
            return annotate(payload, db)

        status = (
            "all_null"
            if all_null_rows == total_rows
            else "complete"
            if complete_rows == total_rows
            else "partial"
        )
        payload.update(
            status=status,
            total_records=total_rows,
            complete_records=complete_rows,
            partial_records=partial_rows,
            all_ohlc_null_records=all_null_rows,
            missing_field_counts=missing_counts,
            reason=(
                "只檢查 OHLC 欄位是否為非 NULL；不代表值有效、來源採認或市場覆蓋。"
            ),
        )
        return annotate(payload, db)
    except Exception as exc:
        payload["reason"] = f"OHLC 彙總查詢失敗：{type(exc).__name__}。"
        return annotate(payload, db) if db is not None else payload
