"""連結已保管的上櫃官方 11/16 起點，不提升歷史 PIT 資格。"""
from collections import Counter
from datetime import datetime
import hashlib
import json

from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.probe_credit_h20_official import START, SHA
from scripts.research.read_official_credit_capture import read_report

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
PRIOR = BASE / 'tpex_v27_source_evidence_v1.json'
PRIOR_SHA = '1f7a2414518bf49be1d42ee4d9320209b0a0d8fbd14834ace8c9cd65d73adbfd'
FOLDER = ROOT / 'output/tasks/nonml-public-data-completion-20261117/credit_transaction_20261116_raw_candidate'
RECEIPT_SHA = '87de2f52639555e08824b4d27e7295abf22cb4e6d3ce8235d8333d0ca01195ca'
RAW_SHA = '26a28a632aefd336f9185d80a387e6ec2b5983562f23e7c7ae33c0893ea85285'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def compare(legacy, official):
    if legacy is None or official is None:
        return 'missing'
    if type(legacy) is not int or type(official) is not int:
        raise ValueError('invalid credit integer')
    return 'equal_raw_lots_candidate' if legacy == official else 'different_raw'


def main():
    prior_raw = PRIOR.read_bytes()
    receipt_raw = (FOLDER / 'capture_receipt.json').read_bytes()
    raw = (FOLDER / 'tpex_mainboard_margin_balance_latest.json').read_bytes()
    if sha(prior_raw) != PRIOR_SHA or sha(receipt_raw) != RECEIPT_SHA or sha(raw) != RAW_SHA:
        raise ValueError('source hash mismatch')
    prior, receipt, records = json.loads(prior_raw), json.loads(receipt_raw), json.loads(raw)
    entries = [r for r in receipt['sources'] if r['source'] == 'tpex_margin_openapi']
    if (receipt['date_requested'] != '2026-11-16' or len(entries) != 1 or len(records) != 923):
        raise ValueError('unexpected source scope')
    entry = entries[0]
    if (entry['url'] != 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance'
            or entry['http_status'] != 200 or entry['sha256'] != RAW_SHA
            or entry['bytes'] != len(raw) or entry['rows'] != len(records)):
        raise ValueError('receipt mismatch')
    observed = datetime.fromisoformat(entry['retrieved_at_utc'].replace('Z', '+00:00'))
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    if observed.utcoffset() is None or observed > cutoff:
        raise ValueError('source unavailable at cutoff')
    official = {}
    for item in records:
        symbol, value = item['SecuritiesCompanyCode'], item['MarginPurchaseBalance']
        if item['Date'] != '1151116' or not symbol or symbol in official:
            raise ValueError('invalid source identity')
        official[symbol] = int(value) if value.isascii() and value.isdigit() else None
    legacy = read_report(START, venue='tpex', report_date='20261116', decision_at=cutoff, receipt_sha256=SHA)
    if legacy is None:
        raise ValueError('legacy report unavailable')
    rows = []
    for item in prior['rows']:
        symbol = item['symbol']
        old = legacy.get(symbol)
        status = compare(old['margin_today_raw'] if old else None, official.get(symbol))
        rows.append({**item, 'credit_start_crossformat': status,
                     'credit_start_unit': 'native_lots_crossformat_candidate' if status == 'equal_raw_lots_candidate'
                                          else 'unverified'})
    counts = Counter(r['credit_start_crossformat'] for r in rows)
    doc = {'schema': 'baldr.p0.tpex-v27-source-evidence.v2', 'rows': rows,
           'start_comparison_counts': dict(counts), 'prior_sha256': PRIOR_SHA,
           'openapi_raw_sha256': RAW_SHA, 'openapi_receipt_sha256': RECEIPT_SHA,
           'openapi_observed_at': observed.isoformat(), 'legacy_receipt_sha256': SHA,
           'formal_pit': False, 'candidate_only': True, 'promotion_eligible': False,
           'limitations': ['source retained for read-only research; no formal source acceptance inferred',
                           'cross-format raw equality does not prove first publication or independent revisions',
                           'historical ordinary-share identity and price/flow unit remain unverified',
                           'no feature or training qualification is granted']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'tpex_v27_source_evidence_v2.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'rows': len(rows), 'counts': dict(counts), 'sha256': sha(payload),
                      'observed_at': observed.isoformat(), 'formal_pit': False}))


if __name__ == '__main__':
    main()
