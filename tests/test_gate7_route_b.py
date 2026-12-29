"""Route B 時鐘邊界與既有資料唯讀相容性檢查。"""
from datetime import date, datetime, timedelta
import os
import pytest

from scripts import gate7_route_b as route
from data_module.gate7_shadow_adapter import _split_matches, validate_daily_pit_taxonomy_bundle
from development_module.manual_rule_only_decision import load_read_only_daily_price_window


@pytest.mark.parametrize("offset", [0, 234567, 1000000])
def test_tick_records_real_clock_or_rejects(tmp_path, monkeypatch, offset):
    boundary = datetime(2099, 1, 1, 9, tzinfo=route.TZ)
    actual = boundary + timedelta(microseconds=offset)
    monkeypatch.setattr(route, "wait_until", lambda _: actual)
    path = tmp_path / "receipt.json"
    if offset >= 1000000:
        with pytest.raises(ValueError, match="missed decision"):
            route.decision_tick(boundary, path, {})
        assert not path.exists()
    else:
        assert route.decision_tick(boundary, path, {}) == boundary
        assert route._read(path)["observed_at"] == actual.isoformat()


@pytest.mark.skipif(os.getenv("GATE7_ROUTE_B") != "1", reason="local isolated plan")
def test_planned_clock_read_only(tmp_path):
    root = route.BASE / "clock-20261221"
    config = root / "switch.json"
    now = datetime.fromisoformat("2026-12-19T12:00:00+08:00")
    report = route.inspect(config, now=now)
    assert report["status"] == "ready_for_future_activation" and not report["strict_ready"]
    with pytest.raises(ValueError, match="natural activation"):
        route.inspect(config, now=now, strict=True)
    assert route.inspect(config, now=now + timedelta(days=2))["status"] == "strict_required"
    clock = route.load_clock_manifest(root / "clock/manifest.json", now=now)
    symbols = route._read(root / "metadata/universe_symbols.json")
    window = load_read_only_daily_price_window(route.MARKET, decision_session=clock.activation_trading_day)
    assert window.data_as_of_date == report["previous_trading_day"]
    candidates = route.rank_rule_only_candidates(window, eligible_symbols=tuple(symbols))
    assert len(candidates) == len(symbols)
    print("T-1", window.data_as_of_date, "rankable", len(candidates))


@pytest.mark.skipif(os.getenv("GATE7_ROUTE_B") != "1", reason="local archive")
def test_existing_proof_scope_without_publishing(tmp_path):
    root = route.BASE / "clock-20261221"
    stamp = datetime.fromisoformat("2026-12-18T11:00:00+08:00")
    bundle = route.PUB / "pit_taxonomy_preopen_split_v2/2026-12-18/bundle_manifest.json"
    assert validate_daily_pit_taxonomy_bundle(
        bundle, decision_at=stamp.replace(hour=8, minute=30), now=stamp)["rule_scope_compatible"]
    split = route._read(bundle)
    symbols = route._read(root / "metadata/universe_symbols.json")
    clock = route.load_clock_manifest(root / "clock/manifest.json",
                                      now=datetime.fromisoformat("2026-12-19T12:00:00+08:00"))
    hashes = dict(bundle=route.file_sha256(bundle), witness="test-only")
    receipt = tmp_path / "fixture.json"
    route.put(receipt, dict(clock_manifest_hash=clock.manifest_hash, decision_second=stamp.isoformat(),
                            data_through="fixture", hashes=hashes, symbols_hash=route.payload_hash(symbols),
                            denominator_hash=route.payload_hash(sorted(split["symbols"])),
                            universe_hash=split["universe_hash"]))
    batch = dict(hashes=dict(hashes, decision_receipt=route.file_sha256(receipt)), expected_symbols=symbols,
                 sessions=["fixture", "test-only"])
    args = (batch, {}, clock, dict(decision_receipt=receipt), stamp)
    assert _split_matches(split, *args)
    assert not _split_matches(dict(split, symbols=symbols), *args)
    assert not _split_matches(dict(split, scores_bp=[]), *args)
    print("verified split", len(symbols), len(split["symbols"]))


