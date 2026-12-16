from scripts.research.historical_issuer_crosswalk import classify


def test_price_and_name_relations_do_not_establish_identity():
    price = {'first_price_row': '20170103', 'last_price_row': '20201230'}
    event = {'termination_date': '2021-01-01', 'listing_date_candidate': '2010-01-01',
             'listing_name': '公司甲', 'termination_name': '公司甲'}
    row = classify('1234', price, [event])
    assert row['status'] == 'identity_unverified'
    assert row['events'][0]['price_relation'] == 'last_price_before_termination'
    assert row['events'][0]['listing_name_equals_termination_name'] is True
    assert classify('1234', price, [])['status'] == 'missing_event'
    assert classify('1234', price, [event, event])['status'] == 'multiple_events'
    later = classify('1234', {**price, 'last_price_row': '20210101'}, [event])
    assert later['events'][0]['price_relation'] == 'price_on_or_after_termination'
