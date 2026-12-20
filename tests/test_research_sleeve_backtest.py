from datetime import date, datetime
from decimal import Decimal

import pytest

from ml_module.research_sleeve_backtest import CostPolicy, ExitEvent, Quote, Signal, SlippageEstimate, evaluate
from ml_module.research_outcome_labels import label_sleeve_trade
from ml_module.research_capital_exchange import CapitalExchange


def q(open_, close=None, *, tradable=True, action_clear=True):
    return Quote(Decimal(str(open_)), Decimal(str(open_ if close is None else close)), tradable, action_clear)


def signal(day, symbol):
    return Signal(date.fromisoformat(day), datetime.fromisoformat(day + "T21:00:00+08:00"), (symbol,))


def test_last_session_signal_requires_next_session():
    days = [date(2026, 1, 2), date(2026, 1, 3)]
    args = dict(signals=[signal("2026-01-03", "a")], quotes={}, holding_sessions=1,
                initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)))
    with pytest.raises(ValueError, match="缺少下一交易日"):
        evaluate(sessions=days, **args)
    result = evaluate(sessions=days + [date(2026, 1, 4)],
                      **{**args, "quotes": {(date(2026, 1, 4), "a"): q(100)}})
    altered = evaluate(sessions=days + [date(2026, 1, 4)],
                       **{**args, "quotes": {(date(2026, 1, 4), "a"): q(200)}})
    assert result["daily"][:2] == altered["daily"][:2]
    assert result["daily"][1]["gross_turnover"] == 0
    assert result["daily"][2]["gross_turnover"] == Decimal(1000)


def test_two_sleeves_track_cash_and_holding_period():
    days = [date.fromisoformat(f"2026-01-0{i}") for i in (2, 3, 4, 5)]
    quotes = {(days[1], "a"): q(100), (days[2], "a"): q(110), (days[2], "b"): q(100),
              (days[3], "a"): q(110), (days[3], "b"): q(100)}
    result = evaluate(sessions=days, signals=[signal("2026-01-02", "a"), signal("2026-01-03", "b")],
                      quotes=quotes, holding_sessions=2, initial_cash=Decimal(1000),
                      costs=CostPolicy(0, 0, 0, Decimal(0)))
    assert [x["nav"] for x in result["daily"]] == [Decimal(1000), Decimal(1000), Decimal(1050), Decimal(1050)]
    assert result["daily"][-1]["gross_turnover"] == Decimal(550)
    assert result["unsettled_positions"] == 1


def test_minimum_commission_can_prevent_entry_without_redistributing_cash():
    days = [date(2026, 1, 2), date(2026, 1, 3)]
    decision = signal("2026-01-02", "a")
    result = evaluate(
        sessions=days, signals=[Signal(decision.decision_date, decision.available_at, ("a", "b"))],
        quotes={(days[1], "a"): q(90), (days[1], "b"): q(40)},
        holding_sessions=1, initial_cash=Decimal(200), costs=CostPolicy(0, 0, 0, Decimal(20)),
    )
    entry = result["daily"][-1]
    assert entry["skipped_entries"] == [{"sleeve": 0, "symbols": ("a",), "reason": "insufficient_allocation"}]
    assert entry["gross_turnover"] == Decimal(80)
    assert entry["cash"] == Decimal(100)


def test_explicit_costs_are_paid_once_and_unknown_exit_fails():
    days = [date.fromisoformat(f"2026-01-0{i}") for i in (2, 3, 4)]
    args = dict(sessions=days, signals=[signal("2026-01-02", "a")], holding_sessions=1,
                initial_cash=Decimal(1000), costs=CostPolicy(10, 30, 0, Decimal(1)))
    quotes = {(days[1], "a"): q(100), (days[2], "a"): q(110)}
    result = evaluate(**args, quotes=quotes)
    assert result["daily"][-1]["nav"] == Decimal("1085.03")
    assert result["daily"][-1]["commission"] == Decimal(1)
    assert result["daily"][-1]["tax"] == Decimal("2.97")
    trade = result['trade_outcomes'][0]
    assert trade['entry_net_cost'] == Decimal('901')
    assert trade['exit_net_proceeds'] == Decimal('986.03')
    timestamps = dict(entry_at=datetime.fromisoformat('2026-01-03T09:00:00+08:00'),
                      event_at=datetime.fromisoformat('2026-01-04T09:00:00+08:00'),
                      available_at=datetime.fromisoformat('2026-01-04T09:01:00+08:00'),
                      source_ref='test-only')
    before = label_sleeve_trade(trade, **timestamps, known_at=datetime.fromisoformat('2026-01-04T09:00:00+08:00'))
    after = label_sleeve_trade(trade, **timestamps, known_at=datetime.fromisoformat('2026-01-04T09:01:00+08:00'))
    assert before['net_return'] is None
    assert after['net_return'] == Decimal('986.03') / Decimal('901') - 1
    assert after['basis'] == 'simulated_net_cash'
    del quotes[(days[2], "a")]
    with pytest.raises(ValueError, match="缺少可交易狀態"):
        evaluate(**args, quotes=quotes)


