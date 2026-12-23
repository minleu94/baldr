from __future__ import annotations

from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import pytest

from data_module.paper_option_a_integration import (
    OptionAExecutionPolicy,
    OptionAIdempotencyConflictError,
    OptionAIntegrationError,
    OptionAPaperExecutionStore,
    execute_option_a_candidate_batch,
    inspect_legacy_paper_receipt,
    verify_option_a_sqlite_reconciliation,
)
from data_module.paper_per_order_settlement import (
    OpenPriceObservation,
    PaperOrderRequest,
)


def _official_1418_no_fill_obs() -> OpenPriceObservation:
    return OpenPriceObservation(
        symbol="1418",
        row_present=True,
        open_price=None,
        volume_shares=22,
        trade_count=17,
        board_lot_open_price=None,
        board_lot_volume_shares=0,
        odd_lot_volume_shares=22,
        official_zero_board_lot_proven=True,
    )


def _normal_obs(symbol: str, open_price: str, volume: int = 500_000) -> OpenPriceObservation:
    price = Decimal(open_price)
    return OpenPriceObservation(
        symbol=symbol,
        row_present=True,
        open_price=price,
        board_lot_open_price=price,
        volume_shares=volume,
        trade_count=200,
        board_lot_volume_shares=volume,
        odd_lot_volume_shares=0,
    )


def test_option_a_end_to_end_1418_no_fill_1325_fill_and_reconciles(tmp_path: Path) -> None:
    db_path = tmp_path / "option_a_working_copy.sqlite"
    store = OptionAPaperExecutionStore(db_path)
    store.initialize_portfolio(
        portfolio_id="paper-main",
        initial_cash=Decimal("100000.00"),
        initial_positions={"1418": 1000},
        as_of_date="2026-12-18",
    )

    orders = (
        PaperOrderRequest(symbol="1418", side="SELL", requested_shares=1000, order_seq=1),
        PaperOrderRequest(symbol="1325", side="BUY", requested_shares=1000, order_seq=2),
    )
    observations = {
        "1418": _official_1418_no_fill_obs(),
        "1325": _normal_obs("1325", "25.00"),
    }
    reference_volumes = {"1418": 100_000, "1325": 200_000}

    result = execute_option_a_candidate_batch(
        db_path=db_path,
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        reference_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:rec-20261218",
        orders=orders,
        observations=observations,
        reference_volumes=reference_volumes,
        reference_prices={"1418": Decimal("10.00"), "1325": Decimal("25.00")},
    )

    assert result.reconciled is True
    assert result.idempotent_replay is False
    assert result.filled_count == 1
    assert result.no_fill_count == 1
    assert result.rejected_count == 0
    assert result.ending_positions == {"1418": 1000, "1325": 1000}

    # 1325 買進 1000 股 @ 25.00 = 25,000.00；手續費 25000 * 0.001425 = 35.625 -> 35.63
    assert Decimal(result.total_commission) == Decimal("35.63")
    assert Decimal(result.total_tax) == Decimal("0.00")
    assert Decimal(result.ending_cash) == Decimal("100000.00") - Decimal("25035.63")

    report = verify_option_a_sqlite_reconciliation(db_path)
    assert report.reconciled is True
    assert report.batch_count == 1
    assert report.order_count == 2
    assert report.discrepancies == ()


