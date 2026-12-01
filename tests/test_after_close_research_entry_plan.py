"""盤後來源與次交易日僅規劃，不把可得日期或開盤等同成交。"""
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from data_module.after_close_research_entry_plan import build_after_close_research_entry_plan

TAIPEI = ZoneInfo("Asia/Taipei")


class Calendar:
    def __init__(self, statuses):
        self.statuses = statuses
        self.calls = []

    def read_operation(self, *, observation_clock, allow_online_probe):
        assert observation_clock.mode == "historical_as_of"
        assert allow_online_probe is False
        self.calls.append(observation_clock.as_of)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def get_recent_official_trading_days(self, day, count, *, include_reference):
        assert day == date(2026, 11, 13) and count == 1 and include_reference
        return [{"date_str": "2026-11-13", "is_trading_day": True}]

    def is_official_trading_day(self, day):
        return self.statuses.get(day), "fixture"

    def evidence_for(self, day):
        return {"target_date": day.isoformat(), "mode": "fixture"}


def run_plan(calendar, *, decision=None, available=None, source_day=date(2026, 11, 13)):
    decision = decision or datetime(2026, 11, 13, 21, 0, tzinfo=TAIPEI)
    available = available or datetime(2026, 11, 13, 20, 25, tzinfo=TAIPEI)
    return build_after_close_research_entry_plan(
        decision_at=decision, source_date=source_day, source_available_at=available,
        source_evidence_sha256="sha256:" + "a" * 64, calendar=calendar,
    )


def test_weekend_and_holiday_skipped_only_when_calendar_proves_each_day():
    calendar = Calendar({date(2026, 11, 14): False, date(2026, 11, 15): False,
                         date(2026, 11, 16): False, date(2026, 11, 17): True})
    result = run_plan(calendar)
    assert result["status"] == "planned" and result["planned_entry_date"] == "2026-11-17"
    assert result["planned_entry_open_at"] == "2026-11-17T09:00:00+08:00"
    assert len(result["checked_sessions"]) == 4
    assert result["execution_status"] == "unknown" and result["entry_price"] is None
    assert result["source_evidence_independently_verified"] is False
    assert result["historical_pit_eligible"] is False and result["order_created"] is False


def test_unknown_intervening_session_never_skipped():
    result = run_plan(Calendar({date(2026, 11, 14): False, date(2026, 11, 15): None,
                                date(2026, 11, 16): True}))
    assert result["status"] == "pending" and result["planned_entry_date"] is None
    assert result["reason"] == "next_official_session_unproven"


def test_cutoff_source_availability_and_staleness_fail_closed():
    calendar = Calendar({})
    before = run_plan(calendar, decision=datetime(2026, 11, 13, 20, 19, tzinfo=TAIPEI))
    assert before["reason"] == "before_taipei_2020_cutoff" and calendar.calls == []
    late = run_plan(calendar, available=datetime(2026, 11, 13, 21, 1, tzinfo=TAIPEI))
    assert late["reason"] == "source_not_available_at_decision" and calendar.calls == []
    early = run_plan(calendar, available=datetime(2026, 11, 13, 13, 29, tzinfo=TAIPEI))
    assert early["reason"] == "daily_source_availability_precedes_session_close" and calendar.calls == []
    stale = run_plan(calendar, source_day=date(2026, 11, 12))
    assert stale["reason"] == "source_not_latest_official_session"


