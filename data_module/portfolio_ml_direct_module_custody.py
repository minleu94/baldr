"""Direct source custody 的單次已載入模組索引。"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import types


def _loaded_module_for_path(path: Path) -> types.ModuleType | None:
    """逐筆掃描；亦為模組狀態改變時的相容回退路徑。"""

    resolved = path.resolve()
    for module in tuple(sys.modules.values()):
        if not isinstance(module, types.ModuleType):
            continue
        module_file = getattr(module, "__file__", None)
        if not isinstance(module_file, str):
            continue
        try:
            if Path(module_file).resolve() == resolved:
                return module
        except OSError:
            continue
    return None


def _loaded_module_snapshot() -> tuple[str, tuple[tuple[types.ModuleType, str], ...]]:
    """保留順序與強參照，避免一輪檢查中將新模組誤認為舊模組。"""

    modules = tuple(
        (module, module_file)
        for module in tuple(sys.modules.values())
        if isinstance(module, types.ModuleType)
        and isinstance(module_file := getattr(module, "__file__", None), str)
    )
    return os.getcwd(), modules


def _loaded_module_index() -> tuple[
    tuple[str, tuple[tuple[types.ModuleType, str], ...]],
    dict[Path, types.ModuleType],
]:
    snapshot = _loaded_module_snapshot()
    return snapshot, _index_snapshot(snapshot)


def _index_snapshot(
    snapshot: tuple[str, tuple[tuple[types.ModuleType, str], ...]],
) -> dict[Path, types.ModuleType]:
    index: dict[Path, types.ModuleType] = {}
    for module, module_file in snapshot[1]:
        try:
            index.setdefault(Path(module_file).resolve(), module)
        except OSError:
            continue
    return index


def _loaded_module_snapshot_matches(
    expected: tuple[str, tuple[tuple[types.ModuleType, str], ...]],
    expected_index: dict[Path, types.ModuleType],
) -> bool:
    current = _loaded_module_snapshot()
    unchanged = current[0] == expected[0] and len(current[1]) == len(expected[1]) and all(
        current_module is prior_module and current_file == prior_file
        for (current_module, current_file), (prior_module, prior_file)
        in zip(current[1], expected[1])
    )
    # 同一 __file__ 路徑若透過 junction／symlink 指向變更，也不能沿用舊索引。
    return unchanged and _index_snapshot(current) == expected_index
