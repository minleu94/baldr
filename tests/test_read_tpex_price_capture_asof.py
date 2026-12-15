from datetime import datetime
import hashlib
import json

import pytest

from scripts.research.read_tpex_price_capture_asof import read_prices


def test_asof_requires_capture_time_and_source_integrity(tmp_path):
    data = {'stat': 'ok', 'date': '20220504', 'tables': [{'date': '111/05/04',
            'fields': ['代號', '開盤 ', '收盤 '], 'data': [['a', '1,025', '1,030']]}]}
    raw = json.dumps(data, ensure_ascii=False).encode()
    (tmp_path / 'response.json').write_bytes(raw)
    receipt = {'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'requested_date': '2022-05-04', 'observed_at_utc': '2026-12-15T13:00:00+00:00',
               'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
    receipt_raw = json.dumps(receipt).encode()
    (tmp_path / 'capture_receipt.json').write_bytes(receipt_raw)
    args = dict(receipt_sha256=hashlib.sha256(receipt_raw).hexdigest(), day='2022-05-04', symbols=['a', 'b'])
    before = read_prices(tmp_path, **args, known_at=datetime.fromisoformat('2022-05-05T00:00:00+00:00'))
    assert before['rows'] == {} and before['pending'] == ['a', 'b']
    after = read_prices(tmp_path, **args, known_at=datetime.fromisoformat('2026-12-15T13:00:00+00:00'))
    assert after['rows']['a']['open_raw'] == '1025' and after['pending'] == ['b']
    (tmp_path / 'response.json').write_bytes(b'{}')
    with pytest.raises(ValueError, match='source hash'):
        read_prices(tmp_path, **args, known_at=datetime.fromisoformat('2026-12-16T00:00:00+00:00'))
