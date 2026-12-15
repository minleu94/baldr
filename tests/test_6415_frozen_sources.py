from datetime import datetime, timedelta, timezone

import pytest

from scripts.research.audit_6415_frozen_windows import read_issuer, read_twse_reference


def test_issuer_evidence_uses_actual_retrieval_clock():
    before = datetime.fromisoformat('2022-07-13T09:00:00+08:00')
    assert read_issuer(before) == [] and read_twse_reference(before) is None
    first = datetime.fromisoformat('2026-12-15T19:59:32.525299+00:00')
    assert read_issuer(first - timedelta(microseconds=1)) == []
    assert [item['semantic_scope'] for item in read_issuer(first)] == ['proposal']
    with pytest.raises(ValueError, match='timezone'):
        read_issuer(datetime(2022, 1, 1))


def test_twse_capture_is_conservatively_available_at_manifest_generation():
    generated = datetime.fromisoformat('2026-11-08T21:12:32.797387+00:00')
    assert read_twse_reference(generated - timedelta(microseconds=1)) is None
    result = read_twse_reference(generated)
    assert result['row']['股票代號'] == '6415'
    assert result['request_started_at'] == '2026-11-08T21:12:31+00:00'
