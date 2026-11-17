"""部分交易日修復的鍵級安全與既有 session guard 相容性。"""
from __future__ import annotations

from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sqlite3
from threading import Event, Thread

import pytest

from data_module.historical_session_revision import assert_session_revision_safe, validate_session_replacement
from scripts.research import repair_2024_twse_partial_sessions as repair


@pytest.fixture
def partial_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / 'data'
    db = root / 'sqlite' / 'twstock.db'
    db.parent.mkdir(parents=True)
    (root / repair.SESSION_ROOT).mkdir(parents=True)
    (root / 'output/release_v4').mkdir(parents=True)
    cols = ', '.join(f'"{c}" ' + ('TEXT' if c in {'日期', '證券代號', '證券名稱', '漲跌', '漲跌(+/-)', '涨跌'} else 'REAL') for c in (*repair.FIELDS, '漲跌(+/-)', '涨跌'))
    with sqlite3.connect(db) as conn:
        conn.execute(f'CREATE TABLE daily_prices ({cols}, PRIMARY KEY (證券代號, 日期))')
        conn.execute('CREATE TABLE technical_indicators (日期 TEXT, 證券代號 TEXT, MA20 REAL, PRIMARY KEY (證券代號, 日期))')
        conn.execute('INSERT INTO daily_prices (日期, 證券代號, 證券名稱, 收盤價) VALUES (?, ?, ?, ?)', ('20240102', '6488', '既有上櫃', 100))
        conn.execute('INSERT INTO technical_indicators VALUES (?, ?, ?)', ('20240111', '2330', 580.85))
    bundle = tmp_path / 'source.zip'
    bundle.write_bytes(b'source')
    raw_dir = tmp_path / 'source'
    raw_dir.mkdir()
    base = {'日期': '20240102', '證券代號': '2330', '證券名稱': '台積電', '成交股數': 100, '成交筆數': 2, '成交金額': 100000, '開盤價': '1000', '最高價': '1010', '最低價': '990', '收盤價': '1005', '漲跌': '-', '漲跌價差': '5', '最後揭示買價': '1005', '最後揭示買量': 2, '最後揭示賣價': None, '最後揭示賣量': 0, '本益比': '20'}
    rows = [base, {**base, '證券代號': '2382', '證券名稱': '廣達', '漲跌': 'X', '漲跌價差': '0'}]
    sources = [{'day': '20240102', 'sha256': 'fake', 'venue': 'twse', 'historical_pit': False}]
    monkeypatch.setattr(repair, 'source_rows', lambda *_: (rows, sources))
    plan = repair.prepare(db, bundle, raw_dir)
    plan_path = tmp_path / 'plan.json'
    repair.atomic(plan_path, plan)
    receipt_dir = root / repair.SESSION_ROOT / 'fixture_run'
    return db, plan, plan_path, repair.file_hash(plan_path), receipt_dir


def test_grouped_numbers_and_direction_keep_unknown_and_true_null():
    assert repair.number('1,005.00', integer=False) == '1005.00'
    assert repair.number('--', integer=False) is None
    assert repair.sign('<p style="color:green">-</p>') == '-'
    assert repair.sign('<p>X</p>') == 'X'
    assert repair.sign('<p> </p>') is None
    with pytest.raises(ValueError):
        repair.number('1,00.00', integer=False)
    with pytest.raises(ValueError):
        repair.sign('<script>-</script>')


