import pytest

from scripts.research.audit_corporate_action_schema import summarize


def test_schema_keeps_mixed_rights_dividend_as_one_declared_type():
    events = [{'event_date': '2024-01-02', 'event_type': 'ex_right_dividend', 'source': 'official'},
              {'event_date': '2024-01-03', 'event_type': 'capital_reduction', 'source': 'official'}]
    result = summarize(events)
    assert result['event_type_sources'] == {'capital_reduction|official': 1, 'ex_right_dividend|official': 1}
    assert result['total_events'] == 2
    with pytest.raises(ValueError):
        summarize([{'event_date': '2024-02-30', 'event_type': 'ex_right_dividend', 'source': 'official'}])
