"""Route B 的 create-only 隔離 clock 與啟動日受控預檢。"""
import argparse
from dataclasses import dataclass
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
LEGACY_ACTIVATION_DAY = date(2026, 12, 21)
LEGACY_OWNER_ID = "owner:gate7:route-b:20261219"
LEGACY_SWITCH_SHA256 = "088c468f2339a4c8cb7bd0e6bc449ecdc8dbfb09e923f3c10cddd2301806d39e"
LEGACY_OWNER_ACCEPTANCE_SHA256 = "6f58785a3baa05896d9e8421992fdda6d16af6a450466b52d39533dba667ae4b"
SCHEDULE_SPEC_SCHEMA = "gate7-route-b-schedule-spec.v1"
APPROVAL_DIGESTS_SCHEMA = "gate7-route-b-approval-digests.v1"


@dataclass(frozen=True)
class RouteBScheduleSpec:
    """版本化、create-only 的 Route B 排程與獨立核准規格。"""

    plan_path: Path
    plan_sha256: str
    calendar_path: Path
    base_dir: Path
    task_dir: Path
    owner_id: str
    approval_digests_path: Path | None = None
    approved_switch_sha256: str | None = None
    approved_owner_acceptance_sha256: str | None = None
    require_explicit_zero_weight_auth: bool = False
    schema_version: str = SCHEDULE_SPEC_SCHEMA


def _normalize_digest(digest: str) -> str:
    value = str(digest).strip().lower()
    if value.startswith("sha256:"):
        value = value.split(":", 1)[1]
    require(len(value) == 64 and all(ch in "0123456789abcdef" for ch in value), "invalid sha256 digest")
    return value


def default_legacy_spec() -> RouteBScheduleSpec:
    """保留 2026-12-21 原始收據的唯讀相容設定。"""
    return RouteBScheduleSpec(
        plan_path=BASE / "plan.json",
        plan_sha256=PLAN,
        calendar_path=CALENDAR,
        base_dir=BASE,
        task_dir=TASK,
        owner_id=LEGACY_OWNER_ID,
        approved_switch_sha256=LEGACY_SWITCH_SHA256,
        approved_owner_acceptance_sha256=LEGACY_OWNER_ACCEPTANCE_SHA256,
        require_explicit_zero_weight_auth=False,
    )


def _resolve_spec_path(raw: str | Path, *, anchor: Path) -> Path:
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate.resolve()
    from_anchor = (anchor / candidate).resolve()
    if from_anchor.exists():
        return from_anchor
    return (REPO / candidate).resolve()


def load_schedule_spec(spec_path: Path) -> RouteBScheduleSpec:
    """從獨立版本化 spec JSON 載入 Route B 重排規格。"""
    resolved = spec_path.resolve(strict=True)
    payload = _read(resolved)
    require(payload.get("schema_version") == SCHEDULE_SPEC_SCHEMA, "unsupported schedule spec schema")
    anchor = resolved.parent
    approval_raw = payload.get("approval_digests_path")
    approval_path = _resolve_spec_path(approval_raw, anchor=anchor) if approval_raw else None
    switch_digest = payload.get("approved_switch_sha256")
    owner_digest = payload.get("approved_owner_acceptance_sha256")
    return RouteBScheduleSpec(
        plan_path=_resolve_spec_path(payload["plan_path"], anchor=anchor),
        plan_sha256=_normalize_digest(payload["plan_sha256"]),
        calendar_path=_resolve_spec_path(payload["calendar_path"], anchor=anchor),
        base_dir=_resolve_spec_path(payload["base_dir"], anchor=anchor),
        task_dir=_resolve_spec_path(payload["task_dir"], anchor=anchor),
        owner_id=str(payload["owner_id"]).strip(),
        approval_digests_path=approval_path,
        approved_switch_sha256=_normalize_digest(switch_digest) if switch_digest else None,
        approved_owner_acceptance_sha256=_normalize_digest(owner_digest) if owner_digest else None,
        require_explicit_zero_weight_auth=bool(payload.get("require_explicit_zero_weight_auth", True)),
    )


