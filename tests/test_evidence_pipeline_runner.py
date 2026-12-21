from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app_module.dtos import RecommendationDTO, RecommendationResultDTO
from app_module.decision_desk_snapshot_repository import DecisionDeskSnapshotRepository
from app_module.evidence_event_repository import EvidenceEventRepository
from app_module.evidence_event_service import EvidenceEventService
from app_module.evidence_event_dtos import EvidenceDataQuality, EvidenceEventType
from app_module.evidence_pipeline_runner import (
    EvidencePipelineRunner,
    _forward_outcome_warning_counts,
    _forward_summary_markdown_json,
    _advisory_count,
    _split_warning_and_advisory_counts,
    _transient_capture_ready,
    write_pipeline_report,
)
from app_module.evidence_pipeline_runner_dtos import (
    EvidencePipelineRunRequest,
    EvidencePipelineRunSummary,
    EvidencePipelineStepSummary,
    STEP_READY_WITH_ADVISORIES,
)
from app_module.recommendation_repository import RecommendationRepository
from data_module.config import TWStockConfig
from tests.forward_outcome_test_support import write_verified_test_calendar_cache
from tests.test_evidence_pipeline_smoke import _seed_market_db


def _config(tmp_path: Path) -> TWStockConfig:
    config = TWStockConfig(data_root=tmp_path / "data", output_root=tmp_path / "output")
    config.db_file = tmp_path / "data" / "sqlite" / "twstock.db"
    config.db_file.parent.mkdir(parents=True, exist_ok=True)
    config.official_calendar_cache_path = write_verified_test_calendar_cache(
        tmp_path / "calendar"
    ).parent
    return config


def _seed_recommendation(
    config: TWStockConfig,
    *,
    result_id: str = "runner-rec",
    score_percentile_bp: int | None = 9300,
    threshold_mode: str = "fixed",
) -> str:
    result = RecommendationResultDTO(
        result_id=result_id,
        result_name="Runner fixture",
        config={"profile_id": "balanced", "profile_version": "1.0"},
        recommendations=[
            RecommendationDTO(
                stock_code="2330",
                stock_name="TSMC",
                close_price=100.0,
                price_change=1.0,
                total_score=88.0,
                indicator_score=30.0,
                pattern_score=28.0,
                volume_score=30.0,
                recommendation_reasons="rank_top",
                industry="半導體",
                regime_match=True,
                score_percentile_bp=score_percentile_bp,
                threshold_mode=threshold_mode,
            )
        ],
        regime="Trend",
        created_at="2026-07-01T09:00:00",
    )
    return RecommendationRepository(config).save_result(result)


def test_runner_uses_explicit_read_only_recommendation_queries_for_coverage_and_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app_module import evidence_pipeline_runner as runner_module

    config = _config(tmp_path)
    queries = object()
    runner = EvidencePipelineRunner(config, recommendation_queries=queries)
    request = EvidencePipelineRunRequest(decision_date="2026-07-01", result_id="exact-result")
    observed: dict[str, object] = {}

    class Coverage:
        def __init__(self, config_arg, *, db_path, recommendation_queries):
            observed["coverage_queries"] = recommendation_queries

        def inspect(self, *, decision_date, result_id):
            observed["coverage_result_id"] = result_id
            return SimpleNamespace(to_dict=lambda: {"scheduler_readiness": "not_ready"})

    class Importer:
        def __init__(self, query_arg):
            observed["capture_queries"] = query_arg

    class SnapshotRepository:
        def __init__(self, *args, **kwargs):
            pass

        def latest_before_or_on(self, decision_date):
            return None

    monkeypatch.setattr(runner_module, "EvidenceSourceCoverageService", Coverage)
    monkeypatch.setattr(runner_module, "RecommendationEvidenceImporter", Importer)
    monkeypatch.setattr(runner_module, "DecisionDeskSnapshotRepository", SnapshotRepository)
    monkeypatch.setattr(runner, "_transient_snapshot_for_request", lambda _request: None)

    runner._source_coverage(request)
    runner._build_importers(request, dry_run=True)

    assert observed["coverage_queries"] is queries
    assert observed["capture_queries"] is queries
    assert observed["coverage_result_id"] == "exact-result"


