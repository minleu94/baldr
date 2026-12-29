from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime

from app_module.decision_desk_dtos import (
    DecisionDeskActionSummary,
    DecisionDeskQuality,
    DecisionDeskRiskPrompt,
    DecisionDeskRiskPromptSummary,
    IndustryRepresentativeStock,
    IndustryStrengthRow,
    IndustryStrengthSummary,
    MarketBreadthSummary,
    MarketRegimeSummary,
    PortfolioAlertAttribution,
    PortfolioAlertSummary,
    RelativeStrengthLiquiditySummary,
    SectorRotationSummary,
    WatchlistTriggerSummary,
)
from app_module.decision_desk_snapshot_repository import DecisionDeskSnapshotRepository
from app_module.decision_desk_snapshot_storage_dtos import (
    _portfolio_alert,
    build_stored_decision_desk_snapshot,
)
from data_module.config import TWStockConfig


def _config(tmp_path):
    config = TWStockConfig(data_root=tmp_path / "data", output_root=tmp_path / "output")
    config.db_file = tmp_path / "evidence.db"
    config.db_file.parent.mkdir(parents=True, exist_ok=True)
    return config


def _snapshot(as_of: date = date(2026, 6, 30), *, warning: str = "fixture") -> object:
    from app_module.decision_desk_dtos import DecisionDeskSnapshot

    return DecisionDeskSnapshot(
        as_of_date=as_of,
        generated_at=datetime(2026, 6, 30, 15, 0, 0),
        schema_version=1,
        overall_quality=DecisionDeskQuality.DEGRADED,
        market_regime=MarketRegimeSummary(as_of, DecisionDeskQuality.MISSING, ("regime_missing",)),
        market_breadth=MarketBreadthSummary(as_of, DecisionDeskQuality.MISSING, ("breadth_missing",)),
        sector_rotation=SectorRotationSummary(as_of, DecisionDeskQuality.MISSING, ("rotation_missing",)),
        relative_strength_liquidity=RelativeStrengthLiquiditySummary(
            as_of,
            DecisionDeskQuality.OBSERVED,
            (),
            top_strength_codes=("2330",),
            weak_strength_codes=("2317",),
            low_liquidity_codes=("1234",),
        ),
        watchlist_triggers=WatchlistTriggerSummary(
            as_of,
            DecisionDeskQuality.OBSERVED,
            ("watchlist_trigger_risk_alert:2317",),
            trigger_count=2,
            triggered_codes=("2330", "2317"),
            top_signal="new=2330;down=2317",
        ),
        portfolio_alerts=PortfolioAlertSummary(
            as_of,
            DecisionDeskQuality.DEGRADED,
            ("portfolio_degraded",),
            alert_count=1,
            alert_codes=("2317",),
            alert_level="warning",
            attributions=(
                PortfolioAlertAttribution(
                    stock_code="2317",
                    source_label="fixture",
                    condition_status="warning",
                    chip_risk_level="neutral",
                    severity=2,
                    reasons=("condition_warning",),
                    data_quality_flags=("fixture_flag",),
                ),
            ),
        ),
        risk_prompts=DecisionDeskRiskPromptSummary(
            as_of,
            DecisionDeskQuality.OBSERVED,
            (),
            prompts=(
                DecisionDeskRiskPrompt(
                    category="liquidity",
                    severity="warning",
                    source="fixture",
                    code="1234",
                    title="Liquidity evidence",
                    reason="Persisted snapshot payload",
                    action_hint="Review source data",
                ),
            ),
        ),
        warnings=(warning,),
    )


def test_repository_saves_lists_and_reads_snapshot(tmp_path):
    repository = DecisionDeskSnapshotRepository(_config(tmp_path))
    stored = repository.save_snapshot(build_stored_decision_desk_snapshot(_snapshot()))

    assert repository.get_snapshot(stored.snapshot_id) == stored
    assert repository.find_by_decision_date(date(2026, 6, 30))[0].snapshot_id == stored.snapshot_id
    assert repository.latest_before_or_on(date(2026, 7, 1)).snapshot_id == stored.snapshot_id
    assert repository.list_snapshots()[0].snapshot_hash == stored.snapshot_hash
    restored = stored.to_decision_desk_snapshot()
    assert restored.watchlist_triggers.triggered_codes == ("2330", "2317")
    assert restored.risk_prompts.prompts[0].category == "liquidity"


