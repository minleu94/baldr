"""Check factor presence in the already captured official action sources."""
import json

from scripts.research.run_horizon_label_colab import ROOT, action_leads


def main():
    import win32crypt
    key = ROOT / 'output/colab_incremental/identity.dpapi'
    secret = win32crypt.CryptUnprotectData(key.read_bytes(), None, None, None, 1)[1]
    doc = json.loads(action_leads(secret, include_tpex=True))
    print(json.dumps({'event_stock_days': len(doc['pairs']),
                      'reference_factors_present': sum(row[2] is not None for row in doc['pairs']),
                      'missing_or_ambiguous': sum(row[2] is None for row in doc['pairs']),
                      'source_hashes': [item['source_sha256'] for item in doc['sources']],
                      'observed_at': doc['observed_at'], 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['presence is not correctness, trade settlement, or historical custody',
                                      'stock-day event pairs are not independent returns']}))


if __name__ == '__main__':
    main()
