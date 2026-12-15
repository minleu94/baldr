"""依實際擷取時鐘讀取 8249 事後 MOPS 現金減資公告。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from scripts.research.read_5371_exchange_notice import Text

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/mops-8249-reduction-capture-v1'
RECEIPT_SHA = '50dd71e6074d49904a448c4a586ee6a42f462c7569495e4c546c8d249b94cd0e'


def read_notice(folder: Path, *, known_at: datetime) -> dict | None:
    if known_at.utcoffset() is None:
        raise ValueError('時鐘必須帶時區')
    receipt_raw = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('收據雜湊不符')
    receipt = json.loads(receipt_raw)
    if receipt['symbol'] != '8249' or receipt['formal_database_written'] is not False or receipt['model_trained'] is not False:
        raise ValueError('擷取範圍不符')
    entries = [item for item in receipt['items'] if item['name'] == 'detail-20240813.html']
    if len(entries) != 1:
        raise ValueError('明細不唯一')
    entry = entries[0]
    if (entry['spoke_date'], entry['spoke_time'], entry['seq_no']) != ('20240813', '150718', '1'):
        raise ValueError('索引身分不符')
    observed = datetime.fromisoformat(entry['observed_at_utc'])
    if observed.utcoffset() is None:
        raise ValueError('擷取時鐘無時區')
    if known_at < observed:
        return None
    raw = (folder / 'detail-20240813.html').read_bytes()
    if len(raw) != entry['bytes'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
        raise ValueError('原件雜湊不符')
    parser = Text()
    parser.feed(raw.decode('utf8'))
    content = re.sub(r'\s+', '', ''.join(parser.parts))
    required = ('(上市公司)8249', '發言日期113/08/13', '發言時間15:07:18',
                '每股退還股款現金新台幣1元', '每仟股換發900股',
                '減資股票停止在交易市場買賣日期：民國113年10月09日至民國113年10月18日',
                '換發新股暨上市買賣日期(即舊股票終止上市日)：民國113年10月21日',
                '現金減資退還股款發放日期：民國113年10月21日')
    if any(token not in content for token in required):
        raise ValueError('公告內容不符')
    return {'symbol': '8249', 'pause_start': '2024-10-09', 'pause_end': '2024-10-18',
            'new_listing_date': '2024-10-21', 'announced_at': '2024-08-13T15:07:18+08:00',
            'observed_at': observed.isoformat(), 'new_shares_numerator': 900,
            'old_shares_denominator': 1000, 'gross_cash_twd_per_old_share': '1',
            'scheduled_cash_date': '2024-10-21', 'actual_cash_received_at': None,
            'source_sha256': entry['sha256'], 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False,
            'limitations': ['發放日期不是帳戶實際入帳時間，零股、稅費與成交仍待核對',
                            '事後擷取不證明歷史首版，發言時間不等於本系統觀測時間']}
