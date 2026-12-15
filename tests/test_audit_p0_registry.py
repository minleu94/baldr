import json
import pytest

from ml_module.research_trial_registry import make_record
from scripts.research.audit_p0_registry import audit


def test_registry_audit_distinguishes_missing_and_corruption():
    row = make_record(run_id='a', fit_key='f', spec={'model': 'x'},
                      evidence={'source': 'pinned'}, details={})
    line = (json.dumps(row) + '\n').encode()
    assert audit(line, [row])['pinned_exact_matches'] == 1
    assert audit(b'', [row])['pinned_missing_or_changed'] == 1
    with pytest.raises(ValueError, match='duplicate'):
        audit(line + line, [row])
    with pytest.raises(ValueError, match='incomplete'):
        audit(line[:-1], [row])
