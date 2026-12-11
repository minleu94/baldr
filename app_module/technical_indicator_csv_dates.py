"""逐股技術指標 CSV 的保守快速日期讀取。"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryFile
from typing import BinaryIO, Optional, cast


_MAX_FAST_CSV_BYTES = 8 * 1024 * 1024


def read_simple_latest_date(path: Path) -> tuple[bool, Optional[str]]:
    """僅對完整且無引號的標準日期 CSV 快速取最新日期。

    回傳第一項為 False 表示呼叫端須使用既有 CSV 解析器；這包含大型檔、
    混合日期、引號、欄數不符、編碼或讀取錯誤。保留原解析器對這些檔案
    的例外與容錯語意。
    """
    try:
        with path.open("rb") as stream:
            data = stream.read(_MAX_FAST_CSV_BYTES + 1)
        return _parse_simple_latest_date(data)
    except (OSError, UnicodeError, ValueError, TypeError):
        return False, None


def _parse_simple_latest_date(data: bytes) -> tuple[bool, Optional[str]]:
    """從同一份 CSV bytes 快速解析標準日期。"""
    try:
        if len(data) > _MAX_FAST_CSV_BYTES:
            return False, None
        text = data.decode("utf-8-sig")
        if '"' in text or "\x00" in text:
            return False, None
        lines = text.split("\n")
        if lines and not lines[-1]:
            lines.pop()
        if not lines:
            return False, None
        header_line = lines.pop(0).removesuffix("\r")
        if "\r" in header_line:
            return False, None
        header = header_line.split(",")
        if header[0] != "日期" or header.count("日期") != 1:
            return False, None

        dates: list[str] = []
        for line in lines:
            line = line.removesuffix("\r")
            if "\r" in line or line.count(",") != len(header) - 1:
                return False, None
            value = line[:10]
            digits = value[:4] + value[5:7] + value[8:]
            if (
                len(value) != 10
                or line[10:11] != ","
                or value[4:5] != "-"
                or value[7:8] != "-"
                or not digits.isascii()
                or not digits.isdigit()
            ):
                return False, None
            dates.append(value)

        if not dates:
            return False, None
        import pandas as pd

        parsed = pd.to_datetime(pd.Series(dates), errors="coerce")
        parsed = parsed[pd.notna(parsed)]
        if parsed.empty:
            return True, None
        return True, parsed.max().strftime("%Y-%m-%d")
    except (UnicodeError, ValueError, TypeError):
        return False, None


def read_latest_calendar_date(source: Path | BinaryIO) -> str | None:
    """保留恢復核對所用的日期字串語意。"""
    import pandas as pd
    from analysis_module.technical_analysis.technical_date_support import (
        safe_convert_technical_dates,
    )

    frame = pd.read_csv(
        source,
        encoding="utf-8-sig",
        usecols=["日期"],
        dtype={"日期": str},
        on_bad_lines="skip",
        engine="python",
    )
    parsed = pd.to_datetime(
        safe_convert_technical_dates(frame["日期"]), errors="coerce"
    ).dropna()
    return None if parsed.empty else parsed.max().strftime("%Y-%m-%d")


def _read_dates_from_csv_snapshot(snapshot: BinaryIO) -> tuple[str | None, str | None]:
    import pandas as pd

    # 舊增量截止日使用 pandas 的型別推斷，恢復核對使用明確的日曆日期。
    frame = pd.read_csv(
        snapshot, encoding="utf-8-sig", usecols=["日期"], on_bad_lines="skip", engine="python",
    )
    dates = pd.to_datetime(frame["日期"], errors="coerce").dropna()
    if dates.empty:
        return None, None
    snapshot.seek(0)
    return dates.max().strftime("%Y-%m-%d"), read_latest_calendar_date(snapshot)


def read_technical_csv_dates(path: Path) -> tuple[str | None, str | None]:
    """從單次原檔讀取取得增量截止日與 SQLite 核對日。"""
    with path.open("rb") as stream:
        data = stream.read(_MAX_FAST_CSV_BYTES + 1)
        handled, latest = _parse_simple_latest_date(data)
        if handled:
            return latest, latest
        if len(data) <= _MAX_FAST_CSV_BYTES:
            return _read_dates_from_csv_snapshot(BytesIO(data))

        # 大檔將同一份內容寫入暫存，兩種相容解析共用內容且限制記憶體。
        with TemporaryFile(mode="w+b") as snapshot:
            snapshot.write(data)
            copyfileobj(stream, snapshot)
            snapshot.seek(0)
            return _read_dates_from_csv_snapshot(cast(BinaryIO, snapshot))
