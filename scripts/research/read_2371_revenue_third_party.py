"""按擷取時鐘讀取 PTT 月營收線索；第三方文字不授歷史 PIT。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from scripts.research.read_5371_exchange_notice import Text

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/ptt-2371-revenue-20240710-v1'
RECEIPT_SHA = 'ad452d054cf265031741dc0102a81316dc97e53ecdb5f7ea89637ec6200c7b11'


def read_clue(folder: Path, *, known_at: datetime) -> dict | None:
    if known_at.utcoffset() is None:
        raise ValueError('時鐘必須帶時區')
    receipt_raw = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('收據雜湊不符')
    receipt = json.loads(receipt_raw)
    if receipt['formal_database_written'] is not False or receipt['model_trained'] is not False:
        raise ValueError('擷取範圍不符')
    observed = datetime.fromisoformat(receipt['observed_at_utc'])
    if observed.utcoffset() is None:
        raise ValueError('擷取時鐘無時區')
    if known_at < observed:
        return None
    raw = (folder / 'source.html').read_bytes()
    if len(raw) != receipt['bytes'] or hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('原件雜湊不符')
    parser = Text()
    parser.feed(raw.decode('utf8'))
    text = re.sub(r'\s+', '', ''.join(parser.parts))
    required = ('[情報]2371大同6月營收', 'WedJul1017:24:012024', '民國113年06月單位：新台幣仟元',
                '本月4,931,114', '來源：公開資訊觀測站')
    if any(token not in text for token in required):
        raise ValueError('文章內容不符')
    return {'symbol': '2371', 'period': '2024-06', 'reported_revenue_thousand_twd': 4931114,
            'page_claimed_post_at': '2024-07-10T17:24:01+08:00', 'observed_at': observed.isoformat(),
            'source_sha256': receipt['sha256'], 'source_url': receipt['url'],
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['第三方文章是事後擷取，未獨立驗證發文或編輯歷史',
                            '無法以此證明官方首次發布時鐘、原始頁版本或訓練資格']}
