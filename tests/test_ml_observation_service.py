import gzip
import hashlib
import json

import pytest

from app_module.ml_observation_service import read_observation


def test_observation_accepts_verified_research_and_rejects_tampering(tmp_path):
    report = {"candidate_only": True, "formal_pit": False, "promotion_eligible": False,
              "folds": {"2022": {"first": "2022-01-01", "last": "2022-12-31", "days": 1, "fits": {"hgb": {}}}}}
    data = gzip.compress(json.dumps(report).encode())
    (tmp_path / "report.json.gz").write_bytes(data)
    (tmp_path / "hashes.json").write_text(json.dumps({"outputs": {"report.json.gz": hashlib.sha256(data).hexdigest()}}))
    assert read_observation(tmp_path)["folds"]["2022"]["models"] == ["hgb"]
    (tmp_path / "report.json.gz").write_bytes(data + b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        read_observation(tmp_path)