def test_fractional_commission_bp_with_whole_twd_truncation():
    days = [date(2026, 1, day) for day in (2, 3, 4)]
    result = evaluate(
        sessions=days,
        signals=[signal("2026-01-02", "a")],
        quotes={(day, "a"): q(100) for day in days[1:]},
        holding_sessions=1,
        initial_cash=Decimal(100100),
        costs=CostPolicy(Decimal("4.98"), 30, 0, Decimal(20), fee_unit_twd=Decimal(1)),
    )
    trade = result["trade_outcomes"][0]
    assert trade["entry_net_cost"] == Decimal(100049)
    assert trade["exit_net_proceeds"] == Decimal(99651)
    assert result["daily"][-1]["nav"] == Decimal(99702)
    assert result["evaluation_contract"]["commission_bp"] == Decimal("4.98")
    assert result["evaluation_contract"]["fee_unit_twd"] == Decimal(1)


def test_halt_defers_exit_marks_stale_and_skips_reinvestment_until_resumption():
    days = [date.fromisoformat(f"2026-01-0{i}") for i in (2, 3, 4, 5)]
    quotes = {(days[1], "a"): q(100), (days[2], "a"): Quote(None, None, False, True),
              (days[3], "a"): q(110), (days[3], "c"): q(100)}
    result = evaluate(sessions=days, signals=[signal("2026-01-02", "a"), signal("2026-01-03", "b"),
                                            signal("2026-01-04", "c")], quotes=quotes,
                      holding_sessions=1, initial_cash=Decimal(1000),
                      costs=CostPolicy(0, 0, 0, Decimal(0)))
    paused, resumed = result["daily"][2:]
    assert paused["nav"] == Decimal(1000)
    assert paused["gross_turnover"] == 0
    assert paused["pending_exits"] == [{"sleeve": 0, "symbol": "a"}]
    assert paused["stale_marks"] == [{"sleeve": 0, "symbol": "a"}]
    assert paused["skipped_entries"][0]["reason"] == "pending_exit"
    assert resumed["nav"] == Decimal(1100)
    assert resumed["gross_turnover"] == Decimal(2200)
    assert result["holdings"] == [{"c": 11}]


def test_locked_entry_stays_cash_without_redistributing():
    days = [date(2026, 1, 2), date(2026, 1, 3)]
    sig = Signal(days[0], datetime.fromisoformat("2026-01-02T21:00:00+08:00"), ("a", "b"))
    result = evaluate(sessions=days, signals=[sig], quotes={(days[1], "a"): Quote(None, None, False, True),
                      (days[1], "b"): q(100)}, holding_sessions=1, initial_cash=Decimal(1000),
                      costs=CostPolicy(0, 0, 0, Decimal(0)))
    assert result["holdings"] == [{"b": 5}]
    assert result["daily"][-1]["cash"] == Decimal(500)
    assert result["daily"][-1]["skipped_entries"][0]["reason"] == "not_tradable"


