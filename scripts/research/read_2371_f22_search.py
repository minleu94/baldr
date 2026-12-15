"""按實際擷取時鐘查核 F22 搜尋回應；缺列不視為未公告。"""
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/mops-f22-2371-20240710-v1'
RECEIPT_SHA = '239f654f8a64567f6b45f90e7022f7a013e49e5a0fb831811b35c283fe37c673'


def read_search(folder: Path, *, known_at: datetime) -> dict | None:
    if known_at.utcoffset() is None:
        raise ValueError('時鐘必須帶時區')
    raw_receipt = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != RECEIPT_SHA:
        raise ValueError('收據雜湊不符')
    receipt = json.loads(raw_receipt)
    expected = {'start': '1130710', 'end': '1130710', 'co_id': '2371', 'market': 'sii', 'item': 'F22'}
    if (receipt['request'] != expected or receipt['formal_database_written'] is not False
            or receipt['model_trained'] is not False):
        raise ValueError('查詢範圍不符')
    observed = datetime.fromisoformat(receipt['observed_at_utc'])
    if observed.utcoffset() is None:
        raise ValueError('擷取時鐘無時區')
    if known_at < observed:
        return None
    raw = (folder / 'source.json').read_bytes()
    if len(raw) != receipt['bytes'] or hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('原件雜湊不符')
    doc = json.loads(raw.decode('utf-8-sig').strip())
    rows = doc.get('data')
    if doc.get('status') != 'success' or not isinstance(rows, list) or not rows:
        raise ValueError('查詢回應無效')
    if any(not isinstance(item, dict) or item.get('CDATE') != '113/07/10'
           or item.get('AN_CODE') != 'F22' for item in rows):
        raise ValueError('回應日期或類型不符')
    matching = [item for item in rows if item.get('COMPANY_ID') == '2371']
    return {'rows': len(rows), 'matching_2371': len(matching),
            'other_company_rows': len(rows) - len(matching),
            'subjects_2371': dict(Counter(item.get('SUBJECT', '') for item in matching)),
            'observed_at': observed.isoformat(), 'source_sha256': receipt['sha256'],
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['伺服器未依指定代號過濾，回應是否完整或是否保留原版未知',
                            '缺列不代表當時未申報；事後搜尋不證明歷史 PIT']}
