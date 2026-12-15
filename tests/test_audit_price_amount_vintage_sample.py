from datetime import datetime, timezone
import gzip
import hashlib
import json

import pytest

from scripts.research.audit_price_amount_vintage_sample import read_amounts


def test_amount_clock_and_hash(tmp_path):
    cutoff = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    row = {'entity_id': '2330', 'event_date': '2026-12-01', 'family': 'daily_prices',
           'schema_version': 'ml-pit-observation.v1', 'available_at': cutoff.isoformat(),
           'source_available_at': cutoff.isoformat(), 'quality_blocked_mask': [], 'staleness_mask': [],
           'values': [{'feature_id': 'daily_prices.成交金額', 'unit': 'TWD', 'scale': 0, 'value_int': 123}]}
    path = tmp_path / 'shard.gz'
    raw = gzip.compress(json.dumps(row).encode())
    path.write_bytes(raw)
    source = (path, hashlib.sha256(raw).hexdigest(), 1, cutoff)
    assert read_amounts(source, '2026-12-01', ('2330', '2317')) == {'2330': {'status': 'observed', 'value': 123}, '2317': {'status': 'missing_symbol'}}
    with pytest.raises(ValueError, match='hash'):
        read_amounts((path, 'wrong', 1, cutoff), '2026-12-01', ('2330',))
