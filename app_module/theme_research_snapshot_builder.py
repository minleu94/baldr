"""從唯讀行情資料庫與題材對應表封裝 baldr.theme_research_snapshot.v1 快照。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from app_module.price_change_direction import change_sign_columns
from app_module.theme_research_snapshot import (
    ThemeResearchSnapshot,
    read_theme_research_snapshot,
)
from decision_module.industry_theme_map import IndustryThemeMapService

_TAIPEI_TZ = timezone(timedelta(hours=8))
_DEFAULT_PURPOSE = "自選本機目前研究；來源用途/時鐘未正式接受；非歷史PIT"
_BASE_PRICE_COLUMNS = ("證券代號", "日期", "收盤價", "漲跌價差", "成交金額", "成交股數")


@dataclass(frozen=True, slots=True)
class ThemeSnapshotBuildResult:
    """一次快照封裝結果與基本統計。"""

    snapshot_dir: Path
    manifest_path: Path
    data_date: date
    saved_completed_at: datetime
    available_at: datetime
    price_row_count: int
    mapping_row_count: int
    identity_sha256: str


def _normalize_iso_date(raw: str) -> date:
    text = raw.strip()
    if len(text) == 8 and text.isdigit():
        return date.fromisoformat(f"{text[:4]}-{text[4:6]}-{text[6:8]}")
    return date.fromisoformat(text)


def _resolve_latest_price_date(db_path: Path) -> date:
    resolved = db_path.resolve(strict=True)
    connection = sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        connection.execute("PRAGMA query_only=ON")
        row = connection.execute('SELECT MAX("日期") FROM "daily_prices"').fetchone()
    finally:
        connection.close()
    if not row or not row[0]:
        raise ValueError("daily_prices 沒有可用的行情日期")
    return _normalize_iso_date(str(row[0]))


def _round_up_taipei_hour(completed_at: datetime) -> datetime:
    local = completed_at.astimezone(_TAIPEI_TZ)
    rounded = local.replace(minute=0, second=0, microsecond=0)
    if rounded < local:
        rounded += timedelta(hours=1)
    return rounded


def _build_prices_slice(source_db: Path, target_db: Path, target_date: date) -> int:
    """從唯讀來源資料庫切出單日行情至無旁檔的封存 SQLite。"""

    resolved_src = source_db.resolve(strict=True)
    date_keys = (target_date.isoformat(), target_date.strftime("%Y%m%d"))

    src_conn = sqlite3.connect(resolved_src.as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        src_conn.execute("PRAGMA query_only=ON")
        existing_cols = tuple(
            str(row[1])
            for row in src_conn.execute('PRAGMA table_info("daily_prices")').fetchall()
        )
        missing = [col for col in ("證券代號", "日期", "收盤價") if col not in existing_cols]
        if missing:
            raise ValueError(f"來源 daily_prices 缺少必要欄位：{', '.join(missing)}")

        signs = change_sign_columns(tuple(sorted(existing_cols)))
        selected_cols = tuple(
            col for col in (*_BASE_PRICE_COLUMNS, *signs) if col in existing_cols
        )
        col_list = ", ".join(f'"{col}"' for col in selected_cols)
        rows = src_conn.execute(
            f'SELECT {col_list} FROM "daily_prices" WHERE "日期" IN (?, ?)',
            date_keys,
        ).fetchall()
    finally:
        src_conn.close()

    if not rows:
        raise ValueError(f"來源 daily_prices 在 {target_date.isoformat()} 沒有資料")

    if target_db.exists():
        target_db.unlink()

    dst_conn = sqlite3.connect(str(target_db))
    try:
        dst_conn.execute("PRAGMA journal_mode=DELETE")
        col_defs = ", ".join(f'"{col}" TEXT' for col in selected_cols)
        dst_conn.execute(f'CREATE TABLE daily_prices ({col_defs})')
        placeholders = ", ".join("?" for _ in selected_cols)
        dst_conn.executemany(
            f'INSERT INTO daily_prices ({col_list}) VALUES ({placeholders})',
            [
                tuple(None if val is None else str(val) for val in row)
                for row in rows
            ],
        )
        dst_conn.commit()
    finally:
        dst_conn.close()

    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(str(target_db) + suffix)
        if sidecar.exists():
            sidecar.unlink()

    return len(rows)


def build_theme_research_snapshot(
    *,
    db_path: Path,
    mapping_csv: Path,
    catalog_root: Path,
    data_date: date | None = None,
    saved_completed_at: datetime | None = None,
    overwrite: bool = False,
) -> ThemeSnapshotBuildResult:
    """建立並驗證 baldr.theme_research_snapshot.v1 快照目錄。"""

    resolved_db = db_path.resolve(strict=True)
    resolved_mapping = mapping_csv.resolve(strict=True)
    if not resolved_mapping.is_file():
        raise ValueError(f"找不到題材對應 CSV：{resolved_mapping}")

    mapping_rows = IndustryThemeMapService._read_mapping_csv(resolved_mapping)
    if not mapping_rows:
        raise ValueError("題材對應 CSV 沒有有效資料列")

    target_date = data_date if data_date is not None else _resolve_latest_price_date(resolved_db)
    completed = (
        saved_completed_at.astimezone(_TAIPEI_TZ)
        if saved_completed_at is not None
        else datetime.now(_TAIPEI_TZ)
    )
    if completed.tzinfo is None or completed.utcoffset() is None:
        raise ValueError("saved_completed_at 必須包含時區")
    available_at = _round_up_taipei_hour(completed)

    catalog_root.mkdir(parents=True, exist_ok=True)
    resolved_root = catalog_root.resolve(strict=True)
    snapshot_name = f"theme_{target_date.strftime('%Y%m%d')}"
    final_dir = resolved_root / snapshot_name
    if final_dir.exists() and not overwrite:
        raise FileExistsError(f"快照目錄已存在（未指定 overwrite）：{final_dir}")

    with TemporaryDirectory(prefix=f".staging_{snapshot_name}_", dir=resolved_root) as tmp_dir:
        staging = Path(tmp_dir) / snapshot_name
        staging.mkdir()
        staged_mapping = staging / "mapping.csv"
        staged_prices = staging / "prices.sqlite"
        staged_manifest = staging / "manifest.json"

        shutil.copy2(resolved_mapping, staged_mapping)
        price_count = _build_prices_slice(resolved_db, staged_prices, target_date)

        mapping_sha = sha256(staged_mapping.read_bytes()).hexdigest()
        prices_sha = sha256(staged_prices.read_bytes()).hexdigest()

        manifest = {
            "schema": "baldr.theme_research_snapshot.v1",
            "data_date": target_date.isoformat(),
            "saved_completed_at": completed.isoformat(),
            "mapping": {"path": "mapping.csv", "sha256": mapping_sha},
            "prices": {"path": "prices.sqlite", "sha256": prices_sha},
            "purpose": _DEFAULT_PURPOSE,
        }
        staged_manifest.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        verified: ThemeResearchSnapshot = read_theme_research_snapshot(
            staged_manifest,
            known_at=available_at,
        )

        if final_dir.exists():
            shutil.rmtree(final_dir)
        staging.replace(final_dir)

    final_manifest = final_dir / "manifest.json"
    return ThemeSnapshotBuildResult(
        snapshot_dir=final_dir,
        manifest_path=final_manifest,
        data_date=target_date,
        saved_completed_at=completed,
        available_at=available_at,
        price_row_count=price_count,
        mapping_row_count=len(mapping_rows),
        identity_sha256=verified.identity_sha256,
    )
