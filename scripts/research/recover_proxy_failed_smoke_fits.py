"""回收測試失敗工作階段中已返回的合成擬合收據，不宣稱測試通過。"""
import hashlib
import json

from ml_module.research_trial_registry import append_records, canonical_hash, make_record
from scripts.research.historical_issuer_crosswalk import ROOT

SESSION = 'baldr-nested-9664b15dda'
LOG = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/proxy-training-evidence-colab-v2/colab.log'
LOG_SHA = 'de692c192b6e29341f2cd8ccbf48318dd6f83c843940809121765585c050a718'
REGISTRY = ROOT / 'output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl'


def verify_rows(rows, *, run_id, outer, fit_keys, hashes):
    expected = {f'{outer}:{status}:{key}' for key in fit_keys for status in ('planned', 'fit_succeeded')}
    if (len(rows) != len(expected) or {row['fit_key'] for row in rows} != expected
            or any(row['run_id'] != run_id or row['schema'] != 'baldr-research-fit-v1'
                   or row['spec']['input_hashes'] != hashes or row['canonical_spec_hash'] != canonical_hash(row['spec'])
                   or row['formal_pit'] is not False or row['promotion_eligible'] is not False for row in rows)):
        raise ValueError('fit receipts mismatch')


def main():
    raw = LOG.read_bytes()
    if hashlib.sha256(raw).hexdigest() != LOG_SHA:
        raise ValueError('log hash mismatch')
    results = [json.loads(line) for line in raw.decode('utf8').splitlines()
               if line.startswith('{') and 'h20_receipt' in line]
    plans = [json.loads(line) for line in REGISTRY.read_text(encoding='utf8').splitlines()]
    plans = [row for row in plans if row['run_id'] == SESSION and row['fit_key'] == 'planned:synthetic-smoke']
    if len(results) != 1 or len(plans) != 1:
        raise ValueError('missing result or plan')
    result, plan = results[0], plans[0]
    hashes = plan['spec']['source_hashes']
    if (result['rc'] != 1 or '1 failed, 40 passed' not in result['stdout']
            or 'ModuleNotFoundError' not in result['stdout'] or result['hashes'] != hashes
            or plan['spec']['synthetic_only'] is not True):
        raise ValueError('unexpected failed test result')
    nested, h20, standalone = result['receipt'], result['h20_receipt'], result['standalone_receipt']
    if (nested['selected_spec'] not in ('hgb', 'lgbm') or h20['selected_spec'] not in ('hgb', 'lgbm')
            or type(h20['inner_folds']) is not int or h20['inner_folds'] < 2):
        raise ValueError('invalid selection receipt')
    nested_keys = {f'inner:{i}:{family}' for i in range(2) for family in ('hgb', 'lgbm')}
    nested_keys.add('outer:' + nested['selected_spec'])
    hgb_keys = {f'inner:{i}:hgb' for i in range(2)} | {'outer:hgb'}
    h20_keys = {f'inner:{i}:{family}' for i in range(h20['inner_folds']) for family in ('hgb', 'lgbm')}
    h20_keys.add('outer:' + h20['selected_spec'])
    groups = ((nested['rows'], SESSION, 'outer-1', nested_keys),
              (nested['hgb_only_rows'], SESSION + '-hgb-only', 'outer-1', hgb_keys),
              (h20['rows'], SESSION + '-h20', 'h20-outer-1', h20_keys),
              (standalone['rows'], SESSION + '-standalone-lgbm', 'standalone', {'lgbm'}))
    rows = []
    for entries, run_id, outer, keys in groups:
        verify_rows(entries, run_id=run_id, outer=outer, fit_keys=keys, hashes=hashes)
        rows.extend(entries)
    if len(rows) != 32:
        raise ValueError('unexpected fit count')
    marker = make_record(run_id=SESSION, fit_key='audit:failed-tests-fits-recovered', spec=plan['spec'],
                         evidence={'retained_log_sha256': LOG_SHA},
                         details={'status': 'test_failed_fit_receipts_recovered', 'synthetic_only': True})
    appended = append_records(REGISTRY, rows + [marker], required_existing=(plan,))
    print(json.dumps({'session': SESSION, 'appended': appended, 'fit_events': len(rows),
                      'fit_count': len(rows) // 2, 'test_status': 'failed', 'log_sha256': LOG_SHA,
                      'synthetic_only': True, 'formal_pit': False, 'promotion_eligible': False}))


if __name__ == '__main__':
    main()