def test_cross_symbol_exchange_moves_holdings_before_exit_and_keeps_label_pending():
    days = [date(2026, 1, 2), date(2026, 1, 3), date(2026, 1, 4)]
    event = CapitalExchange('old', datetime.fromisoformat('2026-01-04T09:00:00+08:00'),
                            datetime.fromisoformat('2026-01-02T10:00:00+08:00'),
                            None, 1, 1, Decimal(0),
                            'synthetic', new_symbol='new')
    args = dict(sessions=days, signals=[signal('2026-01-02', 'old')], holding_sessions=1,
                initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)),
                capital_exchanges={(days[2], 'old'): event}, capital_evidence_verified=lambda item, when: True)
    quotes = {(days[1], 'old'): q(100), (days[2], 'new'): q(110)}
    result = evaluate(**args, quotes=quotes)
    assert result['daily'][-1]['nav'] == Decimal(1100)
    assert result['daily'][-1]['capital_exchanges'][0]['new_symbol'] == 'new'
    assert result['trade_outcomes'][0]['symbol'] == 'old'
    assert result['trade_outcomes'][0]['exit_symbol'] == 'new'
    assert result['trade_outcomes'][0]['state'] == 'pending'
    assert result['trade_outcomes'][0]['corporate_label_unresolved']
    from ml_module.research_capital_trade_reconciliation import reconcile_capital_trade
    proof = datetime.fromisoformat('2026-01-04T10:00:00+08:00')
    fixed = reconcile_capital_trade(result['trade_outcomes'][0], [], verified_available_at=proof, known_at=proof,
                                    sale_verified=lambda trade, at: trade['exit_symbol'] == 'new',
                                    exchange_verified=lambda item, at: True)
    assert fixed['exit_net_proceeds'] == Decimal(1100) and fixed['symbol'] == 'old'
    with pytest.raises(ValueError, match='sale symbol'):
        reconcile_capital_trade({**result['trade_outcomes'][0], 'exit_symbol': 'other'}, [],
                                verified_available_at=proof, known_at=proof,
                                sale_verified=lambda *args: True, exchange_verified=lambda *args: True)
    with pytest.raises(ValueError, match='缺少可交易狀態'):
        evaluate(**args, quotes={(days[1], 'old'): q(100)})
    both = Signal(days[0], datetime.fromisoformat('2026-01-02T21:00:00+08:00'), ('old', 'new'))
    with pytest.raises(ValueError, match='代號與既有部位'):
        evaluate(**{**args, 'signals': [both]}, quotes={**quotes, (days[1], 'new'): q(100)})


def test_delisting_stresses_are_separate_and_do_not_claim_actual_value():
    days = [date(2026, 1, 2), date(2026, 1, 3), date(2026, 1, 4)]
    event = ExitEvent(days[2], datetime.fromisoformat("2026-01-04T08:30:00+08:00"), "delisted_unknown", "notice")
    args = dict(sessions=days, signals=[signal("2026-01-02", "a")], quotes={(days[1], "a"): q(100)},
                holding_sessions=1, initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)),
                exit_events={(days[2], "a"): event}, exit_evidence_verified=lambda item, when: True)
    unresolved = evaluate(**args)
    assert unresolved['holdings'] == [{'a': 10}]
    assert unresolved['unsettled_positions'] == 1
    assert unresolved['daily'][-1]['pending_exits'] == [{'sleeve': 0, 'symbol': 'a'}]
    assert unresolved['daily'][-1]['stale_marks'] == [{'sleeve': 0, 'symbol': 'a'}]
    assert unresolved['unresolved_delistings'][0]['symbol'] == 'a'
    assert unresolved['unresolved_delistings'][0]['state'] == 'delisted_unknown'
    assert unresolved['unresolved_delistings'][0]['shares'] == 10
    assert unresolved['trade_outcomes'] == []
    mild = evaluate(**args, delisting_stress="loss_50_pct")
    severe = evaluate(**args, delisting_stress="loss_85_pct")
    assert mild["daily"][-1]["nav"] == Decimal(500)
    assert severe["daily"][-1]["nav"] == Decimal(150)
    assert mild["daily"][:-1] == severe["daily"][:-1]
    assert mild["daily"][-1]["settlements"][0]["basis"] == "loss_50_pct"
    assert mild["unsettled_positions"] == 0
    trade = severe['trade_outcomes'][0]
    assert trade['state'] == 'delisted_unknown' and trade['exit_net_proceeds'] is None
    result = label_sleeve_trade(trade, entry_at=datetime.fromisoformat('2026-01-03T09:00:00+08:00'),
                                event_at=datetime.fromisoformat('2026-01-04T09:00:00+08:00'),
                                available_at=datetime.fromisoformat('2026-01-04T09:01:00+08:00'),
                                known_at=datetime.fromisoformat('2026-01-04T09:01:00+08:00'), source_ref='test')
    assert result['net_return'] == Decimal('-0.85') and result['basis'] == 'loss_85_pct'
    with pytest.raises(ValueError, match='stress proceeds'):
        label_sleeve_trade({**trade, 'assumed_proceeds': Decimal(1)},
                           entry_at=datetime.fromisoformat('2026-01-03T09:00:00+08:00'),
                           event_at=datetime.fromisoformat('2026-01-04T09:00:00+08:00'),
                           available_at=datetime.fromisoformat('2026-01-04T09:01:00+08:00'),
                           known_at=datetime.fromisoformat('2026-01-04T09:01:00+08:00'), source_ref='test')


