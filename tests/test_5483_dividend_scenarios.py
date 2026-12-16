from decimal import Decimal

import pytest

from scripts.research.build_5483_dividend_scenarios import hypothetical


def test_dividend_sensitivity_retains_gross_unverified_and_rejects_entry_on_ex_day():
    result = hypothetical(Decimal('100'), Decimal('110'), '2022-01-13', '2022-01-12', '2022-02-18')
    assert result['gross_dividend_entitlement_assumed_twd'] == '3500.0'
    assert result['payment_time'] is None and result['payment_verified'] is False
    assert result['entitlement_verified'] is False
    assert Decimal(result['gross_dividend_plus_net_trade_return_before_dividend_tax_assumed']) > Decimal(result['price_only_net_return_assumed'])
    with pytest.raises(ValueError, match='timing'):
        hypothetical(Decimal('100'), Decimal('110'), '2022-01-13', '2022-01-13', '2022-02-18')
