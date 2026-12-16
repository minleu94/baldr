"""將 5820 現金合併敏感度接到獨立歷史與事後時鐘。"""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json

from ml_module.research_retrospective_outcome import RetrospectiveSimulatedOutcome, reconstruct_proxy_outcome
from scripts.research.build_5820_merger_sensitivity import PAYMENT_ASSUMED, scenario
from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.read_pending_research_evidence import DEST, MANIFEST_SHA, read_bundle
from scripts.research.read_5820_merger_notice import OUT as NOTICE, RECEIPT_SHA as NOTICE_SHA, read_notice
from scripts.research.read_5820_monthly_prices import OUT as PRICES, RECEIPT_SHA as PRICE_SHA, read_month

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
SOURCE_SHA = '05cd78e224dee40efc7bff0d2f96d1f209dd55d737ee1ff7b0c712374af661b3'
RECEIPT_SHA = '5942e07f3b520f5b29c728e7f330c9e8abf943ad7e06940532cd9e2e17566233'


def main():
    study = datetime.now(timezone.utc)
    raw = (BASE / '5820_merger_sensitivity_v2.json').read_bytes()
    receipt_raw = (BASE / 'evidence/split-merger-source-clock-v2/merger.process.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA or hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('input hash mismatch')
    doc, receipt = json.loads(raw), json.loads(receipt_raw)
    completed = datetime.fromisoformat(receipt['ended_at'])
    if (receipt['status'] != 'pass' or not receipt['process_tree_closed'] or completed > study
            or doc['schema'] != 'baldr.p0.5820-merger-sensitivity.v2' or doc['formal_pit'] is not False
            or doc['promotion_eligible'] is not False):
        raise ValueError('invalid source scope')
    bundle = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=study)
    notice = read_notice(NOTICE, receipt_sha256=NOTICE_SHA, asof=study)
    reports = [read_month(PRICES, month=m, asof=study, receipt_sha256=PRICE_SHA)
               for m in ('2022-09', '2022-10')]
    if notice is None or notice['terms']['gross_cash_per_share_twd'] != '11.71' or any(not r['observed'] for r in reports):
        raise ValueError('missing official evidence')
    prices = {}
    for report in reports:
        for item in report['rows']:
            if item['endpoint_date'] in prices:
                raise ValueError('duplicate price date')
            prices[item['endpoint_date']] = (Decimal(item['raw_open'].replace(',', '')),
                                             datetime.fromisoformat(report['observed_at']))
    cutoff = datetime.fromisoformat('2023-01-01T00:00:00+08:00')
    exit_at = datetime.fromisoformat('2022-11-11T09:00:00+08:00')
    results = []
    for row in doc['rows']:
        slot = row['slot']
        price, price_observed = prices[slot['entry']]
        expected = scenario(slot=slot, open_price=price,
            notice_observed=datetime.fromisoformat(notice['observed_at']), price_observed=price_observed,
            bundle_generated=datetime.fromisoformat(bundle['generated_at_utc']))
        if expected != row or datetime.fromisoformat(row['source_inputs_available_at']) > completed:
            raise ValueError('simulation differs from pinned source')
        outcome = RetrospectiveSimulatedOutcome(slot['symbol'],
            datetime.fromisoformat(slot['entry'] + 'T09:00:00+08:00'), exit_at,
            PAYMENT_ASSUMED, completed, 'sha256:' + SOURCE_SHA,
            Decimal(row['entry_gross_twd']) + Decimal(row['buy_fee_assumed_twd']),
            Decimal(row['corporate_net_assumed_twd']))
        label = reconstruct_proxy_outcome(outcome, fold_cutoff=cutoff, research_at=study,
            source_verified=lambda item, when: item.source_ref == 'sha256:' + SOURCE_SHA and when >= completed)
        if label['simulated_net_return'] != Decimal(row['assumed_net_return']):
            raise ValueError('return mismatch')
        results.append({'slot': slot, 'simulated_net_return': str(label['simulated_net_return']),
                        'assumed_maturity_at': PAYMENT_ASSUMED.isoformat(), 'source_observed_at': completed.isoformat()})
    if len(results) != 79:
        raise ValueError('unexpected slot count')
    print(json.dumps({'rows': results, 'count': len(results), 'fold_cutoff': cutoff.isoformat(),
                      'research_at': study.isoformat(), 'source_sha256': SOURCE_SHA, 'receipt_sha256': RECEIPT_SHA,
                      'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                      'promotion_eligible': False, 'limitations': ['entry fills and payment timing assumed',
                      'no income tax, remittance fee or other actions included', 'not proof of historical availability',
                      'not a live trade, complete ledger or validated training label']}, sort_keys=True))


if __name__ == '__main__':
    main()
