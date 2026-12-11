from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import sqlite3

import pytest

from app_module.screener_custom_engine import (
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
