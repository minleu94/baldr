from datetime import date

import pytest

from scripts.research.build_quarterly_custodied_daily_mask import build
from scripts.research.build_quarterly_custodied_sensitivity import CUSTODY_SHA


def evidence():
    custody = {'schema': 'baldr.p0.quarterly-custody-index.v1', 'formal_pit': False,
               'promotion_eligible': False, 'index_known_at': '2026-11-15T00:03:10+00:00', 'symbols': []}
    prior = {'schema': 'baldr.p0.quarterly-custodied-sensitivity.v1', 'custody_sha256': CUSTODY_SHA,
             'formal_pit': False, 'promotion_eligible': False, 'training_upload_eligible': False, 'scenarios': []}
    return custody, prior


def test_rejects_pre_custody_dates_and_quarter_change():
    custody, prior = evidence()
    with pytest.raises(ValueError, match='fixed availability'):
        build(custody, prior, [date(2026, 11, 15)])
    with pytest.raises(ValueError, match='fixed availability'):
        build(custody, prior, [date(2026, 12, 31), date(2027, 1, 1)])


def test_rejects_training_scope_or_unsupported_endpoints():
    custody, prior = evidence()
    prior['training_upload_eligible'] = True
    with pytest.raises(ValueError, match='source scope'):
        build(custody, prior, [date(2026, 11, 16)])
    prior['training_upload_eligible'] = False
    with pytest.raises(KeyError):
        build(custody, prior, [date(2026, 11, 16)])
