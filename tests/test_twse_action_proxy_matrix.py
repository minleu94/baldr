from datetime import date, datetime, timedelta
from pathlib import Path

from scripts.research import twse_action_proxy_matrix as module


def test_same_day_snapshot_is_withheld_until_next_day(monkeypatch):
    result = {'rows': {'1111': {'label': '息'}}, 'pending': {'2222': 'missing_source_row'},
              'snapshot': {'observed_at': '2026-08-06T11:50:00+00:00', 'source_sha256': 'a' * 64}}
    monkeypatch.setattr(module, 'read_actions', lambda *args, **kwargs: result)
    args = {'event_day': date(2026, 8, 5), 'symbols': ['1111', '2222'], 'max_age': timedelta(hours=48)}
    rows, intervals = module.proxy_rows(Path('.'), decision_at=datetime.fromisoformat('2026-08-06T21:20:00+08:00'), **args)
    assert rows[0].values[module.FEATURE] is None and intervals[0].tier == 'D'
    assert intervals[0].reason == 'same_day_evidence_not_day_safe'
    rows, intervals = module.proxy_rows(Path('.'), decision_at=datetime.fromisoformat('2026-08-07T00:05:00+08:00'), **args)
    assert rows[0].values[module.FEATURE] == 1 and intervals[0].tier == 'C'
    assert rows[1].values[module.FEATURE] is None and intervals[1].reason == 'missing_source_row'
