from datetime import date, datetime, timezone

from scripts.research.audit_twse_action_source_only import day_report


def test_only_uses_snapshot_at_decision_and_does_not_infer_no_event():
    day = date(2026, 8, 3)
    before = datetime(2026, 8, 4, 10, tzinfo=timezone.utc)
    after = datetime(2026, 8, 5, 10, tzinfo=timezone.utc)
    key = ('1234', day.isoformat())
    row = {'權/息': '息', '除權息前收盤價': '100', '除權息參考價': '98'}
    assert day_report(day, before, [(after, {key: [row]})])['status'] == 'no_snapshot'
    result = day_report(day, before, [(before, {key: [row]}), (after, {})])
    assert result['labels'] == {'息': 1}
    assert day_report(day, after, [(after, {})])['events'] == 0
