"""換股後交易的隔離標籤接線；需逐項來源及現金實付證據。"""
from __future__ import annotations

from dataclasses import dataclass
from collections import Counter
from copy import deepcopy
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Callable, Mapping, Sequence

TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class CashPaymentEvidence:
    symbol: str
    exchange_ref: str
    amount: Decimal
    paid_at: datetime
    observed_at: datetime
    evidence_ref: str


def reconcile_capital_trade(trade: Mapping, payments: Sequence[CashPaymentEvidence], *,
                            verified_available_at: datetime, known_at: datetime,
                            sale_verified: Callable | None = None, exchange_verified: Callable | None = None,
                            payment_verified: Callable | None = None) -> dict:
    """核驗實際賣出、所有換股條件與應收實付；回傳獨立研究紀錄，不修改輸入。"""
    if (verified_available_at.utcoffset() is None or known_at.utcoffset() is None
            or verified_available_at > known_at or trade.get('state') != 'pending'
            or trade.get('corporate_label_unresolved') is not True or trade.get('exit_net_proceeds') is not None
            or trade.get('stress') is not None or trade.get('assumed_proceeds') is not None):
        raise ValueError('invalid or premature capital reconciliation')
    sale = trade.get('sale_net_before_corporate')
    if (not isinstance(sale, Decimal) or not sale.is_finite() or sale < 0
            or verified_available_at < datetime.combine(trade['exit_date'], time(9), TAIPEI)
            or sale_verified is None or sale_verified(trade, verified_available_at) is not True):
        raise ValueError('sale evidence not verified')
    adjustments = trade.get('capital_exchanges')
    if not isinstance(adjustments, list) or not adjustments:
        raise ValueError('missing exchange evidence')
    refs = [item['event_source_ref'] for item in adjustments]
    if len(set(refs)) != len(refs) or any(not isinstance(ref, str) or not ref.strip() for ref in refs):
        raise ValueError('duplicate or invalid exchange reference')
    if exchange_verified is None or any(exchange_verified(item, verified_available_at) is not True for item in adjustments):
        raise ValueError('exchange evidence not verified')
    current_symbol = trade['symbol']
    for item in adjustments:
        next_symbol = item.get('new_symbol', item['symbol'])
        if item['symbol'] != current_symbol or not isinstance(next_symbol, str) or not next_symbol.strip():
            raise ValueError('exchange symbol chain mismatch')
        current_symbol = next_symbol
    if trade.get('exit_symbol', trade['symbol']) != current_symbol:
        raise ValueError('sale symbol does not match exchange chain')
    expected = {item['event_source_ref']: item for item in adjustments if item['cash_entitlement'] != 0}
    actual = {payment.exchange_ref: payment for payment in payments}
    if len(actual) != len(payments) or set(actual) != set(expected):
        raise ValueError('missing or duplicate cash payment')
    for ref, payment in actual.items():
        item = expected[ref]
        if (payment.symbol != item['symbol'] or not payment.evidence_ref.strip()
                or not isinstance(payment.amount, Decimal) or not payment.amount.is_finite()
                or payment.amount != item['cash_entitlement']
                or payment.paid_at.utcoffset() is None or payment.observed_at.utcoffset() is None
                or payment.paid_at < item['cash_payable_at'] or payment.observed_at < payment.paid_at
                or payment.observed_at > verified_available_at or payment_verified is None
                or payment_verified(payment, verified_available_at) is not True):
            raise ValueError('cash payment not verified or not mature')
    return {**trade, 'state': 'filled', 'exit_net_proceeds': sale + sum((p.amount for p in payments), Decimal(0)),
            'corporate_label_unresolved': False, 'corporate_reconciled_at': verified_available_at,
            'corporate_payment_refs': [p.evidence_ref for p in payments],
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}


def reconcile_capital_sleeve(result: Mapping, payments_by_trade: Mapping[tuple, Sequence[CashPaymentEvidence]], *,
                              verified_available_at: datetime, known_at: datetime,
                              sale_verified: Callable | None = None, exchange_verified: Callable | None = None,
                              payment_verified: Callable | None = None) -> dict:
    """完整核對袖子換股交易與付款入帳順序，產生新結果；不修改原帳本。"""
    if (result.get('candidate_only') is not True or result.get('formal_pit') is not False
            or result.get('promotion_eligible') is not False or not isinstance(result.get('open_receivables'), list)
            or result['open_receivables'] or not isinstance(result.get('open_trade_context'), list)
            or any(not isinstance(sleeve, Mapping) for sleeve in result['open_trade_context'])
            or verified_available_at.utcoffset() is None or known_at.utcoffset() is None
            or verified_available_at > known_at):
        raise ValueError('invalid sleeve or pending receivables')
    if any('capital_exchanges' in item for sleeve in result.get('open_trade_context', []) for item in sleeve.values()):
        raise ValueError('open capital-adjusted position')
    trades = result.get('trade_outcomes')
    daily = result.get('daily')
    if (not isinstance(trades, list) or not isinstance(daily, list) or not daily
            or any(not isinstance(row, Mapping) or not isinstance(row.get('paid_receivables'), list) for row in daily)):
        raise ValueError('missing sleeve ledger')
    if known_at < datetime.combine(datetime.fromisoformat(daily[-1]['day']).date(), time(13, 30), TAIPEI):
        raise ValueError('sleeve period not mature')
    indexed = {}
    for index, trade in enumerate(trades):
        if trade.get('corporate_label_unresolved'):
            key = (trade['sleeve'], trade['symbol'], trade['entry_date'], trade['exit_date'])
            if key in indexed:
                raise ValueError('duplicate capital trade')
            indexed[key] = index
    if not indexed or set(indexed) != set(payments_by_trade):
        raise ValueError('capital trade payment coverage mismatch')
    refs = [item.evidence_ref for payments in payments_by_trade.values() for item in payments]
    if len(refs) != len(set(refs)):
        raise ValueError('cash evidence reused across trades')
    expected_postings = Counter()
    replacements = {}
    for key, index in indexed.items():
        trade = trades[index]
        payments = payments_by_trade[key]
        fixed = reconcile_capital_trade(trade, payments, verified_available_at=verified_available_at,
                                        known_at=known_at, sale_verified=sale_verified,
                                        exchange_verified=exchange_verified, payment_verified=payment_verified)
        for payment in payments:
            terms = next(item for item in trade['capital_exchanges'] if item['event_source_ref'] == payment.exchange_ref)
            # 入帳時間不同可能影響再投入，必須重跑而不是只修正結果。
            if payment.paid_at != terms['cash_payable_at']:
                raise ValueError('cash posting time differs; replay required')
            if payment.observed_at > payment.paid_at or payment_verified(payment, payment.paid_at) is not True:
                raise ValueError('cash posting was not evidenced when reused')
            expected_postings[(trade['sleeve'], terms['symbol'], payment.exchange_ref,
                               payment.amount, payment.paid_at)] += 1
        replacements[index] = fixed
    actual_postings = Counter((item['sleeve'], item['symbol'], item['source_ref'], item['amount'], item['payable_at'])
                              for row in daily for item in row.get('paid_receivables', []))
    if actual_postings != expected_postings:
        raise ValueError('cash postings do not match verified trades')
    output = deepcopy(dict(result))
    output['trade_outcomes'] = [replacements.get(i, item) for i, item in enumerate(output['trade_outcomes'])]
    output['capital_reconciled_at'] = verified_available_at
    output['capital_reconciliation_limitations'] = '證據驗證器、完整事件及市場資料由呼叫端負責；仍非正式績效'
    return output