def test_dry_run_capture_prefers_same_date_transient_snapshot_over_older_durable_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app_module import evidence_pipeline_runner as runner_module

    config = _config(tmp_path)
    runner = EvidencePipelineRunner(config)
    request = EvidencePipelineRunRequest(decision_date="2026-10-27")
    durable = SimpleNamespace(
        snapshot_id="durable-2026-10-23",
        snapshot_hash="durable-hash",
        metadata_json={},
    )
    transient = SimpleNamespace(
        decision_date="2026-10-27",
        snapshot_id="transient-2026-10-27",
        snapshot_hash="transient-hash",
        metadata_json={},
    )

    class SnapshotRepository:
        def __init__(self, *args, **kwargs):
            pass

        def latest_before_or_on(self, decision_date):
            assert decision_date == "2026-10-27"
            return durable

    monkeypatch.setattr(runner_module, "DecisionDeskSnapshotRepository", SnapshotRepository)
    monkeypatch.setattr(runner, "_transient_snapshot_for_request", lambda _request: transient)

    importers = runner._build_importers(request, dry_run=True)

    provider = importers["watchlist-trigger"].snapshot_provider
    assert provider.stored_snapshot is transient
    assert provider.snapshot_id == "transient-2026-10-27"
    assert provider.metadata["decision_desk_snapshot_source"] == "dry_run_transient_snapshot"


def test_non_dry_run_capture_keeps_using_durable_snapshot_when_transient_is_present(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app_module import evidence_pipeline_runner as runner_module

    config = _config(tmp_path)
    runner = EvidencePipelineRunner(config)
    request = EvidencePipelineRunRequest(decision_date="2026-10-27")
    durable = SimpleNamespace(
        snapshot_id="durable-2026-10-23",
        snapshot_hash="durable-hash",
        metadata_json={},
    )

    class SnapshotRepository:
        def __init__(self, *args, **kwargs):
            pass

        def latest_before_or_on(self, decision_date):
            assert decision_date == "2026-10-27"
            return durable

    monkeypatch.setattr(runner_module, "DecisionDeskSnapshotRepository", SnapshotRepository)
    monkeypatch.setattr(
        runner,
        "_transient_snapshot_for_request",
        lambda _request: SimpleNamespace(snapshot_id="transient", snapshot_hash="transient-hash", metadata_json={}),
    )

    importers = runner._build_importers(request, dry_run=False)

    provider = importers["watchlist-trigger"].snapshot_provider
    assert provider.stored_snapshot is durable
    assert provider.metadata["decision_desk_snapshot_source"] == "durable_snapshot"


def test_runner_defaults_to_dry_run_and_does_not_write_events_or_outcomes(tmp_path: Path) -> None:
    config = _config(tmp_path)
    _seed_market_db(config)
    result_id = _seed_recommendation(config)

    summary = EvidencePipelineRunner(config).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("recommendation",),
            result_id=result_id,
            windows=(5,),
            min_sample_size=1,
        )
    )

    repository = EvidenceEventRepository(config)
    assert summary.dry_run is True
    assert summary.confirm is False
    assert summary.events_seen >= 1
    assert summary.events_inserted == 0
    assert summary.outcomes_created == 0
    assert repository.list_events() == []
    assert repository.list_outcomes() == []
    assert [step.step_name for step in summary.steps] == [
        "source_coverage_check",
        "capture_decision_desk_snapshot",
        "capture_evidence_events",
        "calculate_forward_outcomes",
        "summarize_forward_performance",
        "write_diagnostics_report",
    ]


