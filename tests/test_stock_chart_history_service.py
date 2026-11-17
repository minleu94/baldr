from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import sqlite3
from types import SimpleNamespace

import pytest

from app_module.stock_chart_history_service import (
    StockChartHistoryReadError,
    StockChartHistoryReadService,
)
from app_module.sqlite_read_only import ReadOperationCancelled
from app_module.stock_research_report_service import StockResearchReportReadService
from ui_qt.stock_research_chart_indicators import derive_display_indicators

_CURRENT_SCOPE = {"ml_scope_mode": "current_stock_research"}


def test_grouped_prices_match_report_and_preserve_real_gaps(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=40)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            'UPDATE daily_prices SET 開盤價=?, 最高價=?, 最低價=?, 收盤價=? WHERE 日期=?',
            ("1,000.00", "1,010.00", "997.00", "1,005.00", "20200120"),
        )
        conn.execute(
            'UPDATE daily_prices SET 收盤價=? WHERE 日期=?', ("1,00.00", "20200126"),
        )
        conn.execute('UPDATE daily_prices SET 收盤價=NULL WHERE 日期=?', ("20200128",))

    history = StockChartHistoryReadService(db_path).read_history(
        "2330", research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
        cutoff_date="2020-02-09",
    )
    report_points, _, _ = StockResearchReportReadService(
        SimpleNamespace(db_file=db_path)
    )._read_prices("2330", date(2020, 2, 9))
    points = {point.data_date: point for point in history.points}
    report = {point.data_date: point for point in report_points}
    grouped = points["2020-01-20"]
    assert (grouped.open_price, grouped.high_price, grouped.low_price, grouped.close_price) == (
        Decimal("1000.00"), Decimal("1010.00"), Decimal("997.00"), Decimal("1005.00")
    )
    assert grouped.ohlc_completeness == "complete"
    assert report["2020-01-20"].close_price == grouped.close_price
    assert report["2020-01-20"].source_snapshot_hash == grouped.row_identity_sha256
    assert points["2020-01-26"].close_price is None
    assert points["2020-01-28"].close_price is None
    assert report["2020-01-26"].close_price is None
    indicators = derive_display_indicators(tuple(point.close_price for point in history.points))
    assert indicators.rsi14[19] is not None
    assert indicators.rsi14[25] is None


def _database(path, rows: int = 40, *, start: date = date(2020, 1, 1)) -> None:
    with sqlite3.connect(path) as conn:
        conn.execute(
            """CREATE TABLE daily_prices (
                日期 TEXT, 證券代號 TEXT, 證券名稱 TEXT,
                成交股數 INTEGER, 成交金額 REAL,
                開盤價 REAL, 最高價 REAL, 最低價 REAL, 收盤價 REAL,
                PRIMARY KEY (證券代號, 日期)
            )"""
        )
        conn.execute(
            """CREATE TABLE technical_indicators (
                日期 TEXT, 證券代號 TEXT, MA20 REAL, MA60 REAL, available_at TEXT,
                PRIMARY KEY (證券代號, 日期)
            )"""
        )
        for offset in range(rows):
            day = start + timedelta(days=offset)
            close = Decimal("100") + offset
            conn.execute(
                "INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    day.strftime("%Y%m%d"), "2330", "測試",
                    1000 + offset, str(close * 1000),
                    str(close - 1), str(close + 1), str(close - 2), str(close),
                ),
            )
            conn.execute(
                "INSERT INTO technical_indicators VALUES (?, ?, ?, ?, ?)",
                (day.strftime("%Y%m%d"), "2330", str(close - 10), str(close - 20), ""),
            )


def test_reads_display_history_and_separate_warmup_without_pit_claim(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=140)

    result = StockChartHistoryReadService(db_path).read_history(
        "2330", research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
        cutoff_date="20200519", limit=10
    )

    assert len(result.points) == 10
    assert len(result.warmup_points) == 130
    assert result.warmup_points[-1].data_date < result.points[0].data_date
    assert result.points[-1].data_date == "2020-05-19"
    assert result.points[0].close_price == Decimal("230.0")
    assert result.available_at is None
    assert result.quality == "unknown"
    assert result.freshness == "unknown"
    assert result.historical_pit_eligible is False
    assert result.source_id == "sqlite.daily_prices"
    assert len(result.source_identity_sha256) == 64
    assert result.points[0].quality == "unknown"
    assert result.points[0].ohlc_completeness == "complete"
    assert result.points[0].ma20 == Decimal("220.0")
    assert result.points[0].technical_source_id == "sqlite.technical_indicators"
    assert len(result.points[0].technical_row_identity_sha256) == 64


def test_default_reads_all_available_history_through_cutoff(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=1505)

    result = StockChartHistoryReadService(db_path).read_history(
        "2330", research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
        cutoff_date="2026-11-11"
    )

    assert len(result.points) == 1505
    assert result.warmup_points == ()
    assert result.points[0].data_date == "2020-01-01"
    assert result.points[-1].data_date == "2024-02-13"


