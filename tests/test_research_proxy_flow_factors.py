from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from ml_module.research_proxy_flow_factors import flow_factors_proxy
from scripts.research.v27_observed import factors


def setup():
    days = tuple(date(2020, 1, 1) + timedelta(days=i) for i in range(23))
    rows = {day: {'symbol': '2330', 'source_day': day, 'foreign_net_shares': 10,
                  'trust_net_shares': 5, 'close': Decimal('2'), 'amount': Decimal('100')}
            for day in days}
    return days, rows


def test_lagged_ratios_and_streak_ignore_future_rows():
    days, rows = setup()
    decision = datetime.fromisoformat(days[21].isoformat() + 'T21:20:00+08:00')
    args = dict(symbol='2330', decision_at=decision, sessions=days, lag=1, rows=rows,
                verify_row=lambda row, actor, when: True)
    result = flow_factors_proxy(**args)
    assert result['values']['foreign_net_turnover_ratio_20'] == Decimal('0.200000000000')
    assert result['values']['trust_positive_buy_streak'] == 20
    rows[days[21]]['trust_net_shares'] = -99999
    assert flow_factors_proxy(**args) == result
    assert result['formal_pit'] is False and result['training_authorized'] is False


def test_missing_old_day_does_not_destroy_last_five():
    days, rows = setup()
    decision = datetime.fromisoformat(days[21].isoformat() + 'T21:20:00+08:00')
    del rows[days[3]]
    result = flow_factors_proxy(symbol='2330', decision_at=decision, sessions=days,
                                lag=1, rows=rows, verify_row=lambda *_: True)
    assert 'foreign_net_turnover_ratio_5' in result['values']
    assert result['excluded']['foreign_net_turnover_ratio_20'] == 'missing_or_mismatched_row'
    assert 'foreign_positive_buy_streak' not in result['values']


def test_unverified_or_wrong_symbol_is_excluded():
    days, rows = setup()
    decision = datetime.fromisoformat(days[21].isoformat() + 'T21:20:00+08:00')
    result = flow_factors_proxy(symbol='2330', decision_at=decision, sessions=days,
                                lag=1, rows=rows, verify_row=lambda *_: False)
    assert not result['values']
    assert all(reason == 'source_unverified' for reason in result['excluded'].values())
    trust_only = flow_factors_proxy(symbol='2330', decision_at=decision, sessions=days,
                                    lag=1, rows=rows, verify_row=lambda row, actor, when: actor == 'trust')
    assert 'trust_net_turnover_ratio_20' in trust_only['values']
    assert 'foreign_net_turnover_ratio_20' not in trust_only['values']
    with pytest.raises(ValueError):
        flow_factors_proxy(symbol='2330', decision_at=decision, sessions=days,
                           lag=0, rows=rows, verify_row=lambda *_: True)


def test_matches_v27_formula_on_identical_20_day_inputs():
    days, rows = setup()
    decision = datetime.fromisoformat(days[20].isoformat() + 'T21:20:00+08:00')
    old = []
    for index, day in enumerate(days[:20]):
        flow = int(index >= 15)
        rows[day]['foreign_net_shares'] = flow
        rows[day]['trust_net_shares'] = -1
        rows[day]['close'] = Decimal(10)
        rows[day]['amount'] = Decimal(100)
        stamp = datetime.fromisoformat(days[0].isoformat() + 'T13:00:00+08:00')
        old.append(({'quality': 'degraded', 'source_version': 'twse-official-T86',
                     'first_observed_at': stamp.isoformat(), 'available_at': stamp.isoformat(),
                     'foreign_investor_net': flow, 'investment_trust_net': -1},
                    {'close': 10, 'amount': 100}, stamp))
    previous = factors(old, days[20].isoformat())
    result = flow_factors_proxy(symbol='2330', decision_at=decision, sessions=days, lag=1,
                                rows=rows, verify_row=lambda *_: True)
    names = ('foreign_net_turnover_ratio_5', 'foreign_net_turnover_ratio_20',
             'foreign_positive_buy_streak', 'trust_net_turnover_ratio_5',
             'trust_net_turnover_ratio_20', 'trust_positive_buy_streak')
    assert [result['values'][name] for name in names] == previous
