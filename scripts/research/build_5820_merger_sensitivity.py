"""以公開條款及明示假設，為舊 pending 槽建立獨立合併情境。"""
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
import hashlib
import json

from ml_module.research_outcome_labels import OutcomeEvidence, build_outcome_label
from scripts.research.build_pending_research_evidence import DEST
from scripts.research.read_pending_research_evidence import MANIFEST_SHA, read_bundle
from scripts.research.read_5820_merger_notice import OUT as NOTICE_OUT, RECEIPT_SHA as NOTICE_RECEIPT, read_notice
from scripts.research.read_5820_monthly_prices import OUT as PRICE_OUT, RECEIPT_SHA as PRICE_RECEIPT, read_month
from scripts.research.historical_issuer_crosswalk import ROOT

PAYMENT_ASSUMED = datetime.fromisoformat('2022-11-22T09:00:00+08:00')
SHARES = 1000
BUY_FEE_RATE = Decimal('0.001425')


def scenario(*, slot, open_price, notice_observed, price_observed, bundle_generated):
    """模擬單一獨立槽位；絕不推定交易、付款或完整持倉。"""
    if (slot['symbol'] != '5820' or slot['model'] != 'Rule_LowVol_Dividend'
            or not slot['entry'] < '2022-11-01' <= slot['scheduled_exit']
            or not isinstance(open_price, Decimal) or not open_price.is_finite() or open_price <= 0):
        raise ValueError('slot outside merger scenario')
    clocks = (notice_observed, price_observed, bundle_generated)
    if any(value.utcoffset() is None for value in clocks):
        raise ValueError('source clock required')
    entry_at = datetime.fromisoformat(slot['entry'] + 'T09:00:00+08:00')
    event_at = datetime.fromisoformat('2022-11-11T09:00:00+08:00')
    principal = open_price * SHARES
    fee = (principal * BUY_FEE_RATE).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
    gross = Decimal('11.71') * SHARES
    available_at = max(*clocks, PAYMENT_ASSUMED)
    evidence = OutcomeEvidence(symbol='5820', entry_at=entry_at, event_at=event_at,
        available_at=available_at, state='corporate_action', entry_net_cost=principal + fee,
        exit_net_proceeds=gross, entry_gross_principal=principal,
        source_ref='retrospective_5820_official_merger_and_quote')
    result = build_outcome_label(evidence, known_at=available_at)
    return {'slot': slot, 'scenario_state': result['state'], 'original_state': 'pending',
            'entry_open_twd': str(open_price), 'shares_assumed': SHARES,
            'entry_gross_twd': str(principal), 'buy_fee_assumed_twd': str(fee),
            'corporate_gross_twd': str(gross), 'corporate_net_assumed_twd': str(gross),
            'assumed_net_return': str(result['net_return']), 'cash_payable_assumed': PAYMENT_ASSUMED.isoformat(),
            'source_inputs_available_at': available_at.isoformat(), 'basis': 'simulated_cash_merger_sensitivity',
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}


def main():
    now = datetime.now(timezone.utc)
    bundle = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=now)
    notice = read_notice(NOTICE_OUT, receipt_sha256=NOTICE_RECEIPT, asof=now)
    if notice is None or notice['terms']['gross_cash_per_share_twd'] != '11.71':
        raise ValueError('official notice missing or changed')
    reports = [read_month(PRICE_OUT, month=m, receipt_sha256=PRICE_RECEIPT, asof=now)
               for m in ('2022-09', '2022-10')]
    prices = {}
    for report in reports:
        for item in report['rows']:
            day = item['endpoint_date']
            if day in prices or item['status'] != 'source_open_positive':
                raise ValueError('duplicate or invalid quote')
            prices[day] = (Decimal(item['raw_open'].replace(',', '')), datetime.fromisoformat(report['observed_at']))
    selected = [r for r in bundle['rows'] if r['slot']['symbol'] == '5820']
    results = []
    for item in selected:
        slot = item['slot']
        if item['outcome_status'] != 'pending' or slot['entry'] not in prices:
            raise ValueError('missing pending entry evidence')
        price, observed = prices[slot['entry']]
        results.append(scenario(slot=slot, open_price=price,
                       notice_observed=datetime.fromisoformat(notice['observed_at']), price_observed=observed,
                       bundle_generated=datetime.fromisoformat(bundle['generated_at_utc'])))
    if len(results) != 79 or len({r['slot']['entry'] for r in results}) != 13:
        raise ValueError('unexpected frozen slot scope')
    doc = {'schema': 'baldr.p0.5820-merger-sensitivity.v2', 'rows': results,
           'count': len(results), 'distinct_entry_dates': 13, 'official_notice_sha256': notice['source_sha256'],
           'official_quote_sha256': [r['source_sha256'] for r in reports], 'pending_manifest_sha256': MANIFEST_SHA,
           'assumptions': {'entry': '1000 shares at reported open; fill and liquidity assumed',
               'buy_fee': '0.1425%, rounded down to TWD 0.01, no minimum',
               'cash_merger': '11.71 TWD per share; receipt at 2022-11-22 09:00 Taipei assumed',
               'other_costs': 'zero remittance fee and tax assumed; income tax excluded',
               'position': 'each slot independently held through merger; no portfolio capital or other actions'},
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['retrospective sources and simulated assumptions; not actual settlement or proof of fill',
                           'other corporate actions and costs are not fully verified',
                           'overlapping slots are not independent trades or portfolio performance',
                           'original pending evidence remains unchanged; not training-eligible',
                           'input availability is not artifact creation time; use build completion receipt']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = ROOT / 'output/tasks/p0-ml-research-20261215/5820_merger_sensitivity_v2.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'count': len(results), 'distinct_entries': 13, 'sha256': hashlib.sha256(payload).hexdigest(),
                      'source_clock_min': min(r['source_inputs_available_at'] for r in results),
                      'scenario_only': True, 'formal_pit': False}))


if __name__ == '__main__':
    main()