def test_explicit_display_limit_remains_available(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=1505)

    result = StockChartHistoryReadService(db_path).read_history(
        "2330", research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
        cutoff_date="2026-11-11", limit=1500
    )

    assert len(result.points) == 1500
    assert len(result.warmup_points) == 5


def test_full_history_comparison_includes_dates_past_previous_index_cap(tmp_path):
    db_path = tmp_path / "market.sqlite"
    row_count = 5010
    start = date(2010, 1, 1)
    _database(db_path, rows=row_count, start=start)
    missing_day = start + timedelta(days=5005)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """CREATE TABLE market_indices (
                日期 TEXT, 指數名稱 TEXT, 收盤指數 REAL
            )"""
        )
        conn.executemany(
            "INSERT INTO market_indices VALUES (?, ?, ?)",
            [
                ((start + timedelta(days=offset)).strftime("%Y%m%d"), "TAIEX", 10000.0)
                for offset in range(row_count)
            ],
        )
        conn.execute(
            "DELETE FROM daily_prices WHERE 證券代號 = ? AND 日期 = ?",
            ("2330", missing_day.strftime("%Y%m%d")),
        )
        conn.execute(
            "DELETE FROM technical_indicators WHERE 證券代號 = ? AND 日期 = ?",
            ("2330", missing_day.strftime("%Y%m%d")),
        )

    result = StockChartHistoryReadService(db_path).read_history(
        "2330", research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
        cutoff_date=(start + timedelta(days=row_count - 1)).isoformat(),
    )

    assert len(result.points) == row_count - 1
    assert result.comparison_index_status == "observed"
    assert result.comparison_gap_dates == (missing_day.isoformat(),)


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"limit": 50001}, "invalid_limit"),
        ({"warmup_points": 99}, "invalid_warmup"),
        ({"warmup_points": 251}, "invalid_warmup"),
        ({"cutoff_date": "not-a-date"}, "invalid_cutoff"),
        ({"cutoff_date": "20200101junk"}, "invalid_cutoff"),
    ],
)
def test_rejects_invalid_query_bounds(tmp_path, kwargs, code):
    db_path = tmp_path / "market.sqlite"
    _database(db_path)

    with pytest.raises(StockChartHistoryReadError) as caught:
        StockChartHistoryReadService(db_path).read_history(
            "2330", research_context=_CURRENT_SCOPE, saved_projection_snapshot=False, **kwargs
        )

    assert caught.value.code == code


def test_reports_missing_database_with_explicit_error(tmp_path):
    service = StockChartHistoryReadService(tmp_path / "missing.sqlite")

    with pytest.raises(StockChartHistoryReadError) as caught:
        service.read_history(
            "2330", research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
            cutoff_date="2026-01-31"
        )

    assert caught.value.code == "read_failed"


@pytest.mark.parametrize(
    ("research_context", "saved_projection_snapshot", "code"),
    [
        (None, False, "scope_context_missing"),
        ({}, False, "scope_unrecognized"),
        ({"source_kind": "recommendation", "result_id": "saved"}, False, "saved_source_scope"),
        (_CURRENT_SCOPE | {"result_id": "saved"}, False, "saved_identity_present"),
        (_CURRENT_SCOPE, True, "saved_projection_forbidden"),
    ],
)
def test_fails_closed_for_saved_or_unknown_scope(
    tmp_path, research_context, saved_projection_snapshot, code
):
    db_path = tmp_path / "market.sqlite"
    _database(db_path)

    with pytest.raises(StockChartHistoryReadError) as caught:
        StockChartHistoryReadService(db_path).read_history(
            "2330",
            research_context=research_context,
            saved_projection_snapshot=saved_projection_snapshot,
            cutoff_date="2020-01-31",
        )

    assert caught.value.code == code


def test_accepts_explicit_latest_current_research_scope_without_saved_identity(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path)

    result = StockChartHistoryReadService(db_path).read_history(
        "2330",
        research_context={"source_kind": "explicit_latest_stock_research"},
        saved_projection_snapshot=False,
        cutoff_date="2020-01-31",
    )

    assert result.source_id == "sqlite.daily_prices"


def test_technical_row_hash_tracks_existing_ma_values(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=40)
    service = StockChartHistoryReadService(db_path)
    kwargs = {
        "research_context": _CURRENT_SCOPE,
        "saved_projection_snapshot": False,
        "cutoff_date": "2020-02-05",
        "limit": 10,
    }
    before = service.read_history("2330", **kwargs)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE technical_indicators SET MA20 = ? WHERE 證券代號 = ? AND 日期 = ?",
            ("999.5", "2330", "20200205"),
        )
    after = service.read_history("2330", **kwargs)

    assert before.points[-1].ma20 != after.points[-1].ma20
    assert before.points[-1].technical_row_identity_sha256 != after.points[-1].technical_row_identity_sha256
    assert before.source_identity_sha256 != after.source_identity_sha256


