from datetime import datetime
from decimal import Decimal

import pytest

from ml_module.research_price_overlay import merge_day_prices


def test_conflicts_fail_closed_and_future_capture_is_rejected():
    cutoff = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    row = {'open_raw': '10', 'close_raw': '11', 'observed_at': '2026-12-15T13:00:00+00:00',
           'source_sha256': 'a' * 64}
    source = {'day': '2022-05-04', 'known_at': cutoff.isoformat(), 'rows': {'a': row, 'b': row},
              'pending': ['c'], 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
    base = {'a': {'open_raw': Decimal(10), 'close_raw': Decimal(12)}}
    result = merge_day_prices(base, source, day='2022-05-04', known_at=cutoff)
    assert result['rows']['a']['status'] == 'conflict' and result['rows']['a']['open_raw'] is None
    assert result['rows']['b']['status'] == 'recovered_only' and result['rows']['b']['close_raw'] == 11
    assert result['rows']['c']['status'] == 'missing'
    source['rows']['b'] = {**row, 'observed_at': '2026-12-17T00:00:00+00:00'}
    with pytest.raises(ValueError, match='provenance'):
        merge_day_prices(base, source, day='2022-05-04', known_at=cutoff)
