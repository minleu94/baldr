"""彙整歷史行情與官方終止事件線索，不推斷發行人身分。"""
from collections import Counter, defaultdict
from datetime import date, datetime
import hashlib
import json

from scripts.research.compare_price_universe_listings import ENVELOPE, INVENTORY, ROOT
from scripts.research.read_prospective_company_listings import read_listings

INVENTORY_SHA = '5a6510c1ed9bda8c5aa7af38f012ffdd0ee0e984568203c5adb04ae99ac7cb71'
EVENTS = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/termination-listing-candidates-v1/audit.log'
EVENTS_SHA = '8f8ffc4096b5ffcd6abc4a21fdc6928c045e48d9a56e35b663d2840b0b519afe'


def classify(symbol, price, events):
    """保留所有同代碼事件，逐項列出行情及名稱關係。"""
    first = datetime.strptime(price['first_price_row'], '%Y%m%d').date()
    last = datetime.strptime(price['last_price_row'], '%Y%m%d').date()
    if first > last or not symbol:
        raise ValueError('invalid price range')
    candidates = []
    for event in events:
        termination = date.fromisoformat(event['termination_date'])
        listing = date.fromisoformat(event['listing_date_candidate']) if event['listing_date_candidate'] else None
        relation = 'last_price_before_termination' if last < termination else 'price_on_or_after_termination'
        names_match = None if not event['listing_name'] else event['listing_name'] == event['termination_name']
        candidates.append({**event, 'price_relation': relation, 'listing_name_equals_termination_name': names_match,
                           'first_price_within_listing_period': listing <= first < termination if listing else None})
    return {'symbol': symbol, 'first_price_row': price['first_price_row'],
            'last_price_row': price['last_price_row'], 'events': candidates,
            'status': 'missing_event' if not candidates else 'multiple_events' if len(candidates) > 1 else 'identity_unverified'}


def _read_pinned(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('evidence hash mismatch')
    return json.loads(raw)


def main():
    inventory = _read_pinned(INVENTORY, INVENTORY_SHA)
    source = _read_pinned(EVENTS, EVENTS_SHA)
    listings = read_listings(ENVELOPE, decision_at=datetime.fromisoformat('2026-12-11T21:20:00+08:00'))
    prices = {row['symbol']: row for row in inventory['symbols']}
    if len(prices) != inventory['count']:
        raise ValueError('duplicate price identity')
    events = defaultdict(list)
    for row in source['rows']:
        events[row['code']].append(row)
    rows = [classify(symbol, prices[symbol], events[symbol])
            for symbol in sorted(set(prices) - set(listings['companies']))]
    counts = Counter(row['status'] for row in rows)
    listing = Counter('no_event' if not row['events'] else
                      'listing_unknown' if not row['events'][0]['listing_date_candidate'] else
                      'name_equal' if row['events'][0]['listing_name_equals_termination_name'] else 'name_differs'
                      for row in rows if len(row['events']) <= 1)
    price_relation = Counter(event['price_relation'] for row in rows for event in row['events'])
    print(json.dumps({'rows': rows, 'counts': dict(counts), 'listing_comparison': dict(listing),
                      'price_relation': dict(price_relation), 'inventory_sha256': INVENTORY_SHA,
                      'events_sha256': EVENTS_SHA, 'denominator_sha256': listings['denominator_sha256'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['retrospective event and listing sources, not historical availability proof',
                                      'matching names and code do not establish issuer continuity or security type',
                                      'current price inventory extends beyond the 2026-12-11 company snapshot']},
                     ensure_ascii=True))


if __name__ == '__main__':
    main()
