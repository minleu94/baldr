"""技術指標取消後的 CSV／SQLite 增量恢復守衛。"""

from __future__ import annotations

from contextlib import closing, contextmanager
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from app_module import technical_indicator_job
from app_module.update_service import UpdateService
from data_module.config import TWStockConfig
from data_module.db_manager import DBManager


def _config_with_prices(root: Path) -> TWStockConfig:
    config = TWStockConfig(data_root=root / "data", output_root=root / "output", use_sqlite=True)
    config.min_data_days = 1
    manager = DBManager(config)
    dates = pd.bdate_range("2025-01-01", periods=190)
    rows = [
        (day.strftime("%Y%m%d"), code, 100, 110, 90, 105, 1000)
        for code in ("2317", "2330")
        for day in dates
    ]
    with manager.connect() as connection:
        connection.executemany(
            'INSERT INTO daily_prices (日期, 證券代號, 開盤價, 最高價, 最低價, 收盤價, 成交股數) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            rows,
        )
    return config


def _counts(config: TWStockConfig) -> dict[str, int]:
    connection = sqlite3.connect(f"{config.db_file.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return dict(connection.execute('SELECT 證券代號, COUNT(*) FROM technical_indicators GROUP BY 證券代號'))
    finally:
        connection.close()


def _technical_rows(config: TWStockConfig) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    connection = sqlite3.connect(f"{config.db_file.resolve().as_uri()}?mode=ro", uri=True)
    try:
        columns = connection.execute('PRAGMA table_info(technical_indicators)').fetchall()
        rows = connection.execute(
            'SELECT * FROM technical_indicators ORDER BY "證券代號", "日期"'
        ).fetchall()
        return columns, rows
    finally:
        connection.close()


def test_incremental_reuses_recovery_connection_and_only_writes_publication_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _config_with_prices(tmp_path)
    service = UpdateService(config)
    assert service.calculate_technical_indicators(technical_process_pool=False)["success"]
    unchanged_csv = config.technical_dir / "2317_indicators.csv"
    before_csv = unchanged_csv.read_bytes()
    sessions = []
    queried = []
    actual_reader = technical_indicator_job.technical_date_reader

    @contextmanager
    def track_reader(db_path):
        with actual_reader(db_path) as contains:
            sessions.append("opened")

            def tracked(symbol, day):
                queried.append(symbol)
                return contains(symbol, day)

            yield tracked
        sessions.append("closed")

    monkeypatch.setattr(technical_indicator_job, "technical_date_reader", track_reader)
    days = pd.bdate_range("2025-01-01", periods=191).strftime("%Y%m%d").tolist()
    with closing(sqlite3.connect(config.db_file)) as connection, connection:
        connection.execute(
            'INSERT INTO daily_prices ("日期", "證券代號", "開盤價", "最高價", "最低價", "收盤價", "成交股數") '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            (days[-1], "2330", 110, 116, 107, 111, 2000),
        )
        connection.execute('CREATE TABLE observed_writes (symbol TEXT, day TEXT)')
        for operation in ("INSERT", "UPDATE"):
            connection.execute(
                f'CREATE TRIGGER test_write_{operation} AFTER {operation} ON technical_indicators '
                'BEGIN INSERT INTO observed_writes VALUES (NEW."證券代號", NEW."日期"); END'
            )

    def phase(name):
        if name == "sqlite_transaction_started":
            assert sessions == ["opened", "closed"]
        return 0

    result = service.calculate_technical_indicators(
        incremental_lookback_days=3, technical_process_pool=False, publication_phase_port=phase,
    )
    assert result["success"] is True
    assert result["updated_stocks"] == ["2330"]
    assert queried == ["2317", "2330"]
    assert sessions == ["opened", "closed"]
    assert unchanged_csv.read_bytes() == before_csv
    assert _counts(config) == {"2317": 190, "2330": 191}
    with closing(sqlite3.connect(config.db_file)) as connection:
        assert connection.execute('SELECT symbol, day FROM observed_writes ORDER BY day').fetchall() == [
            ("2330", day) for day in days[-4:]
        ]


@pytest.mark.parametrize("next_day", [False, True])
def test_cancelled_incremental_retry_reports_missing_sqlite_publication(
    tmp_path: Path, next_day: bool
) -> None:
    config = _config_with_prices(tmp_path / "interrupted")
    control = _config_with_prices(tmp_path / "control")
    state = {"cancel": False}

    def phase(name: str) -> int:
        if name == "stock_file_write_returned":
            state["cancel"] = True
        return 0

    stopped = UpdateService(config).calculate_technical_indicators(
        technical_process_pool=False,
        publication_phase_port=phase,
        cancel_callback=lambda: state["cancel"],
    )
    assert stopped["cancelled"] is True
    assert stopped["updated_stocks"] == ["2317"]
    assert _counts(config) == {}

    if next_day:
        next_date = (pd.bdate_range("2025-01-01", periods=190)[-1] + pd.offsets.BDay()).strftime("%Y%m%d")
        for current in (config, control):
            with sqlite3.connect(current.db_file) as connection:
                connection.executemany(
                    'INSERT INTO daily_prices (日期, 證券代號, 開盤價, 最高價, 最低價, 收盤價, 成交股數) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?)',
                    [(next_date, code, 100, 110, 90, 105, 1000) for code in ("2317", "2330")],
                )
    expected_rows = 191 if next_day else 190
    control_result = UpdateService(control).calculate_technical_indicators(technical_process_pool=False)
    assert control_result["success"] is True

    retry = UpdateService(config).calculate_technical_indicators(technical_process_pool=False)
    assert retry["success"] is False
    assert retry["technical_sqlite_recovery_required_stocks"] == ["2317"]
    assert "2317" in retry["failed_stocks"]
    assert "2317" in retry["message"]
    assert _counts(config) == {"2330": expected_rows}

    # 只有明選個股的完整重算才處理仍待恢復的股票。
    repaired = UpdateService(config).calculate_technical_indicators(
        target_stock="2317", force_all=True, technical_process_pool=False
    )
    assert repaired["success"] is True
    assert _counts(config) == {"2317": expected_rows, "2330": expected_rows}
    assert _technical_rows(config) == _technical_rows(control)
    repeated = UpdateService(config).calculate_technical_indicators(technical_process_pool=False)
    assert repeated["success"] is True
    assert repeated["updated_stocks"] == []
    assert _counts(config) == {"2317": expected_rows, "2330": expected_rows}


def test_existing_csv_without_a_readable_date_requires_recovery(tmp_path: Path) -> None:
    config = _config_with_prices(tmp_path)
    path = config.technical_dir / "2317_indicators.csv"
    path.write_text("日期,證券代號,MA5\nnot-a-date,2317,100\n", encoding="utf-8-sig")
    before = path.read_bytes()

    result = UpdateService(config).calculate_technical_indicators(technical_process_pool=False)

    assert result["success"] is False
    assert result["technical_sqlite_recovery_required_stocks"] == ["2317"]
    assert "2317" in result["message"]
    assert path.read_bytes() == before
    assert _counts(config) == {"2330": 190}


def test_existing_csv_with_unavailable_legacy_date_does_not_recompute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config_with_prices(tmp_path)
    path = config.technical_dir / "2317_indicators.csv"
    path.write_text("日期,證券代號,MA5\n2025-09-23,2317,100\n", encoding="utf-8-sig")
    before = path.read_bytes()
    with sqlite3.connect(config.db_file) as connection:
        connection.execute(
            'INSERT INTO technical_indicators ("日期", "證券代號") VALUES (?, ?)',
            ("20250923", "2317"),
        )
    original = technical_indicator_job.read_technical_csv_dates

    def unreadable_legacy_date(file_path: Path) -> tuple[str | None, str | None]:
        return (None, "2025-09-23") if file_path == path else original(file_path)

    monkeypatch.setattr(technical_indicator_job, "read_technical_csv_dates", unreadable_legacy_date)
    result = UpdateService(config).calculate_technical_indicators(technical_process_pool=False)

    assert result["success"] is False
    assert result["technical_sqlite_recovery_required_stocks"] == ["2317"]
    assert path.read_bytes() == before
    assert _counts(config) == {"2317": 1, "2330": 190}


def test_csv_removed_after_latest_date_read_requires_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config_with_prices(tmp_path)
    path = config.technical_dir / "2317_indicators.csv"
    path.write_text("日期,證券代號,MA5\n2025-09-23,2317,100\n", encoding="utf-8-sig")
    original = technical_indicator_job.read_technical_csv_dates

    def disappearing_file(file_path: Path) -> tuple[str | None, str | None]:
        latest = original(file_path)
        if file_path == path:
            file_path.unlink()
        return latest

    monkeypatch.setattr(technical_indicator_job, "read_technical_csv_dates", disappearing_file)
    result = UpdateService(config).calculate_technical_indicators(technical_process_pool=False)

    assert result["success"] is False
    assert result["technical_sqlite_recovery_required_stocks"] == ["2317"]
    assert "2317" in result["message"]
    assert _counts(config) == {"2330": 190}


def test_csv_removed_while_latest_date_is_read_requires_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config_with_prices(tmp_path)
    path = config.technical_dir / "2317_indicators.csv"
    path.write_text("日期,證券代號,MA5\n2025-09-23,2317,100\n", encoding="utf-8-sig")
    original = technical_indicator_job.read_technical_csv_dates

    def removed_during_read(file_path: Path) -> tuple[str | None, str | None]:
        if file_path == path:
            file_path.unlink()
        return original(file_path)

    monkeypatch.setattr(technical_indicator_job, "read_technical_csv_dates", removed_during_read)
    result = UpdateService(config).calculate_technical_indicators(technical_process_pool=False)

    assert result["success"] is False
    assert result["technical_sqlite_recovery_required_stocks"] == ["2317"]
    assert _counts(config) == {"2330": 190}


def test_csv_changed_after_latest_date_read_requires_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config_with_prices(tmp_path)
    path = config.technical_dir / "2317_indicators.csv"
    path.write_text("日期,證券代號,MA5\n2025-09-23,2317,100\n", encoding="utf-8-sig")
    with sqlite3.connect(config.db_file) as connection:
        connection.execute(
            'INSERT INTO technical_indicators ("日期", "證券代號") VALUES (?, ?)',
            ("20250923", "2317"),
        )
    original = technical_indicator_job.read_technical_csv_dates

    def changed_during_read(file_path: Path) -> tuple[str | None, str | None]:
        latest = original(file_path)
        if file_path == path:
            with file_path.open("a", encoding="utf-8") as stream:
                stream.write("2025-09-23,2317,101\n")
        return latest

    monkeypatch.setattr(technical_indicator_job, "read_technical_csv_dates", changed_during_read)
    result = UpdateService(config).calculate_technical_indicators(technical_process_pool=False)

    assert result["success"] is False
    assert result["technical_sqlite_recovery_required_stocks"] == ["2317"]
    assert _counts(config) == {"2317": 1, "2330": 190}
