"""同批隔離接線。外部 clock、簽章、PIT 三個邊界以替身提供，另跑各自契約。"""
from datetime import datetime
import json
import os
from types import SimpleNamespace

import pytest

from data_module import gate7_shadow_adapter as adapter
from data_module.prospective_formal_clock_activation import (
    ProspectiveClockActivation, build_daily_capture_activation_record,
)
from ml_module import gate7_frozen_hgb as frozen


@pytest.fixture
def batch(tmp_path, monkeypatch):
    decision = "2026-08-17T08:30:00+08:00"
    now = datetime.fromisoformat(decision)
    digest = "sha256:" + "a" * 64
    names = adapter.CAPTURE_INPUT_TO_ENV
    activation = ProspectiveClockActivation(payload={
        "clock_id": "clock:prospective:h20", "clock_manifest_hash": digest, "universe_hash": digest,
        "activation_trading_day": "2026-08-17", "decision_time": "08:30:00",
        "owner_activation_id": "owner-activation:test", "controlled_store_id": "controlled-store:test",
        "controlled_paths": {env: {"deferred": True} for env in names.values()},
    }, activation_manifest_hash="sha256:" + "b" * 64)
    start = build_daily_capture_activation_record(
        activation=activation, capture_date="2026-08-17", decision_timestamp=decision,
        started_at=decision, now=now)
    clock = SimpleNamespace(
        payload={"decision_time": "08:30:00", "candidate_feature_manifest_hash": adapter.payload_hash(frozen.PROFILE)},
        candidate_training_cutoff=datetime.fromisoformat("2024-12-31T16:00:00+08:00"),
        candidate_model_hash="sha256:" + frozen.MODEL, manifest_hash=digest)
    paths, hashes = {}, {}

    def put(name, value):
        path = tmp_path / name
        path.write_text(json.dumps(value), encoding="utf-8")
        paths[name] = str(path)
        hashes[name] = adapter.file_sha256(path)

    for key in ("clock", "policy", "activation", "activation_readiness", "ledger", "rule", "pit"):
        put(key, {})
    put("daily_start", start)
    put("rule", {"universe_hash": digest})
    paths["publication_root"] = str(tmp_path)
    symbols = [str(i) for i in range(1000, 1300)]
    put("bundle", {"capture_date": "2026-08-17", "symbols": symbols, "universe_hash": digest})
    put("features", dict(features=frozen.FEATURES, symbols=symbols,
        rows=[[i] * 10 + [None] * 8 + [i] * 4 + [1] * 4 for i in range(300)],
        available_at=decision, data_through="2026-08-14", decision_timestamp=decision,
        pit_sha256=hashes["pit"]))
    report = dict(status="ready", clock_manifest_hash=digest, calibration_policy_hash=digest,
                  readiness_hash=digest, inputs=[
                      dict(input=name, state="ready", file_hash=hashes[key])
                      for name, key in zip(names, ("ledger", "rule", "pit"))])
    frame = adapter._read(tmp_path / "features")
    put("feature_sources", dict(profile=frozen.PROFILE, ranked_universe=symbols,
        pit_sha256=hashes["pit"], clock_manifest_hash=digest, decision_timestamp=decision,
        records=[dict(symbol=s, data_through="2026-08-14", available_at=decision,
                      features=dict(zip(frozen.FEATURES, row))) for s, row in zip(symbols, frame["rows"])]))
    proof = dict(completion_receipt_sha256=digest, verified_at="2026-08-17T08:22:00+08:00")
    environment = dict(status="ready_for_owner_activation", formal_paths={
        env: dict(path=str((tmp_path / name).resolve()), file_hash=hashes[name])
        for env, name in zip(names.values(), ("ledger", "rule", "pit"))})
    for func, value in [
        ("load_clock_manifest_for_capture", clock),
        ("load_prospective_calibration_policy", SimpleNamespace(policy_hash=digest)),
        ("validate_prospective_clock_activation_manifest", activation),
        ("build_prospective_capture_readiness_report", report),
        ("build_prospective_activation_environment_preflight", environment),
        ("_verify_history", None), ("load_pit_taxonomy_source_config", {}),
        ("_witness", proof),
    ]:
        monkeypatch.setattr(adapter, func, lambda *args, result=value, **kwargs: result)
    data = dict(paths=paths, hashes=hashes, expected_symbols=symbols,
                sessions=["2026-08-14", "2026-08-17"], clock_manifest_hash=digest,
                completion_receipt_sha256=digest, available_at=dict.fromkeys(adapter.KEYS, decision))

    def capture():
        path = tmp_path / "batch.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return adapter.capture_batch(path, adapter.file_sha256(path), tmp_path, now=now)
    return capture, data, report, proof


