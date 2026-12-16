"""擷取索引指定的 5483 事後股利公告明細。"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from scripts.research.capture_mops_5483_dividend_index import OUT, BASE

INDEX_SHA = '27ecac24cad4030765975b527885600d0272adf194174f56b13cebb6a0826498'


def main():
    raw_index = (OUT / 'index.html').read_bytes()
    if hashlib.sha256(raw_index).hexdigest() != INDEX_SHA:
        raise ValueError('index hash mismatch')
    index = raw_index.decode('utf-8-sig')
    rows = re.findall(r'<tr[^>]*>(?:(?!<tr).)*?</tr>', index, flags=re.S | re.I)
    matches = [row for row in rows if '除息基準日' in row and "spoke_date.value='20211209'" in row
               and "spoke_time.value='150341'" in row and "seq_no.value='1'" in row
               and "co_id.value='5483'" in row and "TYPEK.value='otc'" in row]
    if len(matches) != 1:
        raise ValueError('announcement key missing or ambiguous')
    body = urlencode({'firstin': 'true', 'TYPEK': 'otc', 'co_id': '5483', 'spoke_date': '20211209',
                      'spoke_time': '150341', 'seq_no': '1', 'step': '2'}).encode()
    request = Request(BASE, data=body, headers={'User-Agent': 'Mozilla/5.0',
        'Referer': BASE, 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'})
    with urlopen(request, timeout=30) as response:
        raw = response.read(2_000_001)
        observed = datetime.now(timezone.utc).isoformat()
        if response.status != 200 or not raw or len(raw) > 2_000_000:
            raise ValueError('invalid detail response')
        plain = re.sub(r'\s+', '', re.sub(r'<[^>]+>', '', raw.decode('utf-8-sig')))
        if not all(value in plain for value in ('5483', '111/01/13', '111/02/18', '現金股利發放日期')):
            raise ValueError('expected announcement facts missing')
        with (OUT / 'detail.html').open('xb') as stream:
            stream.write(raw)
        receipt = {'url': BASE, 'http_status': response.status, 'index_sha256': INDEX_SHA,
                   'announcement_key': ['5483', '20211209', '150341', '1', 'otc'],
                   'observed_at_utc': observed, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                   'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                   'limitation': '事後擷取的公告；預計發放不證明實際入帳或持有資格'}
        with (OUT / 'detail_receipt.json').open('x', encoding='utf8') as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2)
        print(json.dumps(receipt, sort_keys=True))


if __name__ == '__main__':
    main()
