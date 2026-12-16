from datetime import datetime, timezone
from decimal import Decimal

from scripts.research.build_h20_exploratory_rule_predictions import score_rows


def test_rule_uses_only_declared_daily_range_and_does_not_touch_outcomes():
    stamp = datetime(2022, 1, 3, tzinfo=timezone.utc)
    rows = [{'decision_at': stamp, 'symbol': '1', 'features': (Decimal('2'), Decimal('0.1')),
             'outcome': object()},
            {'decision_at': stamp, 'symbol': '2', 'features': (Decimal('1'), Decimal('0.2'))}]
    scores = score_rows(rows)
    assert scores[(stamp, '1')] > scores[(stamp, '2')]
    rows[0]['outcome'] = {'future': 'changed'}
    assert score_rows(rows) == scores
