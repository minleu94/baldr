"""限制個股研究快照累積量，並在週期成功驗證後滾動清理已完成舊週期的中間快照。"""

from __future__ import annotations

from collections.abc import Iterable
import json
import os
from pathlib import Path
import shutil
import stat
from typing import Any

MAX_SNAPSHOT_BYTES = 25 * 1024**3
MAX_SNAPSHOTS = 4
DEFAULT_RETAIN_COMPLETED_SNAPSHOTS = 2
PRUNABLE_CYCLE_SUBDIRS = ("snapshot", "outcome_artifacts", "raw_publication")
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


def _directory_bytes_no_links(directory: Path) -> int:
    total = 0
    stack = [directory]
    while stack:
        current = stack.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                kind = _kind(entry)
                if kind == "file":
                    total += entry.stat(follow_symlinks=False).st_size
                elif kind == "directory":
                    stack.append(Path(entry.path))
    return total


def prune_completed_cycle_intermediates(
    cycles_root: Path,
    *,
    retain_latest: int = DEFAULT_RETAIN_COMPLETED_SNAPSHOTS,
    exclude_cycle_roots: Iterable[Path] = (),
) -> dict[str, Any]:
    """僅在週期已完成且保留模型與收據前提下，滾動移除較舊週期的中間暫存子目錄。

    保留最新 ``retain_latest`` 個已完成週期的完整內容；較舊已完成週期僅移除
    ``snapshot/``、``outcome_artifacts/``、``raw_publication/``，不刪除 ``model/``、
    ``terminal_receipt.json``、``context/``、``events.jsonl`` 或失敗／未完成週期。
    """
    if isinstance(retain_latest, bool) or not isinstance(retain_latest, int) or retain_latest < 1:
        raise ValueError("retain_latest 必須是正整數")
    if not cycles_root.exists():
        return {
            "retain_latest": retain_latest,
            "retained_completed_cycles": 0,
            "pruned_cycle_count": 0,
            "pruned_subdir_count": 0,
            "reclaimed_bytes": 0,
            "pruned_cycles": [],
            "errors": [],
        }

    excluded = {Path(p).resolve() for p in exclude_cycle_roots}
    completed_with_intermediates: list[tuple[str, str, str, Path, list[Path]]] = []
    errors: list[str] = []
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
                    cycle_path = Path(cycle_entry.path)
                    terminal_path = cycle_path / "terminal_receipt.json"
                    model_dir = cycle_path / "model"
                    if not terminal_path.is_file() or not model_dir.is_dir():
                        continue
                    try:
                        terminal = json.loads(terminal_path.read_text(encoding="utf-8"))
                    except (OSError, UnicodeError, json.JSONDecodeError):
                        continue
                    if not isinstance(terminal, dict) or terminal.get("status") != "completed":
                        continue
                    prunable: list[Path] = []
                    for sub_name in PRUNABLE_CYCLE_SUBDIRS:
                        sub_path = cycle_path / sub_name
                        if not sub_path.exists():
                            continue
                        st = os.lstat(sub_path)
                        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & _REPARSE_POINT:
                            raise ValueError(f"研究週期包含不可清理的連結：{sub_path}")
                        if stat.S_ISDIR(st.st_mode):
                            prunable.append(sub_path)
                    if prunable:
                        completed_at = str(terminal.get("completed_at") or terminal.get("last_success_at") or "")
                        completed_with_intermediates.append(
                            (date_entry.name, completed_at, cycle_entry.name, cycle_path, prunable)
                        )

    completed_with_intermediates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    to_prune = completed_with_intermediates[retain_latest:]
    pruned_cycles: list[str] = []
    pruned_subdir_count = 0
    reclaimed_bytes = 0

    for _date_name, _completed_at, _cycle_name, cycle_path, prunable in to_prune:
        if cycle_path.resolve() in excluded:
            continue
        cycle_pruned = False
        for sub_path in prunable:
            try:
                sub_bytes = _directory_bytes_no_links(sub_path)
                shutil.rmtree(sub_path)
                reclaimed_bytes += sub_bytes
                pruned_subdir_count += 1
                cycle_pruned = True
            except OSError as exc:
                errors.append(f"{sub_path}:{type(exc).__name__}")
        if cycle_pruned:
            pruned_cycles.append(str(cycle_path))

    return {
        "retain_latest": retain_latest,
        "retained_completed_cycles": min(len(completed_with_intermediates), retain_latest),
        "pruned_cycle_count": len(pruned_cycles),
        "pruned_subdir_count": pruned_subdir_count,
        "reclaimed_bytes": reclaimed_bytes,
        "pruned_cycles": pruned_cycles,
        "errors": errors,
    }
