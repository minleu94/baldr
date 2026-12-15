"""依實際擷取時鐘讀取 6919 事後 MOPS 換股公告。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from scripts.research.read_5371_exchange_notice import Text

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/mops-6919-split-capture-v1'
RECEIPT_SHA = 'bb287bffe83b195eea547cebb42a85e04852cc692d3aefe6f54f4f821cb381b2'


def read_notice(folder: Path, *, known_at: datetime) -> dict | None:
    if known_at.utcoffset() is None:
        raise ValueError('時鐘必須帶時區')
    receipt_raw = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('收據雜湊不符')
    receipt = json.loads(receipt_raw)
    if receipt['symbol'] != '6919' or receipt['formal_database_written'] is not False or receipt['model_trained'] is not False:
        raise ValueError('擷取範圍不符')
    entries = [item for item in receipt['items'] if item['name'] == 'detail-2.html']
    if len(entries) != 1:
        raise ValueError('明細不唯一')
    entry = entries[0]
    if (entry['spoke_date'], entry['spoke_time'], entry['seq_no']) != ('20250626', '154526', '2'):
        raise ValueError('索引身分不符')
    observed = datetime.fromisoformat(entry['observed_at_utc'])
    if observed.utcoffset() is None:
        raise ValueError('擷取時鐘無時區')
    if known_at < observed:
        return None
    raw = (folder / 'detail-2.html').read_bytes()
    if len(raw) != entry['bytes'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
        raise ValueError('原件雜湊不符')
    parser = Text()
    parser.feed(raw.decode('utf8'))
    content = re.sub(r'\s+', '', ''.join(parser.parts))
    required = ('(上市公司)6919', '發言日期114/06/26', '發言時間15:45:26',
                '原每股面額新台幣5元', '已發行總股數為155,489,786股',
                '新每股面額新台幣0.5元', '預計總股數為1,554,897,860股',
                '舊股票停止交易期間:民國114年7月14日起至114年7月20日',
                '新股票上市買賣日:民國114年7月21日')
    if any(token not in content for token in required):
        raise ValueError('公告內容不符')
    return {'symbol': '6919', 'pause_start': '2025-07-14', 'pause_end': '2025-07-20',
            'new_listing_date': '2025-07-21', 'announced_at': '2025-06-26T15:45:26+08:00',
            'observed_at': observed.isoformat(), 'old_total_shares': 155489786,
            'expected_new_total_shares': 1554897860, 'aggregate_ratio': [10, 1],
            'individual_exchange_terms_verified': False, 'cash_terms': None,
            'source_sha256': entry['sha256'], 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False,
            'limitations': ['10:1 僅由公告總股數推算；未單獨核證個別帳戶換股與現金條件',
                            '事後擷取不證明歷史首版或成交，發言時間不等於本系統觀測時間']}
