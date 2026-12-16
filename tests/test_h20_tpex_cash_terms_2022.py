from scripts.research.build_h20_tpex_cash_terms_2022 import assemble, match, number, roc_day


def test_tpex_terms_stay_retrospective_and_entry_date_is_separate():
    event = {'event': {'symbol': '6488', 'event_date': '2022-06-01', 'source': 'tpex.exDailyQ',
                       'event_type': 'ex_right_dividend', 'pre_close': '100', 'post_ref': '98'}}
    fields = {'除權息前收盤價': '100', '除權息參考價': '98', '現金股利': '2.00000000', '權/息': '除息'}
    lookup = {('6488', '2022-06-01'): [{'fields': fields, 'observed_at': '2026-01-01T00:00:00+00:00',
                                        'source_sha256': 'x'}]}
    result = match(event, lookup)
    assert result['status'] == 'retrospective_raw_match'
    assert result['terms']['現金股利'] == '2.00000000' and result['payment_at'] is None
    doc = {'events': {'e': event}, 'slots': [{'event_ids': ['e'], 'entry_day': '2022-06-01',
        'scheduled_exit_day': '2022-06-30', 'decision_day': '2022-05-31', 'symbol': '6488'}]}
    output = assemble(doc, lookup)
    assert output['slots'][0]['event_relation'] == 'on_entry'
    assert output['slots'][0]['strict_state'] == 'pending' and output['training_authorized'] is False
    assert number('--') is None and number('-1') is None and roc_day('111/06/01') == '2022-06-01'