def write_approval_digests(
    root: Path,
    *,
    plan_sha256: str,
    owner_id: str,
    activation_trading_day: str,
    clock_id: str,
    gate5_status: str = "inconclusive",
    zero_weight_shadow_authorized: bool = False,
    authorization_ref: str | None = None,
    output_path: Path | None = None,
) -> Path:
    """建立 create-only 獨立核准 digest 檔案，供重排日期綁定 switch 與 owner_acceptance。"""
    switch_path = root / "switch.json"
    owner_acceptance_path = root / "metadata/owner_acceptance.json"
    require(switch_path.is_file() and owner_acceptance_path.is_file(), "switch and owner_acceptance required")
    target = output_path or (root / "approval_digests.json")
    payload = dict(
        schema_version=APPROVAL_DIGESTS_SCHEMA,
        clock_id=clock_id,
        activation_trading_day=activation_trading_day,
        owner_id=owner_id,
        plan_sha256="sha256:" + _normalize_digest(plan_sha256),
        switch_sha256=file_sha256(switch_path),
        owner_acceptance_sha256=file_sha256(owner_acceptance_path),
        gate5_status=gate5_status,
        zero_weight_shadow_authorized=bool(zero_weight_shadow_authorized),
        authorization_ref=authorization_ref,
        **SAFETY,
    )
    put(target, payload)
    return target


def _resolve_approved_digests(
    spec: RouteBScheduleSpec,
    *,
    plan: dict,
    day: date,
    strict: bool,
) -> tuple[str, str, dict | None]:
    if spec.approval_digests_path is not None:
        approval_path = spec.approval_digests_path.resolve(strict=True)
        approval = _read(approval_path)
        require(approval.get("schema_version") == APPROVAL_DIGESTS_SCHEMA, "invalid approval_digests schema")
        require(approval.get("clock_id") == plan["clock_id"], "approval clock_id mismatch")
        require(approval.get("activation_trading_day") == day.isoformat(), "approval activation day mismatch")
        require(approval.get("owner_id") == spec.owner_id, "approval owner_id mismatch")
        require(approval.get("plan_sha256") == "sha256:" + _normalize_digest(spec.plan_sha256),
                "approval plan_sha256 mismatch")
        require(all(approval.get(k) == v for k, v in SAFETY.items()), "approval safety flags mismatch")
        if strict and (day != LEGACY_ACTIVATION_DAY or spec.require_explicit_zero_weight_auth):
            require(approval.get("zero_weight_shadow_authorized") is True
                    and bool(str(approval.get("authorization_ref") or "").strip()),
                    "explicit named Owner authorization required for zero-weight Shadow")
        return (
            _normalize_digest(approval["switch_sha256"]),
            _normalize_digest(approval["owner_acceptance_sha256"]),
            approval,
        )
    if spec.approved_switch_sha256 is None or spec.approved_owner_acceptance_sha256 is None:
        raise ValueError("missing approved digest binding")
    if strict and (day != LEGACY_ACTIVATION_DAY or spec.require_explicit_zero_weight_auth):
        raise ValueError("explicit named Owner authorization required for zero-weight Shadow")
    return (
        _normalize_digest(spec.approved_switch_sha256),
        _normalize_digest(spec.approved_owner_acceptance_sha256),
        None,
    )


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def pinned(path, digest):
    require(file_sha256(path) == "sha256:" + _normalize_digest(digest), f"pin mismatch: {path.name}")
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


def plan_inputs(spec: RouteBScheduleSpec | None = None):
    active_spec = spec or default_legacy_spec()
    plan = pinned(active_spec.plan_path, active_spec.plan_sha256)
    day = date.fromisoformat(plan["activation_trading_day"])
    require(plan["status"] == "candidate_ready" and plan["minimum_preparation_days"] >= 2,
            "future plan required")
    require(payload_hash(_read(active_spec.calendar_path)) == plan["calendar_bundle_hash"], "calendar drift")
    previous = _previous_official_trading_day(active_spec.calendar_path, day)
    return plan, day, previous


