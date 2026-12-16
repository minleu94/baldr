from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from scripts.research.build_5820_merger_sensitivity import scenario


def test_simulation_keeps_late_source_clock_and_costs():
    slot = {'symbol': '5820', 'model': 'Rule_LowVol_Dividend', 'entry': '2022-10-03',
            'scheduled_exit': '2022-11-01'}
    observed = datetime.fromisoformat('2026-12-15T20:00:00+00:00')
    row = scenario(slot=slot, open_price=Decimal('10'), notice_observed=observed,
                   price_observed=observed - timedelta(minutes=1), bundle_generated=observed - timedelta(minutes=2))
    assert row['original_state'] == 'pending' and row['scenario_state'] == 'corporate_action'
    assert row['entry_gross_twd'] == '10000'
    assert row['buy_fee_assumed_twd'] == '14.25'
    assert row['corporate_net_assumed_twd'] == '11710.00'
    assert row['source_inputs_available_at'] == observed.isoformat()
    assert row['formal_pit'] is False and row['promotion_eligible'] is False


def test_rejects_unrelated_or_unpriced_slot():
    slot = {'symbol': '5820', 'model': 'Rule_LowVol_Dividend', 'entry': '2022-10-03',
            'scheduled_exit': '2022-10-31'}
    observed = datetime.fromisoformat('2026-12-15T20:00:00+00:00')
    with pytest.raises(ValueError):
        scenario(slot=slot, open_price=Decimal('10'), notice_observed=observed,
                 price_observed=observed, bundle_generated=observed)
