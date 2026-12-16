"""將季報索引逐份來源連到實際保管時鐘與既有完整雜湊稽核。"""
from collections import Counter, defaultdict
import ast
import csv
from datetime import datetime, timedelta
import hashlib
import io
import json

from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.read_quarterly_evidence import PIN

INDEX = ROOT / 'output/tasks/nonml-data-completion-20261114/round6_direct_statement_pdf_v1/evidence_index.csv'
INDEX_RECEIPT = INDEX.parent / 'formal_write_receipt.json'
INDEX_RECEIPT_SHA = '252b7319cd66dfa4b70dbc5eff4797548922e11152ea476843a1b1984c7d86de'
SOURCE = ROOT / '.codex_task/tasks/nonml/gemini_official_sources_20261110'
LEDGERS = ((SOURCE / 'round5/raw/_ledgers/work_b2_b3_quarterly.jsonl', '44d87514c4b6e330eedf0ecfd7119a4c42ef9aba6473508712f75a300e9a6aa2'),
           (SOURCE / 'round6/raw/_ledgers/r6_b2_captures.jsonl', '116e20848a3a8729a7ae9c6c11b648f4113b5c96417b26374e21e8e5e0d677e3'))
QA = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/quarterly-proof-all'
QA_LOG_SHA = 'd6cb468b27fe3fe35ad5f5aa31b200d77ea4f7814914c5b0af99d555d4d54a19'
QA_PROCESS_SHA = '517230d3afa19bb3cc1b6cd148b21da74a3b531f494812db03f7f50eec093357'


def pinned(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('source hash mismatch')
    return raw


def refs(row):
    values = {(row['primary_pdf_rel'], row['primary_pdf_sha256']), (row['listing_rel'], row['listing_sha256'])}
    for part in row['pdf_evidence'].split(';'):
        name, digest, _ = part.split(':', 2)
        values.add((f"round6/raw/pdf/{row['period']}/{name}", digest))
    return values


def main():
    index = pinned(INDEX, PIN)
    receipt = json.loads(pinned(INDEX_RECEIPT, INDEX_RECEIPT_SHA))
    completed = datetime.fromisoformat(receipt['completed_at_utc'])
    if (completed.utcoffset() is None or receipt['status'] != 'written_and_verified'
            or receipt['evidence_index_sha256'] != PIN or receipt['candidate_rows'] != 52335):
        raise ValueError('invalid index completion evidence')
    audit = ast.literal_eval(pinned(QA / 'audit.log', QA_LOG_SHA).decode('utf8').strip())
    process = json.loads(pinned(QA / 'audit.process.json', QA_PROCESS_SHA))
    validated = datetime.fromisoformat(process['ended_at'])
    if (audit != {'symbols': 117, 'rows': 52335, 'distinct_files': 1002, 'missing': 0, 'mismatch': 0}
            or process['return_code'] != 0 or process['status'] != 'pass'
            or process['process_tree_closed'] is not True or validated.utcoffset() is None):
        raise ValueError('invalid prior proof audit')
    ledger = defaultdict(list)
    for path, sha in LEDGERS:
        for line in pinned(path, sha).splitlines():
            row = json.loads(line)
            if row.get('fetch_success') is True and row.get('http_status') == 200:
                ledger[(row.get('raw_rel_path'), row.get('sha256'))].append(row)
    grouped = defaultdict(lambda: {'rows': 0, 'references': set(), 'latest_upload': None})
    for row in csv.DictReader(io.StringIO(index.decode('utf-8-sig'), newline='')):
        symbol = row['stock_code']
        uploaded = datetime.fromisoformat(row['official_latest_pdf_upload_taipei'])
        if not symbol or uploaded.utcoffset() != timedelta(hours=8) or uploaded > completed:
            raise ValueError('invalid source upload time')
        group = grouped[symbol]
        group['rows'] += 1
        group['references'].update(refs(row))
        group['latest_upload'] = max(uploaded, group['latest_upload']) if group['latest_upload'] else uploaded
    all_refs = set().union(*(g['references'] for g in grouped.values()))
    ref_records = {}
    for path, digest in all_refs:
        matches = ledger[(path, digest)]
        if len(matches) != 1:
            raise ValueError('missing or ambiguous capture record')
        item = matches[0]
        start = datetime.fromisoformat(item['fetched_start_utc'])
        end = datetime.fromisoformat(item['fetched_end_utc'])
        if (start.utcoffset() is None or end.utcoffset() is None or not start <= end <= completed
                or item.get('reused_existing_in_run') is not False
                or item.get('source_id') not in ('doc.twse.pdf', 'mops.doc.t57sb01')):
            raise ValueError('invalid capture timing or provenance')
        ref_id = hashlib.sha256((path + '\0' + digest).encode()).hexdigest()
        ref_records[(path, digest)] = {'id': ref_id, 'path': path, 'sha256': digest,
                                       'source_id': item['source_id'], 'observed_at': end.isoformat()}
    if len(grouped) != 117 or len(ref_records) != 1002 or sum(g['rows'] for g in grouped.values()) != 52335:
        raise ValueError('unexpected evidence scope')
    symbols = [{'symbol': symbol, 'indexed_rows': group['rows'],
                'latest_official_upload': group['latest_upload'].isoformat(),
                'latest_capture_at': max(datetime.fromisoformat(ref_records[ref]['observed_at'])
                                         for ref in group['references']).isoformat(),
                'reference_ids': sorted(ref_records[ref]['id'] for ref in group['references']),
                'earliest_index_known_at': completed.isoformat(),
                'formal_pit': False, 'promotion_eligible': False}
               for symbol, group in sorted(grouped.items())]
    doc = {'schema': 'baldr.p0.quarterly-custody-index.v1', 'symbols': symbols,
           'references': sorted(ref_records.values(), key=lambda r: r['id']),
           'counts': {'symbols': len(symbols), 'index_rows': sum(g['rows'] for g in grouped.values()),
                      'references': len(ref_records), 'source_types': dict(Counter(r['source_id'] for r in ref_records.values()))},
           'index_sha256': PIN, 'index_receipt_sha256': INDEX_RECEIPT_SHA,
           'capture_ledger_sha256': [sha for _, sha in LEDGERS],
           'proof_audit_log_sha256': QA_LOG_SHA, 'proof_audit_process_sha256': QA_PROCESS_SHA,
           'index_known_at': completed.isoformat(), 'files_last_hash_verified_at': validated.isoformat(),
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['capture ledgers and receipts are locally retained, not independent timestamp witnesses',
                           'later hash audit does not independently reparse every PDF value',
                           'latest indexed statement may be stale or omit later filings or revisions',
                           'security identity, all versions and source license are not established',
                           'custody mapping alone grants no training qualification']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = ROOT / 'output/tasks/p0-ml-research-20261215/quarterly_custody_index_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'counts': doc['counts'], 'index_known_at': doc['index_known_at'],
                      'files_last_hash_verified_at': doc['files_last_hash_verified_at'],
                      'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload)}))


if __name__ == '__main__':
    main()