def _build_isolated_reschedule_fixture(tmp_path, *, activation_day="2026-12-24", previous_day="2026-12-23",
                                       owner_id="owner:gate7:route-b:20261224",
                                       zero_weight_authorized=False, auth_ref=None):
    base_dir = tmp_path / "route_b"
    task_dir = tmp_path / "task"
    pub_root = tmp_path / "pub"
    base_dir.mkdir(parents=True, exist_ok=True)
    task_dir.mkdir(parents=True, exist_ok=True)
    pub_root.mkdir(parents=True, exist_ok=True)
    cal_payload = {
        "schema_version": "official-trading-calendar-bundle.v1",
        "days": [
            {"date": "2026-12-22", "twse": {"is_trading_day": True}, "tpex": {"is_trading_day": True}},
            {"date": previous_day, "twse": {"is_trading_day": True}, "tpex": {"is_trading_day": True}},
            {"date": activation_day, "twse": {"is_trading_day": True, "source": "twse", "source_hash": "sha256:" + "1" * 64},
             "tpex": {"is_trading_day": True, "source": "tpex", "source_hash": "sha256:" + "2" * 64}},
        ],
    }
    cal_path = tmp_path / "calendar.json"
    route.put(cal_path, cal_payload)
    cal_hash = route.payload_hash(cal_payload)
    clock_id = f"clock:prospective:{activation_day.replace('-', '')}:planned-v2"
    plan_payload = {
        "schema_version": "prospective-formal-clock-planning.v1",
        "status": "candidate_ready",
        "activation_trading_day": activation_day,
        "minimum_preparation_days": 2,
        "clock_id": clock_id,
        "calendar_bundle_hash": cal_hash,
        "generated_at": "2026-12-22T07:00:00+08:00",
        "owner_decision_timestamp": "2026-12-22T06:55:00+08:00",
        "plan_hash": "sha256:" + "3" * 64,
        "selected_calendar_evidence": {
            "date": activation_day,
            "twse": {"is_trading_day": True, "source": "twse", "source_hash": "sha256:" + "1" * 64},
            "tpex": {"is_trading_day": True, "source": "tpex", "source_hash": "sha256:" + "2" * 64},
        },
    }
    plan_path = base_dir / "plan_20261224.json"
    route.put(plan_path, plan_payload)
    plan_sha = route.file_sha256(plan_path).split(":", 1)[1]

    root = base_dir / ("clock-" + activation_day.replace("-", ""))
    for directory in (*route.TARGETS, "readiness", "clock", "metadata"):
        (root / directory).mkdir(parents=True, exist_ok=True)
    symbols = ["2317", "2330"]
    metadata = {"oof_selection_cutoff": route.CUTOFF, "input_hashes": {str(i): "sha256:" + "a" * 64 for i in range(6)}}
    cohort = dict(clock_id=clock_id, start=activation_day, status="not_collected",
                  scope="future_only", model_hash="sha256:" + route.MODEL, **route.SAFETY)
    policy = route.build_prospective_calibration_policy(
        clock_id=clock_id, policy_id=clock_id + ":calibration-plan",
        model_artifact_hash="sha256:" + route.MODEL, dataset_identity_hash=route.payload_hash(cohort))
    evaluation = dict(
        clock_id=clock_id, use="H20-ranking-control", calibration="unverified",
        horizons=[20], missing="pending", formal_credit=False,
        symbols_hash=route.payload_hash(symbols), score_configuration_hash="sha256:1a11086fb3551ba24acb58e4f880eafa49c1e49fc87187ff8e7be02999e891c4",
        selection_capacity=1, training_lineage_hash=route.payload_hash(metadata), **route.SAFETY,
    )
    universe_hash = "sha256:" + "5" * 64
    policy_hash = "sha256:" + "6" * 64
    source_policy_hash = "sha256:" + "7" * 64
    body = dict(
        schema_version="prospective-formal-simulated-portfolio-clock.v1",
        status="planned",
        mode="prospective_formal_simulation",
        decision_timezone="Asia/Taipei",
        decision_time="09:00:00",
        pit_decision_time="08:30:00",
        seed_state={"cash_bp": 10000, "kind": "cash", "position_count": 0,
                    "state_hash": "sha256:19adad702f74c024be16e77eb243ecc8b2a9e73c68251ad677e6d57f180e4532"},
        virtual_notional_minor_units=50000000,
        strategy_version="manual-rule-only-daily-rank-v1",
        policy_version="foreground-owner-bound-v1",
        policy_hash=policy_hash,
        universe_hash=universe_hash,
        source_policy_hash=source_policy_hash,
        clock_id=clock_id,
        activation_trading_day=activation_day,
        owner_decision_id=owner_id,
        owner_decision_timestamp=plan_payload["owner_decision_timestamp"],
        activation_calendar_evidence=dict(
            plan_payload["selected_calendar_evidence"]["twse"],
            date=activation_day,
            schema_version="official-trading-calendar-evidence.v1",
            reason_code="twse_holiday_schedule_open",
        ),
        real_money=False,
        broker_execution=False,
        historical_backfill_claimed=False,
        candidate_model_hash="sha256:" + route.MODEL,
        candidate_feature_manifest_hash=route.payload_hash(route.PROFILE),
        candidate_training_cutoff=route.CUTOFF + "T23:59:59+08:00",
        calibration_policy_hash=policy.policy_hash,
        evaluation_policy_hash=route.payload_hash(evaluation),
    )
    now_prep = datetime.fromisoformat("2026-12-22T07:05:00+08:00")
    manifest = route.build_clock_manifest(body)
    clock = route.validate_clock_manifest(manifest, now=now_prep)
    acceptance = dict(
        decision_id=owner_id, accepted_strategy_version="manual-rule-only-daily-rank-v1",
        accepted_policy_version="foreground-owner-bound-v1", policy_hash=policy_hash,
        universe_hash=universe_hash, score_configuration_hash="sha256:1a11086fb3551ba24acb58e4f880eafa49c1e49fc87187ff8e7be02999e891c4",
        recorded_at=plan_payload["owner_decision_timestamp"], **route.SAFETY,
    )
    files = {
        "clock/manifest.json": manifest,
        "metadata/calibration_policy.json": policy.to_dict(),
        "metadata/owner_acceptance.json": acceptance,
        "metadata/universe_symbols.json": symbols,
        "metadata/cohort.json": cohort,
        "metadata/evaluation.json": evaluation,
        "metadata/profile.json": route.PROFILE,
        "metadata/training_lineage.json": metadata,
    }
    for name, data in files.items():
        route.put(root / name, data)
    readiness = route.readiness_for(root, clock, symbols, now_prep, deferred=True)
    store_id = "store-isolated-test"
    activation = route.build_prospective_clock_activation_manifest(
        clock=clock, calibration_policy=policy, readiness_report=readiness,
        controlled_paths=dict.fromkeys(route.NAMES), controlled_store_id=store_id,
        hmac_secret_store_configured=True,
        owner_activation_id=owner_id + ":shadow",
        owner_activation_timestamp=datetime.fromisoformat(plan_payload["generated_at"]),
        now=now_prep,
    )
    route.put(root / "readiness/deferred.json", readiness)
    route.put(root / "activation.json", activation)
    config = dict(
        clock_id=clock_id, clock_manifest_hash=clock.manifest_hash,
        activation_manifest_hash=activation["manifest_hash"],
        activation_trading_day=activation_day, previous_trading_day=previous_day,
        paths=route.targets(root), state="deferred", plan_hash=plan_payload["plan_hash"],
        **route.SAFETY,
    )
    route.put(root / "switch.json", config)
    approval_path = route.write_approval_digests(
        root,
        plan_sha256=plan_sha,
        owner_id=owner_id,
        activation_trading_day=activation_day,
        clock_id=clock_id,
        gate5_status="inconclusive",
        zero_weight_shadow_authorized=zero_weight_authorized,
        authorization_ref=auth_ref,
    )
    spec_payload = {
        "schema_version": route.SCHEDULE_SPEC_SCHEMA,
        "plan_path": str(plan_path),
        "plan_sha256": plan_sha,
        "calendar_path": str(cal_path),
        "base_dir": str(base_dir),
        "task_dir": str(task_dir),
        "owner_id": owner_id,
        "approval_digests_path": str(approval_path),
        "require_explicit_zero_weight_auth": True,
    }
    spec_path = base_dir / "schedule_spec_20261224.json"
    route.put(spec_path, spec_payload)
    return dict(
        root=root, task_dir=task_dir, pub_root=pub_root, spec_path=spec_path,
        spec=route.load_schedule_spec(spec_path), config=root / "switch.json",
        approval_path=approval_path, clock=clock, symbols=symbols, store_id=store_id,
    )


