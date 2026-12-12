from contextlib import closing
from dataclasses import asdict
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from app_module.screener_custom_engine import (
    CustomScreenerQueryResult,
    FilterCriterionSpec,
    query_latest_screener_snapshot_date,
    run_custom_screener_query,
)
from data_module.fundamental_schema import apply_fundamental_schema


CUTOFF = "2026-10-01"
PE_LIMIT = FilterCriterionSpec("pe", "fundamental", "本益比", "<=", Decimal("20"))


def _insert_valuation(
    conn: sqlite3.Connection, as_of: str, available: str, value: str,
    version: str = "fixture", *, metric: str = "pe",
) -> None:
    conn.execute(
        "INSERT INTO fundamental_valuation_metrics "
        "(stock_code, as_of_date, available_date, metric_name, value, source, source_version, quality) "
        "VALUES ('2330', ?, ?, ?, ?, 'fixture', ?, 'observed')",
        (as_of, available, metric, value, version),
    )


@pytest.fixture
def market_db(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "twstock.sqlite"
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as conn, conn:
        apply_fundamental_schema(conn)
        conn.execute("CREATE TABLE daily_prices (stock_code TEXT, data_date, close_price TEXT, volume TEXT)")
        conn.execute("CREATE INDEX idx_prices_date ON daily_prices (data_date)")
        conn.execute("INSERT INTO daily_prices VALUES ('2330', ?, '100', '10000')", (CUTOFF,))
        _insert_valuation(conn, "2026-09-30", "2026-09-30", "12")
        _insert_valuation(conn, "2026-09-30", "2026-09-30", "1.5", metric="pb")
    return path


@pytest.mark.parametrize("extra", ["future_valuation", "late_publication", "future_iso_price", "future_compact_price"])
def test_historical_query_ignores_rows_outside_cutoff(market_db: Path, extra: str) -> None:
    before = run_custom_screener_query(market_db, (PE_LIMIT,), as_of_date=CUTOFF)
    assert [(row.stock_code, row.pe, row.pb) for row in before.rows] == [("2330", Decimal("12"), Decimal("1.5"))]

    with closing(sqlite3.connect(market_db)) as conn, conn:
        if extra == "future_valuation":
            _insert_valuation(conn, "2026-10-02", CUTOFF, "30")
            _insert_valuation(conn, "2026-10-02", CUTOFF, "5", metric="pb")
        elif extra == "late_publication":
            _insert_valuation(conn, CUTOFF, "2026-10-02", "27")
            _insert_valuation(conn, CUTOFF, "2026-10-02", "6", metric="pb")
        else:
            future_days = [date.fromisoformat(CUTOFF) + timedelta(days=offset) for offset in range(1, 31)]
            keys = [day.isoformat() if extra == "future_iso_price" else int(day.strftime("%Y%m%d")) for day in future_days]
            conn.executemany(
                "INSERT INTO daily_prices VALUES ('2330', ?, '999', '90000')",
                [(key,) for key in keys],
            )

    assert run_custom_screener_query(market_db, (PE_LIMIT,), as_of_date=CUTOFF) == before


def test_valuation_accepts_cutoff_and_picks_latest_available_revision_for_same_day(market_db: Path) -> None:
    with closing(sqlite3.connect(market_db)) as conn, conn:
        _insert_valuation(conn, "20261001", "20261001", "16", "00-latest")
        _insert_valuation(conn, CUTOFF, "2026-09-30", "14", "99-earlier")
    result = run_custom_screener_query(market_db, (PE_LIMIT,), as_of_date=CUTOFF)
    assert [row.pe for row in result.rows] == [Decimal("16")]


@pytest.mark.parametrize("as_of,available", [(CUTOFF, ""), (CUTOFF, "2026-09-31"), ("2026-09-31", CUTOFF)])
def test_valuation_with_unknown_or_invalid_dates_cannot_replace_known_value(
    market_db: Path, as_of: str, available: str,
) -> None:
    with closing(sqlite3.connect(market_db)) as conn, conn:
        _insert_valuation(conn, as_of, available, "55", "invalid-date")
    result = run_custom_screener_query(market_db, (PE_LIMIT,), as_of_date=CUTOFF)
    assert [row.pe for row in result.rows] == [Decimal("12")]


def test_legacy_valuation_without_availability_is_unknown(market_db: Path) -> None:
    with closing(sqlite3.connect(market_db)) as conn, conn:
        conn.execute("DROP TABLE fundamental_valuation_metrics")
        conn.execute("CREATE TABLE fundamental_valuation_metrics (stock_code, as_of_date, metric_name, value)")
        conn.execute("INSERT INTO fundamental_valuation_metrics VALUES ('2330', ?, 'pe', '12')", (CUTOFF,))
    result = run_custom_screener_query(market_db, (), as_of_date=CUTOFF)
    assert [(row.pe, row.pb) for row in result.rows] == [(None, None)]
    filtered = run_custom_screener_query(market_db, (PE_LIMIT,), as_of_date=CUTOFF)
    assert filtered.universe.price_available == 1
    assert not filtered.rows


def test_latest_valid_valuation_falls_back_to_older_year(market_db: Path) -> None:
    with closing(sqlite3.connect(market_db)) as conn, conn:
        conn.execute("DELETE FROM fundamental_valuation_metrics")
        _insert_valuation(conn, "2024-09-01", "20240902", "12")
        _insert_valuation(conn, "2024-09-01", "20240902", "1.5", metric="pb")
        _insert_valuation(conn, CUTOFF, CUTOFF, "NaN")
        _insert_valuation(conn, "20261001", "\t20261002", "99", "future-publication")
    result = run_custom_screener_query(market_db, (PE_LIMIT,), as_of_date=CUTOFF)
    assert [(row.pe, row.pb) for row in result.rows] == [(Decimal("12"), Decimal("1.5"))]


def test_legacy_revenue_without_availability_is_unknown(market_db: Path) -> None:
    with closing(sqlite3.connect(market_db)) as conn, conn:
        conn.execute("DROP TABLE fundamental_monthly_revenues")
        conn.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, revenue TEXT)")
        conn.execute("INSERT INTO fundamental_monthly_revenues VALUES ('2330', '2025-09', '100'), ('2330', '2026-09', '120')")
    result = run_custom_screener_query(market_db, (), as_of_date=CUTOFF)
    assert len(result.rows) == 1
    assert result.rows[0].revenue_yoy_pct is None


