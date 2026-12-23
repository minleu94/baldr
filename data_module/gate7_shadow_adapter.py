"""具名 H20 排名隔離接線。從受控批次重驗 PFS-06/07，永不啟動 clock。"""
from contextlib import closing
from datetime import date, datetime, time
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from data_module.pit_taxonomy_source_producer import (
    load_pit_taxonomy_source_config, read_existing_split_source_config_proof,
    _source_config_proof_cache_path, validate_daily_pit_taxonomy_bundle,
)
from data_module.prospective_calibration_policy import load_prospective_calibration_policy
from data_module.prospective_activation_environment import build_prospective_activation_environment_preflight
from data_module.prospective_capture_readiness import build_prospective_capture_readiness_report
from data_module.prospective_formal_clock import (
    TAIPEI_TIMEZONE, canonical_json, file_sha256, load_clock_manifest_for_capture, payload_hash,
)
from data_module.prospective_formal_clock_activation import (
    CAPTURE_INPUT_TO_ENV, build_daily_capture_activation_record, validate_daily_capture_activation_record,
    validate_prospective_clock_activation_manifest,
)
from data_module.prospective_shadow_observation_producer import IsolatedShadowObservationStore
from data_module.rule_champion_snapshot_service import _runtime_attestation_config, _snapshot_from_manifest
from ml_module.gate7_frozen_hgb import CUTOFF, MODEL, PROFILE, infer

REPO = Path(__file__).resolve().parents[1]
KEYS = ("portfolio_transition_hash", "rule_snapshot_hash", "pit_publication_hash")


def _digest(raw: bytes) -> str:
    return "sha256:" + sha256(raw).hexdigest()


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON keys")
    return result


def _read(path: Path):
    return json.loads(path.read_bytes(), object_pairs_hook=_unique)


