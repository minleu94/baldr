from datetime import date, datetime
from decimal import Decimal as D

import pytest

from ml_module.research_frozen_evaluation import freeze_predictions
from ml_module.research_frozen_sleeve_bridge import signals_from_frozen
from ml_module.research_sleeve_backtest import CostPolicy, Quote, evaluate


def test_frozen_top_n_to_sleeve_without_outcome_or_substitution():
    days = [date(2026, 1, i) for i in (2, 3, 4, 5)]
    stamp = datetime.fromisoformat('2026-01-02T21:00:00+08:00')
    rows = [{'decision_at': stamp, 'symbol': s, 'features': (D(i),)} for s, i in [('a', 1), ('b', 2)]]
    raw, digest = freeze_predictions(rows, {(stamp, 'a'): D(1), (stamp, 'b'): D(2)},
                                     model_spec_sha256='a' * 64, feature_names=['x'])
    kwargs = dict(top_n=1, sessions=days, decision_sessions=[days[0]])
    result = signals_from_frozen(raw, digest, **kwargs)
    assert result['signals'][0].symbols == ('b',)
    quotes = {(days[i], 'b'): Quote(D(100), D(100), True, True) for i in (1, 2)}
    backtest = evaluate(sessions=days, signals=result['signals'], quotes=quotes, holding_sessions=1,
                        initial_cash=D(1000), costs=CostPolicy(0, 0, 0, D(0)))
    assert backtest['trade_outcomes'][0]['symbol'] == 'b'
    with pytest.raises(ValueError, match='scope'):
        signals_from_frozen(raw + b' ', digest, **kwargs)
    with pytest.raises(ValueError, match='coverage'):
        signals_from_frozen(raw, digest, **{**kwargs, 'decision_sessions': [days[0], days[1]]})
    with pytest.raises(ValueError, match='insufficient'):
        signals_from_frozen(raw, digest, **{**kwargs, 'top_n': 3})
