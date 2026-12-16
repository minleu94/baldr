from scripts.research.terminated_price_chip_coverage import _summary


def test_name_evidence_never_resolves_missing_or_ambiguous_event():
    assert _summary({'status': 'missing_event', 'events': []}) == 'missing_event'
    assert _summary({'status': 'multiple_events', 'events': [{}, {}]}) == 'multiple_events'
    row = {'status': 'identity_unverified', 'events': [
        {'listing_date_candidate': None, 'listing_name_equals_termination_name': None}]}
    assert _summary(row) == 'listing_unknown'
    row['events'][0] = {'listing_date_candidate': '2010-01-01',
                        'listing_name_equals_termination_name': True}
    assert _summary(row) == 'name_equal'
    row['events'][0]['listing_name_equals_termination_name'] = False
    assert _summary(row) == 'name_differs'