def prepare(*, spec: RouteBScheduleSpec | None = None, now: datetime | None = None,
            write_candidate_approval: bool = False):
    active_spec = spec or default_legacy_spec()
    current_now = now or datetime.now(TZ)
    plan, day, previous = plan_inputs(active_spec)
    require((day - current_now.date()).days >= 2, "full preparation day required")
    owner_id = active_spec.owner_id.strip()
    require(bool(owner_id), "owner_id required")
    if day != LEGACY_ACTIVATION_DAY:
        require(owner_id != LEGACY_OWNER_ID, "rescheduled clock must not reuse legacy owner_id")
    root = active_spec.base_dir / ("clock-" + day.strftime("%Y%m%d"))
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
    hmac_store = env.get("hmac_secret_store")
    hmac_configured = bool(isinstance(hmac_store, dict) and hmac_store.get("configured"))
    store = resolve_controlled_store_id()
    if not store or not hmac_configured:
        raise ValueError("controlled store unavailable")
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
    clock = validate_clock_manifest(manifest, now=current_now)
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
    readiness = readiness_for(root, clock, symbols, current_now, deferred=True)
    activation = build_prospective_clock_activation_manifest(
        clock=clock, calibration_policy=policy, readiness_report=readiness,
        controlled_paths=dict.fromkeys(NAMES), controlled_store_id=store,
        hmac_secret_store_configured=hmac_configured,
        owner_activation_id=owner_id + ":shadow", owner_activation_timestamp=datetime.fromisoformat(
            plan["generated_at"]), now=current_now)
    put(root / "readiness/deferred.json", readiness)
    put(root / "activation.json", activation)
    config = dict(clock_id=clock_id, clock_manifest_hash=clock.manifest_hash,
                  activation_manifest_hash=activation["manifest_hash"], activation_trading_day=day.isoformat(),
                  previous_trading_day=previous.isoformat(), paths=targets(root),
                  state="deferred", plan_hash=plan["plan_hash"], **SAFETY)
    put(root / "switch.json", config)
    inspect_spec = active_spec
    if write_candidate_approval:
        approval_path = write_approval_digests(
            root,
            plan_sha256=active_spec.plan_sha256,
            owner_id=owner_id,
            activation_trading_day=day.isoformat(),
            clock_id=clock_id,
            gate5_status="inconclusive",
            zero_weight_shadow_authorized=False,
            authorization_ref=None,
            output_path=active_spec.approval_digests_path,
        )
        inspect_spec = RouteBScheduleSpec(
            plan_path=active_spec.plan_path,
            plan_sha256=active_spec.plan_sha256,
            calendar_path=active_spec.calendar_path,
            base_dir=active_spec.base_dir,
            task_dir=active_spec.task_dir,
            owner_id=owner_id,
            approval_digests_path=approval_path,
            require_explicit_zero_weight_auth=active_spec.require_explicit_zero_weight_auth,
        )
    return inspect(root / "switch.json", now=current_now, spec=inspect_spec)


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


def inspect(config_path, *, now, strict=False, require_launch_approval=False,
            spec: RouteBScheduleSpec | None = None,
            pub_root: Path | None = None):
    active_spec = spec or default_legacy_spec()
    active_pub = pub_root or PUB
    plan, day, previous = plan_inputs(active_spec)
    if day != LEGACY_ACTIVATION_DAY:
        require(active_spec.owner_id != LEGACY_OWNER_ID, "rescheduled clock must not reuse legacy owner_id")
    root = active_spec.base_dir / ("clock-" + day.strftime("%Y%m%d"))
    require(config_path.resolve(strict=True) == root / "switch.json", "unregistered switch configuration")
    expected_switch_sha, expected_owner_sha, approval = _resolve_approved_digests(
        active_spec, plan=plan, day=day, strict=strict or require_launch_approval,
    )
    cfg = pinned(config_path, expected_switch_sha)
    pinned(root / "metadata/owner_acceptance.json", expected_owner_sha)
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
    _require_running(active_spec.task_dir, activation)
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
        _witness(active_spec.task_dir,
                 {"bundle": active_pub / "pit_taxonomy_preopen_split_v2" / str(day) / "bundle_manifest.json"},
                 receipt, datetime.combine(day, time(8, 30), TZ), now)
        readiness = readiness_for(root, clock, symbols, now, deferred=False)
        require(readiness["status"] == "ready", "strict readiness requires all three controlled producers")
        rule = _read(Path(cfg["paths"][NAMES[1]]))
        require(rule["score_configuration_hash"] == evaluation["score_configuration_hash"]
                and rule["selection_capacity"] == 1 and rule["universe_hash"] == clock.payload["universe_hash"]
                and rule["strategy_version"] == clock.payload["strategy_version"]
                and rule["policy_version"] == clock.payload["policy_version"], "Rule configuration drift")
        decision = datetime.combine(day, time.fromisoformat(str(clock.payload["decision_time"])), TZ)
        _verify_history(readiness["inputs"][0], rule, activation, [previous, day], decision)
    status = "strict_required" if active and not strict else readiness["status"]
    return dict(status=status, clock_id=clock.clock_id, clock_manifest_hash=clock.manifest_hash,
                activation_trading_day=day.isoformat(), previous_trading_day=previous.isoformat(),
                manifest_sha256=file_sha256(root / "clock/manifest.json"),
                activation_manifest_hash=activation.activation_manifest_hash,
                owner_id=active_spec.owner_id,
                zero_weight_shadow_authorized=(bool(approval.get("zero_weight_shadow_authorized")) if approval else None),
                strict_ready=strict, formal_credit=False, **SAFETY)