def test_outcome_step_uses_frozen_invocation_clock_and_taipei_data_cutoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _config(tmp_path)
    invocation_at = datetime(2026, 10, 4, 16, 10, tzinfo=timezone.utc)
    captured: dict[str, object] = {}

    class _Repository:
        def __init__(self, _config, *, db_path, read_only):
            captured["db_path"] = db_path
            captured["read_only"] = read_only

    class _ForwardService:
        def __init__(self, _config, _repository, *, maturity_calendar):
            captured["calendar"] = maturity_calendar

        def calculate(self, **kwargs):
            captured["calculate_kwargs"] = kwargs
            return SimpleNamespace(
                warnings_count=0,
                events_scanned=0,
                outcomes_created=0,
                outcomes_updated=0,
                pending_insufficient_future_data=0,
            )

    monkeypatch.setattr(
        "app_module.evidence_pipeline_runner.EvidenceEventRepository",
        _Repository,
    )
    monkeypatch.setattr(
        "app_module.evidence_pipeline_runner.ForwardPerformanceService",
        _ForwardService,
    )
    runner = EvidencePipelineRunner(config, clock=lambda: invocation_at)
    runner._invocation_at = invocation_at

    _summary, step = runner._outcome_step(
        EvidencePipelineRunRequest(
            decision_date="2026-10-04",
            skip_snapshot=True,
            skip_capture=True,
            skip_outcomes=False,
            skip_summary=True,
        ),
        dry_run=True,
    )

    calendar = captured["calendar"]
    assert calendar.observed_at == invocation_at
    assert captured["read_only"] is True
    assert captured["calculate_kwargs"]["data_as_of_date"] == "2026-10-05"
    assert captured["calculate_kwargs"]["invocation_at"] == invocation_at
    assert step.status == "ready"


def test_replay_outcome_keeps_explicit_replay_cutoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _config(tmp_path)
    invocation_at = datetime(2026, 10, 4, 16, 10, tzinfo=timezone.utc)
    runner = EvidencePipelineRunner(config, clock=lambda: invocation_at)
    runner._invocation_at = invocation_at
    captured: dict[str, object] = {}

    class _Repository:
        def __init__(self, _config, *, db_path, read_only):
            captured["read_only"] = read_only

    class _ForwardService:
        def __init__(self, _config, _repository, *, maturity_calendar):
            captured["calendar"] = maturity_calendar

        def calculate(self, **kwargs):
            captured["calculate_kwargs"] = kwargs
            return SimpleNamespace(
                warnings_count=0,
                events_scanned=0,
                outcomes_created=0,
                outcomes_updated=0,
                pending_insufficient_future_data=0,
            )

    monkeypatch.setattr(
        "app_module.evidence_pipeline_runner.EvidenceEventRepository",
        _Repository,
    )
    monkeypatch.setattr(
        "app_module.evidence_pipeline_runner.ForwardPerformanceService",
        _ForwardService,
    )
    _summary, _step = runner._outcome_step(
        EvidencePipelineRunRequest(
            decision_date="2026-07-02",
            replay_context={"replay_data_as_of_date": "2026-07-02"},
            skip_snapshot=True,
            skip_capture=True,
            skip_summary=True,
        ),
        dry_run=True,
    )

    assert captured["calculate_kwargs"]["data_as_of_date"] == "2026-07-02"
    assert captured["calculate_kwargs"]["invocation_at"] == invocation_at
    assert captured["calendar"].observed_at == invocation_at


