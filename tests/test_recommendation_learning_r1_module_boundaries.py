"""排程舊匯入位置與核驗依賴仍可個別替換。"""

from datetime import date
import json
from pathlib import Path
from typing import Any, Mapping

import pytest

from scripts.scheduled import run_daily_recommendation_learning as runner
from scripts.scheduled.recommendation_learning import capture_identity


def test_capture_reexports_and_source_verifier_are_backward_compatible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert runner._capture_scope_token is capture_identity._capture_scope_token
    assert runner._capture_row_identity is capture_identity._capture_row_identity
    assert runner._capture_source_identity is capture_identity._capture_source_identity
    path = tmp_path / "capture.json"
    payload = {"candidate_id": "candidate"}
    path.write_text(json.dumps(payload), encoding="utf-8")
    calls: list[Mapping[str, Any]] = []

    def source_verifier(*_args: Any, **_kwargs: Any) -> None:
        pytest.fail("此相容性測試只核對轉交的 callback")

    def reject(value: Mapping[str, Any], *, source_binding_verifier: Any) -> None:
        assert source_binding_verifier is source_verifier
        calls.append(value)
        raise ValueError("capture custody mismatch")

    monkeypatch.setattr(runner, "verify_saved_scheduled_snapshot_source_binding", source_verifier)
    monkeypatch.setattr(runner, "_verify_capture_payload", reject)
    assert runner._read_verified_candidate_capture(path, in_scope=lambda _: False) == (None, None)
    assert calls == []
    assert runner._read_verified_candidate_capture(path) == (None, "ValueError:capture custody mismatch")
    assert calls == [payload]


def test_natural_sample_conversion_still_uses_entrypoint_causal_checker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = {"capture_id": "fixture", "capture_sha256": "sha256:" + "a" * 64}
    outcome = {
        **capture,
        "verification_status": "verified",
        "status": "matured",
        "current_restated": True,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "research_only": True,
        "natural_outcome_only": True,
        "promotion_credit_created": False,
        "historical_replay_is_natural_evidence": False,
    }

    def reject(value: Mapping[str, Any]) -> None:
        assert value is capture
        raise ValueError("causal capture cutoff")

    monkeypatch.setattr(runner, "_assert_current_capture_precedes_same_day_close", reject)
    with pytest.raises(ValueError, match="^causal capture cutoff$"):
        runner._current_observed_outcome_samples(
            capture=capture, outcome=outcome, training_as_of=date(2026, 12, 12), feature_count=1,
        )
