"""Compatibility of Paper candidate custody metadata with forward binding."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from app_module.forward_position_thesis_candidate_producer import ForwardPositionThesisCandidateProducer
from data_module.paper_daily_execution_producer import _producer_code_dependencies
from tests.test_forward_position_thesis_candidate_producer import (
    _baseline, _paper_entry_proof, _recommendation, _write_json,
)


def test_forward_binder_accepts_old_and_new_paper_custody_and_checks_candidate_hash(tmp_path: Path) -> None:
    source = _write_json(tmp_path / 'recommendation.json', _recommendation())
    producer = ForwardPositionThesisCandidateProducer(
        tmp_path / 'forward', now_provider=lambda: datetime(2026, 9, 8, 13, 0, tzinfo=timezone.utc),
    )
    result = producer.produce(source)
    candidate = Path(result['candidates'][0]['path'])
    paper, evidence_hash = _paper_entry_proof(
        source_path=source, ledger_path=tmp_path / 'paper.sqlite',
        result_id='scheduled_rec_20260908_051000',
    )
    baseline = _baseline()
    old_payload = json.loads(paper.read_text(encoding='utf-8'))
    fill = old_payload['fills'][0]
    identity = baseline['positions'][0]['position_identity_source']
    identity['entry_fill_id'] = fill['fill_id']
    identity['entry_source_event_id'] = fill['source_event_id']
    identity['entry_evidence_hash'] = evidence_hash
    baseline_path = _write_json(tmp_path / 'baseline.json', baseline)

    assert 'producer_code_dependencies' not in old_payload
    old_result = producer.bind(candidate, baseline_path, paper_candidate_path=paper)
    assert old_result['status'] == 'bound', old_result

    new_payload = dict(old_payload)
    new_payload['producer_code_dependencies'] = _producer_code_dependencies()
    body = {k: v for k, v in new_payload.items() if k != 'content_sha256'}
    new_payload['content_sha256'] = 'sha256:' + hashlib.sha256(json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
    ).encode('utf-8')).hexdigest()
    new_path = _write_json(tmp_path / 'new-paper.json', new_payload)
    new_result = producer.bind(candidate, baseline_path, paper_candidate_path=new_path)
    assert new_result['status'] == 'bound', new_result

    tampered = dict(new_payload)
    tampered['producer_code_dependencies'] = {'data_module/paper_execution_policy.py': 'sha256:' + '0' * 64}
    tampered_path = _write_json(tmp_path / 'tampered-paper.json', tampered)
    rejected = producer.bind(candidate, baseline_path, paper_candidate_path=tampered_path)
    assert rejected['status'] == 'blocked'
    assert any('paper_execution_candidate_content_hash_mismatch' in item for item in rejected['blockers'])