def wait_until(boundary):
    while True:
        current = datetime.now(TZ)
        remaining = (boundary - current).total_seconds()
        if remaining <= 0:
            return current
        sleep(min(5, remaining))


def decision_tick(boundary, receipt, evidence, *, now_fn=None):
    prepared = (now_fn() if now_fn else datetime.now(TZ))
    require(prepared < boundary, "missed preparation deadline")
    actual = wait_until(boundary)
    require(actual.replace(microsecond=0) == boundary, "missed decision second")
    put(receipt, dict(evidence, prepared_at=prepared.isoformat(), observed_at=actual.isoformat(),
                      decision_second=boundary.isoformat(), **SAFETY))
    return actual.replace(microsecond=0)


def produce(config, *, spec: RouteBScheduleSpec | None = None, market_db: Path | None = None,
            pub_root: Path | None = None, now_fn=None):
    active_spec = spec or default_legacy_spec()
    active_market = market_db or MARKET
    active_pub = pub_root or PUB
    clock_now = now_fn or (lambda: datetime.now(TZ))
    now = clock_now()
    report = inspect(config, now=now, require_launch_approval=True,
                     spec=active_spec, pub_root=active_pub)
    day = date.fromisoformat(report["activation_trading_day"])
    require(now.date() == day and time(8, 10) <= now.time() < time(8, 30),
            "start on activation day between 08:10 and 08:30 Taipei only")
    root = config.resolve().parent
    cold_load()
    cutoff = datetime.combine(day, time(8, 30), TZ)
    boundary = datetime.combine(day, time(9), TZ)
    bundle = active_pub / "pit_taxonomy_preopen_split_v2" / day.isoformat() / "bundle_manifest.json"
    # 只在這次啟動子程序內指定既有 scheduler 使用的來源。
    from scripts.scheduled.run_pit_sector_membership_preopen_capture import _ensure_live_split_source_config_proof
    from data_module.pit_taxonomy_source_producer import (
        PIT_TAXONOMY_LIVE_CONFIG_SOURCE_RELATIVE_PATH, load_pit_taxonomy_source_config,
    )
    source = REPO / PIT_TAXONOMY_LIVE_CONFIG_SOURCE_RELATIVE_PATH
    os.environ["PIT_TAXONOMY_SOURCE_CONFIG"] = str(source)
    os.environ["FORMAL_DAILY_MARKET_DB"] = str(active_market)
    os.environ["FORMAL_DAILY_CALENDAR_CACHE_ROOT"] = str(REPO / "output/paper_execution_eod_replay/calendar_cache")
    wait_until(datetime.combine(day, time(8, 26), TZ))
    require(clock_now() < cutoff, "missed preopen cutoff")
    _ensure_live_split_source_config_proof(
        publication_root=active_pub, bundle_path=bundle, config=load_pit_taxonomy_source_config(bounded_read=True),
        config_path=source, observed=clock_now())
    witness = witness_preopen(active_pub, active_spec.task_dir)
    hashes = dict(bundle=file_sha256(bundle), witness=file_sha256(witness))
    observed = wait_until(cutoff)
    _witness(active_spec.task_dir, {"bundle": bundle}, {"hashes": hashes}, cutoff, observed)
    split = _read(bundle)
    metadata = root / "metadata"
    symbols = _read(metadata / "universe_symbols.json")
    require(sorted(split["universe_hash_symbols"]) == symbols, "preopen Rule membership mismatch")
    staging = Path(tempfile.mkdtemp(dir=root, prefix="pit-"))
    pit = prepare_pit_inputs(active_pub, staging, clock_now())

    def freeze(window):
        candidates = rank_rule_only_candidates(window, eligible_symbols=tuple(symbols))
        require(len(candidates) == len(symbols) and _universe_hash(candidates) == split["universe_hash"],
                "T-1 Rule rank differs from preopen proof")
        require(file_sha256(bundle) == hashes["bundle"], "split changed after witness")
        inspect(config, now=clock_now(), spec=active_spec, pub_root=active_pub)
        return decision_tick(boundary, root / "readiness/decision.json", dict(
            clock_manifest_hash=report["clock_manifest_hash"], hashes=hashes,
            data_through=window.data_as_of_date, window_hash=window.source_hash,
            universe_hash=split["universe_hash"], symbols_hash=payload_hash(symbols),
            denominator_hash=payload_hash(sorted(split["symbols"]))), now_fn=clock_now)

    run_activation_once(
        output_root=root, development_output_root=Path(tempfile.mkdtemp()) / "technical_analysis_development_output",
        market_db=active_market,
        calibration_policy=metadata / "calibration_policy.json", clock_manifest=root / "clock/manifest.json",
        universe_symbols=metadata / "universe_symbols.json", owner_acceptance=metadata / "owner_acceptance.json",
        calendar_evidence=active_spec.calendar_path, preopen_boundary=freeze, **pit)  # type: ignore[arg-type]
    return inspect(config, now=clock_now(), strict=True, spec=active_spec, pub_root=active_pub)


