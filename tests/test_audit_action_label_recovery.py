from scripts.research.audit_action_label_recovery import compare


def test_only_unique_matching_prices_are_counted():
    events = [{'symbol': '1234', 'event_date': '2024-01-02', 'event_type': 'ex_right_dividend',
               'pre_close': 100, 'post_ref': 98, 'source': 'twse'}]
    row = {'symbol': '1234', 'effective_date': '2024-01-02', 'event_type': 'ex_right_dividend_result',
           'pre_event_price': '100.0', 'official_reference_price': '98', 'action_label': '息', 'source_name': 'official'}
    assert compare(events, [row])['matched_action_labels'] == {'息': 1}
    assert compare(events, [row, row])['counts'] == {'ambiguous_same_key': 1}
    assert compare(events, [{**row, 'official_reference_price': '97'}])['counts'] == {'price_mismatch_or_invalid': 1}
