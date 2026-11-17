"""2024 年 1 月上市缺口的部分日候選修復；先產計畫，再以精確鍵補入。"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from contextlib import closing
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sqlite3
from datetime import datetime, timezone
from zipfile import ZipFile

DATES = ('20240102', '20240103', '20240104', '20240105', '20240108', '20240109', '20240110')
PINNED_ZIP = '7cd369bf5ed9ed7e70a97d9e237b8b8c70db8b9cd69051858efc79a8b534e75a'
PINNED_RECEIPTS = '9187dc2ba4238c8c76cc89997986c72fe992883786ebe4d7b503a99fad6f9bb4'
FIELDS = ('日期', '證券代號', '證券名稱', '成交股數', '成交筆數', '成交金額', '開盤價', '最高價', '最低價', '收盤價', '漲跌', '漲跌價差', '最後揭示買價', '最後揭示買量', '最後揭示賣價', '最後揭示賣量', '本益比')
INTEGER = {'成交股數', '成交筆數', '成交金額', '最後揭示買量', '最後揭示賣量'}
NUMERIC = set(FIELDS) - {'日期', '證券代號', '證券名稱', '漲跌'}
PRICE = ('開盤價', '最高價', '最低價', '收盤價')
SESSION_ROOT = Path('output/scheduled/historical_session_repair_receipts')
CONFIRM = 'repair-2024-twse-partial-sessions'


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def file_hash(path: Path) -> str:
    h = sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def encoded(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def atomic(path: Path, value: object) -> None:
    tmp = path.with_name(path.name + '.pending-write')
    with tmp.open('xb') as stream:
        stream.write(encoded(value))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


class SignText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.invalid = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in {'p', 'span', 'font', 'b', 'strong', 'i', 'em'}:
            self.invalid = True
        if any(k == 'hidden' or (k == 'style' and v is not None and any(s in ''.join(v.lower().split()) for s in ('display:none', 'visibility:hidden'))) for k, v in attrs):
            self.invalid = True

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def sign(value: object) -> str | None:
    p = SignText()
    p.feed(str(value or ''))
    p.close()
    text = ''.join(p.parts).strip()
    if p.invalid or text not in {'', '+', '-', 'X'}:
        raise ValueError('官方漲跌方向不在已核清單')
    return text or None


def number(value: object, *, integer: bool) -> int | str | None:
    text = str(value).strip()
    if text in {'', '--', '---', '----', '-----'}:
        return None
    if not re.fullmatch(r'[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?', text):
        raise ValueError(f'不合法的官方數值：{text}')
    try:
        parsed = Decimal(text.replace(',', ''))
    except InvalidOperation as exc:
        raise ValueError('官方數值解析失敗') from exc
    if not parsed.is_finite() or (integer and parsed != parsed.to_integral_value()):
        raise ValueError('官方數值精度不符')
    return int(parsed) if integer else str(parsed)


def source_rows(bundle: Path, raw_dir: Path) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    if file_hash(bundle) != PINNED_ZIP:
        raise ValueError('競技場擷取包 hash 不符')
    with ZipFile(bundle) as archive:
        receipts_bytes = archive.read('request_receipts.json')
    if digest(receipts_bytes) != PINNED_RECEIPTS:
        raise ValueError('擷取收據 hash 不符')
    receipts = json.loads(receipts_bytes)
    results, sources = [], []
    for day in DATES:
        iso = f'{day[:4]}-{day[4:6]}-{day[6:]}'
        match = [r for r in receipts if r.get('source') == 'twse_mi_index' and r.get('date') == iso and r.get('role') == 'gap_recovery']
        if len(match) != 1:
            raise ValueError('官方來源收據不唯一')
        raw_path = (raw_dir / f'{iso}.json').resolve(strict=True)
        payload_bytes = raw_path.read_bytes()
        if digest(payload_bytes) != match[0]['sha256'] or len(payload_bytes) != match[0]['bytes']:
            raise ValueError('官方來源 bytes 漂移')
        body = json.loads(payload_bytes)
        tables = [t for t in body['tables'] if '每日收盤行情' in t.get('title', '') and t.get('data')]
        if body.get('date') != day or body.get('stat') != 'OK' or len(tables) != 1:
            raise ValueError('官方行情表日期或狀態不符')
        table = tables[0]
        expected = ['證券代號', '證券名稱', '成交股數', '成交筆數', '成交金額', '開盤價', '最高價', '最低價', '收盤價', '漲跌(+/-)', '漲跌價差', '最後揭示買價', '最後揭示買量', '最後揭示賣價', '最後揭示賣量', '本益比']
        if table['fields'] != expected:
            raise ValueError('官方行情表欄位不符')
        day_rows = []
        for raw in table['data']:
            if len(raw) != len(expected):
                raise ValueError('官方行情列長度不符')
            source = dict(zip(expected, raw, strict=True))
            code = str(source['證券代號']).strip()
            if not re.fullmatch(r'\d{4}', code):
                continue
            row: dict[str, object] = {'日期': day, '證券代號': code, '證券名稱': str(source['證券名稱']).strip(), '漲跌': sign(source['漲跌(+/-)'])}
            for col in NUMERIC:
                row[col] = number(source[col], integer=col in INTEGER)
            if any(row[col] is None or int(str(row[col])) < 0 for col in ('成交股數', '成交筆數', '成交金額')):
                raise ValueError('官方成交量或金額無效')
            price = [row[col] for col in PRICE]
            if any(v is not None and Decimal(str(v)) <= 0 for v in price):
                raise ValueError('官方價格無效')
            if all(v is not None for v in price):
                o, h, l, c = (Decimal(str(v)) for v in price)
                if not l <= min(o, c) <= max(o, c) <= h:
                    raise ValueError('官方 OHLC 邊界無效')
            day_rows.append(row)
        if len(day_rows) != 1009 or len({r['證券代號'] for r in day_rows}) != 1009:
            raise ValueError('上市候選數量或唯一鍵漂移')
        results.extend(day_rows)
        sources.append({'day': day, 'path': str(raw_path), 'sha256': match[0]['sha256'], 'bytes': match[0]['bytes'], 'venue': 'twse', 'capture_time': 'unknown', 'historical_pit': False})
    return sorted(results, key=lambda r: (str(r['日期']), str(r['證券代號']))), sources


def read_only(db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db.resolve(strict=True).as_uri() + '?mode=ro', uri=True, timeout=30)
    conn.execute('PRAGMA query_only=ON')
    return conn


def state(conn: sqlite3.Connection, table: str, days: tuple[str, ...] = DATES) -> str:
    cols = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    rows = []
    for day in days:
        rows.extend(conn.execute(f'SELECT * FROM "{table}" WHERE "日期"=? ORDER BY "證券代號"', (day,)).fetchall())
    return digest(encoded({'columns': cols, 'rows': rows}))


def affected_technical_state(conn: sqlite3.Connection, rows: list[dict[str, object]]) -> str:
    """涵蓋受影響股票從第一個缺日以後所有技指，作回復漂移守衛。"""
    h = sha256()
    h.update(encoded(conn.execute('PRAGMA table_info(technical_indicators)').fetchall()))
    for code in sorted({str(row['證券代號']) for row in rows}):
        h.update(encoded(code))
        for item in conn.execute('SELECT * FROM technical_indicators WHERE 證券代號=? AND 日期>=? ORDER BY 日期', (code, DATES[0])):
            h.update(encoded(item))
    return h.hexdigest()


def check_absent(conn: sqlite3.Connection, rows: list[dict[str, object]]) -> None:
    for row in rows:
        found = conn.execute("SELECT 1 FROM daily_prices WHERE 證券代號=? AND replace(replace(CAST(日期 AS TEXT),'-',''),'/','')=? LIMIT 1", (row['證券代號'], row['日期'])).fetchone()
        if found:
            raise ValueError(f'候選鍵已存在：{row["日期"]}/{row["證券代號"]}')


def prepare(db: Path, bundle: Path, raw_dir: Path) -> dict[str, object]:
    db = db.resolve(strict=True)
    rows, sources = source_rows(bundle, raw_dir)
    with closing(read_only(db)) as conn:
        conn.execute('BEGIN')
        cols = [r[1] for r in conn.execute('PRAGMA table_info(daily_prices)')]
        if not set(FIELDS) <= set(cols) or not {'漲跌(+/-)', '涨跌'} <= set(cols):
            raise ValueError('正式資料庫欄位與計畫不相容')
        check_absent(conn, rows)
        before = state(conn, 'daily_prices')
        technical = state(conn, 'technical_indicators')
    return {'schema_version': 'historical-session-repair.v1', 'database_path': str(db), 'dates': list(DATES), 'source_start_date': '2024-01-02', 'source_end_date': '2024-01-10', 'scope': 'partial-day-twse-only-insert-7063', 'bundle': str(bundle.resolve(strict=True)), 'bundle_sha256': PINNED_ZIP, 'raw_dir': str(raw_dir.resolve(strict=True)), 'sources': sources, 'rows': rows, 'columns': cols, 'before_days_sha256': before, 'before_technical_sha256': technical, 'historical_pit': False}


def verify_rows(conn: sqlite3.Connection, rows: list[dict[str, object]]) -> None:
    columns = (*FIELDS, '漲跌(+/-)', '涨跌')
    projection = ','.join('"' + c + '"' for c in columns)
    for row in rows:
        found = conn.execute(f'SELECT {projection} FROM daily_prices WHERE 日期=? AND 證券代號=?', (row['日期'], row['證券代號'])).fetchone()
        if found is None:
            raise ValueError('回補鍵讀回缺失')
        for col, value in zip(columns, found, strict=True):
            expected = row['漲跌'] if col in {'漲跌(+/-)', '涨跌'} else row[col]
            if value is None or expected is None or col not in NUMERIC:
                same = value == expected
            else:
                same = Decimal(str(value)) == Decimal(str(expected))
            if not same:
                raise ValueError(f'回補列讀回不符：{row["日期"]}/{row["證券代號"]}/{col}')


def create_backup(
    db: Path,
    destination: Path,
    *,
    pages: int = 8192,
    progress: Callable[[int, int, int], None] | None = None,
) -> None:
    """先固定 WAL 讀取快照，再以 SQLite backup API 保留一致版本。"""
    with closing(read_only(db)) as source, closing(sqlite3.connect(destination)) as target:
        source.execute('BEGIN')
        # 明確讀取以建立 snapshot；僅 BEGIN 不保證已固定讀取版本。
        source.execute('SELECT count(*) FROM sqlite_master').fetchone()
        source.backup(target, pages=pages, progress=progress)


def verify_backup(path: Path, plan: dict[str, object]) -> None:
    with closing(read_only(path)) as saved:
        if saved.execute('PRAGMA quick_check').fetchone()[0] != 'ok' or state(saved, 'daily_prices') != plan['before_days_sha256'] or state(saved, 'technical_indicators') != plan['before_technical_sha256']:
            raise ValueError('備份完整性或來源快照不符')


def publish_staging(staging_dir: Path, receipt_dir: Path) -> None:
    """Windows 同卷 rename 不覆蓋既有目標；正式掃描只看完整目錄。"""
    if os.name != 'nt':
        raise ValueError('此修復只支援 Windows 的無覆寫目錄原子 rename')
    if os.stat(staging_dir.parent).st_dev != os.stat(receipt_dir.parent).st_dev:
        raise ValueError('staging 與正式收據不在同一磁碟')
    os.rename(staging_dir, receipt_dir)


def apply(plan_path: Path, expected_hash: str, receipt_dir: Path) -> None:
    # 應用前重新驗證所有來源，且於寫入前重新核對 DB 日期快照。
    if file_hash(plan_path) != expected_hash:
        raise ValueError('計畫 hash 不符')
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    db = Path(plan['database_path']).resolve(strict=True)
    receipt_root = db.parent.parent / SESSION_ROOT
    if receipt_root.is_symlink() or not receipt_root.is_dir() or receipt_dir.parent.resolve(strict=True) != receipt_root.resolve(strict=True) or receipt_dir.exists() or receipt_dir.is_symlink():
        raise ValueError('收據目錄不在預定根或已存在')
    receipt_dir = receipt_root.resolve(strict=True) / receipt_dir.name
    if prepare(db, Path(plan['bundle']), Path(plan['raw_dir'])) != plan:
        raise ValueError('來源或資料庫快照已漂移')
    from data_module.ml_storage_capacity import acquire_heavy_chain_reservation, release_heavy_chain_reservation
    reservation = acquire_heavy_chain_reservation(db.parent.parent / 'output/release_v4/.ml_heavy_chain.lock')
    if reservation is None:
        raise ValueError('維護鎖忙碌')
    try:
        staging_root = receipt_root.parent / 'historical_session_repair_staging'
        if staging_root.is_symlink():
            raise ValueError('staging 根不可為連結')
        staging_root.mkdir(parents=False, exist_ok=True)
        if not staging_root.is_dir() or staging_root.resolve(strict=True).parent != receipt_root.parent.resolve(strict=True):
            raise ValueError('staging 根超出預定位置')
        staging_dir = staging_root / receipt_dir.name
        staging_dir.mkdir(parents=False, exist_ok=False)
        atomic(staging_dir / 'plan.json', plan)
        before = staging_dir / 'sqlite_before.db'
        create_backup(db, before)
        verify_backup(before, plan)
        atomic(staging_dir / 'backup.json', {'sha256': file_hash(before), 'method': 'sqlite-backup', 'integrity': 'quick_check-ok'})
        marker = {'schema_version': 'historical-session-revision.v1', 'state': 'pending', 'database_path': str(db), 'plan_sha256': file_hash(staging_dir / 'plan.json'), 'observed_at': datetime.now(timezone.utc).isoformat(), 'historical_pit': False}
        atomic(staging_dir / 'revision.json', marker)
        publish_staging(staging_dir, receipt_dir)
        before = receipt_dir / 'sqlite_before.db'
        with closing(sqlite3.connect(db, timeout=30)) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            if state(conn, 'daily_prices') != plan['before_days_sha256'] or state(conn, 'technical_indicators') != plan['before_technical_sha256']:
                raise ValueError('寫入前日期快照已漂移')
            rows = plan['rows']
            check_absent(conn, rows)
            cols = (*FIELDS, '漲跌(+/-)', '涨跌')
            quoted = ','.join('"' + c + '"' for c in cols)
            conn.executemany(f'INSERT INTO daily_prices ({quoted}) VALUES ({",".join("?" for _ in cols)})', [[row['漲跌'] if col in {'漲跌(+/-)', '涨跌'} else row[col] for col in cols] for row in rows])
            verify_rows(conn, rows)
            atomic(receipt_dir / 'after_state.json', {'daily_prices': state(conn, 'daily_prices'), 'technical_indicators': state(conn, 'technical_indicators'), 'affected_technical': affected_technical_state(conn, rows)})
        receipt = {'schema_version': 'historical-session-repair.v1', 'state': 'applied', 'completed_at': datetime.now(timezone.utc).isoformat(), 'rows': len(plan['rows']), 'dates': plan['dates'], 'plan_sha256': marker['plan_sha256'], 'backup_sha256': file_hash(before), 'after_state_sha256': file_hash(receipt_dir / 'after_state.json')}
        atomic(receipt_dir / 'receipt.json', receipt)
        atomic(receipt_dir / 'revision.json', {**marker, 'state': 'applied', 'receipt_sha256': file_hash(receipt_dir / 'receipt.json')})
    finally:
        release_heavy_chain_reservation(reservation)


def rollback(plan_path: Path, expected_hash: str, receipt_dir: Path) -> None:
    """僅回復原 insert 鍵；任何價量或相依指標漂移都拒絕回復。"""
    if file_hash(plan_path) != expected_hash or file_hash(receipt_dir / 'plan.json') != expected_hash:
        raise ValueError('回復計畫 hash 不符')
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    db = Path(plan['database_path']).resolve(strict=True)
    if receipt_dir.resolve(strict=True).parent != (db.parent.parent / SESSION_ROOT).resolve(strict=True):
        raise ValueError('回復收據目錄不符')
    marker = json.loads((receipt_dir / 'revision.json').read_text(encoding='utf-8'))
    if marker['state'] != 'applied' or marker['plan_sha256'] != expected_hash or marker['receipt_sha256'] != file_hash(receipt_dir / 'receipt.json'):
        raise ValueError('修復標記或收據不符')
    receipt = json.loads((receipt_dir / 'receipt.json').read_text(encoding='utf-8'))
    backup = json.loads((receipt_dir / 'backup.json').read_text(encoding='utf-8'))
    if file_hash(receipt_dir / 'sqlite_before.db') != backup['sha256'] or backup['sha256'] != receipt.get('backup_sha256'):
        raise ValueError('原始備份 hash 不符')
    if file_hash(receipt_dir / 'after_state.json') != receipt.get('after_state_sha256'):
        raise ValueError('修復後快照 hash 不符')
    after = json.loads((receipt_dir / 'after_state.json').read_text(encoding='utf-8'))
    from data_module.ml_storage_capacity import acquire_heavy_chain_reservation, release_heavy_chain_reservation
    reservation = acquire_heavy_chain_reservation(db.parent.parent / 'output/release_v4/.ml_heavy_chain.lock')
    if reservation is None:
        raise ValueError('維護鎖忙碌')
    try:
        atomic(receipt_dir / 'revision.json', {**marker, 'state': 'pending'})
        with closing(sqlite3.connect(db, timeout=30)) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            if state(conn, 'daily_prices') != after['daily_prices'] or state(conn, 'technical_indicators') != after['technical_indicators'] or affected_technical_state(conn, plan['rows']) != after['affected_technical']:
                raise ValueError('回復前行情或相依技術序列已漂移')
            verify_rows(conn, plan['rows'])
            for row in plan['rows']:
                cursor = conn.execute('DELETE FROM daily_prices WHERE 日期=? AND 證券代號=?', (row['日期'], row['證券代號']))
                if cursor.rowcount != 1:
                    raise ValueError('回復鍵非唯一')
            if state(conn, 'daily_prices') != plan['before_days_sha256']:
                raise ValueError('回復後非修復前日期快照')
        receipt = {'schema_version': 'historical-session-repair.v1', 'state': 'rolled_back', 'completed_at': datetime.now(timezone.utc).isoformat(), 'rows': len(plan['rows']), 'dates': plan['dates'], 'plan_sha256': expected_hash}
        atomic(receipt_dir / 'rollback.json', receipt)
        atomic(receipt_dir / 'revision.json', {**marker, 'state': 'rolled_back', 'receipt_sha256': file_hash(receipt_dir / 'rollback.json')})
    finally:
        release_heavy_chain_reservation(reservation)


def resume(plan_path: Path, expected_hash: str, receipt_dir: Path) -> str:
    """中斷後只接受完整提交或完整未提交；其他狀態保留 pending。"""
    if file_hash(plan_path) != expected_hash or file_hash(receipt_dir / 'plan.json') != expected_hash:
        raise ValueError('恢復計畫 hash 不符')
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    db = Path(plan['database_path']).resolve(strict=True)
    if receipt_dir.resolve(strict=True).parent != (db.parent.parent / SESSION_ROOT).resolve(strict=True):
        raise ValueError('恢復收據目錄不符')
    marker = json.loads((receipt_dir / 'revision.json').read_text(encoding='utf-8'))
    if marker['state'] != 'pending' or marker['plan_sha256'] != expected_hash:
        raise ValueError('僅能恢復對應的 pending 修訂')
    backup = json.loads((receipt_dir / 'backup.json').read_text(encoding='utf-8'))
    if file_hash(receipt_dir / 'sqlite_before.db') != backup['sha256']:
        raise ValueError('備份 hash 不符')
    rows, sources = source_rows(Path(plan['bundle']), Path(plan['raw_dir']))
    if rows != plan['rows'] or sources != plan['sources']:
        raise ValueError('恢復來源與計畫不符')
    from data_module.ml_storage_capacity import acquire_heavy_chain_reservation, release_heavy_chain_reservation
    reservation = acquire_heavy_chain_reservation(db.parent.parent / 'output/release_v4/.ml_heavy_chain.lock')
    if reservation is None:
        raise ValueError('維護鎖忙碌')
    try:
        with closing(sqlite3.connect(db, timeout=30)) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            current = state(conn, 'daily_prices')
            if current == plan['before_days_sha256'] and state(conn, 'technical_indicators') == plan['before_technical_sha256']:
                check_absent(conn, rows)
                outcome = 'rolled_back'
            else:
                after = json.loads((receipt_dir / 'after_state.json').read_text(encoding='utf-8'))
                if current != after['daily_prices'] or state(conn, 'technical_indicators') != after['technical_indicators'] or affected_technical_state(conn, rows) != after['affected_technical']:
                    raise ValueError('中斷後資料漂移，拒絕自動恢復')
                verify_rows(conn, rows)
                outcome = 'applied'
            name = 'receipt.json' if outcome == 'applied' else 'rollback.json'
            receipt = {'schema_version': 'historical-session-repair.v1', 'state': outcome, 'completed_at': datetime.now(timezone.utc).isoformat(), 'rows': len(rows), 'dates': plan['dates'], 'plan_sha256': expected_hash}
            if outcome == 'applied':
                receipt.update({'backup_sha256': backup['sha256'], 'after_state_sha256': file_hash(receipt_dir / 'after_state.json')})
            atomic(receipt_dir / name, receipt)
            atomic(receipt_dir / 'revision.json', {**marker, 'state': outcome, 'receipt_sha256': file_hash(receipt_dir / name)})
        return outcome
    finally:
        release_heavy_chain_reservation(reservation)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', type=Path)
    p.add_argument('--bundle', type=Path)
    p.add_argument('--raw-dir', type=Path)
    p.add_argument('--output', type=Path)
    p.add_argument('--plan', type=Path)
    p.add_argument('--expected-plan-hash')
    p.add_argument('--receipt-dir', type=Path)
    p.add_argument('--apply', action='store_true')
    p.add_argument('--rollback', action='store_true')
    p.add_argument('--resume', action='store_true')
    p.add_argument('--confirm')
    a = p.parse_args()
    if a.apply or a.rollback or a.resume:
        if sum((a.apply, a.rollback, a.resume)) != 1 or a.confirm != CONFIRM or not a.plan or not a.expected_plan_hash or not a.receipt_dir:
            p.error('apply／rollback／resume 三選一並需 confirm、plan、hash 與 receipt-dir')
        if a.apply:
            apply(a.plan, a.expected_plan_hash, a.receipt_dir)
        elif a.rollback:
            rollback(a.plan, a.expected_plan_hash, a.receipt_dir)
        else:
            print(resume(a.plan, a.expected_plan_hash, a.receipt_dir))
    else:
        if not a.db or not a.bundle or not a.raw_dir or not a.output or a.output.exists():
            p.error('dry-run 需 db、bundle、raw-dir 與不存在的 output')
        plan = prepare(a.db, a.bundle, a.raw_dir)
        atomic(a.output, plan)
        planned_rows = plan['rows']
        if not isinstance(planned_rows, list):
            raise ValueError('計畫列格式不符')
        print(json.dumps({'rows': len(planned_rows), 'plan': str(a.output), 'sha256': file_hash(a.output)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