def test_runner_dry_run_preserves_entire_source_database_bytes_and_schema_version(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    DecisionDeskSnapshotRepository(config)

    with sqlite3.connect(config.db_file) as connection:
        schema_before = connection.execute(
            "SELECT component, version, applied_at FROM schema_version "
            "ORDER BY component"
        ).fetchall()
    database_before = config.db_file.read_bytes()

    summary = EvidencePipelineRunner(config, db_path=config.db_file).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("watchlist-trigger",),
            windows=(5,),
            db_path=str(config.db_file),
            skip_snapshot=True,
        )
    )

    with sqlite3.connect(config.db_file) as connection:
        schema_after = connection.execute(
            "SELECT component, version, applied_at FROM schema_version "
            "ORDER BY component"
        ).fetchall()
    assert summary.dry_run is True
    assert summary.events_inserted == 0
    assert summary.outcomes_created == 0
    assert config.db_file.read_bytes() == database_before
    assert schema_after == schema_before


def test_runner_summary_and_report_include_warning_breakdown(tmp_path: Path) -> None:
    config = _config(tmp_path)
    result_id = _seed_recommendation(
        config,
        result_id="runner-warning-rec",
        score_percentile_bp=None,
        threshold_mode="cross_sectional",
    )
    report_path = tmp_path / "evidence_report.md"

    summary = EvidencePipelineRunner(config).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("recommendation",),
            result_id=result_id,
            skip_snapshot=True,
            skip_outcomes=True,
            skip_summary=True,
            report_output=str(report_path),
        )
    )

    assert summary.to_dict().get("warning_counts", {}).get("score_percentile_missing") == 1
    report = report_path.read_text(encoding="utf-8")
    assert "## Warning Breakdown" in report
    assert "- score_percentile_missing: 1" in report


def test_pipeline_report_separates_warning_occurrences_from_unique_warning_tokens(tmp_path: Path) -> None:
    report_path = tmp_path / "warning_summary.md"
    summary = EvidencePipelineRunSummary(
        run_id="warning-summary",
        decision_date="2026-07-01",
        start_date=None,
        end_date=None,
        dry_run=True,
        confirm=False,
        db_path=None,
        started_at="2026-07-01T05:15:00",
        finished_at="2026-07-01T05:15:01",
        overall_status="degraded",
        scheduler_readiness_before="ready_for_design",
        scheduler_readiness_after="ready_for_manual_confirm",
        source_coverage={},
        steps=(EvidencePipelineStepSummary(step_name="capture_evidence_events", status="degraded", dry_run=True),),
        warnings_count=12,
        warning_counts={"risk_prompt_source_quality:portfolio_alerts:estimated": 10, "score_percentile_missing": 2},
        advisories_count=3,
        advisory_counts={"portfolio_alerts_chip_estimated:2330": 1, "portfolio_alerts_chip_estimated:2382": 1},
        forward_summary=(
            {
                "group_by": "event_type",
                "group_key": "recommendation_candidate",
                "window_days": 20,
                "sample_size": 30,
                "pending_count": 13,
                "missing_count": 0,
                "quality_counts": {"DEGRADED": 11, "OBSERVED": 43},
                "warning_counts": {"source_not_ingested": 22},
                "summary_status": "DEGRADED",
                "next_expected_maturity_date": None,
            },
        ),
        quality_coverage_rows=(
            {
                "symbol": "2330",
                "observed_event_count": 92,
                "estimated_event_count": 132,
                "unavailable_event_count": 0,
            },
        ),
    )

    write_pipeline_report(summary, report_path)

    payload = summary.to_dict()
    report = report_path.read_text(encoding="utf-8")
    assert payload["warning_unique_count"] == 2
    assert payload["warning_top_counts"][0] == {
        "warning": "risk_prompt_source_quality:portfolio_alerts:estimated",
        "count": 10,
    }
    assert "## Warning Summary" in report
    assert "- warning_occurrence_count: 12" in report
    assert "- unique_warning_token_count: 2" in report
    assert "- risk_prompt_source_quality:portfolio_alerts:estimated: 10" in report
    assert "## Advisories" in report
    assert "- advisory_occurrence_count: 3" in report
    assert "- portfolio_alerts_chip_estimated:2330: 1" in report
    assert "## Source Quality Coverage" in report
    assert "- 2330: observed=92, estimated=132, unavailable=0" in report
    assert "## Forward Performance Detail" in report
    detail_start = report.index("```json\n", report.index("## Forward Performance Detail")) + len("```json\n")
    detail_end = report.index("\n```", detail_start)
    detail = json.loads(report[detail_start:detail_end])
    assert detail["total_group_count"] == 1
    assert detail["truncated"] is False
    assert detail["groups"][0]["summary_status"] == "DEGRADED"
    assert detail["groups"][0]["warning_counts"] == {"source_not_ingested": 22}


