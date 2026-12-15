"""按實際擷取時鐘讀取 MOPS 月營收更正公告；不回填歷史 PIT。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from scripts.research.read_5371_exchange_notice import Text

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/mops-2371-revenue-revision-v1'
RECEIPT_SHA = 'f255312228a23a2469aff640699c9faf3bccea10c369fc52f18ee3cb8717b096'


def read_revision(folder: Path, *, known_at: datetime) -> dict | None:
    if known_at.utcoffset() is None:
        raise ValueError('時鐘必須帶時區')
    raw_receipt = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != RECEIPT_SHA:
        raise ValueError('收據雜湊不符')
    receipt = json.loads(raw_receipt)
    if (receipt['symbol'] != '2371' or receipt['formal_database_written'] is not False
            or receipt['model_trained'] is not False):
        raise ValueError('擷取範圍不符')
    entries = [row for row in receipt['items'] if row['name'] == 'detail.html']
    if len(entries) != 1:
        raise ValueError('明細不唯一')
    item = entries[0]
    if (item['spoke_date'], item['spoke_time'], item['seq_no']) != ('20240812', '173251', '2'):
        raise ValueError('公告索引不符')
    observed = datetime.fromisoformat(item['observed_at_utc'])
    if observed.utcoffset() is None:
        raise ValueError('擷取時鐘無時區')
    if known_at < observed:
        return None
    raw = (folder / 'detail.html').read_bytes()
    if len(raw) != item['bytes'] or hashlib.sha256(raw).hexdigest() != item['sha256']:
        raise ValueError('原件雜湊不符')
    parser = Text()
    parser.feed(raw.decode('utf8'))
    text = re.sub(r'\s+', '', ''.join(parser.parts))
    tokens = ('(上市公司)2371', '發言日期113/08/12', '發言時間17:32:51',
              '更正前金額/內容/頁次:民國113年06月當期營收4,931,114仟元',
              '更正後金額/內容/頁次:民國113年06月當期營收4,764,670仟元')
    if any(token not in text for token in tokens):
        raise ValueError('公告內容不符')
    return {'symbol': '2371', 'period': '2024-06', 'unit': 'TWD_thousand',
            'before_value': 4931114, 'after_value': 4764670,
            'correction_announced_at': '2024-08-12T17:32:51+08:00', 'observed_at': observed.isoformat(),
            'first_announcement_at': None, 'prior_version_available_at': None,
            'source_sha256': item['sha256'], 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False,
            'limitations': ['兩值僅為事後公告轉述，未證原始發布、其他修訂或任何歷史時點可得',
                            '公告時間不等於本次系統擷取時間，不用舊值回填訓練']}
