"""以明示換股與成本假設處理 5314 停牌期間的舊槽位。"""
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
import hashlib
import json

from scripts.research.read_pending_research_evidence import DEST, MANIFEST_SHA, read_bundle
from scripts.research.read_5314_official_notice import OUT as NOTICE, RECEIPT_SHA as NOTICE_SHA, read_notice
from scripts.research.read_5314_monthly_prices import OUT as PRICES, RECEIPT_SHA as PRICE_SHA, read_month
from scripts.research.historical_issuer_crosswalk import ROOT

RATE = Decimal('0.001425')
TAX = Decimal('0.003')
SHARES = 1000


def scenario(slot, entry_price, exit_price, available_at):
    if (slot['symbol'] != '5314' or not slot['entry'] < '2025-03-20'
            or not '2025-03-20' <= slot['scheduled_exit'] <= '2025-03-28'
            or any(not isinstance(x, Decimal) or not x.is_finite() or x <= 0 for x in (entry_price, exit_price))
            or available_at.utcoffset() is None):
        raise ValueError('invalid split scenario')
    buy = entry_price * SHARES
    buy_fee = (buy * RATE).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
    sell = exit_price * SHARES * 20
    sell_fee = (sell * RATE).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
    sell_tax = (sell * TAX).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
    net = sell - sell_fee - sell_tax
    return {'slot': slot, 'original_state': 'pending', 'scenario_state': 'filled',
            'basis': 'simulated_split_sale_sensitivity', 'entry_open_twd': str(entry_price),
            'exit_open_twd': str(exit_price), 'entry_shares_assumed': SHARES,
            'exit_shares_assumed': SHARES * 20, 'buy_gross_twd': str(buy),
            'buy_fee_assumed_twd': str(buy_fee), 'sell_gross_twd': str(sell),
            'sell_fee_assumed_twd': str(sell_fee), 'sell_tax_assumed_twd': str(sell_tax),
            'exit_net_assumed_twd': str(net), 'assumed_net_return': str(net / (buy + buy_fee) - 1),
            'source_inputs_available_at': available_at.isoformat(), 'candidate_only': True,
            'formal_pit': False, 'promotion_eligible': False}


def main():
    now = datetime.now(timezone.utc)
    bundle = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=now)
    notice = read_notice(NOTICE, receipt_sha256=NOTICE_SHA, asof=now)
    reports = [read_month(PRICES, month=m, asof=now, receipt_sha256=PRICE_SHA)
               for m in ('2025-02', '2025-03')]
    if notice is None or any(not r['observed'] for r in reports):
        raise ValueError('source unavailable')
    terms = notice['terms']
    if (terms['symbol'] != '5314' or terms['new_shares_per_old'] != 20
            or terms['pause_start'] != '2025-03-20' or terms['pause_end'] != '2025-03-28'
            or terms['resume_date'] != '2025-03-31'):
        raise ValueError('unexpected official split terms')
    prices = {}
    for report in reports:
        for item in report['rows']:
            if item['endpoint_date'] in prices:
                raise ValueError('duplicate price endpoint')
            prices[item['endpoint_date']] = Decimal(item['raw_open'].replace(',', ''))
    end = prices['2025-03-31']
    available = max(datetime.fromisoformat(bundle['generated_at_utc']), datetime.fromisoformat(notice['observed_at']),
                    *(datetime.fromisoformat(r['observed_at']) for r in reports))
    selected = [r['slot'] for r in bundle['rows'] if r['slot']['symbol'] == '5314'
                and r['slot']['entry'] in prices and r['slot']['entry'] < '2025-03-20'
                and '2025-03-20' <= r['slot']['scheduled_exit'] <= '2025-03-28']
    rows = [scenario(slot, prices[slot['entry']], end, available) for slot in selected]
    if len(rows) != 19:
        raise ValueError('unexpected known-source coverage')
    doc = {'schema': 'baldr.p0.5314-split-sensitivity.v2', 'rows': rows,
           'source_notice_sha256': notice['body_sha256'],
           'source_price_sha256': [r['source_sha256'] for r in reports], 'pending_manifest_sha256': MANIFEST_SHA,
           'assumptions': {'entry': '1000 shares at entry open, executable', 'exchange': '20 new shares per old share, full delivery',
                           'exit': 'first resumption open 2025-03-31, executable',
                           'cost': '0.1425% each side, 0.3% sell tax, truncated to cents, no minimum',
                           'other': 'zero slippage and cash entitlement; no additional corporate action'},
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['retrospective sources and assumed execution, not an actual trade or verified label',
                           'other actions, cash rights, delivery, liquidity and costs may differ',
                           'overlapping slots are not independent trades or portfolio performance',
                           'original pending evidence remains unchanged',
                           'input availability is not artifact creation time; use build completion receipt']}
    payload = (json.dumps(doc, sort_keys=True, ensure_ascii=True, separators=(',', ':')) + '\n').encode()
    target = ROOT / 'output/tasks/p0-ml-research-20261215/5314_split_sensitivity_v2.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'slots': len(rows), 'entry_days': len({r['slot']['entry'] for r in rows}),
                      'sha256': hashlib.sha256(payload).hexdigest(), 'source_inputs_available_at': available.isoformat(),
                      'formal_pit': False}))


if __name__ == '__main__':
    main()
