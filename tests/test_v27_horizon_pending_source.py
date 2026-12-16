from pathlib import Path
import textwrap

import numpy as np
import pytest

from scripts.research.v27_horizon_pending_source import transform
from scripts.research.v27_trial_registration import HORIZON_PENDING_WORKER, plan, validate_pending
from scripts.research.v27_horizon_source import transform as warmup


def test_pending_slots_retain_locked_selection_and_clocks():
    source = Path('colab_distribution/v27_horizons.py').read_bytes()
    updated = transform(source)
    compile(updated, '<pending-worker>', 'exec')
    import hashlib
    assert hashlib.sha256(updated).hexdigest() == HORIZON_PENDING_WORKER
    text = updated.decode()
    start = text.index('                    for rank, pos in enumerate(p, 1):')
    end = text.index('                daily[cal[i]] = values', start)
    body = textwrap.dedent(text[start:end])
    data = dict(np=np, p=np.array([1, 0]), y=np.array([0.3, np.nan]), raw=np.array([0.2, np.nan]),
                sl=slice(None), symbols=np.array(['a', 'b']), report={'pending': []},
                year='2022', h=2, k='hgb', i=0, cal=['d0', 'd1', 'd2', 'd3'])
    exec(body, data)
    assert data['report']['pending'] == [{'fold': '2022', 'horizon': 2, 'model': 'hgb',
           'decision': 'd0', 'entry': 'd1', 'scheduled_exit': 'd3', 'symbol': 'b', 'rank': 1,
           'missing_target': True, 'missing_raw': True}]
    historical = Path('output/tasks/horizon-h180-h360-study-20261207/src/horizon_study_worker.py').read_bytes()
    files = {'worker.py': updated, 'legacy.py': warmup(historical, warmup=True),
             'input_license_manifest.json': b'manifest', 'stage2_features.py': b'source',
             'v27_fit_guard.py': Path('colab_distribution/v27_fit_guard.py').read_bytes()}
    assert len(plan(files, report_only=True)) == 112
    pending = data['report']['pending'][0]
    doc = {'pending': [pending], 'daily': {'2022-H2': {'d0': {'hgb': [2, 1, None, None]}}}}
    # Use a supported real horizon in the receipt.
    pending['horizon'] = 5
    doc['daily']['2022-H5'] = doc['daily'].pop('2022-H2')
    validate_pending(doc)
    doc['daily']['2022-H5']['d0']['hgb'][1] = 0
    with pytest.raises(ValueError, match='pending counts'):
        validate_pending(doc)
    with pytest.raises(ValueError):
        transform(source + b'\n')