def test_research_post_close_policy_requires_2100_and_plans_t1_open():
    from data_module.research_post_close_2100_t1 import SOURCE_POLICY

    calendar = Calendar({date(2026, 11, 14): True})
    result = build_after_close_research_entry_plan(
        decision_at=datetime(2026, 11, 13, 21, 0, tzinfo=TAIPEI),
        source_date=date(2026, 11, 13),
        source_available_at=datetime(2026, 11, 13, 20, 25, tzinfo=TAIPEI),
        source_evidence_sha256="sha256:" + "a" * 64,
        calendar=calendar,
        source_policy=SOURCE_POLICY,
    )
    assert result["status"] == "planned"
    assert result["source_policy"] == SOURCE_POLICY
    assert result["formal_pit"] is False
    assert result["promotion_eligible"] is False
    assert result["decision_cutoff_at"] == "2026-11-13T21:00:00+08:00"
    assert result["source_availability_cutoff_at"] == "2026-11-13T21:00:00+08:00"
    assert result["gross_return_no_cost"] is True
    assert result["entry_basis"] == "next_official_session_open"
    assert result["planned_entry_date"] == "2026-11-14"
    assert result["planned_entry_open_at"] == "2026-11-14T09:00:00+08:00"
    assert result["entry_price"] is None and result["order_created"] is False

    before_cutoff = build_after_close_research_entry_plan(
        decision_at=datetime(2026, 11, 13, 20, 59, tzinfo=TAIPEI),
        source_date=date(2026, 11, 13),
        source_available_at=datetime(2026, 11, 13, 20, 25, tzinfo=TAIPEI),
        source_evidence_sha256="sha256:" + "b" * 64,
        calendar=calendar,
        source_policy=SOURCE_POLICY,
    )
    assert before_cutoff["status"] == "pending"
    assert before_cutoff["reason"] == "research_post_close_2100_t1_cutoff_not_reached"
    assert before_cutoff["formal_pit"] is False
    assert before_cutoff["promotion_eligible"] is False

    late_source = build_after_close_research_entry_plan(
        decision_at=datetime(2026, 11, 13, 21, 0, tzinfo=TAIPEI),
        source_date=date(2026, 11, 13),
        source_available_at=datetime(2026, 11, 13, 21, 1, tzinfo=TAIPEI),
        source_evidence_sha256="sha256:" + "c" * 64,
        calendar=calendar,
        source_policy=SOURCE_POLICY,
    )
    assert late_source["status"] == "pending"
    assert late_source["reason"] == "source_not_available_at_decision"
    assert late_source["source_policy"] == SOURCE_POLICY


def test_rejects_naive_or_future_decision_and_invalid_digest():
    with pytest.raises(ValueError):
        run_plan(Calendar({}), decision=datetime(2026, 11, 13, 21, 0))
    with pytest.raises(ValueError):
        build_after_close_research_entry_plan(
            decision_at=datetime.now(timezone.utc), source_date=date.today(),
            source_available_at=datetime.now(timezone.utc), source_evidence_sha256="bad", calendar=Calendar({}),
        )


def test_plan_uses_offline_official_calendar_as_known_at_decision(tmp_path):
    import json
    from datetime import timedelta
    from data_module.official_trading_calendar import OfficialTradingCalendar
    from data_module.official_trading_calendar_cache import build_twse_calendar_cache, write_twse_calendar_cache

    observed = datetime(2026, 11, 13, 21, 0, tzinfo=TAIPEI)
    captured = observed - timedelta(days=1)
    raw = json.dumps([{"Date": "1150101", "Name": "New Year's Day", "Weekday": "Thursday",
                       "Description": "Market closed"}]).encode()
    cache = build_twse_calendar_cache(
        calendar_year=2026, raw_response=raw, requested_at=captured - timedelta(seconds=1),
        captured_at=captured, response_status=200,
        response_url="https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule?queryYear=115",
    )
    cache_dir = tmp_path / "calendar"
    cache_dir.mkdir()
    write_twse_calendar_cache(cache_dir / "twse_holiday_schedule_2026_fixture.json", cache, allowed_root=tmp_path)
    calendar = OfficialTradingCalendar(tmp_path / "absent.db", calendar_cache_path=cache_dir)
    result = run_plan(calendar, decision=observed)
    assert result["status"] == "planned" and result["planned_entry_date"] == "2026-11-16"
    assert result["checked_sessions"][-1]["evidence"]["mode"] == "hash_bound_official_calendar_cache"


