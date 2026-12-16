"""事後擷取的模擬退出，以獨立時鐘表達研究假設。"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Callable


@dataclass(frozen=True)
class RetrospectiveSimulatedOutcome:
    symbol: str
    entry_at: datetime
    exit_at: datetime
    assumed_maturity_at: datetime
    source_observed_at: datetime
    source_ref: str
    entry_net_cost: Decimal
    exit_net_proceeds: Decimal


def reconstruct_proxy_outcome(outcome: RetrospectiveSimulatedOutcome, *, fold_cutoff: datetime,
                              research_at: datetime, source_verified: Callable) -> dict:
    """區分假設的歷史成熟時點與事後來源時間，不改嚴格標籤路徑。

    外部驗證器核對候選來源、數值與明示假設。其通過不能證明成交、
    公司行動完整性或假設真實。回傳僅可作事後探索，不能當正式標籤
    或自動加入任何訓練集。
    """
    stamps = (outcome.entry_at, outcome.exit_at, outcome.assumed_maturity_at,
              outcome.source_observed_at, fold_cutoff, research_at)
    if (any(stamp.utcoffset() is None for stamp in stamps) or not outcome.symbol.strip()
            or not outcome.source_ref.strip() or not callable(source_verified)
            or outcome.entry_at >= outcome.exit_at
            or outcome.exit_at > outcome.assumed_maturity_at
            or outcome.source_observed_at < outcome.exit_at
            or outcome.assumed_maturity_at >= fold_cutoff or fold_cutoff > research_at
            or outcome.source_observed_at > research_at
            or not isinstance(outcome.entry_net_cost, Decimal) or not outcome.entry_net_cost.is_finite()
            or outcome.entry_net_cost <= 0
            or not isinstance(outcome.exit_net_proceeds, Decimal)
            or not outcome.exit_net_proceeds.is_finite() or outcome.exit_net_proceeds < 0):
        raise ValueError('invalid proxy outcome or clocks')
    if source_verified(outcome, research_at) is not True:
        raise ValueError('unverified proxy source or simulation assumptions')
    return {'symbol': outcome.symbol, 'simulated_net_return': outcome.exit_net_proceeds / outcome.entry_net_cost - 1,
            'exit_at': outcome.exit_at, 'assumed_maturity_at': outcome.assumed_maturity_at,
            'source_observed_at': outcome.source_observed_at, 'fold_cutoff': fold_cutoff,
            'research_at': research_at, 'source_ref': outcome.source_ref,
            'basis': 'retrospective_simulation', 'candidate_only': True,
            'formal_pit': False, 'training_authorized': False, 'promotion_eligible': False}
