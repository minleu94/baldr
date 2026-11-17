"""Read-only SQLite backup inventory with an explicit, conservative retention recommendation."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data_module.config import TWStockConfig


def _quick_check(path: Path) -> str:
    try:
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as connection:
            return str(connection.execute("PRAGMA quick_check").fetchone()[0])
    except sqlite3.Error as exc:
        return f"error:{type(exc).__name__}"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _looks_like_rollback_copy(path: Path) -> bool:
    """Name-based review hint; research input snapshots are not rollback copies."""
    parts = {part.lower() for part in path.parts}
    if "research_only" in parts and "inputs" in parts:
        return False
    name = path.name.lower()
    return (
        path.suffix.lower() == ".bak"
        or any(token in name for token in ("backup", "before", "pre_", "snapshot"))
        or any(part.lower() in {"backup", "backups"} for part in path.parts)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Run read-only SQLite quick_check for every DB snapshot.")
    parser.add_argument("--sha256", action="store_true", help="Compute a content hash for every DB snapshot.")
    args = parser.parse_args()
    config = TWStockConfig()
    repo_task_root = Path(__file__).resolve().parents[1] / "output" / "tasks"
    roots = (config.sqlite_dir, config.backup_dir, config.output_root, repo_task_root)
    snapshots_by_path: dict[str, dict[str, Any]] = {}
    inventory_scan_errors: list[str] = []
    inventory_vanished_path_count = 0

    def record_scan_error(error: OSError) -> None:
        nonlocal inventory_vanished_path_count
        if isinstance(error, FileNotFoundError):
            # Test/task output trees can disappear while os.walk is traversing them.
            # A path that no longer exists cannot be a retained rollback file.
            inventory_vanished_path_count += 1
            return
        inventory_scan_errors.append(f"{type(error).__name__}:{error.filename or ''}")

    for root in roots:
        if not root.exists():
            continue
        for directory, _dirs, filenames in os.walk(root, onerror=record_scan_error):
            for filename in filenames:
                path = Path(directory) / filename
                if path.suffix.lower() not in {".db", ".bak", ".sqlite", ".sqlite3"}:
                    continue
                try:
                    resolved_path = path.resolve()
                    stat = path.stat()
                    snapshots_by_path[str(resolved_path)] = {
                        "path": str(resolved_path),
                        "size_bytes": stat.st_size,
                        "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                        "rollback_name_candidate": _looks_like_rollback_copy(path),
                        "quick_check": _quick_check(path) if args.verify else "not_run",
                        "sha256": _sha256(path) if args.sha256 else "not_run",
                    }
                except OSError as exc:
                    record_scan_error(exc)
    snapshots = list(snapshots_by_path.values())
    snapshots.sort(key=lambda item: item["modified_at"], reverse=True)
    full = [item for item in snapshots if item["size_bytes"] >= 1024**3]
    active_db_path = str(config.db_file.resolve())
    rollback_candidates = [
        item for item in full
        if item["path"] != active_db_path and item["rollback_name_candidate"]
    ]
    keep_paths = {active_db_path, *[item["path"] for item in rollback_candidates[:3]]}
    result: dict[str, Any] = {
        "mode": "read_only_audit",
        "policy": "name-based rollback candidates are review hints only; never delete automatically",
        "active_database_path": active_db_path,
        "snapshot_count": len(snapshots),
        "full_snapshot_count": len(full),
        "full_database_artifact_bytes": sum(item["size_bytes"] for item in full),
        "rollback_name_candidate_count": len(rollback_candidates),
        "rollback_name_candidate_bytes": sum(item["size_bytes"] for item in rollback_candidates),
        "total_bytes": sum(item["size_bytes"] for item in snapshots),
        "inventory_scan_error_count": len(inventory_scan_errors),
        "inventory_vanished_path_count": inventory_vanished_path_count,
        "inventory_scan_errors": inventory_scan_errors[:20],
        "snapshots": snapshots,
        "suggested_keep_by_mtime_not_verified": sorted(keep_paths),
        "rollback_candidates_for_exact_path_review": [item["path"] for item in rollback_candidates],
        "older_rollback_candidates_for_manual_review": [item["path"] for item in rollback_candidates[3:]],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
