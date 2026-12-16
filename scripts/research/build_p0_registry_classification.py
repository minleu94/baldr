"""依固定來源及父工作階段證據分類試驗事件，不修改帳本。"""
from collections import Counter
import hashlib
import json
from pathlib import Path

from scripts.research.audit_p0_registry import audit
from scripts.research.backfill_trial_registry import MANIFEST_SHA, RUNS, build_records, read_pinned

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
AUDIT_SHA = '4edda378e49c15620af25b6b56dc0ce0ed825599dfee11ee436f4defb9268f89'
AUDIT_V3_SHA = '16389a393ee806cdf4529347f5791163a861f11e0f4968100ead203acce83788'
AUDIT_V4_SHA = 'eb2543d24d735cb765cec73326c11af61ed6450232ece5791275ff2213381969'
INCREMENTAL_RUN = 'baldr-inc-f136724aac1e'
INCREMENTAL_LOG_SHA = 'e2f98c2b2dbce01dc2981b3ab72f88dedde3522027d75c91078158e121aaa610'
INCREMENTAL_SUMMARY_SHA = '76145ca3a947cee071f258b4ebd06b0b8c5e6b04853248cf8fc75a5e05f847cc'


def incremental_bindings(rows, log, summary):
    """僅以固定本機收據歸類，不能作獨立遠端擬合或 PIT 證明。"""
    selected = [r for r in rows if r['run_id'] == INCREMENTAL_RUN]
    plans = [r for r in selected if r['fit_key'] == 'planned:incremental-run']
    if len(plans) != 1 or len(selected) != 13:
        raise ValueError('unexpected incremental events')
    plan = plans[0]['spec']
    lines = log.splitlines()
    records = [json.loads(line) for line in lines if line.startswith('{')]
    if (f'session={INCREMENTAL_RUN}' not in lines or len(records) != 5
            or records[0].get('plan') != plan['plan_sha256']
            or records[0].get('minimum') != plan['minimum']
            or [r.get('reported_fit_events') for r in records[1:4]] != [10, 2, 0]
            or records[-1].get('active_after') != 0):
        raise ValueError('incremental log mismatch')
    runs = summary.get('results', [])
    if (len(runs) != 1 or runs[0].get('status') != 'pass'
            or runs[0].get('process_tree_closed') is not True
            or runs[0].get('active_processes_before_close') != 0
            or '--authorized-prices' not in runs[0].get('command', [])
            or '--verify-increment' not in runs[0].get('command', [])):
        raise ValueError('incremental receipt mismatch')
    pairs = {}
    for row in selected:
        if row is plans[0]:
            continue
        kind, attempt = row['fit_key'].split(':', 1)
        if kind not in ('planned', 'fit_succeeded') or row['details'].get('status') != kind:
            raise ValueError('invalid incremental fit event')
        if row['spec'].get('policy') != plan['policy']:
            raise ValueError('incremental policy mismatch')
        if kind in pairs.setdefault(attempt, {}):
            raise ValueError('duplicate incremental status')
        pairs[attempt][kind] = row
    if len(pairs) != 6 or any(set(pair) != {'planned', 'fit_succeeded'}
                              or pair['planned']['spec'] != pair['fit_succeeded']['spec']
                              for pair in pairs.values()):
        raise ValueError('incremental fit pairs mismatch')
    return {(row['run_id'], row['fit_key']) for row in selected}