def _spec_from_args(args) -> RouteBScheduleSpec | None:
    if args.spec:
        return load_schedule_spec(args.spec)
    if any((args.plan, args.plan_sha256, args.calendar, args.base_dir, args.task_dir,
            args.owner_id, args.approval_digests)):
        require(args.plan and args.plan_sha256 and args.calendar and args.owner_id,
                "rescheduled CLI requires --plan, --plan-sha256, --calendar, and --owner-id")
        return RouteBScheduleSpec(
            plan_path=args.plan.resolve(),
            plan_sha256=_normalize_digest(args.plan_sha256),
            calendar_path=args.calendar.resolve(),
            base_dir=(args.base_dir or BASE).resolve(),
            task_dir=(args.task_dir or TASK).resolve(),
            owner_id=args.owner_id.strip(),
            approval_digests_path=args.approval_digests.resolve() if args.approval_digests else None,
            require_explicit_zero_weight_auth=bool(args.require_zero_weight_auth),
        )
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--check-inputs", type=Path)
    mode.add_argument("--inspect", type=Path)
    mode.add_argument("--produce", type=Path)
    parser.add_argument("--spec", type=Path, help="版本化 Route B 重排規格 JSON")
    parser.add_argument("--plan", type=Path, help="版本化 plan.json 路徑")
    parser.add_argument("--plan-sha256", type=str, help="plan.json SHA-256")
    parser.add_argument("--calendar", type=Path, help="官方雙市場日曆 bundle JSON 路徑")
    parser.add_argument("--base-dir", type=Path, help="clock-<YYYYMMDD> 上層目錄")
    parser.add_argument("--task-dir", type=Path, help="task 目錄（含 preopen witness）")
    parser.add_argument("--owner-id", type=str, help="具名 Owner 決策識別碼")
    parser.add_argument("--approval-digests", type=Path, help="獨立核准 digest JSON 路徑")
    parser.add_argument("--write-candidate-approval", action="store_true",
                        help="於 --prepare 建立未簽核的候選 approval_digests.json")
    parser.add_argument("--require-zero-weight-auth", action="store_true",
                        help="strict 驗收時強制要求零權重 Shadow 具名核准")
    args = parser.parse_args()
    try:
        spec = _spec_from_args(args)
        if args.prepare:
            result = prepare(spec=spec, write_candidate_approval=args.write_candidate_approval)
        elif args.produce:
            result = produce(args.produce, spec=spec)
        else:
            result = inspect(args.check_inputs or args.inspect, now=datetime.now(TZ),
                             strict=bool(args.check_inputs), spec=spec)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