def test_unknown_delisting_remains_open_and_cannot_become_realized_performance():
    from ml_module.research_daily_diagnostics import sleeve_returns

    days = [date(2026, 1, i) for i in (2, 3, 4, 5)]
    event = ExitEvent(days[2], datetime.fromisoformat('2026-01-04T08:30:00+08:00'),
                      'delisted_unknown', 'synthetic-notice')
    args = dict(sessions=days, signals=[signal('2026-01-02', 'a'), signal('2026-01-04', 'b')],
                holding_sessions=1, initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)),
                exit_events={(days[2], 'a'): event}, exit_evidence_verified=lambda item, when: True)
    quotes = {(days[1], 'a'): q(100), (days[3], 'a'): q(200), (days[3], 'b'): q(100)}
    result = evaluate(**args, quotes=quotes)
    assert result['holdings'] == [{'a': 10}] and result['trade_outcomes'] == []
    assert [d['pending_exits'] for d in result['daily'][2:]] == [[{'sleeve': 0, 'symbol': 'a'}]] * 2
    assert result['daily'][-1]['skipped_entries'][0]['reason'] == 'pending_exit'
    assert result['daily'][-1]['market_value'] == Decimal(1000)
    assert result['daily'][-1]['stale_marks'] == [{'sleeve': 0, 'symbol': 'a'}]
    with pytest.raises(ValueError, match='陳舊估值'):
        sleeve_returns(result, sessions=[day.isoformat() for day in days])
    changed = evaluate(**args, quotes={**quotes, (days[3], 'a'): q(300)})
    assert result['daily'] == changed['daily']


def test_later_verified_cash_settlement_resolves_unknown_delisting():
    days = [date(2026, 1, i) for i in (2, 3, 4, 5)]
    unknown = ExitEvent(days[2], datetime.fromisoformat('2026-01-04T08:30:00+08:00'),
                        'delisted_unknown', 'synthetic-delisting')
    cash = ExitEvent(days[3], datetime.fromisoformat('2026-01-05T08:30:00+08:00'),
                     'corporate_action', 'synthetic-payment', Decimal(40),
                     datetime.fromisoformat('2026-01-05T09:00:00+08:00'))
    args = dict(sessions=days, signals=[signal('2026-01-02', 'a')], quotes={(days[1], 'a'): q(100)},
                holding_sessions=1, initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)),
                exit_evidence_verified=lambda event, when: True)
    unresolved = evaluate(**args, exit_events={(days[2], 'a'): unknown})
    resolved = evaluate(**args, exit_events={(days[2], 'a'): unknown, (days[3], 'a'): cash})
    assert resolved['daily'][:3] == unresolved['daily'][:3]
    assert resolved['holdings'] == [{}] and resolved['unresolved_delistings'] == []
    assert resolved['trade_outcomes'][0]['exit_net_proceeds'] == Decimal(400)
    assert resolved['trade_outcomes'][0]['state'] == 'corporate_action'


def test_actual_settlement_requires_preopen_evidence_and_net_cash():
    days = [date(2026, 1, 2), date(2026, 1, 3), date(2026, 1, 4)]
    event = ExitEvent(days[2], datetime.fromisoformat("2026-01-04T08:30:00+08:00"),
                      "corporate_action", "notice", Decimal(90), datetime.fromisoformat("2026-01-04T09:00:00+08:00"))
    args = dict(sessions=days, signals=[signal("2026-01-02", "a")], quotes={(days[1], "a"): q(100)},
                holding_sessions=2, initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)))
    with pytest.raises(ValueError, match='尚未驗證'):
        evaluate(**args, exit_events={(days[2], "a"): event})
    with pytest.raises(ValueError, match='尚未驗證'):
        evaluate(**args, exit_events={(days[2], "a"): event}, exit_evidence_verified=lambda item, when: False)
    observed = []
    result = evaluate(**args, exit_events={(days[2], "a"): event},
                      exit_evidence_verified=lambda item, when: observed.append(when) or True)
    assert observed == [datetime.fromisoformat('2026-01-04T09:00:00+08:00')]
    assert result["daily"][-1]["nav"] == Decimal(950)
    assert result["daily"][-1]["settlements"][0]["basis"] == "supplied_net_cash"
    late = ExitEvent(days[2], datetime.fromisoformat("2026-01-04T09:01:00+08:00"),
                     "corporate_action", "notice", Decimal(90), datetime.fromisoformat("2026-01-04T09:00:00+08:00"))
    with pytest.raises(ValueError, match="時鐘"):
        evaluate(**args, exit_events={(days[2], "a"): late})


