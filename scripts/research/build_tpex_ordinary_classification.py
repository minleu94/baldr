"""以 ISO ESVUFR 範例解讀封存 ISIN，保留觀測及解讀時鐘。"""
from collections import Counter
from datetime import datetime
import hashlib
import json

from bs4 import BeautifulSoup
from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.capture_iso_cfi_explanation import URL

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
ISIN_SHA = '97954aee02f7b74b84186794da60b836c06e04dbf3ed87e9f93bbdf5e940cecb'
JOIN_SHA = '807910eb3443c612ff0e176cc2c59abd5f2a450b8b6349bac0eea68e4ca5c294'
ISO_SHA = '5c661c6e383a5c83b7b95c575c1b03e1f8787cd566df1947cdc0bb7de4d3ab37'
RECEIPT_SHA = '7b1084689d9361d93ad576ed028a18f292a3633b99df8b7be55956e70a40e7d2'


def pinned(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('source hash mismatch')
    return raw


def classify(cfi, category):
    if cfi == 'ESVUFR' and category == '股票':
        return 'ordinary_share_observed'
    if category == 'ETF' and cfi.startswith('CE'):
        return 'etf_observed'
    return 'unknown_or_conflict'


def main():
    evidence = json.loads(pinned(BASE / 'tpex_v27_isin_candidates_v1.json', ISIN_SHA))
    features = json.loads(pinned(BASE / 'tpex_v27_isin_feature_join_v1.json', JOIN_SHA))
    folder = BASE / 'iso_cfi_explanation_v1'
    receipt = json.loads(pinned(folder / 'receipt.json', RECEIPT_SHA))
    if (receipt.get('requested_url') != URL or receipt.get('final_url') != URL
            or receipt.get('capture_status') != 'captured_http_200' or receipt.get('sha256') != ISO_SHA):
        raise ValueError('ISO receipt mismatch')
    iso = pinned(folder / 'raw/iso_cfi.bin', ISO_SHA)
    text = ' '.join(BeautifulSoup(iso, 'html.parser').stripped_strings)
    if 'ESVUFR' not in text or 'Common/ordinary shares' not in text:
        raise ValueError('ISO classification example missing')
    mapping_observed = datetime.fromisoformat(receipt['captured_at_finished_utc'])
    if mapping_observed.utcoffset() is None:
        raise ValueError('ISO observation clock missing')
    by_symbol = {item['symbol']: item for item in features['rows']}
    if len(by_symbol) != len(features['rows']) or len(evidence['rows']) != 816:
        raise ValueError('unexpected feature scope')
    rows = []
    for item in evidence['rows']:
        matched = by_symbol.get(item['symbol'])
        if matched is None or matched['isin'] != item['isin']:
            raise ValueError('ISIN identity mismatch')
        rows.append({'symbol': item['symbol'], 'isin': item['isin'], 'cfi_code': item['cfi_code'],
                     'classification_on_isin_capture': classify(item['cfi_code'], item['security_category']),
                     'all_eight_present': matched['all_eight_present'], 'historical_continuity': 'unverified',
                     'qualification': 'D', 'formal_pit': False})
    counts = Counter(r['classification_on_isin_capture'] for r in rows)
    complete = Counter(r['classification_on_isin_capture'] for r in rows if r['all_eight_present'])
    doc = {'schema': 'baldr.p0.tpex-ordinary-classification.v1', 'rows': rows, 'counts': dict(counts),
           'complete_eight_by_classification': dict(complete), 'isin_sha256': ISIN_SHA, 'join_sha256': JOIN_SHA,
           'iso_sha256': ISO_SHA, 'iso_receipt_sha256': RECEIPT_SHA, 'iso_url': URL,
           'isin_observed_at': evidence['isin_observed_at'], 'mapping_observed_at': mapping_observed.isoformat(),
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['classification is for ISIN observation date, not whole feature window',
                           'official ISO explanation was observed retrospectively',
                           'code continuity, financial source versions and tradability are unverified',
                           'no training or main-model qualification is granted']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'tpex_ordinary_classification_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'counts': dict(counts), 'complete_eight': dict(complete),
                      'sha256': hashlib.sha256(payload).hexdigest(), 'formal_pit': False}))


if __name__ == '__main__':
    main()
