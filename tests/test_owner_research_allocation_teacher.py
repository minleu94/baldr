from dataclasses import replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from scripts.research.owner_research_allocation_teacher import build_owner_research_teacher_targets
from app_module.owner_research_training_universe import read_owner_research_training_universe
from ml_module.allocation_contracts import AllocationWeightContract, CausalPortfolioState
from ml_module.allocation_teacher import (
    CausalAllocationTeacher,
    CausalAllocationTeacherPolicy,
    CausalTeacherRequest,
    TeacherCandidateOutcome,
)
from tests.test_owner_research_training_universe import _Calendar, _database


def _setup(tmp_path):
    database = tmp_path / "formal.sqlite"
    _database(database)
    universe = read_owner_research_training_universe(
        database, data_date=date(2026, 10, 2), calendar=_Calendar(),
        observed_at=datetime(2026, 10, 6, 9, tzinfo=ZoneInfo("Asia/Taipei")),
        stock_codes=("1000", "1001", "1002", "1003"),
    )
    state = CausalPortfolioState.create(
        as_of_date="2026-10-05", weights=AllocationWeightContract((), 10_000),
        weekly_turnover_used_bp=0,
    )
    candidates = tuple(TeacherCandidateOutcome(
        symbol=symbol, sector_id="sector", realized_after_cost_excess_20d_bp=performance,
        cvar_loss_bp=0, max_drawdown_bp=0, horizon_end_date="2026-11-02",
        label_available_at="2026-11-02T15:00:00+08:00", label_source_hash="sha256:" + "1" * 64,
    ) for symbol, performance in (("1000", 1000), ("1001", 2000), ("1002", 10000), ("1003", 5000)))
    request = CausalTeacherRequest(
        decision_date="2026-10-06", training_as_of=datetime.now(ZoneInfo("Asia/Taipei")).isoformat(),
        portfolio_state=state, candidates=candidates,
    )
    policy = CausalAllocationTeacherPolicy(
        grid_bp=1000, max_positions=2, max_single_position_bp=1000,
        search_beam_width=128, search_candidate_limit=8,
    )
    return universe, request, policy, database


def test_owner_research_teacher_filters_before_real_target_selection(tmp_path):
    universe, request, policy, database = _setup(tmp_path)
    before = database.read_bytes()
    ungated = CausalAllocationTeacher(policy).build_targets(request)
    assert "1002" in ungated.targets.target_weight_bp
    result = build_owner_research_teacher_targets(universe=universe, request=request, policy=policy)
    assert "1002" not in result.targets.target_weight_bp
    assert result.included_codes == ("1000", "1001")
    assert result.degraded_codes == ("1002",)
    assert result.unknown_codes == ("1003",)
    assert "1003" not in result.targets.target_weight_bp
    assert result.universe_identity_sha256 == universe.identity_sha256
    assert result.batch_identity_sha256 == universe.batch_identity_sha256
    assert result.formal_training_allowed is False
    assert result.historical_pit_eligible is False
    assert database.read_bytes() == before


def test_owner_teacher_rejects_excluded_position_and_incomplete_scope(tmp_path):
    universe, request, policy, _ = _setup(tmp_path)
    state = CausalPortfolioState.create(
        as_of_date="2026-10-05", weights=AllocationWeightContract((("1002", 1000),), 9000),
        weekly_turnover_used_bp=0,
    )
    with pytest.raises(ValueError, match="excluded_current_position"):
        build_owner_research_teacher_targets(universe=universe, request=replace(request, portfolio_state=state), policy=policy)
    with pytest.raises(ValueError, match="population_mismatch"):
        build_owner_research_teacher_targets(universe=universe, request=replace(request, candidates=request.candidates[:-1]), policy=policy)
    with pytest.raises(ValueError, match="population_mismatch"):
        build_owner_research_teacher_targets(universe=universe, request=replace(request, candidates=request.candidates + request.candidates[:1]), policy=policy)
    with pytest.raises(ValueError, match="decision_date_mismatch"):
        build_owner_research_teacher_targets(universe=universe, request=replace(request, decision_date="2026-10-07"), policy=policy)
    early = (datetime.fromisoformat(universe.batch_read_finished_at) - timedelta(microseconds=1)).isoformat()
    with pytest.raises(ValueError, match="training_before_source_read"):
        build_owner_research_teacher_targets(universe=universe, request=replace(request, training_as_of=early), policy=policy)
