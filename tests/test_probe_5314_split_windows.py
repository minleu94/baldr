from datetime import date, timedelta

from scripts.research.probe_5314_split_windows import find_windows


def test_split_window_detects_pre_pause_entry_and_post_resume_exit():
    calendar = [(date(2025, 3, 1) + timedelta(days=i)).isoformat() for i in range(40)]
    daily = {calendar[0]: {'top': ['5314']}, calendar[18]: {'top': ['5314']}}
    report = {'folds': {'2025': {'fits': {name: {'daily': daily} for name in ('hgb_combined', 'lgbm_combined')}}}}
    result = find_windows(report, calendar, pause_start='2025-03-10', resume='2025-03-20')
    assert [item['decision'] for item in result['hgb_combined']] == [calendar[0]]
    assert result['hgb_combined'][0]['role'] == 'crosses_resume'
