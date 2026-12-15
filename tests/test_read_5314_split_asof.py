from datetime import datetime
import hashlib
import json
from zipfile import ZipFile

import pytest

from scripts.research.read_5314_split_asof import read_terms


def test_archive_completion_clock_and_integrity(tmp_path):
    html = ('<th>停止買賣日期:</th><td>114/03/20</td><th>恢復買賣日期:</th><td>114/03/31</td>'
            '<th>變更股票面額換股率:</th><td>20.00000000</td>')
    raw = json.dumps({'tables': [{'fields': ['證券代號', '恢復買賣日期', '詳細資料'],
                                 'data': [['5314', '1140331', html]]}]}).encode()
    manifest = {'captured_at_utc': '2026-11-09T20:49:52+00:00',
                'qualification': {'raw_source_candidates_only': True, 'historical_source_completeness_proven': False},
                'annual_response_receipts': [{'response_path': 'raw/par_value_resume_reference_2025_attempt1.bin',
                     'status': 'success', 'response_sha256': hashlib.sha256(raw).hexdigest()}]}
    path = tmp_path / 'tpex_action_reference_candidates_v1.zip'
    with ZipFile(path, 'w') as z:
        z.writestr('manifest.json', json.dumps(manifest))
        z.writestr('raw/par_value_resume_reference_2025_attempt1.bin', raw)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    args = dict(archive_sha256=digest)
    assert read_terms(tmp_path, **args, asof=datetime.fromisoformat('2026-11-09T20:49:52+00:00')) is None
    row = read_terms(tmp_path, **args, asof=datetime.fromisoformat('2026-11-09T20:49:53+00:00'))
    assert row['new_shares_numerator'] == 20 and row['cash_terms'] is None
    assert read_terms(tmp_path, **args, asof=datetime.fromisoformat('2025-03-31T09:00:00+08:00')) is None
    with pytest.raises(ValueError, match='archive hash'):
        read_terms(tmp_path, archive_sha256='0' * 64, asof=datetime.fromisoformat('2026-12-01T00:00:00+00:00'))
