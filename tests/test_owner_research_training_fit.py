from dataclasses import replace
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import pytest

from scripts.research.owner_research_training_fit import (
    fit_owner_t_plus_one_natural_research,
    fit_owner_t_plus_one_natural_research_from_database,
)
from app_module.owner_research_training_universe import (
    OwnerResearchTrainingCohort,
    read_owner_research_training_universe,
    read_owner_research_training_universes,
)
from ml_module.recommendation_cost_scenario import build_legacy_cost_scenario
from tests.test_current_observed_natural_research_fit import _fixture_batch
from tests.test_owner_research_training_universe import _Calendar, _database


def _prepare(tmp_path, monkeypatch):
    samples, references = _fixture_batch(monkeypatch, count=2, start=date(2026, 10, 6))
    samples = tuple(
        replace(sample, symbol=symbol, decision_date="2026-10-06",
                feature_as_of_date="2026-10-02", feature_available_date="2026-10-06")
        for sample, symbol in zip(samples, ("1000", "1002"), strict=True)
    )
    from ml_module import current_observed_natural_research_fit as core
    original = core.verify_current_observed_outcome_receipt
    row_by_path = {reference["outcome_path"]: sample for reference, sample in zip(references, samples, strict=True)}
    times = {sample.row_id: "2026-10-06T08:59:00+08:00" for sample in samples}

    def verify(path, **kwargs):
        payload = dict(original(path, **kwargs))
        sample = row_by_path[str(path)]
        outcome = dict(payload["outcomes"][0])
        outcome.update({
            "symbol": sample.symbol,
            "capture_decision_date": sample.decision_date,
            "feature_as_of_date": sample.feature_as_of_date,
            "feature_available_date": sample.feature_available_date,
            "feature_available_at": times[sample.row_id],
        })
        payload["outcomes"] = [outcome]
        return payload

    monkeypatch.setattr(core, "verify_current_observed_outcome_receipt", verify)
    database = tmp_path / "formal.sqlite"
    _database(database)
    cutoff = datetime(2026, 10, 6, 9, 0, tzinfo=ZoneInfo("Asia/Taipei"))
    universe = read_owner_research_training_universe(
        database, data_date=date(2026, 10, 2), calendar=_Calendar(),
        observed_at=cutoff, stock_codes=("1000", "1002"),
    )
    return samples, references, universe, times


def _fit(tmp_path, samples, references, universes):
    now = datetime.now(ZoneInfo("Asia/Taipei"))
    return fit_owner_t_plus_one_natural_research(
        learning_output_root=(tmp_path / "learning").resolve(), samples=samples,
        training_as_of=now.date(), evaluation_at=now, fixed_round_trip_cost_bp=50,
        cost_scenario=build_legacy_cost_scenario(50), outcome_receipts=references,
        source_identity={"fixture": "independently-verified"}, universes=universes,
        data_root=(tmp_path / "formal-data").resolve(),
    )


def test_owner_fit_excludes_degraded_before_training_and_binds_evidence(tmp_path, monkeypatch):
    samples, references, universe, _ = _prepare(tmp_path, monkeypatch)
    result = _fit(tmp_path, samples, references, (universe,))
    assert result["status"] == "pending"  # 合格樣本不足；不建立候選或模型。
    assert result["sample_count"] == 1
    assert result["formal_training_allowed"] is False
    assert result["historical_pit_eligible"] is False
    selection = result["support"]["research_sample_selection"]
    group = selection["universe_by_decision_date"][0]
    assert group["eligible_codes"] == ["1000"]
    assert group["degraded_codes"] == ["1002"]
    assert group["candidate_row_count"] == 2 and group["selected_row_count"] == 1
    assert group["monthly_snapshot_sha256"] == universe.monthly_snapshot.identity_sha256
    assert not (tmp_path / "learning").exists()


def test_owner_fit_from_database_builds_its_batch_and_excludes_degraded(tmp_path, monkeypatch):
    samples, references, _, _ = _prepare(tmp_path, monkeypatch)
    result = fit_owner_t_plus_one_natural_research_from_database(
        learning_output_root=(tmp_path / "learning").resolve(),
        monthly_quality_database=tmp_path / "formal.sqlite", calendar=_Calendar(),
        samples=samples, fixed_round_trip_cost_bp=50, cost_scenario=build_legacy_cost_scenario(50),
        outcome_receipts=references, source_identity={"fixture": "verified"},
        data_root=(tmp_path / "formal-data").resolve(),
    )
    assert result["status"] == "pending" and result["sample_count"] == 1
    group = result["support"]["research_sample_selection"]["universe_by_decision_date"][0]
    assert group["eligible_codes"] == ["1000"]
    assert group["degraded_codes"] == ["1002"]
    assert datetime.fromisoformat(group["batch_read_finished_at"]) <= datetime.fromisoformat(result["evaluation_at"])
    inconsistent = (samples[0], replace(samples[1], feature_as_of_date="2026-10-01"))
    with pytest.raises(ValueError, match="feature_source_date_mismatch"):
        fit_owner_t_plus_one_natural_research_from_database(
            learning_output_root=(tmp_path / "learning").resolve(),
            monthly_quality_database=tmp_path / "formal.sqlite", calendar=_Calendar(),
            samples=inconsistent, fixed_round_trip_cost_bp=50, cost_scenario=build_legacy_cost_scenario(50),
            outcome_receipts=references, source_identity={"fixture": "verified"},
            data_root=(tmp_path / "formal-data").resolve(),
        )
    assert not (tmp_path / "learning").exists()


