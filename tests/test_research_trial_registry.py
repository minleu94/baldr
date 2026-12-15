import json

import pytest

import ml_module.research_trial_registry as registry
from ml_module.research_trial_registry import append_records, canonical_hash, make_record


def _row(fit="2022:hgb", model="hgb"):
    return make_record(run_id="run", fit_key=fit, spec={"model": model, "horizon": 20},
                       evidence={"report_sha256": "abc"}, details={"train_rows": 4})


def test_canonical_hash_is_order_independent_but_sensitive_to_spec():
    assert canonical_hash({"a": 1, "b": 2}) == canonical_hash({"b": 2, "a": 1})
    assert _row()["canonical_spec_hash"] != _row(model="lgbm")["canonical_spec_hash"]
    assert _row()["canonical_spec_hash"] == _row(fit="2023:hgb")["canonical_spec_hash"]


def test_append_is_idempotent_and_rejects_identity_rewrite(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "_RESEARCH_ROOT", tmp_path)
    path = tmp_path / "master_trial_registry_v2.jsonl"
    original = _row()
    assert append_records(path, [original]) == 1
    before = path.read_bytes()
    assert append_records(path, [original]) == 0
    with pytest.raises(ValueError, match="identity differs"):
        append_records(path, [_row(model="lgbm")])
    assert path.read_bytes() == before
    assert append_records(path, [_row(fit="2023:hgb")]) == 1
    assert len([json.loads(line) for line in path.read_text().splitlines()]) == 2


def test_rejects_partial_registry_and_unsafe_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "_RESEARCH_ROOT", tmp_path)
    path = tmp_path / "master_trial_registry_v2.jsonl"
    path.write_bytes(b'{"incomplete":')
    with pytest.raises(ValueError, match="incomplete"):
        append_records(path, [_row()])
    assert path.read_bytes() == b'{"incomplete":'
    row = _row()
    row["promotion_eligible"] = True
    with pytest.raises(ValueError, match="cannot grant promotion"):
        append_records(path, [row])
    with pytest.raises(ValueError, match="isolated"):
        append_records(tmp_path / "formal.db", [_row()])
