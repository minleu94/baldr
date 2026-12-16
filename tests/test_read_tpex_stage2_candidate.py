from datetime import datetime, timedelta
from decimal import Decimal
import math
import pytest

from scripts.research.read_tpex_stage2_candidate import NAMES, stage2_rows


def test_intraday_cutoff_cannot_be_bypassed_by_day_only_rules():
    available = datetime.fromisoformat('2026-12-16T08:26:00+08:00')
    source = {'artifact_available_at': available, 'formal_pit': False, 'promotion_eligible': False,
              'rows': [{'symbol': '2330', 'values': {'foreign_net_turnover_ratio_5': Decimal('0.1')}}]}
    def fake_stage2(row, name, day):
        value = row['values'].get(name)
        return float(value) if value is not None and row['available_dates'][name] <= day else math.nan
    with pytest.raises(ValueError):
        stage2_rows(source, decision_at=available - timedelta(seconds=1), observed_factor=fake_stage2)
    rows = stage2_rows(source, decision_at=available, observed_factor=fake_stage2)
    assert rows[0]['present'].count(True) == 1
    assert rows[0]['values'][0] == '0.1'
    reversed_rows = stage2_rows(source, decision_at=available, observed_factor=fake_stage2,
                                feature_names=tuple(reversed(NAMES)))
    assert reversed_rows[0]['present'] == list(reversed(rows[0]['present']))
    assert reversed_rows[0]['values'] == list(reversed(rows[0]['values']))
    with pytest.raises(ValueError):
        stage2_rows(source, decision_at=available, observed_factor=fake_stage2, feature_names=NAMES[:-1])
