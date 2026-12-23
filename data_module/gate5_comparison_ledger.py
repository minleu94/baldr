"""Gate 5 同池、同截止、同撮合、同成本比較帳本與成熟度追蹤。

本模組嚴格遵守量化精度與 fail-closed 原則：
- 所有金額、費率、權重與報酬計算一律使用 ``Decimal`` 與整數 ``bp``，嚴禁裸 ``float``。
- 所有比較臂（例如 ``Rule``、``A0``、``EW``、``V27_HGB``）必須共用相同的
  ``decision_date``、``cutoff_at``、``universe_hash``、``matching_contract``、
  ``commission_rate``、``sell_tax_rate``、``slippage_bp``；任一欄位不一致直接拒絕比較。
- 缺值或未解（``pending``／``missing``／``unfilled``／``receivable``）部位永久保留於分母，
  嚴禁踢出分母膨脹覆蓋率或報酬率。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any


BP_SCALE = Decimal("10000")
VALID_POSITION_STATUSES = frozenset(
    {"settled", "pending", "missing", "unfilled", "receivable"}
)
UNRESOLVED_POSITION_STATUSES = frozenset({"pending", "missing", "unfilled", "receivable"})


class Gate5ComparisonError(ValueError):
    """Gate 5 同池比較契約不一致或數值精度違規。"""


def _require_decimal(value: object, field_name: str, *, allow_negative: bool = False) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal) or not value.is_finite():
        raise Gate5ComparisonError(f"{field_name} 必須為有限 Decimal（禁止裸 float）")
    if not allow_negative and value < Decimal("0"):
        raise Gate5ComparisonError(f"{field_name} 不得為負數")
    return value


def _require_strict_int(value: object, field_name: str, *, allow_negative: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise Gate5ComparisonError(f"{field_name} 必須為整數")
    if not allow_negative and value < 0:
        raise Gate5ComparisonError(f"{field_name} 不得為負數")
    return value


def _require_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Gate5ComparisonError(f"{field_name} 不得為空字串")
    return value.strip()


def _require_aware_datetime(value: object, field_name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise Gate5ComparisonError(f"{field_name} 必須為含時區的 datetime")
    return value


def _require_date(value: object, field_name: str) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise Gate5ComparisonError(f"{field_name} 必須為 date")
    return value


def _to_bp(ratio: Decimal) -> int:
    """將 Decimal 比例精確換算為整數 bp（四捨五入）。"""
    return int((ratio * BP_SCALE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class ComparisonContract:
    """跨比較臂必須完全一致的共同池與交易成本契約。"""

    decision_date: date
    cutoff_at: datetime
    universe_hash: str
    matching_contract: str
    commission_rate: Decimal
    sell_tax_rate: Decimal
    slippage_bp: int

    def __post_init__(self) -> None:
        _require_date(self.decision_date, "decision_date")
        _require_aware_datetime(self.cutoff_at, "cutoff_at")
        _require_non_empty_str(self.universe_hash, "universe_hash")
        _require_non_empty_str(self.matching_contract, "matching_contract")
        _require_decimal(self.commission_rate, "commission_rate")
        _require_decimal(self.sell_tax_rate, "sell_tax_rate")
        _require_strict_int(self.slippage_bp, "slippage_bp")


@dataclass(frozen=True)
class ArmPositionRecord:
    """單臂單一標的之執行與結算紀錄（全額保留分母）。"""

    symbol: str
    target_weight: Decimal
    status: str
    allocated_capital: Decimal
    buy_notional: Decimal = Decimal("0")
    sell_notional: Decimal = Decimal("0")
    commission: Decimal = Decimal("0")
    sell_tax: Decimal = Decimal("0")
    slippage_cost: Decimal = Decimal("0")
    ending_value: Decimal | None = None

    def __post_init__(self) -> None:
        _require_non_empty_str(self.symbol, "symbol")
        weight = _require_decimal(self.target_weight, "target_weight")
        if weight <= Decimal("0") or weight > Decimal("1"):
            raise Gate5ComparisonError("target_weight 必須介於 (0, 1]")
        if self.status not in VALID_POSITION_STATUSES:
            raise Gate5ComparisonError(f"不支援的部位狀態: {self.status}")
        _require_decimal(self.allocated_capital, "allocated_capital")
        _require_decimal(self.buy_notional, "buy_notional")
        _require_decimal(self.sell_notional, "sell_notional")
        _require_decimal(self.commission, "commission")
        _require_decimal(self.sell_tax, "sell_tax")
        _require_decimal(self.slippage_cost, "slippage_cost")
        if self.status == "settled":
            if self.ending_value is None:
                raise Gate5ComparisonError("settled 部位必須提供 ending_value")
            _require_decimal(self.ending_value, "ending_value")
        elif self.ending_value is not None:
            _require_decimal(self.ending_value, "ending_value")


@dataclass(frozen=True)
class ArmLedgerSubmission:
    """單一比較臂（如 ``Rule``、``A0``、``EW``、``V27_HGB``）的提交帳本。"""

    arm_name: str
    contract: ComparisonContract
    initial_capital: Decimal
    positions: tuple[ArmPositionRecord, ...]

    def __post_init__(self) -> None:
        _require_non_empty_str(self.arm_name, "arm_name")
        if not isinstance(self.contract, ComparisonContract):
            raise Gate5ComparisonError("contract 必須為 ComparisonContract")
        cap = _require_decimal(self.initial_capital, "initial_capital")
        if cap <= Decimal("0"):
            raise Gate5ComparisonError("initial_capital 必須大於 0")
        if not self.positions:
            raise Gate5ComparisonError("positions 不得為空")
        symbols = [pos.symbol for pos in self.positions]
        if len(set(symbols)) != len(symbols):
            raise Gate5ComparisonError(f"比較臂 {self.arm_name} 含重複標的")
        if sum((p.allocated_capital for p in self.positions), Decimal("0")) > cap:
            raise Gate5ComparisonError("allocated_capital 合計超過初始本金")


class CommonPoolComparisonLedger:
    """Gate 5 同池比較帳本與成熟度追蹤器。

    - 強制核對各臂契約完全一致，任一欄位不符直接 fail-closed 拒絕。
    - 計算費後淨報酬（``Decimal``／整數 ``bp``）、相對基準臂（預設 ``EW``）超額報酬、
      換手率與未解分母保留統計。
    - 追蹤梯次成熟度（例如 12/18 梯次預定 H20 退出日 ``2027-01-19``）並輸出
      ``inconclusive`` 或 ``ready_for_owner_review``。
    """

    def __init__(
        self,
        *,
        cohort_id: str,
        expected_contract: ComparisonContract,
        scheduled_h20_exit_date: date,
        benchmark_arm: str = "EW",
        min_mature_cohorts: int = 20,
    ) -> None:
        self._cohort_id = _require_non_empty_str(cohort_id, "cohort_id")
        if not isinstance(expected_contract, ComparisonContract):
            raise Gate5ComparisonError("expected_contract 必須為 ComparisonContract")
        self._contract = expected_contract
        self._scheduled_h20_exit_date = _require_date(
            scheduled_h20_exit_date, "scheduled_h20_exit_date"
        )
        if self._scheduled_h20_exit_date <= self._contract.decision_date:
            raise Gate5ComparisonError("scheduled_h20_exit_date 必須晚於 decision_date")
        self._benchmark_arm = _require_non_empty_str(benchmark_arm, "benchmark_arm")
        self._min_mature_cohorts = _require_strict_int(
            min_mature_cohorts, "min_mature_cohorts"
        )
        if self._min_mature_cohorts <= 0:
            raise Gate5ComparisonError("min_mature_cohorts 必須大於 0")
        self._arms: dict[str, ArmLedgerSubmission] = {}

    @property
    def cohort_id(self) -> str:
        return self._cohort_id

    @property
    def contract(self) -> ComparisonContract:
        return self._contract

    @property
    def scheduled_h20_exit_date(self) -> date:
        return self._scheduled_h20_exit_date

    def register_arm(self, submission: ArmLedgerSubmission) -> None:
        """註冊單臂帳本；若任一契約欄位與共同契約不一致則直接 fail-closed。"""
        if not isinstance(submission, ArmLedgerSubmission):
            raise Gate5ComparisonError("submission 必須為 ArmLedgerSubmission")
        if submission.arm_name in self._arms:
            raise Gate5ComparisonError(f"重複註冊比較臂: {submission.arm_name}")

        self._assert_contract_match(submission.arm_name, submission.contract)
        if any(a.initial_capital != submission.initial_capital for a in self._arms.values()):
            raise Gate5ComparisonError("比較臂 initial_capital 不一致")

        # 核對目標權重總和不得超過 1（容許 1e-6 以內四捨五入誤差）
        total_weight = sum((p.target_weight for p in submission.positions), Decimal("0"))
        if total_weight <= Decimal("0") or total_weight > Decimal("1.000001"):
            raise Gate5ComparisonError(
                f"比較臂 {submission.arm_name} 目標權重總和異常: {total_weight}"
            )
        self._arms[submission.arm_name] = submission

    def _assert_contract_match(self, arm_name: str, candidate: ComparisonContract) -> None:
        mismatches: list[str] = []
        for field_name in (
            "decision_date",
            "cutoff_at",
            "universe_hash",
            "matching_contract",
            "commission_rate",
            "sell_tax_rate",
            "slippage_bp",
        ):
            expected_val = getattr(self._contract, field_name)
            actual_val = getattr(candidate, field_name)
            if expected_val != actual_val:
                mismatches.append(
                    f"{field_name}(expected={expected_val!r}, actual={actual_val!r})"
                )
        if mismatches:
            raise Gate5ComparisonError(
                f"比較臂 {arm_name} 契約不一致，拒絕同池比較: " + "; ".join(mismatches)
            )

    def _evaluate_arm(self, submission: ArmLedgerSubmission) -> dict[str, Any]:
        positions = submission.positions
        capital = submission.initial_capital

        denominator_count = len(positions)
        settled_count = sum(1 for p in positions if p.status == "settled")
        pending_count = sum(1 for p in positions if p.status == "pending")
        missing_count = sum(1 for p in positions if p.status == "missing")
        unfilled_count = sum(1 for p in positions if p.status == "unfilled")
        receivable_count = sum(1 for p in positions if p.status == "receivable")
        unresolved_count = sum(1 for p in positions if p.status in UNRESOLVED_POSITION_STATUSES)

        total_weight = sum((p.target_weight for p in positions), Decimal("0"))
        unresolved_weight = sum(
            (p.target_weight for p in positions if p.status in UNRESOLVED_POSITION_STATUSES),
            Decimal("0"),
        )

        total_buy = sum((p.buy_notional for p in positions), Decimal("0"))
        total_sell = sum((p.sell_notional for p in positions), Decimal("0"))
        total_commission = sum((p.commission for p in positions), Decimal("0"))
        total_sell_tax = sum((p.sell_tax for p in positions), Decimal("0"))
        total_slippage = sum((p.slippage_cost for p in positions), Decimal("0"))
        total_cost = total_commission + total_sell_tax + total_slippage

        # 單邊平均換手率 = (買進名目 + 賣出名目) / (2 * 初始本金)，嚴格保留全本金分母
        one_way_turnover_ratio = (total_buy + total_sell) / (Decimal("2") * capital)
        one_way_turnover_bp = _to_bp(one_way_turnover_ratio)

        # 費後淨損益：僅在全數部位 settled 時才公布最終費後淨報酬；
        # 若有 pending/missing 等未解部位，禁止踢出分母，改以 None 保留未決狀態。
        all_settled = unresolved_count == 0
        net_return_decimal: Decimal | None = None
        net_return_bp: int | None = None
        if all_settled:
            # 每個 settled 部位的 ending_value 已為期末資產（含留存現金與賣出淨回款）
            total_ending = sum(
                (p.ending_value for p in positions if p.ending_value is not None),
                Decimal("0"),
            )
            # 未分配本金仍在現金帳，不能當作損失。部位內留存現金已含於 ending_value。
            allocated = sum((p.allocated_capital for p in positions), Decimal("0"))
            net_pnl = total_ending - allocated
            net_return_decimal = net_pnl / capital
            net_return_bp = _to_bp(net_return_decimal)

        # 已結算部位對全分母（initial_capital）的貢獻（絕不縮小分母）
        settled_pnl_on_full_denominator = sum(
            (
                (p.ending_value - p.allocated_capital)
                for p in positions
                if p.status == "settled" and p.ending_value is not None
            ),
            Decimal("0"),
        )
        settled_contribution_full_denom_bp = _to_bp(
            settled_pnl_on_full_denominator / capital
        )

        return {
            "arm_name": submission.arm_name,
            "initial_capital": capital,
            "denominator_preserved": True,
            "denominator_total_count": denominator_count,
            "settled_count": settled_count,
            "pending_count": pending_count,
            "missing_count": missing_count,
            "unfilled_count": unfilled_count,
            "receivable_count": receivable_count,
            "unresolved_count": unresolved_count,
            "total_target_weight": total_weight,
            "unresolved_weight": unresolved_weight,
            "finalized": all_settled,
            "total_buy_notional": total_buy,
            "total_sell_notional": total_sell,
            "total_commission": total_commission,
            "total_sell_tax": total_sell_tax,
            "total_slippage_cost": total_slippage,
            "total_transaction_cost": total_cost,
            "turnover_ratio": one_way_turnover_ratio,
            "turnover_bp": one_way_turnover_bp,
            "net_return_decimal": net_return_decimal,
            "net_return_bp": net_return_bp,
            "settled_contribution_full_denominator_bp": settled_contribution_full_denom_bp,
            "excess_return_vs_benchmark_decimal": None,
            "excess_return_vs_benchmark_bp": None,
        }

    def evaluate(
        self,
        *,
        as_of_date: date,
        completed_mature_cohorts: int = 0,
    ) -> dict[str, Any]:
        """計算各臂費後績效、相對 EW 超額報酬、成熟度與 Gate 5 狀態判定。"""
        _require_date(as_of_date, "as_of_date")
        mature_cohorts = _require_strict_int(
            completed_mature_cohorts, "completed_mature_cohorts"
        )

        if not self._arms:
            raise Gate5ComparisonError("尚未註冊任何比較臂")
        if self._benchmark_arm not in self._arms:
            raise Gate5ComparisonError(f"缺少基準比較臂: {self._benchmark_arm}")

        arm_metrics: dict[str, dict[str, Any]] = {
            arm_name: self._evaluate_arm(submission)
            for arm_name, submission in self._arms.items()
        }

        ew_metric = arm_metrics[self._benchmark_arm]
        ew_net_dec: Decimal | None = ew_metric["net_return_decimal"]

        blockers: list[str] = []
        for name in sorted({"Rule", "A0", "EW"} - self._arms.keys()):
            blockers.append(f"missing_required_arm:{name}")
        # EW 持有完整共同池，其他臂可以只選 Top-K。
        pool = {p.symbol for p in self._arms["EW"].positions} if "EW" in self._arms else set()
        for arm_name, metric in arm_metrics.items():
            if pool and any(p.symbol not in pool for p in self._arms[arm_name].positions):
                blockers.append(f"outside_ew_pool:{arm_name}")
                continue
            arm_net_dec: Decimal | None = metric["net_return_decimal"]
            if arm_net_dec is not None and ew_net_dec is not None:
                excess_dec = arm_net_dec - ew_net_dec
                metric["excess_return_vs_benchmark_decimal"] = excess_dec
                metric["excess_return_vs_benchmark_bp"] = _to_bp(excess_dec)

        days_remaining = max(0, (self._scheduled_h20_exit_date - as_of_date).days)
        calendar_matured = as_of_date >= self._scheduled_h20_exit_date
        all_arms_finalized = all(m["finalized"] for m in arm_metrics.values())
        cohort_matured = calendar_matured and all_arms_finalized and not blockers

        effective_mature_cohorts = mature_cohorts + (1 if cohort_matured else 0)

        if len(self._arms) < 2:
            blockers.append("insufficient_comparison_arms")
        if not calendar_matured:
            blockers.append(
                f"h20_not_matured:scheduled_exit={self._scheduled_h20_exit_date.isoformat()}"
            )
        for arm_name, metric in arm_metrics.items():
            if metric["unresolved_count"] > 0:
                blockers.append(
                    f"unresolved_positions:{arm_name}:{metric['unresolved_count']}/{metric['denominator_total_count']}"
                )
        if effective_mature_cohorts < self._min_mature_cohorts:
            blockers.append(
                f"mature_cohorts_insufficient:{effective_mature_cohorts}/{self._min_mature_cohorts}"
            )

        gate5_status = "ready_for_owner_review" if not blockers else "inconclusive"

        return {
            "cohort_id": self._cohort_id,
            "decision_date": self._contract.decision_date.isoformat(),
            "cutoff_at": self._contract.cutoff_at.isoformat(),
            "universe_hash": self._contract.universe_hash,
            "matching_contract": self._contract.matching_contract,
            "commission_rate": self._contract.commission_rate,
            "sell_tax_rate": self._contract.sell_tax_rate,
            "slippage_bp": self._contract.slippage_bp,
            "benchmark_arm": self._benchmark_arm,
            "as_of_date": as_of_date.isoformat(),
            "scheduled_h20_exit_date": self._scheduled_h20_exit_date.isoformat(),
            "days_until_scheduled_exit": days_remaining,
            "cohort_matured": cohort_matured,
            "effective_mature_cohorts": effective_mature_cohorts,
            "min_mature_cohorts": self._min_mature_cohorts,
            "denominator_preserved": True,
            "arms": arm_metrics,
            "gate5_status": gate5_status,
            "owner_approval_required": True,
            "formal_credit": False,
            "blockers": tuple(blockers),
        }
