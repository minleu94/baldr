from datetime import datetime
from decimal import Decimal
import pytest

from ml_module.research_capital_exchange import apply_capital_exchange
from scripts.research.probe_5371_exchange_bridge import to_exchange


def test_bridge_does_not_backdate_recorded_source():
    notice = {'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'old_symbol': '5371', 'new_symbol': '3718', 'ratio': [1, 1],
              'effective_date': '2026-09-03', 'observed_at': '2026-12-15T15:10:15+00:00',
              'source_sha256': 'a' * 64}
    event = to_exchange(notice)
    assert event.new_symbol == '3718' and event.net_cash_per_old_share == Decimal(0)
    with pytest.raises(ValueError, match='not available'):
        apply_capital_exchange(100, event, asof=datetime.fromisoformat('2026-09-03T09:00:00+08:00'),
                               evidence_verified=lambda *args: True)
