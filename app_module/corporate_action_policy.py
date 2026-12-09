from __future__ import annotations

import contextlib
import json
from pathlib import Path
import sqlite3
from typing import Any


class CorporateActionProvider:
    """Provides corporate action events from local database."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self._table_exists_cache: bool | None = None
        self._columns_cache: set[str] | None = None
        self._coverage_table_exists_cache: bool | None = None

    def _check_table_exists(self, conn: sqlite3.Connection) -> bool:
        if self._table_exists_cache is not None:
            return self._table_exists_cache

        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='corporate_action_events'"
        ).fetchone()

        self._table_exists_cache = row is not None
        return self._table_exists_cache

    def _table_columns(self, conn: sqlite3.Connection) -> set[str]:
        if self._columns_cache is not None:
            return self._columns_cache
        rows = conn.execute("PRAGMA table_info(corporate_action_events)").fetchall()
        self._columns_cache = {str(row[1]) for row in rows}
        return self._columns_cache

    def _has_coverage_table(self, conn: sqlite3.Connection) -> bool:
        if self._coverage_table_exists_cache is not None:
            return self._coverage_table_exists_cache
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='p0_shadow_source_coverage'"
        ).fetchone()
        self._coverage_table_exists_cache = row is not None
        return self._coverage_table_exists_cache

    def _coverage_diagnostics(
        self,
        conn: sqlite3.Connection,
        symbol: str,
        start_key: str,
        end_key: str,
    ) -> list[str]:
        if not self._has_coverage_table(conn):
            return []
        rows = conn.execute(
            """
            SELECT coverage_start_date, coverage_end_date, covered_symbols_json, full_market_claimed
            FROM p0_shadow_source_coverage
            WHERE family = 'corporate_action'
            """
        ).fetchall()
        if not rows:
            return ["source_not_ingested"]

        for cov_start, cov_end, symbols_json, full_market in rows:
            start_ok = not cov_start or self._date_key(cov_start) <= start_key
            end_ok = not cov_end or self._date_key(cov_end) >= end_key
            if not (start_ok and end_ok):
                continue
            if int(full_market or 0) == 1:
                return []
            try:
                covered = set(json.loads(str(symbols_json or "[]")))
            except json.JSONDecodeError:
                covered = set()
            if symbol in covered:
                return []
        return ["source_coverage_incomplete"]

    def get_ex_dividend_dates(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        *,
        as_of_date: str | None = None,
    ) -> tuple[list[str], list[str]]:
        """
        Query ex-dividend or ex-right events within (start_date, end_date].
        當事件表具備 `available_date` 欄位時，會以 `as_of_date`（預設 `end_date`）
        過濾歷史可得性，避免未來可得事件回漏至較早決策視窗。
        Returns:
            (dates, diagnostics)
        """
        if not self.db_path.exists():
            return [], ["source_not_ingested"]

        start_key = self._date_key(start_date)
        end_key = self._date_key(end_date)
        as_of_key = self._date_key(as_of_date if as_of_date is not None else end_date)

        try:
            with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
                if not self._check_table_exists(conn):
                    return [], ["source_not_ingested"]

                columns = self._table_columns(conn)
                if "available_date" in columns:
                    rows = conn.execute(
                        """
                        SELECT DISTINCT event_date
                        FROM corporate_action_events
                        WHERE stock_code = ?
                          AND event_type IN ('ex_dividend', 'ex_right', 'capital_reduction')
                          AND REPLACE(REPLACE(event_date, '-', ''), '/', '') > ?
                          AND REPLACE(REPLACE(event_date, '-', ''), '/', '') <= ?
                          AND REPLACE(REPLACE(available_date, '-', ''), '/', '') <= ?
                        """,
                        (symbol, start_key, end_key, as_of_key),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT event_date
                        FROM corporate_action_events
                        WHERE stock_code = ?
                          AND event_type IN ('ex_dividend', 'ex_right', 'capital_reduction')
                          AND REPLACE(REPLACE(event_date, '-', ''), '/', '') > ?
                          AND REPLACE(REPLACE(event_date, '-', ''), '/', '') <= ?
                        """,
                        (symbol, start_key, end_key),
                    ).fetchall()
                dates = [str(row[0]) for row in rows]
                diagnostics = self._coverage_diagnostics(conn, symbol, start_key, end_key)
                return dates, diagnostics
        except sqlite3.OperationalError:
            return [], ["source_not_ingested"]

    @staticmethod
    def _date_key(value: Any) -> str:
        return str(value).strip().replace("-", "").replace("/", "")


class CorporateActionPolicy:
    """Policy for determining if forward performance is affected by corporate actions."""

    def __init__(self, provider: CorporateActionProvider):
        self.provider = provider

    def check_corporate_action_gap(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        *,
        as_of_date: str | None = None,
    ) -> list[str]:
        """
        Check if any corporate action gap happened between start_date (exclusive) and end_date (inclusive).
        Returns a list of warnings.
        """
        dates, diagnostics = self.provider.get_ex_dividend_dates(
            symbol, start_date, end_date, as_of_date=as_of_date
        )
        warnings = list(diagnostics)
        if dates:
            warnings.append("corporate_action_gap_detected")
        return warnings
