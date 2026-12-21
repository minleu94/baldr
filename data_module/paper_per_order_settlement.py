"""Paper 逐筆結算（選項 A）獨立核心模組。

本模組依 `docs/06_qa/PAPER_PER_ORDER_NO_FILL_DESIGN_20261221.md` 實作：
- 嚴格區分 `confirmed_no_tradable_open`（單筆 `no_fill` 留倉）與
  `source_failure_or_incomplete`（整包 fail-closed 阻擋）。
- 嚴禁僅憑總成交股數 `volume_shares < 1000` 推論為零股 `no_fill`；
  必須由明確官方證據（`board_lot_volume_shares == 0`、`official_zero_board_lot_proven=True`
  或 `official_halt_proven=True`）證明無整股可成交開盤價，否則一律 `blocked` fail-closed。
- 全程使用 `Decimal` 與整數股，嚴禁裸 `float`。
- 賣單先行、賣單 `no_fill` 零釋放現金、買單受可用現金約束。
- 具重跑冪等鍵與獨立帳務對平驗算。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
import hashlib
import json
from typing import Mapping, Sequence


MONEY_QUANTUM = Decimal("0.01")
RATE_QUANTUM = Decimal("0.000001")
ZERO = Decimal("0")


class PaperPerOrderSettlementError(ValueError):
    """來源故障、資料不完整或帳務對平失敗時拋出（整包 fail-closed）。"""


@dataclass(frozen=True)
class OpenPriceObservation:
    """單一標的於指定撮合日之開盤價觀測證據。

    安全契約：
    - 嚴禁僅憑 `0 < volume_shares < 1000` 或 `volume_shares == 0` 自行推論為零股或無整股成交。
    - 只有當 `(row_present and effective_open_price is None and
      (board_lot_volume_shares == 0 or official_zero_board_lot_proven))`
      或 `official_halt_proven` 時，才允許將單筆判為 `no_fill`。
    - 若無法區分整股／零股、欄位矛盾或來源不完整，一律回傳 `blocked`（整包 fail-closed）。
    """

    symbol: str
    row_present: bool
    open_price: Decimal | None
    volume_shares: int = 0
    trade_count: int = 0
    board_lot_open_price: Decimal | None = None
    board_lot_volume_shares: int | None = None
    odd_lot_volume_shares: int | None = None
    official_zero_board_lot_proven: bool = False
    reference_close_ok: bool = True
    official_halt_proven: bool = False
    source_error: str | None = None

    def classify(self) -> tuple[str, Decimal | None, str]:
        """回傳 `(state, price, reason)`；state 為 `tradable` / `no_fill` / `blocked`。"""

        if self.source_error:
            return "blocked", None, f"source_error:{self.source_error}"
        if not self.reference_close_ok:
            return "blocked", None, "reference_close_missing_or_mismatch"

        # 檢核整數股數與筆數欄位合法性，拒絕負數或布林值。
        if (
            isinstance(self.volume_shares, bool)
            or isinstance(self.trade_count, bool)
            or self.volume_shares < 0
            or self.trade_count < 0
        ):
            return "blocked", None, "negative_volume_or_trade_count"
        if self.board_lot_volume_shares is not None and (
            isinstance(self.board_lot_volume_shares, bool)
            or self.board_lot_volume_shares < 0
        ):
            return "blocked", None, "negative_board_lot_volume"
        if self.odd_lot_volume_shares is not None and (
            isinstance(self.odd_lot_volume_shares, bool)
            or self.odd_lot_volume_shares < 0
        ):
            return "blocked", None, "negative_odd_lot_volume"

        # 檢核官方整股量與零整股聲明是否矛盾。
        if (
            self.board_lot_volume_shares is not None
            and self.board_lot_volume_shares > 0
            and self.official_zero_board_lot_proven
        ):
            return "blocked", None, "conflicting_board_lot_volume_evidence"
        if (
            self.board_lot_volume_shares is not None
            and self.odd_lot_volume_shares is not None
            and self.volume_shares > 0
            and (self.board_lot_volume_shares + self.odd_lot_volume_shares != self.volume_shares)
        ):
            return "blocked", None, "volume_breakdown_mismatch"

        if not self.row_present:
            if self.official_halt_proven:
                return "no_fill", None, "confirmed_no_tradable_open:official_halt"
            return "blocked", None, "execution_date_row_missing_without_halt_proof"

        # 同時提供 open_price 與 board_lot_open_price 時必須一致。
        if self.open_price is not None and self.board_lot_open_price is not None:
            if not self.open_price.is_finite() or not self.board_lot_open_price.is_finite():
                return "blocked", None, "execution_open_price_invalid"
            if _money(self.open_price) != _money(self.board_lot_open_price):
                return "blocked", None, "board_lot_open_price_mismatch"

        effective_open = (
            self.board_lot_open_price
            if self.board_lot_open_price is not None
            else self.open_price
        )
        if effective_open is not None:
            if not effective_open.is_finite() or effective_open <= ZERO:
                return "blocked", None, "execution_open_price_invalid"
            return "tradable", _money(effective_open), "ok"

        # row_present 且 effective_open is None：
        # 嚴禁僅依 volume_shares < 1000 或總量推論；必須有明確官方整股為零或官方停牌證據。
        if self.official_halt_proven:
            return "no_fill", None, "confirmed_no_tradable_open:official_halt"
        if self.board_lot_volume_shares == 0 or self.official_zero_board_lot_proven:
            if self.odd_lot_volume_shares is not None and self.odd_lot_volume_shares > 0:
                return (
                    "no_fill",
                    None,
                    "confirmed_no_tradable_open:official_zero_board_lot_with_odd_lot_only",
                )
            return "no_fill", None, "confirmed_no_tradable_open:official_zero_board_lot"
        return "blocked", None, "unproven_zero_board_lot_cannot_distinguish_odd_lot"


@dataclass(frozen=True)
class PaperOrderRequest:
    """單筆凍結訂單請求。"""

    symbol: str
    side: str  # "BUY" | "SELL"
    requested_shares: int
    order_seq: int = 0


@dataclass(frozen=True)
class PaperOrderResult:
    """單筆結算結果。"""

    symbol: str
    side: str
    requested_shares: int
    filled_shares: int
    price: str | None
    gross_amount: str
    commission: str
    tax: str
    net_cash_delta: str
    status: str  # "filled" | "partial_fill" | "no_fill" | "rejected_insufficient_cash"
    reason_code: str


@dataclass(frozen=True)
class PerOrderSettlementBatchResult:
    """整批逐筆結算結果與對平摘要。"""

    batch_id: str
    decision_date: str
    execution_date: str
    portfolio_id: str
    starting_cash: str
    ending_cash: str
    starting_positions: dict[str, int]
    ending_positions: dict[str, int]
    orders: tuple[PaperOrderResult, ...]
    filled_count: int
    no_fill_count: int
    rejected_count: int
    total_commission: str
    total_tax: str
    idempotency_key: str
    reconciled: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def _fee(gross: Decimal, rate: Decimal) -> Decimal:
    if gross <= ZERO or rate <= ZERO:
        return ZERO
    return _money(gross * rate)


def compute_batch_idempotency_key(
    *,
    portfolio_id: str,
    decision_date: str,
    execution_date: str,
    source_file_hash: str,
    orders: Sequence[PaperOrderRequest],
) -> str:
    payload = {
        "portfolio_id": portfolio_id,
        "decision_date": decision_date,
        "execution_date": execution_date,
        "source_file_hash": source_file_hash,
        "orders": [
            {
                "order_seq": o.order_seq,
                "symbol": o.symbol,
                "side": o.side,
                "requested_shares": o.requested_shares,
            }
            for o in sorted(orders, key=lambda item: (item.order_seq, item.side, item.symbol))
        ],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def settle_paper_orders_per_order(
    *,
    portfolio_id: str,
    decision_date: str,
    execution_date: str,
    source_file_hash: str,
    starting_cash: Decimal,
    starting_positions: Mapping[str, int],
    orders: Sequence[PaperOrderRequest],
    observations: Mapping[str, OpenPriceObservation],
    commission_rate: Decimal = Decimal("0.001425"),
    sell_tax_rate: Decimal = Decimal("0.003"),
    market_session_verified_open: bool = True,
    existing_batches: Mapping[str, PerOrderSettlementBatchResult] | None = None,
) -> PerOrderSettlementBatchResult:
    """依選項 A 執行逐筆結算，並強制執行帳務與冪等性驗證。"""

    if not market_session_verified_open:
        raise PaperPerOrderSettlementError("market_session_not_verified_open")
    if not starting_cash.is_finite() or starting_cash < ZERO:
        raise PaperPerOrderSettlementError("starting_cash_invalid")
    if not commission_rate.is_finite() or commission_rate < ZERO:
        raise PaperPerOrderSettlementError("commission_rate_invalid")
    if not sell_tax_rate.is_finite() or sell_tax_rate < ZERO:
        raise PaperPerOrderSettlementError("sell_tax_rate_invalid")

    batch_key = compute_batch_idempotency_key(
        portfolio_id=portfolio_id,
        decision_date=decision_date,
        execution_date=execution_date,
        source_file_hash=source_file_hash,
        orders=orders,
    )
    if existing_batches is not None and batch_key in existing_batches:
        return existing_batches[batch_key]

    # 先驗證全部訂單的來源完整性；只要有任一筆為 blocked，整包 fail-closed。
    classified: dict[str, tuple[str, Decimal | None, str]] = {}
    for order in orders:
        if order.side not in {"BUY", "SELL"}:
            raise PaperPerOrderSettlementError(f"unsupported_order_side:{order.side}")
        if order.requested_shares <= 0:
            raise PaperPerOrderSettlementError(f"invalid_requested_shares:{order.symbol}")
        obs = observations.get(order.symbol)
        if obs is None:
            raise PaperPerOrderSettlementError(f"observation_missing:{order.symbol}")
        state, price, reason = obs.classify()
        if state == "blocked":
            raise PaperPerOrderSettlementError(f"source_blocked:{order.symbol}:{reason}")
        classified[order.symbol] = (state, price, reason)

    cash = _money(starting_cash)
    positions: dict[str, int] = {str(k): int(v) for k, v in starting_positions.items()}
    results: list[PaperOrderResult] = []

    ordered_sells = sorted(
        (o for o in orders if o.side == "SELL"),
        key=lambda item: (item.order_seq, item.symbol),
    )
    ordered_buys = sorted(
        (o for o in orders if o.side == "BUY"),
        key=lambda item: (item.order_seq, item.symbol),
    )

    # 1. 賣單先行；賣單 no_fill 保留持倉且釋放 0 現金。
    for order in ordered_sells:
        state, price, reason = classified[order.symbol]
        held = positions.get(order.symbol, 0)
        if state == "no_fill" or price is None:
            results.append(
                PaperOrderResult(
                    symbol=order.symbol,
                    side="SELL",
                    requested_shares=order.requested_shares,
                    filled_shares=0,
                    price=None,
                    gross_amount=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    commission=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    net_cash_delta=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    status="no_fill",
                    reason_code=reason,
                )
            )
            continue
        sell_shares = min(order.requested_shares, max(held, 0))
        if sell_shares <= 0:
            results.append(
                PaperOrderResult(
                    symbol=order.symbol,
                    side="SELL",
                    requested_shares=order.requested_shares,
                    filled_shares=0,
                    price=format(price, "f"),
                    gross_amount=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    commission=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    net_cash_delta=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    status="no_fill",
                    reason_code="no_shares_held",
                )
            )
            continue
        gross = _money(price * Decimal(sell_shares))
        comm = _fee(gross, commission_rate)
        tax = _fee(gross, sell_tax_rate)
        net = _money(gross - comm - tax)
        cash = _money(cash + net)
        positions[order.symbol] = held - sell_shares
        results.append(
            PaperOrderResult(
                symbol=order.symbol,
                side="SELL",
                requested_shares=order.requested_shares,
                filled_shares=sell_shares,
                price=format(price, "f"),
                gross_amount=format(gross, "f"),
                commission=format(comm, "f"),
                tax=format(tax, "f"),
                net_cash_delta=format(net, "f"),
                status="filled" if sell_shares == order.requested_shares else "partial_fill",
                reason_code="ok",
            )
        )

    # 2. 買單僅可使用「期初現金 + 已成交賣單淨入帳」。
    for order in ordered_buys:
        state, price, reason = classified[order.symbol]
        if state == "no_fill" or price is None:
            results.append(
                PaperOrderResult(
                    symbol=order.symbol,
                    side="BUY",
                    requested_shares=order.requested_shares,
                    filled_shares=0,
                    price=None,
                    gross_amount=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    commission=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    net_cash_delta=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    status="no_fill",
                    reason_code=reason,
                )
            )
            continue
        unit_cost = price * (Decimal("1") + commission_rate)
        max_affordable = int((cash / unit_cost).to_integral_value(rounding=ROUND_DOWN))
        fill_shares = min(order.requested_shares, max(max_affordable, 0))
        while fill_shares > 0:
            gross = _money(price * Decimal(fill_shares))
            comm = _fee(gross, commission_rate)
            total_cost = _money(gross + comm)
            if total_cost <= cash:
                break
            fill_shares -= 1
        if fill_shares <= 0:
            results.append(
                PaperOrderResult(
                    symbol=order.symbol,
                    side="BUY",
                    requested_shares=order.requested_shares,
                    filled_shares=0,
                    price=format(price, "f"),
                    gross_amount=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    commission=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    net_cash_delta=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                    status="rejected_insufficient_cash",
                    reason_code="insufficient_cash_due_to_available_funds",
                )
            )
            continue
        gross = _money(price * Decimal(fill_shares))
        comm = _fee(gross, commission_rate)
        total_cost = _money(gross + comm)
        cash = _money(cash - total_cost)
        positions[order.symbol] = positions.get(order.symbol, 0) + fill_shares
        results.append(
            PaperOrderResult(
                symbol=order.symbol,
                side="BUY",
                requested_shares=order.requested_shares,
                filled_shares=fill_shares,
                price=format(price, "f"),
                gross_amount=format(gross, "f"),
                commission=format(comm, "f"),
                tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                net_cash_delta=format(-total_cost, "f"),
                status="filled" if fill_shares == order.requested_shares else "partial_fill",
                reason_code="ok" if fill_shares == order.requested_shares else "cash_constrained_partial_fill",
            )
        )

    # 3. 獨立對平驗證
    total_commission = _money(sum((Decimal(r.commission) for r in results), ZERO))
    total_tax = _money(sum((Decimal(r.tax) for r in results), ZERO))
    expected_ending_cash = _money(
        _money(starting_cash) + sum((Decimal(r.net_cash_delta) for r in results), ZERO)
    )
    if cash != expected_ending_cash or cash < ZERO:
        raise PaperPerOrderSettlementError("cash_reconciliation_failed")
    for sym in set(starting_positions) | {r.symbol for r in results}:
        buy_qty = sum(r.filled_shares for r in results if r.symbol == sym and r.side == "BUY")
        sell_qty = sum(r.filled_shares for r in results if r.symbol == sym and r.side == "SELL")
        expected_qty = starting_positions.get(sym, 0) + buy_qty - sell_qty
        if positions.get(sym, 0) != expected_qty or expected_qty < 0:
            raise PaperPerOrderSettlementError(f"position_reconciliation_failed:{sym}")
    for r in results:
        if r.status == "no_fill" and (
            r.filled_shares != 0
            or Decimal(r.gross_amount) != ZERO
            or Decimal(r.commission) != ZERO
            or Decimal(r.tax) != ZERO
        ):
            raise PaperPerOrderSettlementError(f"no_fill_nonzero_amount:{r.symbol}")

    filled_count = sum(1 for r in results if r.status in {"filled", "partial_fill"})
    no_fill_count = sum(1 for r in results if r.status == "no_fill")
    rejected_count = sum(1 for r in results if r.status == "rejected_insufficient_cash")
    if filled_count + no_fill_count + rejected_count != len(orders):
        raise PaperPerOrderSettlementError("order_count_reconciliation_failed")

    return PerOrderSettlementBatchResult(
        batch_id=f"paper-batch-{batch_key[7:19]}",
        decision_date=decision_date,
        execution_date=execution_date,
        portfolio_id=portfolio_id,
        starting_cash=format(_money(starting_cash), "f"),
        ending_cash=format(cash, "f"),
        starting_positions={str(k): int(v) for k, v in sorted(starting_positions.items())},
        ending_positions={str(k): int(v) for k, v in sorted(positions.items()) if v != 0},
        orders=tuple(results),
        filled_count=filled_count,
        no_fill_count=no_fill_count,
        rejected_count=rejected_count,
        total_commission=format(total_commission, "f"),
        total_tax=format(total_tax, "f"),
        idempotency_key=batch_key,
        reconciled=True,
    )
