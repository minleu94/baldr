"""Read the 5820 notice only after verified retrieval; never backdate custody."""
from datetime import datetime
import hashlib
import json
from pathlib import Path

from scripts.research.capture_5820_merger_notice import OUT, URL, validate

RECEIPT_SHA = '82cd931126d6d30ed7626a424f7400805b58ca7651d5ca8a340df39d455dbf45'


def read_notice(folder: Path, *, receipt_sha256: str, asof: datetime) -> dict | None:
    if asof.utcoffset() is None:
        raise ValueError('timezone required')
    raw = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt_sha256:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(raw)
    if (receipt.get('url') != URL or receipt.get('status') != 200 or receipt.get('candidate_only') is not True
            or receipt.get('formal_pit') is not False or receipt.get('promotion_eligible') is not False):
        raise ValueError('invalid notice scope')
    started = datetime.fromisoformat(receipt['started_at_utc'])
    finished = datetime.fromisoformat(receipt['finished_at_utc'])
    if started.utcoffset() is None or finished.utcoffset() is None or started > finished:
        raise ValueError('invalid source clock')
    if asof < finished:
        return None
    body = (folder / 'notice.html').read_bytes()
    if len(body) != receipt['body_bytes'] or hashlib.sha256(body).hexdigest() != receipt['body_sha256']:
        raise ValueError('notice hash mismatch')
    terms = validate(body, receipt['encoding'])
    if terms != receipt['terms']:
        raise ValueError('notice terms mismatch')
    return {'terms': terms, 'observed_at': finished.isoformat(), 'source_sha256': receipt['body_sha256'],
            'url': URL, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
