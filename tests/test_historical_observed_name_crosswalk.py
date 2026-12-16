import pytest

from scripts.research.build_historical_observed_name_crosswalk import assemble


def test_retrospective_names_preserve_unknown_and_termination_boundary():
    crosswalk = {'rows': [
        {'symbol': '1111', 'events': [{'market': 'TWSE', 'listing_name': '甲',
                                      'termination_name': '甲公司', 'termination_date': '2020-01-03'}]},
        {'symbol': '2222', 'events': [{'market': 'TPEx', 'listing_name': None,
                                      'termination_name': '乙公司', 'termination_date': '2020-01-03'}]},
    ]}
    def rec(day, name, sample):
        return {'symbol': '1111', 'decision_date': day, 'sample_id': sample,
                'issuer_name_status': 'observed', 'issuer_name_as_observed': name, 'source_record_count': '1'}
    rows, counts = assemble(crosswalk, [rec('2020-01-02', '甲', 'a'), rec('2020-01-03', '新甲', 'b')])
    assert counts['candidate_symbols'] == 2 and counts['symbols_with_listing_name_match'] == 1
    assert rows[0]['identity_status'] == 'unverified' and not rows[0]['formal_pit']
    assert next(n for n in rows[0]['observed_names'] if n['name'] == '新甲')['before_termination_rows'] == 0
    assert rows[1]['observed_names'] == []


def test_duplicate_candidate_sample_rejected():
    crosswalk = {'rows': [{'symbol': '1111', 'events': [{'market': 'TWSE', 'listing_name': '甲',
                       'termination_name': '甲公司', 'termination_date': '2020-01-03'}]}]}
    record = {'symbol': '1111', 'decision_date': '2020-01-02', 'sample_id': 'a',
              'issuer_name_status': 'observed', 'issuer_name_as_observed': '甲', 'source_record_count': '1'}
    with pytest.raises(ValueError, match='duplicate candidate sample'):
        assemble(crosswalk, [record, record])
