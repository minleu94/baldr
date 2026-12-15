from datetime import datetime
from decimal import Decimal as D

import pytest

from ml_module.research_outcome_labels import OutcomeEvidence, build_outcome_label
from ml_module.research_exit_settlement import settle_exit


def evidence(state='filled', proceeds=D('10'), available='2026-01-05T09:10:00+08:00'):
    return OutcomeEvidence('2330', datetime.fromisoformat('2026-01-02T09:00:00+08:00'),
                           datetime.fromisoformat('2026-01-05T09:00:00+08:00'),
                           datetime.fromisoformat(available), state, D('100'), proceeds, 'source', D('100'))


def test_realized_loss_kept_and_future_outcome_not_visible():
    before = datetime.fromisoformat('2026-01-05T09:09:59+08:00')
    after = datetime.fromisoformat('2026-01-05T09:10:00+08:00')
    assert build_outcome_label(evidence(), known_at=before)['net_return'] is None
    assert build_outcome_label(evidence(), known_at=after)['net_return'] == D('-0.9')
    assert build_outcome_label(evidence(), known_at=after)['basis'] == 'supplied_net_cash'
    assert build_outcome_label(evidence(proceeds=D('0')), known_at=after)['net_return'] == -1
    assert build_outcome_label(evidence(available='2026-01-06T09:00:00+08:00'), known_at=after)['state'] == 'not_yet_known'


def test_pending_and_unknown_are_not_silently_zero_and_stress_is_separate():
    cutoff = datetime.fromisoformat('2026-01-06T09:00:00+08:00')
    assert build_outcome_label(evidence('pending', None), known_at=cutoff)['net_return'] is None
    missing = build_outcome_label(evidence('delisted_unknown', None), known_at=cutoff)
    assert missing['net_return'] is None
    assumed = build_outcome_label(evidence('delisted_unknown', None), known_at=cutoff, stress='loss_85_pct')
    assert assumed['net_return'] == D('-0.85') and assumed['basis'] == 'loss_85_pct'
    assert assumed['promotion_eligible'] is False
    with pytest.raises(ValueError):
        build_outcome_label(evidence('pending', D('10')), known_at=cutoff)


def test_stress_matches_sleeve_principal_and_includes_entry_commission():
    from dataclasses import replace
    cutoff = datetime.fromisoformat('2026-01-06T09:00:00+08:00')
    row = replace(evidence('delisted_unknown', None), entry_net_cost=D('1001'), entry_gross_principal=D('1000'))
    proceeds = settle_exit(shares=10, entry_price=D('100'), status='delisted_unknown').assumptions['loss_85_pct']
    assert build_outcome_label(row, known_at=cutoff, stress='loss_85_pct')['net_return'] == proceeds / D('1001') - 1
    with pytest.raises(ValueError, match='gross principal'):
        build_outcome_label(replace(row, entry_gross_principal=None), known_at=cutoff, stress='loss_85_pct')