def test_candidate_settlement_matches_formal_costs_for_frozen_fills(tmp_path: Path) -> None:
    from app_module.paper_portfolio_policy import PaperPortfolioPolicyConfig
    from data_module.paper_daily_execution_producer import _trade_financials
    from financial_module.units import apply_bps_to_price, bps_to_rate

    formal = PaperPortfolioPolicyConfig()
    policy = OptionAExecutionPolicy(
        commission_rate=bps_to_rate(formal.commission_bp_per_side),
        sell_tax_rate=bps_to_rate(formal.sell_tax_bp),
        minimum_cash_bp=formal.minimum_cash_bp,
    )
    reference = Decimal("100.00")
    buy = apply_bps_to_price(reference, formal.slippage_bp_per_side, side="buy")
    sell = apply_bps_to_price(reference, formal.slippage_bp_per_side, side="sell")
    store = OptionAPaperExecutionStore(tmp_path / "candidate_cost_parity.sqlite")
    arguments = dict(
        portfolio_id="paper-test", decision_date="2026-12-18", reference_date="2026-12-18",
        execution_date="2026-12-21", source_file_hash="isolated-frozen-fill-fixture",
        orders=(
            PaperOrderRequest("1418", "SELL", 1000, 1),
            PaperOrderRequest("1325", "SELL", 1000, 2),
            PaperOrderRequest("1326", "BUY", 1000, 3),
        ),
        observations={
            "1418": _official_1418_no_fill_obs(),
            "1325": _normal_obs("1325", str(sell)),
            "1326": _normal_obs("1326", str(buy)),
        },
        reference_volumes={"1418": 500_000, "1325": 500_000, "1326": 500_000},
        reference_prices={"1418": reference, "1325": reference, "1326": reference},
        starting_positions_if_uninitialized={"1418": 1000, "1325": 1000},
        starting_cash_if_uninitialized=Decimal("500000.00"), policy=policy,
    )
    result = store.execute_batch(**arguments)
    rows = {row.symbol: row for row in result.orders}
    cash = Decimal(result.starting_cash)
    for symbol, side, price in (("1325", "sell", sell), ("1326", "buy", buy)):
        gross, commission, tax, *_ = _trade_financials(
            reference=reference, fill_price=price, quantity=1000, side=side,
            policy=formal, total_value=Decimal("700000.00"),
        )
        row = rows[symbol]
        assert (Decimal(row.gross_amount), Decimal(row.commission), Decimal(row.tax)) == (gross, commission, tax)
        cash += (gross if side == "sell" else -gross) - commission - tax
    assert Decimal(result.ending_cash) == cash
    assert rows["1418"].filled_shares == 0
    assert result.ending_positions == {"1418": 1000, "1326": 1000}
    assert store.execute_batch(**arguments).idempotent_replay
    assert verify_option_a_sqlite_reconciliation(store.db_path).reconciled


def test_option_a_cash_reserve_liquidity_cap_and_lookahead_guard(tmp_path: Path) -> None:
    db_path = tmp_path / "option_a_caps.sqlite"
    store = OptionAPaperExecutionStore(db_path)
    # 期初現金 100,000，minimum_cash_bp=2000 -> 最低保留 20,000，可花 80,000
    store.initialize_portfolio(
        portfolio_id="paper-main",
        initial_cash=Decimal("100000.00"),
        initial_positions={"2330": 2000},
        as_of_date="2026-12-18",
    )

    # 拒絕 reference_date >= execution_date（防 look-ahead bias）
    with pytest.raises(OptionAIntegrationError, match="禁止 look-ahead"):
        store.execute_batch(
            portfolio_id="paper-main",
            decision_date="2026-12-18",
            reference_date="2026-12-21",
            execution_date="2026-12-21",
            source_file_hash="sha256:lookahead",
            orders=(PaperOrderRequest(symbol="2330", side="SELL", requested_shares=1000, order_seq=1),),
            observations={"2330": _normal_obs("2330", "100.00")},
            reference_volumes={"2330": 100_000},
        )

    # 2330 reference_volume=20,000 -> 5% = 1,000 股（只可賣出 1 張，即便委託 2 張）
    # 賣出 1000 股 @ 50.00 = 50,000；手續費 71.25；證交稅 150.00；淨入帳 49,778.75
    # 1325 reference_volume=1,000,000 -> 5% = 50,000 股；但最低現金保留 = (100000 + 2000*50)*20% = 40,000
    result = store.execute_batch(
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        reference_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:caps",
        orders=(
            PaperOrderRequest(symbol="2330", side="SELL", requested_shares=2000, order_seq=1),
            PaperOrderRequest(symbol="1325", side="BUY", requested_shares=5000, order_seq=2),
        ),
        observations={
            "2330": _normal_obs("2330", "50.00", volume=9_000_000),  # 成交日量很大，但不得用來放寬上限
            "1325": _normal_obs("1325", "30.00", volume=1_000_000),
        },
        reference_volumes={"2330": 20_000, "1325": 1_000_000},
        reference_prices={"2330": Decimal("50.00"), "1325": Decimal("30.00")},
        policy=OptionAExecutionPolicy(minimum_cash_bp=2000, max_participation_bp=500),
    )

    sell_2330 = next(o for o in result.orders if o.symbol == "2330")
    buy_1325 = next(o for o in result.orders if o.symbol == "1325")
    assert sell_2330.liquidity_cap_shares == 1000
    assert sell_2330.filled_shares == 1000
    assert sell_2330.status == "partial_fill"
    assert Decimal(sell_2330.tax) == Decimal("150.00")
    assert Decimal(sell_2330.commission) == Decimal("71.25")
    # 賣後現金 = 149,778.75，保留 40,000 -> 可花 109,778.75 -> 買 1325 @ 30.00 最多買 3000 股（90,128.25）
    assert buy_1325.filled_shares == 3000
    assert buy_1325.status == "partial_fill"
    assert Decimal(result.ending_cash) >= Decimal(result.minimum_cash_reserve)
    assert verify_option_a_sqlite_reconciliation(db_path).reconciled is True