def classify(rows, pinned, market_inputs, incremental_keys=frozenset()):
    if not isinstance(market_inputs, dict) or not market_inputs:
        raise ValueError('market input hashes required')
    pinned_by_key = {(r['run_id'], r['fit_key']): r for r in pinned}
    parents = {r['run_id']: r for r in rows
               if r['fit_key'] == 'planned:synthetic-smoke'
               and r.get('spec', {}).get('family') == 'nested-synthetic-smoke'
               and r['spec'].get('synthetic_only') is True}
    suffixes = ('', '-h20', '-hgb-only', '-standalone-lgbm')
    nested = {parent + suffix: plan for parent, plan in parents.items() for suffix in suffixes}
    if len(nested) != len(parents) * len(suffixes):
        raise ValueError('ambiguous synthetic parent sessions')
    output = []
    for row in rows:
        key = (row['run_id'], row['fit_key'])
        spec = row['spec']
        source_hashes = spec.get('source_hashes', {})
        market_declared = (isinstance(source_hashes, dict)
                           and all(source_hashes.get(k) == v for k, v in market_inputs.items()))
        parent = nested.get(row['run_id'])
        parent_bound = (parent is not None and isinstance(spec.get('input_hashes'), dict)
                        and spec['input_hashes'] == parent['spec']['source_hashes'])
        synthetic_explicit = spec.get('synthetic_only') is True
        pinned_match = pinned_by_key.get(key) == row
        if (synthetic_explicit or parent_bound) and (market_declared or pinned_match or key in incremental_keys):
            raise ValueError('conflicting source classification')
        if pinned_match:
            category, basis = 'historical_market_report', 'pinned_report_and_manifest'
        elif key in incremental_keys:
            category, basis = 'incremental_price_source_claim', 'pinned_local_run_receipt_and_paired_events'
        elif market_declared:
            category, basis = 'market_source_declared', 'matching_manifest_and_six_input_hashes'
        elif synthetic_explicit:
            category, basis = 'synthetic_declared', 'event_spec_synthetic_only'
        elif parent_bound:
            category, basis = 'synthetic_declared', 'parent_plan_and_matching_source_hashes'
        else:
            category, basis = 'unclassified', 'insufficient_evidence'
        output.append({'run_id': row['run_id'], 'fit_key': row['fit_key'],
                       'status': row.get('details', {}).get('status', 'unspecified'),
                       'category': category, 'basis': basis,
                       'canonical_spec_hash': row['canonical_spec_hash']})
    return output, dict(Counter(item['category'] for item in output))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', choices=('2', '3', '4'), default='2')
    args = parser.parse_args()
    expected_audit = {'2': AUDIT_SHA, '3': AUDIT_V3_SHA, '4': AUDIT_V4_SHA}[args.version]
    audit_raw = (BASE / ('registry_audit_v' + args.version + '.json')).read_bytes()
    if hashlib.sha256(audit_raw).hexdigest() != expected_audit:
        raise ValueError('audit hash mismatch')
    snapshot = json.loads(audit_raw)
    raw = (BASE / 'master_trial_registry_v2.jsonl').read_bytes()
    if hashlib.sha256(raw).hexdigest() != snapshot['registry_sha256']:
        raise ValueError('registry changed since pinned audit')
    pinned = []
    input_hashes = None
    for run in RUNS:
        report, evidence = read_pinned(run)
        pinned.extend(build_records(run, report, evidence))
        market = {key: value for key, value in evidence['input_hashes'].items() if key.startswith('data/')}
        market['input_license_manifest.json'] = MANIFEST_SHA
        if len(market) != 7 or input_hashes is not None and market != input_hashes:
            raise ValueError('market input evidence mismatch')
        input_hashes = market
    checked = audit(raw, pinned)
    if checked['pinned_exact_matches'] != 148 or checked['pinned_missing_or_changed']:
        raise ValueError('pinned historical report mismatch')
    rows = [json.loads(line) for line in raw.splitlines()]
    directory = BASE / 'evidence/incremental-fit-registry-colab-v1'
    log = (directory / 'main.log').read_bytes()
    summary = (directory / 'summary.json').read_bytes()
    if hashlib.sha256(log).hexdigest() != INCREMENTAL_LOG_SHA or hashlib.sha256(summary).hexdigest() != INCREMENTAL_SUMMARY_SHA:
        raise ValueError('incremental receipt hash mismatch')
    incremental_keys = incremental_bindings(rows, log.decode('utf-8'), json.loads(summary))
    output, counts = classify(rows, pinned, input_hashes, incremental_keys)
    doc = {'schema': 'baldr.p0.registry-classification.v' + args.version, 'rows': output, 'counts': counts,
           'registry_sha256': snapshot['registry_sha256'], 'audit_sha256': expected_audit,
           'incremental_log_sha256': INCREMENTAL_LOG_SHA, 'incremental_summary_sha256': INCREMENTAL_SUMMARY_SHA,
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['source hashes in registry are declarations unless separately verified by a receipt',
                           'categories apply to events, not independent model fits or DSR trials',
                           'unreported planned fits remain unknown',
                           'historical market source does not establish PIT or executable performance']}
    payload = (json.dumps(doc, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / ('registry_classification_v' + args.version + '.json')
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('output mismatch')
    print(json.dumps({'events': len(output), 'counts': counts, 'bytes': len(payload),
                      'sha256': hashlib.sha256(payload).hexdigest()}, sort_keys=True))


if __name__ == '__main__':
    main()
