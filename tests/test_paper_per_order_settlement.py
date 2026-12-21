from __future__ import annotations

from decimal import Decimal
import pytest

from data_module.paper_per_order_settlement import (
    OpenPriceObservation,
    PaperOrderRequest,
    PaperPerOrderSettlementError,
    settle_paper_orders_per_order,
)


def test_1418_official_zero_board_lot_no_fill_while_1325_fills_and_reconciles() -> None:
    orders = (
        PaperOrderRequest(symbol="1418", side="SELL", requested_shares=1000, order_seq=1),
        PaperOrderRequest(symbol="1325", side="BUY", requested_shares=1000, order_seq=2),
    )
    observations = {
        "1418": OpenPriceObservation(
            symbol="1418",
            row_present=True,
            open_price=None,
            volume_shares=22,
            trade_count=17,
            board_lot_open_price=None,
            board_lot_volume_shares=0,
            odd_lot_volume_shares=22,
            official_zero_board_lot_proven=True,
        ),
        "1325": OpenPriceObservation(
            symbol="1325",
            row_present=True,
            open_price=Decimal("25.00"),
            volume_shares=225000,
            trade_count=150,
            board_lot_open_price=Decimal("25.00"),
            board_lot_volume_shares=225000,
            odd_lot_volume_shares=0,
        ),
    }
    res = settle_paper_orders_per_order(
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:test",
        starting_cash=Decimal("50000.00"),
        starting_positions={"1418": 1000},
        orders=orders,
        observations=observations,
    )
    assert res.reconciled is True
    assert res.ending_positions == {"1418": 1000, "1325": 1000}
    assert res.filled_count == 1
    assert res.no_fill_count == 1
    assert res.rejected_count == 0
    sell_1418 = next(o for o in res.orders if o.symbol == "1418")
    assert sell_1418.status == "no_fill"
    assert sell_1418.reason_code == "confirmed_no_tradable_open:official_zero_board_lot_with_odd_lot_only"
    assert sell_1418.filled_shares == 0
    assert Decimal(sell_1418.net_cash_delta) == Decimal("0.00")


def test_volume_under_1000_without_official_board_lot_proof_blocks_fail_closed() -> None:
    """嚴禁僅憑 0 < volume_shares < 1000 推論零股 no_fill；無官方證據一律整包 blocked。"""
    orders = (
        PaperOrderRequest(symbol="1418", side="SELL", requested_shares=1000, order_seq=1),
        PaperOrderRequest(symbol="1325", side="BUY", requested_shares=1000, order_seq=2),
    )
    observations = {
        "1418": OpenPriceObservation(
            symbol="1418",
            row_present=True,
            open_price=None,
            volume_shares=22,
            trade_count=17,
            board_lot_volume_shares=None,
            official_zero_board_lot_proven=False,
        ),
        "1325": OpenPriceObservation(
            symbol="1325",
            row_present=True,
            open_price=Decimal("25.00"),
            volume_shares=225000,
            trade_count=150,
        ),
    }
    with pytest.raises(
        PaperPerOrderSettlementError,
        match="unproven_zero_board_lot_cannot_distinguish_odd_lot",
    ):
        settle_paper_orders_per_order(
            portfolio_id="paper-main",
            decision_date="2026-12-18",
            execution_date="2026-12-21",
            source_file_hash="sha256:test-unproven",
            starting_cash=Decimal("50000.00"),
            starting_positions={"1418": 1000},
            orders=orders,
            observations=observations,
        )


def test_zero_total_volume_without_official_board_lot_proof_blocks_fail_closed() -> None:
    obs = OpenPriceObservation(
        symbol="1418",
        row_present=True,
        open_price=None,
        volume_shares=0,
        trade_count=0,
        board_lot_volume_shares=None,
        official_zero_board_lot_proven=False,
        official_halt_proven=False,
    )
    state, price, reason = obs.classify()
    assert state == "blocked"
    assert price is None
    assert reason == "unproven_zero_board_lot_cannot_distinguish_odd_lot"


def test_official_zero_board_lot_or_halt_proof_allows_single_no_fill() -> None:
    obs_zero_bl = OpenPriceObservation(
        symbol="1418",
        row_present=True,
        open_price=None,
        volume_shares=0,
        trade_count=0,
        board_lot_volume_shares=0,
    )
    assert obs_zero_bl.classify() == (
        "no_fill",
        None,
        "confirmed_no_tradable_open:official_zero_board_lot",
    )

    obs_proven_flag = OpenPriceObservation(
        symbol="1418",
        row_present=True,
        open_price=None,
        volume_shares=22,
        trade_count=17,
        official_zero_board_lot_proven=True,
    )
    assert obs_proven_flag.classify() == (
        "no_fill",
        None,
        "confirmed_no_tradable_open:official_zero_board_lot",
    )

    obs_halt = OpenPriceObservation(
        symbol="1418",
        row_present=False,
        open_price=None,
        official_halt_proven=True,
    )
    assert obs_halt.classify() == (
        "no_fill",
        None,
        "confirmed_no_tradable_open:official_halt",
    )


