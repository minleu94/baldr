import json

import pytest

from ml_module.research_trial_registry import make_record
from scripts.research.audit_v27_trial_lifecycle import audit


def test_plan_and_completion_matching_preserves_unknown():
    def row(key, horizon=20):
        return make_record(run_id='run', fit_key=key, spec={'family': 'v27_trees', 'horizon': horizon},
                           evidence={'source': 'test'}, details={})
    rows = [row('planned:a'), row('completed:a'), row('planned:b'), row('completed:c'),
            row('planned:d'), row('completed:d', 5), row('historical')]
    raw = b''.join((json.dumps(item) + '\n').encode() for item in rows)
    result = audit(raw)
    run = result['runs'][0]
    assert run['matched_spec'] == 1
    assert run['planned_without_completion'] == ['b']
    assert run['completed_without_plan'] == ['c']
    assert run['spec_mismatch'] == ['d']
    assert result['other']['retrospective_or_unclassified_v27'] == 1
    with pytest.raises(ValueError, match='incomplete'):
        audit(raw[:-1])
