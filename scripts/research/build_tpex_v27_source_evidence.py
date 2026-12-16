"""補強事後特徵的末端單位與當期名錄證據，不回填歷史身分。"""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from scripts.research.read_tpex_v27_proxy_features import DATA_SHA, ROOT, read
from scripts.research.read_prospective_company_listings import read_listings
from scripts.research.read_credit_gap_series import december_credit_candidates
from scripts.research.v27_observed import credit_endpoints

DENOMINATOR = ROOT / 'output/tasks/p0-ml-research-20261215/prospective_denominator_20261216_v3/denominator.json'
REPORT_DAY = '20261214'


def classify(candidate, company, current_balance_shares, margin):
    """名稱／交易時點不在來源證據中時，不宣稱歷史身分或完整單位合格。"""
    listing = ('current_tpex_company' if company and company['market'] == 'tpex' else
               'current_other_market' if company else 'current_company_unknown')
    if margin is None or margin['status'] != 'equal_raw_proxy' or type(margin['raw_value']) is not int:
        unit = 'legacy_endpoint_unavailable'
    elif type(current_balance_shares) is not int:
        unit = 'official_share_endpoint_missing'
    elif margin['raw_value'] * 1000 == current_balance_shares:
        unit = 'end_value_matches_x1000'
    else:
        unit = 'end_value_mismatch'
    return {'symbol': candidate['symbol'], 'current_listing_evidence': listing,
            'credit_end_unit_comparison': unit,
            'credit_start_unit': 'unverified', 'historical_identity': 'unverified',
            'qualification': 'D', 'formal_pit': False, 'promotion_eligible': False}


def main():
    source = read(asof=datetime.now(timezone.utc))
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    listings = read_listings(DENOMINATOR, decision_at=source['artifact_available_at'])
    balances, pins = credit_endpoints(ROOT / 'output/pit_snapshots/credit_sbl',
                                     ('2026-11-16', '2026-12-14'), cutoff)
    if set(balances) != {'2026-12-14'}:
        raise ValueError('unexpected source endpoint scope; re-evaluate start and end')
    endpoint = balances['2026-12-14']
    legacy = {r['symbol']: r for r in december_credit_candidates('tpex', cutoff)
              if r['report_date'] == REPORT_DAY}
    rows = [classify(r, listings['companies'].get(r['symbol']), endpoint.get(r['symbol']),
                     legacy[r['symbol']]['values']['margin'] if r['symbol'] in legacy else None)
            for r in source['rows']]
    counts = {'current_listing': dict(Counter(r['current_listing_evidence'] for r in rows)),
              'credit_end_unit': dict(Counter(r['credit_end_unit_comparison'] for r in rows))}
    doc = {'schema': 'baldr.p0.tpex-v27-source-evidence.v1', 'rows': rows, 'counts': counts,
           'feature_sha256': DATA_SHA, 'company_denominator_sha256': listings['denominator_sha256'],
           'company_observed_at': listings['observed_at'], 'end_shares_source': pins['2026-12-14'],
           'source_cutoff': cutoff.isoformat(), 'formal_pit': False, 'candidate_only': True,
           'promotion_eligible': False,
           'limitations': ['current company roster does not establish historical ordinary-share identity',
                           'end value match is a cross-format comparison, not proof of all units or versions',
                           'start endpoint and historical identity remain unverified',
                           'no feature or training qualification is granted']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':'), default=str) + '\n').encode()
    target = ROOT / 'output/tasks/p0-ml-research-20261215/tpex_v27_source_evidence_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'rows': len(rows), 'counts': counts, 'sha256': hashlib.sha256(payload).hexdigest(),
                      'end_source': pins['2026-12-14'], 'formal_pit': False}))


if __name__ == '__main__':
    main()
