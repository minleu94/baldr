"""將 5314 既有模擬事件接到分離時鐘的事後研究介面。"""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json

from ml_module.research_retrospective_outcome import RetrospectiveSimulatedOutcome, reconstruct_proxy_outcome
from scripts.research.build_5314_split_sensitivity import scenario
from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.read_5314_official_notice import OUT as NOTICE, RECEIPT_SHA as NOTICE_SHA, read_notice
from scripts.research.read_5314_monthly_prices import OUT as PRICES, RECEIPT_SHA as PRICE_SHA, read_month

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
SOURCE_SHA = '1cc93f734a0c8a41b634f5063cf29f107b116c639a76529f09148081fd6de426'
RECEIPT_SHA = '09ac96e1db4a7bffc928bd2a37f8b79a239b08c32a4b582749495db477c81c3d'


def main():
    study = datetime.now(timezone.utc)
    raw = (BASE / '5314_split_sensitivity_v2.json').read_bytes()
    receipt_raw = (BASE / 'evidence/split-merger-source-clock-v2/split.process.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA or hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('input hash mismatch')
    doc, receipt = json.loads(raw), json.loads(receipt_raw)
    completed = datetime.fromisoformat(receipt['ended_at'])
    if (receipt['status'] != 'pass' or not receipt['process_tree_closed'] or completed > study
            or doc['schema'] != 'baldr.p0.5314-split-sensitivity.v2' or doc['formal_pit'] is not False
            or doc['promotion_eligible'] is not False):
        raise ValueError('invalid retrospective source')
    notice = read_notice(NOTICE, receipt_sha256=NOTICE_SHA, asof=study)
    reports = [read_month(PRICES, month=month, asof=study, receipt_sha256=PRICE_SHA)
               for month in ('2025-02', '2025-03')]
    if notice is None or notice['terms']['new_shares_per_old'] != 20 or any(not x['observed'] for x in reports):
        raise ValueError('source evidence unavailable')
    prices = {item['endpoint_date']: Decimal(item['raw_open'].replace(',', ''))
              for report in reports for item in report['rows']}
    cutoff = datetime.fromisoformat('2026-01-01T00:00:00+08:00')
    exit_at = datetime.fromisoformat('2025-03-31T09:00:00+08:00')
    assumed_maturity = datetime.fromisoformat('2025-03-31T13:30:00+08:00')
    results = []
    for row in doc['rows']:
        slot = row['slot']
        before = datetime.fromisoformat(row['source_inputs_available_at'])
        expected = scenario(slot, prices[slot['entry']], prices['2025-03-31'], before)
        if row != expected or before > completed:
            raise ValueError('simulation differs from pinned source')
        outcome = RetrospectiveSimulatedOutcome(slot['symbol'],
            datetime.fromisoformat(slot['entry'] + 'T09:00:00+08:00'), exit_at,
            assumed_maturity, completed, 'sha256:' + SOURCE_SHA,
            Decimal(row['buy_gross_twd']) + Decimal(row['buy_fee_assumed_twd']),
            Decimal(row['exit_net_assumed_twd']))
        def checked(item, when):
            return item.source_ref == 'sha256:' + SOURCE_SHA and when >= completed
        label = reconstruct_proxy_outcome(outcome, fold_cutoff=cutoff, research_at=study, source_verified=checked)
        if label['simulated_net_return'] != Decimal(row['assumed_net_return']):
            raise ValueError('return mismatch')
        results.append({'slot': slot, 'simulated_net_return': str(label['simulated_net_return']),
                        'assumed_maturity_at': assumed_maturity.isoformat(),
                        'source_observed_at': completed.isoformat()})
    if len(results) != 19:
        raise ValueError('unexpected slot count')
    print(json.dumps({'rows': results, 'count': len(results), 'fold_cutoff': cutoff.isoformat(),
                      'research_at': study.isoformat(), 'source_sha256': SOURCE_SHA,
                      'receipt_sha256': RECEIPT_SHA, 'candidate_only': True, 'formal_pit': False,
                      'training_authorized': False, 'promotion_eligible': False,
                      'limitations': ['assumes opening fills, zero slippage and no other actions',
                                      'maturity is assumed, not proof of historical availability',
                                      'source artifact was produced in 2026 and no historical fold was rerun',
                                      'not a live trade, complete ledger or validated training label']}, sort_keys=True))


if __name__ == '__main__':
    main()
