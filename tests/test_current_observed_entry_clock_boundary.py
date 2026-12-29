"""Characterize the current-observed close/capture clock boundary."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from ml_module import recommendation_calibration_evidence as evidence
from ml_module.recommendation_natural_outcome_service import (
    RecommendationNaturalOutcomeService,
    _validate_current_observed_entry_pin,
)
from tests.test_recommendation_natural_outcomes_current_observed import (
    _capture,
    _entry_pin,
    _install_capture_verifier,
    _write_capture,
)


TAIPEI = ZoneInfo("Asia/Taipei")
DAY = "2026-01-02"


def _proof(observed: datetime) -> dict[str, object]:
    calendar = {
        "target_date": DAY,
        "is_trading_day": True,
        "reason_code": "twse_holiday_schedule_cache_open",
        "mode": "hash_bound_official_calendar_cache",
    }
    body: dict[str, object] = {
        "schema_version": "recommendation-current-observed-entry-session-proof.v1",
        "decision_date": DAY,
        "exchange": "TWSE_TAIWAN_EQUITIES",
        "timezone": "Asia/Taipei",
        "scheduled_market_close_time": "13:30:00",
        "scheduled_market_close_at": f"{DAY}T13:30:00+08:00",
        "calendar_evidence": calendar,
        "calendar_evidence_sha256": evidence._hash_payload(calendar),
        "source_available_at": None,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "research_only": True,
        "local_observed_at": observed.isoformat(),
    }
    return {**body, "proof_sha256": evidence._hash_payload(body)}


def test_same_day_close_entry_and_capture_are_mutually_incompatible(monkeypatch):
    """A later entry pin cannot be made causal by merely adjusting fixture clocks."""
    before = datetime(2026, 1, 2, 13, 29, 59, tzinfo=TAIPEI)
    at_close = datetime(2026, 1, 2, 13, 30, 0, tzinfo=TAIPEI)
    monkeypatch.setattr(evidence, "verify_current_observed_official_calendar_evidence", lambda *a, **kw: {})

    evidence.require_current_observed_causal_entry({"decision_date": DAY, "captured_at": before.isoformat()})
    with pytest.raises(ValueError, match="same-day close precedes"):
        evidence.require_current_observed_causal_entry({"decision_date": DAY, "captured_at": at_close.isoformat()})

    with pytest.raises(ValueError, match="source clock precedes scheduled market close"):
        evidence._verify_current_observed_entry_session_proof(
            decision_text=DAY, observed_at=before, proof=_proof(before)
        )
    evidence._verify_current_observed_entry_session_proof(
        decision_text=DAY, observed_at=at_close, proof=_proof(at_close)
    )

    pin = _entry_pin("2330", "daily_prices", "100")
    pin["local_observed_at"] = at_close.isoformat()
    with pytest.raises(ValueError, match="entry pin clock is invalid"):
        _validate_current_observed_entry_pin(
            pin, expected_symbol="2330", expected_date=DAY, captured_at=before
        )


def test_after_close_legacy_capture_is_blocked_before_loading_outcome_source(tmp_path, monkeypatch):
    """盤後保存不得冒用同日收盤進場，也不得繼續讀取後續行情。"""
    capture = _capture()
    capture_path = _write_capture(tmp_path, capture)
    _install_capture_verifier(monkeypatch, capture_path, capture)
    service = RecommendationNaturalOutcomeService.__new__(RecommendationNaturalOutcomeService)

    def unexpected_source_read(**_kwargs):
        raise AssertionError("盤後 capture 被拒絕前不得讀取後續行情")

    monkeypatch.setattr(service, "_load_current_observed_outcome_source", unexpected_source_read)
    receipt = service.build_current_observed_outcomes_for_capture(
        capture_path,
        required_source_contract={},
        evaluation_at=datetime.now(timezone.utc),
        output_path=tmp_path / "recommendation_learning" / "current_observed_outcomes" / "blocked.json",
    )

    assert receipt["status"] == "blocked"
    assert receipt["reason"] == "current_observed_input_capture_verification_failed"
    assert receipt["outcomes"] == []
    assert "same-day close precedes" in receipt["diagnostics"][0]
