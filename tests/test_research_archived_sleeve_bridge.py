from datetime import date, datetime
import gzip
import hashlib
import json

import pytest

from ml_module.research_archived_sleeve_bridge import archived_top10_signals


def test_archive_uses_fixed_top_not_outcomes_or_missing_dates():
    day = date(2026, 1, 2)
    stamp = datetime.fromisoformat('2026-01-02T21:20:00+08:00')
    top = [str(i) for i in range(10)]
    doc = {'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'folds': {'2026': {'fits': {'m': {'daily': {'2026-01-02': {'top': top, 'missing': 1}}}}}}}
    def payload():
        raw = gzip.compress(json.dumps(doc).encode())
        return raw, hashlib.sha256(raw).hexdigest()
    args = dict(fold='2026', model='m', sessions=[day, date(2026, 1, 3)], decision_stamps={day: stamp})
    raw, digest = payload()
    before = archived_top10_signals(raw, digest, **args)
    assert before['signals'][0].symbols == tuple(top)
    doc['folds']['2026']['fits']['m']['daily']['2026-01-02']['missing'] = 10
    new_raw, new_digest = payload()
    assert archived_top10_signals(new_raw, new_digest, **args)['signals'] == before['signals']
    with pytest.raises(ValueError, match='archive'):
        archived_top10_signals(new_raw, digest, **args)
    with pytest.raises(ValueError, match='coverage'):
        archived_top10_signals(raw, digest, **{**args, 'decision_stamps': {day: stamp, date(2026, 1, 3): stamp}})
