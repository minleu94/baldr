"""以明示無事件假設投影既有價格情境，原 pending 不變。"""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json

from ml_module.research_retrospective_outcome import RetrospectiveSimulatedOutcome, reconstruct_proxy_outcome
from scripts.research.build_p0_unresolved_reconciliation import slot_key
from scripts.research.build_pending_price_sensitivity import scenario
from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
PINS = {'price': ('pending_price_sensitivity_v1.json', '1315a81a1738be440c4a5556c1a4fab929d40bbbcfdf37c08ba8bb1f8c06bb12'),
        'actions': ('pending_price_action_overlay_v1.json', '3bdaf891e86e90adbec9ada0483da70c4a011a1680480684e93110f16b37a065')}
RECEIPTS = {'price': 'c327b6b10cb6f290e0788560f5fc5763d98b7253c7f35f5c334e584c7b04a0ce',
            'actions': 'c74c54c210297badd0dce716cd38e18c863b3dbb288d59ceb2d6c2d3fcd3c30d'}


def main():
    study = datetime.now(timezone.utc)
    documents, completed = {}, []
    for key, (filename, expected) in PINS.items():
        raw = (BASE / filename).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('source hash mismatch')
        documents[key] = json.loads(raw)
        folder = 'pending-price-sensitivity-v1' if key == 'price' else 'pending-price-action-overlay-v1'
        receipt_raw = (BASE / 'evidence' / folder / 'build.process.json').read_bytes()
        if hashlib.sha256(receipt_raw).hexdigest() != RECEIPTS[key]:
            raise ValueError('build receipt hash mismatch')
        receipt = json.loads(receipt_raw)
        stamp = datetime.fromisoformat(receipt['ended_at'])
        if receipt['status'] != 'pass' or not receipt['process_tree_closed'] or stamp.utcoffset() is None or stamp > study:
            raise ValueError('invalid build receipt')
        completed.append(stamp)
    source_observed = max(completed)
    for doc in documents.values():
        if doc['formal_pit'] is not False or doc['promotion_eligible'] is not False:
            raise ValueError('invalid candidate scope')
    prices = {slot_key(row['slot']): row for row in documents['price']['rows']}
    actions = {slot_key(row['slot']): row for row in documents['actions']['rows']}
    if len(prices) != 3010 or set(prices) != set(actions):
        raise ValueError('unreconciled slot universe')
    rows, counts = [], Counter()
    for key, source in prices.items():
        action = actions[key]
        slot, values = source['slot'], source['scenario']
        if source['strict_state'] != 'pending' or action['strict_state'] != 'pending':
            raise ValueError('strict state changed')
        if action['action_status'] != 'unknown_not_proven_clear':
            counts['recorded_action_excluded'] += 1
            continue
        start = datetime.fromisoformat(slot['entry'] + 'T09:00:00+08:00')
        end = datetime.fromisoformat(slot['scheduled_exit'] + 'T09:00:00+08:00')
        maturity = datetime.fromisoformat(slot['scheduled_exit'] + 'T13:30:00+08:00')
        cutoff = datetime.fromisoformat(f"{int(slot['fold']) + 1}-01-01T00:00:00+08:00")
        if maturity >= cutoff:
            counts['assumed_maturity_after_fold'] += 1
            continue
        check = scenario(Decimal(values['entry_price_twd']), Decimal(values['exit_price_twd']))
        if check != values:
            raise ValueError('price scenario mismatch')
        item = RetrospectiveSimulatedOutcome(slot['symbol'], start, end, maturity, source_observed,
            'sha256:' + PINS['price'][1], Decimal(values['buy_gross_twd']) + Decimal(values['buy_fee_twd']),
            Decimal(values['sell_gross_twd']) - Decimal(values['sell_fee_twd']) - Decimal(values['sell_tax_twd']))
        label = reconstruct_proxy_outcome(item, fold_cutoff=cutoff, research_at=study,
            source_verified=lambda entry, when: entry.source_ref == 'sha256:' + PINS['price'][1] and when >= source_observed)
        if label['simulated_net_return'] != Decimal(values['assumed_net_return']):
            raise ValueError('proxy return mismatch')
        rows.append({'slot': slot, 'simulated_net_return': str(label['simulated_net_return']),
                     'assumed_maturity_at': maturity.isoformat(), 'source_observed_at': source_observed.isoformat(),
                     'strict_state': 'pending', 'action_status': action['action_status']})
        counts['candidate_no_recorded_action'] += 1
    if sum(counts.values()) != len(prices):
        raise ValueError('slot reconciliation mismatch')
    print(json.dumps({'rows': rows, 'counts': dict(counts), 'research_at': study.isoformat(),
                      'source_sha256': {key: item[1] for key, item in PINS.items()},
                      'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                      'promotion_eligible': False, 'limitations': [
                          'no recorded action is not proof of no action',
                          'assumes full opening fills, no slippage and no other rights',
                          'hypothetical maturity is not historical source availability or cash settlement',
                          'overlapping selected slots are biased; not a portfolio result or validated labels']},
                     sort_keys=True))


if __name__ == '__main__':
    main()