@pytest.mark.parametrize("fault", ["late", "gap", "deferred", "partial", "hash", "clock", "revision"])
def test_fail_closed(batch, fault, tmp_path):
    capture, data, report, proof = batch
    if fault == "late":
        data["available_at"][adapter.KEYS[0]] = "2026-08-17T08:30:01+08:00"
    elif fault == "gap":
        data["sessions"][0] = "2026-08-13"
    elif fault == "deferred":
        report["status"] = "ready_for_future_activation"
    elif fault == "partial":
        proof["completion_receipt_sha256"] = None
    elif fault == "hash":
        (tmp_path / "pit").write_bytes(b"changed")
    elif fault == "revision":
        path = tmp_path / "feature_sources"
        source = adapter._read(path)
        source["records"][299]["available_at"] = "2026-08-17T08:30:01+08:00"
        path.write_text(json.dumps(source), encoding="utf-8")
        data["hashes"]["feature_sources"] = adapter.file_sha256(path)
    else:
        data["clock_manifest_hash"] = "other"
    with pytest.raises(ValueError):
        capture()
    assert not (tmp_path / "isolated_shadow_observations").exists()


def test_frozen_rehearsal(batch, monkeypatch):
    if not os.getenv("GATE7_FROZEN"):
        monkeypatch.setattr(adapter, "infer", lambda frame: {"scores": dict.fromkeys(frame["symbols"], "1")})
    capture, *_ = batch
    path = capture()
    raw = path.read_bytes()
    record = json.loads(raw)
    assert record["formal_credit"] is False
    for key, value in record["derived_evidence"].items():
        assert adapter.payload_hash(value) == record["staged_observation"][key]
    inference = record["derived_evidence"]["inference_artifact_hash"]
    assert len(inference["scores"]) == 300
    if os.getenv("GATE7_FROZEN"):
        assert inference["parity_rows"] == 512 and inference["max_abs_error"] == 0
        assert inference["promotion_eligible"] is False
        print(frozen.MODEL, "512x26 parity=0", adapter.payload_hash(inference))
    with pytest.raises(FileExistsError):
        capture()
    assert path.read_bytes() == raw


def test_before_deserialization(tmp_path):
    path = tmp_path / "model.joblib"
    path.write_bytes(b"untrusted")
    with pytest.raises(ValueError, match="identity"):
        frozen._pinned(path, frozen.MODEL)
    with pytest.raises(ValueError, match="column order"):
        frozen.infer({"symbols": [], "features": frozen.FEATURES[::-1]})


def test_daily_start_and_stop_are_isolated(batch, tmp_path, monkeypatch):
    capture, data, *_ = batch
    del data["paths"]["daily_start"]
    monkeypatch.setattr(adapter, "infer", lambda frame: {"formal_credit": False})
    path = capture()
    raw = path.read_bytes()
    lineage = json.loads(raw)["derived_evidence"]["source_lineage_hash"]
    assert lineage["daily_start"]["elapsed_day_credit"] == 0
    adapter.stop_activation(tmp_path, "sha256:" + "b" * 64)
    with pytest.raises(ValueError, match="activation stopped"):
        capture()
    assert path.read_bytes() == raw


