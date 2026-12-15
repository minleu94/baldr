"""研究標籤：區分已結算現金、未完成退出與明示壓力情境。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from typing import Literal
from typing import Mapping


@dataclass(frozen=True)
class OutcomeEvidence:
    symbol: str
    entry_at: datetime
    event_at: datetime
    available_at: datetime
    state: Literal['filled', 'pending', 'corporate_action', 'delisted_unknown']
    entry_net_cost: Decimal
    exit_net_proceeds: Decimal | None
    source_ref: str
    entry_gross_principal: Decimal | None = None


def build_outcome_label(evidence: OutcomeEvidence, *, known_at: datetime,
                        stress: str | None = None) -> dict:
    """在給定時點取淨報酬；來源和可交易性須由呼叫端自行驗證。

    含時間未到與待處理的情況一律不給報酬。下市假設獨立標示，不能作真實結算。
    壓力比例施加於買入成交本金，回收額依袖子帳本截至分後，再除以含費淨投入。
    壓力情境不代表法律上的實際清算價。
    """
    if (not evidence.symbol.strip() or not evidence.source_ref.strip()
            or any(stamp.utcoffset() is None for stamp in
                   (evidence.entry_at, evidence.event_at, evidence.available_at, known_at))
            or evidence.event_at < evidence.entry_at or evidence.available_at < evidence.event_at
            or not isinstance(evidence.entry_net_cost, Decimal)
            or not evidence.entry_net_cost.is_finite() or evidence.entry_net_cost <= 0):
        raise ValueError('invalid outcome identity, clock or cost')
    if evidence.state not in ('filled', 'pending', 'corporate_action', 'delisted_unknown'):
        raise ValueError('unknown outcome state')
    if stress not in (None, 'loss_50_pct', 'loss_85_pct', 'loss_100_pct'):
        raise ValueError('unknown stress assumption')
    if evidence.state in ('filled', 'corporate_action'):
        proceeds = evidence.exit_net_proceeds
        if not isinstance(proceeds, Decimal) or not proceeds.is_finite() or proceeds < 0:
            raise ValueError('actual settlement requires nonnegative net proceeds')
    elif evidence.exit_net_proceeds is not None:
        raise ValueError('unresolved outcome cannot claim proceeds')
    if evidence.entry_gross_principal is not None and (
            not isinstance(evidence.entry_gross_principal, Decimal)
            or not evidence.entry_gross_principal.is_finite() or evidence.entry_gross_principal <= 0
            or evidence.entry_gross_principal > evidence.entry_net_cost):
        raise ValueError('invalid entry gross principal')
    if evidence.available_at > known_at:
        state, value, basis = 'not_yet_known', None, None
    elif evidence.state == 'pending':
        state, value, basis = 'pending', None, None
    elif evidence.state == 'delisted_unknown':
        state = 'delisted_unknown'
        if stress is None:
            value, basis = None, None
        else:
            principal = evidence.entry_gross_principal
            if principal is None:
                raise ValueError('stress requires entry gross principal')
            fraction = {'loss_50_pct': Decimal('0.5'), 'loss_85_pct': Decimal('0.15'),
                        'loss_100_pct': Decimal(0)}[stress]
            proceeds = (principal * fraction).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
            value, basis = proceeds / evidence.entry_net_cost - 1, stress
    else:
        assert evidence.exit_net_proceeds is not None
        state, value, basis = evidence.state, evidence.exit_net_proceeds / evidence.entry_net_cost - 1, 'supplied_net_cash'
    return {'symbol': evidence.symbol, 'state': state, 'net_return': value, 'basis': basis,
            'known_at': known_at, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}


def label_sleeve_trade(trade: Mapping, *, entry_at: datetime, event_at: datetime,
                       available_at: datetime, known_at: datetime, source_ref: str) -> dict:
    """以額外時鐘與來源參考解讀模擬交易；此參考不構成來源真實性驗證。"""
    if (trade.get('source_verification_required') is not True
            or any(value.utcoffset() is None for value in (entry_at, event_at, available_at, known_at))
            or entry_at.astimezone(timezone(timedelta(hours=8))).date() != trade['entry_date']
            or event_at.astimezone(timezone(timedelta(hours=8))).date() != trade['exit_date']):
        raise ValueError('trade dates, clocks or evidence boundary mismatch')
    if (trade.get('corporate_reconciled_at') is not None
            and (trade['corporate_reconciled_at'].utcoffset() is None
                 or available_at < trade['corporate_reconciled_at'])):
        raise ValueError('capital evidence is not yet available')
    if (trade.get('settlement_available_at') is not None
            and (trade['settlement_available_at'].utcoffset() is None
                 or available_at < trade['settlement_available_at'])):
        raise ValueError('settlement cash is not yet available')
    state = trade['state']
    stress = trade['stress']
    if state == 'delisted_unknown':
        if stress is None or trade['exit_net_proceeds'] is not None:
            raise ValueError('missing stress or fictitious realized proceeds')
    elif stress is not None or trade['assumed_proceeds'] is not None:
        raise ValueError('realized trade cannot contain stress assumption')
    evidence = OutcomeEvidence(symbol=trade['symbol'], entry_at=entry_at, event_at=event_at,
                               available_at=available_at, state=state, entry_net_cost=trade['entry_net_cost'],
                               exit_net_proceeds=trade['exit_net_proceeds'], source_ref=source_ref,
                               entry_gross_principal=trade['entry_gross_principal'])
    result = build_outcome_label(evidence, known_at=known_at, stress=stress)
    if result['basis'] == 'supplied_net_cash':
        result['basis'] = 'simulated_net_cash'
    if state == 'delisted_unknown' and result['net_return'] is not None:
        fraction = {'loss_50_pct': Decimal('0.5'), 'loss_85_pct': Decimal('0.15'),
                    'loss_100_pct': Decimal(0)}[stress]
        assert evidence.entry_gross_principal is not None
        cash = (evidence.entry_gross_principal * fraction).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
        if cash != trade['assumed_proceeds']:
            raise ValueError('stress proceeds do not match sleeve')
    return result
