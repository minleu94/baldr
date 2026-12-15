"""Capture two official monthly quote responses for the frozen 5314 windows."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

import requests

from scripts.research.capture_arena_missing_stock_open_endpoints import _request_for, _payload_table, _match_endpoints

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_5314_monthly_prices_v1'
ITEMS = [dict(market='TPEx', symbol='5314', month='2025-02', endpoint_dates=[
    '2025-02-19', '2025-02-20', '2025-02-21', '2025-02-24', '2025-02-25', '2025-02-26', '2025-02-27']),
         dict(market='TPEx', symbol='5314', month='2025-03', endpoint_dates=['2025-03-19', '2025-03-31'])]


def main():
    if OUT.exists():
        raise FileExistsError('capture destination already exists')
    OUT.mkdir(parents=True, exist_ok=False)
    receipts = []
    for item in ITEMS:
        url, method, params, body, headers = _request_for(item)
        start = datetime.now(timezone.utc)
        response = requests.request(method, url, data=body, headers=headers, timeout=40)
        finished = datetime.now(timezone.utc)
        if urlparse(response.url).hostname != 'www.tpex.org.tw':
            raise ValueError('unexpected source redirect')
        raw = response.content
        filename = item['month'] + '.json'
        with (OUT / filename).open('xb') as stream:
            stream.write(raw)
        entry = {'symbol': item['symbol'], 'month': item['month'], 'request': params,
                 'url': url, 'http_status': response.status_code, 'filename': filename,
                 'started_at_utc': start.isoformat(), 'finished_at_utc': finished.isoformat(),
                 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
        if response.status_code == 200:
            try:
                doc = json.loads(raw.decode('utf-8-sig'))
                fields, _, status = _payload_table('TPEx', doc)
                entry.update(payload_status=status, fields=fields, matches=_match_endpoints(item, doc),
                             identity_status='request_identity_only')
            except (ValueError, TypeError, KeyError):
                entry['parse_status'] = 'invalid_json_or_schema'
        receipts.append(entry)
    receipt = {'reports': receipts, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['request identity alone does not establish issuer identity or historical version',
                               'source quote does not prove executable fills or account delivery',
                               'source captured retrospectively; no backdating']}
    with (OUT / 'receipt.json').open('x', encoding='utf8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps(receipt, ensure_ascii=True))


if __name__ == '__main__':
    main()
