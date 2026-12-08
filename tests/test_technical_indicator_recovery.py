"""SQLite 技術指標日期的唯讀恢復檢查。"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from app_module.technical_indicator_recovery import (
    has_sqlite_technical_date,
    read_csv_latest_calendar_date,
)


@pytest.mark.parametrize(
    "stored_date",
    ["20261204", "2026-12-04", "2026/12/04", "2026-12-04 15:00:00", "20261204.0"],
)
def test_readback_accepts_supported_dates_for_the_same_stock(
    tmp_path: Path, stored_date: str
) -> None:
    path = tmp_path / "db.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute(
            'CREATE TABLE technical_indicators ("證券代號" TEXT, "日期" TEXT, '
            'PRIMARY KEY ("證券代號", "日期"))'
        )
        connection.execute(
            'INSERT INTO technical_indicators ("證券代號", "日期") VALUES (?, ?)',
            ("0050", stored_date),
        )
    before = hashlib.sha256(path.read_bytes()).hexdigest()

    assert has_sqlite_technical_date(path, "0050", "2026-12-04") is True
    assert has_sqlite_technical_date(path, "2330", "2026-12-04") is False
    assert has_sqlite_technical_date(path, "0050", "2026-12-03") is False
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_readback_rejects_invalid_date_and_missing_database(tmp_path: Path) -> None:
    path = tmp_path / "missing.sqlite"
    with pytest.raises(ValueError):
        has_sqlite_technical_date(path, "2330", "20261204")
    with pytest.raises(FileNotFoundError):
        has_sqlite_technical_date(path, "2330", "2026-12-04")
    assert not path.exists()


@pytest.mark.parametrize(
    "body",
    [
        "日期,代號\n2026-12-03,2330\n2026-12-04,2330\n",
        "日期,代號\n20261203,2330\n20261204,2330\n",
        '日期,名稱\n"2026/12/03","逗號,名稱"\n"2026/12/04",其他\n',
        "日期,代號\n2026-12-03 15:00:00,2330\n20261204,2330\n",
    ],
)
def test_csv_readback_uses_calendar_dates_for_mixed_encodings(tmp_path: Path, body: str) -> None:
    path = tmp_path / "stock.csv"
    path.write_text(body, encoding="utf-8-sig")
    assert read_csv_latest_calendar_date(path) == "2026-12-04"
