"""檢查個股指標 CSV 與 SQLite 的增量恢復邊界。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from app_module.sqlite_read_only import ReadOnlySQLiteManager
from app_module.technical_indicator_csv_dates import read_simple_latest_date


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
        import pandas as pd
        from analysis_module.technical_analysis.technical_date_support import (
            safe_convert_technical_dates,
        )

        frame = pd.read_csv(
            csv_path,
            encoding="utf-8-sig",
            usecols=["日期"],
            dtype={"日期": str},
            on_bad_lines="skip",
            engine="python",
        )
        parsed = pd.to_datetime(
            safe_convert_technical_dates(frame["日期"]), errors="coerce"
        )
        parsed = parsed[pd.notna(parsed)]
        latest = None if parsed.empty else parsed.max().strftime("%Y-%m-%d")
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

    before = db_path.stat()
    with ReadOnlySQLiteManager(db_path).connect() as connection:
        row = connection.execute(
            'SELECT 1 FROM technical_indicators '
            'WHERE "證券代號" = ? AND "日期" IN (?, ?, ?) LIMIT 1',
            (
                stock_code,
                parsed.strftime("%Y%m%d"),
                parsed.isoformat(),
                parsed.strftime("%Y/%m/%d"),
            ),
        ).fetchone()
        if row is None:
            dates = connection.execute(
                'SELECT "日期" FROM technical_indicators WHERE "證券代號" = ?',
                (stock_code,),
            ).fetchall()
            if dates:
                import pandas as pd
                from analysis_module.technical_analysis.technical_date_support import (
                    safe_convert_technical_dates,
                )

                normalized = safe_convert_technical_dates(
                    pd.Series([item[0] for item in dates])
                )
                row = True if normalized.eq(latest_date).any() else None
    after = db_path.stat()
    if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
        raise RuntimeError("技術指標資料庫身分在讀取期間改變")
    return row is not None
