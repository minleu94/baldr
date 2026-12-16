"""舊競技場函式庫不得繞過 CLI 執行未登錄擬合。"""
import ast
import importlib
import inspect
from pathlib import Path

import pytest


PACKAGE = 'colab_distribution.baldr_arena'
DIRECTORY = Path(__file__).resolve().parents[1] / 'colab_distribution/baldr_arena'
MODULES = ('arena_offline_skeleton', 'e0_e3_experiment_runner',
           'e0_v2_experiment_runner', 'e0_e3_v7_experiment_runner', 'w_routing_v7_runner')
ENTRIES = (
    ('arena_offline_skeleton', 'DemoLinearRegressionWorkflow.fit_and_predict_fold'),
    ('arena_offline_skeleton', 'DemoThresholdCascadingWorkflow.fit_and_predict_fold'),
    ('arena_offline_skeleton', 'DemoAcceleratedTreeWorkflow.fit_and_predict_fold'),
    ('e0_e3_experiment_runner', '_fit_and_predict_fold'),
    ('e0_v2_experiment_runner', '_fit_and_predict_model'),
    ('e0_e3_v7_experiment_runner', '_fit_and_predict_v7_fold'),
    ('w_routing_v7_runner', '_fit_hgb_regressor'),
    ('w_routing_v7_runner', '_fit_predict_ridge_with_train_median_impute'),
    ('w_routing_v7_runner', '_predict_system_fold'),
)


@pytest.mark.parametrize(('module', 'entry'), ENTRIES)
def test_direct_library_entry_rejects_before_consuming_inputs(module, entry):
    obj = importlib.import_module(f'{PACKAGE}.{module}')
    for part in entry.split('.'):
        obj = getattr(obj, part)
    arguments = {name: None for name, parameter in inspect.signature(obj).parameters.items()
                 if parameter.default is inspect.Parameter.empty}
    with pytest.raises(RuntimeError, match='P0_LEGACY_FIT_BLOCKED'):
        obj(**arguments)


@pytest.mark.parametrize('module', MODULES)
def test_known_fit_calls_are_within_guarded_functions(module):
    tree = ast.parse((DIRECTORY / f'{module}.py').read_text(encoding='utf-8'))
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    found = 0
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in {'fit', 'fit_transform', 'partial_fit', 'fit_predict'}):
            continue
        found += 1
        parent = parents[node]
        while not isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            parent = parents[parent]
        body = parent.body
        offset = int(isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                     and isinstance(body[0].value.value, str))
        assert isinstance(body[offset], ast.ImportFrom)
        assert body[offset].module == 'legacy_fit_guard'
        assert isinstance(body[offset + 1], ast.Expr)
        call = body[offset + 1].value
        assert isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
        assert call.func.id == 'reject_unregistered_legacy_fit'
    assert found > 0