def test_conflicting_or_inconsistent_board_lot_evidence_blocks() -> None:
    obs_conflict = OpenPriceObservation(
        symbol="1418",
        row_present=True,
        open_price=None,
        board_lot_volume_shares=1000,
        official_zero_board_lot_proven=True,
    )
    assert obs_conflict.classify()[0] == "blocked"
    assert obs_conflict.classify()[2] == "conflicting_board_lot_volume_evidence"

    obs_breakdown_mismatch = OpenPriceObservation(
        symbol="1418",
        row_present=True,
        open_price=None,
        volume_shares=100,
        board_lot_volume_shares=0,
        odd_lot_volume_shares=22,
        official_zero_board_lot_proven=True,
    )
    assert obs_breakdown_mismatch.classify()[0] == "blocked"
    assert obs_breakdown_mismatch.classify()[2] == "volume_breakdown_mismatch"

    obs_price_mismatch = OpenPriceObservation(
        symbol="1325",
        row_present=True,
        open_price=Decimal("25.00"),
        board_lot_open_price=Decimal("26.00"),
    )
    assert obs_price_mismatch.classify()[0] == "blocked"
    assert obs_price_mismatch.classify()[2] == "board_lot_open_price_mismatch"


def test_unfilled_sell_constrains_dependent_buy_no_negative_cash() -> None:
    orders = (
        PaperOrderRequest(symbol="1418", side="SELL", requested_shares=1000, order_seq=1),
        PaperOrderRequest(symbol="1536", side="BUY", requested_shares=1000, order_seq=2),
    )
    observations = {
        "1418": OpenPriceObservation(
            symbol="1418",
            row_present=True,
            open_price=None,
            volume_shares=22,
            trade_count=17,
            board_lot_volume_shares=0,
            odd_lot_volume_shares=22,
            official_zero_board_lot_proven=True,
        ),
        "1536": OpenPriceObservation(
            symbol="1536",
            row_present=True,
            open_price=Decimal("40.00"),
            volume_shares=2000000,
            trade_count=500,
        ),
    }
    res = settle_paper_orders_per_order(
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:test-cash",
        starting_cash=Decimal("10000.00"),
        starting_positions={"1418": 1000},
        orders=orders,
        observations=observations,
    )
    assert res.reconciled is True
    assert Decimal(res.ending_cash) >= Decimal("0.00")
    assert res.ending_positions["1418"] == 1000
    buy_1536 = next(o for o in res.orders if o.symbol == "1536")
    assert buy_1536.filled_shares < 1000
    assert buy_1536.status == "partial_fill"


def test_missing_row_without_halt_proof_blocks_whole_batch() -> None:
    orders = (
        PaperOrderRequest(symbol="1418", side="SELL", requested_shares=1000, order_seq=1),
        PaperOrderRequest(symbol="1325", side="BUY", requested_shares=1000, order_seq=2),
    )
    observations = {
        "1418": OpenPriceObservation(
            symbol="1418",
            row_present=False,
            open_price=None,
            volume_shares=0,
            trade_count=0,
            official_halt_proven=False,
        ),
        "1325": OpenPriceObservation(
            symbol="1325",
            row_present=True,
            open_price=Decimal("25.00"),
            volume_shares=225000,
            trade_count=150,
        ),
    }
    with pytest.raises(PaperPerOrderSettlementError, match="execution_date_row_missing_without_halt_proof"):
        settle_paper_orders_per_order(
            portfolio_id="paper-main",
            decision_date="2026-12-18",
            execution_date="2026-12-21",
            source_file_hash="sha256:test-missing",
            starting_cash=Decimal("50000.00"),
            starting_positions={"1418": 1000},
            orders=orders,
            observations=observations,
        )


def test_idempotent_rerun_returns_identical_batch_no_double_post() -> None:
    orders = (PaperOrderRequest(symbol="1325", side="BUY", requested_shares=1000, order_seq=1),)
    observations = {
        "1325": OpenPriceObservation(
            symbol="1325",
            row_present=True,
            open_price=Decimal("25.00"),
            volume_shares=225000,
            trade_count=150,
        ),
    }
    first = settle_paper_orders_per_order(
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:idem",
        starting_cash=Decimal("50000.00"),
        starting_positions={},
        orders=orders,
        observations=observations,
    )
    second = settle_paper_orders_per_order(
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:idem",
        starting_cash=Decimal("50000.00"),
        starting_positions={},
        orders=orders,
        observations=observations,
        existing_batches={first.idempotency_key: first},
    )
    assert second == first
    assert second.ending_positions == {"1325": 1000}
