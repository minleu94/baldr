"""Static inventory of fit call sites; classification requires separate review."""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCOPES = ('colab_distribution', 'ml_module', 'scripts/research')


def scan_file(path: Path, root: Path) -> dict:
    raw = path.read_bytes()
    tree = ast.parse(raw, filename=str(path))
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if isinstance(function, ast.Attribute) and function.attr == 'fit':
            kind = 'attribute_fit'
        elif isinstance(function, ast.Name) and function.id == 'fit':
            kind = 'direct_fit'
        else:
            continue
        calls.append({'line': node.lineno, 'column': node.col_offset, 'kind': kind,
                      'expression': ast.unparse(function)})
    return {'path': path.relative_to(root).as_posix(), 'sha256': hashlib.sha256(raw).hexdigest(),
            'calls': sorted(calls, key=lambda item: (item['line'], item['column']))}


def inventory(root: Path, scopes=SCOPES) -> dict:
    files, errors, scanned = [], [], 0
    for scope in scopes:
        base = root / scope
        if not base.is_dir():
            raise ValueError('missing inventory scope')
        for path in sorted(base.rglob('*.py')):
            if any(part == '__pycache__' for part in path.parts):
                continue
            scanned += 1
            try:
                item = scan_file(path, root)
            except (OSError, SyntaxError, UnicodeError) as exc:
                errors.append({'path': path.relative_to(root).as_posix(), 'error': type(exc).__name__})
                continue
            if item['calls']:
                files.append(item)
    return {'schema': 'baldr.static_fit_inventory.v1', 'scopes': list(scopes), 'scanned_files': scanned,
            'files_with_calls': len(files), 'call_sites': sum(len(item['calls']) for item in files),
            'files': files, 'errors': errors, 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False,
            'limitations': ['static fit calls may not be model training',
                            'dynamic calls, aliases, native code and archived output are not covered',
                            'call sites alone do not establish registry enforcement']}


def main():
    result = inventory(ROOT)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if result['errors']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
