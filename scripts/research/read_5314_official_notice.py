"""Read captured official notice only after its verified observation time."""
from datetime import datetime
import hashlib
import json
from pathlib import Path

from scripts.research.capture_5314_official_notice import OUT, URL, validate

RECEIPT_SHA = '85fcab331023efa9858895934f3f06763344a90cc9b56c4082c0c42bdc452772'


def read_notice(folder: Path, *, receipt_sha256: str, asof: datetime) -> dict | None:
    if asof.utcoffset() is None:
        raise ValueError('asof must include timezone')
    receipt_raw = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != receipt_sha256:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(receipt_raw)
    if (receipt.get('url') != URL or receipt.get('resolved_url') != URL or receipt.get('status') != 200
            or receipt.get('candidate_only') is not True or receipt.get('formal_pit') is not False
            or receipt.get('promotion_eligible') is not False):
        raise ValueError('invalid notice provenance')
    observed = datetime.fromisoformat(receipt['finished_at_utc'])
    started = datetime.fromisoformat(receipt['started_at_utc'])
    if observed.utcoffset() is None or started.utcoffset() is None or started > observed:
        raise ValueError('invalid capture clock')
    if asof < observed:
        return None
    raw = (folder / 'notice.html').read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt['body_sha256'] or len(raw) != receipt['body_bytes']:
        raise ValueError('notice hash mismatch')
    terms = validate(raw)
    if terms != receipt['terms']:
        raise ValueError('notice terms mismatch')
    return {'terms': terms, 'observed_at': observed.isoformat(), 'body_sha256': receipt['body_sha256'],
            'url': URL, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}


def main():
    before = datetime.fromisoformat('2025-03-31T09:00:00+08:00')
    after = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    print(json.dumps({'before': read_notice(OUT, receipt_sha256=RECEIPT_SHA, asof=before),
                      'after': read_notice(OUT, receipt_sha256=RECEIPT_SHA, asof=after)}, ensure_ascii=True))


if __name__ == '__main__':
    main()
