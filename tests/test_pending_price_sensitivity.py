from decimal import Decimal

import pytest

from scripts.research.build_pending_price_sensitivity import scenario, valid_price


def test_scenario_preserves_costs_and_decimal_precision():
    result = scenario(Decimal('10'), Decimal('11'))
    assert result['buy_gross_twd'] == '10000'
    assert result['buy_fee_twd'] == '14.25'
    assert result['sell_fee_twd'] == '15.67'
    assert result['sell_tax_twd'] == '33.00'
    assert Decimal(result['assumed_net_return']) == Decimal('10951.33') / Decimal('10014.25') - 1


def test_invalid_and_missing_prices_are_never_zero_filled():
    for value in (None, '--', 'NaN', '-1', '0', True):
        assert valid_price(value) is None
    assert valid_price('1,234.50') == Decimal('1234.50')
    with pytest.raises(ValueError):
        scenario(Decimal(0), Decimal(10))
