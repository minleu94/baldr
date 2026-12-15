from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
from dataclasses import replace

import pytest

from ml_module.research_liquidity_slippage import TurnoverEvidence, estimate_slippage
from ml_module.research_sleeve_backtest import CostPolicy, Quote, Signal, evaluate


def test_prior_turnover_drives_preopen_sensitivity_and_sleeve_cost():
    tz = timezone(timedelta(hours=8))
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(5)]
    stamp = datetime(2026, 1, 3, 21, tzinfo=tz)
    history = [TurnoverEvidence('a', d, D('100000000'), datetime(d.year, d.month, d.day, 21, tzinfo=tz), 'proof')
               for d in days[:3]]
    args = dict(symbol='a', execution_day=days[3], side='buy', decision_at=stamp, sessions=days, prior_sessions=days[:3], history=history,
                order_notional_twd=D('1000000'), base_bp=2, bp_per_one_percent=20, max_bp=100,
                policy_id='synthetic-only', evidence_verified=lambda row, cutoff: True)
    result = estimate_slippage(**args)
    assert result['estimate'].basis_points == 22 and result['participation_percent'] == 1
    assert result['promotion_eligible'] is False
    assert estimate_slippage(**{**args, 'sessions': days[:4]})['estimate'] == result['estimate']
    later = replace(history[-1], available_at=datetime(2026, 1, 4, 9, 0, 1, tzinfo=tz))
    with pytest.raises(ValueError, match='當時不可用'):
        estimate_slippage(**{**args, 'history': [*history[:-1], later]})
    with pytest.raises(ValueError, match='未驗證'):
        estimate_slippage(**{**args, 'evidence_verified': lambda row, cutoff: False})
    with pytest.raises(ValueError, match='靜默截斷'):
        estimate_slippage(**{**args, 'max_bp': 21})
    signal = Signal(days[2], stamp, ('a',))
    quotes = {(days[3], 'a'): Quote(D(100), D(100), True, True),
              (days[4], 'a'): Quote(D(100), D(100), True, True)}
    buy = result['estimate']
    sell_history = [*history[1:], TurnoverEvidence('a', days[3], D('100000000'),
                    datetime(2026, 1, 4, 21, tzinfo=tz), 'proof')]
    sell = estimate_slippage(**{**args, 'execution_day': days[4], 'side': 'sell', 'decision_at': sell_history[-1].available_at,
                                'prior_sessions': days[1:4], 'history': sell_history})['estimate']
    sleeve = evaluate(sessions=days, signals=[signal], quotes=quotes, holding_sessions=1,
                      initial_cash=D('1000000'), costs=CostPolicy(0, 0, 0, D(0)),
                      liquidity_slippage={(days[3], 'a', 'buy'): buy, (days[4], 'a', 'sell'): sell})
    assert sleeve['daily'][-1]['nav'] < D('1000000')
    assert sleeve['daily'][3]['slippage_applied'][0]['basis_points'] == 22
    assert sleeve['daily'][3]['slippage_applied'][0]['max_notional_twd'] == D('1000000')
    with pytest.raises(ValueError, match='超過滑價估算預算'):
        evaluate(sessions=days, signals=[signal], quotes=quotes, holding_sessions=1,
                 initial_cash=D('2000000'), costs=CostPolicy(0, 0, 0, D(0)),
                 liquidity_slippage={(days[3], 'a', 'buy'): buy, (days[4], 'a', 'sell'): sell})
    with pytest.raises(ValueError, match='緊鄰'):
        estimate_slippage(**{**args, 'prior_sessions': days[:2], 'history': history[:2]})
    for wrong in (replace(buy, symbol='b'), replace(buy, execution_day=days[4]), replace(buy, side='sell')):
        with pytest.raises(ValueError, match='滑價估計'):
            evaluate(sessions=days, signals=[signal], quotes=quotes, holding_sessions=1,
                     initial_cash=D('1000000'), costs=CostPolicy(0, 0, 0, D(0)),
                     liquidity_slippage={(days[3], 'a', 'buy'): wrong, (days[4], 'a', 'sell'): sell})
