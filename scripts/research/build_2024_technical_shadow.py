"""唯讀建立 2024 上市補價前後技術序列影子；不發布、不修改正式來源。"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
from typing import Any, cast

import numpy as np
import pandas as pd
import talib

from analysis_module.technical_analysis import indicator_kernels
from analysis_module.technical_analysis import technical_indicators as kernel
from utils import numeric_text


DATES = ('20240102', '20240103', '20240104', '20240105', '20240108', '20240109', '20240110')
PRICE_COLUMNS = ('日期', '證券代號', '開盤價', '最高價', '最低價', '收盤價')
EXPECTED_SYMBOLS = 1009
EXPECTED_INSERTIONS = 7063
SCOPE = 'partial-day-twse-only-insert-7063'
RTOL = 1e-9
ATOL = 1e-9


def bytes_json(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def file_sha(path: Path) -> str:
    h = sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def read_only(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path.resolve(strict=True).as_uri() + '?mode=ro', uri=True, timeout=30)
    conn.execute('PRAGMA query_only=ON')
    return conn


def capture_price_receipt(directory: Path, before_db: Path) -> tuple[dict[str, Any], dict[str, str]]:
    marker_path, receipt_path, plan_path = (directory / name for name in ('revision.json', 'receipt.json', 'plan.json'))
    marker_bytes, receipt_bytes, plan_bytes = (p.read_bytes() for p in (marker_path, receipt_path, plan_path))
    marker, receipt, plan = (json.loads(payload) for payload in (marker_bytes, receipt_bytes, plan_bytes))
    hashes = {'marker_sha256': sha256(marker_bytes).hexdigest(), 'receipt_sha256': sha256(receipt_bytes).hexdigest(), 'plan_sha256': sha256(plan_bytes).hexdigest()}
    if marker.get('schema_version') != 'historical-session-revision.v1' or marker.get('state') != 'applied' or marker.get('historical_pit') is not False:
        raise ValueError('價格修訂 marker 非已套用且非 PIT 的預期版本')
    if marker.get('plan_sha256') != hashes['plan_sha256'] or marker.get('receipt_sha256') != hashes['receipt_sha256']:
        raise ValueError('價格修訂 plan／receipt hash 不符')
    if receipt.get('state') != 'applied' or receipt.get('plan_sha256') != hashes['plan_sha256'] or receipt.get('dates') != list(DATES):
        raise ValueError('價格修訂 receipt 不符')
    if plan.get('schema_version') != 'historical-session-repair.v1' or plan.get('scope') != SCOPE or plan.get('dates') != list(DATES):
        raise ValueError('價格修訂 plan 範圍不符')
    if Path(marker['database_path']).resolve() != Path(plan['database_path']).resolve():
        raise ValueError('正式資料庫身份不符')
    if before_db.resolve(strict=True) != (directory / 'sqlite_before.db').resolve(strict=True):
        raise ValueError('補價前資料庫不是 receipt 的備份')
    hashes['backup_sha256'] = file_sha(before_db)
    if hashes['backup_sha256'] != receipt.get('backup_sha256'):
        raise ValueError('補價前備份 hash 不符')
    after_path = directory / 'after_state.json'
    hashes['price_after_state_sha256'] = file_sha(after_path)
    if hashes['price_after_state_sha256'] != receipt.get('after_state_sha256'):
        raise ValueError('價格修訂 after-state hash 不符')
    if receipt.get('rows') != EXPECTED_INSERTIONS or len(plan.get('rows', [])) != EXPECTED_INSERTIONS:
        raise ValueError('價格修訂列數不符')
    rows = plan['rows']
    keys = {(str(r['證券代號']), str(r['日期'])) for r in rows}
    symbols = {symbol for symbol, _ in keys}
    if len(keys) != EXPECTED_INSERTIONS or len(symbols) != EXPECTED_SYMBOLS or keys != {(symbol, day) for symbol in symbols for day in DATES}:
        raise ValueError('價格修訂股票／日期鍵並非完整 1009×7')
    return plan, hashes


def select_rows(conn: sqlite3.Connection, table: str, columns: tuple[str, ...], symbol: str) -> list[tuple[Any, ...]]:
    projection = ','.join('"' + name + '"' for name in columns)
    rows = conn.execute(f'SELECT {projection} FROM "{table}" WHERE 證券代號=? ORDER BY 日期', (symbol,)).fetchall()
    days = [str(row[0]) for row in rows]
    if any(len(day) != 8 or not day.isascii() or not day.isdigit() for day in days) or days != sorted(set(days)):
        raise ValueError(f'{symbol}: {table} 日期無效、非正規 YYYYMMDD 或重複')
    if any(str(row[1]) != symbol for row in rows):
        raise ValueError(f'{symbol}: {table} 股票身份不符')
    return rows


def price_value(value: object) -> Decimal | None:
    if value is None:
        return None
    value = numeric_text.normalize_grouped_numeric_text(value)
    try:
        number = Decimal(str(value).strip())
    except (ValueError, InvalidOperation) as exc:
        raise ValueError('價格不是有效數值；不得將其當缺值') from exc
    if not number.is_finite():
        raise ValueError('價格非有限值')
    return number


def check_price_sources(symbol: str, before: list[tuple[Any, ...]], after: list[tuple[Any, ...]], additions: list[dict[str, Any]]) -> None:
    before_map, after_map = ({str(row[0]): row for row in rows} for rows in (before, after))
    added_map = {str(row['日期']): row for row in additions}
    if not before or set(before_map) & set(added_map) or set(after_map) != set(before_map) | set(added_map):
        raise ValueError(f'{symbol}: 補價前後價格鍵集合不符')
    for day, row in before_map.items():
        if after_map[day] != row:
            raise ValueError(f'{symbol}/{day}: 補價以外的價格列已漂移')
    for day, added_row in added_map.items():
        observed = after_map[day]
        if str(added_row['證券代號']) != symbol or any(price_value(observed[i]) != price_value(added_row[col]) for i, col in enumerate(PRICE_COLUMNS[2:], start=2)):
            raise ValueError(f'{symbol}/{day}: 新價格不符合 receipt')


def number_state(value: object, *, missing_row: bool = False) -> tuple[str, float | None]:
    if missing_row:
        return 'missing_row', None
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 'null', None
    try:
        numeric = float(cast(Any, value))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('既存技術指標含非數字，拒絕視為缺值') from exc
    if not math.isfinite(numeric):
        raise ValueError('既存技術指標含非有限值')
    return 'finite', numeric


def computed_state(value: object, *, missing_price: bool = False) -> tuple[str, float | None]:
    if missing_price:
        return 'missing_price_row', None
    numeric = float(cast(Any, value))
    if math.isnan(numeric):
        return 'nan', None
    if not math.isfinite(numeric):
        raise ValueError('計算得到非有限指標')
    return 'finite', numeric


def close_enough(left: tuple[str, float | None], right: tuple[str, float | None]) -> bool | None:
    if left[0] in {'missing_row', 'missing_price_row'} or right[0] in {'missing_row', 'missing_price_row'}:
        return None
    x, y = left[1], right[1]
    if x is None or y is None:
        return x is None and y is None
    # 與 np.isclose(x, y, equal_nan=True) 的有限值規則相同；y 是相對誤差基準。
    return abs(x - y) <= ATOL + RTOL * abs(y)


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build(receipt_dir: Path, output: Path) -> dict[str, Any]:
    receipt_dir = receipt_dir.resolve(strict=True)
    marker = json.loads((receipt_dir / 'revision.json').read_bytes())
    live_db = Path(marker['database_path']).resolve(strict=True)
    before_db = (receipt_dir / 'sqlite_before.db').resolve(strict=True)
    root = live_db.parent.parent.resolve(strict=True)
    output = output.resolve()
    if output == root or root in output.parents or output == receipt_dir or receipt_dir in output.parents:
        raise ValueError('shadow 輸出不可放進正式資料根')
    plan, identity = capture_price_receipt(receipt_dir, before_db)
    output.mkdir(parents=False, exist_ok=False)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in plan['rows']:
        grouped.setdefault(str(row['證券代號']), []).append(row)
    indicator_cols = tuple(kernel.CAUSAL_INDICATOR_COLUMNS)
    if len(indicator_cols) != 20 or len(set(indicator_cols)) != 20:
        raise ValueError('技術 kernel 欄位契約不符')
    code_paths = (Path(__file__), Path(kernel.__file__), Path(indicator_kernels.__file__), Path(numeric_text.__file__))
    code_sha = {str(path.resolve(strict=True)): file_sha(path.resolve(strict=True)) for path in code_paths}
    counters: Counter[str] = Counter()
    source_hash = sha256()
    artifact = output / 'technical_shadow.jsonl.gz'
    symbol_artifact = output / 'symbol_evidence.jsonl.gz'
    with closing(read_only(before_db)) as prior:
        prior.execute('BEGIN')
        prior.execute('SELECT count(*) FROM sqlite_master').fetchone()
        with artifact.open('xb') as target, gzip.GzipFile(filename='', mode='wb', fileobj=target, mtime=0) as compressed, symbol_artifact.open('xb') as symbol_target, gzip.GzipFile(filename='', mode='wb', fileobj=symbol_target, mtime=0) as symbol_compressed:
            for symbol, additions in sorted(grouped.items()):
                symbol_before = counters.copy()
                old_price = select_rows(prior, 'daily_prices', PRICE_COLUMNS, symbol)
                new_price = sorted(
                    [*old_price, *(tuple(row[name] for name in PRICE_COLUMNS) for row in additions)],
                    key=lambda row: str(row[0]),
                )
                tech_columns = ('日期', '證券代號', *indicator_cols)
                old_tech = select_rows(prior, 'technical_indicators', tech_columns, symbol)
                check_price_sources(symbol, old_price, new_price, additions)
                if any(str(row['日期']) in {str(item[0]) for item in old_tech} for row in additions):
                    raise ValueError(f'{symbol}: 補入價格已有補價前技術列，不能當作缺列')
                source_hash.update(bytes_json({'symbol': symbol, 'before_price': old_price, 'after_price': new_price, 'old_technical': old_tech}))
                before_frame = kernel.calculate_causal_indicators(pd.DataFrame(old_price, columns=PRICE_COLUMNS)).set_index('日期')
                after_frame = kernel.calculate_causal_indicators(pd.DataFrame(new_price, columns=PRICE_COLUMNS)).set_index('日期')
                before_index = {day: i for i, day in enumerate(before_frame.index)}
                after_index = {day: i for i, day in enumerate(after_frame.index)}
                before_matrix = before_frame.loc[:, list(indicator_cols)].to_numpy()
                after_matrix = after_frame.loc[:, list(indicator_cols)].to_numpy()
                tech = {str(row[0]): row for row in old_tech}
                before_days, after_days = set(before_index), set(after_index)
                for day in sorted(before_days | after_days | set(tech)):
                    if str(day) < DATES[0]:
                        counters['prefix_rows_hashed_not_emitted'] += 1
                        continue
                    old_row = tech.get(day)
                    output_cells = []
                    for index, column in enumerate(indicator_cols, start=2):
                        old_state = number_state(None if old_row is None else old_row[index], missing_row=old_row is None)
                        before_state = computed_state(before_matrix[before_index[day], index - 2], missing_price=False) if day in before_days else ('missing_price_row', None)
                        after_state = computed_state(after_matrix[after_index[day], index - 2], missing_price=False) if day in after_days else ('missing_price_row', None)
                        affected = close_enough(before_state, after_state)
                        old_matches = close_enough(before_state, old_state)
                        if affected is False:
                            counters['changed_existing_price_cells'] += 1
                        if old_matches is False:
                            counters['old_before_mismatch_cells'] += 1
                            if affected is False:
                                counters['old_before_mismatch_changed_cells'] += 1
                        output_cells.append([None if old_row is None else old_row[index], old_state[0], before_state[1], before_state[0], after_state[1], after_state[0], affected, old_matches])
                    if old_row is None:
                        counters['missing_technical_rows'] += 1
                    if day in DATES and day not in before_days and day in after_days:
                        counters['inserted_price_rows'] += 1
                    if day not in after_days:
                        counters['technical_only_rows'] += 1
                    counters['rows'] += 1
                    compressed.write(bytes_json({'symbol': symbol, 'date': day, 'price_before_present': day in before_days, 'price_after_present': day in after_days, 'technical_old_present': old_row is not None, 'values_in_manifest_column_order': output_cells}))
                counters['symbols'] += 1
                if counters['symbols'] % 50 == 0:
                    print(f"技術影子已處理 {counters['symbols']} / {EXPECTED_SYMBOLS} 檔", flush=True)
                symbol_compressed.write(bytes_json({'symbol': symbol, 'price_plan_sha256': identity['plan_sha256'], 'price_backup_sha256': identity['backup_sha256'], 'before_price_rows_sha256': sha256(bytes_json(old_price)).hexdigest(), 'after_price_rows_sha256': sha256(bytes_json(new_price)).hexdigest(), 'old_technical_rows_sha256': sha256(bytes_json(old_tech)).hexdigest(), 'counts': {name: value - symbol_before.get(name, 0) for name, value in counters.items() if value != symbol_before.get(name, 0)}}))
                if counters['symbols'] % 25 == 0:
                    print(f"已處理 {counters['symbols']}/{EXPECTED_SYMBOLS} 檔", flush=True)
    if counters['symbols'] != EXPECTED_SYMBOLS or counters['inserted_price_rows'] != EXPECTED_INSERTIONS:
        raise ValueError('影子輸出分母不符')
    _, identity_after = capture_price_receipt(receipt_dir, before_db)
    if identity_after != identity or {str(path.resolve(strict=True)): file_sha(path.resolve(strict=True)) for path in code_paths} != code_sha:
        raise ValueError('來源或程式身分於捕獲期間漂移')
    manifest = {'schema_version': 'baldr.technical-shadow.2024-partial.v1', 'status': 'complete_research_shadow_only', 'created_at': iso_now(), 'price_receipt_identity': identity, 'source_rows_sha256': source_hash.hexdigest(), 'source_database': str(live_db), 'source_backup': str(before_db), 'after_source': 'receipt-bound-before-backup-plus-exact-price-plan-in-memory', 'live_affected_key_cas': False, 'columns': indicator_cols, 'value_fields': ['old_raw', 'old_kind', 'before', 'before_kind', 'after', 'after_kind', 'before_after_match', 'old_before_match'], 'rtol': RTOL, 'atol': ATOL, 'counts': dict(counters), 'artifact_sha256': file_sha(artifact), 'symbol_artifact_sha256': file_sha(symbol_artifact), 'code_sha256': code_sha, 'runtime': {'numpy': np.__version__, 'pandas': pd.__version__, 'talib': talib.__version__}, 'historical_pit': False, 'formal_write_authorized': False, 'limitations': ['僅供研究與逐格核對；不提供正式寫入或回復計畫。', '補價後序列由備份與計畫於記憶體合成，未鎖定或核對當前正式庫；正式發布前必須另行執行受影響全鍵 CAS。', '既存技指原值與 before kernel 不符時保留差異，不自動覆蓋或解決。', '僅使用 daily_prices 中文 OHLC 作為計算來源，不投影或修改技術表原始欄位別名。']}
    manifest['output_start_date'] = DATES[0]
    cast(list[str], manifest['limitations']).append('完整歷史前綴參與計算並綁定來源 hash；逐格輸出只涵蓋 2024-01-02 及之後。')
    with (output / 'manifest.json').open('xb') as stream:
        stream.write(bytes_json(manifest))
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    result = build(args.receipt_dir, args.output_dir)
    print(json.dumps({'status': result['status'], 'counts': result['counts'], 'output': str(args.output_dir)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
