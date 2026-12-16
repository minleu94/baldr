"""將 11/16 候選對照先前封存的上櫃 ISIN 原件與標準化來源。"""
from collections import Counter, defaultdict
import csv
from datetime import datetime
import hashlib
import io
import json
import re

from bs4 import BeautifulSoup
from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.build_tpex_v27_start_evidence import FOLDER, RAW_SHA

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
PRIOR = BASE / 'tpex_v27_source_evidence_v2.json'
PRIOR_SHA = '53c0ad1ca05e677d92519c969abea7135dbca5d0bdafb7791528714edd1c3257'
INTAKE = ROOT / 'output/tasks/baldr-data-intake-20261020'
MANIFEST_SHA = 'd9f5b6001116c38c28f3975a79ed350e667c5dfa55cf0d559df6713fa0d34fe3'
HTML_SHA = '7029dde17ee0bbf3c7d99ac537d7d304e0d86b277c86a362c9add051ec195aee'
CSV_SHA = '74f682a188a314fe6dd7853cb4a92db15c6f399d7240366c23a6c6c5146de7d2'


def pinned(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('source hash mismatch')
    return raw


def parse_isin(raw, wanted, *, market_label='TPEX_上櫃'):
    soup = BeautifulSoup(raw.decode('ms950', errors='replace'), 'html.parser')
    table = soup.find('table', {'class': 'h4'})
    if table is None:
        raise ValueError('ISIN table missing')
    matches = defaultdict(list)
    category = 'unknown'
    for tr in table.find_all('tr')[1:]:
        cells = tr.find_all('td')
        if len(cells) == 1:
            category = cells[0].get_text().strip()
        elif len(cells) >= 6:
            parts = re.split(r'[\s\u3000]+', cells[0].get_text().strip(), maxsplit=1)
            code = parts[0]
            if code in wanted:
                matches[code].append({'code': code, 'name': parts[1] if len(parts) > 1 else '',
                    'isin': cells[1].get_text().strip(), 'market': market_label,
                    'security_category': category, 'listing_date': cells[2].get_text().strip(),
                    'industry_category': cells[4].get_text().strip(), 'cfi_code': cells[5].get_text().strip()})
    return matches


def main():
    prior = json.loads(pinned(PRIOR, PRIOR_SHA))
    wanted = {r['symbol'] for r in prior['rows']}
    if len(wanted) != 816 or len(prior['rows']) != 816:
        raise ValueError('unexpected candidate scope')
    manifest = json.loads(pinned(INTAKE / 'metadata/manifest.json', MANIFEST_SHA))
    entries = [r for r in manifest['raw_artifacts'] if r['item_key'] == 'isin_otc']
    if (len(entries) != 1 or entries[0]['sha256'] != HTML_SHA or entries[0]['http_status'] != 200
            or entries[0]['direct_url'] != 'https://isin.twse.com.tw/isin/C_public.jsp?strMode=4'):
        raise ValueError('invalid original receipt')
    observed = datetime.fromisoformat(entries[0]['download_timestamp_taipei'])
    if observed.utcoffset() is None or observed.date().isoformat() >= '2026-11-16':
        raise ValueError('invalid capture clock')
    html = pinned(INTAKE / 'raw/tpex_isin_otc_mode4.html', HTML_SHA)
    original = parse_isin(html, wanted)
    csv_raw = pinned(INTAKE / 'normalized/stock_universe_master.csv', CSV_SHA)
    normalized = defaultdict(list)
    for row in csv.DictReader(io.StringIO(csv_raw.decode('utf-8-sig'), newline='')):
        if row['code'] in wanted and row['market'] == 'TPEX_上櫃':
            normalized[row['code']].append(row)
    openapi = json.loads(pinned(FOLDER / 'tpex_mainboard_margin_balance_latest.json', RAW_SHA))
    names = {r['SecuritiesCompanyCode']: r['CompanyName'] for r in openapi if r['Date'] == '1151116'}
    rows = []
    for item in prior['rows']:
        code = item['symbol']
        originals, candidates = original.get(code, []), normalized.get(code, [])
        if len(originals) != 1 or len(candidates) != 1 or originals[0] != candidates[0]:
            raise ValueError('missing, ambiguous or mismatched ISIN row')
        record = originals[0]
        rows.append({'symbol': code, 'isin': record['isin'], 'security_category': record['security_category'],
                     'cfi_code': record['cfi_code'], 'isin_name': record['name'],
                     'openapi_20261116_name': names.get(code),
                     'names_equal': record['name'] == names.get(code),
                     'current_listing_evidence': item['current_listing_evidence'],
                     'historical_continuity': 'unverified', 'qualification': 'D', 'formal_pit': False})
    counts = {'category': dict(Counter(row['security_category'] for row in rows)),
              'cfi_prefix': dict(Counter(row['cfi_code'][:2] for row in rows)),
              'names_equal': sum(row['names_equal'] for row in rows)}
    doc = {'schema': 'baldr.p0.tpex-isin-candidate-evidence.v1', 'rows': rows, 'counts': counts,
           'isin_source_sha256': HTML_SHA, 'isin_manifest_sha256': MANIFEST_SHA,
           'normalized_sha256': CSV_SHA, 'prior_sha256': PRIOR_SHA,
           'isin_observed_at': observed.isoformat(), 'openapi_sha256': RAW_SHA,
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['ISIN category is observed on 2026-10-21, not a continuous history',
                           'stock category and CFI code alone do not prove ordinary-share status',
                           'matching names and code do not establish continuous issuer identity',
                           'no training qualification or market-wide completeness is asserted']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'tpex_v27_isin_candidates_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'rows': len(rows), 'counts': counts, 'sha256': hashlib.sha256(payload).hexdigest(),
                      'observed_at': observed.isoformat(), 'formal_pit': False}, ensure_ascii=True))


if __name__ == '__main__':
    main()
