from datetime import date, timedelta

import pytest

from scripts.research.audit_warmup_pause_windows import classify_windows


def test_pause_window_roles_and_no_future_maturity():
    days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(55)]
    def row():
        return {'top': ['3481'] + [str(i) for i in range(9)]}
    report = {'folds': {year: {'fits': {model: {'daily': {days[0]: row(), days[10]: row(), days[30]: row()}}
                                      for model in ('hgb_combined', 'lgbm_combined')}}
                        for year in ('2022', '2023', '2024', '2025')}}
    leads = [{'symbol': '3481', 'start': days[11], 'end': days[13], 'kind': 'candidate', 'url': 'source'}]
    results = classify_windows(report, days, leads)
    assert len(results) == 8
    assert all(item['roles'] == {'crosses_pause': 1, 'entry_in_pause': 1} for item in results)
    with pytest.raises(ValueError, match='日曆'):
        classify_windows(report, days + [days[-1]], leads)