def test_partial_insert_guard_and_precise_rollback_preserve_other_venue(partial_case):
    db, plan, plan_path, plan_hash, receipt_dir = partial_case
    repair.apply(plan_path, plan_hash, receipt_dir)
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT 證券代號 FROM daily_prices ORDER BY 證券代號').fetchall() == [('2330',), ('2382',), ('6488',)]
        assert conn.execute('SELECT 漲跌, "漲跌(+/-)", 涨跌, 漲跌價差 FROM daily_prices WHERE 證券代號=?', ('2330',)).fetchone() == ('-', '-', '-', 5.0)
        assert conn.execute('SELECT 收盤價 FROM daily_prices WHERE 證券代號=?', ('6488',)).fetchone() == (100.0,)
    marker = json.loads((receipt_dir / 'revision.json').read_text(encoding='utf-8'))
    assert marker['state'] == 'applied' and marker['historical_pit'] is False
    validate_session_replacement(db, plan['rows'], replace_dates=True)
    with pytest.raises(ValueError, match='歷史股票／交易日'):
        validate_session_replacement(db, plan['rows'][:1], replace_dates=True)
    with pytest.raises(ValueError, match='blocks historical PIT'):
        assert_session_revision_safe(db, date(2024, 1, 11))
    repair.rollback(plan_path, plan_hash, receipt_dir)
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT 證券代號 FROM daily_prices').fetchall() == [('6488',)]
    assert json.loads((receipt_dir / 'revision.json').read_text(encoding='utf-8'))['state'] == 'rolled_back'


def test_rollback_rejects_technical_descendant_drift(partial_case):
    db, _, plan_path, plan_hash, receipt_dir = partial_case
    repair.apply(plan_path, plan_hash, receipt_dir)
    with sqlite3.connect(db) as conn:
        conn.execute('UPDATE technical_indicators SET MA20=999 WHERE 日期=? AND 證券代號=?', ('20240111', '2330'))
    with pytest.raises(ValueError, match='相依技術序列已漂移'):
        repair.rollback(plan_path, plan_hash, receipt_dir)
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM daily_prices').fetchone()[0] == 3
    assert json.loads((receipt_dir / 'revision.json').read_text(encoding='utf-8'))['state'] == 'pending'


def test_apply_rejects_new_key_without_overwriting(partial_case):
    db, _, plan_path, plan_hash, receipt_dir = partial_case
    with sqlite3.connect(db) as conn:
        conn.execute('INSERT INTO daily_prices (日期, 證券代號, 收盤價) VALUES (?, ?, ?)', ('20240102', '2330', 123))
    with pytest.raises(ValueError):
        repair.apply(plan_path, plan_hash, receipt_dir)
    assert not receipt_dir.exists()
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT 收盤價 FROM daily_prices WHERE 證券代號=?', ('2330',)).fetchone() == (123.0,)


def test_resume_committed_pending_only_when_whole_snapshot_matches(partial_case):
    db, _, plan_path, plan_hash, receipt_dir = partial_case
    repair.apply(plan_path, plan_hash, receipt_dir)
    marker_path = receipt_dir / 'revision.json'
    marker = json.loads(marker_path.read_text(encoding='utf-8'))
    repair.atomic(marker_path, {**marker, 'state': 'pending'})
    assert repair.resume(plan_path, plan_hash, receipt_dir) == 'applied'
    assert json.loads(marker_path.read_text(encoding='utf-8'))['state'] == 'applied'
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM daily_prices').fetchone()[0] == 3