def test_same_snapshot_is_idempotent_and_hash_is_deterministic(tmp_path):
    repository = DecisionDeskSnapshotRepository(_config(tmp_path))
    first = build_stored_decision_desk_snapshot(_snapshot())
    second = build_stored_decision_desk_snapshot(_snapshot())

    assert first.snapshot_hash == second.snapshot_hash
    saved_first = repository.save_snapshot(first)
    saved_second = repository.save_snapshot(second)

    assert saved_first.snapshot_id == saved_second.snapshot_id
    assert len(repository.list_snapshots()) == 1


def test_population_status_roundtrips_without_changing_legacy_snapshot_hash():
    legacy_alert_payload = {
        "as_of_date": "2026-06-30",
        "quality": "observed",
        "warnings": [],
        "alert_count": 0,
        "alert_codes": [],
        "alert_level": "low",
        "attributions": [],
    }
    restored_alert = _portfolio_alert(legacy_alert_payload)
    assert restored_alert.population_status == "unknown"
    assert restored_alert.to_dict() == legacy_alert_payload

    legacy_snapshot = replace(_snapshot(), portfolio_alerts=restored_alert)
    stored = build_stored_decision_desk_snapshot(legacy_snapshot)
    assert "population_status" not in stored.portfolio_alert_json
    restored_snapshot = stored.to_decision_desk_snapshot()
    rebuilt = build_stored_decision_desk_snapshot(
        restored_snapshot,
        decision_date=stored.decision_date,
        source_version=stored.source_version,
        builder_version=stored.builder_version,
        metadata=stored.metadata_json,
    )
    assert rebuilt.snapshot_hash == stored.snapshot_hash

    empty = PortfolioAlertSummary(
        date(2026, 6, 30),
        DecisionDeskQuality.OBSERVED,
        (),
        alert_count=0,
        alert_level="low",
        population_status="no_positions",
    )
    assert _portfolio_alert(empty.to_dict()).population_status == "no_positions"


def test_different_hash_keeps_new_version_and_supersedes_prior_active(tmp_path):
    repository = DecisionDeskSnapshotRepository(_config(tmp_path))
    first = repository.save_snapshot(build_stored_decision_desk_snapshot(_snapshot(warning="first")))
    second = repository.save_snapshot(build_stored_decision_desk_snapshot(_snapshot(warning="second")))

    rows = repository.find_by_decision_date("2026-06-30")
    assert len(rows) == 2
    assert {row.snapshot_status for row in rows} == {"superseded", "active"}
    assert repository.get_snapshot(first.snapshot_id).snapshot_status == "superseded"
    assert repository.get_snapshot(second.snapshot_id).snapshot_status == "active"


def test_missing_sections_are_persisted_as_degraded_payload_not_neutral(tmp_path):
    snapshot = _snapshot()
    stored = build_stored_decision_desk_snapshot(snapshot)
    assert stored.market_regime_json["quality"] == "missing"
    assert "regime_missing" in stored.market_regime_json["warnings"]

    repository = DecisionDeskSnapshotRepository(_config(tmp_path))
    saved = repository.save_snapshot(stored)

    restored = saved.to_decision_desk_snapshot()
    assert restored.market_regime.quality == DecisionDeskQuality.MISSING
    assert "regime_missing" in restored.market_regime.warnings


def test_read_only_repository_never_creates_missing_db_or_schema(tmp_path):
    config = _config(tmp_path)
    missing_db = tmp_path / "missing" / "evidence.db"
    repository = DecisionDeskSnapshotRepository(config, db_path=missing_db, read_only=True)

    assert repository.list_snapshots() == []
    assert repository.latest_before_or_on(date(2026, 7, 1)) is None
    assert not missing_db.exists()


