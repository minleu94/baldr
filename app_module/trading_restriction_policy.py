from __future__ import annotations

import contextlib
import json
from pathlib import Path
import sqlite3
from typing import Any


class TradingRestrictionProvider:
    """Provides trading restriction events from local database."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self._table_exists_cache: bool | None = None
        self._columns_cache: set[str] | None = None
        self._coverage_table_exists_cache: bool | None = None

    def _check_table_exists(self, conn: sqlite3.Connection) -> bool:
        if self._table_exists_cache is not None:
            return self._table_exists_cache

        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='microstructure_restriction_events'"
        ).fetchone()

        self._table_exists_cache = row is not None
        return self._table_exists_cache

    def _table_columns(self, conn: sqlite3.Connection) -> set[str]:
        if self._columns_cache is not None:
            return self._columns_cache
        rows = conn.execute("PRAGMA table_info(microstructure_restriction_events)").fetchall()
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
            WHERE family = 'trading_restriction'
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

    def get_restrictions(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        *,
        as_of_date: str | None = None,
    ) -> tuple[list[str], list[str]]:
        """
        Query restriction events overlapping (start_date, end_date].
        當事件表具備 `effective_to` 欄位時，按有效區間重疊判定（`effective_to` 為空視為未定結束日，
        保守判定為仍持續重疊）；具備 `available_date` 欄位時，以 `as_of_date`（預設 `end_date`）
        過濾歷史可得性。
        Returns:
            (restriction_types, diagnostics)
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
                has_effective_to = "effective_to" in columns
                has_available_date = "available_date" in columns

                conditions = ["stock_code = ?"]
                params: list[str] = [symbol]

                if has_effective_to:
                    # 區間 [effective_date, effective_to] 與查詢視窗 (start_date, end_date] 重疊
                    conditions.append(
                        "REPLACE(REPLACE(effective_date, '-', ''), '/', '') <= ?"
                    )
                    params.append(end_key)
                    conditions.append(
                        "(effective_to IS NULL OR TRIM(effective_to) = '' "
                        "OR REPLACE(REPLACE(effective_to, '-', ''), '/', '') > ?)"
                    )
                    params.append(start_key)
                else:
                    conditions.append(
                        "REPLACE(REPLACE(effective_date, '-', ''), '/', '') > ?"
                    )
                    params.append(start_key)
                    conditions.append(
                        "REPLACE(REPLACE(effective_date, '-', ''), '/', '') <= ?"
                    )
                    params.append(end_key)

                if has_available_date:
                    conditions.append(
                        "REPLACE(REPLACE(available_date, '-', ''), '/', '') <= ?"
                    )
                    params.append(as_of_key)

                query = (
                    "SELECT DISTINCT restriction_type "
                    "FROM microstructure_restriction_events "
                    f"WHERE {' AND '.join(conditions)}"
                )
                rows = conn.execute(query, tuple(params)).fetchall()
                diagnostics = self._coverage_diagnostics(conn, symbol, start_key, end_key)
                return list({str(row[0]) for row in rows}), diagnostics
        except sqlite3.OperationalError:
            return [], ["source_not_ingested"]

    def get_restrictions_on_date(
        self,
        symbol: str,
        target_date: str,
        *,
        as_of_date: str | None = None,
    ) -> tuple[list[str], list[str]]:
        """
        Query restriction events active on target_date.
        Returns:
            (restriction_types, diagnostics)
        """
        if not self.db_path.exists():
            return [], ["source_not_ingested"]

        target_key = self._date_key(target_date)
        as_of_key = self._date_key(as_of_date if as_of_date is not None else target_date)

        try:
            with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
                if not self._check_table_exists(conn):
                    return [], ["source_not_ingested"]

                columns = self._table_columns(conn)
                has_effective_to = "effective_to" in columns
                has_available_date = "available_date" in columns

                conditions = ["stock_code = ?"]
                params: list[str] = [symbol]

                if has_effective_to:
                    conditions.append(
                        "REPLACE(REPLACE(effective_date, '-', ''), '/', '') <= ?"
                    )
                    params.append(target_key)
                    conditions.append(
                        "(effective_to IS NULL OR TRIM(effective_to) = '' "
                        "OR REPLACE(REPLACE(effective_to, '-', ''), '/', '') >= ?)"
                    )
                    params.append(target_key)
                else:
                    conditions.append(
                        "REPLACE(REPLACE(effective_date, '-', ''), '/', '') = ?"
                    )
                    params.append(target_key)

                if has_available_date:
                    conditions.append(
                        "REPLACE(REPLACE(available_date, '-', ''), '/', '') <= ?"
                    )
                    params.append(as_of_key)

                query = (
                    "SELECT DISTINCT restriction_type "
                    "FROM microstructure_restriction_events "
                    f"WHERE {' AND '.join(conditions)}"
                )
                rows = conn.execute(query, tuple(params)).fetchall()
                diagnostics = self._coverage_diagnostics(conn, symbol, target_key, target_key)
                return list({str(row[0]) for row in rows}), diagnostics
        except sqlite3.OperationalError:
            return [], ["source_not_ingested"]

    @staticmethod
    def _date_key(value: Any) -> str:
        return str(value).strip().replace("-", "").replace("/", "")


class TradingRestrictionPolicy:
    """Policy for determining trading restrictions on a candidate."""

    def __init__(self, provider: TradingRestrictionProvider):
        self.provider = provider

    def check_restriction_gap(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        *,
        as_of_date: str | None = None,
    ) -> list[str]:
        """
        Check if any trading restriction happened between start_date (exclusive) and end_date (inclusive).
        Returns a list of warnings (e.g. trading_restriction_gap_detected).
        """
        restrictions, diagnostics = self.provider.get_restrictions(
            symbol, start_date, end_date, as_of_date=as_of_date
        )
        warnings = list(diagnostics)
        if restrictions:
            warnings.append("trading_restriction_gap_detected")
        return warnings

    def check_restrictions(
        self,
        symbol: str,
        target_date: str,
        *,
        as_of_date: str | None = None,
    ) -> list[str]:
        """
        Check if a symbol is restricted on target_date.
        Returns a list of rejection reason codes (e.g. rejected_price_limit_locked, rejected_trading_restricted).
        """
        restrictions, _ = self.provider.get_restrictions_on_date(
            symbol, target_date, as_of_date=as_of_date
        )
        reasons: list[str] = []
        for r in restrictions:
            r_lower = r.lower()
            if "limit_lock" in r_lower or "limit" in r_lower:
                reasons.append("rejected_price_limit_locked")
            else:
                reasons.append("rejected_trading_restricted")
        return sorted(list(set(reasons)))
