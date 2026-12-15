from datetime import date, datetime
import hashlib
import json

from scripts.research.audit_price_projection_window import choose_manifest


def test_future_manifest_does_not_become_candidate(tmp_path):
    body = json.dumps({'source_date': '20261116', 'observed_at': '2026-11-18T06:21:00+08:00'}).encode()
    (tmp_path / (hashlib.sha256(body).hexdigest() + '.json')).write_bytes(body)
    args = {'day': date(2026, 11, 16)}
    assert choose_manifest(tmp_path, cutoff=datetime.fromisoformat('2026-11-17T21:20:00+08:00'), **args)['status'] == 'no_manifest_by_cutoff'
    assert choose_manifest(tmp_path, cutoff=datetime.fromisoformat('2026-12-11T21:20:00+08:00'), **args)['status'] == 'manifest_candidate'
