from datetime import date, datetime
import hashlib
import json

from scripts.research import read_backfilled_official_amounts as module


def test_early_cutoff_does_not_read_future_source(tmp_path, monkeypatch):
    raw = json.dumps({'twse_daily': {'source_diagnostics': [{'date': '2026-11-16', 'outcome': 'success',
                 'source_custody': {'captured_at': '2026-11-17T22:21:15+00:00', 'status': 'captured'},
                 'row_projection_manifest': {}}]}}).encode()
    path = tmp_path / 'summary.json'
    path.write_bytes(raw)
    monkeypatch.setattr(module, 'SUMMARY', path)
    monkeypatch.setattr(module, 'SUMMARY_PIN', hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(module.twse, '_load_projection_manifest', lambda **kwargs: (_ for _ in ()).throw(AssertionError('must not read future')))
    result = module.read_amounts(day=date(2026, 11, 16), venue='twse', symbols=['2330'],
                                 known_at=datetime.fromisoformat('2026-11-17T21:20:00+08:00'))
    assert result['pending'] == {'2330': 'not_captured_yet'} and result['rows'] == {}
