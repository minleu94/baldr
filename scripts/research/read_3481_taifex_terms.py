"""驗雜湊並按實際擷取時間提供人工覆核的期交所條件；不補現金時鐘。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from scripts.research.capture_3481_taifex_terms import OUT, SOURCES

RECEIPT_SHA = 'ca3a88cceda1b4e1144370a874021768c3b119ac4a13cee48a3280c324697c07'
TERMS = {'2022': {'new_shares_per_1000': 905, 'cash_per_old_share': '0.95',
                  'pause_start': '2022-09-29', 'pause_end': '2022-10-07', 'resume_date': '2022-10-11'},
         '2023': {'new_shares_per_1000': 950, 'cash_per_old_share': '0.5',
                  'pause_start': '2023-08-17', 'pause_end': '2023-08-25', 'resume_date': '2023-08-28'}}


def read_terms(folder: Path, receipt_sha: str, asof: datetime) -> list[dict]:
    if asof.utcoffset() is None:
        raise ValueError('timezone required')
    raw = (folder / 'capture_receipt.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt_sha:
        raise ValueError('receipt hash mismatch')
    doc = json.loads(raw)
    if (doc.get('schema') != 'baldr.taifex-capital-terms-capture.v1' or doc.get('candidate_only') is not True
            or doc.get('formal_pit') is not False or doc.get('promotion_eligible') is not False
            or len(doc['entries']) != len(SOURCES)):
        raise ValueError('invalid receipt scope')
    result = []
    for row, (year, url) in zip(doc['entries'], SOURCES, strict=True):
        if row['year'] != year or row['url'] != url or row['file'] != f'{year}.pdf':
            raise ValueError('source identity mismatch')
        observed = datetime.fromisoformat(row['observed_at_utc'])
        payload = (folder / row['file']).read_bytes()
        if (observed.utcoffset() is None or len(payload) != row['bytes'] or not payload.startswith(b'%PDF-')
                or hashlib.sha256(payload).hexdigest() != row['sha256']):
            raise ValueError('invalid captured notice')
        if observed <= asof:
            result.append({'year': year, 'symbol': '3481', **TERMS[year],
                           'observed_at': observed.isoformat(), 'source_sha256': row['sha256'],
                           'cash_payable_at': None, 'cash_paid_at': None,
                           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                           'limitation': '人工閱讀期交所引述，未自動解析；現金付款時間與實付未證明'})
    return result


def main():
    now = datetime.now(timezone.utc)
    historical = datetime.fromisoformat('2023-08-28T09:00:00+08:00')
    print(json.dumps({'asof_historical_count': len(read_terms(OUT, RECEIPT_SHA, historical)),
                      'asof_now': now.isoformat(), 'terms': read_terms(OUT, RECEIPT_SHA, now)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