def test_exit_event_must_be_verified_before_blocking_a_new_entry():
    days = [date(2026, 1, 2), date(2026, 1, 3)]
    event = ExitEvent(days[1], datetime.fromisoformat('2026-01-03T08:30:00+08:00'),
                      'delisted_unknown', 'notice')
    args = dict(sessions=days, signals=[signal('2026-01-02', 'a')], quotes={}, holding_sessions=1,
                initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)),
                exit_events={(days[1], 'a'): event})
    with pytest.raises(ValueError, match='尚未驗證'):
        evaluate(**args)
    result = evaluate(**args, exit_evidence_verified=lambda item, when: True)
    assert result['daily'][-1]['skipped_entries'][0]['reason'] == 'exit_event'
    assert result['daily'][-1]['cash'] == Decimal(1000)


def test_merger_cash_is_receivable_until_the_verified_payment_clock():
    days = [date(2026, 1, n) for n in (2, 3, 4, 5)]
    payment = datetime.fromisoformat('2026-01-05T09:00:00+08:00')
    event = ExitEvent(days[2], datetime.fromisoformat('2026-01-04T08:30:00+08:00'),
                      'corporate_action', 'notice', Decimal(90), payment)
    args = dict(sessions=days, signals=[signal('2026-01-02', 'a'), signal('2026-01-03', 'b')],
                quotes={(days[1], 'a'): q(100), (days[2], 'b'): q(100)}, holding_sessions=1, initial_cash=Decimal(1000),
                costs=CostPolicy(0, 0, 0, Decimal(0)), exit_events={(days[2], 'a'): event},
                exit_evidence_verified=lambda item, when: True)
    result = evaluate(**args)
    assert result['daily'][2]['cash'] == 0
    assert result['daily'][2]['receivable'] == Decimal(900)
    assert result['daily'][2]['gross_turnover'] == 0
    assert result['daily'][2]['settlements'][0]['net_proceeds'] is None
    assert result['daily'][3]['cash'] == Decimal(900)
    assert result['daily'][3]['receivable'] == 0
    trade = result['trade_outcomes'][0]
    assert trade['state'] == 'corporate_action' and trade['settlement_available_at'] == payment
    with pytest.raises(ValueError, match='not yet available'):
        label_sleeve_trade(trade, entry_at=datetime.fromisoformat('2026-01-03T09:00:00+08:00'),
                           event_at=datetime.fromisoformat('2026-01-04T09:00:00+08:00'),
                           available_at=datetime.fromisoformat('2026-01-04T09:00:00+08:00'),
                           known_at=payment, source_ref='test')
    missing_clock = ExitEvent(days[2], datetime.fromisoformat('2026-01-04T08:30:00+08:00'),
                              'corporate_action', 'notice', Decimal(90))
    with pytest.raises(ValueError, match='現金可用時鐘'):
        evaluate(**{**args, 'exit_events': {(days[2], 'a'): missing_clock}})


def test_future_prices_do_not_change_prior_nav():
    days = [date.fromisoformat(f"2026-01-0{i}") for i in (2, 3, 4)]
    args = dict(sessions=days, signals=[signal("2026-01-02", "a")], holding_sessions=1,
                initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)))
    prices = {(days[1], "a"): q(100), (days[2], "a"): q(110)}
    first = evaluate(**args, quotes=prices)["daily"]
    prices[(days[2], "a")] = q(80)
    second = evaluate(**args, quotes=prices)["daily"]
    assert first[:2] == second[:2]
    assert first[-1]["nav"] != second[-1]["nav"]


