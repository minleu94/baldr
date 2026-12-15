from datetime import date, timedelta

from scripts.research.audit_recovered_sleeve_coverage import compare


def test_only_recovered_missing_does_not_drop_decision_window():
    days = [(date(2022, 1, 1) + timedelta(days=i)).isoformat() for i in range(23)]
    symbols = [str(i) for i in range(10)]
    daily = {days[0]: {'top': symbols}}
    report = {'folds': {fold: {'fits': {model: {'daily': daily} for model in
                  ('hgb_combined', 'lgbm_combined')}} for fold in ('2022', '2023', '2024', '2025')}}
    missing = {(days[1], '0'), (days[2], '1')}
    partial = compare(report, days, missing, {(days[1], '0')})['2022:hgb_combined']
    assert partial['mature_windows'] == 1 and partial['before_missing'] == 1 and partial['after_missing'] == 1
    full = compare(report, days, missing, missing)['2022:hgb_combined']
    assert full['mature_windows'] == 1 and full['after_missing'] == 0 and full['only_recovered_missing'] == 1