def test_owner_fit_rejects_late_feature_observation_and_missing_scope(tmp_path, monkeypatch):
    samples, references, universe, times = _prepare(tmp_path, monkeypatch)
    times[samples[0].row_id] = "2026-10-06T09:01:00+08:00"
    with pytest.raises(ValueError, match="feature_observed_after_decision"):
        _fit(tmp_path, samples, references, (universe,))
    times[samples[0].row_id] = {"upside_label": 1}
    with pytest.raises(ValueError, match="feature_available_at_missing"):
        _fit(tmp_path, samples, references, (universe,))
    times[samples[0].row_id] = "2026-10-06T08:59:00+08:00"
    with pytest.raises(ValueError, match="population_mismatch"):
        _fit(tmp_path, samples[:1], references[:1], (universe,))
    early = datetime(2026, 10, 6, 8, 59, tzinfo=ZoneInfo("Asia/Taipei"))
    with pytest.raises(ValueError, match="decision_after_evaluation"):
        fit_owner_t_plus_one_natural_research(
            learning_output_root=(tmp_path / "learning").resolve(), samples=samples,
            training_as_of=early.date(), evaluation_at=early, fixed_round_trip_cost_bp=50,
            cost_scenario=build_legacy_cost_scenario(50), outcome_receipts=references,
            source_identity={"fixture": "verified"}, universes=(universe,),
            data_root=(tmp_path / "formal-data").resolve(),
        )
    before_read = datetime.fromisoformat(universe.batch_read_started_at) - timedelta(microseconds=1)
    with pytest.raises(ValueError, match="source_read_after_evaluation"):
        fit_owner_t_plus_one_natural_research(
            learning_output_root=(tmp_path / "learning").resolve(), samples=samples,
            training_as_of=before_read.astimezone(ZoneInfo("Asia/Taipei")).date(),
            evaluation_at=before_read, fixed_round_trip_cost_bp=50,
            cost_scenario=build_legacy_cost_scenario(50), outcome_receipts=references,
            source_identity={"fixture": "verified"}, universes=(universe,),
            data_root=(tmp_path / "formal-data").resolve(),
        )
    assert not (tmp_path / "learning").exists()


