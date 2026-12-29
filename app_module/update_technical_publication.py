"""技術指標發布範圍、來源欄位保護與局部合併。"""

from pathlib import Path
from typing import Any, List, Optional

import app_module.update_data_normalization as update_data_normalization


def _write_technical_indicator_publications(
    conn,
    frame,
    *,
    replace_market: bool = False,
    database_path: Optional[Path] = None,
    raw_alias_prevalidated: bool = False,
    raw_alias_context: Any = None,
) -> int:
    """在呼叫端交易中只寫已驗證發布列，選擇性原子替換全市場資料。"""
    import pandas as pd

    if frame is None or frame.empty:
        return 0
    if database_path is None and raw_alias_context is not None:
        database_path = raw_alias_context.database_path
    if database_path is None:
        database_path = next(
            (Path(row[2]) for row in conn.execute("PRAGMA database_list") if row[1] == "main" and row[2]),
            None,
        )
    context_was_supplied = raw_alias_context is not None
    if database_path is not None:
        from data_module.formal_technical_raw_alias_repair import (
            create_raw_alias_writer_context,
            normalize_raw_alias_values_for_storage,
        )

        if raw_alias_context is None:
            raw_alias_context = create_raw_alias_writer_context(database_path)
    raw_alias_active = raw_alias_context is not None
    must_prevalidate = not raw_alias_prevalidated or not context_was_supplied
    if database_path is not None and must_prevalidate:
        from data_module.formal_technical_raw_alias_repair import (
            prepare_raw_alias_upsert_frame,
            validate_raw_alias_replacement,
        )

        if raw_alias_active and replace_market:
            validate_raw_alias_replacement(
                database_path,
                _technical_frame_records(frame),
                replace_all=True,
                writer_context=raw_alias_context,
            )
        elif raw_alias_active:
            frame = prepare_raw_alias_upsert_frame(
                database_path,
                frame,
                writer_context=raw_alias_context,
            )
    if raw_alias_context is not None:
        frame = normalize_raw_alias_values_for_storage(frame)
    required = {"日期", "證券代號"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"SQLite 技術指標發布缺少鍵欄位：{sorted(missing)}")
    if frame.duplicated(subset=["證券代號", "日期"]).any():
        raise ValueError("SQLite 技術指標發布含重複股票／日期鍵")

    columns = list(frame.columns)
    quoted_columns = ", ".join(f'"{str(column).replace(chr(34), chr(34) * 2)}"' for column in columns)
    placeholders = ", ".join("?" for _ in columns)
    mutable_columns = [
        column for column in columns if column not in {"日期", "證券代號"}
    ]
    if mutable_columns:
        update_clause = ", ".join(
            f'"{str(column).replace(chr(34), chr(34) * 2)}" = '
            f'excluded."{str(column).replace(chr(34), chr(34) * 2)}"'
            for column in mutable_columns
        )
        conflict_clause = (
            'ON CONFLICT("證券代號", "日期") DO UPDATE SET ' + update_clause
        )
    else:
        conflict_clause = 'ON CONFLICT("證券代號", "日期") DO NOTHING'
    statement = (
        f'INSERT INTO "technical_indicators" '
        f'({quoted_columns}) VALUES ({placeholders}) {conflict_clause}'
    )
    values = []
    for row in frame.itertuples(index=False, name=None):
        normalized: list[Any] = []
        for value in row:
            if pd.isna(value):
                normalized.append(None)
            elif hasattr(value, "item"):
                normalized.append(value.item())
            else:
                normalized.append(value)
        values.append(tuple(normalized))

    # 逐列轉成 SQLite bind values 可能耗時；metadata bytes 必須在 mutation 前重驗。
    if raw_alias_context is not None:
        raw_alias_context.ensure_current(database_path)

    if replace_market:
        conn.execute('DELETE FROM "technical_indicators"')
    conn.executemany(statement, values)
    return len(values)


def _technical_frame_records(frame):
    columns = [str(column) for column in frame.columns]
    for values in frame.itertuples(index=False, name=None):
        yield dict(zip(columns, values, strict=True))


def _validate_technical_raw_alias_frame(
    database_path: Path,
    frame,
    *,
    replace_all: bool = False,
    replace_dates: bool = False,
    raw_alias_context: Any = None,
) -> None:
    if frame is None or frame.empty:
        return
    validation_frame = frame
    rename_columns = {}
    if "證券代號" not in validation_frame.columns:
        symbol_column = next(
            (
                column
                for column in ("股票代號", "stock_id", "stock_code")
                if column in validation_frame.columns
            ),
            None,
        )
        if symbol_column is not None:
            rename_columns[symbol_column] = "證券代號"
    if "日期" not in validation_frame.columns:
        date_column = next(
            (
                column
                for column in ("date", "trade_date", "trading_date", "Date")
                if column in validation_frame.columns
            ),
            None,
        )
        if date_column is not None:
            rename_columns[date_column] = "日期"
    if rename_columns:
        validation_frame = validation_frame.rename(columns=rename_columns)
    from data_module.formal_technical_raw_alias_repair import (
        validate_raw_alias_replacement,
    )

    validate_raw_alias_replacement(
        database_path,
        _technical_frame_records(validation_frame),
        replace_all=replace_all,
        replace_dates=replace_dates,
        writer_context=raw_alias_context,
    )


