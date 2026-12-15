from dataclasses import replace
from datetime import datetime
from decimal import Decimal as D

import pytest

from ml_module.research_capital_exchange import CapitalExchange, apply_capital_exchange


def stamp(value):
    return datetime.fromisoformat(value + '+08:00')


def test_cash_and_shares_do_not_become_spendable_early():
    event = CapitalExchange('3481', stamp('2023-08-28T09:00:00'), stamp('2023-08-07T18:00:00'),
                            stamp('2023-09-01T09:00:00'), 950, 1000, D('.5'), 'synthetic-proof')
    before_payment = apply_capital_exchange(1000, event, asof=stamp('2023-08-28T09:00:00'),
                                           evidence_verified=lambda item, at: True)
    assert before_payment['new_shares'] == 950
    assert before_payment['receivable'] == D(500) and before_payment['cash_paid'] == 0
    paid = apply_capital_exchange(1000, event, asof=stamp('2023-09-01T09:00:00'),
                                  evidence_verified=lambda item, at: True)
    assert paid['receivable'] == 0 and paid['cash_paid'] == D(500)
    with pytest.raises(ValueError, match='not available or effective'):
        apply_capital_exchange(1000, event, asof=stamp('2023-08-28T08:59:59'), evidence_verified=lambda *args: True)
    with pytest.raises(ValueError, match='not available or effective'):
        apply_capital_exchange(1000, replace(event, available_at=stamp('2023-09-02T09:00:00')),
                               asof=stamp('2023-09-01T09:00:00'), evidence_verified=lambda *args: True)
    with pytest.raises(ValueError, match='unverified'):
        apply_capital_exchange(1000, event, asof=stamp('2023-09-01T09:00:00'))
    with pytest.raises(ValueError, match='fractional share'):
        apply_capital_exchange(1, event, asof=stamp('2023-09-01T09:00:00'), evidence_verified=lambda *args: True)


def test_pure_share_exchange_requires_no_fictitious_cash_date():
    event = CapitalExchange('6415', stamp('2022-07-13T09:00:00'), stamp('2022-07-12T18:00:00'),
                            None, 4, 1, D(0), 'synthetic-pure-split')
    result = apply_capital_exchange(10, event, asof=stamp('2022-07-13T09:00:00'),
                                    evidence_verified=lambda *args: True)
    assert result['new_shares'] == 40 and result['cash_payable_at'] is None
    assert result['cash_entitlement'] == result['cash_paid'] == result['receivable'] == 0
    with pytest.raises(ValueError, match='invalid capital'):
        apply_capital_exchange(10, replace(event, net_cash_per_old_share=D('0.5')),
                               asof=stamp('2022-07-13T09:00:00'), evidence_verified=lambda *args: True)
    with pytest.raises(ValueError, match='unverified'):
        apply_capital_exchange(10, event, asof=stamp('2022-07-13T09:00:00'))
