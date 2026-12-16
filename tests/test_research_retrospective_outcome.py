from dataclasses import replace
from datetime import datetime
from decimal import Decimal

import pytest
from ml_module.research_retrospective_outcome import RetrospectiveSimulatedOutcome, reconstruct_proxy_outcome


def test_separate_retrospective_capture_and_hypothetical_maturity():
    outcome = RetrospectiveSimulatedOutcome(
        '5314', datetime.fromisoformat('2025-02-19T09:00:00+08:00'),
        datetime.fromisoformat('2025-03-31T09:00:00+08:00'),
        datetime.fromisoformat('2025-03-31T13:30:00+08:00'),
        datetime.fromisoformat('2026-12-16T03:41:45+08:00'), 'proof',
        Decimal('821168.50'), Decimal('1373893.50'))
    cutoff = datetime.fromisoformat('2025-04-02T00:00:00+08:00')
    research = datetime.fromisoformat('2026-12-16T12:00:00+08:00')
    args = dict(fold_cutoff=cutoff, research_at=research, source_verified=lambda *_: True)
    result = reconstruct_proxy_outcome(outcome, **args)
    assert result['source_observed_at'] > result['fold_cutoff']
    assert result['assumed_maturity_at'] < result['fold_cutoff']
    assert result['training_authorized'] is False and result['formal_pit'] is False
    with pytest.raises(ValueError):
        reconstruct_proxy_outcome(outcome, **{**args, 'research_at': cutoff})
    with pytest.raises(ValueError):
        reconstruct_proxy_outcome(outcome, **{**args, 'source_verified': lambda *_: False})
    with pytest.raises(ValueError):
        reconstruct_proxy_outcome(replace(outcome, assumed_maturity_at=cutoff), **args)
