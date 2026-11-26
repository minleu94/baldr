from dataclasses import replace
from decimal import Decimal
import pytest

from app_module.research_run_comparison_service import (
    ComparabilityStatus,
    ResearchRunComparisonService,
    condition_state,
    known_cost,
)
from app_module.research_run_dtos import ResearchRunMetadataDTO


def _run(run_id):
    return ResearchRunMetadataDTO(
        run_id=run_id, run_name=run_id, run_type="single_backtest",
        universe=["2330"], start_date="2026-01-01", end_date="2026-02-01",
        data_cutoff_date="2026-02-01", data_fingerprint="sha256:abc",
        execution_price="next_open", sizing_mode="fixed_amount",
        capital_cents=10000, fee_bp_x100=0, slippage_bp_x100=0,
        original_input={"raw_params": {"fee_bps": 0, "slippage_bps": 0}},
        data_manifest={"source_quality": "observed", "data_quality": "observed", "price_input_preparation": "observed", "execution_assumptions": {"fill": "next_open"}, "execution_contract": "next-session-open.v2", "run_status": "completed"},
    )


def test_unknown_and_zero_are_distinct_and_original_decimal_is_preserved():
    first = _run("a")
    unknown = replace(first, run_id="b", original_input={})
    assert known_cost(first, "fee_bp_x100", "fee_bps") == Decimal("0")
    assert known_cost(unknown, "fee_bp_x100", "fee_bps") is None
    assert condition_state([None, None]) == "未核齊"
    assert condition_state([None, Decimal("0")]) == "未核齊"
    result = ResearchRunComparisonService().evaluate_comparability([first, unknown])
    assert result.status == ComparabilityStatus.CAUTION
    assert result.condition_state == "未核齊"
    assert "手續費未核齊" in result.reasons
    assert ResearchRunComparisonService().evaluate_comparability([unknown, unknown]).status == ComparabilityStatus.CAUTION


def test_comparable_requires_known_conditions_and_quality():
    first = _run("a")
    service = ResearchRunComparisonService()
    same = service.evaluate_comparability([first, replace(first, run_id="b")])
    assert same.status == ComparabilityStatus.COMPARABLE
    assert same.condition_state == "相同"
    missing = replace(first, run_id="b", data_fingerprint="", sizing_mode="", data_manifest={"source_quality": "unknown", "data_quality": "observed"})
    result = service.evaluate_comparability([first, missing])
    assert result.status == ComparabilityStatus.CAUTION
    assert {"資料指紋未核齊", "部位配置未核齊", "來源品質未核齊"} <= set(result.reasons)
    differing = service.evaluate_comparability([first, replace(missing, data_fingerprint="different")])
    assert differing.status == ComparabilityStatus.INCOMPATIBLE
    assert differing.condition_state == "不同（另有未核齊）"
    assert service.evaluate_comparability([first, replace(first, run_id="b", run_type="other")]).status == ComparabilityStatus.INCOMPATIBLE


def test_degraded_quality_and_missing_assumptions_do_not_claim_difference():
    first = _run("a")
    service = ResearchRunComparisonService()
    degraded = replace(first, data_manifest={**first.data_manifest, "data_quality": "degraded"})
    result = service.evaluate_comparability([degraded, replace(degraded, run_id="b")])
    assert result.condition_state == "未核齊"
    assert "資料品質受限" in result.reasons
    missing = replace(first, data_manifest={**first.data_manifest, "execution_assumptions": {}})
    result = service.evaluate_comparability([missing, replace(missing, run_id="b")])
    assert result.condition_state == "未核齊"
    assert "原條件 execution_assumptions未核齊" in result.reasons
    result = service.evaluate_comparability([missing, replace(missing, run_id="b", sizing_mode="equal_weight")])
    assert result.condition_state == "不同（另有未核齊）"


@pytest.mark.parametrize("count", [0, 1])
def test_fewer_than_two_runs_never_claim_comparable(count):
    result = ResearchRunComparisonService().evaluate_comparability([_run("a")][:count])
    assert result.status == ComparabilityStatus.CAUTION
    assert result.condition_state == "未核齊"


@pytest.mark.parametrize("key,missing,second,third,reason", [
    ("fee", {}, {"fee_bps": 0}, {"fee_bps": 1}, "交易成本模型不同"),
    ("slippage", {}, {"slippage_bps": 0}, {"slippage_bps": 1}, "交易成本模型不同"),
    ("capital", {}, {"capital": 0}, {"capital": 1}, "交易成本模型不同"),
    ("start_date", "", "2026-01-01", "2026-01-02", "日期區間不同"),
    ("universe", [], ["2330"], ["2317"], "Universe 股票池不同"),
])
def test_three_runs_compare_all_known_values_and_preserve_missing(key, missing, second, third, reason):
    runs = []
    for index, value in enumerate((missing, second, third)):
        run = _run(str(index))
        if key in {"fee", "slippage", "capital"}:
            field = {"fee": "fee_bp_x100", "slippage": "slippage_bp_x100", "capital": "capital_cents"}[key]
            stored = int(next(iter(value.values())) * 100) if value else 0
            run = replace(run, **{field: stored}, original_input={"raw_params": value})
        else:
            run = replace(run, **{key: value})
        runs.append(run)
    result = ResearchRunComparisonService().evaluate_comparability(runs)
    assert result.condition_state == "不同（另有未核齊）"
    assert result.has_blocking_difference
    assert reason in result.reasons


def test_conflicting_saved_cost_and_missing_legacy_contract_are_unverified():
    first = _run("a")
    conflicting = replace(first, fee_bp_x100=100)
    assert known_cost(conflicting, "fee_bp_x100", "fee_bps") is None
    result = ResearchRunComparisonService().evaluate_comparability([conflicting, replace(conflicting, run_id="b", fee_bp_x100=200)])
    assert result.condition_state == "未核齊"
    assert result.status != ComparabilityStatus.COMPARABLE
    legacy = replace(first, data_manifest={key: value for key, value in first.data_manifest.items() if key not in {"execution_contract", "run_status"}})
    result = ResearchRunComparisonService().evaluate_comparability([legacy, replace(legacy, run_id="b")])
    assert result.condition_state == "未核齊"
    assert "原條件 execution_contract未核齊" in result.reasons
    assert "原條件 run_status未核齊" in result.reasons