def test_signed_rule_and_ledger_boundaries(tmp_path, monkeypatch):
    import sqlite3
    from datetime import date
    import test_prospective_rule_champion_publisher as publisher

    monkeypatch.setenv(publisher._KEY_ENV, publisher._TEST_KEY)
    monkeypatch.setenv(publisher._STORE_ENV, publisher._TEST_STORE_ID)
    _, clock = publisher._clock(tmp_path)
    decision = datetime.fromisoformat("2026-08-17T08:30:00+08:00")
    records = [publisher._artifact(snapshot_id="decision:20260817:" + symbol,
               decision_timestamp=decision.isoformat(), rank=i, symbol=symbol)
               for i, symbol in enumerate(("2330", "2317"), 1)]
    result = publisher.publish_prospective_rule_history(
        **publisher._publish_kwargs(tmp_path, clock, publisher._repository(*records)))
    rule = adapter._read(result.manifest_path)
    db = tmp_path / "chain.sqlite"
    conn = sqlite3.connect(db)
    try:
        conn.execute("CREATE TABLE transitions(decision_date TEXT, previous_trading_day TEXT)")
        conn.execute("INSERT INTO transitions VALUES ('2026-08-17', '2026-08-14')")
        conn.commit()
    finally:
        conn.close()
    ledger = dict(sqlite_path=str(db), sqlite_file_hash=adapter.file_sha256(db))
    activation = ProspectiveClockActivation(
        payload=dict(activation_trading_day="2026-08-17", controlled_store_id=publisher._TEST_STORE_ID),
        activation_manifest_hash="sha256:" + "a" * 64)
    days = [date(2026, 8, 14), decision.date()]
    adapter._verify_history(ledger, rule, activation, days, decision)
    with pytest.raises(ValueError, match="ledger gap"):
        adapter._verify_history(ledger, rule, activation, [date(2026, 8, 13), days[1]], decision)
    rule["snapshots"][0]["decision_rows"][0]["rule_score_bp"] += 1
    with pytest.raises(ValueError, match="attestation"):
        adapter._verify_history(ledger, rule, activation, days, decision)


def test_preopen_witness_postcutoff_readback(tmp_path, monkeypatch):
    import test_pit_taxonomy_source_config_proof as fixture

    repo, root, path, config, files = fixture._synthetic_candidate(tmp_path, monkeypatch, True)
    times = iter(datetime(2026, 10, 1, 8, m, tzinfo=fixture.TAIPEI) for m in (10, 11))
    result = fixture.producer.materialize_existing_split_source_config_proof(
        publication_root=root, bundle_manifest_path=path, source_config_path=files["config_path"],
        repository_root=repo, materialized_at=fixture.STARTED_AT, now_provider=lambda: next(times))

    class Preopen(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 10, 1, 8, 20, tzinfo=tz)

    monkeypatch.setattr(adapter, "datetime", Preopen)
    monkeypatch.setattr(adapter, "REPO", repo)
    monkeypatch.setattr(adapter, "load_pit_taxonomy_source_config", lambda **kw: config)
    monkeypatch.setattr(adapter, "validate_daily_pit_taxonomy_bundle",
                        fixture.producer.validate_daily_pit_taxonomy_bundle)
    witness = adapter.witness_preopen(root, tmp_path)
    hashes = dict(witness=adapter.file_sha256(witness), bundle=adapter.file_sha256(path))
    pit = datetime(2026, 10, 1, 8, 30, tzinfo=fixture.TAIPEI)
    args = (tmp_path, {"bundle": path}, {"hashes": hashes}, pit, pit)
    assert adapter._witness(*args)["formal_credit"] is False
    from pathlib import Path
    (Path(result["source_config_proof_root"]) / "completion_receipt.json").write_bytes(b"changed")
    with pytest.raises(ValueError, match="witness mismatch"):
        adapter._witness(*args)
