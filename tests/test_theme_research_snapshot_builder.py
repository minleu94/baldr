"""驗證 theme_research_snapshot_builder 的封裝與目錄讀取契約。"""

from __future__ import annotations

import csv
from dataclasses import fields
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import pytest

from app_module.theme_research_snapshot_builder import build_theme_research_snapshot
from app_module.theme_snapshot_catalog import list_theme_research_snapshots
from decision_module.industry_theme_map import ThemeMappingRow

_TAIPEI = timezone(timedelta(hours=8))


def _write_test_mapping(path: Path) -> None:
    field_names = [f.name for f in fields(ThemeMappingRow)]
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=field_names)
        writer.writeheader()
        for stock_id, stock_name in (("2330", "台積電"), ("2317", "鴻海")):
            row = {name: "" for name in field_names}
            row.update({
                "snapshot_date": "2026-10-16",
                "available_date": "2026-10-16",
                "stock_id": stock_id,
                "stock_name": stock_name,
                "market_type": "twse",
                "chain_name": "半導體",
                "theme_name": "晶圓代工",
            })
            writer.writerow(row)


def _write_test_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.execute(
            'CREATE TABLE daily_prices ("證券代號" TEXT, "日期" TEXT, "收盤價" TEXT, '
            '"漲跌價差" TEXT, "成交金額" TEXT, "成交股數" TEXT, "漲跌(+/-)" TEXT, '
            '"漲跌" TEXT, "涨跌" TEXT)'
        )
        conn.executemany(
            'INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [
                ("2330", "20261207", "1050.0", "10.0", "5000000000", "5000000", "+", "+", "+"),
                ("2317", "20261207", "200.0", "2.0", "1000000000", "5000000", "+", "+", "+"),
                ("2330", "20261206", "1040.0", "5.0", "4000000000", "4000000", "+", "+", "+"),
            ],
        )
        conn.commit()
    finally:
        conn.close()


def test_build_theme_research_snapshot_creates_catalog_readable_package(tmp_path: Path) -> None:
    db_path = tmp_path / "twstock.db"
    mapping_csv = tmp_path / "mapping.csv"
    catalog_root = tmp_path / "theme_research_snapshots"
    _write_test_db(db_path)
    _write_test_mapping(mapping_csv)

    completed_at = datetime(2026, 12, 8, 9, 15, 0, tzinfo=_TAIPEI)
    result = build_theme_research_snapshot(
        db_path=db_path,
        mapping_csv=mapping_csv,
        catalog_root=catalog_root,
        saved_completed_at=completed_at,
    )

    assert result.data_date == date(2026, 12, 7)
    assert result.available_at == datetime(2026, 12, 8, 10, 0, 0, tzinfo=_TAIPEI)
    assert result.price_row_count == 2
    assert result.mapping_row_count == 2
    assert result.manifest_path.is_file()

    catalog = list_theme_research_snapshots(
        catalog_root,
        known_at=datetime(2026, 12, 8, 10, 0, 0, tzinfo=_TAIPEI),
    )
    assert len(catalog.entries) == 1
    assert catalog.entries[0].data_date == date(2026, 12, 7)
    assert catalog.entries[0].identity_sha256 == result.identity_sha256
    assert catalog.rejections == ()


def test_build_theme_research_snapshot_overwrite_and_missing_date(tmp_path: Path) -> None:
    db_path = tmp_path / "twstock.db"
    mapping_csv = tmp_path / "mapping.csv"
    catalog_root = tmp_path / "theme_research_snapshots"
    _write_test_db(db_path)
    _write_test_mapping(mapping_csv)

    completed_at = datetime(2026, 12, 8, 9, 0, 0, tzinfo=_TAIPEI)
    build_theme_research_snapshot(
        db_path=db_path,
        mapping_csv=mapping_csv,
        catalog_root=catalog_root,
        data_date=date(2026, 12, 7),
        saved_completed_at=completed_at,
    )

    with pytest.raises(FileExistsError):
        build_theme_research_snapshot(
            db_path=db_path,
            mapping_csv=mapping_csv,
            catalog_root=catalog_root,
            data_date=date(2026, 12, 7),
            saved_completed_at=completed_at,
        )

    overwritten = build_theme_research_snapshot(
        db_path=db_path,
        mapping_csv=mapping_csv,
        catalog_root=catalog_root,
        data_date=date(2026, 12, 7),
        saved_completed_at=completed_at,
        overwrite=True,
    )
    assert overwritten.manifest_path.is_file()

    with pytest.raises(ValueError, match="沒有資料"):
        build_theme_research_snapshot(
            db_path=db_path,
            mapping_csv=mapping_csv,
            catalog_root=catalog_root,
            data_date=date(2026, 12, 1),
            saved_completed_at=completed_at,
        )
