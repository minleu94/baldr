from scripts.research.audit_twse_gap_run_inventory import relevant


def test_scope_uses_taipei_capture_date():
    base = {'source_id': 'twse.TWT49U.ex_right_dividend_result', 'request_year': 2026}
    assert relevant({**base, 'retrieved_at': '2026-09-05T16:00:00+00:00'})
    assert not relevant({**base, 'retrieved_at': '2026-09-19T16:00:00+00:00'})
    assert not relevant({**base, 'request_year': 2025, 'retrieved_at': '2026-09-08T00:00:00+00:00'})
