import pytest

from scripts.research.build_h20_flow_fold_input import FIELDS, PERIODS, merge_row, validate_market


def test_conflicting_markets_are_not_coalesced_and_test_target_stays_absent():
    base = {'symbol': '1', 'features': {'price': '1'}, 'candidate_state': 'candidate'}
    values = {name: '1' for name in FIELDS}
    listed = {'symbol': '1', 'lags': {'1': {'values': values}, '2': {'values': values}}}
    otc = {'symbol': '1', 'lags': {'1': {'values': {FIELDS[0]: '1'}}, '2': {'values': {}}}}
    row = merge_row(base, listed, otc)
    assert row['flow_lags']['1'][FIELDS[0]] == {'value': None, 'source_state': 'ambiguous'}
    assert row['flow_lags']['2'][FIELDS[0]] == {'value': '1', 'source_state': 'listed'}
    assert 'target' not in row


def test_legacy_t86_scope_is_limited_to_exact_pinned_version():
    doc = {'metadata': {'schema': 'baldr.t86.period_candidate.v2',
        'archive_sha256': 'c2afa6c5346cb0ca408750ad86a69b9139c72e987def38d9ce3905e84dfef36a',
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False}}
    validate_market(doc, 'twse', PERIODS[2][3])
    with pytest.raises(ValueError, match='scope'):
        validate_market(doc, 'twse', '0' * 64)
    with pytest.raises(ValueError, match='scope'):
        validate_market(doc, 'tpex', PERIODS[2][3])
