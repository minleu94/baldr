from decimal import Decimal
import pytest

from scripts.research.probe_5314_split_price_sensitivity import illustrate


def test_split_price_illustration_stays_pending_and_rejects_missing_quote():
    slots = [{'symbol': '5314', 'horizon': 20, 'model': 'lgbm', 'decision': '2025-02-18',
              'entry': '2025-02-19', 'scheduled_exit': '2025-03-20'}]
    terms = {'symbol': '5314', 'new_shares_per_old': 20, 'resume_date': '2025-03-31',
             'pause_start': '2025-03-20', 'pause_end': '2025-03-28', 'cash_terms': None}
    prices = {'2025-02-19': Decimal(100), '2025-03-31': Decimal(6)}
    item, = illustrate(slots, prices, terms)
    assert Decimal(item['illustrative_gross_price_return']) == Decimal('0.2')
    assert item['outcome_status'] == 'pending'
    with pytest.raises(ValueError, match='entry quote'):
        illustrate(slots, {'2025-03-31': Decimal(6)}, terms)
