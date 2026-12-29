"""Formal daily input producer 唯讀 SQLite Paper snapshot 與 fill 讀取器。"""

from __future__ import annotations

from datetime import date
from decimal import InvalidOperation
from pathlib import Path
import sqlite3

from data_module.formal_daily_input.constants_and_types import (
    FormalDailyInputProducerError,
)
from data_module.formal_daily_input.io_and_hash_helpers import (
    _payload_hash,
    _safe_error,
)
from data_module.formal_daily_input.record_validators import (
    _canonical_date_text,
    _finite_decimal,
    _required_integer,
    _required_nonempty_text,
    _required_nonnegative_int,
    _strict_sqlite_bool,
)


def _open_read_only_sqlite(path: Path) -> sqlite3.Connection:
    """以 SQLite URI 唯讀開啟，避免任何 source schema side effect。"""

    connection = sqlite3.connect(
        f"file:{path.expanduser().resolve().as_posix()}?mode=ro",
        uri=True,
    )
    try:
        connection.execute("PRAGMA query_only=ON")
        if connection.execute("PRAGMA query_only").fetchone() != (1,):
            raise FormalDailyInputProducerError(
                "source sqlite query_only could not be enabled"
            )
    except Exception:
        connection.close()
        raise
    return connection


def _read_paper_snapshots(path: Path) -> list[dict[str, object]]:
    from decimal import Decimal  # noqa: PLC0415 - local source boundary

    connection = _open_read_only_sqlite(path)
    connection.row_factory = sqlite3.Row
    try:
        # schema 檢查與所有列讀取固定在同一個 SQLite snapshot。main 檔案的
        # 路徑級 hash 不涵蓋並行更新的 WAL，因此下方已驗證的列內容才是
        # candidate 使用的 custody identity。
        connection.execute("BEGIN")
        snapshot_columns = {
            str(row[1])
            for row in connection.execute(
                'PRAGMA table_info("paper_portfolio_snapshots")'
            )
        }
        position_columns = {
            str(row[1])
            for row in connection.execute(
                'PRAGMA table_info("paper_portfolio_positions")'
            )
        }
        required_snapshots = {
            "snapshot_id",
            "portfolio_id",
            "decision_date",
            "source_result_id",
            "cash",
            "total_value",
        }
        required_positions = {
            "snapshot_id",
            "stock_code",
            "quantity",
            "mark_price",
            "market_value",
            "weight_bp",
        }
        if not required_snapshots.issubset(snapshot_columns):
            raise FormalDailyInputProducerError(
                "paper snapshot schema is missing required columns"
            )
        if not required_positions.issubset(position_columns):
            raise FormalDailyInputProducerError(
                "paper snapshot position schema is missing required columns"
            )
        rows = connection.execute(
            """
            SELECT snapshot_id, portfolio_id, decision_date, source_result_id,
                   cash, total_value
            FROM paper_portfolio_snapshots
            ORDER BY decision_date, snapshot_id
            """
        ).fetchall()
        result: list[dict[str, object]] = []
        seen_ids: set[str] = set()
        portfolio_ids: set[str] = set()
        seen_dates: set[date] = set()
        for row in rows:
            snapshot_id = _required_nonempty_text(
                row["snapshot_id"], "paper snapshot_id"
            )
            if snapshot_id in seen_ids:
                raise FormalDailyInputProducerError(
                    "paper snapshots contain duplicate snapshot_id"
                )
            seen_ids.add(snapshot_id)
            portfolio_id = _required_nonempty_text(
                row["portfolio_id"], "paper portfolio_id"
            )
            portfolio_ids.add(portfolio_id)
            decision_text = _canonical_date_text(
                row["decision_date"], "paper snapshot decision_date"
            )
            decision_day = date.fromisoformat(decision_text)
            if decision_day in seen_dates:
                raise FormalDailyInputProducerError(
                    "paper snapshots require one boundary per decision date"
                )
            seen_dates.add(decision_day)
            cash = _finite_decimal(row["cash"], "paper snapshot cash")
            total_value = _finite_decimal(
                row["total_value"], "paper snapshot total_value"
            )
            if cash < 0 or total_value <= 0:
                raise FormalDailyInputProducerError(
                    "paper snapshot cash/total_value is outside its valid domain"
                )
            position_rows = connection.execute(
                """
                SELECT stock_code, quantity, mark_price, market_value, weight_bp
                FROM paper_portfolio_positions
                WHERE snapshot_id = ?
                ORDER BY stock_code
                """,
                (snapshot_id,),
            ).fetchall()
            positions: list[dict[str, object]] = []
            position_codes: set[str] = set()
            position_total = Decimal("0.00")
            for position in position_rows:
                stock_code = _required_nonempty_text(
                    position["stock_code"], "paper position stock_code"
                )
                if stock_code in position_codes:
                    raise FormalDailyInputProducerError(
                        "paper snapshot contains duplicate stock_code"
                    )
                position_codes.add(stock_code)
                quantity = _required_nonnegative_int(
                    position["quantity"], "paper position quantity"
                )
                mark_price = _finite_decimal(
                    position["mark_price"], "paper position mark_price"
                )
                market_value = _finite_decimal(
                    position["market_value"], "paper position market_value"
                )
                stored_weight = _required_nonnegative_int(
                    position["weight_bp"], "paper position weight_bp"
                )
                if stored_weight > 10_000:
                    raise FormalDailyInputProducerError(
                        "paper position weight_bp exceeds 10000"
                    )
                expected_value = (mark_price * quantity).quantize(Decimal("0.01"))
                if mark_price < 0 or market_value < 0 or market_value != expected_value:
                    raise FormalDailyInputProducerError(
                        "paper position market value does not match Decimal mark"
                    )
                if quantity > 0 and mark_price <= 0:
                    raise FormalDailyInputProducerError(
                        "paper position with quantity requires positive mark price"
                    )
                if quantity == 0 and market_value != Decimal("0.00"):
                    raise FormalDailyInputProducerError(
                        "zero-quantity paper position has non-zero market value"
                    )
                position_total += market_value
                positions.append(
                    {
                        "stock_code": stock_code,
                        "quantity": quantity,
                        "mark_price": str(mark_price),
                        "market_value": str(market_value),
                        "stored_weight_bp": stored_weight,
                    }
                )
            if (cash + position_total).quantize(Decimal("0.01")) != total_value:
                raise FormalDailyInputProducerError(
                    "paper snapshot cash plus positions does not equal total_value"
                )
            payload = {
                "schema_version": "paper-snapshot-boundary.v1",
                "snapshot_id": snapshot_id,
                "portfolio_id": portfolio_id,
                "decision_date": decision_text,
                "source_result_id": _required_nonempty_text(
                    row["source_result_id"], "paper snapshot source_result_id"
                ),
                "cash": str(cash),
                "total_value": str(total_value),
                "positions": positions,
            }
            result.append(
                {
                    **payload,
                    "decision_date": decision_day,
                    "cash_decimal": cash,
                    "total_value_decimal": total_value,
                    "content_hash": _payload_hash(payload),
                }
            )
        if len(portfolio_ids) != 1:
            raise FormalDailyInputProducerError(
                "paper snapshot source must contain exactly one portfolio"
            )
        if len(result) < 2:
            raise FormalDailyInputProducerError(
                "paper snapshot source requires at least two rows"
            )
        return result
    finally:
        connection.close()


