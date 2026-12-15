import pytest

from scripts.research.audit_t86_archived_capture_clocks import clock_status


def test_capture_cutoff_and_invalid_mapping():
    row = {'source_report_date': '2026-11-05', 'available_session_date': '2026-11-06',
           'captured_at_utc': '2026-11-06T13:20:00+00:00', 'availability_mapping_status': 'next_taiex_session'}
    assert clock_status(row) == 'captured_by_next_decision'
    assert clock_status({**row, 'captured_at_utc': '2026-11-06T13:20:01+00:00'}) == 'captured_after_next_decision'
    assert clock_status({**row, 'available_session_date': '',
                         'availability_mapping_status': 'no_next_session_in_calendar'}) == 'next_session_unknown'
    with pytest.raises(ValueError):
        clock_status({**row, 'available_session_date': '2026-11-05'})