def test_option_a_persistent_idempotency_and_hash_conflict(tmp_path: Path) -> None:
    db_path = tmp_path / "option_a_idem.sqlite"
    orders = (PaperOrderRequest(symbol="1325", side="BUY", requested_shares=1000, order_seq=1),)
    obs = {"1325": _normal_obs("1325", "25.00")}
    ref_vols = {"1325": 200_000}

    first = execute_option_a_candidate_batch(
        db_path=db_path,
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        reference_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:idem-001",
        orders=orders,
        observations=obs,
        reference_volumes=ref_vols,
        starting_cash_if_uninitialized=Decimal("100000.00"),
    )
    assert first.idempotent_replay is False

    # 同批次重跑 -> 直接讀回持久化結果，不重複入帳
    second = execute_option_a_candidate_batch(
        db_path=db_path,
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        reference_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:idem-001",
        orders=orders,
        observations=obs,
        reference_volumes=ref_vols,
    )
    assert second.idempotent_replay is True
    assert second.ending_cash == first.ending_cash
    assert second.ending_positions == first.ending_positions
    assert second.batch_id == first.batch_id

    # 同 idempotency_key 但竄改開盤價 -> 雜湊衝突拒絕
    tampered_obs = {"1325": _normal_obs("1325", "26.00")}
    with pytest.raises(OptionAIdempotencyConflictError):
        execute_option_a_candidate_batch(
            db_path=db_path,
            portfolio_id="paper-main",
            decision_date="2026-12-18",
            reference_date="2026-12-18",
            execution_date="2026-12-21",
            source_file_hash="sha256:idem-001",
            orders=orders,
            observations=tampered_obs,
            reference_volumes=ref_vols,
        )

    report = verify_option_a_sqlite_reconciliation(db_path)
    assert report.reconciled is True
    assert report.batch_count == 1


