"""Route B 的 create-only 隔離 clock 與啟動日受控預檢。"""
import argparse
from datetime import date, datetime, time
import json
import os
from pathlib import Path
import sys
import tempfile
from time import sleep

from data_module.gate7_shadow_adapter import _read, _require_running, _verify_history, witness_preopen, _witness
from data_module.gate7_activation_pit import prepare_pit_inputs
from development_module.manual_rule_only_decision import rank_rule_only_candidates, _universe_hash
from data_module.prospective_activation_environment import (
    build_prospective_activation_environment_preflight, resolve_controlled_store_id,
)
from data_module.prospective_calibration_policy import (
    build_prospective_calibration_policy, load_prospective_calibration_policy,
)
from data_module.prospective_capture_readiness import build_prospective_capture_readiness_report
from data_module.prospective_formal_clock import (
    TAIPEI_TIMEZONE as TZ, build_clock_manifest, canonical_json, file_sha256,
    load_clock_manifest, load_clock_manifest_for_capture, payload_hash, validate_clock_manifest,
)
from data_module.prospective_formal_clock_activation import (
    CONTROLLED_PATH_ENV_NAMES as NAMES, build_prospective_clock_activation_manifest,
    validate_prospective_clock_activation_manifest,
)
from data_module.rule_champion_snapshot_service import load_verified_rule_champion_snapshot_history
from development_module.prospective_rule_only_decision import _load_owner_acceptance
from ml_module.gate7_frozen_hgb import CUTOFF, MODEL, PROFILE, ROOT as MODEL_ROOT, cold_load
from scripts.run_prospective_formal_activation_once import _previous_official_trading_day, run_activation_once

REPO = Path(__file__).resolve().parents[1]
TASK = (REPO / "output/tasks/gate7-closure-20261218").resolve()
BASE = TASK / "route-b"
PUB = (REPO / "output/formal_daily_publications").resolve()
MARKET = Path("F:/Min/Python/Project/FA_Data/sqlite/twstock.db")
RULE = PUB / "rule_source/clock-20261218-machine-v2-262b677eb2ae-1a3d810fecda"
CALENDAR = REPO / "output/formal_daily_publications/calendar_candidate_archive/2026-12-04/2db8c30e436eff5e-3edcf4ce1915e1c5/calendar_2026-12-02_2026-12-31.json"
SAFETY = dict(production_blend_alpha_bp=0, broker_order_allowed=False,
              promotion_eligible=False, formal_oos_allowed=False)
TARGETS = ("portfolio_ledger", "rule_champion_history", "pit_sector_membership")
PLAN = "ce717487d91a43a47358c87e74559e01d2e9bc7f1d9c71df1646d58cbec4456b"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def pinned(path, digest):
    require(file_sha256(path) == "sha256:" + digest, f"pin mismatch: {path.name}")
    return _read(path)


def put(path, value):
    content = canonical_json(value).encode()
    if path.exists():
        require(path.read_bytes() == content, f"immutable conflict: {path.name}")
        return
    with path.open("xb") as stream:
        stream.write(content)


def targets(root):
    return {name: str(root / directory / "manifest.json")
            for name, directory in zip(NAMES, TARGETS, strict=True)}


def plan_inputs():
    plan = pinned(BASE / "plan.json", PLAN)
    day = date.fromisoformat(plan["activation_trading_day"])
    require(plan["status"] == "candidate_ready" and plan["minimum_preparation_days"] >= 2,
            "future plan required")
    require(payload_hash(_read(CALENDAR)) == plan["calendar_bundle_hash"], "calendar drift")
    previous = _previous_official_trading_day(CALENDAR, day)
    return plan, day, previous


