"""唯讀核對批次原件、實際時鐘與固定缺價鍵，無正式資料變更。"""
from datetime import datetime
import hashlib
import json

from scripts.research.audit_warmup_corporate_pause_leads import INPUT, INPUT_SHA256
from scripts.research.capture_tpex_20220504_prices import OUT as SINGLE, analyze
from scripts.research.capture_tpex_missing_day_batch import OUT as BATCH, ROOT

RETRY = ROOT / 'output/tasks/p0-ml-research-20261215/official_tpex_missing_days_retry_20220608_v1'


def main():
    raw = INPUT.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INPUT_SHA256:
        raise ValueError('missing-key audit changed')
    keys = json.loads(raw)['keys']
    receipts = []
    one = json.loads((SINGLE / 'capture_receipt.json').read_text(encoding='utf8'))
    receipts.append((SINGLE, {**one, 'file': 'response.json'}))
    for folder in (BATCH, RETRY):
        data = json.loads((folder / 'capture_receipt.json').read_text(encoding='utf8'))
        if data['candidate_only'] is not True or data['formal_pit'] is not False:
            raise ValueError('invalid capture scope')
        receipts.extend((folder, entry) for entry in data['reports'] if 'error' not in entry)
    days = set()
    counts = {}
    for folder, entry in receipts:
        day = entry['requested_date']
        if day in days or datetime.fromisoformat(entry['observed_at_utc']).utcoffset() is None:
            raise ValueError('duplicate date or invalid observation clock')
        days.add(day)
        data = (folder / entry['file']).read_bytes()
        if len(data) != entry['bytes'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise ValueError('source hash mismatch')
        symbols = sorted({row['symbol'] for row in keys if row['day'] == day})
        summary = analyze(json.loads(data.decode('utf-8-sig')), symbols, day=day)
        if summary != entry['summary']:
            raise ValueError('capture summary mismatch')
        counts[day] = {'target': len(symbols), 'valid_open_close': summary['valid_open_close'],
                       'missing': summary['missing']}
    print(json.dumps({'days': counts, 'target': sum(item['target'] for item in counts.values()),
                      'valid_open_close': sum(item['valid_open_close'] for item in counts.values()),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['事後取得不代表當時版本、可成交或正式 PIT', '只核對開收欄位，不構成回測']},
                     ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