@pytest.mark.parametrize(
    "fault_stage",
    [
        "after_receipt_insert",
        "after_order_results_insert",
        "after_positions_update",
        "before_commit",
    ],
)
def test_option_a_transaction_atomicity_rollback_zero_residue(
    tmp_path: Path, fault_stage: str
) -> None:
    db_path = tmp_path / f"option_a_fault_{fault_stage}.sqlite"
    store = OptionAPaperExecutionStore(db_path)
    store.initialize_portfolio(
        portfolio_id="paper-main",
        initial_cash=Decimal("100000.00"),
        initial_positions={"1418": 1000},
        as_of_date="2026-12-18",
    )

    def _inject_fault(stage: str) -> None:
        if stage == fault_stage:
            raise RuntimeError(f"injected_crash:{stage}")

    orders = (
        PaperOrderRequest(symbol="1418", side="SELL", requested_shares=1000, order_seq=1),
        PaperOrderRequest(symbol="1325", side="BUY", requested_shares=1000, order_seq=2),
    )
    observations = {
        "1418": _official_1418_no_fill_obs(),
        "1325": _normal_obs("1325", "25.00"),
    }
    ref_vols = {"1418": 100_000, "1325": 200_000}

    with pytest.raises(RuntimeError, match=f"injected_crash:{fault_stage}"):
        store.execute_batch(
            portfolio_id="paper-main",
            decision_date="2026-12-18",
            reference_date="2026-12-18",
            execution_date="2026-12-21",
            source_file_hash="sha256:fault-test",
            orders=orders,
            observations=observations,
            reference_volumes=ref_vols,
            _fault_injection_hook=_inject_fault,
        )

    # 驗證現金、持倉、收據、訂單與帳本完全零殘留
    cash_after_fail, pos_after_fail = store.get_portfolio_state("paper-main")
    assert cash_after_fail == Decimal("100000.00")
    assert pos_after_fail == {"1418": 1000}
    report_after_fail = verify_option_a_sqlite_reconciliation(db_path)
    assert report_after_fail.reconciled is True
    assert report_after_fail.batch_count == 0
    assert report_after_fail.order_count == 0

    # 故障排除後重跑同一批可正常提交且對平
    recovered = store.execute_batch(
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        reference_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:fault-test",
        orders=orders,
        observations=observations,
        reference_volumes=ref_vols,
    )
    assert recovered.reconciled is True
    assert verify_option_a_sqlite_reconciliation(db_path).batch_count == 1


def test_option_a_unproven_odd_lot_blocks_without_writing_db(tmp_path: Path) -> None:
    db_path = tmp_path / "option_a_unproven.sqlite"
    store = OptionAPaperExecutionStore(db_path)
    store.initialize_portfolio(
        portfolio_id="paper-main",
        initial_cash=Decimal("100000.00"),
        initial_positions={"1418": 1000},
    )

    with pytest.raises(
        OptionAIntegrationError,
        match="unproven_zero_board_lot_cannot_distinguish_odd_lot",
    ):
        store.execute_batch(
            portfolio_id="paper-main",
            decision_date="2026-12-18",
            reference_date="2026-12-18",
            execution_date="2026-12-21",
            source_file_hash="sha256:unproven",
            orders=(PaperOrderRequest(symbol="1418", side="SELL", requested_shares=1000, order_seq=1),),
            observations={
                "1418": OpenPriceObservation(
                    symbol="1418",
                    row_present=True,
                    open_price=None,
                    volume_shares=22,
                    trade_count=17,
                )
            },
            reference_volumes={"1418": 100_000},
        )

    assert verify_option_a_sqlite_reconciliation(db_path).batch_count == 0


