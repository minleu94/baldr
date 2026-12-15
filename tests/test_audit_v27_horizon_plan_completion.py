import gzip
import hashlib
import json

import pytest

from ml_module.research_trial_registry import make_record
from scripts.research.audit_v27_horizon_plan_completion import classify


def test_zero_window_and_unknown_are_separate_from_completed():
    def record(key):
        return make_record(run_id='run', fit_key=key, spec={'family': 'v27_horizons'},
                           evidence={'source': 'test'}, details={})
    rows = [record('planned:2024-H360:hgb'), record('planned:2024-H120:hgb'),
            record('planned:2023-H20:hgb'), record('completed:2023-H20:hgb')]
    registry = b''.join((json.dumps(item) + '\n').encode() for item in rows)
    report = gzip.compress(json.dumps({'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
        'fits': [['2023-H20', 'hgb', 10, '2022-12-01', '2023-01-01']],
        'summary': {'2024-H360': {'days': 0}, '2024-H120': {'days': 10}}}).encode())
    digest = hashlib.sha256(report).hexdigest()
    result = classify(registry, report, expected_sha=digest, run_id='run')
    assert result['completed_in_report_and_registry'] == 1
    assert result['reason_counts'] == {'completion_unknown': 1, 'report_zero_mature_windows': 1}
    with pytest.raises(ValueError, match='雜湊'):
        classify(registry, report, expected_sha='0' * 64, run_id='run')
