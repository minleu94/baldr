"""依實際擷取時間讀取 2371 年度 F22 索引，不推論未保存的版本。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/mops-f22-2371-year-2024-v1'
RECEIPT_SHA = '87526c67a0ac44c8b14f3bea5fcbfac59f962dee10d35e7b4f09315d59124dda'


def read_index(folder: Path, *, known_at: datetime) -> dict | None:
    if known_at.utcoffset() is None:
        raise ValueError('時鐘必須帶時區')
    raw_receipt = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != RECEIPT_SHA:
        raise ValueError('收據雜湊不符')
    receipt = json.loads(raw_receipt)
    if (receipt['symbol'] != '2371' or receipt['year'] != 2024 or receipt['radio_cm'] != '2'
            or receipt['item'] != 'F22' or receipt['http_status'] != 200
            or receipt['formal_database_written'] is not False or receipt['model_trained'] is not False):
        raise ValueError('查詢範圍不符')
    observed = datetime.fromisoformat(receipt['observed_at_utc'])
    if observed.utcoffset() is None:
        raise ValueError('擷取時鐘無時區')
    if known_at < observed:
        return None
    raw = (folder / 'source.json').read_bytes()
    if len(raw) != receipt['bytes'] or hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('原件雜湊不符')
    doc = json.loads(raw.decode('utf-8-sig'))
    rows = doc.get('data')
    if (doc.get('status') != 'success' or not isinstance(rows, list) or not rows
            or any(row.get('COMPANY_ID') != '2371' or row.get('AN_CODE') != 'F22' for row in rows)):
        raise ValueError('回應內容不符')
    june = [row for row in rows if row.get('SUBJECT') == '113年6月營業收入']
    if len(june) != 1 or (june[0].get('CDATE'), june[0].get('CTIME')) != ('113/08/12', '17:38:20'):
        raise ValueError('六月事件不符')
    return {'symbol': '2371', 'rows': len(rows), 'june_matching_events': len(june),
            'current_index_june_event_at': '2024-08-12T17:38:20+08:00',
            'observed_at': observed.isoformat(), 'source_sha256': receipt['sha256'],
            'first_announcement_at': None, 'original_value_available_at': None,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['事後索引不保證全部版本與首次公告均留存',
                            '事件時間不證明目前詳頁數值在該時間已存在']}
