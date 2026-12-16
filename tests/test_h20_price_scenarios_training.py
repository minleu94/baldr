import pytest

from scripts.research.build_h20_price_scenarios_training import selected_days


def test_training_dates_keep_all_sessions_and_exclude_external_fold():
    sessions = ['2017-12-29', '2018-01-02', '2021-12-30', '2022-01-03']
    assert selected_days(sessions, {'2018-01-02': ['2330'], '2021-12-30': ['2330']}) == sessions[1:3]
    with pytest.raises(ValueError, match='universe'):
        selected_days(sessions, {'2018-01-02': ['2330']})
