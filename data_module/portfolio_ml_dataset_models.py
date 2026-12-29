"""PIT 訓練資料組裝使用的內部型別與來源約束。"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

from ml_module.allocation_contracts import CausalPortfolioState

_PORTFOLIO_STATE_REPLAY_SCHEMA_VERSION = "causal-portfolio-state-replay-v1"
_CORPORATE_ACTION_CUSTODY_SCHEMA_VERSION = "portfolio-ml-corporate-action-custody.v1"
_OFFICIAL_TRADE_RESTRICTION_CUSTODY_SCHEMA_VERSION = "portfolio-ml-official-trade-restriction-custody.v1"


@dataclass(frozen=True)
class _FeatureDefinition:
    feature_id: str
    base_feature_id: str
    table_name: str
    family_id: str
    source_id: str
    scale: int
    stale_after_days: int
    record_hash: str
    scope: str
    dimension_values: tuple[str, ...] = ()


@dataclass(frozen=True)
class _FoldWindow:
    fold_id: str
    train_end_date: str
    test_start: str
    test_end: str
    purge_trading_days: int
    embargo_trading_days: int


@dataclass(frozen=True)
class _Label:
    horizon: int
    horizon_end_date: str
    available_at: str
    excess_return_bp: int
    sector_excess_return_bp: int | None
    sector_excess_observed: bool
    sector_excess_missing_reason: str | None
    downside_observed: bool
    mae_loss_bp: int
    mfe_gain_bp: int
    realized_volatility_bp: int
    max_drawdown_bp: int
    tail_loss_bp: int
    fill_feasible_observed: bool
    source_hash: str


@dataclass(frozen=True)
class _CurrentValue:
    value_int: int | None
    scale: int
    event_at: str
    available_at: str
    revision_id: str
    quality: str
    source_value_hash: str
    stale_after_days: int
    formal_training_eligible: bool
    missing_mask: bool
    quality_blocked_mask: bool


_CurrentFeatureCache = dict[
    str,
    dict[str, dict[str, _CurrentValue]],
]
TeacherDiagnostics = dict[str, int]


@dataclass(frozen=True)
class _PortfolioStateReplayEntry:
    decision_date: str
    transition_hash: str
    state: CausalPortfolioState


@dataclass(frozen=True)
class _PortfolioStateReplay:
    entries: tuple[_PortfolioStateReplayEntry, ...]
    ledger_manifest_hash: str
    policy_hash: str
    transition_chain_hash: str
    cash_only_fallback: bool
    decision_dates: tuple[str, ...] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        decision_dates = tuple(
            entry.decision_date for entry in self.entries
        )
        if decision_dates != tuple(sorted(set(decision_dates))):
            raise ValueError(
                "portfolio state replay decision dates must be unique and sorted"
            )
        object.__setattr__(self, "decision_dates", decision_dates)

    def state_for(self, decision_date: str) -> CausalPortfolioState:
        index = bisect_left(self.decision_dates, decision_date)
        if (
            index < len(self.decision_dates)
            and self.decision_dates[index] == decision_date
        ):
            return self.entries[index].state
        raise KeyError(f"portfolio state replay misses decision date: {decision_date}")

    def custody_payload(self) -> dict[str, Any]:
        return {
            "schema_version": _PORTFOLIO_STATE_REPLAY_SCHEMA_VERSION,
            "mode": (
                "per_decision_t_minus_1_cash_only_fallback"
                if self.cash_only_fallback
                else "per_decision_t_minus_1_ledger"
            ),
            "ledger_present": not self.cash_only_fallback,
            "ledger_manifest_hash": self.ledger_manifest_hash,
            "policy_hash": self.policy_hash,
            "transition_chain_hash": self.transition_chain_hash,
            "transition_count": len(self.entries),
            "cash_only_fallback": self.cash_only_fallback,
            "teacher_targets_replayed_into_state": False,
            "turnover_observed": not self.cash_only_fallback,
            "cooldown_observed": not self.cash_only_fallback,
            "turnover_learning_claim_allowed": not self.cash_only_fallback,
            "cooldown_learning_claim_allowed": not self.cash_only_fallback,
        }


@dataclass(frozen=True)
class _TradeRestrictionEvent:
    natural_key: str
    symbol: str
    event_type: str
    effective_at: datetime
    available_at: datetime
    event_id: str
    revision_id: str
    revision_availability_ambiguous: bool


@dataclass(frozen=True)
class _CorporateActionCustody:
    manifest_present: bool
    manifest_hash: str
    manifest_file_hash: str
    canonical_events_hash: str
    canonical_event_count: int
    label_ledger_event_count: int
    eligible_label_ledger_event_count: int
    eligible_effective_date_count: int
    effective_dates_by_symbol: Mapping[str, tuple[str, ...]]
    min_effective_date: str | None = None
    max_effective_date: str | None = None
    trade_restriction_events_by_symbol: Mapping[
        str, tuple[_TradeRestrictionEvent, ...]
    ] = field(default_factory=dict)
    trade_restriction_source_count: int = 0
    trade_restriction_source_coverage_complete: bool = False
    trade_restriction_ambiguity_count: int = 0

    @property
    def official_trade_restriction_timeline_present(self) -> bool:
        return bool(
            self.manifest_present
            and self.trade_restriction_source_count > 0
            and self.trade_restriction_source_coverage_complete
            and self.trade_restriction_ambiguity_count == 0
        )

    def custody_payload(self) -> dict[str, Any]:
        return {
            "schema_version": _CORPORATE_ACTION_CUSTODY_SCHEMA_VERSION,
            "manifest_present": self.manifest_present,
            "manifest_hash": self.manifest_hash,
            "manifest_file_hash": self.manifest_file_hash,
            "canonical_events_hash": self.canonical_events_hash,
            "canonical_event_count": self.canonical_event_count,
            "label_ledger_event_count": self.label_ledger_event_count,
            "eligible_label_ledger_event_count": (
                self.eligible_label_ledger_event_count
            ),
            "eligible_effective_date_count": (
                self.eligible_effective_date_count
            ),
            "covered_symbol_count": len(self.effective_dates_by_symbol),
            "min_effective_date": self.min_effective_date,
            "max_effective_date": self.max_effective_date,
            "allowed_use": "supervised_label_exclusion_and_ledger_only",
            "decision_feature_allowed": False,
            "post_event_values_used_as_features": False,
            "official_trade_restriction_timeline": {
                "schema_version": (
                    _OFFICIAL_TRADE_RESTRICTION_CUSTODY_SCHEMA_VERSION
                ),
                "present": self.official_trade_restriction_timeline_present,
                "source_count": self.trade_restriction_source_count,
                "source_coverage_complete": (
                    self.trade_restriction_source_coverage_complete
                ),
                "event_count": sum(
                    len(events)
                    for events in self.trade_restriction_events_by_symbol.values()
                ),
                "covered_symbol_count": len(
                    self.trade_restriction_events_by_symbol
                ),
                "revision_availability_ambiguity_count": (
                    self.trade_restriction_ambiguity_count
                ),
                "allowed_use": (
                    "formal_oos_replay_execution_restriction_only"
                ),
                "decision_feature_allowed": False,
                "post_event_values_used_as_features": False,
            },
        }
