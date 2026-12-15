import hashlib
import ast
from pathlib import Path

from scripts.research.run_colab_high240_coverage import OLD_SHA, WORKER, historical_240_source


def test_frozen_old_source_is_reconstructible_and_worker_compiles():
    current = historical_240_source(Path('ml_module/research_causal_price_features.py').read_bytes())
    assert current.count(b'if n >= 240:') == 1
    old = current.replace(b'if n >= 240:', b'if n >= 61:', 1)
    assert hashlib.sha256(old).hexdigest() == OLD_SHA
    compile(WORKER, 'coverage_worker.py', 'exec')
    tree = ast.parse(WORKER)
    child = next(node.value.value for node in tree.body if isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name) and target.id == 'child' for target in node.targets))
    compile(child, 'coverage_child.py', 'exec')
