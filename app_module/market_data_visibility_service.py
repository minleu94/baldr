"""市場資料可見性唯讀服務。

本服務只從 SQLite 建立研究摘要；不建立資料表、不回填資料，也不觸發抓取器。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app_module.market_data_visibility_dtos import (
    CurrentUnknownAvailabilityPresence,
    CurrentFundamentalObservationsSummary,
    InstitutionalFlowMarketSummary,
    MarketDataVisibilitySummary,
    MonthlyRevenueBreadthSummary,
    SourceVisibilityStatus,
    VisibilityCategoryCount,
)


_TAIPEI = ZoneInfo("Asia/Taipei")
_MISSING_WARNING = "本次沒有符合摘要條件的資料列"
_SOURCE_LABELS = {
    "fundamental_monthly_revenues": "月營收",
    "fundamental_statement_items": "季財報項目",
    "institutional_flows": "三大法人",
    "credit_transactions": "信用交易",
    "tdcc_shareholding": "集保股權分散",
    "broker_flows": "券商分點",
}
_SOURCE_ORDER = tuple(_SOURCE_LABELS)


class _VisibilityReadError(RuntimeError):
    pass


class MarketDataVisibilityService:
    def __init__(
        self,
        db_file: Path,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._db_file = Path(db_file)
        self._clock = clock or (lambda: datetime.now(_TAIPEI))

    def build_summary(self, *, as_of_date: date) -> MarketDataVisibilitySummary:
        current_store_visible = _is_current_taipei_date(as_of_date, self._clock)
        try:
            with closing(self._connect_read_only()) as conn:
                revenue_rows, revenue_error = self._load_rows(
                    conn,
                    """
                    SELECT stock_code, period, as_of_date, announced_date, available_date, revenue,
                           source, source_version, quality, created_at
                    FROM fundamental_monthly_revenues
                    """,
                )
                statement_status = self._load_statement_status(conn, as_of_date)
                current_observations = self._load_current_observations_summary(
                    conn, as_of_date
                )
                (
                    institutional_rows,
                    institutional_error,
                    institutional_has_source_version,
                ) = self._load_rows_with_optional_source_version(
                    conn,
                    versioned_query="""
                    SELECT stock_code, decision_date, available_date, source_version, quality,
                           foreign_investor_net, investment_trust_net, dealer_net
                    FROM institutional_flows
                    """,
                    fallback_query="""
                    SELECT stock_code, decision_date, available_date, quality,
                           foreign_investor_net, investment_trust_net, dealer_net
                    FROM institutional_flows
                    """,
                )
                (
                    credit_rows,
                    credit_error,
                    credit_has_source_version,
                ) = self._load_rows_with_optional_source_version(
                    conn,
                    versioned_query="""
                    SELECT stock_code, decision_date, available_date, source_version, quality
                    FROM credit_transactions
                    """,
                    fallback_query="""
                    SELECT stock_code, decision_date, available_date, quality
                    FROM credit_transactions
                    """,
                )
                (
                    tdcc_rows,
                    tdcc_error,
                    tdcc_has_source_version,
                ) = self._load_rows_with_optional_source_version(
                    conn,
                    versioned_query="""
                    SELECT stock_code, decision_date, available_date, source_version, quality
                    FROM tdcc_shareholding
                    """,
                    fallback_query="""
                    SELECT stock_code, decision_date, available_date, quality
                    FROM tdcc_shareholding
                    """,
                )
                broker_rows, broker_error = self._load_rows(
                    conn,
                    'SELECT 證券代號 AS stock_code, 日期 AS decision_date FROM broker_flows',
                )
        except (sqlite3.Error, OSError, _VisibilityReadError) as exc:
            return self._missing_summary(as_of_date, f"資料庫無法唯讀開啟：{exc}")

        legal_revenue_rows = _latest_legal_revenue_revisions(
            revenue_rows,
            as_of_date=as_of_date,
        )
        legal_institutional_rows = _legal_dated_rows(
            institutional_rows,
            as_of_date=as_of_date,
        )
        legal_credit_rows = _legal_dated_rows(credit_rows, as_of_date=as_of_date)
        legal_tdcc_rows = _legal_dated_rows(tdcc_rows, as_of_date=as_of_date)
        legal_broker_rows = _legal_observation_rows(broker_rows, as_of_date=as_of_date)

        institutional_unknown_availability = (
            _current_unknown_availability_presence(
                institutional_rows,
                observation_key="decision_date",
                as_of_date=as_of_date,
            )
            if current_store_visible and institutional_error is None
            else None
        )
        credit_unknown_availability = (
            _current_unknown_availability_presence(
                credit_rows,
                observation_key="decision_date",
                as_of_date=as_of_date,
            )
            if current_store_visible and credit_error is None
            else None
        )
        tdcc_unknown_availability = (
            _current_unknown_availability_presence(
                tdcc_rows,
                observation_key="decision_date",
                as_of_date=as_of_date,
            )
            if current_store_visible and tdcc_error is None
            else None
        )

        monthly_revenue = _monthly_revenue_summary(legal_revenue_rows)
        institutional_missing_warning = institutional_error or _no_qualified_rows_warning(
            institutional_unknown_availability
        )
        institutional_flow = _institutional_flow_summary(
            legal_institutional_rows,
            missing_warning=institutional_missing_warning,
        )
        statuses = (
            _source_status(
                source_id="fundamental_monthly_revenues",
                as_of_date=as_of_date,
                rows=legal_revenue_rows,
                observation_key="period",
                error=revenue_error,
                summary_quality=monthly_revenue.quality,
            ),
            statement_status,
            _source_status(
                source_id="institutional_flows",
                as_of_date=as_of_date,
                rows=legal_institutional_rows,
                observation_key="decision_date",
                error=institutional_error,
                summary_quality=institutional_flow.quality,
                missing_warning=institutional_missing_warning,
                current_unknown_availability_presence=institutional_unknown_availability,
                source_version_available=institutional_has_source_version,
            ),
            _source_status(
                source_id="credit_transactions",
                as_of_date=as_of_date,
                rows=legal_credit_rows,
                observation_key="decision_date",
                error=credit_error,
                current_unknown_availability_presence=credit_unknown_availability,
                source_version_available=credit_has_source_version,
            ),
            _source_status(
                source_id="tdcc_shareholding",
                as_of_date=as_of_date,
                rows=legal_tdcc_rows,
                observation_key="decision_date",
                error=tdcc_error,
                current_unknown_availability_presence=tdcc_unknown_availability,
                source_version_available=tdcc_has_source_version,
            ),
            _source_status(
                source_id="broker_flows",
                as_of_date=as_of_date,
                rows=legal_broker_rows,
                observation_key="decision_date",
                error=broker_error,
                has_available_date=False,
            ),
        )
        overall_quality = _overall_quality(statuses)
        warnings = _unique_warnings(status.warnings for status in statuses)
        return MarketDataVisibilitySummary(
            as_of_date=as_of_date.isoformat(),
            monthly_revenue=monthly_revenue,
            institutional_flow=institutional_flow,
            source_statuses=statuses,
            overall_quality=overall_quality,
            warnings=warnings,
            current_fundamental_observations=current_observations,
        )

    def _connect_read_only(self) -> sqlite3.Connection:
        uri = f"{self._db_file.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        query_only = conn.execute("PRAGMA query_only").fetchone()
        if query_only is None or int(query_only[0]) != 1:
            conn.close()
            raise _VisibilityReadError("SQLite query_only 未啟用")
        return conn

    @staticmethod
    def _load_statement_status(
        conn: sqlite3.Connection, as_of_date: date
    ) -> SourceVisibilityStatus:
        source_id = "fundamental_statement_items"
        try:
            row = conn.execute(
                """
                SELECT COUNT(*),
                       COUNT(DISTINCT NULLIF(TRIM(stock_code), '')),
                       MAX(period),
                       MAX(available_date),
                       SUM(CASE WHEN lower(trim(coalesce(quality, ''))) != 'observed'
                                THEN 1 ELSE 0 END),
                       SUM(CASE WHEN announced_date IS NULL
                                     OR trim(announced_date) = ''
                                THEN 1 ELSE 0 END)
                FROM fundamental_statement_items
                WHERE available_date <= ? AND as_of_date <= ?
                """,
                (as_of_date.isoformat(), as_of_date.isoformat()),
            ).fetchone()
        except sqlite3.Error as exc:
            return _statement_status_missing(
                as_of_date, f"資料表或 schema 無法讀取：{exc}"
            )
        source_version_counts: tuple[VisibilityCategoryCount, ...] | None = None
        source_version_warning: str | None = None
        try:
            version_rows = conn.execute(
                """
                SELECT source_version, COUNT(*) AS row_count
                FROM fundamental_statement_items
                WHERE available_date <= ? AND as_of_date <= ?
                GROUP BY source_version
                ORDER BY source_version
                """,
                (as_of_date.isoformat(), as_of_date.isoformat()),
            ).fetchall()
            source_version_counts = tuple(
                VisibilityCategoryCount(
                    value=(
                        str(version_row["source_version"]).strip()
                        if version_row["source_version"] is not None
                        else None
                    )
                    or None,
                    row_count=int(version_row["row_count"] or 0),
                )
                for version_row in version_rows
            )
        except sqlite3.Error as exc:
            source_version_warning = (
                "來源版本欄位缺漏，版本資訊未知"
                if "no such column: source_version" in str(exc).lower()
                else "來源版本分布無法讀取；版本資訊未知"
            )
        if row is None or int(row[0] or 0) == 0:
            warning = _MISSING_WARNING
            if source_version_warning:
                warning = f"{warning}；{source_version_warning}"
            return _statement_status_missing(as_of_date, warning)
        degraded_count = int(row[4] or 0)
        quality = "DEGRADED" if degraded_count else "OBSERVED"
        warning = (
            "來源資料已標記 degraded"
            if degraded_count
            else "資料可見但未完成來源資格驗收"
        )
        missing_announcement_count = int(row[5] or 0)
        warnings = [warning]
        if missing_announcement_count:
            warnings.append(
                f"公告日缺漏 {missing_announcement_count:,}/{int(row[0]):,}"
            )
        warnings.append("license／coverage／PIT 尚未由此狀態驗收")
        if source_version_warning:
            warnings.append(source_version_warning)
        return SourceVisibilityStatus(
            source_id=source_id,
            display_name=_SOURCE_LABELS[source_id],
            as_of_date=as_of_date.isoformat(),
            latest_observation_date=str(row[2]) if row[2] is not None else None,
            available_date=str(row[3]) if row[3] is not None else None,
            row_count=int(row[0]),
            stock_count=int(row[1] or 0),
            quality=quality,
            pit_status="historical_pit_unverified",
            eligibility="research_only",
            warnings=tuple(warnings),
            source_version_counts=source_version_counts,
        )

    @staticmethod
    def _load_current_observations_summary(
        conn: sqlite3.Connection, as_of_date: date
    ) -> CurrentFundamentalObservationsSummary:
        """以 SQL 聚合讀取現況基本面；不載入或回傳金融數值欄位。"""
        cutoff = as_of_date.isoformat()
        try:
            totals = conn.execute(
                """
                SELECT COUNT(*) AS row_count,
                       COUNT(DISTINCT stock_code) AS stock_count,
                       SUM(CASE WHEN basis_verified = 1 THEN 1 ELSE 0 END)
                           AS basis_verified_count,
                       SUM(CASE WHEN basis_verified = 0 THEN 1 ELSE 0 END)
                           AS basis_unverified_count,
                       SUM(CASE WHEN basis_verified IS NULL
                                      OR basis_verified NOT IN (0, 1)
                                THEN 1 ELSE 0 END) AS basis_unknown_count,
                       SUM(CASE WHEN aggregate_feature_eligible = 1
                                THEN 1 ELSE 0 END) AS aggregate_eligible_count,
                       SUM(CASE WHEN aggregate_feature_eligible = 0
                                THEN 1 ELSE 0 END) AS aggregate_ineligible_count,
                       SUM(CASE WHEN aggregate_feature_eligible IS NULL
                                      OR aggregate_feature_eligible NOT IN (0, 1)
                                THEN 1 ELSE 0 END) AS aggregate_unknown_count,
                       SUM(CASE WHEN source_available_at IS NOT NULL
                                      AND trim(source_available_at) != ''
                                THEN 1 ELSE 0 END) AS available_at_known_count,
                       SUM(CASE WHEN source_available_at IS NULL
                                      OR trim(source_available_at) = ''
                                THEN 1 ELSE 0 END) AS available_at_missing_count,
                       SUM(CASE WHEN source_available_at IS NOT NULL
                                      AND trim(source_available_at) != ''
                                      AND substr(trim(source_available_at), 1, 10) > ?
                                THEN 1 ELSE 0 END) AS available_at_after_as_of_count,
                       MAX(as_of_date) AS latest_as_of_date,
                       MAX(observed_at) AS latest_observed_at,
                       MAX(NULLIF(trim(source_available_at), ''))
                           AS latest_source_available_at
                FROM fundamental_current_observations
                WHERE as_of_date <= ?
                """,
                (cutoff, cutoff),
            ).fetchone()
            category_rows = conn.execute(
                """
                SELECT market, kind, source, source_version, period_basis, COUNT(*) AS row_count
                FROM fundamental_current_observations
                WHERE as_of_date <= ?
                GROUP BY market, kind, source, source_version, period_basis
                """,
                (cutoff,),
            ).fetchall()
        except sqlite3.Error as exc:
            return CurrentFundamentalObservationsSummary(
                as_of_date=cutoff,
                state="unavailable",
                row_count=None,
                stock_count=None,
                eligibility="research_only",
                pit_status="historical_pit_unverified",
                warnings=(f"資料表或 schema 無法讀取：{exc}",),
            )

        row_count = int(totals["row_count"] or 0) if totals is not None else 0
        if row_count == 0:
            return CurrentFundamentalObservationsSummary(
                as_of_date=cutoff,
                state="empty",
                row_count=0,
                stock_count=0,
                basis_verified_count=0,
                basis_unverified_count=0,
                basis_unknown_count=0,
                aggregate_feature_eligible_count=0,
                aggregate_feature_ineligible_count=0,
                aggregate_feature_eligibility_unknown_count=0,
                source_available_at_known_count=0,
                source_available_at_missing_count=0,
                source_available_at_after_as_of_date_count=0,
                eligibility="research_only",
                pit_status="missing",
                warnings=(_MISSING_WARNING,),
            )

        categories = _current_observation_category_counts(category_rows)
        verified_count = int(totals["basis_verified_count"] or 0)
        unverified_count = int(totals["basis_unverified_count"] or 0)
        eligible_count = int(totals["aggregate_eligible_count"] or 0)
        warnings = [
            "現況觀測不等於已完成來源資格驗收",
            "available-at、PIT、授權與市場 coverage 尚未由此摘要驗收",
        ]
        if unverified_count:
            warnings.append(f"欄位基準未驗證 {unverified_count:,}/{row_count:,}")
        if eligible_count:
            warnings.append(
                "表內 aggregate feature 標記不會改變此來源的 research-only 資格"
            )
        return CurrentFundamentalObservationsSummary(
            as_of_date=cutoff,
            state="available",
            row_count=row_count,
            stock_count=int(totals["stock_count"] or 0),
            market_counts=categories["market"],
            kind_counts=categories["kind"],
            source_counts=categories["source"],
            source_version_counts=categories["source_version"],
            period_basis_counts=categories["period_basis"],
            basis_verified_count=verified_count,
            basis_unverified_count=unverified_count,
            basis_unknown_count=int(totals["basis_unknown_count"] or 0),
            aggregate_feature_eligible_count=eligible_count,
            aggregate_feature_ineligible_count=int(
                totals["aggregate_ineligible_count"] or 0
            ),
            aggregate_feature_eligibility_unknown_count=int(
                totals["aggregate_unknown_count"] or 0
            ),
            source_available_at_known_count=int(
                totals["available_at_known_count"] or 0
            ),
            source_available_at_missing_count=int(
                totals["available_at_missing_count"] or 0
            ),
            source_available_at_after_as_of_date_count=int(
                totals["available_at_after_as_of_count"] or 0
            ),
            latest_as_of_date=(
                str(totals["latest_as_of_date"])
                if totals["latest_as_of_date"] is not None
                else None
            ),
            latest_observed_at=(
                str(totals["latest_observed_at"])
                if totals["latest_observed_at"] is not None
                else None
            ),
            latest_source_available_at=(
                str(totals["latest_source_available_at"])
                if totals["latest_source_available_at"] is not None
                else None
            ),
            eligibility="research_only",
            pit_status="historical_pit_unverified",
            warnings=tuple(warnings),
        )

    @staticmethod
    def _load_rows(
        conn: sqlite3.Connection,
        query: str,
    ) -> tuple[tuple[dict[str, Any], ...], str | None]:
        try:
            return tuple(dict(row) for row in conn.execute(query).fetchall()), None
        except sqlite3.Error as exc:
            return (), f"資料表或 schema 無法讀取：{exc}"

    @staticmethod
    def _load_rows_with_optional_source_version(
        conn: sqlite3.Connection,
        *,
        versioned_query: str,
        fallback_query: str,
    ) -> tuple[tuple[dict[str, Any], ...], str | None, bool | None]:
        rows, error = MarketDataVisibilityService._load_rows(conn, versioned_query)
        if error is None:
            return rows, None, True
        if "no such column: source_version" not in error.lower():
            return rows, error, None
        fallback_rows, fallback_error = MarketDataVisibilityService._load_rows(
            conn, fallback_query
        )
        return fallback_rows, fallback_error, False

    @staticmethod
    def _missing_summary(as_of_date: date, warning: str) -> MarketDataVisibilitySummary:
        statuses = tuple(
            SourceVisibilityStatus(
                source_id=source_id,
                display_name=_SOURCE_LABELS[source_id],
                as_of_date=as_of_date.isoformat(),
                latest_observation_date=None,
                available_date=None,
                row_count=0,
                stock_count=0,
                quality="MISSING",
                pit_status="missing",
                eligibility="none",
                warnings=(warning,),
                freshness_status="unavailable",
            )
            for source_id in _SOURCE_ORDER
        )
        return MarketDataVisibilitySummary(
            as_of_date=as_of_date.isoformat(),
            monthly_revenue=_missing_revenue_summary(warning),
            institutional_flow=_missing_institutional_summary(warning),
            source_statuses=statuses,
            overall_quality="MISSING",
            warnings=(warning,),
            current_fundamental_observations=CurrentFundamentalObservationsSummary(
                as_of_date=as_of_date.isoformat(),
                state="unavailable",
                row_count=None,
                stock_count=None,
                eligibility="research_only",
                pit_status="historical_pit_unverified",
                warnings=(warning,),
            ),
        )


def _latest_legal_revenue_revisions(
    rows: Iterable[dict[str, Any]],
    *,
    as_of_date: date,
) -> tuple[dict[str, Any], ...]:
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        available = _parse_iso_date(row.get("available_date"))
        observation = _parse_iso_date(row.get("as_of_date"))
        period = str(row.get("period") or "")
        stock_code = str(row.get("stock_code") or "")
        if (
            available is None
            or observation is None
            or available > as_of_date
            or observation > as_of_date
            or not stock_code
            or not _valid_period(period)
        ):
            continue
        key = (stock_code, period)
        candidate_order = (
            available.isoformat(),
            str(row.get("created_at") or ""),
            str(row.get("source_version") or ""),
        )
        current = latest.get(key)
        if current is None or candidate_order > current["_revision_order"]:
            selected = dict(row)
            selected["_revision_order"] = candidate_order
            latest[key] = selected
    return tuple(
        latest[key]
        for key in sorted(latest, key=lambda item: (item[1], item[0]))
    )


def _legal_dated_rows(
    rows: Iterable[dict[str, Any]],
    *,
    as_of_date: date,
) -> tuple[dict[str, Any], ...]:
    legal: list[dict[str, Any]] = []
    for row in rows:
        observation = _parse_iso_date(row.get("decision_date"))
        available = _parse_iso_date(row.get("available_date"))
        if (
            observation is None
            or available is None
            or observation > as_of_date
            or available > as_of_date
        ):
            continue
        legal.append(row)
    return tuple(legal)


def _is_current_taipei_date(
    as_of_date: date,
    clock: Callable[[], datetime],
) -> bool:
    try:
        now = clock()
    except Exception:  # noqa: BLE001 - 時鐘無法確認時，不投影目前存量。
        return False
    if now.tzinfo is None or now.utcoffset() is None:
        return False
    return now.astimezone(_TAIPEI).date() == as_of_date


def _current_unknown_availability_presence(
    rows: Iterable[dict[str, Any]],
    *,
    observation_key: str,
    as_of_date: date,
) -> CurrentUnknownAvailabilityPresence:
    unknown_availability_rows = tuple(
        row
        for row in rows
        if (observation := _parse_iso_date(row.get(observation_key))) is not None
        and observation <= as_of_date
        and _parse_iso_date(row.get("available_date")) is None
    )
    observation_dates = tuple(
        str(row[observation_key]) for row in unknown_availability_rows
    )
    stock_codes = {
        str(row.get("stock_code") or "").strip()
        for row in unknown_availability_rows
        if str(row.get("stock_code") or "").strip()
    }
    return CurrentUnknownAvailabilityPresence(
        row_count=len(unknown_availability_rows),
        stock_count=len(stock_codes),
        latest_observation_date=max(observation_dates) if observation_dates else None,
    )


def _no_qualified_rows_warning(
    presence: CurrentUnknownAvailabilityPresence | None,
) -> str:
    if presence is None or presence.row_count == 0:
        return _MISSING_WARNING
    return (
        f"目前有 {presence.row_count:,} 列有效觀測日內的資料缺少或有無效可得日期，"
        f"資料日截至 {presence.latest_observation_date or '未確認'}；未納入本次摘要"
    )


def _legal_observation_rows(
    rows: Iterable[dict[str, Any]],
    *,
    as_of_date: date,
) -> tuple[dict[str, Any], ...]:
    return tuple(
        row
        for row in rows
        if (observed := _parse_iso_date(row.get("decision_date"))) is not None
        and observed <= as_of_date
    )


def _monthly_revenue_summary(
    rows: tuple[dict[str, Any], ...],
) -> MonthlyRevenueBreadthSummary:
    if not rows:
        return _missing_revenue_summary(_MISSING_WARNING)
    latest_period = max(str(row["period"]) for row in rows)
    previous_period = _shift_period(latest_period, months=-1)
    year_ago_period = _shift_period(latest_period, months=-12)
    by_key = {
        (str(row["stock_code"]), str(row["period"])): row for row in rows
    }
    latest_rows = tuple(row for row in rows if row["period"] == latest_period)
    mom_comparable = 0
    mom_positive = 0
    yoy_comparable = 0
    yoy_positive = 0
    invalid_value_seen = False
    for current_row in latest_rows:
        stock_code = str(current_row["stock_code"])
        current = _decimal_or_none(current_row.get("revenue"))
        previous = _decimal_or_none(
            by_key.get((stock_code, previous_period), {}).get("revenue")
        )
        year_ago = _decimal_or_none(
            by_key.get((stock_code, year_ago_period), {}).get("revenue")
        )
        if current is None:
            invalid_value_seen = True
            continue
        if previous is not None:
            mom_comparable += 1
            mom_positive += int(current > previous)
        if year_ago is not None:
            yoy_comparable += 1
            yoy_positive += int(current > year_ago)
    degraded = invalid_value_seen or any(
        str(row.get("quality") or "").lower() != "observed" for row in rows
    )
    warnings: list[str] = []
    if degraded:
        warnings.append("historical_pit_unverified")
    if mom_comparable == 0:
        warnings.append("月增率缺少可比較基期")
    if yoy_comparable == 0:
        warnings.append("年增率缺少可比較基期")
    return MonthlyRevenueBreadthSummary(
        latest_period=latest_period,
        stock_count=len({str(row["stock_code"]) for row in latest_rows}),
        mom_comparable_count=mom_comparable,
        mom_positive_count=mom_positive,
        mom_positive_ratio_bp=_ratio_bp(mom_positive, mom_comparable),
        yoy_comparable_count=yoy_comparable,
        yoy_positive_count=yoy_positive,
        yoy_positive_ratio_bp=_ratio_bp(yoy_positive, yoy_comparable),
        quality="DEGRADED" if degraded else "OBSERVED",
        warnings=tuple(warnings),
    )


def _institutional_flow_summary(
    rows: tuple[dict[str, Any], ...],
    *,
    missing_warning: str = _MISSING_WARNING,
) -> InstitutionalFlowMarketSummary:
    if not rows:
        return _missing_institutional_summary(missing_warning)
    latest_date = max(str(row["decision_date"]) for row in rows)
    latest_rows = tuple(row for row in rows if row["decision_date"] == latest_date)
    required = (
        "foreign_investor_net",
        "investment_trust_net",
        "dealer_net",
    )
    values: dict[str, int] = {}
    for field in required:
        field_values = [_integer_or_none(row.get(field)) for row in latest_rows]
        if any(value is None for value in field_values):
            return InstitutionalFlowMarketSummary(
                latest_date=latest_date,
                stock_count=len({str(row["stock_code"]) for row in latest_rows}),
                foreign_net_shares=None,
                investment_trust_net_shares=None,
                dealer_net_shares=None,
                quality="DEGRADED",
                warnings=("三大法人淨買賣欄位缺值",),
            )
        values[field] = sum(value for value in field_values if value is not None)
    degraded = any(
        str(row.get("quality") or "").lower() != "observed" for row in latest_rows
    )
    return InstitutionalFlowMarketSummary(
        latest_date=latest_date,
        stock_count=len({str(row["stock_code"]) for row in latest_rows}),
        foreign_net_shares=values["foreign_investor_net"],
        investment_trust_net_shares=values["investment_trust_net"],
        dealer_net_shares=values["dealer_net"],
        quality="DEGRADED" if degraded else "OBSERVED",
        warnings=("來源品質降級",) if degraded else (),
    )


def _source_status(
    *,
    source_id: str,
    as_of_date: date,
    rows: tuple[dict[str, Any], ...],
    observation_key: str,
    error: str | None,
    summary_quality: str | None = None,
    has_available_date: bool = True,
    missing_warning: str = _MISSING_WARNING,
    current_unknown_availability_presence: CurrentUnknownAvailabilityPresence | None = None,
    source_version_available: bool | None = None,
) -> SourceVisibilityStatus:
    if not rows:
        warning = error or missing_warning
        if source_version_available is False:
            warning = f"{warning}；來源版本欄位缺漏，版本資訊未知"
        return SourceVisibilityStatus(
            source_id=source_id,
            display_name=_SOURCE_LABELS[source_id],
            as_of_date=as_of_date.isoformat(),
            latest_observation_date=None,
            available_date=None,
            row_count=0,
            stock_count=0,
            quality="MISSING",
            pit_status="missing",
            eligibility="none",
            warnings=(warning,),
            current_unknown_availability_presence=current_unknown_availability_presence,
            freshness_status="unavailable",
        )
    latest_observation = max(str(row[observation_key]) for row in rows)
    available_dates = tuple(
        str(row["available_date"])
        for row in rows
        if row.get("available_date") is not None
    )
    quality = summary_quality or (
        "DEGRADED"
        if any(str(row.get("quality") or "").lower() != "observed" for row in rows)
        else "OBSERVED"
    )
    warnings: tuple[str, ...] = ()
    pit_status = "verified"
    if not has_available_date:
        quality = "DEGRADED"
        pit_status = "observation_date_only"
        warnings = ("來源未提供 available_date；僅供可見性研究",)
    elif quality == "DEGRADED":
        pit_status = "historical_pit_unverified"
        warnings = ("historical_pit_unverified",)
    if rows and "announced_date" in rows[0]:
        missing_announcement_count = sum(
            row.get("announced_date") is None
            or not str(row.get("announced_date") or "").strip()
            for row in rows
        )
        if missing_announcement_count:
            warnings = (*warnings, f"公告日缺漏 {missing_announcement_count:,}/{len(rows):,}")
    if source_version_available is False:
        warnings = (*warnings, "來源版本欄位缺漏，版本資訊未知")
    return SourceVisibilityStatus(
        source_id=source_id,
        display_name=_SOURCE_LABELS[source_id],
        as_of_date=as_of_date.isoformat(),
        latest_observation_date=latest_observation,
        available_date=max(available_dates) if available_dates else None,
        row_count=len(rows),
        stock_count=len({str(row.get("stock_code") or "") for row in rows}),
        quality=quality,
        pit_status=pit_status,
        eligibility="research_only",
        warnings=warnings,
        current_unknown_availability_presence=current_unknown_availability_presence,
        source_version_counts=_source_version_counts(rows),
    )


def _missing_revenue_summary(warning: str) -> MonthlyRevenueBreadthSummary:
    return MonthlyRevenueBreadthSummary(
        latest_period=None,
        stock_count=0,
        mom_comparable_count=0,
        mom_positive_count=0,
        mom_positive_ratio_bp=None,
        yoy_comparable_count=0,
        yoy_positive_count=0,
        yoy_positive_ratio_bp=None,
        quality="MISSING",
        warnings=(warning,),
    )


def _missing_institutional_summary(warning: str) -> InstitutionalFlowMarketSummary:
    return InstitutionalFlowMarketSummary(
        latest_date=None,
        stock_count=0,
        foreign_net_shares=None,
        investment_trust_net_shares=None,
        dealer_net_shares=None,
        quality="MISSING",
        warnings=(warning,),
    )


def _statement_status_missing(as_of_date: date, warning: str) -> SourceVisibilityStatus:
    return SourceVisibilityStatus(
        source_id="fundamental_statement_items",
        display_name=_SOURCE_LABELS["fundamental_statement_items"],
        as_of_date=as_of_date.isoformat(),
        latest_observation_date=None,
        available_date=None,
        row_count=0,
        stock_count=0,
        quality="MISSING",
        pit_status="missing",
        eligibility="none",
        warnings=(warning,),
        freshness_status="unavailable",
    )


def _overall_quality(statuses: tuple[SourceVisibilityStatus, ...]) -> str:
    qualities = {status.quality for status in statuses}
    if qualities == {"MISSING"}:
        return "MISSING"
    if qualities == {"OBSERVED"}:
        return "OBSERVED"
    return "DEGRADED"


def _unique_warnings(groups: Iterable[tuple[str, ...]]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(warning for group in groups for warning in group))


def _source_version_counts(
    rows: tuple[dict[str, Any], ...],
) -> tuple[VisibilityCategoryCount, ...] | None:
    if not rows or "source_version" not in rows[0]:
        return None
    counts: dict[str | None, int] = {}
    for row in rows:
        raw_value = row.get("source_version")
        value = str(raw_value).strip() if raw_value is not None else None
        value = value or None
        counts[value] = counts.get(value, 0) + 1
    return tuple(
        VisibilityCategoryCount(value=value, row_count=row_count)
        for value, row_count in sorted(
            counts.items(), key=lambda item: (item[0] is None, item[0] or "")
        )
    )


def _current_observation_category_counts(
    rows: Iterable[sqlite3.Row],
) -> dict[str, tuple[VisibilityCategoryCount, ...]]:
    dimensions = ("market", "kind", "source", "source_version", "period_basis")
    counts: dict[str, dict[str | None, int]] = {
        dimension: {} for dimension in dimensions
    }
    for row in rows:
        row_count = int(row["row_count"] or 0)
        for dimension in dimensions:
            raw_value = row[dimension]
            value = str(raw_value) if raw_value is not None else None
            if (
                dimension == "source_version"
                and value is not None
                and ":raw:" in value
                and ":derived:" in value
            ):
                start = value.find(":raw:") + 5
                end = value.find(":derived:", start)
                if end > start:
                    value = value[start:end]
            counts[dimension][value] = counts[dimension].get(value, 0) + row_count
    return {
        dimension: tuple(
            VisibilityCategoryCount(value=value, row_count=row_count)
            for value, row_count in sorted(
                dimension_counts.items(),
                key=lambda item: (item[0] is None, item[0] or ""),
            )
        )
        for dimension, dimension_counts in counts.items()
    }


def _valid_period(value: str) -> bool:
    try:
        year_text, month_text = value.split("-")
        year = int(year_text)
        month = int(month_text)
    except (TypeError, ValueError):
        return False
    return year > 0 and 1 <= month <= 12


def _shift_period(value: str, *, months: int) -> str:
    year, month = (int(part) for part in value.split("-"))
    zero_based = year * 12 + month - 1 + months
    shifted_year, shifted_month = divmod(zero_based, 12)
    return f"{shifted_year:04d}-{shifted_month + 1:02d}"


def _parse_iso_date(value: object) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _decimal_or_none(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _integer_or_none(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if not isinstance(value, str):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _ratio_bp(positive: int, comparable: int) -> int | None:
    if comparable == 0:
        return None
    return int(
        (Decimal(positive) * Decimal(10_000) / Decimal(comparable)).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )
