"""研究影子輸出不接正式 writer，保留來源空值及既存分歧。"""
from __future__ import annotations

from contextlib import closing
from datetime import date, timedelta
import gzip
import json
from pathlib import Path
import sqlite3

import pytest

from scripts.research import build_2024_technical_shadow as shadow


@pytest.fixture
def shadow_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(shadow, 'EXPECTED_SYMBOLS', 1)
    monkeypatch.setattr(shadow, 'EXPECTED_INSERTIONS', 7)
    data_root = tmp_path / 'formal'
    live_db = data_root / 'sqlite' / 'twstock.db'
    live_db.parent.mkdir(parents=True)
    sqlite3.connect(live_db).close()
    receipt_dir = data_root / 'output' / 'scheduled' / 'historical_session_repair_receipts' / 'unit'
    receipt_dir.mkdir(parents=True)
    before_db = receipt_dir / 'sqlite_before.db'
    cols = tuple(shadow.kernel.CAUSAL_INDICATOR_COLUMNS)
    price_schema = '日期 TEXT, 證券代號 TEXT, 開盤價 REAL, 最高價 REAL, 最低價 REAL, 收盤價 REAL, PRIMARY KEY(證券代號,日期)'
    tech_schema = '日期 TEXT, 證券代號 TEXT,' + ','.join(f'"{name}" REAL' for name in cols) + ', PRIMARY KEY(證券代號,日期)'
    with closing(sqlite3.connect(before_db)) as conn, conn:
        conn.execute('CREATE TABLE daily_prices (' + price_schema + ')')
        conn.execute('CREATE TABLE technical_indicators (' + tech_schema + ')')
        for i in range(80):
            day = (date(2023, 1, 1) + timedelta(days=i)).strftime('%Y%m%d')
            close = 100 + i
            conn.execute('INSERT INTO daily_prices VALUES (?,?,?,?,?,?)', (day, '2330', close, close + 1, close - 1, close))
            values = [None] * 20
            if i == 0:
                values[0] = 999
            conn.execute('INSERT INTO technical_indicators VALUES (' + ','.join('?' for _ in range(22)) + ')', (day, '2330', *values))
        conn.execute('INSERT INTO daily_prices VALUES (?,?,?,?,?,?)', ('20240111', '2330', 190, 191, 189, 190))
        conn.execute('INSERT INTO technical_indicators VALUES (' + ','.join('?' for _ in range(22)) + ')', ('20240111', '2330', 999, *([None] * 19)))
    additions = []
    for i, day in enumerate(shadow.DATES):
        row = {'日期': day, '證券代號': '2330', '開盤價': str(180 + i), '最高價': str(181 + i), '最低價': str(179 + i), '收盤價': str(180 + i)}
        if i == 6:
            row.update({name: None for name in shadow.PRICE_COLUMNS[2:]})
        additions.append(row)
    plan = {'schema_version': 'historical-session-repair.v1', 'scope': shadow.SCOPE, 'database_path': str(live_db.resolve()), 'dates': list(shadow.DATES), 'rows': additions}
    plan_bytes = shadow.bytes_json(plan)
    (receipt_dir / 'plan.json').write_bytes(plan_bytes)
    (receipt_dir / 'after_state.json').write_bytes(shadow.bytes_json({'example': 'after'}))
    plan_sha = shadow.file_sha(receipt_dir / 'plan.json')
    receipt = {'state': 'applied', 'dates': list(shadow.DATES), 'rows': 7, 'plan_sha256': plan_sha, 'backup_sha256': shadow.file_sha(before_db), 'after_state_sha256': shadow.file_sha(receipt_dir / 'after_state.json')}
    (receipt_dir / 'receipt.json').write_bytes(shadow.bytes_json(receipt))
    marker = {'schema_version': 'historical-session-revision.v1', 'state': 'applied', 'historical_pit': False, 'database_path': str(live_db.resolve()), 'plan_sha256': plan_sha, 'receipt_sha256': shadow.file_sha(receipt_dir / 'receipt.json')}
    (receipt_dir / 'revision.json').write_bytes(shadow.bytes_json(marker))
    return receipt_dir, tmp_path / 'research_shadow', before_db


