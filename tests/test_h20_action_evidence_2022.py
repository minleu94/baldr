import pytest

from scripts.research.build_h20_action_evidence_2022 import build, event_evidence


def test_matching_official_prices_and_missing_are_separate():
    event = {'symbol': '2330', 'event_date': '2022-06-01', 'event_type': 'ex_right_dividend',
             'source': 'twse.TWT49U', 'pre_close': '100', 'post_ref': '98'}
    official = {('2330', '2022-06-01'): [{'record': {'除權息前收盤價': '100', '除權息參考價': '98', '權/息': '息'},
                                           'observed_at': '2026-01-01T00:00:00+00:00', 'source_sha256': 'sha256:test'}]}
    evidence = event_evidence(event, official)
    assert evidence['official_status'] == 'retrospective_raw_match' and evidence['official_label'] == '息'
    assert event_evidence(event, {})['official_status'] == 'missing_or_ambiguous'
    slot = {'decision_day': '2022-05-31', 'symbol': '2330', 'entry_day': '2022-06-01',
            'scheduled_exit_day': '2022-06-30', 'recorded_action_days': ['2022-06-01'], 'strict_state': 'pending'}
    result = build({'days': [{'rows': [slot]}]}, [event], official)
    assert result['counts']['slots_with_events'] == 1 and result['slots'][0]['strict_state'] == 'pending'
    assert result['training_authorized'] is False
    with pytest.raises(ValueError, match='missing from archive'):
        build({'days': [{'rows': [slot]}]}, [], official)
