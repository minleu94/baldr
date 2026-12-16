"""彙整固定歷史擬合與現有帳本生命週期，不估計獨立試驗數。"""
from collections import Counter
import hashlib
import json

from scripts.research.audit_p0_registry import audit as audit_pinned
from scripts.research.audit_v27_trial_lifecycle import audit as audit_lifecycle, REGISTRY, ROOT
from scripts.research.backfill_trial_registry import RUNS, build_records, read_pinned


def event_categories(rows):
    """分類已明示狀態；未標示合成的事件不推定為市場研究。"""
    categories = Counter()
    states = {'planned': 'planned', 'planned_not_proof_of_fit': 'planned',
              'completed': 'completed_claimed', 'fit_succeeded': 'completed_claimed',
              'fit_failed': 'failed_claimed'}
    for row in rows:
        declared = str(row.get('details', {}).get('status', 'unspecified'))
        kind = states.get(declared, 'other_or_unspecified')
        role = 'synthetic_explicit' if row.get('spec', {}).get('synthetic_only') is True else 'unclassified'
        categories[role + ':' + kind] += 1
    return dict(categories)


def nested_lifecycle(rows):
    """僅處理巢狀登錄器的明確事件鍵；未知不得當作未執行。"""
    entries = {}
    markers = ((':planned:', 'planned'), (':fit_succeeded:', 'fit_succeeded'),
               (':fit_failed:', 'fit_failed'))
    for row in rows:
        key = row['fit_key']
        matches = [(marker, state) for marker, state in markers if marker in key]
        if len(matches) != 1:
            continue
        marker, state = matches[0]
        if row.get('details', {}).get('status') != state:
            raise ValueError('nested status disagrees with event key')
        before, after = key.split(marker, 1)
        if not before or not after:
            raise ValueError('invalid nested event key')
        identity = (row['run_id'], before, after)
        group = entries.setdefault(identity, {})
        if state in group:
            raise ValueError('duplicate nested event')
        group[state] = row
    counts = Counter()
    for group in entries.values():
        plan = group.get('planned')
        terminals = [group[k] for k in ('fit_succeeded', 'fit_failed') if k in group]
        if len(terminals) > 1 or (terminals and plan is None):
            raise ValueError('invalid nested lifecycle')
        if terminals and terminals[0]['spec'] != plan['spec']:
            raise ValueError('nested plan and terminal differ')
        counts['planned'] += bool(plan)
        counts['succeeded'] += 'fit_succeeded' in group
        counts['failed'] += 'fit_failed' in group
        counts['planned_without_terminal'] += bool(plan and not terminals)
    return dict(counts)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', choices=('2', '3', '4'), default='2')
    args = parser.parse_args()
    raw = REGISTRY.read_bytes()
    expected = [row for run in RUNS for row in build_records(run, *read_pinned(run))]
    pinned = audit_pinned(raw, expected)
    if pinned['pinned_fits'] != 148 or pinned['pinned_missing_or_changed']:
        raise ValueError('historical fit reconciliation failed')
    lifecycle = audit_lifecycle(raw)
    rows = [json.loads(line) for line in raw.splitlines()]
    categories = event_categories(rows)
    nested = nested_lifecycle(rows)
    runs = lifecycle['runs']
    if any(run['spec_mismatch'] or run['completed_without_plan'] for run in runs):
        raise ValueError('lifecycle mismatch')
    data = {'schema': 'baldr.p0.registry-audit.v' + args.version, 'registry_sha256': hashlib.sha256(raw).hexdigest(),
            'pinned_audit': pinned, 'lifecycle': lifecycle, 'nested_lifecycle': nested, 'event_categories': categories,
            'dsr_trial_family': {'effective_independent_trials': None,
                                 'reason': 'full candidate inventory, dependence and per-trial return series are not established'},
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['unmarked records cannot automatically be classified as market fits',
                            'planned without completion is unknown, not proof of failure or nonexecution',
                            'completed means report claimed a fit, not independent proof for all runs',
                            'the first synthetic session did not preserve the report body',
                            'registry events and canonical specs are not independent DSR trials']}
    target = ROOT / ('output/tasks/p0-ml-research-20261215/registry_audit_v' + args.version + '.json')
    payload = (json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'sha256': hashlib.sha256(payload).hexdigest(), 'registry_sha256': data['registry_sha256'],
                      'entries': lifecycle['entries'], 'pinned_exact': pinned['pinned_exact_matches'],
                      'event_categories': data['event_categories'], 'nested_lifecycle': nested, 'runs': len(runs),
                      'planned_without_completion': sum(len(r['planned_without_completion']) for r in runs),
                      'independent_trials': None}, ensure_ascii=True))


if __name__ == '__main__':
    main()
