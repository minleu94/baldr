from datetime import date, timedelta

from scripts.research.build_credit_factor_candidates import factor_row


def test_twenty_sessions_zero_denominator_and_future_data_is_unused():
    sessions = [(date(2021, 1, 1) + timedelta(days=i)).isoformat() for i in range(30)]
    fields = {'margin_balance': {'status': 'retrospective_candidate', 'value': 100},
              'short_balance': {'status': 'retrospective_candidate', 'value': 0}}
    current = {'symbol': '1', 'lags': {'1': {'source_day': sessions[24], 'fields': fields},
                                     '2': {'source_day': sessions[23], 'fields': fields}}}
    prior = {'symbol': '1', 'lags': {'1': {'source_day': sessions[4], 'fields': fields},
                                   '2': {'source_day': sessions[3], 'fields': fields}}}
    result = factor_row(current, prior, day=sessions[25], previous_day=sessions[5], sessions=sessions)
    assert result['lags']['1']['values']['margin_balance_change_20'] == '0'
    assert result['lags']['1']['excluded']['short_balance_change_20'] == 'invalid_or_zero_denominator'
    changed = sessions + ['2021-02-01']
    assert factor_row(current, prior, day=sessions[25], previous_day=sessions[5], sessions=changed) == result
