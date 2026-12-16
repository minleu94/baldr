from datetime import date, datetime
from scripts.research.run_t86_flow_universe_window import source_allowed


def test_source_rules_reject_late_date_and_cross_market():
    source = {'source_version': 'twse-T86.v1', 'quality': 'accepted',
              'observed_at': '2026-12-15T12:00:00+00:00', 'available_date': None}
    flow = {'sources': {'historical': source}}
    decision = datetime.fromisoformat('2022-01-20T21:20:00+08:00')
    research_at = datetime.fromisoformat('2026-12-16T00:00:00+00:00')
    assert source_allowed(flow, date(2022, 1, 19), decision, research_at)
    assert not source_allowed(flow, date(2022, 1, 19), decision, decision)
    source['available_date'] = '2022-01-20'
    assert not source_allowed(flow, date(2022, 1, 19), decision, research_at)
    source['available_date'] = None
    source['source_version'] = 'tpex-3insti-web.v1'
    assert not source_allowed(flow, date(2022, 1, 19), decision, research_at)
