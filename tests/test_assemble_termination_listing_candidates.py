import pytest
from scripts.research.assemble_termination_listing_candidates import assemble


def test_preserves_missing_and_rejects_mismatched_identity():
    events = [{'market': 'TWSE', 'code': '1234', 'termination_date': '2020-01-02', 'company_name': '甲'},
              {'market': 'TWSE', 'code': '5678', 'termination_date': '2020-01-02', 'company_name': '乙'}]
    match = {'code': '1234', 'termination_date': '2020-01-02', 'termination_name': '甲',
             'listing_date': '2019-01-01', 'listing_name': '甲'}
    result = assemble(events, {'TWSE': {'matches': [match]}})
    assert [row['status'] for row in result] == ['identity_unverified', 'listing_date_unknown']
    assert result[1]['listing_date_candidate'] is None
    with pytest.raises(ValueError, match='mismatch'):
        assemble(events, {'TWSE': {'matches': [{**match, 'termination_name': '他'}]}})
