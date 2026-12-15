"""讀取事後年報對公司層級退還股款的記載，不推定個人帳戶入帳。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from scripts.research.capture_3481_issuer_annual_report import OUT, URL

RECEIPT_SHA = '8b9ea85e8689bce9a7e54fb2aa29ecaebc78846bb45cf2b3222cf60dbbb1c1bc'


def read_report(folder: Path, expected_sha: str, asof: datetime) -> dict | None:
    if asof.utcoffset() is None:
        raise ValueError('timezone required')
    raw = (folder / 'capture_receipt.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise ValueError('receipt hash mismatch')
    doc = json.loads(raw)
    if (doc.get('schema') != 'baldr.issuer-annual-capture.v1' or doc.get('symbol') != '3481'
            or doc.get('year') != 2023 or doc.get('url') != URL or doc.get('file') != '2023_annual.pdf'
            or doc.get('candidate_only') is not True or doc.get('formal_pit') is not False
            or doc.get('promotion_eligible') is not False):
        raise ValueError('receipt identity mismatch')
    stamp = datetime.fromisoformat(doc['observed_at_utc'])
    if stamp.utcoffset() is None or stamp.year < 2024:
        raise ValueError('invalid capture clock')
    if stamp > asof:
        return None
    payload = (folder / doc['file']).read_bytes()
    if (not payload.startswith(b'%PDF-') or len(payload) != doc['bytes']
            or hashlib.sha256(payload).hexdigest() != doc['sha256']):
        raise ValueError('report hash mismatch')
    return {'symbol': '3481', 'event_year': 2023, 'issuer_reported_refund_date': '2023-09-01',
            'issuer_reported_completed': True, 'observed_at': stamp.isoformat(), 'source_sha256': doc['sha256'],
            'account_received_at': None, 'cash_payable_at': None, 'candidate_only': True,
            'formal_pit': False, 'promotion_eligible': False,
            'limitation': '年報由人工閱讀，僅為公司層級事後說明，不證明個別帳戶實付或盤中時點'}


def main():
    past = datetime.fromisoformat('2023-09-01T09:00:00+08:00')
    now = datetime.now(timezone.utc)
    print(json.dumps({'historic_result': read_report(OUT, RECEIPT_SHA, past),
                      'current_result': read_report(OUT, RECEIPT_SHA, now)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