def test_after_state_tampering_blocks_rollback_before_deletes(partial_case):
    db, _, plan_path, plan_hash, receipt_dir = partial_case
    repair.apply(plan_path, plan_hash, receipt_dir)
    (receipt_dir / 'after_state.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='快照 hash 不符'):
        repair.rollback(plan_path, plan_hash, receipt_dir)
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM daily_prices').fetchone()[0] == 3


def _existing_session_marker(db: Path, row: dict[str, object]) -> Path:
    directory = db.parent.parent / repair.SESSION_ROOT / 'previous_run'
    directory.mkdir()
    old_row = {**row, '日期': '20200101', '證券代號': '1234'}
    plan = {'schema_version': 'historical-session-repair.v1', 'database_path': str(db.resolve()), 'dates': ['20200101'], 'source_start_date': '2020-01-01', 'source_end_date': '2020-01-01', 'rows': [old_row]}
    repair.atomic(directory / 'plan.json', plan)
    plan_hash = repair.file_hash(directory / 'plan.json')
    receipt = {'schema_version': 'historical-session-repair.v1', 'state': 'applied', 'plan_sha256': plan_hash, 'dates': plan['dates']}
    repair.atomic(directory / 'receipt.json', receipt)
    marker = {'schema_version': 'historical-session-revision.v1', 'state': 'applied', 'database_path': str(db.resolve()), 'plan_sha256': plan_hash, 'receipt_sha256': repair.file_hash(directory / 'receipt.json'), 'historical_pit': False}
    repair.atomic(directory / 'revision.json', marker)
    return directory


@pytest.mark.parametrize('failure_stage', ['before_backup', 'after_backup'])
def test_backup_failure_never_publishes_partial_session_directory(partial_case, monkeypatch, failure_stage):
    from data_module.daily_price_source_revision_overlay import load_daily_price_source_revisions

    db, plan, plan_path, plan_hash, receipt_dir = partial_case
    previous = _existing_session_marker(db, plan['rows'][0])
    before = load_daily_price_source_revisions(db)
    assert ('20200101', '1234') in before.session_rows

    def interrupted(*_args):
        raise RuntimeError('simulated backup failure')

    monkeypatch.setattr(repair, 'create_backup' if failure_stage == 'before_backup' else 'verify_backup', interrupted)
    with pytest.raises(RuntimeError, match='simulated backup failure'):
        repair.apply(plan_path, plan_hash, receipt_dir)
    assert not receipt_dir.exists()
    assert list(receipt_dir.parent.iterdir()) == [previous]
    staging = receipt_dir.parent.parent / 'historical_session_repair_staging' / receipt_dir.name
    assert staging.is_dir() and (staging / 'plan.json').is_file()
    assert (staging / 'sqlite_before.db').exists() is (failure_stage == 'after_backup')
    after = load_daily_price_source_revisions(db)
    assert after.session_rows == before.session_rows
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT 證券代號 FROM daily_prices').fetchall() == [('6488',)]


def test_wal_backup_pins_initial_snapshot_while_other_connection_commits(tmp_path: Path):
    db = tmp_path / 'wal_source.sqlite'
    backup = tmp_path / 'wal_backup.sqlite'
    with closing(sqlite3.connect(db)) as initial, initial:
        assert initial.execute('PRAGMA journal_mode=WAL').fetchone()[0].lower() == 'wal'
        initial.execute('CREATE TABLE sample (id INTEGER PRIMARY KEY, payload TEXT)')
        initial.executemany('INSERT INTO sample VALUES (?, ?)', ((n, 'x' * 2000) for n in range(400)))
    start_writer, writer_done = Event(), Event()
    failures: list[Exception] = []

    def write_in_parallel() -> None:
        try:
            if not start_writer.wait(10):
                raise RuntimeError('備份未開始')
            with closing(sqlite3.connect(db, timeout=10)) as writer, writer:
                writer.execute('INSERT INTO sample VALUES (?, ?)', (9999, '並行寫入'))
        except Exception as exc:
            failures.append(exc)
        finally:
            writer_done.set()

    thread = Thread(target=write_in_parallel, name='wal-backup-writer')
    thread.start()
    try:
        remaining_pages: list[int] = []

        def during_backup(_status: int, remaining: int, _total: int) -> None:
            remaining_pages.append(remaining)
            if not start_writer.is_set() and remaining > 0:
                start_writer.set()
                assert writer_done.wait(10), '備份期間 writer 未完成'
                assert not failures

        repair.create_backup(db, backup, pages=1, progress=during_backup)
        assert writer_done.is_set() and not failures and len(remaining_pages) > 1
        assert remaining_pages[-1] == 0
        assert remaining_pages == sorted(remaining_pages, reverse=True)
        with closing(sqlite3.connect(db)) as current:
            assert current.execute('SELECT count(*) FROM sample').fetchone()[0] == 401
        with closing(sqlite3.connect(backup)) as saved:
            assert saved.execute('SELECT count(*) FROM sample').fetchone()[0] == 400
            assert saved.execute('SELECT count(*) FROM sample WHERE id=9999').fetchone()[0] == 0
    finally:
        start_writer.set()
        thread.join(timeout=15)
        assert not thread.is_alive()


def test_wal_commit_after_backup_still_stops_drift_before_inserts(partial_case, monkeypatch):
    db, _, plan_path, plan_hash, receipt_dir = partial_case
    with sqlite3.connect(db) as connection:
        assert connection.execute('PRAGMA journal_mode=WAL').fetchone()[0].lower() == 'wal'
    original_backup = repair.create_backup

    def backup_then_external_commit(database: Path, destination: Path) -> None:
        original_backup(database, destination)
        with sqlite3.connect(database) as writer:
            writer.execute('UPDATE daily_prices SET 收盤價=101 WHERE 日期=? AND 證券代號=?', ('20240102', '6488'))

    monkeypatch.setattr(repair, 'create_backup', backup_then_external_commit)
    with pytest.raises(ValueError, match='寫入前日期快照已漂移'):
        repair.apply(plan_path, plan_hash, receipt_dir)
    assert json.loads((receipt_dir / 'revision.json').read_text(encoding='utf-8'))['state'] == 'pending'
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT 證券代號, 收盤價 FROM daily_prices').fetchall() == [('6488', 101.0)]
    with sqlite3.connect(receipt_dir / 'sqlite_before.db') as saved:
        assert saved.execute('SELECT 證券代號, 收盤價 FROM daily_prices').fetchall() == [('6488', 100.0)]


@pytest.mark.parametrize('point', ['after_publish', 'before_commit', 'after_commit'])
def test_interruption_after_atomic_publish_recovers_exact_transaction(partial_case, monkeypatch, point):
    db, plan, plan_path, plan_hash, receipt_dir = partial_case
    _existing_session_marker(db, plan['rows'][0])
    original_publish = repair.publish_staging
    original_atomic = repair.atomic

    def interrupt_publish(staging, receipt):
        original_publish(staging, receipt)
        raise RuntimeError('simulated interruption')

    def interrupt_atomic(path, value):
        if point == 'after_commit' and path.name == 'receipt.json':
            raise RuntimeError('simulated interruption')
        original_atomic(path, value)
        if point == 'before_commit' and path.name == 'after_state.json':
            raise RuntimeError('simulated interruption')

    if point == 'after_publish':
        monkeypatch.setattr(repair, 'publish_staging', interrupt_publish)
    else:
        monkeypatch.setattr(repair, 'atomic', interrupt_atomic)
    with pytest.raises(RuntimeError, match='simulated interruption'):
        repair.apply(plan_path, plan_hash, receipt_dir)
    assert json.loads((receipt_dir / 'revision.json').read_text(encoding='utf-8'))['state'] == 'pending'
    monkeypatch.setattr(repair, 'publish_staging', original_publish)
    monkeypatch.setattr(repair, 'atomic', original_atomic)
    outcome = repair.resume(plan_path, plan_hash, receipt_dir)
    assert outcome == ('applied' if point == 'after_commit' else 'rolled_back')
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM daily_prices').fetchone()[0] == (3 if point == 'after_commit' else 1)


@pytest.mark.parametrize('alias', ['漲跌(+/-)', '漲跌', '涨跌'])
@pytest.mark.parametrize('new_value', ['+', 'X', '', None, 'unknown'])
def test_partial_session_upsert_rejects_each_direction_alias_change(partial_case, alias, new_value):
    db, _, plan_path, plan_hash, receipt_dir = partial_case
    repair.apply(plan_path, plan_hash, receipt_dir)
    row = {'日期': '20240102', '證券代號': '2330', alias: new_value}
    with pytest.raises(ValueError, match='歷史行情方向未知|歷史漲跌方向'):
        validate_session_replacement(db, [row])


def test_partial_session_aliases_accept_valid_raw_and_reject_conflicts(partial_case):
    db, plan, plan_path, plan_hash, receipt_dir = partial_case
    repair.apply(plan_path, plan_hash, receipt_dir)
    row = {**plan['rows'][0], '漲跌(+/-)': '<p style="color:green">-</p>', '涨跌': '-'}
    validate_session_replacement(db, [row])
    validate_session_replacement(db, [plan['rows'][1]])
    with pytest.raises(ValueError, match='歷史漲跌方向'):
        validate_session_replacement(db, [{**row, '涨跌': '+'}])
    with pytest.raises(ValueError, match='歷史行情方向未知'):
        validate_session_replacement(db, [{**plan['rows'][1], '漲跌': 'unknown'}])
    with pytest.raises(ValueError, match='歷史價量'):
        validate_session_replacement(db, [{**row, '漲跌價差': '-5'}])


def test_partial_session_replace_requires_a_direction_column(partial_case):
    db, plan, plan_path, plan_hash, receipt_dir = partial_case
    repair.apply(plan_path, plan_hash, receipt_dir)
    rows = [{k: v for k, v in row.items() if k != '漲跌'} for row in plan['rows']]
    with pytest.raises(ValueError, match='缺少歷史漲跌方向'):
        validate_session_replacement(db, rows, replace_dates=True)
    # 不刪列的局部 upsert 可以只更新其他欄，因為未提供方向欄。
    validate_session_replacement(db, [{'日期': '20240102', '證券代號': '2330', '收盤價': '1005'}])


@pytest.mark.parametrize(('direction', 'amount'), [('+', '0'), ('-', '-5'), (None, '1'), ('X', '1')])
def test_partial_session_rejects_invalid_canonical_direction_amount(direction, amount):
    from data_module.historical_session_revision import _validate_partial_twse_direction

    with pytest.raises(ValueError, match='方向與價差衝突|原始價差不可為負'):
        _validate_partial_twse_direction(('20240102', '2330'), {'漲跌': direction}, {'漲跌': direction, '漲跌價差': amount}, protected=True)


@pytest.mark.parametrize(('direction', 'amount'), [('+', '5'), ('-', '5'), (None, '0'), ('X', '0')])
def test_partial_session_accepts_four_official_direction_states(direction, amount):
    from data_module.historical_session_revision import _validate_partial_twse_direction

    _validate_partial_twse_direction(('20240102', '2330'), {'漲跌': direction}, {'漲跌': direction, '漲跌價差': amount}, protected=True)


def test_legacy_session_keeps_existing_sign_contract(partial_case):
    db, _, plan_path, plan_hash, receipt_dir = partial_case
    repair.apply(plan_path, plan_hash, receipt_dir)
    marker_path = receipt_dir / 'revision.json'
    marker = json.loads(marker_path.read_text(encoding='utf-8'))
    plan_copy = json.loads((receipt_dir / 'plan.json').read_text(encoding='utf-8'))
    plan_copy['scope'] = 'legacy-whole-day'
    repair.atomic(receipt_dir / 'plan.json', plan_copy)
    marker['plan_sha256'] = repair.file_hash(receipt_dir / 'plan.json')
    receipt = json.loads((receipt_dir / 'receipt.json').read_text(encoding='utf-8'))
    receipt['plan_sha256'] = marker['plan_sha256']
    repair.atomic(receipt_dir / 'receipt.json', receipt)
    marker['receipt_sha256'] = repair.file_hash(receipt_dir / 'receipt.json')
    repair.atomic(marker_path, marker)
    validate_session_replacement(db, [{'日期': '20240102', '證券代號': '2330', '漲跌': '+'}])
