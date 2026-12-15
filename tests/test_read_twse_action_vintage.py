from datetime import date, datetime, timedelta, timezone
import hashlib
import json

from scripts.research import read_twse_action_vintage as module


def test_asof_missing_duplicate_and_future_version(tmp_path, monkeypatch):
    fields = ['股票代號', '資料日期', '權/息', '除權息前收盤價', '除權息參考價']
    document = {'stat': 'OK', 'fields': fields, 'data': [
        ['1111', '115年08月03日', '息', '100', '98'],
        ['2222', '115年08月03日', '權', '80', '70'],
        ['2222', '115年08月03日', '權', '80', '70']]}
    raw = json.dumps(document, ensure_ascii=False).encode()
    (tmp_path / 'old.json').write_bytes(raw)
    entry = {'source_id': module.SOURCE_ID, 'request_year': 2026, 'retrieved_at': '2026-08-04T10:00:00+00:00',
             'response_path': 'old.json', 'response_sha256': 'sha256:' + hashlib.sha256(raw).hexdigest(),
             'http_status': 200, 'http_headers_used_as_publication_time': False}
    future = {**entry, 'retrieved_at': '2026-08-05T10:00:00+00:00', 'response_path': 'not-yet-readable.json'}
    index = b'\n'.join(json.dumps(x).encode() for x in (entry, future))
    (tmp_path / 'raw_index.jsonl').write_bytes(index)
    monkeypatch.setattr(module, 'INDEX_PIN', hashlib.sha256(index).hexdigest())
    at = datetime(2026, 8, 4, 11, tzinfo=timezone.utc)
    args = {'day': date(2026, 8, 3), 'symbols': ['1111', '2222', '3333'], 'known_at': at, 'max_age': timedelta(hours=48)}
    result = module.read_actions(tmp_path, **args)
    assert result['rows']['1111']['label'] == '息'
    assert result['pending'] == {'2222': 'ambiguous_source_row', '3333': 'missing_source_row'}
    before = module.read_actions(tmp_path, **{**args, 'known_at': at - timedelta(hours=2)})
    assert not before['rows'] and all(v == 'no_snapshot_by_decision' for v in before['pending'].values())
    stale = module.read_actions(tmp_path, **{**args, 'max_age': timedelta(minutes=30)})
    assert not stale['rows'] and all(v == 'snapshot_before_event_or_stale' for v in stale['pending'].values())
