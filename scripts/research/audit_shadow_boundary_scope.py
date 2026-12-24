"""整理 ML shadow 邊界原始違例，不放寬規則或推斷可達性。"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess

from ml_module.shadow_boundary_guard import MLShadowBoundaryGuard

ROOT = Path(__file__).resolve().parents[2]
TARGETS = ('owner_research_allocation_teacher', 'owner_research_training_fit')


def main():
    report = MLShadowBoundaryGuard(ROOT).inspect()
    categories = Counter()
    files = Counter()
    bindings = Counter()
    for item in report.violations:
        kind, relative, *rest = item.split(':')
        relative = relative.replace('\\', '/')
        categories[kind] += 1
        files[relative] += 1
        bindings[':'.join(rest)] += 1
    references = {}
    for target in TARGETS:
        process = subprocess.run(['rg', '-l', '-F', target, 'app_module', 'ui_qt', 'scripts', '-g', '*.py'],
                                 cwd=ROOT, capture_output=True, text=True, encoding='utf8')
        if process.returncode not in (0, 1):
            raise RuntimeError('reference scan failed')
        # 本稽核腳本會自述名稱，排除自身，不把無命中解讀成運行時不可達。
        references[target] = [line.replace('\\', '/') for line in process.stdout.splitlines()
                              if line.replace('\\', '/') not in {'scripts/research/audit_shadow_boundary_scope.py', f'scripts/research/{target}.py'}]
    hashes = {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in sorted(files)}
    print(json.dumps({'inspected_files': report.inspected_files, 'violations': len(report.violations),
                      'categories': dict(categories), 'files': dict(files), 'bindings': dict(bindings),
                      'source_sha256': hashes, 'target_reference_files': references,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['文字搜尋不是動態可達性或正式決策隔離證明',
                                      '獨立研究入口位於 scripts/research，掃描範圍見 guard',
                                      '真實資料資格與晉升須另審']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
