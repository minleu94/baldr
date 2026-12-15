"""按實際擷取時鐘讀取 5371→3718 公開換股公告候選。"""
from datetime import datetime
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/tpex-5371-3718-notice-v1'
RECEIPT_SHA = '3c5e376578a7f8aacaafcd5346ca7b01f596203f64570d7fbb8ea69bf90415b5'


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def read_notice(folder: Path, *, known_at: datetime) -> dict | None:
    if known_at.utcoffset() is None:
        raise ValueError('known_at must be timezone aware')
    receipt_raw = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(receipt_raw)
    observed = datetime.fromisoformat(receipt['observed_at_utc'])
    if observed.utcoffset() is None:
        raise ValueError('invalid observation clock')
    if known_at < observed:
        return None
    raw = (folder / 'source.html').read_bytes()
    if len(raw) != receipt['bytes'] or hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('source hash mismatch')
    parser = Text()
    parser.feed(raw.decode('utf8'))
    content = re.sub(r'\s+', '', ''.join(parser.parts))
    required = ('發文日期：中華民國115年08月28日', '證券代號：3718', '證券代號：5371',
                '以1股換1股之換股比率', '股份轉換基準日(115年9月3日)')
    if any(token not in content for token in required):
        raise ValueError('notice terms mismatch')
    return {'old_symbol': '5371', 'new_symbol': '3718', 'announcement_date': '2026-08-28',
            'effective_date': '2026-09-03', 'ratio': [1, 1], 'observed_at': observed.isoformat(),
            'source_sha256': receipt['sha256'], 'source_url': receipt['url'],
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['公告日期無日內時鐘，且本版在事後擷取；不證明歷史首版或當時可得',
                            '未核實停牌、交付、可交易報價與成交，不能直接作正式回測']}


if __name__ == '__main__':
    early = read_notice(OUT, known_at=datetime.fromisoformat('2026-09-03T09:00:00+08:00'))
    later = read_notice(OUT, known_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    print(json.dumps({'historical_read': early, 'later_read': later}, ensure_ascii=False))