def test_versioned_reschedule_spec_and_approval_digests(tmp_path, monkeypatch):
    fx = _build_isolated_reschedule_fixture(tmp_path)
    monkeypatch.setattr(route, "resolve_controlled_store_id", lambda: fx["store_id"])
    monkeypatch.setattr(route, "_require_running", lambda task, act: None)
    monkeypatch.setattr(route, "_previous_official_trading_day", lambda cal, day: date(2026, 12, 23))
    now_prep = datetime.fromisoformat("2026-12-22T07:10:00+08:00")

    report = route.inspect(fx["config"], now=now_prep, spec=fx["spec"], pub_root=fx["pub_root"])
    assert report["status"] == "ready_for_future_activation"
    assert report["activation_trading_day"] == "2026-12-24"
    assert report["owner_id"] == "owner:gate7:route-b:20261224"
    assert report["zero_weight_shadow_authorized"] is False

    # 重排 spec 自行關閉旗標也不能在 08:20 進入產生流程。
    from dataclasses import replace

    bypass_spec = replace(fx["spec"], require_explicit_zero_weight_auth=False)
    monkeypatch.setattr(route, "cold_load", lambda: pytest.fail("未核准就開始載入模型"))
    with pytest.raises(ValueError, match="explicit named Owner authorization"):
        route.produce(
            fx["config"], spec=bypass_spec, pub_root=fx["pub_root"],
            now_fn=lambda: datetime.fromisoformat("2026-12-24T08:20:00+08:00"),
        )

    # 未取得具名零權重核准時，strict 模式必須阻擋。
    now_day = datetime.fromisoformat("2026-12-24T09:00:05+08:00")
    with pytest.raises(ValueError, match="explicit named Owner authorization"):
        route.inspect(fx["config"], now=now_day, strict=True, spec=fx["spec"], pub_root=fx["pub_root"])

    # 禁止重用舊版 12/19 owner_id。
    bad_owner_spec = route.RouteBScheduleSpec(
        plan_path=fx["spec"].plan_path, plan_sha256=fx["spec"].plan_sha256,
        calendar_path=fx["spec"].calendar_path, base_dir=fx["spec"].base_dir,
        task_dir=fx["spec"].task_dir, owner_id=route.LEGACY_OWNER_ID,
        approval_digests_path=fx["spec"].approval_digests_path,
    )
    with pytest.raises(ValueError, match="must not reuse legacy owner_id"):
        route.inspect(fx["config"], now=now_prep, spec=bad_owner_spec, pub_root=fx["pub_root"])

    # 竄改 switch.json 必須被獨立核准 digest 攔截。
    tampered = route._read(fx["config"])
    tampered["state"] = "tampered"
    fx["config"].write_text(route.canonical_json(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="pin mismatch: switch.json"):
        route.inspect(fx["config"], now=now_prep, spec=fx["spec"], pub_root=fx["pub_root"])


@pytest.fixture
def preserve_route_b_source_environment(monkeypatch):
    """將 produce 直接變更的 process 環境還原到測試前狀態。"""
    for name in (
        "PIT_TAXONOMY_SOURCE_CONFIG",
        "FORMAL_DAILY_MARKET_DB",
        "FORMAL_DAILY_CALENDAR_CACHE_ROOT",
    ):
        previous = os.environ.get(name)
        monkeypatch.setenv(name, previous if previous is not None else "")
        if previous is None:
            os.environ.pop(name)


def test_full_isolated_route_b_rehearsal_0820_to_strict_readiness(
    tmp_path, monkeypatch, preserve_route_b_source_environment,
):
    fx = _build_isolated_reschedule_fixture(
        tmp_path, zero_weight_authorized=True, auth_ref="owner:archie:gate7:zero-weight:20261224",
    )
    timeline: list[str] = []
    current_clock = [datetime.fromisoformat("2026-12-24T08:20:00+08:00")]

    def fake_now():
        return current_clock[0]

    def fake_wait_until(boundary):
        timeline.append(f"wait:{boundary.strftime('%H:%M:%S')}")
        current_clock[0] = boundary
        return boundary

    bundle_path = fx["pub_root"] / "pit_taxonomy_preopen_split_v2" / "2026-12-24" / "bundle_manifest.json"
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    route.put(bundle_path, {
        "universe_hash": fx["clock"].payload["universe_hash"],
        "universe_hash_symbols": sorted(fx["symbols"]),
        "symbols": sorted(fx["symbols"]),
    })
    witness_path = fx["task_dir"] / "preopen_witness.json"
    route.put(witness_path, {"witness": "ok"})

    monkeypatch.setattr(route, "resolve_controlled_store_id", lambda: fx["store_id"])
    monkeypatch.setattr(route, "_require_running", lambda task, act: None)
    monkeypatch.setattr(route, "_previous_official_trading_day", lambda cal, day: date(2026, 12, 23))
    monkeypatch.setattr(route, "cold_load", lambda: timeline.append("cold_load"))
    monkeypatch.setattr(route, "wait_until", fake_wait_until)
    monkeypatch.setattr(route, "witness_preopen", lambda pub, task: (timeline.append("witness_0826"), witness_path)[1])
    monkeypatch.setattr(route, "_witness", lambda task, files, rec, cutoff, obs: timeline.append(f"verify_witness:{cutoff.strftime('%H:%M')}"))
    monkeypatch.setattr(route, "prepare_pit_inputs", lambda pub, stg, obs: {"pit_ready": True})
    monkeypatch.setattr(route, "rank_rule_only_candidates", lambda win, eligible_symbols: list(eligible_symbols))
    monkeypatch.setattr(route, "_universe_hash", lambda cands: fx["clock"].payload["universe_hash"])
    monkeypatch.setattr(route, "_verify_history", lambda *a, **kw: timeline.append("verify_history"))

    # Mock preopen config proof inside produce
    import scripts.scheduled.run_pit_sector_membership_preopen_capture as preopen_mod
    import data_module.pit_taxonomy_source_producer as pit_src_mod
    monkeypatch.setattr(preopen_mod, "_ensure_live_split_source_config_proof", lambda **kw: timeline.append("config_proof"))
    monkeypatch.setattr(pit_src_mod, "load_pit_taxonomy_source_config", lambda bounded_read=True: {"ok": True})

    def fake_run_activation_once(**kwargs):
        class _Win:
            data_as_of_date = "2026-12-23"
            source_hash = "sha256:" + "8" * 64
        current_clock[0] = datetime.fromisoformat("2026-12-24T08:59:50+08:00")
        tick = kwargs["preopen_boundary"](_Win())
        timeline.append(f"decision:{tick.strftime('%H:%M:%S')}")
        # 寫入三份受控 producer 假收據供 strict readiness 驗證
        rule_path = fx["root"] / "rule_champion_history" / "manifest.json"
        route.put(rule_path, {
            "score_configuration_hash": "sha256:1a11086fb3551ba24acb58e4f880eafa49c1e49fc87187ff8e7be02999e891c4",
            "selection_capacity": 1,
            "universe_hash": fx["clock"].payload["universe_hash"],
            "strategy_version": "manual-rule-only-daily-rank-v1",
            "policy_version": "foreground-owner-bound-v1",
        })
        current_clock[0] = datetime.fromisoformat("2026-12-24T09:00:05+08:00")

    monkeypatch.setattr(route, "run_activation_once", fake_run_activation_once)
    monkeypatch.setattr(
        route,
        "readiness_for",
        lambda root, clock, symbols, now, *, deferred: {"status": "ready", "inputs": [{"ok": True}]},
    )

    result = route.produce(
        fx["config"],
        spec=fx["spec"],
        market_db=tmp_path / "dummy_market.db",
        pub_root=fx["pub_root"],
        now_fn=fake_now,
    )
    assert result["status"] == "ready"
    assert result["strict_ready"] is True
    assert result["zero_weight_shadow_authorized"] is True
    assert result["production_blend_alpha_bp"] == 0
    assert result["broker_order_allowed"] is False
    assert result["promotion_eligible"] is False
    assert timeline[:6] == [
        "cold_load",
        "wait:08:26:00",
        "config_proof",
        "witness_0826",
        "wait:08:30:00",
        "verify_witness:08:30",
    ]
    assert "wait:09:00:00" in timeline
    assert "decision:09:00:00" in timeline
    assert "verify_history" in timeline
    assert (fx["root"] / "readiness/decision.json").is_file()