def test_forward_summary_markdown_json_escapes_fence_text_and_bounds_group_count() -> None:
    forward_summary = [
        {
            "group_by": "profile_id",
            "group_key": (
                "profile ```\n## spoofed section"
                if index == 1
                else f"profile-{index:02d}"
            ),
            "window_days": index,
            "summary_status": (
                "READY" if index == 0 else "DEGRADED" if index == 1 else "MISSING_BENCHMARK"
            ),
        }
        for index in range(60)
    ]

    serialized = _forward_summary_markdown_json(forward_summary)
    assert "```\n## spoofed section" not in serialized
    detail = json.loads(serialized.replace(r"\u0060", "`"))
    assert detail["total_group_count"] == 60
    assert detail["shown_group_count"] == 50
    assert detail["truncated"] is True
    assert all(group["summary_status"] != "READY" for group in detail["groups"])
    assert detail["groups"][0]["summary_status"] == "DEGRADED"
    assert any(group["group_key"] == "profile ```\n## spoofed section" for group in detail["groups"])


def test_runner_returns_ready_with_advisories_without_missing_or_blocking_data(tmp_path: Path) -> None:
    runner = EvidencePipelineRunner(_config(tmp_path))

    status = runner._overall_status(
        [
            EvidencePipelineStepSummary(
                step_name="capture_decision_desk_snapshot",
                status=STEP_READY_WITH_ADVISORIES,
                dry_run=True,
                advisories_count=1,
                advisory_counts={"portfolio_alerts_chip_estimated:2330": 1},
            )
        ],
        [],
    )

    assert status == STEP_READY_WITH_ADVISORIES


def test_warning_split_normalizes_stored_estimated_advisory_but_preserves_missing_as_warning() -> None:
    warnings, advisories = _split_warning_and_advisory_counts(
        (
            "portfolio_alerts:portfolio_alerts_chip_estimated:2330",
            "market_breadth:market_breadth_source_declared_non_comparable_exclusions:1",
            "risk_prompts:risk_prompt_source_quality:portfolio_alerts:missing",
        )
    )

    assert advisories == {
        "market_breadth_source_declared_non_comparable_exclusions:1": 1,
        "portfolio_alerts_chip_estimated:2330": 1,
    }
    assert warnings == {"risk_prompts:risk_prompt_source_quality:portfolio_alerts:missing": 1}


def test_watchlist_risk_alert_is_preserved_without_blocking_a_valid_snapshot() -> None:
    alert = "watchlist_trigger_risk_alert:1721"
    assert _transient_capture_ready({"quality": "estimated", "warnings": [alert]})
    warnings, advisories = _split_warning_and_advisory_counts([f"watchlist_triggers:{alert}"])
    assert warnings == {}
    assert advisories == {alert: 1}
    assert not _transient_capture_ready({"quality": "estimated", "warnings": [alert, "watchlist_trigger_data_insufficient:1721"]})
    assert not _transient_capture_ready({"quality": "degraded", "warnings": [alert]})
    assert not _transient_capture_ready({"quality": "estimated", "warnings": ["watchlist_trigger_risk_alert:"]})


