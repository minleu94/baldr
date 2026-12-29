import pickle

import pytest

from ml_module.recommendation_calibration_evidence import _hash_payload
from ml_module import recommendation_natural_outcome_models as models
from ml_module import recommendation_natural_outcome_service as service


def test_current_outcome_receipt_stays_research_only_and_hash_binds_body():
    body = models._current_observed_outcome_receipt_body(
        status="pending", reason="not_mature", capture_path="capture.json",
        capture_sha256="sha256:" + "a" * 64, capture_id="c1", capture_cycle_id="cycle",
        decision_date="2026-01-02", evaluation_at="2026-01-03T00:00:00Z",
        endpoint_date=None, outcomes=[], pending_rows=[{"symbol": "2330"}],
        diagnostics=[], current_observed_snapshot=None, source_contract_binding_sha256=None,
        capture_schema_version="recommendation-current-observed-input-capture.v2",
    )
    assert body["schema_version"] == "recommendation-current-observed-natural-outcome-receipt.v2"
    assert body["historical_pit_eligible"] is False
    assert body["formal_training_allowed"] is False
    assert body["research_only"] is True
    assert body["promotion_credit_created"] is False
    digest = body.pop("receipt_content_sha256")
    assert digest == _hash_payload(body)


def test_old_entry_points_preserve_type_identity_and_reject_missing_source_pins():
    assert service.RecommendationNaturalOutcomeResult is models.RecommendationNaturalOutcomeResult
    assert service._CurrentObservedOutcomeSource is models._CurrentObservedOutcomeSource
    assert all(
        cls.__module__ == "ml_module.recommendation_natural_outcome_service"
        for cls in (
            models.RecommendationNaturalOutcomeResult,
            models.PersonalNaturalOutcomeProjection,
            models._CurrentObservedOutcomeSource,
        )
    )
    result = models.RecommendationNaturalOutcomeResult("pending", "reason", "capture", "2026-12-29", 0)
    restored = pickle.loads(pickle.dumps(result, protocol=4))
    assert type(restored) is service.RecommendationNaturalOutcomeResult
    assert restored == result
    with pytest.raises(ValueError, match="pins are incomplete"):
        service._current_outcome_source_binding({}, {}, {})
