from datetime import datetime

import pytest

from scripts.research.audit_prospective_monthly_capture import day_level_ready


def test_capture_not_usable_before_or_on_capture_local_day():
    receipt = {'captured_at_utc': '2026-12-15T18:14:06+00:00', 'raw_sources': {
        'twse': {'fetched_at': '2026-12-15T18:14:02Z'},
        'tpex': {'fetched_at': '2026-12-15T18:14:05Z'}}}
    assert not day_level_ready(receipt, datetime.fromisoformat('2026-12-16T02:14:00+08:00'))
    assert not day_level_ready(receipt, datetime.fromisoformat('2026-12-16T21:20:00+08:00'))
    assert day_level_ready(receipt, datetime.fromisoformat('2026-12-17T00:00:00+08:00'))
    later = {**receipt, 'raw_sources': {**receipt['raw_sources'], 'tpex': {'fetched_at': '2026-12-15T18:15:00Z'}}}
    with pytest.raises(ValueError, match='capture clock'):
        day_level_ready(later, datetime.fromisoformat('2026-12-17T00:00:00+08:00'))
    with pytest.raises(ValueError, match='timezone'):
        day_level_ready(receipt, datetime(2026, 12, 17))