def prepare():
    now = datetime.now(TZ)
    plan, day, previous = plan_inputs()
    require((day - now.date()).days >= 2, "full preparation day required")
    root = BASE / ("clock-" + day.strftime("%Y%m%d"))
    require(root.resolve() == root, "unexpected clock link")
    prior = pinned(RULE / "clock/manifest.json",
                   "d6a14bbfc0e06a8b3548a248966e66ac1f50015755c137ef501b685e765183cf")
    symbols = pinned(RULE / "metadata/universe_symbols.json",
                     "7ac58ebb80f6589192ed2bd2eaa44d013a1ed23d3f01ffca39f5ef37cb328bbd")
    source = PUB / "rule_history/2026-12-18/manifest.json"
    pinned(source, "5e2ecfc7e34301a794786e708269d84e3719ac42230fb1c9abb5e5c7bd4444a7")
    snapshot = load_verified_rule_champion_snapshot_history(source).snapshots[-1]
    require(snapshot.selection_capacity == 1 and snapshot.universe_hash == prior["universe_hash"]
            and snapshot.policy_version == prior["policy_version"]
            and snapshot.strategy_version == prior["strategy_version"], "frozen Rule mismatch")
    metadata = pinned(MODEL_ROOT / "run_metadata.json",
                      "4d389e9d6ea85dc9e3a543de6d384f89d3479c2f8187248962a4710e009cc08c")
    require(metadata["oof_selection_cutoff"] == CUTOFF and len(metadata["input_hashes"]) == 6,
            "training metadata mismatch")
    cold_load()
    env = build_prospective_activation_environment_preflight()
    store = resolve_controlled_store_id()
    require(store and env["hmac_secret_store"]["configured"], "controlled store unavailable")
    clock_id = plan["clock_id"]
    cohort = dict(clock_id=clock_id, start=day.isoformat(), status="not_collected",
                  scope="future_only", model_hash="sha256:" + MODEL, **SAFETY)
    policy = build_prospective_calibration_policy(
        clock_id=clock_id, policy_id=clock_id + ":calibration-plan",
        model_artifact_hash="sha256:" + MODEL, dataset_identity_hash=payload_hash(cohort))
    evaluation = dict(clock_id=clock_id, use="H20-ranking-control", calibration="unverified",
                      horizons=[20], missing="pending", formal_credit=False,
                      symbols_hash=payload_hash(symbols), score_configuration_hash=snapshot.score_configuration_hash,
                      selection_capacity=1, training_lineage_hash=payload_hash(metadata), **SAFETY)
    identity = {k: prior[k] for k in (
        "schema_version", "status", "mode", "decision_timezone", "decision_time",
        "pit_decision_time", "seed_state", "virtual_notional_minor_units", "strategy_version",
        "policy_version", "policy_hash", "universe_hash", "source_policy_hash")}
    owner_id = "owner:gate7:route-b:20261219"
    calendar = dict(plan["selected_calendar_evidence"]["twse"], date=day.isoformat(),
                    schema_version="official-trading-calendar-evidence.v1",
                    reason_code="twse_holiday_schedule_open")
    body = dict(**identity, clock_id=clock_id, activation_trading_day=day.isoformat(),
                owner_decision_id=owner_id, owner_decision_timestamp=plan["owner_decision_timestamp"],
                activation_calendar_evidence=calendar, real_money=False, broker_execution=False,
                historical_backfill_claimed=False, candidate_model_hash="sha256:" + MODEL,
                candidate_feature_manifest_hash=payload_hash(PROFILE),
                candidate_training_cutoff=CUTOFF + "T23:59:59+08:00",
                calibration_policy_hash=policy.policy_hash, evaluation_policy_hash=payload_hash(evaluation))
    manifest = build_clock_manifest(body)
    clock = validate_clock_manifest(manifest, now=now)
    acceptance = dict(decision_id=owner_id, accepted_strategy_version=snapshot.strategy_version,
                      accepted_policy_version=snapshot.policy_version, policy_hash=prior["policy_hash"],
                      universe_hash=snapshot.universe_hash, score_configuration_hash=snapshot.score_configuration_hash,
                      recorded_at=plan["owner_decision_timestamp"], **SAFETY)
    for directory in (*TARGETS, "readiness", "clock", "metadata"):
        (root / directory).mkdir(parents=True, exist_ok=True)
    files = {"clock/manifest.json": manifest, "metadata/calibration_policy.json": policy.to_dict(),
             "metadata/owner_acceptance.json": acceptance, "metadata/universe_symbols.json": symbols,
             "metadata/cohort.json": cohort, "metadata/evaluation.json": evaluation,
             "metadata/profile.json": PROFILE, "metadata/training_lineage.json": metadata}
    for name, data in files.items():
        put(root / name, data)
    _load_owner_acceptance(root / "metadata/owner_acceptance.json", clock)
    readiness = readiness_for(root, clock, symbols, now, deferred=True)
    activation = build_prospective_clock_activation_manifest(
        clock=clock, calibration_policy=policy, readiness_report=readiness,
        controlled_paths=dict.fromkeys(NAMES), controlled_store_id=store,
        hmac_secret_store_configured=env["hmac_secret_store"]["configured"],
        owner_activation_id=owner_id + ":shadow", owner_activation_timestamp=datetime.fromisoformat(
            plan["generated_at"]), now=now)
    put(root / "readiness/deferred.json", readiness)
    put(root / "activation.json", activation)
    config = dict(clock_id=clock_id, clock_manifest_hash=clock.manifest_hash,
                  activation_manifest_hash=activation["manifest_hash"], activation_trading_day=day.isoformat(),
                  previous_trading_day=previous.isoformat(), paths=targets(root),
                  state="deferred", plan_hash=plan["plan_hash"], **SAFETY)
    put(root / "switch.json", config)
    return inspect(root / "switch.json", now=now)


