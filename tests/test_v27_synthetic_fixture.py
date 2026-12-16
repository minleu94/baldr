from pathlib import Path

from colab_distribution import v27_synthetic_fixture as fixture
from colab_distribution.v27_tree_worker import columns, split
from scripts.research.v27_trial_registration import PROFILES, plan


def test_fixture_has_valid_single_fold_and_registered_synthetic_sources():
    data = fixture.build_dataset(Path('.'), Path('.'))
    assert columns(fixture) == PROFILES
    train, test = split(data['days'], data['exits'], data['y'], '2022', '2022')
    assert int(train.sum()) == 80 and int(test.sum()) == 20
    files = {'worker.py': Path('colab_distribution/v27_tree_worker.py').read_bytes(),
             'v27_fit_guard.py': Path('colab_distribution/v27_fit_guard.py').read_bytes(),
             'stage2_features.py': Path('colab_distribution/v27_synthetic_fixture.py').read_bytes(),
             'input_license_manifest.json': b'{"synthetic_only":true}'}
    assert len(plan(files, report_only=False)) == 40
