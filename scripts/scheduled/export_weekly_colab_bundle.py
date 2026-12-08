"""唯讀預檢 H6d 週資料包；來源證據閉合前不產生或同步資料包。"""
from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Sequence


ROOT = Path(__file__).resolve().parents[2]
TAIPEI = timezone(timedelta(hours=8))
SCHEMA_VERSION = "h6d-weekly-export-preflight.v1"
SNAPSHOT_SCHEMA = "h6d-daily-screener.v1"
MAX_SNAPSHOT_BYTES = 4 * 1024 * 1024


def _configured_paths() -> tuple[Path, Path, Path]:
    """只解析既有設定；不實例化會建立資料夾和日誌的 TWStockConfig。"""
    data_root = Path(os.environ.get("DATA_ROOT", "F:/Min/Python/Project/FA_Data"))
    output_root = Path(os.environ.get("OUTPUT_ROOT", "F:/Min/Python/Project/FA_Data/output"))
    if os.environ.get("PROFILE", "prod") == "test":
        data_root = data_root / "_test"
        output_root = output_root / "_test"
    sync_root = Path(os.environ.get("BALDR_COLAB_SYNC_DIR") or ROOT / "output" / "colab_sync")
    return (
        data_root / "sqlite" / "twstock.db",
        output_root / "scheduled" / "h6d_daily_screener" / "snapshots",
        sync_root / "inbox",
    )


def _load_snapshots(directory: Path) -> tuple[list[dict[str, Any]], list[str]]:
    snapshots: list[dict[str, Any]] = []
    errors: list[str] = []
    if not directory.is_dir():
        return snapshots, ["snapshot_directory_missing"]
    for path in sorted(directory.glob("h6d_*.json")):
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_SNAPSHOT_BYTES:
                raise ValueError("invalid_snapshot_file")
            content = path.read_bytes()
            if len(content) > MAX_SNAPSHOT_BYTES:
                raise ValueError("snapshot_too_large")
            payload = json.loads(content)
            if not isinstance(payload, dict) or payload.get("schema_version") != SNAPSHOT_SCHEMA:
                raise ValueError("snapshot_schema_mismatch")
            decision = date.fromisoformat(payload["decision_date"])
            generated = datetime.fromisoformat(payload["generated_at"])
            if generated.utcoffset() is None:
                raise ValueError("snapshot_generation_time_missing_timezone")
            candidates = payload.get("candidates")
            if not isinstance(candidates, list) or payload.get("selected_count") != len(candidates):
                raise ValueError("snapshot_candidate_count_mismatch")
            snapshots.append({
                "filename": path.name,
                "sha256": hashlib.sha256(content).hexdigest(),
                "decision_date": decision.isoformat(),
                "generated_at": generated.isoformat(),
                "candidate_count": len(candidates),
            })
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            errors.append(f"{path.name}:{type(error).__name__}")
    return snapshots, errors