def readiness_for(root, clock, symbols, now, *, deferred):
    day = clock.activation_trading_day if deferred else now.astimezone(TZ).date()
    ledger, rule, pit = (None, None, None) if deferred else tuple(map(Path, targets(root).values()))
    return build_prospective_capture_readiness_report(
        clock_manifest_path=root / "clock/manifest.json",
        calibration_policy_path=root / "metadata/calibration_policy.json",
        decision_timestamp=f"{day}T{clock.payload['decision_time']}+08:00",
        pit_decision_timestamp=f"{day}T{clock.payload['pit_decision_time']}+08:00",
        expected_symbols=symbols, now=now, active_clock=not deferred, defer_until_activation=deferred,
        portfolio_ledger_manifest_path=ledger, rule_history_path=rule, pit_sector_membership_path=pit)


def inspect(config_path, *, now, strict=False):
    plan, day, previous = plan_inputs()
    root = BASE / ("clock-" + day.strftime("%Y%m%d"))
    require(config_path.resolve(strict=True) == root / "switch.json", "unregistered switch configuration")
    cfg = pinned(config_path, "088c468f2339a4c8cb7bd0e6bc449ecdc8dbfb09e923f3c10cddd2301806d39e")
    pinned(root / "metadata/owner_acceptance.json",
           "6f58785a3baa05896d9e8421992fdda6d16af6a450466b52d39533dba667ae4b")
    for name in (*TARGETS, "clock", "metadata", "readiness"):
        directory = root / name
        require(directory.resolve(strict=True) == directory and directory.is_dir(), "redirected clock directory")
    for path in (*map(Path, targets(root).values()), root / ".activation_staging"):
        require(path.resolve() == path, "redirected producer path")
    require(cfg["paths"] == targets(root) and cfg["plan_hash"] == plan["plan_hash"]
            and cfg["activation_trading_day"] == day.isoformat()
            and cfg["previous_trading_day"] == previous.isoformat()
            and all(cfg[k] == v for k, v in SAFETY.items()), "invalid controlled paths or safety flags")
    active = now.astimezone(TZ).date() >= day
    loader = load_clock_manifest_for_capture if active else load_clock_manifest
    clock = loader(root / "clock/manifest.json", now=now)
    policy = load_prospective_calibration_policy(root / "metadata/calibration_policy.json")
    readiness = _read(root / "readiness/deferred.json")
    activation = validate_prospective_clock_activation_manifest(
        _read(root / "activation.json"), clock=clock, calibration_policy=policy,
        readiness_report=readiness, now=now)
    _require_running(TASK, activation)
    symbols = _read(root / "metadata/universe_symbols.json")
    evaluation = _read(root / "metadata/evaluation.json")
    require(clock.clock_id == plan["clock_id"] == cfg["clock_id"]
            and clock.activation_trading_day == day and cfg["clock_manifest_hash"] == clock.manifest_hash
            and activation.activation_manifest_hash == cfg["activation_manifest_hash"]
            and clock.candidate_model_hash == "sha256:" + MODEL
            and clock.candidate_training_cutoff.astimezone(TZ).date().isoformat() == CUTOFF
            and clock.payload["candidate_feature_manifest_hash"] == payload_hash(PROFILE)
            and _read(root / "metadata/profile.json") == PROFILE
            and payload_hash(evaluation) == clock.payload["evaluation_policy_hash"]
            and payload_hash(_read(root / "metadata/training_lineage.json")) == evaluation["training_lineage_hash"]
            and payload_hash(symbols) == evaluation["symbols_hash"]
            and payload_hash(_read(root / "metadata/cohort.json")) == policy.payload["dataset_identity_hash"]
            and resolve_controlled_store_id() == activation.payload["controlled_store_id"],
            "clock or frozen identities changed")
    _load_owner_acceptance(root / "metadata/owner_acceptance.json", clock)
    if strict:
        require(now.astimezone(TZ).date() == day, "switch requires the natural activation date")
        receipt = _read(root / "readiness/decision.json")
        moment = datetime.combine(day, time(9), TZ)
        require(receipt["clock_manifest_hash"] == clock.manifest_hash
                and receipt["data_through"] == previous.isoformat()
                and receipt["symbols_hash"] == evaluation["symbols_hash"]
                and datetime.fromisoformat(receipt["prepared_at"]) < moment
                and datetime.fromisoformat(receipt["observed_at"]).replace(microsecond=0) == moment
                and moment <= now and all(receipt[k] == v for k, v in SAFETY.items()),
                "natural decision receipt required")
        _witness(TASK, {"bundle": PUB / "pit_taxonomy_preopen_split_v2" / str(day) / "bundle_manifest.json"},
                 receipt, datetime.combine(day, time(8, 30), TZ), now)
        readiness = readiness_for(root, clock, symbols, now, deferred=False)
        require(readiness["status"] == "ready", "strict readiness requires all three controlled producers")
        rule = _read(Path(cfg["paths"][NAMES[1]]))
        require(rule["score_configuration_hash"] == evaluation["score_configuration_hash"]
                and rule["selection_capacity"] == 1 and rule["universe_hash"] == clock.payload["universe_hash"]
                and rule["strategy_version"] == clock.payload["strategy_version"]
                and rule["policy_version"] == clock.payload["policy_version"], "Rule configuration drift")
        decision = datetime.combine(day, time.fromisoformat(clock.payload["decision_time"]), TZ)
        _verify_history(readiness["inputs"][0], rule, activation, [previous, day], decision)
    status = "strict_required" if active and not strict else readiness["status"]
    return dict(status=status, clock_id=clock.clock_id, clock_manifest_hash=clock.manifest_hash,
                activation_trading_day=day.isoformat(), previous_trading_day=previous.isoformat(),
                manifest_sha256=file_sha256(root / "clock/manifest.json"),
                activation_manifest_hash=activation.activation_manifest_hash,
                strict_ready=strict, formal_credit=False, **SAFETY)


