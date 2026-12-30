"""限制個股研究快照累積量；不刪除既有研究資料。"""

from __future__ import annotations

import os
from pathlib import Path
import stat
from typing import Any

MAX_SNAPSHOT_BYTES = 160 * 1024**3
MAX_SNAPSHOTS = 32
MAX_CYCLE_DIRECTORIES = 20_000
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _kind(entry: os.DirEntry[str]) -> str:
    info = entry.stat(follow_symlinks=False)
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE_POINT:
        raise ValueError(f"研究週期包含不可盤點的連結：{entry.path}")
    if stat.S_ISDIR(info.st_mode):
        return "directory"
    if stat.S_ISREG(info.st_mode):
        return "file"
    raise ValueError(f"研究週期包含未知檔案類型：{entry.path}")


def snapshot_budget(cycles_root: Path, *, incoming_bytes: int) -> dict[str, Any]:
    """有界盤點所有週期快照，超額時禁止新增，不修改或刪除舊資料。"""
    if isinstance(incoming_bytes, bool) or not isinstance(incoming_bytes, int) or incoming_bytes < 0:
        raise ValueError("預估快照大小必須是非負整數")
    snapshot_bytes = 0
    snapshot_count = 0
    cycle_count = 0
    with os.scandir(cycles_root) as dates:
        for date_entry in dates:
            if _kind(date_entry) != "directory":
                continue
            with os.scandir(date_entry.path) as cycles:
                for cycle_entry in cycles:
                    if _kind(cycle_entry) != "directory":
                        continue
                    cycle_count += 1
                    if cycle_count > MAX_CYCLE_DIRECTORIES:
                        raise ValueError("研究週期盤點超過安全上限")
                    with os.scandir(cycle_entry.path) as cycle_items:
                        for item in cycle_items:
                            if item.name != "snapshot":
                                continue
                            if _kind(item) != "directory":
                                raise ValueError("快照路徑不是一般目錄")
                            snapshot_count += 1
                            with os.scandir(item.path) as contents:
                                for artifact in contents:
                                    if _kind(artifact) != "file":
                                        raise ValueError("快照目錄包含未知子目錄")
                                    snapshot_bytes += artifact.stat(follow_symlinks=False).st_size
    return {
        "snapshot_count": snapshot_count,
        "snapshot_bytes": snapshot_bytes,
        "incoming_upper_bound_bytes": incoming_bytes,
        "max_snapshot_count": MAX_SNAPSHOTS,
        "max_snapshot_bytes": MAX_SNAPSHOT_BYTES,
        "within_budget": snapshot_count < MAX_SNAPSHOTS
        and snapshot_bytes + incoming_bytes <= MAX_SNAPSHOT_BYTES,
    }