def _at(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("timezone required")
    return stamp.astimezone(TAIPEI_TIMEZONE)


def stop_activation(sandbox: Path, activation_hash: str) -> Path:
    """只停止該版隔離 adapter 的後續決策，保留所有原件及後到結算。"""
    import re
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", activation_hash):
        raise ValueError("invalid activation hash")
    store = IsolatedShadowObservationStore(sandbox)
    return store._publish(store.root / "stopped" / (activation_hash[7:] + ".json"), {
        "activation_manifest_hash": activation_hash, "formal_credit": False,
        "stopped_at": datetime.now(TAIPEI_TIMEZONE).isoformat()})


def _require_running(sandbox, activation):
    marker = (IsolatedShadowObservationStore(sandbox).root / "stopped"
              / (activation.activation_manifest_hash[7:] + ".json"))
    if marker.exists():
        raise ValueError("activation stopped")


def _verify_history(ledger, rule, activation, sessions, decision):
    sqlite = Path(ledger["sqlite_path"])
    with closing(sqlite3.connect(sqlite.as_uri() + "?mode=ro", uri=True)) as conn:
        chain = conn.execute("SELECT decision_date, previous_trading_day FROM transitions "
                             "ORDER BY decision_date").fetchall()
    expected = [(b.isoformat(), a.isoformat()) for a, b in zip(sessions, sessions[1:])
                if b >= activation.activation_trading_day]
    if (not expected or expected[0][0] != activation.payload["activation_trading_day"]
            or chain != expected or file_sha256(sqlite) != ledger["sqlite_file_hash"]):
        raise ValueError("ledger gap or T-1 mismatch")
    key, store = _runtime_attestation_config()
    if store != activation.payload["controlled_store_id"] or rule["registered_store_id"] != store:
        raise ValueError("Rule store mismatch")
    if rule["decision_dates"] != [d for d, _ in chain] or len(rule["snapshots"]) != len(chain):
        raise ValueError("Rule coverage mismatch")
    for (day, _), row in zip(chain, rule["snapshots"]):
        snapshot = _snapshot_from_manifest(row, key=key, expected_store_id=store)
        if (_at(snapshot.decision_timestamp) != datetime.combine(date.fromisoformat(day),
                decision.time(), TAIPEI_TIMEZONE) or any(row[k] != rule[k] for k in (
                    "strategy_version", "policy_version", "universe_hash",
                    "score_configuration_hash", "selection_capacity"))):
            raise ValueError("Rule identity or time mismatch")


def _proof_files(bundle, config_hash):
    root = _source_config_proof_cache_path(
        REPO, capture_date=date.fromisoformat(bundle["capture_date"]),
        attempt_id=bundle["capture_attempt_binding"]["attempt_id"],
        source_config_sha256=config_hash)
    names = {"config_proof.json", "completion_receipt.json", "source_config.json"}
    if {p.name for p in root.iterdir()} != names:
        raise ValueError("partial proof")
    return {name: file_sha256(root / name) for name in names}


def witness_preopen(publication_root: Path, sandbox: Path) -> Path:
    """08:30 前只讀既有完整 proof。決策階段只核見證及原件，不重用過期設定。"""
    now = datetime.now(TAIPEI_TIMEZONE)
    day = now.date().isoformat()
    path = publication_root / "pit_taxonomy_preopen_split_v2" / day / "bundle_manifest.json"
    digest = file_sha256(path)
    proof = read_existing_split_source_config_proof(
        publication_root=publication_root, bundle_manifest_path=path, repository_root=REPO,
        current_config=load_pit_taxonomy_source_config(bounded_read=True), now=now)
    bundle = _read(path)
    config_hash = proof["source_config_canonical_sha256"]
    files = _proof_files(bundle, config_hash)
    stamp = datetime.now(TAIPEI_TIMEZONE)
    if (stamp.date() != now.date() or stamp.time() >= time(8, 30) or digest != file_sha256(path)
            or bundle["rule_scope_compatible"] is not True
            or files["source_config.json"] != proof["source_config_raw_sha256"]):
        raise ValueError("late or changed split proof")
    body = dict(bundle_hash=digest, config_hash=config_hash, files=files,
                verified_at=stamp.isoformat(), formal_credit=False,
                completion_receipt_sha256=proof["completion_receipt_sha256"])
    store = IsolatedShadowObservationStore(sandbox)
    return store._publish(store.root / "preopen" / (day + ".json"), body)


def _witness(sandbox, paths, batch, pit, now):
    path = IsolatedShadowObservationStore(sandbox).root / "preopen" / (pit.date().isoformat() + ".json")
    raw = path.read_bytes()
    proof = json.loads(raw, object_pairs_hook=_unique)
    stamp = _at(proof["verified_at"])
    bundle = _read(paths["bundle"])
    if (_digest(raw) != batch["hashes"]["witness"] or proof["formal_credit"] is not False
            or proof["bundle_hash"] != batch["hashes"]["bundle"]
            or stamp.date() != pit.date() or stamp.time() >= time(8, 30) or stamp > pit
            or proof["files"] != _proof_files(bundle, proof["config_hash"])):
        raise ValueError("preopen witness mismatch")
    validated = validate_daily_pit_taxonomy_bundle(paths["bundle"], decision_at=pit, now=now)
    if validated.get("rule_scope_compatible") is not True:
        raise ValueError("split scope mismatch")
    return proof


def _validate_feature_sources(paths, batch, frame, decision):
    raw = paths["feature_sources"].read_bytes()
    source = json.loads(raw, object_pairs_hook=_unique)
    if (_digest(raw) != batch["hashes"]["feature_sources"]
            or source["profile"] != PROFILE or source["ranked_universe"] != frame["symbols"]
            or source["pit_sha256"] != frame["pit_sha256"]
            or source["clock_manifest_hash"] != batch["clock_manifest_hash"]
            or source["decision_timestamp"] != decision.isoformat()):
        raise ValueError("feature custody mismatch")
    for symbol, values, row in zip(frame["symbols"], frame["rows"], source["records"], strict=True):
        if (row["symbol"] != symbol or row["data_through"] != frame["data_through"]
                or _at(row["available_at"]) > _at(frame["available_at"])
                or row["features"] != dict(zip(PROFILE["features"], values, strict=True))):
            raise ValueError("unbound feature row or late revision")


def _split_matches(split, batch, rule, clock, paths, decision):
    # 此 Clock 凍結 Rule 名單。每日排名與全市場分母另由當日 T-1 見證綁定。
    if clock.manifest_hash != "sha256:28d918e5fef6b273eee96d400d0e0d1f1329d59ab180a8926e5ef0bfe242d16a":
        return (sorted(split["symbols"]) == sorted(batch["expected_symbols"])
                and split["universe_hash"] == rule["universe_hash"])
    receipt = paths["decision_receipt"]
    record = _read(receipt)
    symbols = sorted(split["universe_hash_symbols"])
    return (file_sha256(receipt) == batch["hashes"]["decision_receipt"]
            and record["clock_manifest_hash"] == clock.manifest_hash
            and record["decision_second"] == decision.isoformat()
            and record["data_through"] == batch["sessions"][-2]
            and record["hashes"]["bundle"] == batch["hashes"]["bundle"]
            and record["hashes"]["witness"] == batch["hashes"]["witness"]
            and record["denominator_hash"] == payload_hash(sorted(split["symbols"]))
            and record["symbols_hash"] == payload_hash(symbols)
            == "sha256:df04ffaf61639742f2db587fc51d4e21b61ff248bb1ffe38436b78e9686dc2f8"
            and symbols == sorted(batch["expected_symbols"])
            and record["universe_hash"] == split["universe_hash"] == payload_hash({
                "schema_version": "manual-rule-only-universe.v1",
                "symbols": split["universe_hash_symbols"], "scores_bp": split["scores_bp"]}))


def capture_batch(batch_path: Path, expected_sha256: str, sandbox: Path, *, now: datetime) -> Path:
    """批次雜湊來自獨立受控交接。原件均唯讀，輸出只進隔離 store。"""
    raw = batch_path.read_bytes()
    if _digest(raw) != expected_sha256:
        raise ValueError("batch digest mismatch")
    batch = json.loads(raw, object_pairs_hook=_unique)
    paths = {key: Path(path).resolve(strict=True) for key, path in batch["paths"].items()}
    clock = load_clock_manifest_for_capture(paths["clock"], now=now)
    policy = load_prospective_calibration_policy(paths["policy"])
    activation = validate_prospective_clock_activation_manifest(
        _read(paths["activation"]), clock=clock, calibration_policy=policy,
        readiness_report=_read(paths["activation_readiness"]), now=now)
    _require_running(sandbox, activation)
    if "daily_start" in paths:
        start = _read(paths["daily_start"])
    else:
        today = now.astimezone(TAIPEI_TIMEZONE).date()
        decision_time_raw = activation.payload["decision_time"]
        if not isinstance(decision_time_raw, str):
            raise TypeError("decision_time must be str")
        boundary = datetime.combine(today, time.fromisoformat(decision_time_raw),
                                    TAIPEI_TIMEZONE)
        start = build_daily_capture_activation_record(
            activation=activation, capture_date=today.isoformat(),
            decision_timestamp=boundary.isoformat(), started_at=now, now=now)
    validate_daily_capture_activation_record(start, activation=activation, now=now)
    decision = _at(start["decision_timestamp"])
    pit_time_raw = clock.payload.get("pit_decision_time", clock.payload["decision_time"])
    if not isinstance(pit_time_raw, str):
        raise TypeError("pit_decision_time must be str")
    pit = datetime.combine(decision.date(), time.fromisoformat(pit_time_raw), TAIPEI_TIMEZONE)
    if (clock.candidate_model_hash != "sha256:" + MODEL
            or clock.candidate_training_cutoff.astimezone(TAIPEI_TIMEZONE).date().isoformat() != CUTOFF
            or clock.payload["candidate_feature_manifest_hash"] != payload_hash(PROFILE)
            or clock.manifest_hash != batch["clock_manifest_hash"]
            or decision.date() != now.astimezone(TAIPEI_TIMEZONE).date()):
        raise ValueError("frozen candidate or capture date mismatch")
    sessions = [date.fromisoformat(s) for s in batch["sessions"]]
    if len(sessions) < 2 or sessions != sorted(set(sessions)) or sessions[-1] != decision.date():
        raise ValueError("invalid trading calendar")
    report = build_prospective_capture_readiness_report(
        clock_manifest_path=paths["clock"], calibration_policy_path=paths["policy"],
        decision_timestamp=decision.isoformat(), pit_decision_timestamp=pit.isoformat(),
        expected_symbols=batch["expected_symbols"], now=now, active_clock=True,
        portfolio_ledger_manifest_path=paths["ledger"], rule_history_path=paths["rule"],
        pit_sector_membership_path=paths["pit"])
    if (report["status"] != "ready" or report["clock_manifest_hash"] != clock.manifest_hash
            or report["calibration_policy_hash"] != policy.policy_hash):
        raise ValueError("strict readiness failed")
    environment = build_prospective_activation_environment_preflight()
    if environment["status"] != "ready_for_owner_activation":
        raise ValueError("controlled environment incomplete")
    report_inputs = report["inputs"]
    controlled_paths = activation.payload["controlled_paths"]
    formal_paths = environment["formal_paths"]
    if (
        not isinstance(report_inputs, list)
        or not isinstance(controlled_paths, dict)
        or not isinstance(formal_paths, dict)
    ):
        raise TypeError("readiness inputs or controlled paths malformed")
    artifacts = {}
    for name, key, item in zip(("ledger", "rule", "pit"), KEYS, report_inputs, strict=True):
        env = CAPTURE_INPUT_TO_ENV[item["input"]]
        binding = controlled_paths[env]
        controlled = formal_paths[env]
        content = paths[name].read_bytes()
        if (item["state"] != "ready" or _digest(content) != item["file_hash"]
                or item["file_hash"] != batch["hashes"][name]
                or controlled["path"] != str(paths[name]) or controlled["file_hash"] != item["file_hash"]
                or (not binding.get("deferred") and binding["path"] != str(paths[name]))):
            raise ValueError("controlled source mismatch")
        artifacts[key] = content
    rule = json.loads(artifacts[KEYS[1]])
    _verify_history(report_inputs[0], rule, activation, sessions, decision)
    proof = _witness(sandbox, paths, batch, pit, now)
    bundle = paths["bundle"].read_bytes()
    split = json.loads(bundle)
    if (_digest(bundle) != batch["hashes"]["bundle"]
            or split["capture_date"] != decision.date().isoformat()
            or not _split_matches(split, batch, rule, clock, paths, decision)
            or rule["universe_hash"] != activation.payload["universe_hash"]
            or proof["completion_receipt_sha256"] != batch["completion_receipt_sha256"]
            or _at(proof["verified_at"]) > pit):
        raise ValueError("split proof mismatch or late materialization")
    frame_raw = paths["features"].read_bytes()
    if _digest(frame_raw) != batch["hashes"]["features"]:
        raise ValueError("feature digest mismatch")
    frame = json.loads(frame_raw, object_pairs_hook=_unique)
    _validate_feature_sources(paths, batch, frame, decision)
    if (frame["data_through"] != sessions[-2].isoformat()
            or frame["decision_timestamp"] != decision.isoformat()
            or frame["pit_sha256"] != batch["hashes"]["pit"]
            or not set(frame["symbols"]).issubset(batch["expected_symbols"])):
        raise ValueError("feature T-1 or PIT mismatch")
    stamps = {k: _at(batch["available_at"][k]) for k in KEYS}
    stamps["inference_artifact_hash"] = _at(frame["available_at"])
    if (stamps[KEYS[2]] > pit or stamps[KEYS[2]] < _at(proof["verified_at"])
            or stamps[KEYS[1]] != decision or max(stamps.values()) > decision):
        raise ValueError("source after cutoff or incorrect Rule clock")
    stamps["source_lineage_hash"] = max(stamps.values())
    inference = infer(frame)
    lineage = {"batch_hash": expected_sha256, "readiness_hash": report["readiness_hash"],
               "daily_start": start,
               "completion_receipt_sha256": proof["completion_receipt_sha256"],
               "feature_hash": batch["hashes"]["features"], "formal_credit": False}
    artifacts["inference_artifact_hash"] = canonical_json(inference).encode()
    artifacts["source_lineage_hash"] = canonical_json(lineage).encode()
    store = IsolatedShadowObservationStore(sandbox)
    _require_running(sandbox, activation)
    return store.capture_bound_decision(
        activation=activation, daily_start=start, now=now, trading_days=sessions,
        input_state_date=sessions[-2], artifacts=artifacts, source_input_available_at=stamps,
        expected_artifact_hashes={k: _digest(v) for k, v in artifacts.items()},
        derived_evidence={"inference_artifact_hash": inference, "source_lineage_hash": lineage})
