"""Owner T+1 研究母體進入配置 teacher 前的品質邊界。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app_module.owner_research_training_universe import OwnerResearchTrainingUniverse
from ml_module.allocation_contracts import AllocationTargets, CausalPortfolioState
from ml_module.allocation_teacher import (
    CausalAllocationTeacher,
    CausalAllocationTeacherPolicy,
    CausalTeacherRequest,
    TeacherCandidateOutcome,
)


@dataclass(frozen=True, slots=True)
class OwnerResearchTeacherResult:
    """獨立研究結果；不承諾標籤來源已核驗，也不授予正式訓練資格。"""

    targets: AllocationTargets
    universe_identity_sha256: str
    batch_identity_sha256: str
    included_codes: tuple[str, ...]
    degraded_codes: tuple[str, ...]
    unknown_codes: tuple[str, ...]
    search_complete: bool
    formal_training_allowed: bool = field(default=False, init=False)
    historical_pit_eligible: bool = field(default=False, init=False)


def build_owner_research_teacher_targets(
    *,
    universe: OwnerResearchTrainingUniverse,
    request: CausalTeacherRequest,
    policy: CausalAllocationTeacherPolicy | None = None,
) -> OwnerResearchTeacherResult:
    """先依完整清冊排除，再建立研究標籤；呼叫端仍須核驗原始 outcome 收據。"""
    if type(universe) is not OwnerResearchTrainingUniverse:
        raise ValueError("owner_teacher_universe_required")
    universe.validate()
    if type(request) is not CausalTeacherRequest:
        raise ValueError("owner_teacher_request_required")
    if request.decision_date != universe.monthly_snapshot.decision_date:
        raise ValueError("owner_teacher_decision_date_mismatch")
    try:
        training_at = datetime.fromisoformat(request.training_as_of.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("owner_teacher_training_clock_invalid") from exc
    if training_at.tzinfo is None or training_at.utcoffset() is None:
        raise ValueError("owner_teacher_training_clock_invalid")
    if (training_at < universe.approval.decision_at
            or training_at < datetime.fromisoformat(universe.batch_read_finished_at)):
        raise ValueError("owner_teacher_training_before_source_read")

    candidates = request.candidates
    if (not isinstance(candidates, tuple)
            or any(type(candidate) is not TeacherCandidateOutcome for candidate in candidates)
            or type(request.portfolio_state) is not CausalPortfolioState):
        raise ValueError("owner_teacher_candidates_invalid")
    symbols = tuple(candidate.symbol for candidate in candidates)
    selected = universe.select_candidate_codes(symbols)
    eligible = frozenset(selected)
    if not eligible:
        raise ValueError("owner_teacher_no_eligible_candidates")
    if any(symbol not in eligible for symbol, _weight in request.portfolio_state.weights.positions_bp):
        raise ValueError("owner_teacher_excluded_current_position")
    filtered = tuple(candidate for candidate in candidates if candidate.symbol in eligible)
    result = CausalAllocationTeacher(policy).build_targets(CausalTeacherRequest(
        decision_date=request.decision_date,
        training_as_of=request.training_as_of,
        portfolio_state=request.portfolio_state,
        candidates=filtered,
    ))
    return OwnerResearchTeacherResult(
        targets=result.targets,
        universe_identity_sha256=universe.identity_sha256,
        batch_identity_sha256=universe.batch_identity_sha256,
        included_codes=selected,
        degraded_codes=universe.degraded_codes,
        unknown_codes=universe.unknown_codes,
        search_complete=result.search_complete,
    )
