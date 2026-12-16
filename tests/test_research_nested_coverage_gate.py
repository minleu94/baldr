from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import sqlite3
from types import SimpleNamespace

import pytest

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow
from ml_module.research_nested_coverage_gate import NestedCoverageGate
from ml_module.research_nested_selection import select_and_freeze_outer, _verify_prediction_qualification
from ml_module.research_training_dataset import TrainingCandidate

TZ = timezone(timedelta(hours=8))


def test_all_folds_checked_before_registration_or_fit():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(23)]
    symbols = [str(i) for i in range(10)]
    candidates = [TrainingCandidate(FeatureRow(day, symbol, {'x': Decimal(1) if symbol == '0' and i < 21 else None}),
                                    datetime.combine(day, time(21), TZ), None)
                  for i, day in enumerate(days) for symbol in symbols]
    record = SimpleNamespace(feature_id='x', formal_training_eligible=True, is_numeric_feature=True)
    label_time = datetime.combine(days[1], time(9), TZ)
    train = {'features': ['x'], 'mode': 'main', 'stress': None,
             'rows': [{'decision_at': datetime.combine(days[0], time(21), TZ),
                       'label_event_at': label_time, 'label_available_at': label_time}]}
    outer_cutoff = datetime.combine(days[22], time.min, TZ)
    inner = {'train': train, 'test': [{'decision_at': datetime.combine(days[21], time(21), TZ),
                                      'symbol': '0', 'features': (Decimal(1),)}],
             'training_cutoff': datetime.combine(days[21], time.min, TZ), 'test_start': days[21],
             'test_end': days[21], 'evaluation_latest_exclusive': outer_cutoff}
    outer = {'train': train, 'test': [{'decision_at': datetime.combine(days[22], time(21), TZ),
                                      'symbol': '0', 'features': (Decimal(1),)}],
             'training_cutoff': outer_cutoff, 'test_start': days[22], 'test_end': days[22]}
    calls = []
    kwargs = dict(sessions=days, model_specs={'hgb': 'a' * 64},
                  fit_model=lambda *args: calls.append('fit'), register_fit=lambda *args: calls.append('register'),
                  outcome_verified=lambda *_: True)
    with sqlite3.connect(':memory:') as connection:
        create_research_ledger(connection)
        append_intervals(connection, [QualificationInterval(s, 'x', days[0], days[-1], 'A', 'proof', 'test')
                                      for s in symbols])
        gate = NestedCoverageGate(connection, [record], {day: symbols for day in days}, lambda *_: True)
        with pytest.raises(ValueError, match='nested coverage gate required'):
            select_and_freeze_outer({'outer': outer, 'inner': [inner]}, candidates, **kwargs)
        with pytest.raises(ValueError, match='zero_eligible'):
            select_and_freeze_outer({'outer': outer, 'inner': [inner]}, candidates, coverage_gate=gate, **kwargs)
        assert calls == []
        # 外折截止前的未來日修改不改較早內折的覆蓋結論。
        report = gate.verify(cutoff=inner['training_cutoff'], candidates=candidates,
                             sessions=days, features=['x'], mode='main')
        assert report['declared_scope_cliff_check_passed']
        with pytest.raises(ValueError, match='coverage scope'):
            gate.verify(cutoff=inner['training_cutoff'], candidates=candidates,
                        sessions=days, features=['other'], mode='main')
        # 較晚決策的證據失效不得藉由此前良好的覆蓋率通過預測資格檢查。
        late_gate = NestedCoverageGate(connection, [record], {day: symbols for day in days},
                                       lambda _, when: when.date() < days[20])
        _verify_prediction_qualification(late_gate, [train['rows'][0] | {'symbol': '0'}],
                                         candidates, ['x'], 'main')
        with pytest.raises(ValueError, match='unqualified feature row'):
            _verify_prediction_qualification(late_gate,
                [{'decision_at': datetime.combine(days[20], time(21), TZ), 'symbol': '0',
                  'features': (Decimal(1),)}], candidates, ['x'], 'main')