def test_owner_fit_scope_changes_when_formal_monthly_source_changes(tmp_path, monkeypatch):
    samples, references, universe, _ = _prepare(tmp_path, monkeypatch)
    first = _fit(tmp_path, samples, references, (universe,))
    database = tmp_path / "formal.sqlite"
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("UPDATE fundamental_monthly_revenues SET revenue='121' WHERE source_version='current-a'")
    changed = read_owner_research_training_universe(
        database, data_date=date(2026, 10, 2), calendar=_Calendar(),
        observed_at=datetime(2026, 10, 6, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")),
        stock_codes=("1000", "1002"),
    )
    second = _fit(tmp_path, samples, references, (changed,))
    assert first["run_scope"] != second["run_scope"]
    assert first["outcome_receipt_refs_sha256"] == second["outcome_receipt_refs_sha256"]
    with pytest.raises(ValueError, match="mixed_source_sessions"):
        _fit(tmp_path, samples, references, (universe, changed))


def test_verified_selector_cannot_see_future_outcomes_or_insert_rows(tmp_path, monkeypatch):
    samples, references, _, _ = _prepare(tmp_path, monkeypatch)
    from ml_module import current_observed_natural_research_fit as core
    now = datetime.now(ZoneInfo("Asia/Taipei"))

    def selector(candidates):
        assert len(candidates) == 2
        assert all(not hasattr(row, "stock_return_bp") and not hasattr(row, "upside_label")
                   and not hasattr(row, "label_end_date") for row in candidates)
        assert all(row.feature_available_at == "2026-10-06T08:59:00+08:00" for row in candidates)
        return (candidates[0].row_id,), {"schema_version": "selection-test.v1"}

    arguments = dict(
        learning_output_root=(tmp_path / "learning").resolve(), samples=samples,
        training_as_of=now.date(), evaluation_at=now, fixed_round_trip_cost_bp=50,
        cost_scenario=build_legacy_cost_scenario(50), outcome_receipts=references,
        source_identity={"fixture": "verified"}, data_root=(tmp_path / "formal-data").resolve(),
    )
    result = core.fit_current_observed_natural_research(**arguments, _verified_sample_selector=selector)
    assert result["sample_count"] == 1
    with pytest.raises(ValueError, match="unchanged ordered subset"):
        core.fit_current_observed_natural_research(
            **arguments, _verified_sample_selector=lambda candidates: ((candidates[0].row_id, "invented"), {"x": 1}),
        )
    assert not (tmp_path / "learning").exists()


def test_owner_gate_reaches_real_research_learner_and_persists_quality_evidence(monkeypatch):
    samples, references = _fixture_batch(monkeypatch, count=180, start=date(2025, 1, 2))

    class BusinessDays:
        @contextmanager
        def read_operation(self, *, allow_online_probe):
            yield self

        def is_official_trading_day(self, day):
            return day.weekday() < 5, "fixture"

    def previous_business_day(decision):
        day = decision - timedelta(days=1)
        while day.weekday() >= 5:
            day -= timedelta(days=1)
        return day

    samples = tuple(replace(
        sample, feature_as_of_date=previous_business_day(date.fromisoformat(sample.decision_date)).isoformat(),
        feature_available_date=sample.decision_date,
    ) for sample in samples)
    from ml_module import current_observed_natural_research_fit as core
    original = core.verify_current_observed_outcome_receipt
    row_by_path = {ref["outcome_path"]: row for ref, row in zip(references, samples, strict=True)}

    def verify(path, **kwargs):
        payload = dict(original(path, **kwargs))
        sample = row_by_path[str(path)]
        outcome = dict(payload["outcomes"][0])
        outcome["feature_as_of_date"] = sample.feature_as_of_date
        outcome["feature_available_date"] = sample.feature_available_date
        outcome["feature_available_at"] = sample.decision_date + "T08:59:00+08:00"
        payload["outcomes"] = [outcome]
        return payload

    monkeypatch.setattr(core, "verify_current_observed_outcome_receipt", verify)
    with TemporaryDirectory(prefix="ownerfit-") as directory:
        root = Path(directory)
        database = root / "monthly.sqlite"
        source = "mops.monthly_revenue_static_snapshot"
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute(
                "CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, "
                "available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)"
            )
            connection.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
                ("2330", "2024-11", "2024-12-10", "observed", "120", source, "early"),
                ("2330", "2025-03", "2025-04-10", "degraded", "130", source, "degraded"),
                ("2330", "2025-04", "2025-05-10", "observed", "140", source, "later"),
            ])
        original_database = database.read_bytes()
        now = datetime.now(ZoneInfo("Asia/Taipei"))
        universes = read_owner_research_training_universes(
            database, cohorts=tuple(OwnerResearchTrainingCohort(
                date.fromisoformat(sample.feature_as_of_date), (sample.symbol,),
            ) for sample in samples), calendar=BusinessDays(), observed_at=now,
        )
        assert any(universe.degraded_codes == ("2330",) for universe in universes)
        result = fit_owner_t_plus_one_natural_research_from_database(
            learning_output_root=(root / "learning").resolve(), samples=samples,
            monthly_quality_database=database, calendar=BusinessDays(), fixed_round_trip_cost_bp=50,
            cost_scenario=build_legacy_cost_scenario(50), outcome_receipts=references,
            source_identity={"fixture": "verified-receipts"},
            data_root=(root / "formal-data").resolve(),
        )
        assert result["status"] == "fitted_research_only", result
        assert result["formal_training_allowed"] is False
        assert result["historical_pit_eligible"] is False
        assert result["support"]["sample_count"] == sum(len(universe.eligible_codes) for universe in universes)
        lineage = json.loads(Path(result["training_lineage"]["manifest_path"]).read_text(encoding="utf-8"))
        selection = lineage["dataset_quality"]["source_contract"]["research_sample_selection"]
        assert selection["historical_pit_eligible"] is False
        assert any(group["degraded_codes"] == ["2330"] and group["selected_row_count"] == 0
                   for group in selection["universe_by_decision_date"])
        assert all(group["batch_read_finished_at"] == selection["universe_by_decision_date"][0]["batch_read_finished_at"]
                   for group in selection["universe_by_decision_date"])
        assert not (root / "learning" / "current_observed_natural_research" /
                    "recommendation_learning" / "recommendation-calibration-active-pointer.json").exists()
        assert database.read_bytes() == original_database