def test_per_trade_slippage_requires_preopen_estimates():
    days = [date(2026, 1, n) for n in (2, 3, 4)]
    args = dict(sessions=days, signals=[signal('2026-01-02', 'a')], holding_sessions=1,
                initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)),
                quotes={(days[1], 'a'): q(100), (days[2], 'a'): q(100)})
    estimates = {(days[1], 'a', 'buy'): SlippageEstimate(10, datetime.fromisoformat('2026-01-02T21:00:00+08:00'), 'buy'),
                 (days[2], 'a', 'sell'): SlippageEstimate(20, datetime.fromisoformat('2026-01-03T21:00:00+08:00'), 'sell')}
    result = evaluate(**args, liquidity_slippage=estimates)
    assert result['daily'][-1]['nav'] == Decimal('997.30')
    assert result['daily'][1]['slippage_applied'][0]['basis_points'] == 10
    assert result['daily'][2]['slippage_applied'][0]['basis_points'] == 20
    assert result['daily'][2]['slippage_applied'][0]['source_ref'] == 'sell'
    late = dict(estimates)
    late[(days[1], 'a', 'buy')] = SlippageEstimate(10, datetime.fromisoformat('2026-01-03T09:00:01+08:00'), 'late')
    with pytest.raises(ValueError, match='滑價估計'):
        evaluate(**args, liquidity_slippage=late)
    with pytest.raises(ValueError, match='滑價估計'):
        evaluate(**args, liquidity_slippage={})


def test_exchange_shares_and_cash_receivable_do_not_fund_early_trades():
    from dataclasses import replace
    days = [date(2026, 1, n) for n in (2, 3, 4, 5)]
    exchange = CapitalExchange('a', datetime.fromisoformat('2026-01-04T09:00:00+08:00'),
                               datetime.fromisoformat('2026-01-03T20:00:00+08:00'),
                               datetime.fromisoformat('2026-01-05T09:00:00+08:00'),
                               950, 1000, Decimal('.5'), 'synthetic')
    args = dict(sessions=days, signals=[signal('2026-01-02', 'a')], holding_sessions=1,
                initial_cash=Decimal(10000), costs=CostPolicy(0, 0, 0, Decimal(0)),
                quotes={(days[1], 'a'): q(10), (days[2], 'a'): q(10)},
                capital_evidence_verified=lambda item, at: True)
    result = evaluate(**args, capital_exchanges={(days[2], 'a'): exchange})
    assert result['daily'][2]['cash'] == Decimal(9500)
    assert result['daily'][2]['receivable'] == Decimal(500)
    assert result['daily'][2]['nav'] == Decimal(10000)
    assert result['daily'][3]['cash'] == Decimal(10000) and result['daily'][3]['receivable'] == 0
    assert result['trade_outcomes'][0]['state'] == 'pending'
    assert result['trade_outcomes'][0]['exit_net_proceeds'] is None
    from ml_module.research_capital_trade_reconciliation import (CashPaymentEvidence, reconcile_capital_trade,
                                                                  reconcile_capital_sleeve)
    payment = CashPaymentEvidence('a', 'synthetic', Decimal(500),
                                  datetime.fromisoformat('2026-01-05T09:00:00+08:00'),
                                  datetime.fromisoformat('2026-01-05T09:05:00+08:00'), 'payment-proof')
    cutoff = datetime.fromisoformat('2026-01-05T09:05:00+08:00')
    verify = dict(sale_verified=lambda *args: True, exchange_verified=lambda *args: True,
                  payment_verified=lambda *args: True)
    trade = result['trade_outcomes'][0]
    reconciled = reconcile_capital_trade(trade, [payment], verified_available_at=cutoff, known_at=cutoff, **verify)
    assert reconciled['exit_net_proceeds'] == Decimal(10000) and trade['state'] == 'pending'
    label_args = dict(entry_at=datetime.fromisoformat('2026-01-03T09:00:00+08:00'),
                      event_at=datetime.fromisoformat('2026-01-04T09:00:00+08:00'),
                      available_at=cutoff, known_at=cutoff, source_ref='sale-proof')
    assert label_sleeve_trade(reconciled, **label_args)['net_return'] == 0
    with pytest.raises(ValueError, match='not yet available'):
        label_sleeve_trade(reconciled, **{**label_args, 'available_at': payment.paid_at})
    with pytest.raises(ValueError, match='cash payment'):
        reconcile_capital_trade(trade, [], verified_available_at=cutoff, known_at=cutoff, **verify)
    with pytest.raises(ValueError, match='cash payment'):
        reconcile_capital_trade(trade, [replace(payment, amount=Decimal(499))],
                                verified_available_at=cutoff, known_at=cutoff, **verify)
    with pytest.raises(ValueError, match='premature'):
        reconcile_capital_trade(trade, [payment], verified_available_at=cutoff, known_at=payment.paid_at, **verify)
    from ml_module.research_daily_diagnostics import sleeve_returns
    with pytest.raises(ValueError, match='換股'):
        sleeve_returns(result, sessions=[day.isoformat() for day in days])
    trade_key = (0, 'a', days[1], days[2])
    end_of_day = datetime.fromisoformat('2026-01-05T16:00:00+08:00')
    with pytest.raises(ValueError, match='not evidenced when reused'):
        reconcile_capital_sleeve(result, {trade_key: [payment]}, verified_available_at=cutoff,
                                 known_at=end_of_day, **verify)
    on_time_payment = replace(payment, observed_at=payment.paid_at)
    for missing_key in ('open_receivables', 'open_trade_context'):
        incomplete = {k: v for k, v in result.items() if k != missing_key}
        with pytest.raises(ValueError, match='invalid sleeve'):
            reconcile_capital_sleeve(incomplete, {trade_key: [on_time_payment]}, verified_available_at=cutoff,
                                     known_at=end_of_day, **verify)
    fixed_sleeve = reconcile_capital_sleeve(result, {trade_key: [on_time_payment]}, verified_available_at=cutoff,
                                            known_at=end_of_day, **verify)
    assert result['trade_outcomes'][0]['state'] == 'pending'
    assert fixed_sleeve['trade_outcomes'][0]['state'] == 'filled'
    assert len(sleeve_returns(fixed_sleeve, sessions=[day.isoformat() for day in days])) == len(days)
    late_payment = replace(payment, paid_at=datetime.fromisoformat('2026-01-05T09:01:00+08:00'))
    with pytest.raises(ValueError, match='replay required'):
        reconcile_capital_sleeve(result, {trade_key: [late_payment]}, verified_available_at=cutoff,
                                 known_at=end_of_day, **verify)
    revised = replace(exchange, net_cash_per_old_share=Decimal('.4'))
    later = evaluate(**args, capital_exchanges={(days[2], 'a'): revised})
    assert result['daily'][:2] == later['daily'][:2]
    with pytest.raises(ValueError, match='unverified'):
        evaluate(**{**args, 'capital_evidence_verified': None}, capital_exchanges={(days[2], 'a'): exchange})
    reinvest = {**args, 'signals': [signal('2026-01-02', 'a'), signal('2026-01-03', 'b')],
                'quotes': {**args['quotes'], (days[2], 'b'): q(10), (days[3], 'b'): q(10)}}
    result_reinvest = evaluate(**reinvest, capital_exchanges={(days[2], 'a'): exchange})
    assert result_reinvest['daily'][2]['market_value'] == Decimal(9500)
    assert result_reinvest['daily'][2]['cash'] == 0 and result_reinvest['daily'][2]['receivable'] == Decimal(500)


