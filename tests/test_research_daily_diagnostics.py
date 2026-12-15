from decimal import Decimal as D
from datetime import date, datetime, timedelta, timezone

import pytest

from ml_module.research_daily_diagnostics import (cscv_pbo, deflated_sharpe_sensitivity,
                                                  newey_west_mean, sleeve_hac, sleeves_cscv_pbo)
from ml_module.research_sleeve_backtest import CostPolicy, Quote, Signal, evaluate


def ledger(values):
    nav = D(1000)
    rows = []
    for i, value in enumerate(values):
        nav *= 1 + value
        rows.append({'day': f'2026-01-0{i+1}', 'daily_return': value, 'cash': nav,
                     'market_value': D(0), 'receivable': D(0), 'nav': nav,
                     'stale_marks': [], 'pending_exits': []})
    return rows


def test_hac_matches_hand_computed_bartlett_and_prefix_is_causal():
    x = [D('0'), D('0.1'), D('0'), D('0.1')]
    result = newey_west_mean(x, lags=1)
    assert result['mean'] == D('0.05')
    assert result['long_run_variance'] == D('0.000625')
    assert result['standard_error'] == D('0.0125')
    assert result['t_stat'] == 4
    assert newey_west_mean((x + [D('0.9')])[:4], lags=1) == result


def test_sleeve_uses_daily_returns_and_rejects_stale():
    rows = ledger([D('0'), D('0.1'), D('0'), D('0.1')])
    sleeve = {'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False, 'daily': rows,
              'initial_cash': D(1000), 'open_receivables': [], 'trade_outcomes': []}
    sessions = [row['day'] for row in rows]
    assert sleeve_hac(sleeve, sessions=sessions, lags=1)['t_stat'] == 4
    del sleeve['open_receivables']
    with pytest.raises(ValueError, match='缺少明確'):
        sleeve_hac(sleeve, sessions=sessions, lags=1)
    sleeve['open_receivables'] = []
    sleeve['trade_outcomes'] = [{'capital_exchanges': [], 'state': 'filled'}]
    with pytest.raises(ValueError, match='尚未完成'):
        sleeve_hac(sleeve, sessions=sessions, lags=1)
    sleeve['trade_outcomes'] = [{'state': 'pending'}]
    with pytest.raises(ValueError, match='尚未完成'):
        sleeve_hac(sleeve, sessions=sessions, lags=1)
    sleeve['trade_outcomes'] = []
    rows[1]['stale_marks'] = [{'symbol': 'x'}]
    with pytest.raises(ValueError, match='陳舊'):
        sleeve_hac(sleeve, sessions=sessions, lags=1)
    rows[1]['stale_marks'] = []
    del rows[1]['pending_exits']
    with pytest.raises(ValueError, match='缺少明確'):
        sleeve_hac(sleeve, sessions=sessions, lags=1)
    rows[1]['pending_exits'] = []
    with pytest.raises(ValueError, match='日期'):
        sleeve_hac(sleeve, sessions=sessions[:2] + ['2026-01-10'] + sessions[2:], lags=1)
    rows[1]['daily_return'] = D('0.2')
    with pytest.raises(ValueError, match='不一致'):
        sleeve_hac(sleeve, sessions=sessions, lags=1)
    rows[1]['daily_return'] = D('0.1')
    rows[1]['cash'] += 1
    with pytest.raises(ValueError, match='不一致'):
        sleeve_hac(sleeve, sessions=sessions, lags=1)


def test_actual_sleeve_output_can_feed_hac():
    days = [date(2026, 1, i) for i in range(2, 6)]
    quotes = {(days[1], 'a'): Quote(D(100), D(100), True, True),
              (days[2], 'a'): Quote(D(110), D(110), True, True),
              (days[3], 'a'): Quote(D(110), D(110), True, True)}
    signal = Signal(days[0], datetime.fromisoformat('2026-01-02T21:00:00+08:00'), ('a',))
    sleeve = evaluate(sessions=days, signals=[signal], quotes=quotes, holding_sessions=2,
                      initial_cash=D(1000), costs=CostPolicy(0, 0, 0, D(0)))
    actual = sleeve_hac(sleeve, sessions=[d.isoformat() for d in days], lags=1)
    assert actual['n'] == 4
    assert actual['mean'] == D('0.0125')
    assert actual['promotion_eligible'] is False


def test_h20_interleaved_sleeves_feed_pbo_with_costs():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(80)]
    tz = timezone(timedelta(hours=8))
    quotes = {}
    for i, day in enumerate(days):
        for symbol, price in (('a', 100 + (i * i + 3 * i) % 23),
                              ('b', 120 + (3 * i * i + 7 * i) % 29)):
            quotes[(day, symbol)] = Quote(D(price), D(price), True, True)
    costs = CostPolicy(5, 30, 5, D(1))
    sleeves = {}
    for symbol in ('a', 'b'):
        signals = [Signal(day, datetime(day.year, day.month, day.day, 21, tzinfo=tz), (symbol,))
                   for day in days[:59]]
        sleeves[symbol] = evaluate(sessions=days, signals=signals, quotes=quotes, holding_sessions=20,
                                   initial_cash=D(100000), costs=costs)
        assert len(sleeves[symbol]['trade_outcomes']) == 59
        assert sleeves[symbol]['unsettled_positions'] == 0
        assert sum(row['commission'] + row['tax'] for row in sleeves[symbol]['daily']) > 0
    result = sleeves_cscv_pbo(sleeves, sessions=[day.isoformat() for day in days], blocks=4)
    assert result['splits'] == 6 and D(0) <= result['pbo'] <= D(1)
    assert result['candidate_only'] and not result['promotion_eligible']


