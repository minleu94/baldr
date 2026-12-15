from datetime import datetime

import pytest

from scripts.research.probe_monthly_snapshot_proxy import FEATURES, proxy_values, select_snapshot


def test_snapshot_selection_respects_local_day_and_future_versions():
    first = ({'a': 'old'}, {'fetched_at': '2026-09-09T04:58:38+00:00'})
    later = ({'b': 'new'}, {'fetched_at': '2026-09-12T04:07:14+00:00'})
    same_day = datetime.fromisoformat('2026-09-09T21:20:00+08:00')
    next_day = datetime.fromisoformat('2026-09-10T21:20:00+08:00')
    after = datetime.fromisoformat('2026-09-13T21:20:00+08:00')
    assert select_snapshot([first, later], same_day) is None
    assert select_snapshot([first, later], next_day) == first
    assert select_snapshot([first, ({'changed_future': 3}, later[1])], next_day) == first
    assert select_snapshot([first, later], after) == later
    with pytest.raises(ValueError, match='ambiguous'):
        select_snapshot([first, first], after)
    with pytest.raises(ValueError, match='timezone'):
        select_snapshot([first], datetime(2026, 9, 10))


def test_missing_one_comparator_does_not_discard_other_feature():
    from decimal import Decimal
    values = proxy_values(('120', '', '100'))
    assert values[FEATURES[0]] is None
    assert values[FEATURES[1]] == Decimal('0.2')
    assert all(value is None for value in proxy_values(None).values())
    assert all(value is None for value in proxy_values(('NaN', '1', '1')).values())
    assert proxy_values(('120', '110', '100'), ('110', '90', '100'))[FEATURES[2]] == Decimal('0.1')
    assert proxy_values(('120', '100', '100'), ('110', '90', '100'))[FEATURES[2]] is None
    assert proxy_values(('120', '100', '100'), ('110', '90', ''))[FEATURES[2]] is None
