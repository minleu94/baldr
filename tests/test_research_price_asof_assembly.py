from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal as D

from ml_module.research_causal_price_features import PriceBar
from ml_module.research_price_asof_assembly import ActionDayEvidence, PriceDayEvidence, assemble_price_asof

TZ = timezone(timedelta(hours=8))


def evidence(days):
    bar = PriceBar(D(100), D(100), D(100), D(100), D(1000000))
    prices = {day: PriceDayEvidence('x', day, datetime.combine(day, time(14), TZ), 'price', bar) for day in days}
    actions = {day: ActionDayEvidence('x', day, datetime.combine(day, time(14), TZ), 'action', 'clear', D(1))
               for day in days}
    return prices, actions


def test_unknown_action_breaks_only_its_window_and_future_changes_do_not_leak():
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(32)]
    prices, actions = evidence(days)
    cutoff = datetime.combine(days[25], time(15), TZ)
    kwargs = dict(symbol='x', sessions=days, decision_at=cutoff, prices=prices, actions=actions,
                  price_verified=lambda item, at: True, action_verified=lambda item, at: True)
    baseline = assemble_price_asof(**kwargs)
    assert baseline['feature_row'].values['return_20'] == D(0)
    changed_future = {**actions, days[30]: replace(actions[days[30]], kind='action', factor=D('0.5'))}
    assert assemble_price_asof(**{**kwargs, 'actions': changed_future}) == baseline
    late = {**actions, days[10]: replace(actions[days[10]], available_at=cutoff + timedelta(seconds=1))}
    partial = assemble_price_asof(**{**kwargs, 'actions': late})
    assert 'return_20' not in partial['feature_row'].values
    assert partial['feature_row'].values['return_5'] == D(0)
    assert partial['unverified_days'] == [{'day': days[10], 'price_unverified': False, 'action_unverified': True}]


def test_missing_price_needs_evidence_and_intraday_close_or_clear_is_rejected():
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(15)]
    prices, actions = evidence(days)
    cutoff = datetime.combine(days[-1], time(15), TZ)
    prices[days[5]] = replace(prices[days[5]], bar=None)
    kwargs = dict(symbol='x', sessions=days, decision_at=cutoff, prices=prices, actions=actions,
                  price_verified=lambda item, at: True, action_verified=lambda item, at: True)
    assert assemble_price_asof(**kwargs)['observations_since_reset'] == 14
    early = {**prices, days[5]: replace(prices[days[5]], available_at=datetime.combine(days[5], time(9), TZ))}
    assert assemble_price_asof(**{**kwargs, 'prices': early})['observations_since_reset'] == 9
    early_action = {**actions, days[6]: replace(actions[days[6]], available_at=datetime.combine(days[6], time(9), TZ))}
    assert assemble_price_asof(**{**kwargs, 'actions': early_action})['observations_since_reset'] == 8
    assert not assemble_price_asof(**{**kwargs, 'price_verified': None})['feature_row'].values


def test_assembled_value_does_not_bypass_qualification_ledger():
    import sqlite3
    from types import SimpleNamespace
    from ml_module.pit_interval_qualification import create_research_ledger
    from ml_module.research_feature_matrix_qualification import qualify_matrix

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(25)]
    prices, actions = evidence(days)
    result = assemble_price_asof(symbol='x', sessions=days, decision_at=datetime.combine(days[-1], time(15), TZ),
                                 prices=prices, actions=actions, price_verified=lambda *_: True,
                                 action_verified=lambda *_: True)
    definition = SimpleNamespace(feature_id='return_20', formal_training_eligible=True, is_numeric_feature=True)
    with sqlite3.connect(':memory:') as connection:
        create_research_ledger(connection)
        quality = qualify_matrix(connection, [result['feature_row']], [definition],
                                 evidence_verified=lambda *_: True, require_proxy_evidence=True)
        assert quality['reasons'] == [['missing_interval']]
        assert not quality['main_rows'][0] and not quality['proxy_rows'][0]