def test_mixed_price_date_formats_use_calendar_order_and_one_bar_per_day(market_db: Path) -> None:
    with closing(sqlite3.connect(market_db)) as conn, conn:
        history = [date.fromisoformat(CUTOFF) - timedelta(days=offset) for offset in range(1, 25)]
        conn.executemany(
            "INSERT INTO daily_prices VALUES ('2330', ?, ?, '10000')",
            [(day.isoformat(), str(99 - index)) for index, day in enumerate(history)],
        )
    before = run_custom_screener_query(market_db, (), as_of_date=CUTOFF)
    assert len(before.rows) == 1 and before.rows[0].momentum_20d_pct is not None
    with closing(sqlite3.connect(market_db)) as conn, conn:
        conn.executemany(
            "INSERT INTO daily_prices VALUES ('2330', ?, ?, '10000')",
            [(int(day.strftime("%Y%m%d")) if i % 2 else day.strftime("%Y%m%d"), str(99 - i))
             for i, day in enumerate(history)],
        )
    assert query_latest_screener_snapshot_date(market_db) == CUTOFF
    assert run_custom_screener_query(market_db, ()) == before
    assert run_custom_screener_query(market_db, (), as_of_date="20261001") == before


RSI_LIMIT = FilterCriterionSpec("rsi14", "price_tech", "RSI", "<=", Decimal("29.99"))
HISTORICAL_CRITERIA = {
    "technical": (RSI_LIMIT,),
    "mixed": (
        RSI_LIMIT,
        FilterCriterionSpec("rev_yoy", "fundamental", "月營收年增率", ">=", Decimal("5")),
        PE_LIMIT,
        FilterCriterionSpec("ytd_rev_yoy", "fundamental", "累計年增率", ">=", Decimal("3")),
        FilterCriterionSpec("rev_streak", "fundamental", "連增月數", ">=", Decimal("6")),
    ),
}