def test_option_a_legacy_receipt_compatibility_readonly(tmp_path: Path) -> None:
    receipt_dir = tmp_path / "legacy_receipts"
    receipt_dir.mkdir()

    missed_path = receipt_dir / "paper_execution_missed_2026-12-21.json"
    missed_payload = {
        "schema_version": "paper-execution-operational-receipt.v1",
        "status": "missed_session_no_fill",
        "queue_state": "rejected",
        "portfolio_id": "paper-main",
        "decision_date": "2026-12-18",
        "execution_date": "2026-12-21",
        "result": {"status": "missed_session_no_fill", "reason": "missed_session_no_fill", "fills": []},
    }
    missed_path.write_text(json.dumps(missed_payload, ensure_ascii=False), encoding="utf-8")

    policy_rej_path = receipt_dir / "paper_execution_policy_rej_2026-12-19.json"
    policy_rej_payload = {
        "schema_version": "paper-execution-operational-receipt.v1",
        "status": "rejected_nonretryable_policy",
        "queue_state": "rejected",
        "portfolio_id": "paper-main",
        "decision_date": "2026-12-17",
        "execution_date": "2026-12-18",
        "result": {"reason": "rejected_nonretryable_policy", "fills": []},
    }
    policy_rej_path.write_text(json.dumps(policy_rej_payload, ensure_ascii=False), encoding="utf-8")

    missed_before = hashlib.sha256(missed_path.read_bytes()).hexdigest()
    policy_before = hashlib.sha256(policy_rej_path.read_bytes()).hexdigest()

    store = OptionAPaperExecutionStore(tmp_path / "option_a_legacy_scan.sqlite")
    inspections = store.scan_legacy_receipts(receipt_dir)
    assert len(inspections) == 2
    by_kind = {item.receipt_kind: item for item in inspections}
    assert "missed_session_no_fill" in by_kind
    assert "rejected_nonretryable_policy" in by_kind
    assert by_kind["missed_session_no_fill"].recognized is True
    assert by_kind["rejected_nonretryable_policy"].recognized is True
    assert by_kind["missed_session_no_fill"].read_only_preserved is True

    # 單檔檢視亦保持原檔位元組不變
    single = inspect_legacy_paper_receipt(missed_path)
    assert single.receipt_kind == "missed_session_no_fill"
    assert hashlib.sha256(missed_path.read_bytes()).hexdigest() == missed_before
    assert hashlib.sha256(policy_rej_path.read_bytes()).hexdigest() == policy_before


def test_option_a_reconciliation_detects_tampering(tmp_path: Path) -> None:
    db_path = tmp_path / "option_a_tamper.sqlite"
    execute_option_a_candidate_batch(
        db_path=db_path,
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        reference_date="2026-12-18",
        execution_date="2026-12-21",
        source_file_hash="sha256:tamper-base",
        orders=(PaperOrderRequest(symbol="1325", side="BUY", requested_shares=1000, order_seq=1),),
        observations={"1325": _normal_obs("1325", "25.00")},
        reference_volumes={"1325": 200_000},
        starting_cash_if_uninitialized=Decimal("100000.00"),
    )
    assert verify_option_a_sqlite_reconciliation(db_path).reconciled is True

    # 模擬資料庫遭到外部竄改現金帳本
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("UPDATE option_a_cash_ledger SET cash_after = '999999.00'")
        conn.commit()
    finally:
        conn.close()

    tampered_report = verify_option_a_sqlite_reconciliation(db_path)
    assert tampered_report.reconciled is False
    assert len(tampered_report.discrepancies) > 0
def test_option_a_store_rejects_formal_root_before_creating_files(tmp_path, monkeypatch):
    formal_root = tmp_path / "formal"
    monkeypatch.setenv("DATA_ROOT", str(formal_root))
    with pytest.raises(ValueError, match="candidate_store_formal_data_root_forbidden"):
        OptionAPaperExecutionStore(formal_root / "sqlite" / "paper.sqlite")
    assert not formal_root.exists()
def test_option_a_binds_reference_marks_and_rejects_new_older_batch(tmp_path: Path) -> None:
    store = OptionAPaperExecutionStore(tmp_path / "option_a_chronology.sqlite")
    arguments = dict(
        portfolio_id="paper-main",
        decision_date="2026-12-18",
        reference_date="2026-12-18",
        execution_date="2026-12-22",
        source_file_hash="sha256:version",
        orders=(PaperOrderRequest(symbol="1325", side="BUY", requested_shares=1000),),
        observations={"1325": _normal_obs("1325", "25.00")},
        reference_volumes={"1325": 200_000},
        reference_prices={"1418": Decimal("30.00")},
        starting_cash_if_uninitialized=Decimal("100000.00"),
        starting_positions_if_uninitialized={"1418": 1000},
    )
    store.execute_batch(**arguments)
    with pytest.raises(OptionAIdempotencyConflictError):
        store.execute_batch(**(arguments | {"reference_prices": {"1418": Decimal("31.00")}}))
    with pytest.raises(OptionAIntegrationError, match="execution_date_before_last_settled_session"):
        store.execute_batch(**(arguments | {"execution_date": "2026-12-21"}))
    assert verify_option_a_sqlite_reconciliation(store.db_path).batch_count == 1
