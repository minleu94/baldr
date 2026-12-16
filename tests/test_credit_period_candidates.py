from datetime import datetime, timezone
import sys

import pytest

from scripts.research.build_credit_period_candidates import candidate, main


def test_retrospective_clock_preserved_and_late_or_conflicting_values_blocked():
    decision = datetime.fromisoformat('2022-01-05T21:20:00+08:00')
    research = datetime(2026, 12, 16, tzinfo=timezone.utc)
    row = {'date': '2022-01-04', 'sources': {'old': {'observed_at': research.isoformat(), 'available_date': None}},
           'fields': {'margin_balance': {'status': 'single_source', 'value': 42},
                      'short_balance': {'status': 'conflict', 'value': None}}}
    output = candidate(row, source_day='2022-01-04', decision=decision, research_at=research)
    assert output['margin_balance'] == {'status': 'retrospective_candidate', 'value': 42}
    assert output['short_balance'] == {'status': 'conflict', 'value': None}
    row['sources']['old']['available_date'] = '2022-01-05'
    assert candidate(row, source_day='2022-01-04', decision=decision, research_at=research)['margin_balance']['status'] == 'known_late'
    assert candidate(None, source_day='2022-01-04', decision=decision, research_at=research)['margin_balance']['value'] is None


def test_range_and_output_path_fail_before_reading(monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['worker', '--first', '2018-01-02', '--last', '2022-12-30',
                                     '--output-name', '../outside.json.gz'])
    with pytest.raises(ValueError, match='range or output'):
        main()
