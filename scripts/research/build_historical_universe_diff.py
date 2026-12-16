"""對帳全部 2,221 行情代碼與單一時點的官方 ISIN，保留未知及歧義。"""
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json

from scripts.research.build_tpex_isin_candidate_evidence import (
    INTAKE, MANIFEST_SHA, HTML_SHA, CSV_SHA, parse_isin, pinned)
from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
INVENTORY = BASE / 'evidence/price-universe-all-2014-v1/inventory.log'
INVENTORY_SHA = '2713c42a52ce6bf857b69dd5646668639abcaff7a08262854ffe7e19bf153fef'
TWSE_SHA = '8af0673ea8b9da53362e8bb7c141e720fef19d7b5f5ef60cf94c492ad1e97220'


def classification(items):
    if not items:
        return 'not_in_observed_snapshot'
    if len(items) != 1:
        return 'ambiguous_snapshot_matches'
    item = items[0]
    if item['security_category'] == '股票' and item['cfi_code'] == 'ESVUFR':
        return 'ordinary_share_observed'
    if item['security_category'] == 'ETF' and item['cfi_code'].startswith('CE'):
        return 'etf_observed'
    return 'other_security_or_unknown'


def main():
    inventory = json.loads(pinned(INVENTORY, INVENTORY_SHA))
    if inventory['count'] != 2221 or inventory['all_codes'] is not True or inventory['first'] != '20140101':
        raise ValueError('unexpected full price inventory')
    wanted = {r['symbol'] for r in inventory['symbols']}
    if len(wanted) != 2221:
        raise ValueError('duplicate inventory symbol')
    manifest = json.loads(pinned(INTAKE / 'metadata/manifest.json', MANIFEST_SHA))
    source = {r['item_key']: r for r in manifest['raw_artifacts']}
    if (source['isin_otc']['sha256'] != HTML_SHA or source['isin_listed']['sha256'] != TWSE_SHA
            or source['isin_otc']['http_status'] != 200 or source['isin_listed']['http_status'] != 200):
        raise ValueError('invalid official source metadata')
    originals = defaultdict(list)
    for name, file, expected, market in (
        ('isin_otc', 'tpex_isin_otc_mode4.html', HTML_SHA, 'TPEX_上櫃'),
        ('isin_listed', 'twse_isin_listed_mode2.html', TWSE_SHA, 'TWSE_上市')):
        raw = pinned(INTAKE / 'raw' / file, expected)
        for code, entries in parse_isin(raw, wanted, market_label=market).items():
            originals[code].extend(entries)
    normalized = defaultdict(list)
    raw = pinned(INTAKE / 'normalized/stock_universe_master.csv', CSV_SHA)
    for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline='')):
        if row['code'] in wanted and row['market'] in ('TPEX_上櫃', 'TWSE_上市'):
            normalized[row['code']].append(row)
    def canonical(items):
        return sorted(json.dumps(x, ensure_ascii=True, sort_keys=True) for x in items)
    if any(canonical(originals[s]) != canonical(normalized[s]) for s in wanted):
        raise ValueError('official source and normalized rows differ')
    rows = [{'symbol': item['symbol'], 'first_price_row': item['first_price_row'],
             'last_price_row': item['last_price_row'], 'price_rows': item['price_rows'],
             'snapshot_classification': classification(originals[item['symbol']]),
             'snapshot_matches': originals[item['symbol']],
             'historical_identity': 'unverified', 'formal_pit': False}
            for item in inventory['symbols']]
    counts = Counter(r['snapshot_classification'] for r in rows)
    doc = {'schema': 'baldr.p0.historical-universe-diff.v1', 'rows': rows, 'counts': dict(counts),
           'price_inventory_sha256': INVENTORY_SHA, 'isin_manifest_sha256': MANIFEST_SHA,
           'source_hashes': {'tpex_isin': HTML_SHA, 'twse_isin': TWSE_SHA, 'normalized': CSV_SHA},
           'source_observed_at': {name: source[name]['download_timestamp_taipei'] for name in ('isin_otc', 'isin_listed')},
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['single 2026-10-21 ISIN snapshot, not a historical daily universe',
                           'price source may be revised; prices and codes do not prove issuer continuity',
                           'not in snapshot is unknown, not a delisting determination',
                           'ordinary-share interpretation of ESVUFR applies at the observed snapshot only']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'historical_universe_diff_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'codes': len(rows), 'counts': dict(counts), 'sha256': hashlib.sha256(payload).hexdigest(),
                      'bytes': len(payload), 'formal_pit': False}, ensure_ascii=True))


if __name__ == '__main__':
    main()
