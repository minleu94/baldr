"""Direct module lookup must retain live-code custody and fallback behavior."""
from pathlib import Path
import sys
import types

from data_module import portfolio_ml_direct_module_custody as custody
from data_module import portfolio_ml_direct_numeric_store as direct


def test_index_matches_linear_lookup_and_detects_module_changes(tmp_path, monkeypatch):
    source = tmp_path / 'sample.py'
    source.write_text('VALUE = 1\n', encoding='utf-8')
    first = types.ModuleType('direct_index_first')
    first.__file__ = str(source)
    duplicate = types.ModuleType('direct_index_duplicate')
    duplicate.__file__ = str(source)
    monkeypatch.setitem(sys.modules, first.__name__, first)
    monkeypatch.setitem(sys.modules, duplicate.__name__, duplicate)

    snapshot, index = custody._loaded_module_index()
    assert index[source.resolve()] is first
    assert custody._loaded_module_for_path(source) is first
    assert custody._loaded_module_snapshot_matches(snapshot, index)

    duplicate.__file__ = str(tmp_path / 'changed.py')
    assert not custody._loaded_module_snapshot_matches(snapshot, index)
    duplicate.__file__ = str(source)
    assert custody._loaded_module_snapshot_matches(snapshot, index)
    new_module = types.ModuleType('direct_index_new')
    new_module.__file__ = str(source)
    monkeypatch.setitem(sys.modules, new_module.__name__, new_module)
    assert not custody._loaded_module_snapshot_matches(snapshot, index)


def test_index_agrees_with_original_lookup_for_all_direct_dependencies():
    snapshot, index = custody._loaded_module_index()
    root = Path(direct.__file__).resolve().parents[1]
    for relative in direct._DIRECT_COMPUTATION_DEPENDENCY_RELATIVE_PATHS:
        path = (root / relative).resolve()
        assert index.get(path) is custody._loaded_module_for_path(path)
    assert custody._loaded_module_snapshot_matches(snapshot, index)


def test_changed_resolved_module_paths_invalidate_snapshot(monkeypatch):
    snapshot, index = custody._loaded_module_index()
    monkeypatch.setattr(custody, '_index_snapshot', lambda _snapshot: {})
    assert not custody._loaded_module_snapshot_matches(snapshot, index)


def test_changed_module_snapshot_falls_back_to_original_scan(monkeypatch):
    path = 'data_module/portfolio_ml_direct_numeric_store.py'
    seen = []
    monkeypatch.setattr(direct, '_DIRECT_COMPUTATION_DEPENDENCY_RELATIVE_PATHS', (path,))
    monkeypatch.setattr(direct, '_loaded_module_index', lambda: ('snapshot', {}))
    monkeypatch.setattr(direct, '_loaded_module_snapshot_matches', lambda _snapshot, _index: False)

    def fake_identity(relative, resolved, *, module_lookup=None):
        seen.append(module_lookup)
        assert resolved == Path(direct.__file__).resolve()
        return {'path': relative}

    monkeypatch.setattr(direct, '_direct_dependency_file_identity', fake_identity)
    payload = direct._direct_computation_dependency_payload()
    assert payload['files'] == [{'path': path}]
    assert seen == [{}, None]


def test_real_module_change_during_source_capture_rechecks_loaded_code(tmp_path, monkeypatch):
    import pytest

    source = tmp_path / 'dependency.py'
    source.write_text('def compute():\n    return 1\n', encoding='utf-8')
    original = types.ModuleType('direct_capture_original')
    original.__file__ = str(source)
    exec(compile(source.read_text(encoding='utf-8'), str(source), 'exec'), original.__dict__)
    monkeypatch.setitem(sys.modules, original.__name__, original)

    replacement = types.ModuleType('direct_capture_replacement')
    replacement.__file__ = str(source)
    exec(compile('def compute():\n    return 2\n', str(source), 'exec'), replacement.__dict__)

    monkeypatch.setattr(direct, '__file__', str(tmp_path / 'data_module' / 'direct.py'))
    monkeypatch.setattr(direct, '_DIRECT_COMPUTATION_DEPENDENCY_RELATIVE_PATHS', ('dependency.py',))
    real_identity = direct._direct_dependency_file_identity
    calls = []

    def change_loaded_module_after_first_read(relative, resolved, *, module_lookup=None):
        calls.append(module_lookup is None)
        result = real_identity(relative, resolved, module_lookup=module_lookup)
        if len(calls) == 1:
            monkeypatch.setattr(original, '__file__', str(tmp_path / 'no-longer-loaded.py'))
            monkeypatch.setitem(sys.modules, replacement.__name__, replacement)
        return result

    monkeypatch.setattr(direct, '_direct_dependency_file_identity', change_loaded_module_after_first_read)
    with pytest.raises(RuntimeError, match='code_match=False'):
        direct._direct_computation_dependency_payload()
    assert calls == [False, True]