def test_shadow_emits_full_rows_and_preserves_missing_nan_and_mismatch(shadow_case):
    receipt_dir, output, before_db = shadow_case
    before_sha = shadow.file_sha(before_db)
    result = shadow.build(receipt_dir, output)
    assert result['status'] == 'complete_research_shadow_only'
    assert result['historical_pit'] is False and result['live_affected_key_cas'] is False
    assert result['counts']['symbols'] == 1 and result['counts']['inserted_price_rows'] == 7
    assert result['counts']['missing_technical_rows'] == 7
    assert result['counts']['old_before_mismatch_cells'] >= 1
    assert shadow.file_sha(before_db) == before_sha
    with gzip.open(output / 'symbol_evidence.jsonl.gz', 'rt', encoding='utf-8') as stream:
        symbol_evidence = [json.loads(line) for line in stream]
    assert len(symbol_evidence) == 1 and symbol_evidence[0]['symbol'] == '2330'
    assert symbol_evidence[0]['price_backup_sha256'] == before_sha
    assert result['symbol_artifact_sha256'] == shadow.file_sha(output / 'symbol_evidence.jsonl.gz')
    with gzip.open(output / 'technical_shadow.jsonl.gz', 'rt', encoding='utf-8') as stream:
        rows = [json.loads(line) for line in stream]
    assert len(rows) == 8 and all(len(row['values_in_manifest_column_order']) == 20 for row in rows)
    assert result['output_start_date'] == '20240102'
    assert result['counts']['prefix_rows_hashed_not_emitted'] == 80
    added = next(row for row in rows if row['date'] == '20240110')
    assert added['price_before_present'] is False and added['technical_old_present'] is False
    assert all(cell[1] == 'missing_row' and cell[3] == 'missing_price_row' and cell[5] == 'nan' for cell in added['values_in_manifest_column_order'])
    earliest = next(row for row in rows if row['date'] == '20240111')
    assert earliest['values_in_manifest_column_order'][0][0] == 999.0
    assert earliest['values_in_manifest_column_order'][0][7] is False


def test_tampered_plan_is_rejected_before_shadow_directory(shadow_case):
    receipt_dir, output, _ = shadow_case
    (receipt_dir / 'plan.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='hash 不符'):
        shadow.build(receipt_dir, output)
    assert not output.exists()


def test_price_source_check_rejects_preexisting_drift_and_preserves_nulls():
    before = [('20230101', '2330', 100.0, 101.0, 99.0, 100.0)]
    added = [{'日期': '20240102', '證券代號': '2330', '開盤價': None, '最高價': None, '最低價': None, '收盤價': None}]
    after = [*before, ('20240102', '2330', None, None, None, None)]
    shadow.check_price_sources('2330', before, after, added)
    with pytest.raises(ValueError, match='價格列已漂移'):
        shadow.check_price_sources('2330', before, [('20230101', '2330', 101, 102, 100, 101), after[1]], added)
    assert shadow.number_state(None) == ('null', None)
    assert shadow.number_state(None, missing_row=True) == ('missing_row', None)
    assert shadow.computed_state(float('nan')) == ('nan', None)
    assert shadow.close_enough(('nan', None), ('null', None)) is True
    assert shadow.close_enough(('missing_price_row', None), ('null', None)) is None
    with pytest.raises(ValueError, match='非數字'):
        shadow.number_state('not-a-number')


@pytest.mark.parametrize(('left', 'right'), [
    (0.0, 0.0), (0.0, 1e-9), (1e-9, 0.0), (1000.0, 1000.0000009),
    (1000.0, 1000.0000011), (-1000.0, -1000.0000011),
])
def test_close_enough_matches_numpy_asymmetric_tolerance(left, right):
    import numpy as np

    actual = shadow.close_enough(('finite', left), ('finite', right))
    assert actual == bool(np.isclose(left, right, rtol=shadow.RTOL, atol=shadow.ATOL, equal_nan=True))


def test_source_plan_drift_during_build_never_marks_shadow_complete(shadow_case, monkeypatch):
    receipt_dir, output, _ = shadow_case
    calculate = shadow.kernel.calculate_causal_indicators
    changed = False

    def calculate_with_drift(frame):
        nonlocal changed
        result = calculate(frame)
        if not changed:
            (receipt_dir / 'plan.json').write_text('{}', encoding='utf-8')
            changed = True
        return result

    monkeypatch.setattr(shadow.kernel, 'calculate_causal_indicators', calculate_with_drift)
    with pytest.raises(ValueError, match='hash 不符'):
        shadow.build(receipt_dir, output)
    assert output.exists() and not (output / 'manifest.json').exists()
