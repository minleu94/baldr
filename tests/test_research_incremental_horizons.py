from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal as D

import pytest

from ml_module.research_incremental_horizons import ActionObservation, DailyOpenClose, HorizonLabelQueue


@pytest.mark.parametrize('horizon', [5, 20])
def test_labels_only_mature_after_entry_plus_holding_sessions(horizon):
    queue = HorizonLabelQueue(horizon)
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(horizon + 2)]
    outputs = [queue.advance(day, {'a': DailyOpenClose(D(100 + i), D(101 + i))})
               for i, day in enumerate(days)]
    assert all(not item['matured'] for item in outputs[:-1])
    first, = outputs[-1]['matured']
    assert first['decision_day'] == days[0] and first['entry_day'] == days[1] and first['exit_day'] == days[-1]
    assert first['feature'] == D('0.01')
    assert first['action_status'] == 'unknown' and first['training_eligible'] is False
    assert first['price_only_target'] == D(100 + horizon + 1) / D(101) - 1


def test_missing_prices_never_become_zero_or_future_fills():
    queue = HorizonLabelQueue(2)
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(5)]
    price = DailyOpenClose(D(100), D(110))
    queue.advance(days[0], {'a': price, 'b': price})
    entry = queue.advance(days[1], {'a': price})
    assert entry['excluded'] == [{'decision_day': days[0], 'symbol': 'b', 'reason': 'scheduled_entry_missing'}]
    queue.advance(days[2], {'a': price})
    missing = queue.advance(days[3], {})
    assert not missing['matured'] and missing['unresolved_count'] == 1
    assert missing['excluded'][0]['reason'] == 'scheduled_exit_missing'
    assert queue.unresolved()[0]['scheduled_exit_day'] == days[3]
    assert queue.unresolved()[0]['entry_day'] == days[1] and queue.unresolved()[0]['entry_open'] == D(100)
    later = queue.advance(days[4], {'a': price})
    assert later['unresolved_count'] >= 1
    assert not any(row['decision_day'] == days[0] for row in later['matured'])
    with pytest.raises(ValueError, match='out-of-order'):
        queue.advance(days[4], {'a': price})


@pytest.mark.parametrize(('mode', 'expected'), [('clear', 'clear'), ('action', 'action'), ('late', 'unknown')])
def test_action_status_requires_each_session_evidence_and_never_grants_training(mode, expected):
    queue = HorizonLabelQueue(2)
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]
    tz = timezone(timedelta(hours=8))
    for index, day in enumerate(days):
        cutoff = datetime.combine(day, time(21), tz)
        observed = cutoff + timedelta(seconds=1) if mode == 'late' and index == 2 else cutoff
        status = 'action' if mode == 'action' and index == 2 else 'clear'
        output = queue.advance(day, {'a': DailyOpenClose(D(100), D(100))},
                               action_observations={'a': ActionObservation(status, observed, 'synthetic')},
                               known_at=cutoff, action_verified=lambda *args: True)
    first, = output['matured']
    assert first['action_status'] == expected and first['training_eligible'] is False
    assert first['action_after_entry'] is (mode == 'action')


def test_action_on_entry_is_distinguished_from_later_event():
    queue = HorizonLabelQueue(2)
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]
    tz = timezone(timedelta(hours=8))
    for index, day in enumerate(days):
        stamp = datetime.combine(day, time(21), tz)
        action = ActionObservation('action' if index == 1 else 'clear', stamp, 'synthetic')
        output = queue.advance(day, {'a': DailyOpenClose(D(100), D(100))},
                               action_observations={'a': action}, known_at=stamp, action_verified=lambda *args: True)
    first, = output['matured']
    assert first['action_status'] == 'action' and first['action_on_entry'] and not first['action_after_entry']
    assert first['reference_factor_sensitivity'] is None


def test_reference_factor_is_sensitivity_only_and_missing_factor_stays_unknown():
    tz = timezone(timedelta(hours=8))
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]
    for factor, expected in ((D('0.9'), D(0)), (None, None)):
        queue = HorizonLabelQueue(2)
        for i, day in enumerate(days):
            stamp = datetime.combine(day, time(21), tz)
            obs = {'a': ActionObservation('action', stamp, 'synthetic', factor)} if i == 2 else {}
            price = D(100) if i < 2 else D(90)
            out = queue.advance(day, {'a': DailyOpenClose(price, price)}, action_observations=obs,
                                known_at=stamp, action_verified=lambda *args: True)
        first, = out['matured']
        assert first['price_only_target'] == D('-0.1')
        assert first['reference_factor_sensitivity'] == expected and not first['training_eligible']


def test_retrospective_action_clock_is_preserved_on_label_and_unresolved():
    tz = timezone(timedelta(hours=8))
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]
    later = datetime(2026, 2, 1, 9, tzinfo=tz)
    for missing_exit in (False, True):
        queue = HorizonLabelQueue(2)
        for index, day in enumerate(days):
            bars = {} if missing_exit and index == 3 else {'a': DailyOpenClose(D(100), D(100))}
            observation = ActionObservation('action', later, 'retrospective')
            out = queue.advance(day, bars, action_observations={'a': observation}, known_at=later,
                                action_verified=lambda *args: True)
        item = queue.unresolved()[0] if missing_exit else out['matured'][0]
        assert item['latest_used_action_observed_at'] == later
        assert later.date() > day


def test_no_action_assertion_before_close_cannot_clear_day():
    tz = timezone(timedelta(hours=8))
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]
    queue = HorizonLabelQueue(2)
    for index, day in enumerate(days):
        known = datetime.combine(day, time(21), tz)
        observed = datetime.combine(day, time(9 if index == 2 else 21), tz)
        out = queue.advance(day, {'a': DailyOpenClose(D(100), D(100))},
                            action_observations={'a': ActionObservation('clear', observed, 'synthetic')},
                            known_at=known, action_verified=lambda *args: True)
    assert out['matured'][0]['action_status'] == 'unknown'