def test_observed_taiex_plan_requires_exact_verified_source(monkeypatch, tmp_path):
    from types import SimpleNamespace
    import data_module.taiex_market_index_publication as source
    from data_module.after_close_research_entry_plan import plan_from_observed_taiex_capture

    calls = []

    def read(**kwargs):
        calls.append(kwargs)
        if kwargs["manifest_sha256"] != "a" * 64:
            raise ValueError("manifest SHA-256 不符")
        return SimpleNamespace(first_observed_at="2026-11-13T20:30:00+08:00", manifest_sha256="a" * 64)

    monkeypatch.setattr(source, "read_observed_taiex_capture", read)
    calendar = Calendar({date(2026, 11, 14): False, date(2026, 11, 15): False,
                         date(2026, 11, 16): True})
    args = dict(decision_at=datetime(2026, 11, 13, 21, 0, tzinfo=TAIPEI),
                source_date=date(2026, 11, 13), data_root=tmp_path,
                manifest_path=tmp_path / "manifest.json", calendar=calendar)
    result = plan_from_observed_taiex_capture(**args, expected_manifest_sha256="a" * 64)
    assert result["status"] == "planned" and result["planned_entry_date"] == "2026-11-16"
    assert result["source_evidence_independently_verified"] is True
    assert result["verified_scope"] == "one_taiex_observation_only"
    assert result["recommendation_source_consumption_proven"] is False
    assert calls[0]["decision_at"] == args["decision_at"]
    with pytest.raises(ValueError, match="SHA-256"):
        plan_from_observed_taiex_capture(**args, expected_manifest_sha256="b" * 64)


def test_after_close_consumer_calculates_t1_open_to_close_gross_returns(
    tmp_path, monkeypatch,
):
    import sqlite3
    from decimal import Decimal
    from types import SimpleNamespace
    import data_module.daily_price_source_bundle as bundle_module
    import data_module.taiex_market_index_publication as index_module
    import data_module.twse_daily_price_publication as twse_module
    import data_module.tpex_daily_price_publication as tpex_module
    from data_module.after_close_research_entry_plan import consume_after_close_entry_plan

    output = tmp_path / "output"
    data = tmp_path / "data"
    output.mkdir()
    data.mkdir()
    database = data / "market.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute('CREATE TABLE daily_prices ("日期" TEXT, "證券代號" TEXT, "開盤價" TEXT, "收盤價" TEXT)')
        connection.executemany('INSERT INTO daily_prices VALUES (?, ?, ?, ?)', [
            ("20261116", "1101", "50", "55"),
            ("20261116", "2330", "100", "95"),
        ])
    descriptors = {
        "twse.mi_index.daily_price": {"status": "captured"},
        "tpex.daily_close_quotes": {"status": "captured"},
        "twse.taiex.market_index": {"status": "captured"},
    }
    rows_by_source = {
        "twse.mi_index.daily_price": [{"source_date": "20261116", "stock_code": "2330"}],
        "tpex.daily_close_quotes": [{"source_date": "20261116", "stock_code": "1101"}],
    }
    bundle_result = {
        "status": "captured", "latest_common_source_date": "20261116",
        "bundle": {"quick_execution_passed": True, "completed_at": "2026-11-16T20:40:00+08:00",
                   "quick_run_id": "quick-t1"},
        "descriptors": descriptors, "publication_rows_by_source": rows_by_source,
        "reference": {"relative_path": "scheduled/bundle.json", "sha256": "sha256:" + "d" * 64},
    }
    monkeypatch.setattr(bundle_module, "load_daily_price_source_bundle", lambda **_: bundle_result)
    def bound_rows(*, fetched_rows, **_kwargs):
        return tuple({"status": "source_identity_bound", "source_row_sha256": "sha256:" + "e" * 64}
                     for _ in fetched_rows)
    monkeypatch.setattr(twse_module, "verify_fetched_daily_price_rows", bound_rows)
    monkeypatch.setattr(tpex_module, "verify_fetched_daily_price_rows", bound_rows)
    monkeypatch.setattr(index_module, "read_taiex_market_index_evidence", lambda **_: SimpleNamespace(
        status="attested", row=SimpleNamespace(
            opening=Decimal("100"), close=Decimal("102"),
            first_observed_at="2026-11-16T20:32:00+08:00",
        ),
    ))
    plan = {
        "schema_version": "after-close-research-entry-plan.v1", "status": "planned",
        "decision_at": "2026-11-13T21:00:00+08:00", "planned_entry_date": "2026-11-16",
        "planned_entry_open_at": "2026-11-16T09:00:00+08:00",
        "entry_basis": "next_official_session_open",
        "order_created": False, "symbols": ["1101", "2330"],
        "source_evidence_sha256": "sha256:" + "f" * 64,
        "source_policy": "research_post_close_2100_t1",
        "formal_pit": False, "promotion_eligible": False,
        "gross_return_no_cost": True,
    }
    outcome = consume_after_close_entry_plan(
        plan=plan, output_root=output, data_root=data, database_path=database,
        evaluation_at=datetime(2026, 11, 16, 21, 0, tzinfo=TAIPEI),
        source_policy="research_post_close_2100_t1",
    )
    assert outcome["status"] == "observed"
    assert [row["gross_return_bp"] for row in outcome["symbols"]] == [1000, -500]
    assert outcome["benchmark"]["gross_return_bp"] == 200
    assert outcome["return_basis"] == "same_session_open_to_close_gross"
    assert outcome["source_policy"] == "research_post_close_2100_t1"
    assert outcome["formal_pit"] is False and outcome["promotion_eligible"] is False
    assert outcome["gross_return_no_cost"] is True
    assert outcome["historical_pit_eligible"] is False
    assert outcome["formal_training_allowed"] is False
    assert outcome["order_created"] is False
    assert outcome["quick_bundle_reference"] == bundle_result["reference"]

    del bundle_result["reference"]
    pending = consume_after_close_entry_plan(
        plan=plan, output_root=output, data_root=data, database_path=database,
        evaluation_at=datetime(2026, 11, 16, 21, 0, tzinfo=TAIPEI),
        source_policy="research_post_close_2100_t1",
    )
    assert pending["status"] == "pending"
    assert pending["reason"] == "next_session_quick_bundle_identity_missing"
    assert pending["order_created"] is False


