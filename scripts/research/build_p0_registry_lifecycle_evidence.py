"""將既有執行收據與未回報計畫對帳，不改寫或猜測擬合狀態。"""
import gzip
import hashlib
import json

from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
AUDIT_SHA = '1c9b00d60bae7fc545e449b76bcd24fd14d1f4696118f5175fbfe88924ce380d'
LOG = ROOT / 'output/tasks/colab-horizons-20261214/evidence/p0-repaired-20261215-train/horizons.log'
LOG_SHA = '764df59cc1f9aa0893d8bbf0215b96192d74c2f72578b78fc75226f4fb57f3da'
SUMMARY = LOG.parent / 'summary.json'
SUMMARY_SHA = '2292d12539a7ba988abf6090a743caa5c84d453151c6064a87a031a81b907d72'
SYNTH = BASE / 'v27_synthetic_reports/baldr-v27-72e362ea4e'
RECEIPT_SHA = 'b69f107321b923d4a09d81b8e9c6b06365bd4abea0611625f08a7832ff0305bc'


def pinned(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('source hash mismatch')
    return raw


def classify(audit, log, summary, receipt, report):
    """記錄本機觀察與報告範圍；所有無完成回報的計畫仍列未知。"""
    if audit['schema'] != 'baldr.p0.registry-audit.v1' or audit['formal_pit'] is not False:
        raise ValueError('invalid audit scope')
    runs = {run['run_id']: run for run in audit['lifecycle']['runs']}
    failed, synthetic = runs['baldr-v27-8b8bf2de75'], runs['baldr-v27-72e362ea4e']
    if (failed['planned'] != 112 or failed['completed'] != 0 or len(failed['planned_without_completion']) != 112
            or synthetic['planned'] != 40 or synthetic['completed'] != 10
            or len(synthetic['planned_without_completion']) != 30):
        raise ValueError('unexpected lifecycle')
    required = ('baldr-v27-8b8bf2de75', 'trial_plan_registered 112 planned_not_actual',
                'ready = retry(cell,', 'RECORD_LAYER_FAILURE', 'remaining 586.76 delta 0.00 active 0')
    if any(part not in log for part in required) or 'verified 12 113997174' not in log:
        raise ValueError('initialization failure trace mismatch')
    if (len(summary['results']) != 1 or summary['results'][0]['name'] != 'horizons'
            or summary['results'][0]['status'] != 'fail' or summary['results'][0]['process_tree_closed'] is not True
            or summary['results'][0]['active_processes_before_close'] != 0):
        raise ValueError('failed process receipt mismatch')
    fits = {f'{fold}:{name}' for fold, detail in report['folds'].items() for name in detail['fits']}
    if (receipt['session'] != synthetic['run_id'] or receipt['synthetic_only'] is not True
            or receipt['planned'] != 40 or receipt['reported_fits'] != 10
            or set(report['folds']) != {'2022'} or len(fits) != 10
            or any(key.startswith('2022:') for key in synthetic['planned_without_completion'])):
        raise ValueError('synthetic report scope mismatch')
    return {'schema': 'baldr.p0.registry-lifecycle-evidence.v1',
            'planned_without_completion_total': sum(len(row['planned_without_completion']) for row in runs.values()),
            'locally_failed_during_initialization': {'run_id': failed['run_id'], 'keys': failed['planned_without_completion'],
                'interpretation': 'local traceback stopped at initialization; no worker launch is evidenced in this receipt'},
            'single_fold_synthetic_report': {'run_id': synthetic['run_id'], 'reported_fits': sorted(fits),
                'other_planned_keys': synthetic['planned_without_completion'],
                'interpretation': 'saved report contains only 2022; absence of another report is not independent proof of no fit'},
            'all_unreported_still_unknown': True, 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False,
            'limitations': ['local receipts and logs are not independent remote execution attestations',
                            'no registry event is changed and no independent DSR trial count is inferred']}


def main():
    audit = json.loads(pinned(BASE / 'registry_audit_v1.json', AUDIT_SHA))
    log = pinned(LOG, LOG_SHA).decode('utf8')
    summary = json.loads(pinned(SUMMARY, SUMMARY_SHA))
    receipt = json.loads(pinned(SYNTH / 'receipt.json', RECEIPT_SHA))
    report = json.loads(gzip.decompress(pinned(SYNTH / 'report.json.gz', receipt['report_sha256'])))
    for name, digest in receipt['source_hashes'].items():
        pinned(SYNTH / name, digest)
    result = classify(audit, log, summary, receipt, report)
    if result['planned_without_completion_total'] != 184:
        raise ValueError('unexpected planned count')
    result['input_sha256'] = {'audit': AUDIT_SHA, 'initialization_log': LOG_SHA,
                              'initialization_summary': SUMMARY_SHA, 'synthetic_receipt': RECEIPT_SHA,
                              'synthetic_report': receipt['report_sha256']}
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'registry_lifecycle_evidence_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'planned_without_completion_total': 184, 'initialization_failure_plan_keys': 112,
                      'other_planned_keys_in_synthetic_report': 30, 'all_unreported_still_unknown': True,
                      'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload)}))


if __name__ == '__main__':
    main()
