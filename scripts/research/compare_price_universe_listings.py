"""比較當日官方掛牌名錄和歷史行情代碼，不推論消失原因。"""
from datetime import datetime
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path

from scripts.research.read_prospective_company_listings import read_listings
from scripts.research.audit_termination_price_identity import FOLDER, MANIFEST_SHA

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/price-universe-inventory-v1/inventory.log'
ENVELOPE = ROOT / 'output/formal_daily_publications/pit_denominator/2026-12-11-run-601681112e024b45/denominator.json'


def main():
    inventory = json.loads(INVENTORY.read_text(encoding='utf8'))
    listings = read_listings(ENVELOPE, decision_at=datetime.fromisoformat('2026-12-11T21:20:00+08:00'))
    prices = {row['symbol']: row for row in inventory['symbols']}
    companies = listings['companies']
    common = set(prices) & set(companies)
    only_prices, only_companies = set(prices) - set(companies), set(companies) - set(prices)
    manifest_raw = (FOLDER / 'manifest.json').read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != MANIFEST_SHA:
        raise ValueError('termination manifest changed')
    manifest = json.loads(manifest_raw)
    filename = 'issuer_termination_events_2014_2026.csv.gz'
    raw = (FOLDER / filename).read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest['artifacts'][filename]['sha256']:
        raise ValueError('termination artifact changed')
    events = list(csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf8'))))
    if len(events) != manifest['artifacts'][filename]['row_count']:
        raise ValueError('termination row count mismatch')
    by_code = defaultdict(list)
    for event in events:
        by_code[event['code']].append(event)
    classifications = Counter('one_event' if len(by_code[symbol]) == 1 else
                              'multiple_events' if by_code[symbol] else 'no_event'
                              for symbol in only_prices)
    print(json.dumps({'decision_at': listings['decision_at'], 'source_sha256': listings['denominator_sha256'],
                      'price_symbols': len(prices), 'listed_candidates': len(companies),
                      'overlap': len(common), 'only_price': len(only_prices),
                      'only_company': len(only_companies),
                      'termination_event_candidates': dict(classifications),
                      'price_only_last_before_2026': sum(prices[s]['last_price_row'] < '20260101' for s in only_prices),
                      'price_only_last_20261214': sum(prices[s]['last_price_row'] == '20261214' for s in only_prices),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['12/11 company list is a single as-of snapshot',
                                      'current price inventory extends to 12/14',
                                      'event code match does not prove issuer identity or complete coverage',
                                      'nonmembership does not prove delisting or security type']}))


if __name__ == '__main__':
    main()
