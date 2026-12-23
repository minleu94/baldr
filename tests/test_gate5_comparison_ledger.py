"""Gate 5 同池、同截止、同撮合、同成本比較帳本單元測試。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from data_module.gate5_comparison_ledger import (
    ArmLedgerSubmission,
    ArmPositionRecord,
    CommonPoolComparisonLedger,
    ComparisonContract,
    Gate5ComparisonError,
)


TAIPEI = timezone(timedelta(hours=8))
UNIVERSE_HASH = "sha256:" + ("a" * 64)


def _base_contract(**overrides: object) -> ComparisonContract:
    params: dict[str, object] = {
        "decision_date": date(2026, 12, 18),
        "cutoff_at": datetime(2026, 12, 18, 8, 30, tzinfo=TAIPEI),
        "universe_hash": UNIVERSE_HASH,
        "matching_contract": "intraday_odd_lot_first_print_v1",
        "commission_rate": Decimal("0.000498"),
        "sell_tax_rate": Decimal("0.003"),
        "slippage_bp": 15,
    }
    params.update(overrides)
    return ComparisonContract(**params)  # type: ignore[arg-type]


def _settled_arm(
    arm_name: str,
    contract: ComparisonContract,
    ending_total: Decimal,
    buy_notional: Decimal = Decimal("95000"),
    sell_notional: Decimal = Decimal("95000"),
) -> ArmLedgerSubmission:
    half_cap = Decimal("50000")
    half_end = ending_total / Decimal("2")
    return ArmLedgerSubmission(
        arm_name=arm_name,
        contract=contract,
        initial_capital=Decimal("100000"),
        positions=(
            ArmPositionRecord(
                symbol="2330",
                target_weight=Decimal("0.5"),
                status="settled",
                allocated_capital=half_cap,
                buy_notional=buy_notional / Decimal("2"),
                sell_notional=sell_notional / Decimal("2"),
                commission=Decimal("40"),
                sell_tax=Decimal("142"),
                slippage_cost=Decimal("142.50"),
                ending_value=half_end,
            ),
            ArmPositionRecord(
                symbol="2317",
                target_weight=Decimal("0.5"),
                status="settled",
                allocated_capital=half_cap,
                buy_notional=buy_notional / Decimal("2"),
                sell_notional=sell_notional / Decimal("2"),
                commission=Decimal("40"),
                sell_tax=Decimal("142"),
                slippage_cost=Decimal("142.50"),
                ending_value=half_end,
            ),
        ),
    )


def test_common_pool_comparison_ledger_computes_net_return_excess_and_turnover() -> None:
    contract = _base_contract()
    ledger = CommonPoolComparisonLedger(
        cohort_id="cohort-20261218",
        expected_contract=contract,
        scheduled_h20_exit_date=date(2027, 1, 19),
        min_mature_cohorts=20,
    )
    ledger.register_arm(_settled_arm("EW", contract, Decimal("102000")))
    ledger.register_arm(_settled_arm("Rule", contract, Decimal("103500")))
    ledger.register_arm(_settled_arm("A0", contract, Decimal("104000")))
    ledger.register_arm(_settled_arm("V27_HGB", contract, Decimal("105000")))

    report = ledger.evaluate(as_of_date=date(2027, 1, 19), completed_mature_cohorts=19)
    assert report["gate5_status"] == "ready_for_owner_review"
    assert report["cohort_matured"] is True
    assert report["owner_approval_required"] is True
    assert report["formal_credit"] is False
    assert report["blockers"] == ()

    assert report["arms"]["EW"]["net_return_bp"] == 200
    assert report["arms"]["Rule"]["net_return_bp"] == 350
    assert report["arms"]["Rule"]["excess_return_vs_benchmark_bp"] == 150
    assert report["arms"]["A0"]["excess_return_vs_benchmark_bp"] == 200
    assert report["arms"]["V27_HGB"]["excess_return_vs_benchmark_bp"] == 300
    # 單邊平均換手率 = (95000 + 95000) / (2 * 100000) = 0.95 = 9500 bp
    assert report["arms"]["EW"]["turnover_ratio"] == Decimal("0.95")
    assert report["arms"]["EW"]["turnover_bp"] == 9500


@pytest.mark.parametrize(
    "override",
    [
        {"decision_date": date(2026, 12, 17)},
        {"cutoff_at": datetime(2026, 12, 18, 9, 0, tzinfo=TAIPEI)},
        {"universe_hash": "sha256:" + ("b" * 64)},
        {"matching_contract": "close_auction_v1"},
        {"commission_rate": Decimal("0.001425")},
        {"sell_tax_rate": Decimal("0.001")},
        {"slippage_bp": 30},
    ],
)
def test_common_pool_ledger_fail_closed_on_any_contract_mismatch(
    override: dict[str, object],
) -> None:
    expected = _base_contract()
    mismatched = _base_contract(**override)

    ledger = CommonPoolComparisonLedger(
        cohort_id="cohort-20261218",
        expected_contract=expected,
        scheduled_h20_exit_date=date(2027, 1, 19),
    )
    ledger.register_arm(_settled_arm("EW", expected, Decimal("100000")))

    with pytest.raises(Gate5ComparisonError):
        ledger.register_arm(_settled_arm("Rule", mismatched, Decimal("101000")))


def test_common_pool_ledger_preserves_denominator_for_pending_and_missing_and_tracks_h20() -> None:
    contract = _base_contract()
    ledger = CommonPoolComparisonLedger(
        cohort_id="cohort-20261218",
        expected_contract=contract,
        scheduled_h20_exit_date=date(2027, 1, 19),
        min_mature_cohorts=20,
    )
    ledger.register_arm(_settled_arm("EW", contract, Decimal("101000")))
    ledger.register_arm(
        ArmLedgerSubmission(
            arm_name="Rule",
            contract=contract,
            initial_capital=Decimal("100000"),
            positions=(
                ArmPositionRecord(
                    symbol="2330",
                    target_weight=Decimal("0.4"),
                    status="settled",
                    allocated_capital=Decimal("40000"),
                    ending_value=Decimal("42000"),
                ),
                ArmPositionRecord(
                    symbol="3529",
                    target_weight=Decimal("0.3"),
                    status="pending",
                    allocated_capital=Decimal("30000"),
                ),
                ArmPositionRecord(
                    symbol="6274",
                    target_weight=Decimal("0.3"),
                    status="missing",
                    allocated_capital=Decimal("30000"),
                ),
            ),
        )
    )

    report = ledger.evaluate(as_of_date=date(2026, 12, 21), completed_mature_cohorts=0)
    assert report["gate5_status"] == "inconclusive"
    assert report["cohort_matured"] is False
    assert report["days_until_scheduled_exit"] == 29
    assert "h20_not_matured:scheduled_exit=2027-01-19" in report["blockers"]
    assert "unresolved_positions:Rule:2/3" in report["blockers"]

    rule_stats = report["arms"]["Rule"]
    assert rule_stats["denominator_preserved"] is True
    assert rule_stats["denominator_total_count"] == 3
    assert rule_stats["unresolved_count"] == 2
    assert rule_stats["unresolved_weight"] == Decimal("0.6")
    assert rule_stats["finalized"] is False
    assert rule_stats["net_return_bp"] is None
    assert rule_stats["excess_return_vs_benchmark_bp"] is None
    # 已結算部位對全分母貢獻 = (42000 - 40000) / 100000 = +200 bp（不可把 pending/missing 踢出分母）
    assert rule_stats["settled_contribution_full_denominator_bp"] == 200


@pytest.mark.parametrize("missing", ["A0", "Rule"])
def test_missing_required_arm_cannot_mature(missing: str) -> None:
    contract = _base_contract()
    ledger = CommonPoolComparisonLedger(
        cohort_id="partial", expected_contract=contract, scheduled_h20_exit_date=date(2027, 1, 19)
    )
    for name in ("EW", "Rule", "A0", "V27_HGB"):
        if name != missing:
            ledger.register_arm(_settled_arm(name, contract, Decimal("100000")))
    result = ledger.evaluate(as_of_date=date(2027, 1, 20), completed_mature_cohorts=20)
    assert not result["cohort_matured"]
    assert result["gate5_status"] == "inconclusive"
    assert f"missing_required_arm:{missing}" in result["blockers"]


def test_unallocated_cash_and_pool_boundary() -> None:
    contract = _base_contract()
    ledger = CommonPoolComparisonLedger(
        cohort_id="cash", expected_contract=contract, scheduled_h20_exit_date=date(2027, 1, 19)
    )
    ew = _settled_arm("EW", contract, Decimal("100000"))
    ledger.register_arm(ew)
    with pytest.raises(Gate5ComparisonError, match="allocated_capital"):
        replace(ew, initial_capital=Decimal("99999"))
    with pytest.raises(Gate5ComparisonError, match="initial_capital"):
        ledger.register_arm(replace(ew, arm_name="Rule", initial_capital=Decimal("100001")))
    ledger.register_arm(replace(ew, arm_name="Rule", positions=ew.positions[:1]))
    ledger.register_arm(replace(ew, arm_name="A0", positions=(replace(ew.positions[0], symbol="9999"),)))
    result = ledger.evaluate(as_of_date=date(2027, 1, 20), completed_mature_cohorts=20)
    assert result["arms"]["Rule"]["net_return_bp"] == 0
    assert result["arms"]["A0"]["excess_return_vs_benchmark_bp"] is None
    assert result["blockers"] == ("outside_ew_pool:A0",)
    assert not result["cohort_matured"]


def test_bare_float_rejected_in_contract_and_positions() -> None:
    with pytest.raises(Gate5ComparisonError):
        _base_contract(commission_rate=0.000498)

    with pytest.raises(Gate5ComparisonError):
        ArmPositionRecord(
            symbol="2330",
            target_weight=0.5,  # type: ignore[arg-type]
            status="pending",
            allocated_capital=Decimal("50000"),
        )
