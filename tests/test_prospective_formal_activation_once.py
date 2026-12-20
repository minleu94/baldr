from __future__ import annotations

import shutil
import json
import sqlite3
from datetime import date

import pytest

from scripts.run_prospective_formal_activation_once import (
    ProspectiveActivationOnceError,
    _create_staging_root,
    _formal_paths,
    _publish_staged_outputs,
    _previous_trading_day,
    _previous_official_trading_day,
    _require_market_t1,
    _rollback_published_outputs,
)


def _make_final_parents(root):
    for directory in (
        "pit_sector_membership",
        "rule_champion_history",
        "portfolio_ledger",
        "readiness",
    ):
        (root / directory).mkdir(parents=True, exist_ok=True)


def test_staged_outputs_publish_and_rollback_without_overwrite(tmp_path):
    final_root = tmp_path / "formal"
    _make_final_parents(final_root)
    final_paths = _formal_paths(final_root)
    staging_root = _create_staging_root(final_root)
    published = []
    try:
        staging_paths = _formal_paths(staging_root)
        for name in ("pit", "rule", "portfolio_sqlite", "portfolio"):
            staging_paths[name].write_bytes(name.encode("ascii"))

        _publish_staged_outputs(staging_paths, final_paths, published)

        assert all(final_paths[name].is_file() for name in ("pit", "rule", "portfolio_sqlite", "portfolio"))
        _rollback_published_outputs(published)
        assert all(not final_paths[name].exists() for name in ("pit", "rule", "portfolio_sqlite", "portfolio"))
        assert all(staging_paths[name].is_file() for name in ("pit", "rule", "portfolio_sqlite", "portfolio"))
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)


def test_staged_publish_refuses_existing_target(tmp_path):
    final_root = tmp_path / "formal"
    _make_final_parents(final_root)
    final_paths = _formal_paths(final_root)
    staging_root = _create_staging_root(final_root)
    try:
        staging_paths = _formal_paths(staging_root)
        for name in ("pit", "rule", "portfolio_sqlite", "portfolio"):
            staging_paths[name].write_bytes(name.encode("ascii"))
        final_paths["pit"].write_bytes(b"existing")

        with pytest.raises(ProspectiveActivationOnceError, match="appeared"):
            _publish_staged_outputs(staging_paths, final_paths, [])

        assert final_paths["pit"].read_bytes() == b"existing"
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)


def test_previous_trading_day_uses_only_consecutive_t1() -> None:
    assert _previous_trading_day(date(2026, 8, 26)) == date(2026, 8, 25)


def _calendar_fixture(tmp_path, monkeypatch, *, missing=None, mismatch=None):
    days = []
    for day, opened in [('2026-12-18', True), ('2026-12-19', False),
                        ('2026-12-20', False), ('2026-12-21', True)]:
        if day == missing:
            continue
        days.append({'date': day, 'twse': {'is_trading_day': opened},
                     'tpex': {'is_trading_day': not opened if day == mismatch else opened}})
    path = tmp_path / 'calendar.json'
    path.write_text(json.dumps({'bundle_hash': 'fixture', 'days': days}), encoding='utf-8')
    # 原始來源驗證由既有 planner 的獨立測試覆蓋。
    monkeypatch.setattr('scripts.run_prospective_formal_activation_once._inspect_calendar_bundle',
                        lambda *args, **kwargs: ({'bundle_hash': 'fixture',
                                                 'raw_custody': {'verified': True}}, []))
    return path


def test_monday_uses_friday_for_market_t1(tmp_path, monkeypatch):
    path = _calendar_fixture(tmp_path, monkeypatch)
    previous = _previous_official_trading_day(path, date(2026, 12, 21))
    assert previous == date(2026, 12, 18)
    market = tmp_path / 'market.db'
    with sqlite3.connect(market) as connection:
        connection.execute('CREATE TABLE daily_prices (日期 TEXT)')
        connection.execute('INSERT INTO daily_prices VALUES (?)', ('20261218',))
    _require_market_t1(market, date(2026, 12, 21), previous_day=previous)


@pytest.mark.parametrize('problem', ['missing', 'mismatch'])
def test_calendar_rejects_gap_or_market_disagreement(tmp_path, monkeypatch, problem):
    kwargs = {problem: '2026-12-20'}
    path = _calendar_fixture(tmp_path, monkeypatch, **kwargs)
    with pytest.raises(ProspectiveActivationOnceError, match='calendar_(day_missing|market_mismatch)'):
        _previous_official_trading_day(path, date(2026, 12, 21))
