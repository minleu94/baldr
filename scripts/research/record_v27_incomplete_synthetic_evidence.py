"""Append the documented evidence limitation for one historical synthetic run."""
import hashlib
import json

from ml_module.research_trial_registry import append_records, make_record
from scripts.research.run_colab_incremental import ROOT, REGISTRY

SESSION = 'baldr-v27-639886bcb6'
REPORT_SHA = 'e9d207e4c9b5d5bac2046add86c84e0d5cfeef203023e9b0fc111075fd3cd1fd'
LOG_SHA = '24cfb3163480b4b678d769a9151e1f5ba4faf9015ae46319dfb36a6ff49f4457'


def main():
    log_path = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/v27-synthetic-fit-colab-v1/colab.log'
    raw = log_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != LOG_SHA:
        raise ValueError('unexpected original log')
    lines = raw.decode('utf8').splitlines()
    summaries = [json.loads(line) for line in lines if line.startswith('{')]
    if len(summaries) != 1:
        raise ValueError('unexpected log summaries')
    summary = summaries[0]
    if (summary.get('session') != SESSION or summary.get('report_sha256') != REPORT_SHA
            or summary.get('synthetic_only') is not True or summary.get('planned') != 40
            or summary.get('completed') != 10 or 'report' in summary
            or lines[-1] != 'remaining_after 586.59 active 0'):
        raise ValueError('unexpected log content')
    folder = ROOT / 'output/tasks/p0-ml-research-20261215/v27_synthetic_reports' / SESSION
    if (folder / 'report.json.gz').exists():
        raise ValueError('report now exists at expected path; re-evaluate finding')
    raw_registry = REGISTRY.read_bytes()
    if not raw_registry.endswith(b'\n'):
        raise ValueError('incomplete registry')
    rows = [json.loads(line) for line in raw_registry.splitlines()]
    rows = [row for row in rows if row.get('run_id') == SESSION]
    planned = {r['fit_key'].removeprefix('planned:'): r for r in rows if r['fit_key'].startswith('planned:')}
    completed = {r['fit_key'].removeprefix('completed:'): r for r in rows if r['fit_key'].startswith('completed:')}
    if len(planned) != 40 or len(completed) != 10:
        raise ValueError('unexpected registration counts')
    if any(r['spec'].get('synthetic_only') is not True for r in [*planned.values(), *completed.values()]):
        raise ValueError('non-synthetic record')
    if any(k not in planned or r['spec'] != planned[k]['spec'] or
           r['evidence'].get('report_sha256') != REPORT_SHA for k, r in completed.items()):
        raise ValueError('completed evidence differs')
    record = make_record(run_id=SESSION, fit_key='audit:report_not_persisted',
                         spec={'family': 'v27_trees', 'synthetic_only': True,
                               'role': 'evidence_integrity'},
                         evidence={'report_sha256': REPORT_SHA, 'log_sha256': LOG_SHA},
                         details={'status': 'report_not_persisted',
                                  'limitation': 'log contains digest but not report; expected report path absent; remote session terminated'})
    count = append_records(REGISTRY, [record], required_existing=tuple([*planned.values(), *completed.values()]))
    print(json.dumps({'session': SESSION, 'audit_records_appended': count,
                      'report_not_persisted_at_expected_path': True}))


if __name__ == '__main__':
    main()