def wait_until(boundary):
    while True:
        current = datetime.now(TZ)
        remaining = (boundary - current).total_seconds()
        if remaining <= 0:
            return current
        sleep(min(5, remaining))


def decision_tick(boundary, receipt, evidence):
    prepared = datetime.now(TZ)
    require(prepared < boundary, "missed preparation deadline")
    actual = wait_until(boundary)
    require(actual.replace(microsecond=0) == boundary, "missed decision second")
    put(receipt, dict(evidence, prepared_at=prepared.isoformat(), observed_at=actual.isoformat(),
                      decision_second=boundary.isoformat(), **SAFETY))
    return actual.replace(microsecond=0)


def produce(config):
    now = datetime.now(TZ)
    report = inspect(config, now=now)
    day = date.fromisoformat(report["activation_trading_day"])
    require(now.date() == day and time(8, 10) <= now.time() < time(8, 30),
            "start on activation day between 08:10 and 08:30 Taipei only")
    root = config.resolve().parent
    cold_load()
    cutoff = datetime.combine(day, time(8, 30), TZ)
    boundary = datetime.combine(day, time(9), TZ)
    bundle = PUB / "pit_taxonomy_preopen_split_v2" / day.isoformat() / "bundle_manifest.json"
    # 只在這次啟動子程序內指定既有 scheduler 使用的來源。
    from scripts.scheduled.run_pit_sector_membership_preopen_capture import _ensure_live_split_source_config_proof
    from data_module.pit_taxonomy_source_producer import (
        PIT_TAXONOMY_LIVE_CONFIG_SOURCE_RELATIVE_PATH, load_pit_taxonomy_source_config,
    )
    source = REPO / PIT_TAXONOMY_LIVE_CONFIG_SOURCE_RELATIVE_PATH
    os.environ["PIT_TAXONOMY_SOURCE_CONFIG"] = str(source)
    os.environ["FORMAL_DAILY_MARKET_DB"] = str(MARKET)
    os.environ["FORMAL_DAILY_CALENDAR_CACHE_ROOT"] = str(REPO / "output/paper_execution_eod_replay/calendar_cache")
    wait_until(datetime.combine(day, time(8, 26), TZ))
    require(datetime.now(TZ) < cutoff, "missed preopen cutoff")
    _ensure_live_split_source_config_proof(
        publication_root=PUB, bundle_path=bundle, config=load_pit_taxonomy_source_config(bounded_read=True),
        config_path=source, observed=datetime.now(TZ))
    witness = witness_preopen(PUB, TASK)
    hashes = dict(bundle=file_sha256(bundle), witness=file_sha256(witness))
    observed = wait_until(cutoff)
    _witness(TASK, {"bundle": bundle}, {"hashes": hashes}, cutoff, observed)
    split = _read(bundle)
    metadata = root / "metadata"
    symbols = _read(metadata / "universe_symbols.json")
    require(sorted(split["universe_hash_symbols"]) == symbols, "preopen Rule membership mismatch")
    staging = Path(tempfile.mkdtemp(dir=root, prefix="pit-"))
    pit = prepare_pit_inputs(PUB, staging, datetime.now(TZ))

    def freeze(window):
        candidates = rank_rule_only_candidates(window, eligible_symbols=tuple(symbols))
        require(len(candidates) == len(symbols) and _universe_hash(candidates) == split["universe_hash"],
                "T-1 Rule rank differs from preopen proof")
        require(file_sha256(bundle) == hashes["bundle"], "split changed after witness")
        inspect(config, now=datetime.now(TZ))
        return decision_tick(boundary, root / "readiness/decision.json", dict(
            clock_manifest_hash=report["clock_manifest_hash"], hashes=hashes,
            data_through=window.data_as_of_date, window_hash=window.source_hash,
            universe_hash=split["universe_hash"], symbols_hash=payload_hash(symbols),
            denominator_hash=payload_hash(sorted(split["symbols"]))))

    run_activation_once(
        output_root=root, development_output_root=Path(tempfile.mkdtemp()) / "technical_analysis_development_output",
        market_db=MARKET,
        calibration_policy=metadata / "calibration_policy.json", clock_manifest=root / "clock/manifest.json",
        universe_symbols=metadata / "universe_symbols.json", owner_acceptance=metadata / "owner_acceptance.json",
        calendar_evidence=CALENDAR, preopen_boundary=freeze, **pit)
    return inspect(config, now=datetime.now(TZ), strict=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--check-inputs", type=Path)
    mode.add_argument("--inspect", type=Path)
    mode.add_argument("--produce", type=Path)
    args = parser.parse_args()
    try:
        if args.prepare:
            result = prepare()
        elif args.produce:
            result = produce(args.produce)
        else:
            result = inspect(args.check_inputs or args.inspect, now=datetime.now(TZ), strict=bool(args.check_inputs))
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
