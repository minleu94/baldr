"""逐股技術指標 CSV 的保守快速日期讀取。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional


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
    except (OSError, UnicodeError, ValueError, TypeError):
        return False, None