def test_watchlist_risk_alert_reconciles_same_day_transient_coverage(tmp_path: Path) -> None:
    runner = EvidencePipelineRunner(_config(tmp_path))
    runner._transient_decision_desk_snapshot = SimpleNamespace(
        decision_date="2026-11-19",
        watchlist_trigger_json={"quality": "estimated", "as_of_date": "2026-11-19", "warnings": ["watchlist_trigger_risk_alert:1721"]},
        portfolio_alert_json={"quality": "observed", "as_of_date": "2026-11-19", "warnings": [], "attributions": []},
        risk_prompt_json={"quality": "observed", "as_of_date": "2026-11-19", "warnings": []},
        metadata_json={},
    )
    request = EvidencePipelineRunRequest(decision_date="2026-11-19", sources=("watchlist-trigger",))
    result = runner._reconciled_source_coverage({"blocking_gaps": ["watchlist_trigger_snapshot_quality_not_ready"], "recommendation_persisted_available": True}, request)
    assert result["watchlist_trigger_capture_ready"] is True
    assert "watchlist_trigger_snapshot_quality_not_ready" not in result["blocking_gaps"]
    assert "watchlist_trigger_not_ready" not in runner._blocking_gaps_for_request(result, request)


def test_forward_summary_reports_source_warning_counts_without_unclassified_remainder() -> None:
    summary = SimpleNamespace(
        warnings_count=2,
        warning_counts={
            "corporate_action_source_not_ingested": 1,
            "trading_restriction_source_not_ingested": 1,
        },
    )

    assert _forward_outcome_warning_counts(summary) == {
        "corporate_action_source_not_ingested": 1,
        "trading_restriction_source_not_ingested": 1,
    }


def test_advisory_count_uses_deduplicated_advisory_counts() -> None:
    assert _advisory_count({"portfolio_alerts_chip_estimated:2330": 1, "portfolio_alerts_chip_estimated:2382": 1}) == 2


def test_industry_mapping_and_etf_scope_tokens_partition_warnings_and_advisories() -> None:
    from app_module.evidence_pipeline_runner import _split_warning_and_advisory_counts

    warnings, advisories = _split_warning_and_advisory_counts(
        (
            "sector_rotation:industry_mapping_market_scope_exclusions:1228",
            "sector_rotation:industry_mapping_aggregate_indices:4",
            "sector_rotation:industry_mapping_non_industry_categories:1",
            "sector_rotation:industry_mapping_unmapped_indices:1",
            "sector_rotation:industry_mapping_unmapped_categories:2",
            "sector_rotation:industry_mapping_historical_pit_unavailable",
            "industry_excess_not_applicable_etf",
            "missing_industry_benchmark",
        )
    )

    assert advisories == {
        "industry_excess_not_applicable_etf": 1,
        "industry_mapping_aggregate_indices:4": 1,
        "industry_mapping_market_scope_exclusions:1228": 1,
        "industry_mapping_non_industry_categories:1": 1,
    }
    assert warnings == {
        "missing_industry_benchmark": 1,
        "sector_rotation:industry_mapping_historical_pit_unavailable": 1,
        "sector_rotation:industry_mapping_unmapped_categories:2": 1,
        "sector_rotation:industry_mapping_unmapped_indices:1": 1,
    }


def test_runner_dry_run_without_db_path_uses_scratch_db_not_default_db(tmp_path: Path) -> None:
    config = _config(tmp_path)
    runner = EvidencePipelineRunner(config)

    summary = runner.run(EvidencePipelineRunRequest(decision_date="2026-07-01", sources=("recommendation",)))

    assert summary.dry_run is True
    assert runner.db_path == config.output_root / "evidence_pipeline" / "dry_run_scratch" / "evidence_pipeline_dry_run.db"
    assert runner.db_path != config.db_file


def test_runner_confirm_requires_explicit_db_path(tmp_path: Path) -> None:
    config = _config(tmp_path)

    with pytest.raises(ValueError, match="explicit --db-path"):
        EvidencePipelineRunner(config).run(
            EvidencePipelineRunRequest(decision_date="2026-07-01", confirm=True, dry_run=False)
        )