def _historical_market(path: Path, stock_count: int = 12, valuation_days: int = 450) -> None:
    cutoff = date.fromisoformat(CUTOFF)
    with closing(sqlite3.connect(path)) as conn, conn:
        apply_fundamental_schema(conn)
        conn.executescript("""
            CREATE TABLE daily_prices (stock_code TEXT, data_date, close_price TEXT, volume TEXT);
            CREATE INDEX idx_prices_date ON daily_prices (data_date);
            CREATE TABLE technical_indicators (stock_code TEXT, data_date TEXT, RSI14 TEXT);
            CREATE INDEX idx_technical_date ON technical_indicators (data_date);
        """)
        valuation_sql = (
            "INSERT INTO fundamental_valuation_metrics "
            "(stock_code, as_of_date, available_date, metric_name, value, source, source_version, quality) "
            "VALUES (?, ?, ?, ?, ?, 'fixture', ?, 'observed')"
        )
        revenue_sql = (
            "INSERT INTO fundamental_monthly_revenues "
            "(stock_code, period, as_of_date, available_date, revenue, source, source_version, quality) "
            "VALUES (?, ?, ?, ?, ?, 'fixture', ?, 'observed')"
        )
        for index in range(stock_count):
            code = str(1000 + index)
            conn.executemany(
                "INSERT INTO daily_prices VALUES (?, ?, ?, '12000')",
                ((code, (cutoff - timedelta(days=lag)).isoformat(), str(100 + index - lag)) for lag in range(30)),
            )
            conn.execute(
                "INSERT INTO technical_indicators VALUES (?, ?, ?)",
                (code, CUTOFF, "20" if index % 5 == 0 or index < 5 else "55"),
            )
            if index == 0:
                # 同一交易日包含 ISO、整數和空白鍵。技指須保持舊查詢的覆蓋順序。
                conn.execute("INSERT INTO daily_prices VALUES (?, 20261001, '100', '12000')", (code,))
                conn.execute("INSERT INTO technical_indicators VALUES (?, ' 20261001 ', '21')", (code,))
            raw_code = f" {code} " if index == 0 else code
            if index != 1:
                conn.executemany(
                    valuation_sql,
                    ((raw_code, day, day, metric, value, "original")
                     for offset in range(valuation_days)
                     for day in [(cutoff - timedelta(days=offset * 3)).isoformat()]
                     for metric, value in (("pe", str(15 + index % 7)), ("pb", "1.27"))),
                )
                conn.executemany(valuation_sql, [
                    (raw_code, "20261001", CUTOFF, "pe", "12.125", "revision-a"),
                    (raw_code, "2026-10-01", CUTOFF, "pe", "13.125", "revision-z"),
                    (raw_code, "20261001", CUTOFF, "pe", "14.125", "revision-z"),
                    (raw_code, " 20261001 " if index == 0 else "20261001", CUTOFF, " pb ", "1.125", "revision"),
                    (raw_code, CUTOFF, CUTOFF, "pe", "NaN", "revision-zz"),
                    (raw_code, CUTOFF, "2026-10-02", "pe", "88", "late"),
                    (raw_code, "2026-10-02", CUTOFF, "pb", "99", "future"),
                ] if index == 0 else [
                    (raw_code, CUTOFF, CUTOFF, "pe", str(12 + index % 12), "revision"),
                    (raw_code, CUTOFF, "2026-10-02", "pe", "88", "late"),
                ])
            if index != 2:
                conn.executemany(
                    revenue_sql,
                    ((raw_code, f"{year:04d}-{month:02d}", f"{year:04d}-{month:02d}-01",
                      f"{year:04d}-{month:02d}-10", str(100 * (year - 2014) + month), "original")
                     for year in range(2015, 2027) for month in range(1, 13)),
                )
                conn.executemany(revenue_sql, [
                    (raw_code, "2026-09", "2026-09-01", " 20260930 ", "1,250", "rev-z"),
                    (code, "2026-09", "2026-09-01", "20260930", "1,260", "rev-a"),
                    (raw_code, "2026-09", "2026-09-01", "20261002", "9999", "late"),
                    (raw_code, "2026-10", "2026-10-01", "20261002", "9999", "late"),
                ])


def _result_digest(result: CustomScreenerQueryResult) -> str:
    payload = json.dumps(asdict(result), ensure_ascii=False, sort_keys=True, default=str)
    return sha256(payload.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("mode", list(HISTORICAL_CRITERIA))
def test_multi_year_screener_matches_baseline(tmp_path: Path, mode: str) -> None:
    db_path = tmp_path / "db.sqlite"
    _historical_market(db_path)
    result = run_custom_screener_query(db_path, HISTORICAL_CRITERIA[mode], as_of_date=CUTOFF)
    # 基線 cc79e3225；摘要涵蓋完整 DTO、Decimal 表示、結果排序及每層漏斗。
    assert _result_digest(result) == {
        "technical": "66e7c0ddd0dc857b4c03ab6fb2f89c1bed9cb75d8b3e8b852e827d2aac6fc3d4",
        "mixed": "3b1c8176b8715719a1d718ce51f70d195abca36550d92d37c8f59fc21bf88c82",
    }[mode]