def test_latest_quick_planner_fails_closed_when_bundle_missing(monkeypatch, tmp_path):
    import data_module.daily_price_source_bundle as bundle_module
    from data_module.after_close_research_entry_plan import plan_from_latest_quick_bundle
    monkeypatch.setattr(bundle_module, "load_daily_price_source_bundle", lambda **_: {
        "status": "unknown", "reason_code": "bundle_missing",
    })
    result = plan_from_latest_quick_bundle(
        decision_at=datetime(2026, 11, 13, 20, 30, tzinfo=TAIPEI),
        source_date=date(2026, 11, 13), output_root=tmp_path / "output",
        data_root=tmp_path / "data", database_path=tmp_path / "db", calendar=Calendar({}),
    )
    assert result["status"] == "pending" and result["reason"] == "bundle_missing"
    assert result["order_created"] is False
    assert result["historical_pit_eligible"] is False


@pytest.mark.parametrize(('reference', 'index_descriptor', 'reason'), [
    (['bad descriptor'], {'status': 'captured'}, 'quick_bundle_identity_missing'),
    ({'relative_path': 'scheduled/bundle.json', 'sha256': 'sha256:' + 'd' * 64},
     None, 'same_day_taiex_capture_not_attested'),
])
def test_latest_quick_planner_rejects_malformed_identity(
    monkeypatch, tmp_path, reference, index_descriptor, reason,
):
    import data_module.daily_price_source_bundle as bundle_module
    from data_module.after_close_research_entry_plan import plan_from_latest_quick_bundle

    monkeypatch.setattr(bundle_module, 'load_daily_price_source_bundle', lambda **_: {
        'status': 'captured', 'latest_common_source_date': '20261113',
        'bundle': {'quick_execution_passed': True, 'completed_at': '2026-11-13T20:00:00+08:00'},
        'reference': reference,
        'descriptors': {'twse.mi_index.daily_price': {}, 'tpex.daily_close_quotes': {},
                        'twse.taiex.market_index': index_descriptor},
    })
    result = plan_from_latest_quick_bundle(
        decision_at=datetime(2026, 11, 13, 20, 30, tzinfo=TAIPEI),
        source_date=date(2026, 11, 13), output_root=tmp_path / 'output',
        data_root=tmp_path / 'data', database_path=tmp_path / 'db', calendar=Calendar({}),
    )
    assert result['status'] == 'pending' and result['reason'] == reason
    assert result['order_created'] is False


