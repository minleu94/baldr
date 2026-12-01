from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest

from data_module.official_daily_price_custody import persist_official_daily_price_response
from data_module.odd_lot_custody_binding import load_candidate_custody


TIME = datetime(2026, 11, 20, 1, tzinfo=timezone.utc)


def _candidate(root: Path):
    outcomes = []
    for kind, name, selector in [('daily', 'MI_INDEX', 'type'), ('intraday', 'TWTC7U', 'selectType'), ('afterhours', 'TWT53U', 'selectType')]:
        url = f'https://www.twse.com.tw/exchangeReport/{name}?date=20261022&response=json&{selector}=ALL'
        body = json.dumps({'stat': 'OK', 'date': '20261022', 'kind': kind}).encode()
        custody = persist_official_daily_price_response(
            output_root=root, venue='twse', source_id=f'twse.{name}.candidate', source_date='20261022',
            requested_url=url, final_url=url, request_parameters={}, http_status=200,
            response_headers={}, raw_response=body, captured_at=TIME, row_count=1,
            source_columns=['證券代號'], parser_id='odd-lot-evidence-candidate.v1',
        )
        outcomes.append({'day': '20261022', 'kind': kind, 'status': 'captured', 'custody': custody})
    manifest = {'schema_version': 'oddlot-research-custody-candidate.v1', 'finished_at': (TIME + timedelta(seconds=1)).isoformat(), 'historical_pit_eligible': False, 'formal_source_contract_eligible': False, 'outcomes': outcomes}
    path = root / 'candidate.json'
    path.write_text(json.dumps(manifest), encoding='utf-8')
    return 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest(), manifest


def test_matching_custody_and_manifest_are_bound_to_decision_time(tmp_path):
    sha, _ = _candidate(tmp_path)
    bound = load_candidate_custody(root=tmp_path, manifest_sha256=sha, decision_at=TIME + timedelta(seconds=1))
    assert set(next(iter(bound.values()))) == {'daily', 'intraday', 'afterhours'}
    with pytest.raises(ValueError, match='candidate_not_available_at_decision'):
        load_candidate_custody(root=tmp_path, manifest_sha256=sha, decision_at=TIME)


def test_manifest_or_source_tampering_blocks(tmp_path):
    sha, manifest = _candidate(tmp_path)
    raw = Path(manifest['outcomes'][0]['custody']['raw_response_path'])
    raw.write_bytes(b'changed')
    with pytest.raises(ValueError, match='candidate_hash_mismatch'):
        load_candidate_custody(root=tmp_path, manifest_sha256=sha, decision_at=TIME + timedelta(seconds=5))
    (tmp_path / 'candidate.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='candidate_hash_mismatch'):
        load_candidate_custody(root=tmp_path, manifest_sha256=sha, decision_at=TIME + timedelta(seconds=5))


@pytest.mark.parametrize('http_status', [None, '200', True, 503])
def test_observation_rejects_invalid_http_status_with_matching_hashes(tmp_path, http_status):
    _, manifest = _candidate(tmp_path)
    custody = manifest['outcomes'][0]['custody']
    path = Path(custody['observation_receipt_path'])
    receipt = json.loads(path.read_bytes())
    receipt['response']['http_status'] = http_status
    receipt.pop('content_sha256')
    body = json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    receipt['content_sha256'] = 'sha256:' + hashlib.sha256(body.encode('utf-8')).hexdigest()
    path.write_text(json.dumps(receipt), encoding='utf-8')
    custody['observation_receipt_sha256'] = 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()
    manifest_path = tmp_path / 'candidate.json'
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    sha = 'sha256:' + hashlib.sha256(manifest_path.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match='candidate_response_invalid'):
        load_candidate_custody(root=tmp_path, manifest_sha256=sha, decision_at=TIME + timedelta(seconds=5))


def test_incomplete_source_set_is_not_accepted(tmp_path):
    sha, manifest = _candidate(tmp_path)
    manifest['outcomes'].pop()
    path = tmp_path / 'candidate.json'
    path.write_text(json.dumps(manifest), encoding='utf-8')
    sha = 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='candidate_source_set_incomplete'):
        load_candidate_custody(root=tmp_path, manifest_sha256=sha, decision_at=TIME + timedelta(seconds=5))


def test_duplicate_manifest_key_is_rejected_even_with_matching_hash(tmp_path):
    _candidate(tmp_path)
    path = tmp_path / 'candidate.json'
    path.write_text('{"schema_version":"x","schema_version":"y"}', encoding='utf-8')
    sha = 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='candidate_duplicate_json_key'):
        load_candidate_custody(root=tmp_path, manifest_sha256=sha, decision_at=TIME + timedelta(seconds=5))
