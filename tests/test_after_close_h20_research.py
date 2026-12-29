"""次日開盤 H20 計算的隔離時序與來源邊界。"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from app_module.recommendation import after_close_h20_research as h20
from data_module.recommendation_calibration_source_contract import _hash_payload
from tests.test_recommendation_natural_outcomes_current_observed import SESSION_DATES


@pytest.fixture
def scenario(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    database = tmp_path / "market.sqlite"
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE daily_prices ("日期" TEXT, "證券代號" TEXT, "收盤價" TEXT)')
        db.execute('INSERT INTO daily_prices VALUES (?, ?, ?)', ("20260130", "2330", "120"))
    plan = {
        "schema_version": "after-close-research-entry-plan.v1", "status": "planned",
        "decision_at": "2026-01-02T21:00:00+08:00", "planned_entry_date": "2026-01-05",
        "feature_snapshot_sha256": "sha256:" + "a" * 64, "symbols": ["2330"],
        "feature_snapshot_observed_at": "2026-01-02T20:30:00+08:00",
        "quick_bundle_completed_at": "2026-01-02T20:00:00+08:00",
        "quick_run_id": "decision-run", "quick_bundle_reference": {"sha256": "sha256:" + "c" * 64},
        "entry_basis": "next_official_session_open",
        "research_only": True, "order_created": False,
    }
    plan["content_sha256"] = _hash_payload(plan)
    proof = {"session_dates": list(SESSION_DATES), "endpoint_date": "2026-01-30"}
    feature = {"content_sha256": plan["feature_snapshot_sha256"], "symbols": ["2330"], "decision_date": "2026-01-02", "observed_at": plan["feature_snapshot_observed_at"]}
    state = {"proof": proof, "entry_calls": 0, "endpoint_date": "20260130", "feature": feature}

    class Resolver:
        def __init__(self, *_args):
            pass

        def resolve(self, *_args, **_kwargs):
            return SimpleNamespace(status="ready", proof=state["proof"], endpoint_date="2026-01-30")

    monkeypatch.setattr(h20, "NaturalMaturitySessionResolver", Resolver)
    monkeypatch.setattr(h20, "verify_natural_maturity_session_proof", lambda proof, **_kwargs: proof)
    monkeypatch.setattr(h20, "_verify_source_contract_binding", lambda _binding, **_kwargs: {"technical": {"current_observed_feature_snapshot": state["feature"]}})

    def entry(**_kwargs):
        state["entry_calls"] += 1
        return {"status": "observed", "symbols": [{"symbol": "2330", "entry_open_twd": "100", "source_row_proof": {"status": "source_identity_bound"}}], "benchmark": {"entry_open": "100"}}

    monkeypatch.setattr(h20, "consume_after_close_entry_plan", entry)
    endpoint_bundle = {
        "status": "captured", "latest_common_source_date": state["endpoint_date"],
        "bundle": {"quick_execution_passed": True, "completed_at": "2026-01-30T20:00:00+08:00", "quick_run_id": "endpoint-run"},
        "descriptors": {source: {} for source in h20._SOURCES},
        "publication_rows_by_source": {
            "twse.mi_index.daily_price": [{"stock_code": "2330", "source_date": "20260130"}],
            "tpex.daily_close_quotes": [],
        },
        "reference": {"sha256": "sha256:" + "b" * 64},
    }
    def load_bundle(**kwargs):
        if (kwargs.get("descriptor") or {}).get("quick_run_id") == "decision-run":
            return {"status": "captured", "latest_common_source_date": "20260102", "bundle": {"quick_execution_passed": True, "completed_at": "2026-01-02T20:00:00+08:00"}}
        return {**endpoint_bundle, "latest_common_source_date": state["endpoint_date"]}
    monkeypatch.setattr(h20, "load_daily_price_source_bundle", load_bundle)
    def verify_rows(*, fetched_rows, **_kwargs):
        return [{"status": "source_identity_bound"} for _row in fetched_rows]
    monkeypatch.setattr(h20, "verify_twse", verify_rows)
    monkeypatch.setattr(h20, "verify_tpex", verify_rows)
    monkeypatch.setattr(h20, "read_taiex_market_index_evidence", lambda **_kwargs: SimpleNamespace(status="attested", row=SimpleNamespace(close="102", first_observed_at="2026-01-30T19:00:00+08:00")))
    arguments = {
        "plan": plan, "feature_snapshot": feature, "source_binding": {"contract_file_sha256": "sha256:" + "e" * 64},
        "entry_bundle_descriptor": {"status": "captured"},
        "output_root": tmp_path, "data_root": tmp_path, "database_path": database,
        "calendar_cache_path": tmp_path, "temporary_closure_path": None,
        "evaluation_at": datetime(2026, 2, 1, tzinfo=timezone.utc),
    }
    return arguments, state


def test_h20_counts_entry_as_first_session_and_reports_gross_simulation(scenario):
    arguments, _state = scenario
    result = h20.build_after_close_h20_research_result(**arguments)
    assert result["status"] == "candidate_unverified"
    assert result["entry_date"] == "2026-01-05" and result["endpoint_date"] == "2026-01-30"
    assert result["symbols"][0]["gross_return_bp"] == 2000
    assert result["benchmark_gross_return_bp"] == 200
    assert result["research_only"] is True and result["order_created"] is False
    assert result["historical_pit_eligible"] is False and result["gross_return_no_cost"] is True
    assert result["feature_snapshot_identity_verified"] is True


def test_changed_plan_and_wrong_first_session_reject_before_entry_read(scenario):
    arguments, state = scenario
    arguments["plan"]["planned_entry_date"] = "2026-01-06"
    with pytest.raises(ValueError, match="計畫內容雜湊"):
        h20.build_after_close_h20_research_result(**arguments)
    arguments["plan"]["content_sha256"] = _hash_payload({k: v for k, v in arguments["plan"].items() if k != "content_sha256"})
    with pytest.raises(ValueError, match="官方交易日證據"):
        h20.build_after_close_h20_research_result(**arguments)
    assert state["entry_calls"] == 0


def test_missing_endpoint_does_not_use_another_date(scenario):
    arguments, state = scenario
    state["endpoint_date"] = "20260202"
    result = h20.build_after_close_h20_research_result(**arguments)
    assert result["status"] == "pending" and result["reason"] == "endpoint_bundle_unavailable"


def test_feature_observed_after_decision_is_rejected_before_reading_prices(scenario):
    arguments, state = scenario
    arguments["plan"]["feature_snapshot_observed_at"] = "2026-01-02T21:01:00+08:00"
    arguments["plan"]["content_sha256"] = _hash_payload({k: v for k, v in arguments["plan"].items() if k != "content_sha256"})
    with pytest.raises(ValueError, match="凍結特徵晚於決策"):
        h20.build_after_close_h20_research_result(**arguments)
    assert state["entry_calls"] == 0


def test_h20_plan_preserves_legacy_plan_and_binds_snapshot(scenario):
    arguments, _state = scenario
    legacy = dict(arguments["plan"])
    legacy.pop("feature_snapshot_observed_at")
    legacy["content_sha256"] = _hash_payload({k: v for k, v in legacy.items() if k != "content_sha256"})
    original = dict(legacy)
    envelope = h20.prepare_after_close_h20_plan(legacy_plan=legacy, feature_snapshot=arguments["feature_snapshot"], source_binding=arguments["source_binding"])
    assert legacy == original
    assert envelope["schema_version"] == "after-close-next-open-h20-plan.v1"
    assert envelope["plan"]["legacy_plan_content_sha256"] == legacy["content_sha256"]
    assert envelope["plan"]["feature_snapshot_observed_at"] == arguments["feature_snapshot"]["observed_at"]
    assert envelope["content_sha256"] == _hash_payload({k: v for k, v in envelope.items() if k != "content_sha256"})


def test_h20_plan_rejects_replaced_feature_snapshot(scenario):
    arguments, _state = scenario
    snapshot = dict(arguments["feature_snapshot"])
    snapshot["content_sha256"] = "sha256:" + "d" * 64
    with pytest.raises(ValueError, match="特徵快照與已驗證來源契約不一致"):
        h20.prepare_after_close_h20_plan(legacy_plan=arguments["plan"], feature_snapshot=snapshot, source_binding=arguments["source_binding"])


def test_h20_rejects_unverifiable_source_with_real_binding_guard(scenario, monkeypatch, tmp_path):
    from ml_module.recommendation_calibration_evidence import _verify_source_contract_binding

    arguments, state = scenario
    monkeypatch.setattr(h20, "_verify_source_contract_binding", _verify_source_contract_binding)
    arguments["source_binding"] = {
        "schema_version": "recommendation-calibration-capture-source-binding.v2",
        "binding_mode": "current_observed", "current_restated": True, "research_only": True,
        "historical_pit_eligible": False, "formal_training_allowed": False,
        "contract_path": str(tmp_path / "missing-contract.json"),
        "contract_file_sha256": "sha256:" + "e" * 64,
    }
    with pytest.raises(ValueError):
        h20.build_after_close_h20_research_result(**arguments)
    assert state["entry_calls"] == 0


def test_later_stock_prices_do_not_change_h20_endpoint(scenario):
    arguments, _state = scenario
    first = h20.build_after_close_h20_research_result(**arguments)
    with sqlite3.connect(arguments["database_path"]) as db:
        db.execute('INSERT INTO daily_prices VALUES (?, ?, ?)', ("20260202", "2330", "999999"))
    second = h20.build_after_close_h20_research_result(**arguments)
    assert second["symbols"] == first["symbols"]


def test_endpoint_index_observed_after_evaluation_is_rejected(scenario, monkeypatch):
    arguments, _state = scenario
    monkeypatch.setattr(h20, "read_taiex_market_index_evidence", lambda **_kwargs: SimpleNamespace(status="attested", row=SimpleNamespace(close="102", first_observed_at="2026-02-02T00:00:00+00:00")))
    with pytest.raises(ValueError, match="觀測晚於評估時間"):
        h20.build_after_close_h20_research_result(**arguments)


def test_reverification_uses_pinned_endpoint_and_rejects_tampering(scenario):
    arguments, _state = scenario
    result = h20.build_after_close_h20_research_result(**arguments)
    verify_args = {key: value for key, value in arguments.items() if key not in {"entry_bundle_descriptor", "evaluation_at"}}
    verified = h20.verify_after_close_h20_research_result(result=result, **verify_args)
    assert verified["verification_status"] == "verified_research_candidate"
    result["symbols"][0]["gross_return_bp"] = 9999
    with pytest.raises(ValueError, match="候選內容雜湊不符"):
        h20.verify_after_close_h20_research_result(result=result, **verify_args)
    result["content_sha256"] = _hash_payload({k: v for k, v in result.items() if k != "content_sha256"})
    with pytest.raises(ValueError, match="重新核驗的來源或結果不一致"):
        h20.verify_after_close_h20_research_result(result=result, **verify_args)


def test_plan_preparation_uses_real_v2_snapshot_verifier(tmp_path, monkeypatch):
    from ml_module.current_observed_feature_snapshot_composer import verify_current_observed_feature_snapshot_v2
    from tests.test_current_observed_feature_snapshot_composer import _compose, _synthetic_source_verifier

    snapshot = _compose(monkeypatch, tmp_path, 17)
    def verify_binding(_binding, **_kwargs):
        verify_current_observed_feature_snapshot_v2(snapshot, source_binding_verifier=_synthetic_source_verifier)
        return {"technical": {"current_observed_feature_snapshot": snapshot}}
    monkeypatch.setattr(h20, "_verify_source_contract_binding", verify_binding)
    monkeypatch.setattr(h20, "verify_scheduled_snapshot_source_binding_artifacts", _synthetic_source_verifier)
    plan = {"schema_version": "after-close-research-entry-plan.v1", "status": "planned", "decision_at": "2026-10-05T21:00:00+08:00", "feature_snapshot_sha256": snapshot["content_sha256"], "symbols": list(snapshot["symbols"]), "research_only": True, "order_created": False}
    plan["content_sha256"] = _hash_payload(plan)
    envelope = h20.prepare_after_close_h20_plan(legacy_plan=plan, feature_snapshot=snapshot, source_binding={})
    assert envelope["feature_snapshot"]["content_sha256"] == snapshot["content_sha256"]
    snapshot["rows"][0]["feature_values"][0] = 999
    with pytest.raises(ValueError, match="hash"):
        h20.prepare_after_close_h20_plan(legacy_plan=plan, feature_snapshot=snapshot, source_binding={})


def test_h20_plan_replays_real_v1_source_and_rejects_changed_snapshot(tmp_path, monkeypatch):
    import test_current_observed_capacity_replay as capacity

    _capture_path, _capture_sha, _contract_path, capture, _status_path, _terminal_path = capacity._fixture(
        tmp_path, monkeypatch, reuse=False,
    )
    binding = capture["source_contract_binding"]
    snapshot = binding["current_observed_feature_snapshot"]
    plan = {
        "schema_version": "after-close-research-entry-plan.v1", "status": "planned",
        "decision_at": capacity.CAPTURED_AT.isoformat(), "planned_entry_date": "2026-10-06",
        "feature_snapshot_sha256": snapshot["content_sha256"], "symbols": list(snapshot["symbols"]),
        "research_only": True, "order_created": False,
    }
    plan["content_sha256"] = _hash_payload(plan)
    prepared = h20.prepare_after_close_h20_plan(legacy_plan=plan, feature_snapshot=snapshot, source_binding=binding)
    assert prepared["plan"]["feature_snapshot_observed_at"] == snapshot["observed_at"]
    database = Path(snapshot["snapshot_database_path"])
    assert database.resolve().is_relative_to(tmp_path.resolve())
    with sqlite3.connect(database) as db:
        db.execute('UPDATE daily_prices SET "收盤價" = "收盤價" + 1 WHERE "證券代號" = ?', ("1477",))
    with pytest.raises(ValueError, match="snapshot|hash|changed|source row"):
        h20.prepare_after_close_h20_plan(legacy_plan=plan, feature_snapshot=snapshot, source_binding=binding)


def test_h20_joins_real_v1_source_replay_and_real_twenty_session_resolver(tmp_path, monkeypatch):
    from datetime import date, timedelta
    import test_current_observed_capacity_replay as capacity
    import test_natural_maturity_session_resolver as calendar_fixture

    _capture_path, _capture_sha, _contract_path, capture, _status_path, _terminal_path = capacity._fixture(
        tmp_path, monkeypatch, reuse=False,
    )
    binding = capture["source_contract_binding"]
    snapshot = binding["current_observed_feature_snapshot"]
    days = []
    cursor = date(2026, 10, 5)
    while len(days) < 20:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:
            days.append(cursor)
    endpoint = days[-1].isoformat()
    market_db = tmp_path / "separate-market.sqlite"
    calendar_fixture._write_db(market_db, tuple(day.strftime("%Y%m%d") for day in [date(2026, 10, 5), *days]))
    with sqlite3.connect(market_db) as db:
        db.execute('CREATE TABLE daily_prices ("日期" TEXT, "證券代號" TEXT, "收盤價" TEXT)')
        db.execute('INSERT INTO daily_prices VALUES (?, ?, ?)', (days[-1].strftime("%Y%m%d"), "1477", "120"))
    calendar_root = tmp_path / "h20-calendar"
    calendar_fixture._write_calendar(calendar_root, captured_at=datetime(2026, 11, 1, tzinfo=timezone.utc))
    plan = {
        "schema_version": "after-close-research-entry-plan.v1", "status": "planned",
        "decision_at": capacity.CAPTURED_AT.isoformat(), "planned_entry_date": days[0].isoformat(),
        "feature_snapshot_sha256": snapshot["content_sha256"], "feature_snapshot_observed_at": snapshot["observed_at"],
        "symbols": list(snapshot["symbols"]), "research_only": True, "order_created": False,
        "entry_basis": "next_official_session_open", "quick_run_id": "decision-run",
        "quick_bundle_reference": {"sha256": "sha256:" + "c" * 64},
        "quick_bundle_completed_at": "2026-10-05T20:00:00+08:00",
    }
    plan["content_sha256"] = _hash_payload(plan)
    def load_bundle(**kwargs):
        if (kwargs.get("descriptor") or {}).get("quick_run_id") == "decision-run":
            return {"status": "captured", "latest_common_source_date": "20261005", "bundle": {"quick_execution_passed": True, "completed_at": plan["quick_bundle_completed_at"]}}
        return {"status": "captured", "latest_common_source_date": endpoint.replace("-", ""),
                "bundle": {"quick_execution_passed": True, "quick_run_id": "endpoint-run", "completed_at": f"{endpoint}T20:00:00+08:00"},
                "descriptors": {source: {} for source in h20._SOURCES},
                "publication_rows_by_source": {"twse.mi_index.daily_price": [{"stock_code": "1477", "source_date": endpoint.replace("-", "")}], "tpex.daily_close_quotes": []},
                "reference": {"sha256": "sha256:" + "f" * 64}}
    monkeypatch.setattr(h20, "load_daily_price_source_bundle", load_bundle)
    monkeypatch.setattr(h20, "consume_after_close_entry_plan", lambda **_kwargs: {"status": "observed", "symbols": [{"symbol": "1477", "entry_open_twd": "100", "source_row_proof": {"status": "source_identity_bound"}}], "benchmark": {"entry_open": "100"}})
    monkeypatch.setattr(h20, "verify_twse", lambda *, fetched_rows, **_kwargs: [{"status": "source_identity_bound"} for _row in fetched_rows])
    monkeypatch.setattr(h20, "verify_tpex", lambda *, fetched_rows, **_kwargs: [{"status": "source_identity_bound"} for _row in fetched_rows])
    monkeypatch.setattr(h20, "read_taiex_market_index_evidence", lambda **_kwargs: SimpleNamespace(status="attested", row=SimpleNamespace(close="102", first_observed_at=f"{endpoint}T20:00:00+08:00")))
    evaluation = datetime.combine(days[-1] + timedelta(days=1), datetime.min.time(), timezone.utc)
    result = h20.build_after_close_h20_research_result(
        plan=plan, feature_snapshot=snapshot, source_binding=binding, entry_bundle_descriptor={"status": "captured"},
        output_root=tmp_path, data_root=tmp_path, database_path=market_db, calendar_cache_path=calendar_root,
        temporary_closure_path=None, evaluation_at=evaluation,
    )
    assert result["status"] == "candidate_unverified", result
    assert result["entry_date"] == days[0].isoformat() and result["endpoint_date"] == endpoint
    assert result["symbols"][0]["gross_return_bp"] == 2000
    assert len(result["session_proof"]["session_dates"]) == 20


@pytest.mark.parametrize("blocked", [False, True])
def test_daily_lane_saves_h20_plan_without_breaking_legacy_plan(tmp_path, monkeypatch, blocked):
    from datetime import date
    from zoneinfo import ZoneInfo
    from data_module import after_close_research_entry_plan as plan_module
    from scripts.scheduled import run_daily_recommendation_learning as learning

    monkeypatch.setattr(learning, "_natural_maturity_calendar_paths", lambda **_kwargs: (tmp_path / "calendar", None))
    monkeypatch.setattr(learning, "OfficialTradingCalendar", lambda **_kwargs: object())
    monkeypatch.setattr(plan_module, "plan_from_latest_quick_bundle", lambda **_kwargs: {
        "schema_version": "after-close-research-entry-plan.v1", "status": "planned",
        "planned_entry_date": "2026-01-05", "order_created": False,
    })
    def prepare(**kwargs):
        assert kwargs["source_binding"] == {"binding_mode": "current_observed"}
        if blocked:
            raise ValueError("隔離測試來源缺失")
        body = {"schema_version": "after-close-next-open-h20-plan.v1", "plan": dict(kwargs["legacy_plan"]), "feature_snapshot": dict(kwargs["feature_snapshot"]), "source_binding": dict(kwargs["source_binding"]), "research_only": True, "formal_training_allowed": False, "order_created": False}
        return {**body, "content_sha256": _hash_payload(body)}
    monkeypatch.setattr(h20, "prepare_after_close_h20_plan", prepare)
    feature = {"status": "captured", "decision_date": "2026-01-02", "content_sha256": "sha256:" + "a" * 64, "symbols": ["2330"]}
    outcome = learning._run_after_close_research_entry_lane(
        learning_output_root=tmp_path / "learning", market_output_root=tmp_path / "market",
        data_root=tmp_path, database_path=tmp_path / "db", source_db=tmp_path / "db",
        calendar_cache_path=None, temporary_closure_path=None, decision_date=date(2026, 1, 2),
        observed_at=datetime(2026, 1, 2, 21, tzinfo=ZoneInfo("Asia/Taipei")),
        feature_snapshot=feature, source_binding={"binding_mode": "current_observed"}, enable_h20=True,
    )
    assert outcome["status"] == "planned" and len(outcome["plans_written"]) == 1
    assert Path(outcome["plans_written"][0]["path"]).is_file()
    assert outcome["h20_plan"]["status"] == ("blocked" if blocked else "planned")
    if not blocked:
        saved = json.loads(Path(outcome["h20_plan"]["path"]).read_text(encoding="utf-8"))
        assert saved["legacy_plan_sha256"] == outcome["plans_written"][0]["sha256"]
        assert saved["content_sha256"] == _hash_payload({k: v for k, v in saved.items() if k != "content_sha256"})
    disabled = learning._run_after_close_research_entry_lane(
        learning_output_root=tmp_path / "disabled", market_output_root=tmp_path / "market",
        data_root=tmp_path, database_path=tmp_path / "db", source_db=tmp_path / "db",
        calendar_cache_path=None, temporary_closure_path=None, decision_date=date(2026, 1, 2),
        observed_at=datetime(2026, 1, 2, 21, tzinfo=ZoneInfo("Asia/Taipei")),
        feature_snapshot=feature, source_binding={"binding_mode": "current_observed"},
    )
    assert disabled["status"] == "planned" and "h20_plan" not in disabled
    assert not (tmp_path / "disabled" / "recommendation_learning" / "after_close_h20_plans").exists()
    with pytest.raises(TypeError, match="H20 開關必須為布林值"):
        learning._run_after_close_research_entry_lane(
            learning_output_root=tmp_path / "invalid", market_output_root=tmp_path / "market",
            data_root=tmp_path, database_path=tmp_path / "db", source_db=tmp_path / "db",
            calendar_cache_path=None, temporary_closure_path=None, decision_date=date(2026, 1, 2),
            observed_at=datetime(2026, 1, 2, 21, tzinfo=ZoneInfo("Asia/Taipei")),
            feature_snapshot=feature, source_binding={"binding_mode": "current_observed"}, enable_h20="false",
        )


def _make_due_h20_lane(scenario, tmp_path, monkeypatch, *, count=1):
    from scripts.scheduled.recommendation_learning import after_close_h20_lane as lane

    arguments, _state = scenario
    root = tmp_path / "learning" / "recommendation_learning"
    legacy_root = root / "after_close_research_entry_plans"
    entry_root = root / "after_close_research_outcomes"
    plan_root = root / "after_close_h20_plans"
    for directory in (legacy_root, entry_root, plan_root):
        directory.mkdir(parents=True)
    def sha(path):
        return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    def write(path, payload):
        path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    legacy = dict(arguments["plan"])
    legacy.pop("feature_snapshot_observed_at")
    legacy["content_sha256"] = _hash_payload({k: v for k, v in legacy.items() if k != "content_sha256"})
    legacy_path = legacy_root / "original.json"
    write(legacy_path, legacy)
    legacy_sha = sha(legacy_path)
    entry = {"status": "observed", "plan_sha256": legacy_sha, "quick_run_id": "entry-run", "quick_bundle_reference": {"sha256": "sha256:" + "f" * 64}}
    entry["content_sha256"] = _hash_payload(entry)
    write(entry_root / f"{legacy_sha[7:39]}-entry.json", entry)
    prepared = h20.prepare_after_close_h20_plan(legacy_plan=legacy, feature_snapshot=arguments["feature_snapshot"], source_binding=arguments["source_binding"])
    for index in range(count):
        body = {k: v for k, v in prepared.items() if k != "content_sha256"}
        body.update({"legacy_plan_path": str(legacy_path.resolve()), "legacy_plan_sha256": legacy_sha, "fixture_index": index})
        digest = _hash_payload(body)
        write(plan_root / f"2026-01-02-{digest[7:]}.json", {**body, "content_sha256": digest})
    class Resolver:
        def __init__(self, *_args):
            pass
        def resolve(self, *_args, **_kwargs):
            return SimpleNamespace(status="ready", endpoint_date="2026-01-30")
    monkeypatch.setattr(lane, "NaturalMaturitySessionResolver", Resolver)
    monkeypatch.setattr(lane, "_endpoint_descriptor", lambda **_kwargs: {"status": "captured", "schema_version": h20.BUNDLE_SCHEMA, "quick_run_id": "endpoint-run", "reference": {"sha256": "sha256:" + "b" * 64}})
    ports = SimpleNamespace(
        _path_is_plain=lambda path, *, directory: not path.is_symlink() and (path.is_dir() if directory else path.is_file()),
        _source_contract_hash_payload=_hash_payload,
        _sha256_file=sha,
    )
    call = {"lane_root": root, "market_output_root": tmp_path, "data_root": tmp_path,
            "database_path": arguments["database_path"], "calendar_cache_path": tmp_path,
            "temporary_closure_path": None, "evaluation_at": arguments["evaluation_at"], "ports": ports}
    return lane, call, legacy_path


def test_due_h20_lane_rechecks_and_persists_only_research_candidate(scenario, tmp_path, monkeypatch):
    lane, call, _legacy_path = _make_due_h20_lane(scenario, tmp_path, monkeypatch)
    outcome = lane.process_after_close_h20_lane(**call)
    assert outcome["status"] == "processed" and outcome["selected"] == 1
    assert outcome["items"][0]["status"] == "verified_research_candidate"
    saved = json.loads(Path(outcome["items"][0]["path"]).read_text(encoding="utf-8"))
    assert saved["candidate"]["symbols"][0]["gross_return_bp"] == 2000
    assert saved["research_only"] is True and saved["order_created"] is False
    assert lane.process_after_close_h20_lane(**call)["reason"] == "h20_no_due_plan"


def test_daily_lane_processes_due_h20_plan_without_current_feature_snapshot(scenario, tmp_path, monkeypatch):
    from datetime import date
    from scripts.scheduled import run_daily_recommendation_learning as learning

    _lane, call, _legacy_path = _make_due_h20_lane(scenario, tmp_path, monkeypatch)
    monkeypatch.setattr(learning, "_natural_maturity_calendar_paths", lambda **_kwargs: (tmp_path, None))
    result = learning._run_after_close_research_entry_lane(
        learning_output_root=tmp_path / "learning", market_output_root=tmp_path, data_root=tmp_path,
        database_path=call["database_path"], source_db=call["database_path"],
        calendar_cache_path=tmp_path, temporary_closure_path=None,
        decision_date=date(2026, 2, 1), observed_at=datetime(2026, 2, 1, 13, tzinfo=timezone.utc),
        feature_snapshot={}, enable_h20=True,
    )
    assert result["h20"]["status"] == "processed"
    assert result["h20"]["items"][0]["status"] == "verified_research_candidate"


def test_due_h20_lane_rejects_changed_legacy_plan(scenario, tmp_path, monkeypatch):
    lane, call, legacy_path = _make_due_h20_lane(scenario, tmp_path, monkeypatch)
    legacy_path.write_text(legacy_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    outcome = lane.process_after_close_h20_lane(**call)
    assert outcome["items"][0]["status"] == "blocked"
    assert not (call["lane_root"] / "after_close_h20_candidates").exists()


def test_due_h20_lane_rejects_rehashed_plan_that_changes_legacy_cohort(scenario, tmp_path, monkeypatch):
    lane, call, _legacy_path = _make_due_h20_lane(scenario, tmp_path, monkeypatch)
    directory = call["lane_root"] / "after_close_h20_plans"
    old_path = next(directory.glob("*.json"))
    envelope = json.loads(old_path.read_text(encoding="utf-8"))
    envelope["plan"]["symbols"] = ["9999"]
    envelope["plan"]["content_sha256"] = _hash_payload({k: v for k, v in envelope["plan"].items() if k != "content_sha256"})
    envelope["content_sha256"] = _hash_payload({k: v for k, v in envelope.items() if k != "content_sha256"})
    old_path.write_text(json.dumps(envelope), encoding="utf-8")
    old_path.rename(directory / f"2026-01-02-{envelope['content_sha256'][7:]}.json")
    outcome = lane.process_after_close_h20_lane(**call)
    assert outcome["items"][0]["status"] == "blocked"
    assert not (call["lane_root"] / "after_close_h20_candidates").exists()


def test_due_h20_lane_limits_work_per_run(scenario, tmp_path, monkeypatch):
    lane, call, _legacy_path = _make_due_h20_lane(scenario, tmp_path, monkeypatch, count=6)
    outcome = lane.process_after_close_h20_lane(**call)
    assert outcome["selected"] == 4 and outcome["remaining"] == 2
    assert all(item["status"] == "verified_research_candidate" for item in outcome["items"])
    followup = lane.process_after_close_h20_lane(**call)
    assert followup["selected"] == 2 and followup["remaining"] == 0


def test_due_h20_lane_rejects_corrupt_existing_candidate(scenario, tmp_path, monkeypatch):
    lane, call, _legacy_path = _make_due_h20_lane(scenario, tmp_path, monkeypatch)
    first = lane.process_after_close_h20_lane(**call)
    candidate = Path(first["items"][0]["path"])
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    payload["candidate"]["symbols"][0]["gross_return_bp"] = 9999
    candidate.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="研究來源內容雜湊不符"):
        lane.process_after_close_h20_lane(**call)


def test_h20_recovers_missed_entry_from_pinned_daily_bundle(scenario, tmp_path, monkeypatch):
    lane, call, _legacy_path = _make_due_h20_lane(scenario, tmp_path, monkeypatch)
    entry = next((call["lane_root"] / "after_close_research_outcomes").glob("*.json"))
    entry.unlink()
    outcome = lane.process_after_close_h20_lane(**call)
    assert outcome["items"][0]["status"] == "verified_research_candidate"
    saved = json.loads(Path(outcome["items"][0]["path"]).read_text(encoding="utf-8"))
    assert saved["candidate"]["entry_date"] == "2026-01-05"


def test_h20_waits_when_missed_entry_has_no_source_bundle(scenario, tmp_path, monkeypatch):
    lane, call, _legacy_path = _make_due_h20_lane(scenario, tmp_path, monkeypatch)
    entry = next((call["lane_root"] / "after_close_research_outcomes").glob("*.json"))
    entry.unlink()
    monkeypatch.setattr(lane, "_endpoint_descriptor", lambda **_kwargs: None)
    outcome = lane.process_after_close_h20_lane(**call)
    assert outcome["items"][0]["status"] == "pending"
    assert outcome["items"][0]["reason"] == "entry_bundle_unavailable"


def test_endpoint_lookup_ignores_incomplete_and_future_bundles(tmp_path, monkeypatch):
    from scripts.scheduled.recommendation_learning import after_close_h20_lane as lane

    root = tmp_path / "scheduled" / "daily_price_source_bundles" / "runs"
    ports = SimpleNamespace(
        _path_is_plain=lambda path, *, directory: not path.is_symlink() and (path.is_dir() if directory else path.is_file()),
        _sha256_file=lambda path: "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    def save(run_id, payload):
        directory = root / run_id
        directory.mkdir(parents=True)
        raw = json.dumps(payload, sort_keys=True).encode()
        digest = hashlib.sha256(raw).hexdigest()
        (directory / f"{digest}.json").write_bytes(raw)
    save("unknown", {"quick_run_id": "unknown", "taiex_observation": {"status": "unknown"}})
    save("future", {"quick_run_id": "future", "quick_execution_passed": True, "completed_at": "2026-02-02T12:00:00+00:00", "taiex_observation": {"source_dates": ["20260130"]}})
    save("bad-early", {"quick_run_id": "bad-early", "quick_execution_passed": True, "completed_at": "2026-01-30T18:00:00+08:00", "taiex_observation": {"source_dates": ["20260130"]}})
    save("valid", {"quick_run_id": "valid", "quick_execution_passed": True, "completed_at": "2026-01-30T20:00:00+08:00", "taiex_observation": {"source_dates": ["20260130"]}})
    monkeypatch.setattr(lane, "load_daily_price_source_bundle", lambda **kwargs: {"status": "captured", "latest_common_source_date": "20260129" if kwargs["descriptor"]["quick_run_id"] == "bad-early" else "20260130"})
    selected = lane._endpoint_descriptor(market_output_root=tmp_path, data_root=tmp_path, database_path=tmp_path / "db", endpoint="2026-01-30", evaluation_at=datetime(2026, 2, 1, tzinfo=timezone.utc), ports=ports)
    assert selected is not None and selected["quick_run_id"] == "valid"


def test_h20_writer_is_create_only_and_refuses_conflicting_receipt(tmp_path):
    from scripts.scheduled.recommendation_learning.after_close_h20_lane import write_h20_json_once

    target = tmp_path / "h20" / "candidate.json"
    write_h20_json_once(target, {"value": 1}, root=tmp_path)
    original = target.read_bytes()
    write_h20_json_once(target, {"value": 1}, root=tmp_path)
    with pytest.raises(ValueError, match="收據衝突"):
        write_h20_json_once(target, {"value": 2}, root=tmp_path)
    assert target.read_bytes() == original