def test_daily_learning_lane_persists_plan_then_consumes_due_t1_outcome(monkeypatch, tmp_path):
    from scripts.scheduled import run_daily_recommendation_learning as learning
    import data_module.after_close_research_entry_plan as plan_module
    monkeypatch.setattr(learning, "_natural_maturity_calendar_paths", lambda **_: (tmp_path / "calendar", None))
    monkeypatch.setattr(learning, "OfficialTradingCalendar", lambda **_: object())
    plan_calls = []
    def build_plan(**kwargs):
        plan_calls.append(kwargs)
        return {
            "schema_version": "after-close-research-entry-plan.v1", "status": "planned",
            "reason": "await_next_session_and_execution_evidence",
            "decision_at": kwargs["decision_at"].isoformat(), "source_date": "2026-11-13",
            "source_evidence_sha256": "sha256:" + "a" * 64,
            "planned_entry_date": "2026-11-16", "order_created": False,
            "historical_pit_eligible": False, "formal_training_allowed": False,
        }
    monkeypatch.setattr(plan_module, "plan_from_latest_quick_bundle", build_plan)
    monkeypatch.setattr(plan_module, "consume_after_close_entry_plan", lambda **_: {
        "schema_version": "after-close-next-session-entry-outcome.v1", "status": "observed",
        "quick_bundle_reference": {"sha256": "sha256:" + "b" * 64},
        "research_only": True, "historical_pit_eligible": False,
        "formal_training_allowed": False, "order_created": False,
    })
    root = tmp_path / "learning"
    market_root = tmp_path / "market-output"
    data_root = tmp_path / "data"
    database = data_root / "sqlite.db"
    database.parent.mkdir(parents=True)
    database.write_bytes(b"read-only-fixture")
    snapshot = {
        "status": "captured", "decision_date": "2026-11-13",
        "content_sha256": "sha256:" + "c" * 64, "cycle_id": "cycle-1",
        "symbols": ["1101", "2330"],
    }
    first = learning._run_after_close_research_entry_lane(
        learning_output_root=root, market_output_root=market_root, data_root=data_root,
        database_path=database, source_db=database, calendar_cache_path=None,
        temporary_closure_path=None, decision_date=date(2026, 11, 13),
        observed_at=datetime(2026, 11, 13, 20, 30, tzinfo=TAIPEI), feature_snapshot=snapshot,
    )
    assert first["status"] == "planned" and len(first["plans_written"]) == 1
    assert Path(first["plans_written"][0]["path"]).is_file()
    second = learning._run_after_close_research_entry_lane(
        learning_output_root=root, market_output_root=market_root, data_root=data_root,
        database_path=database, source_db=database, calendar_cache_path=None,
        temporary_closure_path=None, decision_date=date(2026, 11, 16),
        observed_at=datetime(2026, 11, 16, 20, 45, tzinfo=TAIPEI), feature_snapshot={},
    )
    assert second["status"] == "observed"
    assert second["outcomes"][0]["status"] == "observed"
    assert Path(second["outcomes"][0]["outcome_path"]).is_file()
    assert len(plan_calls) == 1


