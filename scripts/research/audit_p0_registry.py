"""唯讀核對 P0 擬合帳本，保留計畫與實際證據的區別。"""
from collections import Counter
import hashlib
import json

from ml_module.research_trial_registry import canonical_hash
from scripts.research.backfill_trial_registry import ROOT, RUNS, build_records, read_pinned


def audit(raw, expected):
    if raw and not raw.endswith(b'\n'):
        raise ValueError('incomplete registry')
    index = {}
    for line in raw.splitlines():
        row = json.loads(line)
        key = (row['run_id'], row['fit_key'])
        if (key in index or row.get('schema') != 'baldr-research-fit-v1'
                or row.get('canonical_spec_hash') != canonical_hash(row.get('spec'))
                or row.get('formal_pit') is not False or row.get('promotion_eligible') is not False):
            raise ValueError('invalid or duplicate registry entry')
        index[key] = row
    expected_keys = {(row['run_id'], row['fit_key']) for row in expected}
    matched = sum(index.get((row['run_id'], row['fit_key'])) == row for row in expected)
    if len(expected_keys) != len(expected):
        raise ValueError('duplicate pinned fits')
    statuses = Counter(str(row.get('details', {}).get('status', 'unspecified')) for row in index.values())
    return {'registry_sha256': hashlib.sha256(raw).hexdigest(), 'registry_records': len(index),
            'status_counts': dict(statuses), 'pinned_fits': len(expected),
            'pinned_exact_matches': matched, 'pinned_missing_or_changed': len(expected) - matched,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['status counts include synthetic runs and planning records',
                            'spec hashes are not independent trial counts',
                            'a completed report does not establish PIT or promotion eligibility']}


def main():
    registry = ROOT / 'output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl'
    expected = [row for run_id in RUNS for row in build_records(run_id, *read_pinned(run_id))]
    print(json.dumps(audit(registry.read_bytes(), expected), sort_keys=True))


if __name__ == '__main__':
    main()
