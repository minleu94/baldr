from datetime import datetime
from decimal import Decimal

import pytest

from scripts.research.build_5314_split_sensitivity import scenario


def test_split_scenario_fees_and_clock_are_explicit():
    slot = {'symbol': '5314', 'entry': '2025-03-01', 'scheduled_exit': '2025-03-21'}
    observed = datetime.fromisoformat('2026-12-16T00:00:00+00:00')
    row = scenario(slot, Decimal('800'), Decimal('69'), observed)
    assert row['entry_shares_assumed'] == 1000 and row['exit_shares_assumed'] == 20000
    assert row['buy_fee_assumed_twd'] == '1140.00'
    assert row['sell_fee_assumed_twd'] == '1966.50' and row['sell_tax_assumed_twd'] == '4140.00'
    assert row['original_state'] == 'pending' and row['formal_pit'] is False
    assert row['source_inputs_available_at'] == observed.isoformat()


def test_does_not_assume_early_sale_for_later_scheduled_exit():
    slot = {'symbol': '5314', 'entry': '2025-03-01', 'scheduled_exit': '2025-04-01'}
    with pytest.raises(ValueError):
        scenario(slot, Decimal('800'), Decimal('69'), datetime.fromisoformat('2026-12-16T00:00:00+00:00'))
