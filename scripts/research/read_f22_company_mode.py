"""按擷取時鐘核對 MOPS F22 公司模式與陽性對照。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/mops-f22-company-mode-v1'
RECEIPT_SHA = '46f6a4a0384e0338469180a40aec2242a9f2840273a784eaaccab92475d7cc8f'


def read_search(folder: Path, *, known_at: datetime) -> dict | None:
    if known_at.utcoffset() is None:
        raise ValueError('時鐘必須帶時區')
    raw_receipt = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != RECEIPT_SHA:
        raise ValueError('收據雜湊不符')
    receipt = json.loads(raw_receipt)
    if (receipt['mode'] != 'company' or receipt['radio_cm'] != '2' or receipt['item'] != 'F22'
            or receipt['formal_database_written'] is not False or receipt['model_trained'] is not False):
        raise ValueError('查詢範圍不符')
    items = {item['symbol']: item for item in receipt['items']}
    if (len(receipt['items']) != 2 or set(items) != {'2371', '6589'}
            or (items['2371']['start'], items['2371']['end']) != ('1130701', '1130731')
            or (items['6589']['start'], items['6589']['end']) != ('1130710', '1130710')):
        raise ValueError('查詢清單不符')
    clocks = [datetime.fromisoformat(item['observed_at_utc']) for item in items.values()]
    if any(stamp.utcoffset() is None for stamp in clocks):
        raise ValueError('擷取時鐘無時區')
    observed = max(clocks)
    if known_at < observed:
        return None
    docs = {}
    for symbol, item in items.items():
        if item['name'] != symbol + '.json':
            raise ValueError('來源路徑不符')
        raw = (folder / item['name']).read_bytes()
        if len(raw) != item['bytes'] or hashlib.sha256(raw).hexdigest() != item['sha256']:
            raise ValueError('原件雜湊不符')
        docs[symbol] = json.loads(raw.decode('utf-8-sig').strip())
    target, control = docs['2371'], docs['6589']
    if target.get('status') != 'fail' or target.get('data') != [] or target.get('message') != ['查無公告資料']:
        raise ValueError('目標回應不符')
    rows = control.get('data')
    if (control.get('status') != 'success' or not isinstance(rows, list) or len(rows) != 1
            or rows[0].get('COMPANY_ID') != '6589' or rows[0].get('CDATE') != '113/07/10'
            or rows[0].get('AN_CODE') != 'F22'):
        raise ValueError('陽性對照不符')
    return {'target': '2371', 'target_count': 0, 'target_message': '查無公告資料',
            'control': '6589', 'control_count': len(rows), 'control_time': rows[0]['CTIME'],
            'observed_at': observed.isoformat(), 'source_sha256': {key: item['sha256'] for key, item in items.items()},
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['事後公司模式查詢不證明歷史事件不存在或回應包含所有修訂',
                            '陽性對照只證明同日該個案能返回，不證明所有公司／日期查詢完整']}