def _read_paper_fills(path: Path) -> list[dict[str, object]]:
    from app_module.paper_trade_ledger import (  # noqa: PLC0415
        PAPER_TRADE_LEDGER_SCHEMA_VERSION,
        PaperTradeFill,
    )

    connection = _open_read_only_sqlite(path)
    connection.row_factory = sqlite3.Row
    try:
        # 同 _read_paper_snapshots：source identity 由此一致 read transaction
        # 的列計算，絕不使用無關的 main-db bytes hash。
        connection.execute("BEGIN")
        columns = {
            str(row[1])
            for row in connection.execute(
                'PRAGMA table_info("paper_trade_ledger")'
            )
        }
        required = {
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
        if not required.issubset(columns):
            raise FormalDailyInputProducerError(
                "paper trade ledger schema is missing required columns"
            )
        rows = connection.execute(
            """
            SELECT schema_version, fill_id, order_id, portfolio_id, event_date,
                   stock_code, side, requested_quantity, filled_quantity,
                   reference_price, fill_price, commission, tax, slippage_cost,
                   turnover_bp, execution_gap_bp, status, source_event_id,
                   override_reason, source_type, research_only,
                   broker_order_allowed, auto_rebalance_allowed
            FROM paper_trade_ledger
            ORDER BY event_date, fill_id
            """
        ).fetchall()
        result: list[dict[str, object]] = []
        seen_ids: set[str] = set()
        seen_events: set[str] = set()
        portfolio_ids: set[str] = set()
        for row in rows:
            if row["schema_version"] != PAPER_TRADE_LEDGER_SCHEMA_VERSION:
                raise FormalDailyInputProducerError(
                    "paper trade ledger schema_version is not the governed version"
                )
            fill_id = _required_nonempty_text(row["fill_id"], "paper fill_id")
            if fill_id in seen_ids:
                raise FormalDailyInputProducerError(
                    "paper trade ledger contains duplicate fill_id"
                )
            seen_ids.add(fill_id)
            source_event_id = _required_nonempty_text(
                row["source_event_id"], "paper source_event_id"
            )
            if source_event_id in seen_events:
                raise FormalDailyInputProducerError(
                    "paper trade ledger contains duplicate source_event_id"
                )
            seen_events.add(source_event_id)
            portfolio_id = _required_nonempty_text(
                row["portfolio_id"], "paper fill portfolio_id"
            )
            portfolio_ids.add(portfolio_id)
            event_date = _canonical_date_text(row["event_date"], "paper fill event_date")
            turnover = _required_nonnegative_int(
                row["turnover_bp"], "paper fill turnover_bp"
            )
            execution_gap = (
                None
                if row["execution_gap_bp"] is None
                else _required_integer(
                    row["execution_gap_bp"], "paper fill execution_gap_bp"
                )
            )
            research_only = _strict_sqlite_bool(
                row["research_only"], "paper fill research_only"
            )
            broker_allowed = _strict_sqlite_bool(
                row["broker_order_allowed"], "paper fill broker_order_allowed"
            )
            rebalance_allowed = _strict_sqlite_bool(
                row["auto_rebalance_allowed"], "paper fill auto_rebalance_allowed"
            )
            if not research_only or broker_allowed or rebalance_allowed:
                raise FormalDailyInputProducerError(
                    "paper fill safety flags are not research-only"
                )
            try:
                fill = PaperTradeFill(
                    fill_id=fill_id,
                    order_id=_required_nonempty_text(row["order_id"], "paper fill order_id"),
                    portfolio_id=portfolio_id,
                    event_date=event_date,
                    stock_code=_required_nonempty_text(
                        row["stock_code"], "paper fill stock_code"
                    ),
                    side=str(row["side"]),
                    requested_quantity=_required_nonnegative_int(
                        row["requested_quantity"], "paper fill requested_quantity"
                    ),
                    filled_quantity=_required_nonnegative_int(
                        row["filled_quantity"], "paper fill filled_quantity"
                    ),
                    reference_price=_finite_decimal(
                        row["reference_price"], "paper fill reference_price"
                    ),
                    fill_price=(
                        None
                        if row["fill_price"] is None
                        else _finite_decimal(row["fill_price"], "paper fill fill_price")
                    ),
                    commission=_finite_decimal(
                        row["commission"], "paper fill commission"
                    ),
                    tax=_finite_decimal(row["tax"], "paper fill tax"),
                    slippage_cost=_finite_decimal(
                        row["slippage_cost"], "paper fill slippage_cost"
                    ),
                    turnover_bp=turnover,
                    execution_gap_bp=execution_gap,
                    status=str(row["status"]),
                    source_event_id=source_event_id,
                    override_reason=(
                        None
                        if row["override_reason"] is None
                        else str(row["override_reason"])
                    ),
                    source_type=_required_nonempty_text(
                        row["source_type"], "paper fill source_type"
                    ),
                    research_only=research_only,
                    broker_order_allowed=broker_allowed,
                    auto_rebalance_allowed=rebalance_allowed,
                )
            except (TypeError, ValueError, InvalidOperation) as error:
                raise FormalDailyInputProducerError(
                    f"paper fill row is invalid: {_safe_error(error)}"
                ) from error
            payload = fill.to_dict()
            result.append(
                {
                    "fill_id": fill.fill_id,
                    "event_date": date.fromisoformat(event_date),
                    "stock_code": fill.stock_code,
                    "side": fill.side,
                    "filled_quantity": fill.filled_quantity,
                    "turnover_bp": turnover,
                    "commission": fill.commission,
                    "tax": fill.tax,
                    "total_cost": fill.total_cost,
                    "gross_amount": fill.gross_amount,
                    "content_hash": _payload_hash(payload),
                    "fill": fill,
                }
            )
        if len(portfolio_ids) != 1:
            raise FormalDailyInputProducerError(
                "paper fill source must contain exactly one portfolio"
            )
        if not result:
            raise FormalDailyInputProducerError("paper fill source is empty")
        return result
    finally:
        connection.close()