def test_cscv_detects_reversal_and_rejects_missing_or_ambiguous():
    days = [f'2026-01-0{i}' for i in range(1, 5)]
    a = dict(zip(days, map(D, ['0.1', '0.2', '-0.1', '-0.2'])))
    b = dict(zip(days, map(D, ['-0.1', '-0.2', '0.1', '0.2'])))
    result = cscv_pbo({'a': a, 'b': b}, blocks=2)
    assert result['pbo'] == 1
    assert result['splits'] == 2
    assert {x['winner'] for x in result['details']} == {'a', 'b'}
    with pytest.raises(ValueError, match='對齊'):
        cscv_pbo({'a': a, 'b': {k: v for k, v in b.items() if k != days[-1]}}, blocks=2)
    with pytest.raises(ValueError, match='同分'):
        cscv_pbo({'a': a, 'b': a}, blocks=2)
    with pytest.raises(ValueError, match='組合數'):
        cscv_pbo({'a': a, 'b': b}, blocks=2, max_splits=1)


def test_sleeve_cscv_requires_shared_calendar_and_stress():
    days = [f'2026-01-0{i}' for i in range(1, 5)]
    def sleeve(values, stress):
        return {'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                'delisting_stress': stress, 'initial_cash': D(1000), 'open_receivables': [], 'trade_outcomes': [],
                'slippage_mode': 'fixed',
                'evaluation_contract': {'holding_sessions': 20, 'initial_cash': D(1000), 'commission_bp': 5,
                                        'sell_tax_bp': 30, 'slippage_bp': 5, 'minimum_commission': D(1),
                                        'slippage_mode': 'fixed'},
                'daily': ledger([D(value) for value in values])}
    a = sleeve(['0.1', '0.2', '-0.1', '-0.2'], 'loss_50_pct')
    b = sleeve(['-0.1', '-0.2', '0.1', '0.2'], 'loss_50_pct')
    assert sleeves_cscv_pbo({'a': a, 'b': b}, sessions=days, blocks=2)['pbo'] == 1
    b['evaluation_contract']['holding_sessions'] = 5
    with pytest.raises(ValueError, match='契約不同'):
        sleeves_cscv_pbo({'a': a, 'b': b}, sessions=days, blocks=2)
    b['evaluation_contract']['holding_sessions'] = 20
    b['evaluation_contract']['commission_bp'] = 7
    with pytest.raises(ValueError, match='契約不同'):
        sleeves_cscv_pbo({'a': a, 'b': b}, sessions=days, blocks=2)
    b['evaluation_contract']['commission_bp'] = 5
    b['delisting_stress'] = 'loss_85_pct'
    with pytest.raises(ValueError, match='情境不同'):
        sleeves_cscv_pbo({'a': a, 'b': b}, sessions=days, blocks=2)
    b['delisting_stress'] = 'loss_50_pct'
    b['daily'].pop()
    with pytest.raises(ValueError, match='日期'):
        sleeves_cscv_pbo({'a': a, 'b': b}, sessions=days, blocks=2)


def test_nonfinite_float_constant_and_invalid_lag_fail_closed():
    for values in ([D('0'), D('NaN')], [0.0, 0.1], [D('0'), D('-1.01')], [D('0.1')] * 3):
        with pytest.raises(ValueError):
            newey_west_mean(values, lags=1)
    with pytest.raises(ValueError):
        newey_west_mean([D('0'), D('0.1')], lags=2)


def test_dsr_sensitivity_penalizes_more_assumed_trials_and_is_scale_invariant():
    values = list(map(D, ['0.01', '-0.01', '0.02', '0.00', '0.01', '0.03']))
    one = deflated_sharpe_sensitivity(values, independent_trials=2, trial_sharpe_std=D('0.1'), assumption_id='test')
    many = deflated_sharpe_sensitivity(values, independent_trials=100, trial_sharpe_std=D('0.1'), assumption_id='test')
    scaled = deflated_sharpe_sensitivity([v * 2 for v in values], independent_trials=2,
                                          trial_sharpe_std=D('0.1'), assumption_id='test')
    assert many['benchmark_sharpe'] > one['benchmark_sharpe']
    assert many['dsr'] < one['dsr']
    assert one['dsr'] == scaled['dsr']
    assert one['promotion_eligible'] is False


def test_dsr_rejects_missing_assumptions_and_degenerate_sample():
    values = [D('0'), D('0.01'), D('-0.01'), D('0.02')]
    for kwargs in ({'independent_trials': 1, 'trial_sharpe_std': D('0.1'), 'assumption_id': 'x'},
                   {'independent_trials': 2, 'trial_sharpe_std': D('0'), 'assumption_id': 'x'},
                   {'independent_trials': 2, 'trial_sharpe_std': D('0.1'), 'assumption_id': ''}):
        with pytest.raises(ValueError):
            deflated_sharpe_sensitivity(values, **kwargs)
    with pytest.raises(ValueError, match='變異數'):
        deflated_sharpe_sensitivity([D('0.01')] * 4, independent_trials=2,
                                    trial_sharpe_std=D('0.1'), assumption_id='x')
