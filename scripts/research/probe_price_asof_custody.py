"""使用既有官方原件驗證逐決策日候選介面，不推定無公司行動。"""
from datetime import date, datetime
import json

from ml_module.research_price_asof_assembly import PriceDayEvidence, assemble_price_asof
from scripts.research.colab_shards import sessions
from scripts.research.read_official_price_custody import read_bars


def main():
    first, last = date(2026, 11, 16), date(2026, 12, 14)
    days = [date.fromisoformat(s) for s in sessions(first, last)]
    cutoff = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    prices, daily = {}, []
    for day in days:
        result = read_bars(day=day, venue='twse', symbols=['2330'], known_at=cutoff)
        evidence = result.get('evidence')
        bar = result['rows'].get('2330')
        if bar is not None:
            prices[day] = PriceDayEvidence('2330', day, datetime.fromisoformat(evidence['captured_at']),
                                           evidence['raw_sha256'], bar)
        daily.append({'day': day.isoformat(), 'price_candidate': bar is not None,
                      'pending': result['pending'].get('2330'), 'evidence': evidence})
    assembled = assemble_price_asof(symbol='2330', sessions=days, decision_at=cutoff, prices=prices,
                                    actions={}, price_verified=lambda item, at: True, action_verified=None)
    print(json.dumps({'symbol': '2330', 'decision_at': cutoff.isoformat(), 'days': len(days),
                      'price_candidates': len(prices), 'daily': daily,
                      'unverified_days': len(assembled['unverified_days']),
                      'candidate_feature_count': len(assembled['feature_row'].values),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['price receipt verifies captured bytes, not independent timestamp or complete identity',
                                      'no action-clear evidence supplied; no missing action inferred clear',
                                      'calendar, units, issuer continuity and training eligibility remain unverified']},
                     sort_keys=True))


if __name__ == '__main__':
    main()
