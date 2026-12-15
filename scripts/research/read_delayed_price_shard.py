"""以真實完成時間選取較晚補獲的研究分片，不倒填原交易日。"""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

from scripts.research.colab_shards import stamp

TAIPEI = timezone(timedelta(hours=8))


def select_asof(folder: Path, *, day: date, known_at: datetime) -> dict:
    if type(day) is not date or known_at.utcoffset() is None or day > known_at.astimezone(TAIPEI).date():
        raise ValueError('invalid event date or cutoff')
    choices = []
    for path in folder.glob('*/terminal_receipt.json'):
        raw = path.read_bytes()
        receipt = json.loads(raw)
        if receipt.get('status') != 'completed_research_only' or receipt.get('event_date') != day.isoformat():
            continue
        completed = stamp(receipt['completed_at'])
        if completed.date() >= day and completed <= known_at:
            choices.append((completed, path, receipt, hashlib.sha256(raw).hexdigest()))
    if not choices:
        return {'status': 'no_completed_run_by_cutoff', 'source': None}
    earliest = min(item[0] for item in choices)
    selected = [item for item in choices if item[0] == earliest]
    if len(selected) != 1:
        return {'status': 'ambiguous_completion_time', 'source': None}
    completed, path, receipt, receipt_hash = selected[0]
    directory = path.parent / 'adapter/all_field_enriched'
    raw_manifest = (directory / 'manifest.json').read_bytes()
    if receipt.get('adapted_manifest_sha256') != 'sha256:' + hashlib.sha256(raw_manifest).hexdigest():
        raise ValueError('manifest hash mismatch')
    manifest = json.loads(raw_manifest)
    safety = manifest['safety']
    if (safety['research_only'] is not True or safety['candidate_only'] is not True
            or safety['formal_training_allowed'] is not False or safety['excluded_leakage_included']
            or safety['unreviewed_included'] or stamp(manifest['decision_at']) > completed):
        raise ValueError('unsafe source manifest')
    shard, = manifest['shards']
    expected = f'shards/{day.year}/observations.jsonl.gz'
    if (shard['path'] != expected or stamp(shard['max_available_at']) > stamp(manifest['decision_at'])
            or not re.fullmatch(r'sha256:[0-9a-f]{64}', shard['file_sha256'])
            or shard['row_count'] != manifest['row_count']):
        raise ValueError('invalid shard manifest')
    return {'status': 'candidate_available', 'completed_at': completed.isoformat(),
            'receipt_sha256': receipt_hash, 'manifest_sha256': hashlib.sha256(raw_manifest).hexdigest(),
            'source': (directory / expected, shard['file_sha256'][7:], shard['row_count'], stamp(manifest['decision_at'])),
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitation': '實際完成時鐘非原始行情首版；來源、證券身分及 PIT 尚未驗'}
