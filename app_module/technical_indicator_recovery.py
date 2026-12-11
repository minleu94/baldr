"""檢查個股指標 CSV 與 SQLite 的增量恢復邊界。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
import sqlite3

from app_module.sqlite_read_only import ReadOnlySQLiteManager
from app_module.technical_indicator_csv_dates import read_latest_calendar_date, read_simple_latest_date


def csv_file_identity(csv_path: Path) -> tuple[int, int, int, int] | None:
    """取得檔案身分；真正不存在時回傳 None，其他讀取錯誤由呼叫端處理。"""
    try:
        info = csv_path.stat()
    except FileNotFoundError:
        return None
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def read_csv_latest_calendar_date(csv_path: Path) -> str:
    """以明確日期語意讀取 CSV 最新日，供 SQLite 核對使用。"""
    before = csv_path.stat()
    handled, latest = read_simple_latest_date(csv_path)
    if not handled:
        latest = read_latest_calendar_date(csv_path)
    after = csv_path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns
    ):
        raise RuntimeError("技術指標 CSV 在讀取期間改變")
    if latest is None:
        raise ValueError("技術指標 CSV 沒有可核對的日期")
    return latest


def has_sqlite_technical_date(db_path: Path, stock_code: str, latest_date: str) -> bool:
    """唯讀核對該股 CSV 的最新日是否已有 SQLite 技術指標列。"""
    parsed = date.fromisoformat(latest_date)
    if parsed.isoformat() != latest_date or not stock_code:
        raise ValueError("技術指標最新日期或股票代號無效")

    with technical_date_reader(db_path) as contains:
        return contains(stock_code, parsed)


@contextmanager
def technical_date_reader(db_path: Path) -> Iterator[Callable[[str, date], bool]]:
    """同一批核對共用唯讀連線，每次查詢維持資料庫身分檢查。"""
    initial = db_path.stat()

    def assert_same_database() -> None:
        current = db_path.stat()
        if (initial.st_dev, initial.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("技術指標資料庫身分在讀取期間改變")

    with ReadOnlySQLiteManager(db_path).connect() as connection:
        def contains(stock_code: str, day: date) -> bool:
            assert_same_database()
            found = _sqlite_contains_date(connection, stock_code, day)
            assert_same_database()
            return found

        yield contains


def _sqlite_contains_date(connection: sqlite3.Connection, stock_code: str, day: date) -> bool:
    latest_date = day.isoformat()
    row = connection.execute(
        'SELECT 1 FROM technical_indicators '
        'WHERE "證券代號" = ? AND "日期" IN (?, ?, ?) LIMIT 1',
        (stock_code, day.strftime("%Y%m%d"), latest_date, day.strftime("%Y/%m/%d")),
    ).fetchone()
    if row is not None:
        return True
    dates = connection.execute(
        'SELECT "日期" FROM technical_indicators WHERE "證券代號" = ?',
        (stock_code,),
    ).fetchall()
    if not dates:
        return False

    import pandas as pd
    from analysis_module.technical_analysis.technical_date_support import (
        safe_convert_technical_dates,
    )

    normalized = safe_convert_technical_dates(pd.Series([item[0] for item in dates]))
    return bool(normalized.eq(latest_date).any())