def test_runner_rejects_future_decision_date_before_any_pipeline_step(
    tmp_path: Path,
    monkeypatch,
) -> None:
    config = _config(tmp_path)
    monkeypatch.setattr(
        "app_module.evidence_pipeline_runner.taiwan_market_today",
        lambda: date(2026, 7, 7),
    )

    with pytest.raises(ValueError, match="future-dated"):
        EvidencePipelineRunner(config).run(
            EvidencePipelineRunRequest(decision_date="2026-07-08")
        )


def test_runner_confirm_writes_events_and_outcomes_to_explicit_working_db(tmp_path: Path) -> None:
    config = _config(tmp_path)
    _seed_market_db(config)
    result_id = _seed_recommendation(config)

    summary = EvidencePipelineRunner(config, db_path=config.db_file).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("recommendation",),
            result_id=result_id,
            windows=(5,),
            min_sample_size=1,
            confirm=True,
            dry_run=False,
            db_path=str(config.db_file),
        )
    )

    repository = EvidenceEventRepository(config)
    assert summary.dry_run is False
    assert summary.events_inserted == 1
    assert summary.outcomes_created == 1
    assert len(repository.list_events()) == 1
    assert len(repository.list_outcomes(window_days=5)) == 1
    assert summary.scheduler_readiness_after == "ready_for_manual_confirm"


def test_runner_repeated_confirm_is_idempotent_for_events(tmp_path: Path) -> None:
    config = _config(tmp_path)
    _seed_market_db(config)
    result_id = _seed_recommendation(config)
    runner = EvidencePipelineRunner(config, db_path=config.db_file)
    request = EvidencePipelineRunRequest(
        decision_date="2026-07-01",
        sources=("recommendation",),
        result_id=result_id,
        windows=(5,),
        min_sample_size=1,
        confirm=True,
        dry_run=False,
        db_path=str(config.db_file),
    )

    first = runner.run(request)
    second = runner.run(request)

    assert first.events_inserted == 1
    assert second.events_inserted == 0
    assert second.events_skipped_duplicate == 1
    assert len(EvidenceEventRepository(config).list_events()) == 1


def test_runner_production_like_db_confirm_requires_extra_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(tmp_path)
    runner = EvidencePipelineRunner(config, db_path=config.db_file)
    monkeypatch.setattr(runner, "_looks_like_production_db", lambda _path: True)

    with pytest.raises(ValueError, match="allow-production-db-confirm"):
        runner.run(
            EvidencePipelineRunRequest(
                decision_date="2026-07-01",
                sources=("recommendation",),
                confirm=True,
                dry_run=False,
                db_path=str(config.db_file),
            )
        )


def test_runner_outcome_step_can_report_pending_future_data(tmp_path: Path) -> None:
    config = _config(tmp_path)
    _seed_market_db(config, days=3)
    event = EvidenceEventService(EvidenceEventRepository(config)).record_event(
        event_date="2026-07-01",
        decision_date="2026-07-01",
        symbol="2330",
        event_type=EvidenceEventType.RECOMMENDATION_INCLUDED,
        event_family="recommendation",
        source_type="recommendation_result",
        source_id="runner-outcome-pending",
        reason_codes=("rank_top",),
        data_quality=EvidenceDataQuality.OBSERVED,
        warnings=(),
        as_of_date="2026-07-01",
        available_date="2026-07-01",
        source_version="test",
    )

    summary = EvidencePipelineRunner(config, db_path=config.db_file).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("recommendation",),
            windows=(5,),
            confirm=True,
            dry_run=False,
            db_path=str(config.db_file),
            replay_context={"replay_data_as_of_date": "2026-07-03"},
            skip_snapshot=True,
            skip_capture=True,
            skip_summary=True,
        )
    )

    assert event.event_id
    assert summary.outcomes_pending == 1


