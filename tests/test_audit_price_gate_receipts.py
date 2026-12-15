from datetime import datetime
import hashlib

from scripts.research.audit_price_gate_receipts import choose_receipt, verify_files


def test_only_receipts_before_cutoff_and_matching_bytes(tmp_path):
    folder = tmp_path / 'daily_price'
    folder.mkdir()
    (folder / '20261001.csv').write_bytes(b'one')
    before = {'target_date': '2026-10-01', 'observed_at': '2026-10-01T21:00:00+08:00', 'status': 'blocked',
              'source_files': [{'path': r'D:\FA_Data\daily_price\20261001.csv', 'size_bytes': 3,
                                'sha256': 'sha256:' + hashlib.sha256(b'one').hexdigest()}]}
    future = {**before, 'observed_at': '2026-10-01T22:00:00+08:00'}
    selected = choose_receipt([before, future], '2026-10-01')
    assert selected is before
    assert verify_files(selected, tmp_path, '2026-10-01') == {'twse': 'raw_bytes_match_receipt', 'tpex': 'missing_or_ambiguous_receipt'}
    assert choose_receipt([future], '2026-10-01') is None