def test_cash_dividend_after_sale_remains_receivable_and_not_reinvested():
    """5483 日期型態的假設案例；價格、淨股利與擷取前時鐘皆為合成。"""
    days = [date.fromisoformat(value) for value in
            ('2022-01-11', '2022-01-12', '2022-01-13', '2022-01-14',
             '2022-01-17', '2022-02-18', '2022-02-21')]
    event = CapitalExchange('a', datetime.fromisoformat('2022-01-13T09:00:00+08:00'),
                            datetime.fromisoformat('2022-01-12T20:00:00+08:00'),
                            datetime.fromisoformat('2022-02-19T00:00:00+08:00'),
                            1, 1, Decimal('3.5'), 'hypothetical-dividend')
    quotes = {(days[1], 'a'): q(100), (days[2], 'a'): q(100), (days[3], 'a'): q(100),
              (days[3], 'b'): q(100), (days[4], 'b'): q(100), (days[5], 'b'): q(100)}
    args = dict(sessions=days, signals=[signal('2022-01-11', 'a'), signal('2022-01-13', 'b')],
                quotes=quotes, holding_sessions=2, initial_cash=Decimal(2000),
                costs=CostPolicy(0, 0, 0, Decimal(0)), capital_exchanges={(days[2], 'a'): event},
                capital_evidence_verified=lambda item, when: True)
    result = evaluate(**args)
    assert result['daily'][2]['receivable'] == Decimal(35)
    assert result['daily'][3]['receivable'] == Decimal(35)
    assert result['daily'][3]['cash'] == Decimal(1000)
    assert result['daily'][3]['market_value'] == Decimal(1000)
    assert result['daily'][5]['receivable'] == Decimal(35)
    assert result['daily'][6]['receivable'] == 0
    assert result['daily'][6]['cash'] == Decimal(2035)
    assert result['trade_outcomes'][0]['state'] == 'pending'
    # 真實來源於 2026 才被擷取時，不能用假設的歷史 available_at 代替。
    from dataclasses import replace
    late = replace(event, available_at=datetime.fromisoformat('2026-12-16T06:09:43+00:00'))
    with pytest.raises(ValueError, match='not available'):
        evaluate(**{**args, 'capital_exchanges': {(days[2], 'a'): late}})