def test_runner_summary_step_reports_insufficient_sample(tmp_path: Path) -> None:
    config = _config(tmp_path)
    _seed_market_db(config)
    result_id = _seed_recommendation(config)

    summary = EvidencePipelineRunner(config, db_path=config.db_file).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("recommendation",),
            result_id=result_id,
            windows=(5,),
            window=5,
            min_sample_size=2,
            confirm=True,
            dry_run=False,
            db_path=str(config.db_file),
        )
    )

    assert summary.summary_groups == 1
    assert summary.groups_insufficient_sample == 1


def test_runner_missing_snapshot_reports_diagnostic_without_fabricated_events(tmp_path: Path) -> None:
    config = _config(tmp_path)

    summary = EvidencePipelineRunner(config).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("watchlist-trigger", "portfolio-alert", "risk-prompt"),
            windows=(5,),
            skip_snapshot=True,
        )
    )

    assert summary.events_seen == 0
    assert summary.events_inserted == 0
    assert "source_missing_snapshot" in summary.diagnostic_codes
    assert summary.scheduler_readiness_after in {"not_ready", "dry_run_only", "ready_for_design"}


def test_runner_dry_run_reuses_transient_snapshot_for_decision_desk_capture(tmp_path: Path) -> None:
    config = _config(tmp_path)
    _seed_market_db(config)

    summary = EvidencePipelineRunner(config, db_path=config.db_file).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("watchlist-trigger", "portfolio-alert", "risk-prompt"),
            db_path=str(config.db_file),
            windows=(5,),
        )
    )

    assert summary.dry_run is True
    assert summary.events_inserted == 0
    assert "decision_desk_snapshot_missing" not in summary.source_coverage["blocking_gaps"]
    assert summary.source_coverage["latest_decision_desk_snapshot_date"] == "2026-07-01"
    assert summary.source_coverage["source_coverage_basis"] == "dry_run_transient_decision_desk_snapshot"
    assert "source_missing_snapshot" not in summary.diagnostic_codes
    assert EvidenceEventRepository(config).list_events() == []


def test_runner_default_all_does_not_block_on_optional_exclusion_payloads(tmp_path: Path) -> None:
    config = _config(tmp_path)
    _seed_market_db(config)
    _seed_recommendation(config)

    summary = EvidencePipelineRunner(config, db_path=config.db_file).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("all",),
            db_path=str(config.db_file),
            windows=(5,),
        )
    )

    assert "why_not_payload_missing" in summary.source_coverage["warnings"]
    assert "liquidity_gate_payload_missing" in summary.source_coverage["warnings"]
    assert "source_missing_exclusion_payload" not in summary.diagnostic_codes
    assert "why_not_exclusion_payload_missing" not in summary.blocking_gaps
    assert "liquidity_gate_payload_missing" not in summary.blocking_gaps


def test_runner_explicit_exclusion_sources_still_block_without_payloads(tmp_path: Path) -> None:
    config = _config(tmp_path)
    _seed_recommendation(config)

    summary = EvidencePipelineRunner(config, db_path=config.db_file).run(
        EvidencePipelineRunRequest(
            decision_date="2026-07-01",
            sources=("why-not", "liquidity-gate"),
            db_path=str(config.db_file),
            windows=(5,),
        )
    )

    assert "why_not_exclusion_payload_missing" in summary.blocking_gaps
    assert "liquidity_gate_payload_missing" in summary.blocking_gaps
    assert "source_missing_exclusion_payload" in summary.diagnostic_codes


def test_runner_and_cli_do_not_import_forbidden_boundaries() -> None:
    for path in (
        Path("app_module/evidence_pipeline_runner.py"),
        Path("scripts/run_evidence_pipeline.py"),
    ):
        text = path.read_text(encoding="utf-8")
        assert "ui_qt" not in text
        assert "ScoringEngine" not in text
        assert "portfolio_module" not in text
        assert "portfolio_position" not in text
