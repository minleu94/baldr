"""唯讀核對 V27 計畫與完成事件；未知計畫不視為未執行。"""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from ml_module.research_trial_registry import canonical_hash

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / 'output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl'


def audit(raw: bytes) -> dict:
    if raw and not raw.endswith(b'\n'):
        raise ValueError('incomplete registry line')
    rows = [json.loads(line) for line in raw.splitlines()]
    records = {}
    for row in rows:
        key = (row['run_id'], row['fit_key'])
        if (key in records or row.get('schema') != 'baldr-research-fit-v1'
                or row.get('formal_pit') is not False or row.get('promotion_eligible') is not False
                or row.get('canonical_spec_hash') != canonical_hash(row.get('spec'))):
            raise ValueError('invalid registry')
        records[key] = row
    grouped = defaultdict(lambda: {'planned': {}, 'completed': {}})
    other = Counter()
    for (run, key), row in records.items():
        family = row.get('spec', {}).get('family')
        if family not in ('v27_trees', 'v27_horizons'):
            other['other_family'] += 1
        elif key.startswith('planned:') or key.startswith('completed:'):
            kind, fit = key.split(':', 1)
            grouped[(run, family)][kind][fit] = row
        else:
            other['retrospective_or_unclassified_v27'] += 1
    runs = []
    for (run, family), data in sorted(grouped.items()):
        planned, completed = data['planned'], data['completed']
        common = set(planned) & set(completed)
        mismatch = sorted(key for key in common if planned[key]['spec'] != completed[key]['spec'])
        runs.append({'run_id': run, 'family': family, 'planned': len(planned), 'completed': len(completed),
                     'matched_spec': len(common) - len(mismatch), 'spec_mismatch': mismatch,
                     'planned_without_completion': sorted(set(planned) - set(completed)),
                     'completed_without_plan': sorted(set(completed) - set(planned))})
    return {'registry_sha256': hashlib.sha256(raw).hexdigest(), 'entries': len(rows), 'runs': runs,
            'other': dict(other), 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': '計畫不證明擬合已啟動；完成是報告聲明，非獨立證明。事後補登不可視為事前計畫。'}


if __name__ == '__main__':
    print(json.dumps(audit(REGISTRY.read_bytes()), ensure_ascii=False, sort_keys=True))
