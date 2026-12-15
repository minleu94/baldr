from scripts.research.audit_twse_action_label_lineage import compare, event_date


def test_official_match_and_conflict_are_separate():
    event = {'symbol': '1234', 'event_date': '2024-01-02', 'event_type': 'ex_right_dividend',
             'source': 'twse.TWT49U', 'pre_close': 100, 'post_ref': 98}
    row = {'symbol': '1234', 'effective_date': '2024-01-02', 'event_type': 'ex_right_dividend_result',
           'source_name': 'twse.TWT49U.ex_right_dividend_result', 'pre_event_price': '100',
           'official_reference_price': '98', 'action_label': '息'}
    raw = {'除權息前收盤價': '100.00', '除權息參考價': '98', '權/息': '息'}
    key = ('1234', '2024-01-02')
    result = compare([event], [row], {key: [(raw, '2026-10-25T11:00:00+00:00')]})
    assert result['counts']['official_content_match'] == 1
    assert result['capture_clock_counts_utc']['capture_after_event_date'] == 1
    assert compare([event], [row], {key: [({**raw, '權/息': '權'}, '2026-10-25T11:00:00+00:00')]})['counts']['official_content_mismatch'] == 1
    assert event_date('113年01月02日') == '2024-01-02'
