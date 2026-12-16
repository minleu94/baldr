from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from ml_module.research_exploratory_fold import assemble_exploratory_fold


UTC = timezone.utc
CUTOFF = datetime(2022, 1, 3, tzinfo=UTC)
RESEARCH = datetime(2026, 12, 16, tzinfo=UTC)


def candidate(day, symbol, maturity):
    return {'decision_at': day, 'symbol': symbol, 'features': {'price': Decimal('1.2')},
            'feature_assumed_available_at': day - timedelta(hours=1),
            'feature_source_observed_at': RESEARCH, 'feature_source_ref': 'local-price',
            'outcome': {'scenario_state': 'price_only_assumption', 'assumed_maturity_at': maturity,
                        'source_observed_at': RESEARCH, 'assumed_net_return': Decimal('0.1')}}


def run(rows, verifier=lambda *_: True):
    return assemble_exploratory_fold(rows, cutoff=CUTOFF, research_at=RESEARCH,
                                     feature_names=['price'], source_verified=verifier)


def test_purge_and_test_rows_never_read_outcomes():
    before = CUTOFF - timedelta(days=30)
    rows = [candidate(before, '1', CUTOFF - timedelta(seconds=1)),
            candidate(before, '2', CUTOFF), candidate(CUTOFF, '3', CUTOFF + timedelta(days=30))]
    result = run(rows)
    assert [r['symbol'] for r in result['train']] == ['1']
    assert result['excluded'] == {'outcome_not_mature': 1}
    assert result['test'] == [{'decision_at': CUTOFF, 'symbol': '3', 'features': (Decimal('1.2'),)}]
    rows[2]['outcome'] = {'anything': object()}
    def no_future(kind, evidence, _):
        assert kind != 'feature' or 'outcome' not in evidence
        return True
    assert run(rows, no_future)['test'] == result['test']
    assert result['cloud_upload_authorized'] is False and result['formal_pit'] is False


def test_actual_clock_never_backdated_and_missing_is_not_zero():
    row = candidate(CUTOFF - timedelta(days=30), '1', CUTOFF - timedelta(days=1))
    row['feature_source_observed_at'] = RESEARCH + timedelta(seconds=1)
    assert run([row])['excluded'] == {'invalid_feature_provenance_or_clock': 1}
    row['feature_source_observed_at'] = RESEARCH
    row['features'] = {}
    assert run([row])['excluded'] == {'feature_missing': 1}
    row['features'] = {'price': Decimal('1.2')}
    assert run([row], lambda *_: False)['excluded'] == {'feature_source_unverified': 1}
    with pytest.raises(ValueError, match='duplicate'):
        run([row, row])