def _preflight_and_ensure_technical_indicator_schema(
    db: Any,
    frame: Any,
    *,
    replace_all: bool,
    raw_alias_context: Any = None,
) -> tuple[Any, Any]:
    """先核對最新 raw-alias marker，再允許 technical schema mutation。"""

    from data_module.formal_technical_raw_alias_repair import (
        create_raw_alias_writer_context,
        prepare_raw_alias_upsert_frame,
        validate_raw_alias_replacement,
    )

    database_path = Path(db.db_path)
    if raw_alias_context is None:
        raw_alias_context = create_raw_alias_writer_context(database_path)
    if raw_alias_context is not None:
        if replace_all:
            validate_raw_alias_replacement(
                database_path,
                _technical_frame_records(frame),
                replace_all=True,
                writer_context=raw_alias_context,
            )
        else:
            frame = prepare_raw_alias_upsert_frame(
                database_path,
                frame,
                writer_context=raw_alias_context,
            )

    db.ensure_columns("technical_indicators", list(frame.columns))
    return frame, raw_alias_context


def _assert_technical_raw_aliases_unchanged(original, computed) -> None:
    from data_module.formal_technical_raw_alias_repair import (
        ALIASES,
        RawAliasRepairError,
        _same_numeric,
    )

    missing = [name for name in ALIASES if name not in original.columns or name not in computed.columns]
    if missing:
        raise RawAliasRepairError(f"技術指標計算結果省略受保護六欄：{missing}")
    if len(original) != len(computed):
        raise RawAliasRepairError("技術指標計算結果與已核驗輸入列數不同")
    for name in ALIASES:
        left = original[name].reset_index(drop=True)
        right = computed[name].reset_index(drop=True)
        if any(
            not _same_numeric(a, b, name)
            for a, b in zip(left, right, strict=True)
        ):
            raise RawAliasRepairError(f"技術指標計算結果改動已核准日價欄位：{name}")


def _daily_price_symbol_universe(database_path: Path) -> set[str]:
    """只接受 daily_prices 已有代號，不讓指標 CSV 擴張商品 universe。"""

    import sqlite3

    path = database_path.resolve(strict=True)
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=30)
    try:
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "daily_prices" not in tables:
            raise ValueError("raw alias 修訂啟用，但 daily_prices 不存在；停止技術指標重建")
        columns = {
            str(row[1])
            for row in connection.execute('PRAGMA table_info("daily_prices")')
        }
        symbol_column = next(
            (
                name
                for name in ("證券代號", "股票代號", "stock_code", "stock_id")
                if name in columns
            ),
            None,
        )
        if symbol_column is None:
            raise ValueError("daily_prices 缺少證券代號欄；停止技術指標重建")
        symbols = {
            update_data_normalization.stock_code_key(row[0])
            for row in connection.execute(
                f'SELECT DISTINCT "{symbol_column}" FROM daily_prices '
                f'WHERE "{symbol_column}" IS NOT NULL'
            )
        }
    finally:
        connection.close()
    symbols.discard("")
    if not symbols:
        raise ValueError("daily_prices 證券代號 universe 為空；停止技術指標重建")
    return symbols


def _can_replace_full_technical_market(
    *,
    force_all: bool,
    target_stock: Optional[str],
    requested_start_date: Optional[str],
    recompute_currentity: bool,
    cancelled: bool,
    success_count: int,
    fail_count: int,
    insufficient_count: int,
    total_stocks: int,
    updated_stocks: List[str],
) -> bool:
    """只允許完整且未取消的全市場明確重算執行表級替換。"""
    return bool(
        force_all
        and target_stock is None
        and requested_start_date is None
        and not recompute_currentity
        and not cancelled
        and success_count == total_stocks
        and fail_count == 0
        and insufficient_count == 0
        and len(set(updated_stocks)) == total_stocks
    )


def _merge_partial_technical_publications(existing, publication):
    """以股票／日期精確合併局部彙總 CSV，保留未提供欄位與其他 keys。"""
    import pandas as pd

    from analysis_module.technical_analysis.technical_date_support import (
        safe_convert_technical_dates,
    )

    required = ["日期", "證券代號"]
    for label, frame in (("既有彙總", existing), ("本輪發布", publication)):
        missing = [column for column in required if column not in frame.columns]
        if missing:
            raise ValueError(f"{label}缺少技術指標鍵欄位：{missing}")

    old = existing.copy()
    new = publication.copy()
    for frame in (old, new):
        normalized_dates = pd.to_datetime(
            safe_convert_technical_dates(frame["日期"]), errors="coerce"
        )
        if normalized_dates.isna().any():
            raise ValueError("彙總技術指標 CSV 含無效日期")
        frame["日期"] = normalized_dates.dt.strftime("%Y-%m-%d")
        frame["證券代號"] = frame["證券代號"].astype(str).str.strip().str.zfill(4)

    if new.duplicated(subset=required).any():
        raise ValueError("本輪技術指標彙總發布含重複股票／日期鍵")
    old = old.drop_duplicates(subset=required, keep="last")
    old_indexed = old.set_index(required)
    new_indexed = new.set_index(required)
    index = old_indexed.index.union(new_indexed.index)
    combined = old_indexed.reindex(index)
    for column in new_indexed.columns:
        if column not in combined.columns:
            combined[column] = pd.NA
        combined.loc[new_indexed.index, column] = new_indexed[column]
    return (
        combined.reset_index()
        .sort_values(required, kind="stable")
        .reset_index(drop=True)
    )
