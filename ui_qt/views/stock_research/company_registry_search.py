"""唯讀公司名錄搜尋及檔案變更快取。"""

from __future__ import annotations

import csv
from pathlib import Path


_COMPANY_REGISTRY_SEARCH_CACHE: dict[
    Path,
    tuple[tuple[int, int, int, int], tuple[tuple[str, str], ...]],
] = {}


def _load_company_registry_rows(
    registry_path: Path,
) -> tuple[tuple[str, str], ...] | None:
    """依檔案 stat 簽章快取 companies.csv 代號與名稱，檔改動即失效重讀。"""

    try:
        resolved = registry_path.resolve()
        info = resolved.stat()
    except OSError:
        return None
    signature = (int(info.st_dev), int(info.st_ino), int(info.st_size), int(info.st_mtime_ns))
    cached = _COMPANY_REGISTRY_SEARCH_CACHE.get(resolved)
    if cached is not None and cached[0] == signature:
        return cached[1]
    try:
        rows = csv.DictReader(resolved.read_text(encoding="utf-8-sig").splitlines())
        entries = tuple(
            (
                str(row.get("stock_id") or "").strip(),
                str(row.get("stock_name") or "").strip(),
            )
            for row in rows
        )
    except (OSError, UnicodeError, csv.Error):
        return None
    _COMPANY_REGISTRY_SEARCH_CACHE[resolved] = (signature, entries)
    return entries


def _company_registry_search_matches(
    meta_data_dir: object, query: str
) -> tuple[tuple[tuple[str, str], ...], bool] | None:
    """唯讀搜尋 companies.csv 的現況名稱；不查詢行情資料表。"""

    if meta_data_dir is None:
        return None
    entries = _load_company_registry_rows(Path(meta_data_dir) / "companies.csv")
    if entries is None:
        return None
    normalized_query = query.strip().casefold()
    matches: dict[str, set[str]] = {}
    exact_stock_code = False
    for code, name in entries:
        if code.casefold() == normalized_query:
            exact_stock_code = True
        if code and name and normalized_query in name.casefold():
            matches.setdefault(code, set()).add(name)
    return (
        tuple(
            (code, "、".join(sorted(matches[code], key=str.casefold)))
            for code in sorted(matches)
        ),
        exact_stock_code,
    )
