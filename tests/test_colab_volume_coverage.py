import ast

from scripts.research.run_colab_volume_coverage import WORKER


def test_embedded_coverage_programs_compile():
    compile(WORKER, 'volume_worker.py', 'exec')
    tree = ast.parse(WORKER)
    child = next(node.value.value for node in tree.body if isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name) and target.id == 'child' for target in node.targets))
    compile(child, 'volume_child.py', 'exec')
