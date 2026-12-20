"""隔離研究用交錯袖子帳本；停牌估值為暫估，非實際可變現價。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN
from typing import Callable, Literal

from ml_module.research_capital_exchange import CapitalExchange, apply_capital_exchange
from ml_module.research_exit_settlement import settle_exit

TAIPEI = timezone(timedelta(hours=8))
CENT = Decimal("0.01")
BP = Decimal(10000)


@dataclass(frozen=True)
class Quote:
    open: Decimal | None
    close: Decimal | None
    tradable: bool
    action_clear: bool


@dataclass(frozen=True)
class Signal:
    decision_date: date
    available_at: datetime
    symbols: tuple[str, ...]


@dataclass(frozen=True)
class ExitEvent:
    effective_date: date
    available_at: datetime
    kind: Literal["corporate_action", "delisted_unknown"]
    source_ref: str
    net_cash_per_share: Decimal | None = None
    cash_payable_at: datetime | None = None


@dataclass(frozen=True)
class CostPolicy:
    commission_bp: int | Decimal
    sell_tax_bp: int
    slippage_bp: int
    minimum_commission: Decimal
    fee_unit_twd: Decimal = CENT

    def __post_init__(self) -> None:
        if (type(self.commission_bp) not in (int, Decimal)
                or not Decimal(self.commission_bp).is_finite()
                or not 0 <= self.commission_bp < 10000):
            raise ValueError("手續費率必須是範圍內的有限基點")
        if any(type(v) is not int or not 0 <= v < 10000 for v in
               (self.sell_tax_bp, self.slippage_bp)):
            raise ValueError("費率必須是範圍內的整數基點")
        if (type(self.fee_unit_twd) is not Decimal or not self.fee_unit_twd.is_finite()
                or self.fee_unit_twd not in (CENT, Decimal(1))):
            raise ValueError("費稅截位單位須為 NT$0.01 或 NT$1")
        if (not self.minimum_commission.is_finite() or self.minimum_commission < 0
                or self.minimum_commission != self.minimum_commission.quantize(self.fee_unit_twd)):
            raise ValueError("最低手續費無效")


@dataclass(frozen=True)
class SlippageEstimate:
    basis_points: int
    available_at: datetime
    source_ref: str
    max_notional_twd: Decimal | None = None
    symbol: str | None = None
    execution_day: date | None = None
    side: Literal['buy', 'sell'] | None = None


def _slippage(estimates: dict[tuple[date, str, str], SlippageEstimate] | None,
              day: date, symbol: str, side: str, fallback: int) -> int:
    if estimates is None:
        return fallback
    item = estimates.get((day, symbol, side))
    if (item is None or type(item.basis_points) is not int or not 0 <= item.basis_points < 10000
            or item.available_at.utcoffset() is None
            or item.available_at > datetime.combine(day, time(9), TAIPEI)
            or not isinstance(item.source_ref, str) or not item.source_ref.strip()
            or (item.max_notional_twd is not None and (not isinstance(item.max_notional_twd, Decimal)
                or not item.max_notional_twd.is_finite() or item.max_notional_twd <= 0))
            or (any(value is not None for value in (item.symbol, item.execution_day, item.side, item.max_notional_twd))
                and (item.symbol != symbol or item.execution_day != day or item.side != side))):
        raise ValueError(f"缺少開盤前可用的滑價估計: {day} {symbol} {side}")
    return item.basis_points


def _check_slippage_notional(estimates: dict[tuple[date, str, str], SlippageEstimate] | None,
                             day: date, symbol: str, side: str, notional: Decimal) -> None:
    if estimates is not None:
        limit = estimates[(day, symbol, side)].max_notional_twd
        if limit is not None and notional > limit:
            raise ValueError(f"交易金額超過滑價估算預算: {day} {symbol} {side}")


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_DOWN)


def _commission(gross: Decimal, policy: CostPolicy) -> Decimal:
    fee = (gross * policy.commission_bp / BP).quantize(policy.fee_unit_twd, rounding=ROUND_DOWN)
    return max(policy.minimum_commission, fee)


def _quote(quotes: dict[tuple[date, str], Quote], day: date, symbol: str) -> Quote:
    q = quotes.get((day, symbol))
    if (q is None or type(q.tradable) is not bool or type(q.action_clear) is not bool
            or not q.action_clear
            or (q.tradable and (q.open is None or q.close is None or not q.open.is_finite()
                                or not q.close.is_finite() or q.open <= 0 or q.close <= 0))):
        raise ValueError(f"缺少可交易狀態、無公司行動證據或有效報價: {day} {symbol}")
    return q


def evaluate(*, sessions: list[date], signals: list[Signal], quotes: dict[tuple[date, str], Quote],
             holding_sessions: int, initial_cash: Decimal, costs: CostPolicy,
             exit_events: dict[tuple[date, str], ExitEvent] | None = None,
             delisting_stress: str | None = None,
             exit_evidence_verified: Callable[[ExitEvent, datetime], bool] | None = None,
             liquidity_slippage: dict[tuple[date, str, str], SlippageEstimate] | None = None,
             capital_exchanges: dict[tuple[date, str], CapitalExchange] | None = None,
             capital_evidence_verified: Callable[[CapitalExchange, datetime], bool] | None = None) -> dict:
    """T 日收盤後名單於 T+1 開盤買入，持有 H 交易區間後退出。

    使用者須提供完整交易日曆與可驗行情；本函式不驗證來源憑證。
    每 H 日更新一個袖子。可驗不可交易時保留持倉並用最後收盤價暫估；
    待退出持倉每日重試，未清空前不投入新訊號。公司行動須為整筆部位已可
    領取之淨回收，非單純股利；現金須有明確可用時鐘，付款前列應收且不可交易。
    當日須經呼叫端憑證驗證，來源參考本身不構成驗證。
    下市壓力非實際回收；驗證器須核實事件與時鐘，而非假設回收額。
    提供逐筆滑價時，所有買賣須有開盤前可用估計；估計與容量由呼叫端驗證。
    """
    if (type(holding_sessions) is not int or holding_sessions <= 0 or len(sessions) < 2
            or sessions != sorted(set(sessions)) or not initial_cash.is_finite() or initial_cash <= 0
            or initial_cash != _money(initial_cash)):
        raise ValueError("無效的交易日、天期或資金")
    by_day: dict[date, Signal] = {}
    events = exit_events or {}
    events_by_day: dict[date, list[tuple[str, ExitEvent]]] = {}
    exchanges = capital_exchanges or {}
    for (event_day, symbol), event in exchanges.items():
        if (event_day not in sessions or event.symbol != symbol or not symbol.strip()
                or event.effective_at.utcoffset() is None
                or event.effective_at != datetime.combine(event_day, time(9), TAIPEI)
                or (event_day, symbol) in events):
            raise ValueError('換股事件日期、證券或退出事件衝突')
    if delisting_stress not in (None, "loss_50_pct", "loss_85_pct", "loss_100_pct"):
        raise ValueError("未知下市壓力設定")
    for (event_day, symbol), event in events.items():
        if (event_day not in sessions or not symbol.strip() or event.effective_date != event_day
                or event.kind not in ("corporate_action", "delisted_unknown") or not event.source_ref.strip()
                or event.available_at.utcoffset() is None
                or event.available_at > datetime.combine(event_day, time(9), TAIPEI)):
            raise ValueError("退出事件日期、時鐘或來源參考無效")
        if event.kind == "corporate_action":
            if event.net_cash_per_share is None or not event.net_cash_per_share.is_finite() or event.net_cash_per_share < 0:
                raise ValueError("公司行動需提供可結算的每股淨回收額")
            if (event.cash_payable_at is None or event.cash_payable_at.utcoffset() is None
                    or event.cash_payable_at < datetime.combine(event_day, time(9), TAIPEI)):
                raise ValueError('公司行動需提供有效現金可用時鐘')
        elif event.net_cash_per_share is not None or event.cash_payable_at is not None:
            raise ValueError("未知下市不得宣稱實際回收額")
        events_by_day.setdefault(event_day, []).append((symbol, event))
    for signal in signals:
        if signal.decision_date not in sessions or signal.decision_date in by_day:
            raise ValueError("訊號日期不在日曆內或重複")
        if signal.decision_date == sessions[-1]:
            raise ValueError("最後訊號缺少下一交易日，無法完整回放")
        if signal.available_at.utcoffset() is None:
            raise ValueError("訊號時鐘無效")
        stamp = signal.available_at.astimezone(TAIPEI)
        if stamp.date() != signal.decision_date or stamp.time() < time(13, 30):
            raise ValueError("訊號時鐘無效")
        if len(signal.symbols) != len(set(signal.symbols)) or any(not s.strip() for s in signal.symbols):
            raise ValueError("訊號股票重複或為空")
        by_day[signal.decision_date] = signal

    cash = [_money(initial_cash / holding_sessions) for _ in range(holding_sessions)]
    cash[0] += initial_cash - sum(cash)
    holdings: list[dict[str, int]] = [{} for _ in range(holding_sessions)]
    last_close: list[dict[str, Decimal]] = [{} for _ in range(holding_sessions)]
    entry_prices: list[dict[str, Decimal]] = [{} for _ in range(holding_sessions)]
    entry_context: list[dict[str, dict]] = [{} for _ in range(holding_sessions)]
    due: list[int | None] = [None for _ in range(holding_sessions)]
    daily = []
    trade_outcomes = []
    receivables: list[dict] = []
    unresolved_delistings: list[dict[str, ExitEvent]] = [{} for _ in range(holding_sessions)]
    delisted_symbols: set[str] = set()
    for i, day in enumerate(sessions):
        fees = Decimal(0)
        taxes = Decimal(0)
        turnover = Decimal(0)
        pending = []
        skipped = []
        settled = []
        slippage_applied = []
        adjustments = []
        paid_receivables = []
        def pay_until(stamp):
            for receivable in list(receivables):
                if receivable['payable_at'] <= stamp:
                    cash[receivable['sleeve']] += receivable['amount']
                    if 'trade_index' in receivable:
                        trade = trade_outcomes[receivable['trade_index']]
                        if not trade.get('corporate_label_unresolved'):
                            trade.update(state='corporate_action', exit_net_proceeds=receivable['amount'],
                                         settlement_available_at=receivable['payable_at'])
                    paid_receivables.append(receivable)
                    receivables.remove(receivable)
        if i > 0:
            opening = datetime.combine(day, time(9), TAIPEI)
            # 事件也會阻止當日新買入，故無論是否持倉均須先核實。
            for symbol, event in events_by_day.get(day, []):
                if exit_evidence_verified is None or exit_evidence_verified(event, opening) is not True:
                    raise ValueError('退出事件來源或結算尚未驗證')
                if event.kind == 'delisted_unknown':
                    delisted_symbols.add(symbol)
            pay_until(opening)
            for sleeve, positions in enumerate(holdings):
                for symbol, shares in list(positions.items()):
                    exchange = exchanges.get((day, symbol))
                    if exchange is None:
                        continue
                    if symbol in unresolved_delistings[sleeve]:
                        raise ValueError('下市未解部位不可直接換股')
                    adjustment = apply_capital_exchange(shares, exchange, asof=opening,
                                                       evidence_verified=capital_evidence_verified)
                    # 不用換股前的收盤價估值換股後股票。
                    target = adjustment['new_symbol']
                    if (target != symbol and (target in positions or (day, target) in events
                                              or (day, target) in exchanges)):
                        raise ValueError('換股新代號與既有部位或事件衝突')
                    replacement_quote = _quote(quotes, day, target)
                    if not replacement_quote.tradable:
                        raise ValueError('換股生效日缺少可用換股後報價')
                    if target != symbol:
                        del positions[symbol]
                        del last_close[sleeve][symbol]
                        assert replacement_quote.open is not None
                        last_close[sleeve][target] = replacement_quote.open
                        entry_prices[sleeve][target] = entry_prices[sleeve].pop(symbol)
                        entry_context[sleeve][target] = entry_context[sleeve].pop(symbol)
                    positions[target] = adjustment['new_shares']
                    entry_context[sleeve][target].setdefault('capital_exchanges', []).append(adjustment)
                    adjustments.append({'sleeve': sleeve, **adjustment})
                    if adjustment['cash_entitlement']:
                        receivables.append({'sleeve': sleeve, 'symbol': symbol,
                                            'amount': adjustment['cash_entitlement'],
                                            'payable_at': exchange.cash_payable_at,
                                            'source_ref': exchange.source_ref})
            pay_until(opening)
            for sleeve, positions in enumerate(holdings):
                for symbol, shares in list(positions.items()):
                    event = events.get((day, symbol))
                    if event is None:
                        continue
                    if event.kind == "corporate_action":
                        assert event.net_cash_per_share is not None
                        actual = settle_exit(shares=shares, entry_price=entry_prices[sleeve][symbol],
                                             status="corporate_action", proceeds=event.net_cash_per_share * shares)
                        assert actual.proceeds is not None
                        proceeds = _money(actual.proceeds)
                        basis = "supplied_net_cash"
                    else:
                        if delisting_stress is None:
                            unresolved_delistings[sleeve][symbol] = event
                            continue
                        assumption = settle_exit(shares=entry_context[sleeve][symbol]['shares'],
                                                 entry_price=entry_prices[sleeve][symbol],
                                                 status="delisted_unknown")
                        proceeds = _money(assumption.assumptions[delisting_stress])
                        basis = delisting_stress
                    payable_at = event.cash_payable_at if event.kind == 'corporate_action' else None
                    deferred = payable_at is not None and payable_at > opening
                    if not deferred:
                        cash[sleeve] += proceeds
                    settled.append({"sleeve": sleeve, "symbol": symbol, "basis": basis,
                                    "net_proceeds": None if deferred else proceeds,
                                    "receivable": proceeds if deferred else Decimal(0),
                                    "cash_available_at": payable_at})
                    trade_outcomes.append({**entry_context[sleeve][symbol], 'exit_date': day,
                                           'exit_symbol': symbol,
                                           'state': 'pending' if deferred else event.kind,
                                           'exit_net_proceeds': proceeds if event.kind == 'corporate_action' and not deferred else None,
                                           'assumed_proceeds': proceeds if event.kind == 'delisted_unknown' else None,
                                           'stress': delisting_stress if event.kind == 'delisted_unknown' else None,
                                           'event_source_ref': event.source_ref,
                                           'source_verification_required': True})
                    if event.kind == 'corporate_action' and not deferred:
                        trade_outcomes[-1]['settlement_available_at'] = payable_at
                    if 'capital_exchanges' in entry_context[sleeve][symbol]:
                        trade_outcomes[-1].update(state='pending', exit_net_proceeds=None, assumed_proceeds=None,
                                                  stress=None, corporate_label_unresolved=True)
                    if deferred:
                        receivables.append({'sleeve': sleeve, 'symbol': symbol, 'amount': proceeds,
                                            'payable_at': payable_at, 'source_ref': event.source_ref,
                                            'trade_index': len(trade_outcomes) - 1})
                    del positions[symbol]
                    unresolved_delistings[sleeve].pop(symbol, None)
                    del last_close[sleeve][symbol]
                    del entry_prices[sleeve][symbol]
                    del entry_context[sleeve][symbol]
                    if not positions:
                        due[sleeve] = None
            for sleeve, unresolved in enumerate(unresolved_delistings):
                pending.extend({'sleeve': sleeve, 'symbol': symbol} for symbol in unresolved)
            for sleeve in range(holding_sessions):
                if due[sleeve] is None or i < due[sleeve]:
                    continue
                for symbol, shares in list(holdings[sleeve].items()):
                    if symbol in unresolved_delistings[sleeve]:
                        continue
                    q = _quote(quotes, day, symbol)
                    if not q.tradable:
                        pending.append({"sleeve": sleeve, "symbol": symbol})
                        continue
                    assert q.open is not None
                    slip = _slippage(liquidity_slippage, day, symbol, 'sell', costs.slippage_bp)
                    _check_slippage_notional(liquidity_slippage, day, symbol, 'sell', q.open * shares)
                    price = (q.open * (1 - Decimal(slip) / BP)).quantize(CENT, rounding=ROUND_DOWN)
                    if price <= 0:
                        raise ValueError("賣出成交價無效")
                    gross = price * shares
                    fee = _commission(gross, costs)
                    tax = (gross * costs.sell_tax_bp / BP).quantize(
                        costs.fee_unit_twd, rounding=ROUND_DOWN
                    )
                    if gross < fee + tax:
                        raise ValueError("賣出成本超過成交金額")
                    cash[sleeve] += gross - fee - tax
                    trade_outcomes.append({**entry_context[sleeve][symbol], 'exit_date': day,
                                           'exit_symbol': symbol,
                                           'state': 'filled', 'exit_net_proceeds': gross - fee - tax,
                                           'assumed_proceeds': None, 'stress': None,
                                           'event_source_ref': None, 'source_verification_required': True})
                    if 'capital_exchanges' in entry_context[sleeve][symbol]:
                        trade_outcomes[-1].update(state='pending', exit_net_proceeds=None,
                                                  corporate_label_unresolved=True,
                                                  sale_net_before_corporate=gross - fee - tax)
                    fees += fee
                    taxes += tax
                    turnover += gross
                    slippage_applied.append({'sleeve': sleeve, 'symbol': symbol, 'side': 'sell',
                                             'basis_points': slip,
                                             'source_ref': liquidity_slippage[(day, symbol, 'sell')].source_ref
                                             if liquidity_slippage is not None else None,
                                             'max_notional_twd': liquidity_slippage[(day, symbol, 'sell')].max_notional_twd
                                             if liquidity_slippage is not None else None,
                                             'available_at': liquidity_slippage[(day, symbol, 'sell')].available_at
                                             if liquidity_slippage is not None else None})
                    del holdings[sleeve][symbol]
                    del last_close[sleeve][symbol]
                    del entry_prices[sleeve][symbol]
                    del entry_context[sleeve][symbol]
                if not holdings[sleeve]:
                    due[sleeve] = None
            sleeve = (i - 1) % holding_sessions
            signal = by_day.get(sessions[i - 1])
            if signal and signal.symbols and holdings[sleeve]:
                skipped.append({"sleeve": sleeve, "symbols": signal.symbols, "reason": "pending_exit"})
            elif signal and signal.symbols:
                allocation = _money(cash[sleeve] / len(signal.symbols))
                for symbol in signal.symbols:
                    if (day, symbol) in events or symbol in delisted_symbols:
                        skipped.append({"sleeve": sleeve, "symbols": (symbol,), "reason": "exit_event"})
                        continue
                    q = _quote(quotes, day, symbol)
                    if not q.tradable:
                        skipped.append({"sleeve": sleeve, "symbols": (symbol,), "reason": "not_tradable"})
                        continue
                    assert q.open is not None
                    slip = _slippage(liquidity_slippage, day, symbol, 'buy', costs.slippage_bp)
                    price = (q.open * (1 + Decimal(slip) / BP)).quantize(CENT, rounding=ROUND_CEILING)
                    budget_after_min = max(Decimal(0), allocation - costs.minimum_commission)
                    upper = min(budget_after_min / price, allocation / (price * (1 + Decimal(costs.commission_bp) / BP)))
                    shares = int(upper.to_integral_value(rounding=ROUND_DOWN))
                    while shares > 0 and price * shares + _commission(price * shares, costs) > allocation:
                        shares -= 1
                    while price * (shares + 1) + _commission(price * (shares + 1), costs) <= allocation:
                        shares += 1
                    if not shares:
                        skipped.append({"sleeve": sleeve, "symbols": (symbol,),
                                        "reason": "insufficient_allocation"})
                    else:
                        gross = price * shares
                        _check_slippage_notional(liquidity_slippage, day, symbol, 'buy', gross)
                        fee = _commission(gross, costs)
                        cash[sleeve] -= gross + fee
                        holdings[sleeve][symbol] = shares
                        entry_prices[sleeve][symbol] = price
                        entry_context[sleeve][symbol] = {'sleeve': sleeve, 'symbol': symbol, 'entry_date': day,
                                                         'shares': shares, 'entry_gross_principal': gross,
                                                         'entry_net_cost': gross + fee}
                        due[sleeve] = i + holding_sessions
                        fees += fee
                        turnover += gross
                        slippage_applied.append({'sleeve': sleeve, 'symbol': symbol, 'side': 'buy',
                                                 'basis_points': slip,
                                                 'source_ref': liquidity_slippage[(day, symbol, 'buy')].source_ref
                                                 if liquidity_slippage is not None else None,
                                                 'max_notional_twd': liquidity_slippage[(day, symbol, 'buy')].max_notional_twd
                                                 if liquidity_slippage is not None else None,
                                                 'available_at': liquidity_slippage[(day, symbol, 'buy')].available_at
                                                 if liquidity_slippage is not None else None})
        market_value = Decimal(0)
        stale = []
        for sleeve, positions in enumerate(holdings):
            for symbol, shares in positions.items():
                if symbol in unresolved_delistings[sleeve]:
                    if symbol not in last_close[sleeve]:
                        raise ValueError('下市未解部位缺少先前收盤估值')
                    stale.append({'sleeve': sleeve, 'symbol': symbol})
                    market_value += last_close[sleeve][symbol] * shares
                    continue
                q = _quote(quotes, day, symbol)
                if q.tradable:
                    assert q.close is not None
                    last_close[sleeve][symbol] = q.close
                elif symbol not in last_close[sleeve]:
                    raise ValueError("不可交易且無先前收盤估值")
                else:
                    stale.append({"sleeve": sleeve, "symbol": symbol})
                market_value += last_close[sleeve][symbol] * shares
        pay_until(datetime.combine(day, time(13, 30), TAIPEI))
        total_cash = sum(cash)
        receivable_total = sum((item['amount'] for item in receivables), Decimal(0))
        nav = total_cash + market_value + receivable_total
        prior_nav = daily[-1]["nav"] if daily else initial_cash
        if prior_nav <= 0:
            raise ValueError("前日淨值非正，無法計算日報酬")
        daily.append({"day": day.isoformat(), "cash": total_cash, "market_value": market_value,
                      "nav": nav, "daily_return": nav / prior_nav - 1,
                      "commission": fees, "tax": taxes,
                      "gross_turnover": turnover, "pending_exits": pending,
                      "stale_marks": stale, "skipped_entries": skipped, "settlements": settled})
        daily[-1]['slippage_applied'] = slippage_applied
        daily[-1]['receivable'] = receivable_total
        daily[-1]['capital_exchanges'] = adjustments
        daily[-1]['paid_receivables'] = paid_receivables
    return {"daily": daily, "initial_cash": initial_cash, "holdings": holdings, "trade_outcomes": trade_outcomes,
            "open_trade_context": entry_context, "candidate_only": True, "formal_pit": False,
            "promotion_eligible": False, "unsettled_positions": sum(len(x) for x in holdings),
            "delisting_stress": delisting_stress,
            "open_receivables": receivables,
            "unresolved_delistings": [
                {'sleeve': sleeve, 'symbol': symbol, 'effective_date': event.effective_date,
                 'available_at': event.available_at, 'shares': holdings[sleeve][symbol],
                 'state': 'delisted_unknown', 'source_ref': event.source_ref}
                for sleeve, items in enumerate(unresolved_delistings) for symbol, event in items.items()
            ],
            "slippage_mode": "per_trade_estimate" if liquidity_slippage is not None else "fixed",
            "evaluation_contract": {"holding_sessions": holding_sessions, "initial_cash": initial_cash,
                                    "commission_bp": costs.commission_bp, "sell_tax_bp": costs.sell_tax_bp,
                                    "slippage_bp": costs.slippage_bp,
                                    "minimum_commission": costs.minimum_commission,
                                    **({"fee_unit_twd": costs.fee_unit_twd} if costs.fee_unit_twd != CENT else {}),
                                    "slippage_mode": "per_trade_estimate" if liquidity_slippage is not None else "fixed"},
            "limitations": "需完整日曆與來源證據；滑價估計未證實容量或市場衝擊，停牌淨值為陳舊估值，下市壓力非實際回收"}
