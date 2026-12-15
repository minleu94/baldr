from datetime import datetime, timezone

from scripts.research.audit_twse_action_vintage_asof import evaluate


def test_future_snapshot_cannot_change_earlier_result():
    event = {'symbol': '1234', 'event_date': '2026-08-03', 'pre_close': 100, 'post_ref': 98}
    row = {'pre_event_price': '100', 'official_reference_price': '98', 'action_label': '息'}
    key = ('1234', '2026-08-03')
    good = {'除權息前收盤價': '100', '除權息參考價': '98', '權/息': '息'}
    t1 = datetime(2026, 8, 4, 10, tzinfo=timezone.utc)
    t2 = datetime(2026, 8, 5, 10, tzinfo=timezone.utc)
    assert evaluate(event, row, [(t1, {key: [good]})], t1) == 'observed_content_match'
    assert evaluate(event, row, [(t1, {key: [good]}), (t2, {key: [{**good, '權/息': '權'}]})], t1) == 'observed_content_match'
    assert evaluate(event, row, [(t1, {key: [good]}), (t2, {key: [{**good, '權/息': '權'}]})], t2) == 'content_mismatch'
    assert evaluate(event, row, [(t2, {key: [good]})], t1) == 'no_snapshot_by_decision'