def test_missing_technical_date_keeps_ma_and_identity_empty(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=1)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "DELETE FROM technical_indicators WHERE 證券代號 = ? AND 日期 = ?",
            ("2330", "20200101"),
        )

    result = StockChartHistoryReadService(db_path).read_history(
        "2330", research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
        cutoff_date="2020-01-01"
    )

    assert result.points[0].ma20 is None
    assert result.points[0].ma60 is None
    assert result.points[0].technical_row_identity_sha256 == ""


def test_accepts_non_numeric_exchange_symbol(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=1)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("20200101", "00679B", "ETF", 1, 100, 99, 101, 98, 100),
        )

    result = StockChartHistoryReadService(db_path).read_history(
        "00679B",
        research_context=_CURRENT_SCOPE,
        saved_projection_snapshot=False,
        cutoff_date="2020-01-01",
    )

    assert result.stock_code == "00679B"
    assert result.points[0].source_id == "sqlite.daily_prices"


def test_preserves_cooperative_cancellation_exception(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path)

    with pytest.raises(ReadOperationCancelled):
        StockChartHistoryReadService(db_path).read_history(
            "2330",
            research_context=_CURRENT_SCOPE,
            saved_projection_snapshot=False,
            cutoff_date="2020-01-31",
            cancel_callback=lambda: True,
        )


def _index_table(conn):
    conn.execute(
        'CREATE TABLE market_indices (日期 TEXT, 指數名稱 TEXT, 收盤指數 REAL)'
    )


def test_index_comparison_reports_normalized_observed_and_gaps_without_changing_price_identity(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=5)
    service = StockChartHistoryReadService(db_path)
    kwargs = dict(research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
                  cutoff_date="2020-01-05", limit=5)
    before = service.read_history("2330", **kwargs)
    with sqlite3.connect(db_path) as conn:
        _index_table(conn)
        conn.executemany(
            'INSERT INTO market_indices VALUES (?, ?, ?)',
            [("20200101", "TAIEX", 100), ("2020-01-02", "TAIEX", 101),
             ("2020/01/03", "TAIEX", 102), ("20200105", "TAIEX", 103),
             ("20200104", "OTHER", 200), ("20200104", "TAIEX", 0)],
        )
    result = service.read_history("2330", **kwargs)
    assert result.comparison_index_status == "partial"  # 零指數值不可用，對照不完整。
    assert result.comparison_index_dates == (
        "2020-01-01", "2020-01-02", "2020-01-03", "2020-01-05"
    )
    assert result.comparison_gap_dates == ()
    assert result.source_identity_sha256 == before.source_identity_sha256
    assert len(result.comparison_index_identity_sha256) == 64


def test_index_comparison_marks_gap_only_for_index_date_missing_stock_price(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=4)
    with sqlite3.connect(db_path) as conn:
        _index_table(conn)
        conn.execute('DELETE FROM daily_prices WHERE 日期 = ?', ("20200102",))
        conn.executemany(
            'INSERT INTO market_indices VALUES (?, ?, ?)',
            [("20200101", "TAIEX", 100), ("20200102", "TAIEX", 101),
             ("20200103", "TAIEX", 102), ("20200104", "TAIEX", 103)],
        )
    result = StockChartHistoryReadService(db_path).read_history(
        "2330", research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
        cutoff_date="2020-01-04", limit=3,
    )
    assert result.comparison_index_status == "observed"
    assert result.comparison_gap_dates == ("2020-01-02",)


def test_index_comparison_unavailable_empty_and_bounded_partial_states(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path, rows=3)
    service = StockChartHistoryReadService(db_path)
    kwargs = dict(research_context=_CURRENT_SCOPE, saved_projection_snapshot=False,
                  cutoff_date="2020-01-03", limit=3)
    assert service.read_history("2330", **kwargs).comparison_index_status == "unavailable"
    with sqlite3.connect(db_path) as conn:
        _index_table(conn)
    assert service.read_history("2330", **kwargs).comparison_index_status == "empty"
    # 5001 duplicate rows fall within the visible date range; duplicates do not imply partial data.
    with sqlite3.connect(db_path) as conn:
        conn.executemany(
            'INSERT INTO market_indices VALUES (?, ?, ?)',
            [("20200102", "TAIEX", 100 + i) for i in range(5001)],
        )
    result = service.read_history("2330", **kwargs)
    assert result.comparison_index_status == "observed"
    assert result.comparison_index_dates == ("2020-01-02",)


def test_index_overlay_identity_does_not_change_saved_scope_rejection(tmp_path):
    db_path = tmp_path / "market.sqlite"
    _database(db_path)
    with pytest.raises(StockChartHistoryReadError) as caught:
        StockChartHistoryReadService(db_path).read_history(
            "2330", research_context=_CURRENT_SCOPE | {"result_id": "saved"},
            saved_projection_snapshot=False, cutoff_date="2020-01-31",
        )
    assert caught.value.code == "saved_identity_present"
