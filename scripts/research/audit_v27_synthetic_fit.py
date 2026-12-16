"""唯讀核驗 V27 合成擬合的報告、來源、計畫及完成記錄。"""
import argparse
import gzip
import hashlib
import json
import re

from ml_module.research_trial_registry import canonical_hash
from scripts.research.run_colab_incremental import ROOT, REGISTRY


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--session', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'baldr-v27-[0-9a-f]{10}', args.session):
        raise ValueError('invalid session')
    folder = ROOT / 'output/tasks/p0-ml-research-20261215/v27_synthetic_reports' / args.session
    receipt = json.loads((folder / 'receipt.json').read_bytes())
    if (receipt.get('schema') != 'baldr.v27.synthetic-receipt.v1'
            or receipt.get('session') != args.session or receipt.get('synthetic_only') is not True
            or set(receipt.get('source_hashes', {})) !=
            {'worker.py', 'v27_fit_guard.py', 'stage2_features.py', 'input_license_manifest.json'}):
        raise ValueError('invalid synthetic receipt')
    for name, expected in receipt['source_hashes'].items():
        if sha((folder / name).read_bytes()) != expected:
            raise ValueError('saved source hash mismatch')
    raw = (folder / 'report.json.gz').read_bytes()
    if sha(raw) != receipt['report_sha256']:
        raise ValueError('saved report hash mismatch')
    report = json.loads(gzip.decompress(raw))
    fits = {f"{fold}:{name}" for fold, detail in report['folds'].items() for name in detail['fits']}
    if (set(report['folds']) != {'2022'} or len(fits) != 10
            or report.get('candidate_only') is not True or report.get('formal_pit') is not False
            or report.get('promotion_eligible') is not False):
        raise ValueError('invalid synthetic report')
    raw_registry = REGISTRY.read_bytes()
    if raw_registry and not raw_registry.endswith(b'\n'):
        raise ValueError('incomplete registry')
    rows = [json.loads(line) for line in raw_registry.splitlines()]
    rows = [row for row in rows if row.get('run_id') == args.session]
    keys = [row['fit_key'] for row in rows]
    if len(set(keys)) != len(keys):
        raise ValueError('duplicate session key')
    planned = {row['fit_key'].removeprefix('planned:'): row['spec'] for row in rows
               if row['fit_key'].startswith('planned:')}
    completed = {row['fit_key'].removeprefix('completed:'): row for row in rows
                 if row['fit_key'].startswith('completed:')}
    if (len(planned) != 40 or set(completed) != fits or len(rows) != 50
            or receipt['planned'] != 40 or receipt['reported_fits'] != 10
            or canonical_hash(planned) != receipt['plan_sha256']):
        raise ValueError('plan or completion mismatch')
    for row in rows:
        if (row.get('schema') != 'baldr-research-fit-v1'
                or row.get('formal_pit') is not False or row.get('promotion_eligible') is not False
                or row['spec'].get('synthetic_only') is not True
                or row['canonical_spec_hash'] != canonical_hash(row['spec'])):
            raise ValueError('invalid synthetic registry record')
    for key, row in completed.items():
        if (row['spec'] != planned[key] or row['spec'].get('synthetic_only') is not True
                or row['canonical_spec_hash'] != canonical_hash(row['spec'])
                or row['evidence'].get('report_sha256') != receipt['report_sha256']):
            raise ValueError('completed fit evidence mismatch')
    print(json.dumps({'session': args.session, 'planned': 40, 'completed': len(completed),
                      'report_sha256': receipt['report_sha256'], 'synthetic_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitation': '合成資料不能作為模型績效或正式晉級證據'}, ensure_ascii=True))


if __name__ == '__main__':
    main()
