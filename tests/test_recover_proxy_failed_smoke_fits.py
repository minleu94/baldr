import pytest

from ml_module.research_trial_registry import make_record
from scripts.research.recover_proxy_failed_smoke_fits import verify_rows


def test_fit_receipts_require_matching_ids_hashes_and_both_states():
    hashes = {'source': 'a'*64}
    rows = [make_record(run_id='synthetic', fit_key=f'outer:{status}:key',
                        spec={'input_hashes': hashes}, evidence={'source': 'a'*64}, details={'status': status})
            for status in ('planned', 'fit_succeeded')]
    verify_rows(rows, run_id='synthetic', outer='outer', fit_keys={'key'}, hashes=hashes)
    with pytest.raises(ValueError, match='mismatch'):
        verify_rows(rows[:1], run_id='synthetic', outer='outer', fit_keys={'key'}, hashes=hashes)
    rows[1]['spec']['input_hashes'] = {'source': 'b'*64}
    with pytest.raises(ValueError, match='mismatch'):
        verify_rows(rows, run_id='synthetic', outer='outer', fit_keys={'key'}, hashes=hashes)