def test_loop_snapshot_restores_shared_answer_first_payload(tmp_path):
    repository = DecisionDeskSnapshotRepository(_config(tmp_path))
    snapshot = replace(
        _snapshot(),
        action_summary=DecisionDeskActionSummary(
            action_level="watch",
            headline="市場條件尚未確認，維持觀察。",
            research_mode_note="研究用，不是交易指令。",
            reasons=("資料來源已保存",),
        ),
    )
    stored = repository.save_loop_snapshot(snapshot)

    restored = repository.load_loop_snapshot(stored.snapshot_id)

    assert restored is not None
    assert restored.action_summary == snapshot.action_summary


def test_industry_strength_payload_roundtrips_through_stored_snapshot():
    snapshot = _snapshot()
    row = IndustryStrengthRow(
        industry_name="半導體業",
        index_name="半導體類指數",
        industry_level="leaf",
        market_scope="twse",
        index_close="100",
        return_5d_bp=120,
        return_20d_bp=450,
        market_return_5d_bp=80,
        market_return_20d_bp=100,
        excess_5d_bp=40,
        excess_20d_bp=350,
        rank_5d=1,
        rank_20d=1,
        constituent_count=2,
        eligible_stock_count_5d=2,
        eligible_stock_count_20d=1,
        coverage_5d_bp=10000,
        coverage_20d_bp=5000,
        quality=DecisionDeskQuality.DEGRADED,
        warnings=("industry_stock_coverage_partial:20d:1/2",),
        representative_stocks=(
            IndustryRepresentativeStock(
                stock_code="2330",
                stock_name="台積電",
                industry_name="半導體業",
                return_5d_bp=200,
                return_20d_bp=600,
                excess_5d_bp=120,
                excess_20d_bp=500,
                quality=DecisionDeskQuality.OBSERVED,
            ),
        ),
    )
    strength = IndustryStrengthSummary(
        as_of_date=date(2026, 6, 30),
        quality=DecisionDeskQuality.DEGRADED,
        warnings=("industry_mapping_current_research_only",),
        mapping_observed_date=date(2026, 6, 29),
        mapping_available_at="2026-06-29T08:00:00+08:00",
        mapping_effective_from=date(2026, 6, 29),
        rows=(row,),
        unmapped_industry_categories=("存託憑證",),
        coverage={"coverage_denominator": "current_unambiguous_company_registry"},
    )
    snapshot = replace(
        snapshot,
        sector_rotation=SectorRotationSummary(
            as_of_date=date(2026, 6, 30),
            quality=DecisionDeskQuality.DEGRADED,
            warnings=("industry_mapping_current_research_only",),
            leading_sector="半導體業",
            trailing_sector=None,
            rotation_intensity_bp=None,
            industry_strength=strength,
        ),
    )

    stored = build_stored_decision_desk_snapshot(snapshot)
    restored = stored.to_decision_desk_snapshot()

    assert stored.sector_rotation_json["industry_strength"]["mapping_version"] == "tw-industry-explicit-map.v1"
    restored_strength = restored.sector_rotation.industry_strength
    assert restored_strength is not None
    assert restored_strength.rows[0].representative_stocks[0].stock_code == "2330"
    assert restored_strength.rows[0].coverage_20d_bp == 5000
    assert restored_strength.unmapped_industry_categories == ("存託憑證",)

def test_scheduled_snapshot_never_supersedes_an_existing_active_date(tmp_path):
    repository = DecisionDeskSnapshotRepository(_config(tmp_path))
    first = repository.save_snapshot(build_stored_decision_desk_snapshot(_snapshot(warning="manual")))
    candidate = build_stored_decision_desk_snapshot(_snapshot(warning="scheduled"))
    result = repository.save_snapshot(candidate, preserve_existing_date=True)
    assert result == first
    assert repository.find_by_decision_date("2026-06-30") == [first]
