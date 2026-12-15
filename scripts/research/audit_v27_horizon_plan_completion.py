"""以固定報告核對多天期擬合計畫；不把計畫或空窗視為實際擬合。"""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from scripts.research.audit_v27_trial_lifecycle import REGISTRY, audit

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / 'output/tasks/colab-horizons-20261214/evidence/p0-repaired-20261215-r2'
REPORT_SHA = '23ec916c3eb8085cd9b51934b5f31724277608135c63a15175e66bbe94e03d57'
RUN_ID = 'baldr-v27-64000de66c'


def classify(raw_registry: bytes, report_raw: bytes, *, expected_sha: str, run_id: str) -> dict:
    if hashlib.sha256(report_raw).hexdigest() != expected_sha:
        raise ValueError('報告雜湊不符')
    lifecycle = audit(raw_registry)
    runs = [item for item in lifecycle['runs'] if item['run_id'] == run_id and item['family'] == 'v27_horizons']
    if len(runs) != 1:
        raise ValueError('缺少唯一多天期工作階段')
    run = runs[0]
    if run['spec_mismatch'] or run['completed_without_plan']:
        raise ValueError('擬合計畫與完成規格不一致')
    report = json.loads(gzip.decompress(report_raw))
    if (report.get('candidate_only') is not True or report.get('formal_pit') is not False
            or report.get('promotion_eligible') is not False):
        raise ValueError('報告研究範圍不符')
    fits = [f'{key}:{model}' for key, model, _, _, _ in report['fits']]
    if len(set(fits)) != len(fits) or len(fits) != run['completed']:
        raise ValueError('報告完成筆數不符')
    rows = [json.loads(line) for line in raw_registry.splitlines()]
    completed = {row['fit_key'].removeprefix('completed:') for row in rows
                 if row['run_id'] == run_id and row['fit_key'].startswith('completed:')}
    if set(fits) != completed:
        raise ValueError('報告與帳本完成識別不符')
    reasons = Counter()
    items = []
    for fit in run['planned_without_completion']:
        window, model = fit.rsplit(':', 1)
        summary = report['summary'].get(window)
        if not isinstance(summary, dict) or type(summary.get('days')) is not int or summary['days'] < 0:
            raise ValueError('缺少有效窗口統計')
        reason = 'report_zero_mature_windows' if summary['days'] == 0 else 'completion_unknown'
        reasons[reason] += 1
        items.append({'fit': fit, 'report_mature_windows': summary['days'], 'reason': reason})
    return {'run_id': run_id, 'report_sha256': expected_sha, 'registry_sha256': lifecycle['registry_sha256'],
            'planned': run['planned'], 'completed_in_report_and_registry': run['completed'],
            'planned_without_completion': items, 'reason_counts': dict(reasons),
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': '空窗口只是報告及固定程式的狀態，並非獨立證明該擬合未發生；不等於 DSR 獨立試驗數。'}


def main():
    hashes = json.loads((FOLDER / 'hashes.json').read_text(encoding='utf8'))
    if hashes['outputs']['report.json.gz'] != REPORT_SHA:
        raise ValueError('傳輸收據雜湊不符')
    print(json.dumps(classify(REGISTRY.read_bytes(), (FOLDER / 'report.json.gz').read_bytes(),
                              expected_sha=REPORT_SHA, run_id=RUN_ID), ensure_ascii=False))


if __name__ == '__main__':
    main()