def test_buying_on_ex_date_does_not_create_prior_holder_dividend():
    days = [date.fromisoformat(value) for value in ('2022-01-12', '2022-01-13', '2022-01-14')]
    event = CapitalExchange('a', datetime.fromisoformat('2022-01-13T09:00:00+08:00'),
                            datetime.fromisoformat('2022-01-12T20:00:00+08:00'),
                            datetime.fromisoformat('2022-02-19T00:00:00+08:00'),
                            1, 1, Decimal('3.5'), 'hypothetical-dividend')
    result = evaluate(sessions=days, signals=[signal('2022-01-12', 'a')],
                      quotes={(days[1], 'a'): q(100), (days[2], 'a'): q(100)},
                      holding_sessions=1, initial_cash=Decimal(1000),
                      costs=CostPolicy(0, 0, 0, Decimal(0)),
                      capital_exchanges={(days[1], 'a'): event},
                      capital_evidence_verified=lambda item, when: True)
    assert all(day['receivable'] == 0 for day in result['daily'])
    assert not result['daily'][1]['capital_exchanges']
    assert result['trade_outcomes'][0]['state'] == 'filled'


def test_pending_exit_across_halt_exchanges_shares_before_resumption_sale():
    from ml_module.research_capital_trade_reconciliation import reconcile_capital_sleeve
    from ml_module.research_daily_diagnostics import sleeve_returns

    days = [date.fromisoformat(day) for day in ('2025-03-18', '2025-03-19', '2025-03-20', '2025-03-21',
            '2025-03-24', '2025-03-25', '2025-03-26', '2025-03-27', '2025-03-28', '2025-03-31')]
    pause = Quote(None, None, False, True)
    quotes = {(days[1], 'a'): q(100), (days[-1], 'a'): q(5)}
    quotes.update({(day, 'a'): pause for day in days[2:-1]})
    exchange = CapitalExchange('a', datetime.fromisoformat('2025-03-31T09:00:00+08:00'),
                 datetime.fromisoformat('2025-03-10T09:00:00+08:00'),
                 datetime.fromisoformat('2025-03-31T09:00:00+08:00'), 20, 1, Decimal(0), 'synthetic-split')
    result = evaluate(sessions=days, signals=[signal('2025-03-18', 'a')], quotes=quotes,
                      holding_sessions=2, initial_cash=Decimal(2000), costs=CostPolicy(0, 0, 0, Decimal(0)),
                      capital_exchanges={(days[-1], 'a'): exchange}, capital_evidence_verified=lambda *args: True)
    assert result['daily'][3]['pending_exits'] and result['daily'][3]['stale_marks']
    trade = result['trade_outcomes'][0]
    assert trade['exit_date'] == days[-1] and trade['state'] == 'pending'
    assert trade['capital_exchanges'][0]['new_shares'] == 200
    assert trade['sale_net_before_corporate'] == Decimal(1000)
    cutoff = datetime.fromisoformat('2025-03-31T16:00:00+08:00')
    key = (0, 'a', days[1], days[-1])
    verified = reconcile_capital_sleeve(result, {key: []}, verified_available_at=cutoff, known_at=cutoff,
                                        sale_verified=lambda *args: True, exchange_verified=lambda *args: True)
    assert verified['trade_outcomes'][0]['exit_net_proceeds'] == Decimal(1000)
    with pytest.raises(ValueError, match='陳舊'):
        sleeve_returns(verified, sessions=[day.isoformat() for day in days])


def test_next_day_signal_timestamp_is_rejected():
    days = [date(2026, 1, 2), date(2026, 1, 3)]
    late = Signal(days[0], datetime.fromisoformat("2026-01-03T09:00:00+08:00"), ("a",))
    with pytest.raises(ValueError, match="訊號時鐘"):
        evaluate(sessions=days, signals=[late], quotes={}, holding_sessions=1,
                 initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)))
    early = Signal(days[0], datetime.fromisoformat("2026-01-02T13:29:59+08:00"), ("a",))
    with pytest.raises(ValueError, match="訊號時鐘"):
        evaluate(sessions=days, signals=[early], quotes={}, holding_sessions=1,
                 initial_cash=Decimal(1000), costs=CostPolicy(0, 0, 0, Decimal(0)))
