"""唯讀彙總 Paper Portfolio、Equal Weight 與週報輸入狀態。

Paper Portfolio 的 runner 與 ledger 是 append-only writer；主 UI／Inspector
不能為了顯示狀態而建構 writer repository，或因缺檔初始化空 schema。這個
service 只讀既有 status JSON／SQLite，將「已累積的 paper snapshot」與「仍
缺少的 benchmark／成本後比較輸入」拆開呈現，並固定保留 research-only 邊界。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Mapping, Sequence

from app_module.personal_store_routes import PersonalStoreRoute, PersonalStoreRouteError
from app_module.personal_data_paths import PersonalDataPaths
from app_module.personal_paper_store_paths import PersonalPaperStorePaths, PersonalStoreCustody
from app_module.paper_trade_ledger import (
    PAPER_TRADE_LEDGER_SCHEMA_VERSION,
    PaperTradeFill,
)
from app_module.paper_daily_status_contract import (
    PAPER_DAILY_STATUS_SCHEMA_VERSION,
    paper_daily_status_schema_supported,
)
from app_module.paper_portfolio_time import paper_portfolio_today
from app_module.paper_portfolio_time import TAIWAN_MARKET_TIMEZONE
from app_module.sqlite_read_only import ReadOnlySQLiteManager
from app_module.paper_equal_weight_benchmark_builder import require_market_separation


PAPER_PORTFOLIO_READINESS_SCHEMA_VERSION = "paper-portfolio-readiness.v3"
DEFAULT_PORTFOLIO_ID = "paper-main"
DEFAULT_BENCHMARK_ID = "paper-main-equal"
DEFAULT_BENCHMARK_LEDGER_FILENAME = "paper_equal_weight_benchmark.sqlite"
DEFAULT_COST_LEDGER_FILENAME = "paper_trade_ledger.sqlite"


@dataclass(frozen=True)
class PaperPositionReadModel:
    """最新 paper snapshot 的單一持倉唯讀列。"""

    stock_code: str
    quantity: int
    mark_price: Decimal
    market_value: Decimal
    weight_bp: int

    def __post_init__(self) -> None:
        if not self.stock_code:
            raise ValueError("stock_code is required")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int) or self.quantity < 0:
            raise ValueError("quantity must be a non-negative integer")
        for field_name in ("mark_price", "market_value"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise ValueError(f"{field_name} must be a finite non-negative Decimal")
        if isinstance(self.weight_bp, bool) or not isinstance(self.weight_bp, int) or not 0 <= self.weight_bp <= 10_000:
            raise ValueError("weight_bp must be an integer within 0..10000")

    def to_dict(self) -> dict[str, Any]:
        return {
            "stock_code": self.stock_code,
            "quantity": self.quantity,
            "mark_price": str(self.mark_price),
            "market_value": str(self.market_value),
            "weight_bp": self.weight_bp,
        }


@dataclass(frozen=True)
class PaperPortfolioReadinessDTO:
    """Paper Portfolio UI／CLI 的唯讀 readiness read model。"""

    generated_at: str
    status: str
    latest_status: str
    status_path: str
    state_db_path: str
    benchmark_db_path: str | None
    baseline_path: str
    snapshot_count: int
    first_snapshot_date: str | None
    latest_snapshot_date: str | None
    latest_snapshot_id: str | None
    latest_total_value: Decimal | None
    latest_cash: Decimal | None
    latest_position_count: int
    latest_positions: tuple[PaperPositionReadModel, ...] = ()
    cost_ledger_db_path: str | None = None
    cost_ledger_status: str = "not_configured"
    cost_record_count: int = 0
    cost_ledger_first_date: str | None = None
    cost_ledger_latest_date: str | None = None
    cost_total_cost: Decimal | None = None
    filled_event_count: int = 0
    partial_fill_event_count: int = 0
    rejected_event_count: int = 0
    override_event_count: int = 0
    missing_execution_gap_count: int = 0
    missing_turnover_count: int = 0
    future_dated_event_count: int = 0
    benchmark_id: str = DEFAULT_BENCHMARK_ID
    benchmark_observation_count: int = 0
    benchmark_first_date: str | None = None
    benchmark_latest_date: str | None = None
    weekly_report_status: str = "not_computable"
    blockers: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    diagnostics: tuple[str, ...] = ()
    research_only: bool = True
    investment_effectiveness_claim: bool = False
    read_only: bool = True
    writes_allowed: bool = False
    broker_execution: bool = False
    auto_rebalance_allowed: bool = False
    freshness_status: str = "unverified"
    freshness_expected_date: str | None = None
    freshness_diagnostics: tuple[str, ...] = ()
    mark_data_freshness_status: str = "unverified"
    mark_data_expected_date: str | None = None
    mark_data_observed_date: str | None = None
    mark_data_freshness_diagnostics: tuple[str, ...] = ()
    mark_price_reconciliation_status: str = "unverified"
    mark_price_reconciliation_diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in {"ready", "partial", "degraded", "not_configured"}:
            raise ValueError(f"unsupported paper readiness status: {self.status}")
        if self.cost_ledger_status not in {"ready", "partial", "invalid", "missing", "not_configured"}:
            raise ValueError(f"unsupported cost ledger status: {self.cost_ledger_status}")
        if self.freshness_status not in {"current", "stale", "unverified", "candidate_only"}:
            raise ValueError(f"unsupported paper snapshot freshness status: {self.freshness_status}")
        if self.mark_data_freshness_status not in {"current", "stale", "unverified", "candidate_only"}:
            raise ValueError(f"unsupported paper mark-data freshness status: {self.mark_data_freshness_status}")
        if self.mark_price_reconciliation_status not in {"matched", "mismatch", "unverified"}:
            raise ValueError(
                f"unsupported paper mark-price reconciliation status: {self.mark_price_reconciliation_status}"
            )
        if self.latest_status == "":
            raise ValueError("latest_status must not be empty")
        for field_name in (
            "snapshot_count",
            "latest_position_count",
            "benchmark_observation_count",
            "cost_record_count",
            "filled_event_count",
            "partial_fill_event_count",
            "rejected_event_count",
            "override_event_count",
            "missing_execution_gap_count",
            "missing_turnover_count",
            "future_dated_event_count",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative integer")
        for field_name in ("latest_total_value", "latest_cash", "cost_total_cost"):
            value = getattr(self, field_name)
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, Decimal)
                or not value.is_finite()
                or value < 0
            ):
                raise ValueError(f"{field_name} must be a finite non-negative Decimal or None")
        # Safety flags are contract constants, not caller-provided permissions.
        if (
            self.research_only is not True
            or self.investment_effectiveness_claim is not False
            or self.read_only is not True
            or self.writes_allowed is not False
            or self.broker_execution is not False
            or self.auto_rebalance_allowed is not False
        ):
            raise ValueError("paper readiness safety boundary must remain fail-closed")

    @property
    def benchmark_ready(self) -> bool:
        return self.benchmark_observation_count >= 2 and not any(
            item.startswith("equal_weight_") for item in self.blockers
        )

    @property
    def cost_ledger_ready(self) -> bool:
        return self.cost_ledger_status == "ready" and self.cost_record_count > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": PAPER_PORTFOLIO_READINESS_SCHEMA_VERSION,
            "generated_at": self.generated_at,
            "status": self.status,
            "latest_status": self.latest_status,
            "status_path": self.status_path,
            "state_db_path": self.state_db_path,
            "benchmark_db_path": self.benchmark_db_path,
            "baseline_path": self.baseline_path,
            "snapshot_count": self.snapshot_count,
            "first_snapshot_date": self.first_snapshot_date,
            "latest_snapshot_date": self.latest_snapshot_date,
            "latest_snapshot_id": self.latest_snapshot_id,
            "latest_total_value": _decimal_text(self.latest_total_value),
            "latest_cash": _decimal_text(self.latest_cash),
            "latest_position_count": self.latest_position_count,
            "latest_positions": [item.to_dict() for item in self.latest_positions],
            "cost_ledger_db_path": self.cost_ledger_db_path,
            "cost_ledger_status": self.cost_ledger_status,
            "cost_record_count": self.cost_record_count,
            "cost_ledger_first_date": self.cost_ledger_first_date,
            "cost_ledger_latest_date": self.cost_ledger_latest_date,
            "cost_total_cost": _decimal_text(self.cost_total_cost),
            "filled_event_count": self.filled_event_count,
            "partial_fill_event_count": self.partial_fill_event_count,
            "rejected_event_count": self.rejected_event_count,
            "override_event_count": self.override_event_count,
            "missing_execution_gap_count": self.missing_execution_gap_count,
            "missing_turnover_count": self.missing_turnover_count,
            "future_dated_event_count": self.future_dated_event_count,
            "benchmark_id": self.benchmark_id,
            "benchmark_observation_count": self.benchmark_observation_count,
            "benchmark_first_date": self.benchmark_first_date,
            "benchmark_latest_date": self.benchmark_latest_date,
            "weekly_report_status": self.weekly_report_status,
            "benchmark_ready": self.benchmark_ready,
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
            "diagnostics": list(self.diagnostics),
            "research_only": self.research_only,
            "investment_effectiveness_claim": self.investment_effectiveness_claim,
            "read_only": self.read_only,
            "writes_allowed": self.writes_allowed,
            "broker_execution": self.broker_execution,
            "auto_rebalance_allowed": self.auto_rebalance_allowed,
            "freshness_status": self.freshness_status,
            "freshness_expected_date": self.freshness_expected_date,
            "freshness_diagnostics": list(self.freshness_diagnostics),
            "mark_data_freshness_status": self.mark_data_freshness_status,
            "mark_data_expected_date": self.mark_data_expected_date,
            "mark_data_observed_date": self.mark_data_observed_date,
            "mark_data_freshness_diagnostics": list(self.mark_data_freshness_diagnostics),
            "mark_price_reconciliation_status": self.mark_price_reconciliation_status,
            "mark_price_reconciliation_diagnostics": list(self.mark_price_reconciliation_diagnostics),
        }


class PaperPortfolioReadinessService:
    """只讀檢查既有 paper snapshot 與 benchmark ledger，不建立資料。"""

    def __init__(
        self,
        *,
        output_root: str | Path,
        status_path: str | Path | None = None,
        state_db_path: str | Path | None = None,
        baseline_path: str | Path | None = None,
        benchmark_db_path: str | Path | None = None,
        cost_ledger_db_path: str | Path | None = None,
        portfolio_id: str = DEFAULT_PORTFOLIO_ID,
        benchmark_id: str = DEFAULT_BENCHMARK_ID,
        route: PersonalStoreRoute | None = None,
        personal_paths: PersonalDataPaths | None = None,
        config: object | None = None,
        market_db_path: str | Path | None = None,
        official_calendar: object | None = None,
    ) -> None:
        if route is None and (
            getattr(config, "personal_store_root", None) is not None or getattr(config, "personal_store_mode", None) is not None
        ):
            raise PersonalStoreRouteError("personal_store_selector_required")
        self.custody = PersonalStoreCustody(route, personal_paths)
        self.official_calendar = official_calendar
        configured_market_db = market_db_path or getattr(config, "db_file", None)
        self.market_db_path = Path(configured_market_db) if configured_market_db else None
        if self.official_calendar is None and config is not None:
            try:
                from data_module.official_trading_calendar import OfficialTradingCalendar

                self.official_calendar = OfficialTradingCalendar(
                    db_path=getattr(config, "db_file", None),
                    calendar_cache_path=getattr(
                        config, "official_calendar_cache_path", None
                    ),
                )
            except (OSError, TypeError, ValueError):
                # Preserve read-only portfolio access; freshness will remain unverified.
                self.official_calendar = None
        self.route = route
        self.personal_paths = personal_paths
        self.output_root = Path(output_root)
        if route is not None:
            paths = PersonalPaperStorePaths.from_route(route, portfolio_id=portfolio_id)
            self.status_path = paths.require_selected(status_path, paths.status)
            self.state_db_path = paths.require_selected(state_db_path, paths.state_db)
            self.baseline_path = paths.require_selected(baseline_path, paths.baseline)
            self.benchmark_db_path = paths.require_selected(benchmark_db_path, paths.benchmark_db)
            self.cost_ledger_db_path = paths.require_selected(cost_ledger_db_path, paths.cost_ledger_db)
            self.portfolio_id = portfolio_id
            self.benchmark_id = benchmark_id
            return
        self.status_path = (
            Path(status_path)
            if status_path is not None
            else self.output_root / "scheduled" / "paper_portfolio_daily" / "latest_status.json"
        )
        self.state_db_path = (
            Path(state_db_path)
            if state_db_path is not None
            else self.output_root / "paper_portfolio" / "paper_portfolio.sqlite"
        )
        self.baseline_path = (
            Path(baseline_path)
            if baseline_path is not None
            else self.output_root / "paper_portfolio" / "baseline_20260712.json"
        )
        configured_benchmark = benchmark_db_path
        if configured_benchmark is None:
            configured_benchmark = os.environ.get("PAPER_EQUAL_WEIGHT_BENCHMARK_PATH")
        self.benchmark_db_path = (
            Path(configured_benchmark)
            if configured_benchmark
            else self.output_root / "paper_portfolio" / DEFAULT_BENCHMARK_LEDGER_FILENAME
        )
        configured_cost_ledger = cost_ledger_db_path
        if configured_cost_ledger is None:
            configured_cost_ledger = os.environ.get("PAPER_TRADE_LEDGER_PATH")
        self.cost_ledger_db_path = (
            Path(configured_cost_ledger)
            if configured_cost_ledger
            else self.output_root / "paper_portfolio" / DEFAULT_COST_LEDGER_FILENAME
        )
        self.portfolio_id = portfolio_id
        self.benchmark_id = benchmark_id

    def inspect(self) -> PaperPortfolioReadinessDTO:
        blockers: list[str] = []
        warnings: list[str] = []
        diagnostics: list[str] = []

        status_payload, latest_status = self._read_status(blockers, warnings, diagnostics)
        snapshots, latest_positions = self._read_snapshots(blockers, diagnostics)
        today = paper_portfolio_today()
        future_snapshot_dates = sorted(
            {
                str(snapshot["decision_date"])
                for snapshot in snapshots
                if _is_future_date(snapshot.get("decision_date"), today)
            }
        )
        if future_snapshot_dates:
            blockers.append("paper_snapshot_future_dated")
            diagnostics.extend(
                f"paper_snapshot_future_date:{item}:today={today.isoformat()}"
                for item in future_snapshot_dates
            )
        if status_payload is not None and _is_future_date(status_payload.get("decision_date"), today):
            blockers.append("paper_daily_status_future_dated")
            diagnostics.append(
                "paper_daily_status_future_date:"
                f"{status_payload.get('decision_date')}:today={today.isoformat()}"
            )
        benchmark = self._read_benchmark(blockers, diagnostics)
        cost_ledger = self._read_cost_ledger(blockers, warnings, diagnostics)

        snapshot_count = len(snapshots)
        first_snapshot_date = snapshots[0]["decision_date"] if snapshots else None
        # Keep every raw row in ``snapshot_count`` for auditability, but never
        # project a future-dated row as the current paper portfolio.  A clock
        # or scheduler mistake must not turn a future mark into today's NAV or
        # positions.  The raw row remains visible through the blocker and
        # diagnostic above, and is intentionally not deleted or rewritten.
        current_snapshots = [
            snapshot
            for snapshot in snapshots
            if not _is_future_date(snapshot.get("decision_date"), today)
        ]
        latest_snapshot = current_snapshots[-1] if current_snapshots else None
        if snapshots and latest_snapshot is None:
            latest_positions = []
            diagnostics.append("paper_snapshot_current_projection_unavailable_all_rows_future")
        elif (
            snapshots
            and latest_snapshot is not None
            and latest_snapshot["snapshot_id"] != snapshots[-1]["snapshot_id"]
        ):
            latest_positions = self._read_snapshot_positions(
                latest_snapshot["snapshot_id"],
                blockers,
                diagnostics,
            )
            diagnostics.append(
                "paper_snapshot_future_rows_excluded_from_current_projection:"
                f"{len(snapshots) - len(current_snapshots)}"
            )
        latest_snapshot_date = latest_snapshot["decision_date"] if latest_snapshot else None
        latest_snapshot_id = latest_snapshot["snapshot_id"] if latest_snapshot else None
        latest_total_value = latest_snapshot["total_value"] if latest_snapshot else None
        latest_cash = latest_snapshot["cash"] if latest_snapshot else None
        freshness_status, freshness_expected_date, freshness_diagnostics = (
            _paper_snapshot_freshness(
                latest_snapshot_date=latest_snapshot_date,
                status_payload=status_payload,
                official_calendar=self.official_calendar,
                now=_paper_freshness_now(),
            )
        )
        (
            mark_data_freshness_status,
            mark_data_expected_date,
            mark_data_observed_date,
            mark_data_freshness_diagnostics,
        ) = _paper_mark_data_freshness(
            latest_snapshot_date=latest_snapshot_date,
            latest_snapshot_id=latest_snapshot_id,
            positions=latest_positions,
            status_payload=status_payload,
            official_calendar=self.official_calendar,
        )
        mark_price_reconciliation_status, mark_price_reconciliation_diagnostics = (
            _paper_mark_price_reconciliation(
                market_db_path=self.market_db_path,
                personal_paths=self.personal_paths,
                positions=latest_positions,
                mark_data_date=mark_data_observed_date,
                status_payload=status_payload,
            )
        )

        self._reconcile_status(
            status_payload,
            latest_snapshot=latest_snapshot,
            blockers=blockers,
            warnings=warnings,
            diagnostics=diagnostics,
        )

        if snapshot_count < 1:
            blockers.append("paper_snapshot_history_missing")
        if snapshot_count < 2:
            blockers.append("paper_weekly_report_requires_two_snapshots")
        if benchmark["count"] < 2:
            blockers.append("paper_weekly_report_benchmark_observations_missing")
        boundary_mismatch = snapshot_count >= 2 and benchmark["count"] >= 2 and (
            first_snapshot_date != benchmark["first_date"]
            or latest_snapshot_date != benchmark["latest_date"]
        )
        if boundary_mismatch:
            # The weekly report service rejects non-aligned periods. Surface the
            # same boundary contract here so readiness cannot overstate a
            # computable report merely because both ledgers have two rows.
            blockers.append("paper_weekly_report_boundary_mismatch")
        future_dated = any(
            item in blockers
            for item in ("paper_snapshot_future_dated", "paper_daily_status_future_dated")
        )
        if future_dated:
            weekly_report_status = "not_computable_future_dated"
        elif snapshot_count >= 2 and benchmark["count"] >= 2:
            if boundary_mismatch:
                weekly_report_status = "not_computable_boundary_mismatch"
            elif cost_ledger["status"] == "ready" and cost_ledger["count"] > 0:
                weekly_report_status = "ready"
            elif cost_ledger["status"] == "invalid":
                weekly_report_status = "not_computable_cost_ledger_invalid"
            elif cost_ledger["status"] == "partial":
                weekly_report_status = "not_computable_cost_ledger_incomplete"
            else:
                weekly_report_status = "not_computable_cost_ledger_missing"
        else:
            weekly_report_status = "not_computable"

        unique_blockers = tuple(sorted(set(blockers)))
        unique_warnings = tuple(sorted(set(warnings)))
        unique_diagnostics = tuple(dict.fromkeys(diagnostics))
        status = _overall_status(
            status_payload=status_payload,
            snapshots=snapshots,
            blockers=unique_blockers,
            warnings=unique_warnings,
        )
        return PaperPortfolioReadinessDTO(
            generated_at=_utc_now_text(),
            status=status,
            latest_status=latest_status,
            status_path=str(self.status_path),
            state_db_path=str(self.state_db_path),
            benchmark_db_path=(str(self.benchmark_db_path) if self.benchmark_db_path else None),
            baseline_path=str(self.baseline_path),
            snapshot_count=snapshot_count,
            first_snapshot_date=first_snapshot_date,
            latest_snapshot_date=latest_snapshot_date,
            latest_snapshot_id=latest_snapshot_id,
            latest_total_value=latest_total_value,
            latest_cash=latest_cash,
            latest_position_count=len(latest_positions),
            latest_positions=tuple(latest_positions),
            cost_ledger_db_path=str(self.cost_ledger_db_path),
            cost_ledger_status=cost_ledger["status"],
            cost_record_count=cost_ledger["count"],
            cost_ledger_first_date=cost_ledger["first_date"],
            cost_ledger_latest_date=cost_ledger["latest_date"],
            cost_total_cost=cost_ledger["total_cost"],
            filled_event_count=cost_ledger["filled_count"],
            partial_fill_event_count=cost_ledger["partial_count"],
            rejected_event_count=cost_ledger["rejected_count"],
            override_event_count=cost_ledger["override_count"],
            missing_execution_gap_count=cost_ledger["missing_execution_gap_count"],
            missing_turnover_count=cost_ledger["missing_turnover_count"],
            future_dated_event_count=cost_ledger["future_dated_event_count"],
            benchmark_id=self.benchmark_id,
            benchmark_observation_count=benchmark["count"],
            benchmark_first_date=benchmark["first_date"],
            benchmark_latest_date=benchmark["latest_date"],
            weekly_report_status=weekly_report_status,
            blockers=unique_blockers,
            warnings=unique_warnings,
            diagnostics=unique_diagnostics,
            freshness_status=freshness_status,
            freshness_expected_date=freshness_expected_date,
            freshness_diagnostics=freshness_diagnostics,
            mark_data_freshness_status=mark_data_freshness_status,
            mark_data_expected_date=mark_data_expected_date,
            mark_data_observed_date=mark_data_observed_date,
            mark_data_freshness_diagnostics=mark_data_freshness_diagnostics,
            mark_price_reconciliation_status=mark_price_reconciliation_status,
            mark_price_reconciliation_diagnostics=mark_price_reconciliation_diagnostics,
        )

    def _read_status(
        self,
        blockers: list[str],
        warnings: list[str],
        diagnostics: list[str],
    ) -> tuple[dict[str, Any] | None, str]:
        if not self.custody.exists(self.status_path):
            blockers.append("paper_daily_status_missing")
            return None, "not_configured"
        try:
            payload = json.loads(Path(self.custody.io(self.status_path)).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            blockers.append("paper_daily_status_invalid")
            diagnostics.append(f"paper_daily_status_read_error:{type(exc).__name__}")
            return None, "invalid"
        if not isinstance(payload, Mapping):
            blockers.append("paper_daily_status_invalid")
            diagnostics.append("paper_daily_status_payload_not_object")
            return None, "invalid"
        if not paper_daily_status_schema_supported(payload):
            blockers.append("paper_daily_status_schema_mismatch")
        status = str(payload.get("status", "unknown"))
        if status not in {"passed", "skipped_non_trading_day"}:
            blockers.append(f"paper_daily_status_{status}")
        for key in ("writes_market_db", "auto_rebalance_allowed", "changes_advice", "broker_execution"):
            if payload.get(key) is not False:
                blockers.append(f"paper_daily_status_boundary_violation:{key}")
        if status == "passed":
            diagnostics.extend(str(item) for item in payload.get("diagnostics", ()) if str(item))
        return dict(payload), status

    def _read_snapshots(
        self,
        blockers: list[str],
        diagnostics: list[str],
    ) -> tuple[list[dict[str, Any]], list[PaperPositionReadModel]]:
        if not self.custody.exists(self.state_db_path):
            blockers.append("paper_snapshot_db_missing")
            return [], []
        manager = ReadOnlySQLiteManager(self.state_db_path)
        try:
            with (self.custody.read_sqlite(manager.db_path) if self.custody.route is not None else manager.connect()) as conn:
                if not _table_exists(conn, "paper_portfolio_snapshots"):
                    blockers.append("paper_snapshot_table_missing")
                    return [], []
                if not _table_exists(conn, "paper_portfolio_positions"):
                    blockers.append("paper_snapshot_positions_table_missing")
                    return [], []
                rows = conn.execute(
                    """
                    SELECT snapshot_id, portfolio_id, decision_date, cash, total_value
                    FROM paper_portfolio_snapshots
                    WHERE portfolio_id = ?
                    ORDER BY decision_date, snapshot_id
                    """,
                    (self.portfolio_id,),
                ).fetchall()
                snapshots: list[dict[str, Any]] = []
                latest_positions: list[PaperPositionReadModel] = []
                for row in rows:
                    try:
                        snapshot = {
                            "snapshot_id": str(row["snapshot_id"]),
                            "portfolio_id": str(row["portfolio_id"]),
                            "decision_date": str(row["decision_date"]),
                            "cash": _decimal(row["cash"], "cash"),
                            "total_value": _decimal(row["total_value"], "total_value"),
                        }
                    except (TypeError, ValueError) as exc:
                        blockers.append("paper_snapshot_invalid_numeric")
                        diagnostics.append(f"paper_snapshot_row_invalid:{type(exc).__name__}")
                        continue
                    snapshots.append(snapshot)
                if snapshots:
                    latest_id = snapshots[-1]["snapshot_id"]
                    position_rows = conn.execute(
                        """
                        SELECT stock_code, quantity, mark_price, market_value, weight_bp
                        FROM paper_portfolio_positions
                        WHERE snapshot_id = ?
                        ORDER BY stock_code
                        """,
                        (latest_id,),
                    ).fetchall()
                    for row in position_rows:
                        try:
                            latest_positions.append(
                                PaperPositionReadModel(
                                    stock_code=str(row["stock_code"]),
                                    quantity=_non_negative_int(row["quantity"], "quantity"),
                                    mark_price=_decimal(row["mark_price"], "mark_price"),
                                    market_value=_decimal(row["market_value"], "market_value"),
                                    weight_bp=_non_negative_int(row["weight_bp"], "weight_bp"),
                                )
                            )
                        except (TypeError, ValueError) as exc:
                            blockers.append("paper_snapshot_position_invalid")
                            diagnostics.append(f"paper_snapshot_position_invalid:{type(exc).__name__}")
                return snapshots, latest_positions
        except (FileNotFoundError, sqlite3.Error, OSError) as exc:
            blockers.append("paper_snapshot_db_unavailable")
            diagnostics.append(f"paper_snapshot_db_error:{type(exc).__name__}")
            return [], []

    def _read_snapshot_positions(
        self,
        snapshot_id: str,
        blockers: list[str],
        diagnostics: list[str],
    ) -> list[PaperPositionReadModel]:
        """Read positions for the latest non-future snapshot only.

        This helper is deliberately query-only and is used only when the raw
        newest row is future-dated.  It keeps the UI useful for the last safe
        snapshot without allowing the future row to become current evidence.
        """

        manager = ReadOnlySQLiteManager(self.state_db_path)
        try:
            with (self.custody.read_sqlite(manager.db_path) if self.custody.route is not None else manager.connect()) as conn:
                if not _table_exists(conn, "paper_portfolio_positions"):
                    blockers.append("paper_snapshot_positions_table_missing")
                    return []
                rows = conn.execute(
                    """
                    SELECT stock_code, quantity, mark_price, market_value, weight_bp
                    FROM paper_portfolio_positions
                    WHERE snapshot_id = ?
                    ORDER BY stock_code
                    """,
                    (snapshot_id,),
                ).fetchall()
                positions: list[PaperPositionReadModel] = []
                for row in rows:
                    try:
                        positions.append(
                            PaperPositionReadModel(
                                stock_code=str(row["stock_code"]),
                                quantity=_non_negative_int(row["quantity"], "quantity"),
                                mark_price=_decimal(row["mark_price"], "mark_price"),
                                market_value=_decimal(row["market_value"], "market_value"),
                                weight_bp=_non_negative_int(row["weight_bp"], "weight_bp"),
                            )
                        )
                    except (TypeError, ValueError) as exc:
                        blockers.append("paper_snapshot_position_invalid")
                        diagnostics.append(f"paper_snapshot_position_invalid:{type(exc).__name__}")
                return positions
        except (FileNotFoundError, sqlite3.Error, OSError) as exc:
            blockers.append("paper_snapshot_db_unavailable")
            diagnostics.append(f"paper_snapshot_db_error:{type(exc).__name__}")
            return []

    def _read_benchmark(self, blockers: list[str], diagnostics: list[str]) -> dict[str, Any]:
        result: dict[str, Any] = {"count": 0, "first_date": None, "latest_date": None}
        if not self.custody.exists(self.benchmark_db_path):
            blockers.append("equal_weight_benchmark_db_missing")
            return result
        manager = ReadOnlySQLiteManager(self.benchmark_db_path)
        try:
            with (self.custody.read_sqlite(manager.db_path) if self.custody.route is not None else manager.connect()) as conn:
                if not _table_exists(conn, "paper_equal_weight_benchmark"):
                    blockers.append("equal_weight_benchmark_table_missing")
                    return result
                rows = conn.execute(
                    """
                    SELECT decision_date
                    FROM paper_equal_weight_benchmark
                    WHERE benchmark_id = ?
                    ORDER BY decision_date
                    """,
                    (self.benchmark_id,),
                ).fetchall()
                dates = [str(row["decision_date"]) for row in rows if str(row["decision_date"])]
                result["count"] = len(dates)
                result["first_date"] = dates[0] if dates else None
                result["latest_date"] = dates[-1] if dates else None
                return result
        except (FileNotFoundError, sqlite3.Error, OSError) as exc:
            blockers.append("equal_weight_benchmark_db_unavailable")
            diagnostics.append(f"equal_weight_benchmark_db_error:{type(exc).__name__}")
            return result

    def _read_cost_ledger(
        self,
        blockers: list[str],
        warnings: list[str],
        diagnostics: list[str],
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "status": "missing",
            "count": 0,
            "first_date": None,
            "latest_date": None,
            "total_cost": None,
            "filled_count": 0,
            "partial_count": 0,
            "rejected_count": 0,
            "override_count": 0,
            "missing_execution_gap_count": 0,
            "missing_turnover_count": 0,
            "future_dated_event_count": 0,
        }
        if not self.custody.exists(self.cost_ledger_db_path):
            warnings.append("paper_trade_cost_ledger_not_configured")
            diagnostics.append(f"paper_trade_ledger_path_missing:{self.cost_ledger_db_path}")
            return result

        manager = ReadOnlySQLiteManager(self.cost_ledger_db_path)
        try:
            with (self.custody.read_sqlite(manager.db_path) if self.custody.route is not None else manager.connect()) as conn:
                if not _table_exists(conn, "paper_trade_ledger"):
                    blockers.append("paper_trade_ledger_schema_mismatch")
                    diagnostics.append("paper_trade_ledger_table_missing")
                    result["status"] = "invalid"
                    return result
                columns = {
                    str(row[1])
                    for row in conn.execute('PRAGMA table_info("paper_trade_ledger")').fetchall()
                }
                required_columns = {
                    "schema_version",
                    "fill_id",
                    "order_id",
                    "portfolio_id",
                    "event_date",
                    "stock_code",
                    "side",
                    "requested_quantity",
                    "filled_quantity",
                    "reference_price",
                    "fill_price",
                    "commission",
                    "tax",
                    "slippage_cost",
                    "turnover_bp",
                    "execution_gap_bp",
                    "status",
                    "source_event_id",
                    "override_reason",
                    "source_type",
                    "research_only",
                    "broker_order_allowed",
                    "auto_rebalance_allowed",
                }
                missing_columns = sorted(required_columns - columns)
                if missing_columns:
                    blockers.append("paper_trade_ledger_schema_mismatch")
                    diagnostics.append(
                        "paper_trade_ledger_missing_columns:" + ",".join(missing_columns)
                    )
                    result["status"] = "invalid"
                    return result
                rows = conn.execute(
                    """
                    SELECT * FROM paper_trade_ledger
                    WHERE portfolio_id = ?
                    ORDER BY event_date, fill_id
                    """,
                    (self.portfolio_id,),
                ).fetchall()
        except (FileNotFoundError, sqlite3.Error, OSError) as exc:
            blockers.append("paper_trade_ledger_db_unavailable")
            diagnostics.append(f"paper_trade_ledger_db_error:{type(exc).__name__}")
            result["status"] = "invalid"
            return result

        result["count"] = len(rows)
        if not rows:
            warnings.append("paper_trade_ledger_empty")
            result["status"] = "partial"
            return result

        valid: list[PaperTradeFill] = []
        invalid_count = 0
        today = paper_portfolio_today()
        for row in rows:
            try:
                event_date = date.fromisoformat(str(row["event_date"])[:10])
            except (TypeError, ValueError):
                event_date = None
            if event_date is not None and event_date > today:
                result["future_dated_event_count"] += 1
                diagnostics.append(
                    "paper_trade_ledger_future_date:"
                    f"{event_date.isoformat()}:today={today.isoformat()}"
                )
                continue
            status = str(row["status"] or "")
            if status == "filled":
                result["filled_count"] += 1
            elif status == "partially_filled":
                result["partial_count"] += 1
            elif status in {"rejected", "cancelled"}:
                result["rejected_count"] += 1
            if row["override_reason"] is not None and str(row["override_reason"]).strip():
                result["override_count"] += 1
            try:
                raw_filled_quantity = int(row["filled_quantity"] or 0)
            except (TypeError, ValueError):
                raw_filled_quantity = 0
            if row["execution_gap_bp"] is None and raw_filled_quantity > 0:
                result["missing_execution_gap_count"] += 1
            if row["turnover_bp"] is None:
                result["missing_turnover_count"] += 1
            try:
                research_only = _sqlite_safety_flag(row["research_only"], "research_only")
                broker_order_allowed = _sqlite_safety_flag(
                    row["broker_order_allowed"], "broker_order_allowed"
                )
                auto_rebalance_allowed = _sqlite_safety_flag(
                    row["auto_rebalance_allowed"], "auto_rebalance_allowed"
                )
                fill = PaperTradeFill(
                    fill_id=str(row["fill_id"]),
                    order_id=str(row["order_id"]),
                    portfolio_id=str(row["portfolio_id"]),
                    event_date=str(row["event_date"]),
                    stock_code=str(row["stock_code"]),
                    side=str(row["side"]),
                    requested_quantity=int(row["requested_quantity"]),
                    filled_quantity=int(row["filled_quantity"]),
                    reference_price=Decimal(str(row["reference_price"])),
                    fill_price=(
                        None
                        if row["fill_price"] is None
                        else Decimal(str(row["fill_price"]))
                    ),
                    commission=Decimal(str(row["commission"])),
                    tax=Decimal(str(row["tax"])),
                    slippage_cost=Decimal(str(row["slippage_cost"])),
                    turnover_bp=(
                        None if row["turnover_bp"] is None else int(row["turnover_bp"])
                    ),
                    execution_gap_bp=(
                        None
                        if row["execution_gap_bp"] is None
                        else int(row["execution_gap_bp"])
                    ),
                    status=status,
                    source_event_id=str(row["source_event_id"]),
                    override_reason=(
                        None
                        if row["override_reason"] is None
                        else str(row["override_reason"])
                    ),
                    source_type=str(row["source_type"]),
                    research_only=research_only,
                    broker_order_allowed=broker_order_allowed,
                    auto_rebalance_allowed=auto_rebalance_allowed,
                )
                if str(row["schema_version"]) != PAPER_TRADE_LEDGER_SCHEMA_VERSION:
                    raise ValueError("schema_version_mismatch")
                valid.append(fill)
            except (TypeError, ValueError, ArithmeticError) as exc:
                invalid_count += 1
                diagnostics.append(
                    f"paper_trade_ledger_row_invalid:{row['fill_id']}:{type(exc).__name__}"
                )

        if valid:
            dates = sorted(item.event_date for item in valid)
            result["first_date"] = dates[0]
            result["latest_date"] = dates[-1]
            result["total_cost"] = sum(
                (item.total_cost for item in valid), Decimal("0")
            ).quantize(Decimal("0.01"))
        if result["future_dated_event_count"]:
            blockers.append("paper_trade_ledger_future_dated")
            result["status"] = "invalid"
        elif invalid_count:
            blockers.append("paper_trade_ledger_invalid_row")
            result["status"] = "invalid"
        elif result["missing_turnover_count"] or result["missing_execution_gap_count"]:
            warnings.append("paper_trade_ledger_fields_incomplete")
            result["status"] = "partial"
        else:
            result["status"] = "ready"
        return result

    def _reconcile_status(
        self,
        status_payload: dict[str, Any] | None,
        *,
        latest_snapshot: dict[str, Any] | None,
        blockers: list[str],
        warnings: list[str],
        diagnostics: list[str],
    ) -> None:
        if status_payload is None or latest_snapshot is None:
            return
        expected_state = str(self.state_db_path.resolve())
        reported_state = str(status_payload.get("state_db", ""))
        if reported_state and str(Path(reported_state).resolve()) != expected_state:
            identity_matches = (
                str(status_payload.get("status", "")) == "passed"
                and str(status_payload.get("snapshot_id", ""))
                == str(latest_snapshot["snapshot_id"])
                and str(status_payload.get("decision_date", ""))
                == str(latest_snapshot["decision_date"])
            )
            for payload_key, snapshot_key in (
                ("cash", "cash"),
                ("total_value", "total_value"),
            ):
                try:
                    identity_matches = identity_matches and _decimal(
                        status_payload.get(payload_key), payload_key
                    ) == latest_snapshot[snapshot_key]
                except (TypeError, ValueError, ArithmeticError):
                    identity_matches = False
            if identity_matches:
                warnings.append(
                    "paper_daily_status_state_db_path_rebound_by_snapshot_identity"
                )
                diagnostics.append(
                    "paper_daily_status_state_db_path_mismatch_verified_by_snapshot_id_date_cash_total"
                )
            else:
                blockers.append("paper_daily_status_state_db_path_mismatch")
                diagnostics.append("paper_daily_status_state_db_path_not_opened")
        # A non-trading-day run intentionally does not append a snapshot.  Its
        # decision_date identifies the skipped calendar day, while the latest
        # snapshot remains the last trading day.  Comparing those two dates
        # would turn a valid weekend/holiday status into a false mismatch and
        # make the UI report a degraded paper portfolio.  Keep the state-db
        # path check above, but reconcile snapshot fields only for a run that
        # actually produced a snapshot.
        if str(status_payload.get("status", "")) == "skipped_non_trading_day":
            diagnostics.append("paper_daily_status_non_trading_day_no_snapshot_expected")
            return
        for payload_key, snapshot_key, blocker in (
            ("snapshot_id", "snapshot_id", "paper_daily_status_snapshot_mismatch"),
            ("decision_date", "decision_date", "paper_daily_status_date_mismatch"),
        ):
            reported_text = str(status_payload.get(payload_key, ""))
            if reported_text and reported_text != str(latest_snapshot[snapshot_key]):
                blockers.append(blocker)
        for payload_key, snapshot_key, blocker in (
            ("cash", "cash", "paper_daily_status_cash_mismatch"),
            ("total_value", "total_value", "paper_daily_status_total_value_mismatch"),
        ):
            reported_value = status_payload.get(payload_key)
            if reported_value is None:
                continue
            try:
                if _decimal(reported_value, payload_key) != latest_snapshot[snapshot_key]:
                    blockers.append(blocker)
            except (TypeError, ValueError):
                blockers.append(f"paper_daily_status_invalid:{payload_key}")


def _overall_status(
    *,
    status_payload: dict[str, Any] | None,
    snapshots: list[dict[str, Any]],
    blockers: tuple[str, ...],
    warnings: tuple[str, ...],
) -> str:
    hard_failure_tokens = (
        "invalid",
        "unavailable",
        "mismatch",
        "boundary_violation",
        "schema_mismatch",
        "future",
    )
    if status_payload is None and not snapshots:
        if any(any(token in item for token in hard_failure_tokens) for item in blockers):
            return "degraded"
        return "not_configured"
    if any(any(token in item for token in hard_failure_tokens) for item in blockers):
        return "degraded"
    if blockers or warnings:
        return "partial"
    return "ready"


def _paper_freshness_now() -> datetime:
    """取得單次 freshness 判讀使用的台北本機時鐘。"""

    return datetime.now(TAIWAN_MARKET_TIMEZONE)


def _paper_snapshot_freshness(
    *,
    latest_snapshot_date: str | None,
    status_payload: dict[str, Any] | None,
    official_calendar: object | None,
    now: datetime,
) -> tuple[str, str | None, tuple[str, ...]]:
    """以 Paper 08:30 cutoff 與離線官方日曆判斷 snapshot 決策日新鮮度。

    這不代表 snapshot 內各持倉標記價格的行情日期新鮮；該資料日目前未
    保存在 Paper snapshot，因此另由 UI 明示為 unverified。
    """

    diagnostics: list[str] = ["paper_mark_data_freshness_checked_separately"]
    candidate_only = status_payload is not None and (
        status_payload.get("candidate_only") is True
        or status_payload.get("schema_version") == "paper-portfolio-daily-isolated-scope.v1"
    )
    if now.tzinfo is None or now.utcoffset() is None:
        return "unverified", None, ("paper_freshness_clock_timezone_missing", *diagnostics)
    local_now = now.astimezone(TAIWAN_MARKET_TIMEZONE)
    reference_date = local_now.date()
    cutoff = datetime.combine(
        reference_date,
        time(8, 30),
        tzinfo=TAIWAN_MARKET_TIMEZONE,
    )
    if local_now < cutoff:
        reference_date -= timedelta(days=1)
    if official_calendar is None:
        diagnostics.append("paper_freshness_official_calendar_unavailable")
        return (
            "candidate_only" if candidate_only else "unverified",
            None,
            tuple(diagnostics),
        )
    get_recent = getattr(official_calendar, "get_recent_official_trading_days", None)
    if not callable(get_recent):
        diagnostics.append("paper_freshness_official_calendar_invalid")
        return (
            "candidate_only" if candidate_only else "unverified",
            None,
            tuple(diagnostics),
        )
    try:
        sessions = get_recent(
            reference_date,
            1,
            include_reference=True,
            allow_online_probe=False,
            max_lookback_days=92,
        )
        session = sessions[-1] if isinstance(sessions, (list, tuple)) and sessions else None
        session_value = session.get("date_str") if isinstance(session, Mapping) else None
        if not isinstance(session_value, str):
            session_date = session.get("date") if isinstance(session, Mapping) else None
            session_value = session_date.isoformat() if isinstance(session_date, date) else None
        if not isinstance(session_value, str):
            raise ValueError("official_trading_session_missing")
        expected = date.fromisoformat(session_value).isoformat()
    except Exception as exc:  # 日曆來源或離線證據不完整時保持未知
        diagnostics.append(f"paper_freshness_official_calendar_unresolved:{type(exc).__name__}")
        return (
            "candidate_only" if candidate_only else "unverified",
            None,
            tuple(diagnostics),
        )

    if candidate_only:
        diagnostics.append("paper_freshness_candidate_only_not_formal")
        return "candidate_only", expected, tuple(diagnostics)
    if latest_snapshot_date is None:
        diagnostics.append("paper_freshness_snapshot_missing")
        return "unverified", expected, tuple(diagnostics)
    try:
        actual = date.fromisoformat(latest_snapshot_date).isoformat()
    except (TypeError, ValueError):
        diagnostics.append("paper_freshness_snapshot_date_invalid")
        return "unverified", expected, tuple(diagnostics)
    if actual > expected:
        diagnostics.append(f"paper_freshness_snapshot_after_expected:{actual}:{expected}")
        return "unverified", expected, tuple(diagnostics)
    if actual == expected:
        diagnostics.append(f"paper_snapshot_matches_expected_session:{expected}")
        return "current", expected, tuple(diagnostics)
    diagnostics.append(f"paper_snapshot_stale:{actual}:expected={expected}")
    return "stale", expected, tuple(diagnostics)


def _paper_mark_data_freshness(
    *,
    latest_snapshot_date: str | None,
    latest_snapshot_id: str | None,
    positions: Sequence[PaperPositionReadModel],
    status_payload: dict[str, Any] | None,
    official_calendar: object | None,
) -> tuple[str, str | None, str | None, tuple[str, ...]]:
    """核對 producer status 的逐代碼 T-1 日期，不把 snapshot 日當成行情日。"""

    diagnostics: list[str] = []
    if not positions:
        return "unverified", None, None, ("paper_mark_data_positions_missing",)
    if status_payload is None:
        return "unverified", None, None, ("paper_mark_data_status_missing",)
    if (
        status_payload.get("status") != "passed"
        or status_payload.get("snapshot_id") != latest_snapshot_id
        or status_payload.get("decision_date") != latest_snapshot_date
    ):
        return "unverified", None, None, ("paper_mark_data_status_identity_mismatch",)

    coverage = status_payload.get("preopen_coverage")
    if isinstance(coverage, Mapping) and (
        coverage.get("status") != "passed"
        or coverage.get("snapshot_id") != latest_snapshot_id
        or coverage.get("decision_date") != latest_snapshot_date
        or coverage.get("snapshot_semantics") != "preopen_t_minus_one_mark_to_market"
    ):
        return "unverified", None, None, ("paper_mark_data_preopen_coverage_mismatch",)

    decision_date_text = latest_snapshot_date
    try:
        decision_date = date.fromisoformat(decision_date_text or "")
    except ValueError:
        return "unverified", None, None, ("paper_mark_data_decision_date_invalid",)
    if official_calendar is None:
        return "unverified", None, None, ("paper_mark_data_official_calendar_unavailable",)
    get_recent = getattr(official_calendar, "get_recent_official_trading_days", None)
    if not callable(get_recent):
        return "unverified", None, None, ("paper_mark_data_official_calendar_invalid",)
    try:
        sessions = get_recent(
            decision_date - timedelta(days=1),
            1,
            include_reference=True,
            allow_online_probe=False,
            max_lookback_days=92,
        )
        session = sessions[-1] if isinstance(sessions, (list, tuple)) and sessions else None
        expected = session.get("date_str") if isinstance(session, Mapping) else None
        if not isinstance(expected, str):
            value = session.get("date") if isinstance(session, Mapping) else None
            expected = value.isoformat() if isinstance(value, date) else None
        if not isinstance(expected, str):
            raise ValueError("expected_mark_data_session_missing")
        expected = date.fromisoformat(expected).isoformat()
    except Exception as exc:
        return (
            "unverified",
            None,
            None,
            (f"paper_mark_data_official_calendar_unresolved:{type(exc).__name__}",),
        )

    raw_diagnostics = status_payload.get("diagnostics")
    if not isinstance(raw_diagnostics, list):
        return "unverified", expected, None, ("paper_mark_data_diagnostics_missing",)
    pattern = re.compile(r"t_minus_one_visible_price:(?P<symbol>\d{4,6}):(?P<date>\d{4}-\d{2}-\d{2})")
    observed_by_symbol: dict[str, str] = {}
    for item in raw_diagnostics:
        if not isinstance(item, str):
            continue
        match = pattern.fullmatch(item)
        if match is None:
            continue
        symbol = match.group("symbol")
        if symbol in observed_by_symbol:
            return "unverified", expected, None, ("paper_mark_data_duplicate_symbol",)
        try:
            observed_by_symbol[symbol] = date.fromisoformat(match.group("date")).isoformat()
        except ValueError:
            return "unverified", expected, None, (f"paper_mark_data_date_invalid:{symbol}",)

    position_symbols = {position.stock_code for position in positions}
    if set(observed_by_symbol) != position_symbols:
        return "unverified", expected, None, ("paper_mark_data_symbol_coverage_mismatch",)
    observed_dates = set(observed_by_symbol.values())
    if len(observed_dates) != 1:
        return "unverified", expected, None, ("paper_mark_data_session_inconsistent",)
    observed = next(iter(observed_dates))
    if observed != expected:
        diagnostics.append(f"paper_mark_data_session_stale:{observed}:expected={expected}")
        return "stale", expected, observed, tuple(diagnostics)
    candidate_only = status_payload.get("candidate_only") is True
    diagnostics.append("paper_mark_data_session_from_producer_status")
    if candidate_only:
        diagnostics.append("paper_mark_data_candidate_only_not_formal")
        return "candidate_only", expected, observed, tuple(diagnostics)
    return "current", expected, observed, tuple(diagnostics)


def _paper_mark_price_reconciliation(
    *,
    market_db_path: Path | None,
    personal_paths: PersonalDataPaths | None,
    positions: Sequence[PaperPositionReadModel],
    mark_data_date: str | None,
    status_payload: dict[str, Any] | None,
) -> tuple[str, tuple[str, ...]]:
    """唯讀比對 Paper 標記價與同代碼、同行情日的 daily_prices 收盤價。

    此檢查只核值與日期；不證明價格來源版本、公告／可得時鐘或來源接受。
    """

    if not positions:
        return "unverified", ("paper_mark_price_positions_missing",)
    if market_db_path is None:
        return "unverified", ("paper_mark_price_market_database_not_configured",)
    if not mark_data_date:
        return "unverified", ("paper_mark_price_data_date_unavailable",)
    if status_payload is None or status_payload.get("status") != "passed":
        return "unverified", ("paper_mark_price_runner_status_unverified",)
    if status_payload.get("candidate_only") is True:
        scope_diagnostic = "paper_mark_price_snapshot_candidate_only"
    else:
        scope_diagnostic = "paper_mark_price_compared_to_formal_market_database_only"

    try:
        normalized_date = date.fromisoformat(mark_data_date).strftime("%Y%m%d")
    except (TypeError, ValueError):
        return "unverified", ("paper_mark_price_data_date_invalid",)

    diagnostics: list[str] = [scope_diagnostic]
    unresolved = False
    mismatch = False
    try:
        market_path = require_market_separation(market_db_path, personal_paths)
        manager = ReadOnlySQLiteManager(market_path)
        with manager.connect() as conn:
            if not _table_exists(conn, "daily_prices"):
                return "unverified", ("paper_mark_price_daily_prices_table_missing",)
            columns = {
                str(row["name"])
                for row in conn.execute('PRAGMA table_info("daily_prices")').fetchall()
            }
            if not {"日期", "證券代號", "收盤價"}.issubset(columns):
                return "unverified", ("paper_mark_price_daily_prices_schema_incomplete",)
            for position in positions:
                rows = conn.execute(
                    """SELECT 收盤價 FROM daily_prices
                       WHERE 證券代號 = ? AND 日期 = ?""",
                    (position.stock_code, normalized_date),
                ).fetchall()
                if not rows:
                    diagnostics.append(f"paper_mark_price_source_row_missing:{position.stock_code}")
                    unresolved = True
                    continue
                if len(rows) != 1:
                    diagnostics.append(f"paper_mark_price_source_row_ambiguous:{position.stock_code}")
                    unresolved = True
                    continue
                raw_close = rows[0]["收盤價"]
                if raw_close is None:
                    diagnostics.append(f"paper_mark_price_source_close_missing:{position.stock_code}")
                    unresolved = True
                    continue
                try:
                    source_close = Decimal(str(raw_close))
                except (ArithmeticError, TypeError, ValueError):
                    diagnostics.append(f"paper_mark_price_source_close_invalid:{position.stock_code}")
                    unresolved = True
                    continue
                if not source_close.is_finite() or source_close < 0:
                    diagnostics.append(f"paper_mark_price_source_close_invalid:{position.stock_code}")
                    unresolved = True
                elif source_close != position.mark_price:
                    diagnostics.append(f"paper_mark_price_value_mismatch:{position.stock_code}")
                    mismatch = True
    except (FileNotFoundError, OSError, sqlite3.Error, ValueError):
        return "unverified", ("paper_mark_price_market_database_unavailable_or_unsafe",)

    if mismatch:
        return "mismatch", tuple(diagnostics)
    if unresolved:
        return "unverified", tuple(diagnostics)
    diagnostics.append("paper_mark_price_values_match_daily_prices_for_data_date")
    return "matched", tuple(diagnostics)


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1",
        (table_name,),
    ).fetchone()
    return row is not None


def _decimal(value: object, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must not be bool")
    parsed = Decimal(str(value))
    if not parsed.is_finite() or parsed < 0:
        raise ValueError(f"{field_name} must be finite and non-negative")
    return parsed


def _non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer")
    if isinstance(value, int):
        parsed = value
    elif isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
    else:
        raise ValueError(f"{field_name} must be a non-negative integer")
    if parsed < 0:
        raise ValueError(f"{field_name} must be a non-negative integer")
    return parsed


def _sqlite_safety_flag(value: object, field_name: str) -> bool:
    if isinstance(value, bool) or value not in (0, 1):
        raise ValueError(f"{field_name} must be canonical SQLite boolean 0 or 1")
    return value == 1


def _decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _utc_now_text() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _is_future_date(value: object, today: date) -> bool:
    """只把合法 ISO 日期與台灣 today 比較；壞日期交由既有 validator 處理。"""

    try:
        parsed = datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return False
    return parsed > today