def _table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    # 表名由程式固定，不接受外部輸入。
    return {str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")')}


def inspect_sources(db_path: Path, snapshots_dir: Path, inbox: Path) -> dict[str, Any]:
    """檢查資料身分與日期成熟度；不計算特徵、標籤或績效。"""
    snapshots, errors = _load_snapshots(snapshots_dir)
    by_date: dict[str, int] = {}
    for snapshot in snapshots:
        key = str(snapshot["decision_date"])
        by_date[key] = by_date.get(key, 0) + 1
    duplicates = sorted(key for key, count in by_date.items() if count > 1)
    database: dict[str, Any] = {"opened_read_only": False}
    maturity: list[dict[str, Any]] = []
    try:
        uri = db_path.resolve(strict=True).as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=10) as connection:
            connection.execute("PRAGMA query_only=ON")
            database["opened_read_only"] = True
            database["query_only"] = connection.execute("PRAGMA query_only").fetchone()[0] == 1
            tables = {
                name: _table_columns(connection, name)
                for name in ("daily_prices", "market_indices", "fundamental_monthly_revenues")
            }
            database["tables"] = {name: bool(columns) for name, columns in tables.items()}
            database["price_has_available_at"] = "available_at" in tables["daily_prices"]
            database["price_has_source_version"] = "source_version" in tables["daily_prices"]
            database["market_has_available_at"] = "available_at" in tables["market_indices"]
            database["market_has_source_version"] = "source_version" in tables["market_indices"]
            database["monthly_has_available_date"] = "available_date" in tables["fundamental_monthly_revenues"]
            if "日期" not in tables["market_indices"]:
                errors.append("market_index_dates_unavailable")
            else:
                for snapshot in snapshots:
                    decision = date.fromisoformat(str(snapshot["decision_date"]))
                    rows = connection.execute(
                        'SELECT DISTINCT "日期" FROM market_indices '
                        'WHERE "日期" > ? ORDER BY "日期" LIMIT 21',
                        (decision.strftime("%Y%m%d"),),
                    ).fetchall()
                    try:
                        sessions = [datetime.strptime(str(row[0]), "%Y%m%d").date() for row in rows]
                        generated = datetime.fromisoformat(str(snapshot["generated_at"]))
                        after_close = generated >= datetime.combine(decision, time(13, 30), TAIPEI)
                        before_entry = (
                            generated < datetime.combine(sessions[0], time(9), TAIPEI)
                            if sessions else None
                        )
                        maturity.append({
                            "decision_date": decision.isoformat(),
                            "later_index_dates_observed": len(sessions),
                            "snapshot_recorded_at_or_after_close": after_close,
                            "snapshot_recorded_before_next_open": before_entry,
                            "date_count_suggests_h20_mature": len(sessions) >= 21,
                        })
                    except ValueError:
                        errors.append(f"invalid_market_date:{decision.isoformat()}")
    except (OSError, sqlite3.Error) as error:
        errors.append(f"database_read_failed:{type(error).__name__}")

    blockers = [
        "price_and_market_row_availability_not_proven",
        "historical_security_type_and_universe_not_verified",
        "corporate_actions_and_tradability_not_closed",
        "source_cloud_usage_and_label_lineage_not_verified",
        "export_trainer_and_shadow_acceptance_not_implemented",
    ]
    if not snapshots:
        blockers.append("no_valid_snapshots")
    if not any(item["date_count_suggests_h20_mature"] for item in maturity):
        blockers.append("no_date_mature_h20_snapshots")
    if any(not item["snapshot_recorded_at_or_after_close"] for item in maturity):
        blockers.append("snapshot_generation_precedes_market_close")
    if any(item["snapshot_recorded_before_next_open"] is False for item in maturity):
        blockers.append("snapshot_generation_missed_next_open")
    if duplicates:
        blockers.append("ambiguous_multiple_snapshots_per_decision_date")
    if errors:
        blockers.append("input_inspection_errors")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "blocked",
        "ready_to_export": False,
        "formal_pit_claimed": False,
        "writes_performed": False,
        "proposed_inbox": str(inbox),
        "proposed_schedule": "WEEKLY SUN 19:00 +08:00",
        "schedule_registered": False,
        "scheduler_readback_performed": False,
        "database": database,
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
        "duplicate_decision_dates": duplicates,
        "maturity_diagnostic_only": maturity,
        "errors": errors,
        "blockers": blockers,
    }


def main(argv: Sequence[str] | None = None) -> int:
    default_db, default_snapshots, default_inbox = _configured_paths()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="唯讀列出阻擋原因與預定排程")
    parser.add_argument("--db-path", type=Path, default=default_db)
    parser.add_argument("--snapshots-dir", type=Path, default=default_snapshots)
    parser.add_argument("--inbox", type=Path, default=default_inbox)
    args = parser.parse_args(argv)
    report = inspect_sources(args.db_path, args.snapshots_dir, args.inbox)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # 預檢本身成功不代表資料可訓練；正式匯出入口目前一律拒絕。
    return 0 if args.dry_run else 2


if __name__ == "__main__":
    sys.exit(main())
