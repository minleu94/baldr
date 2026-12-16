"""本機舊競技場逐次擬合的隔離帳本接線。"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
from pathlib import Path
import pickle
import re
from typing import Iterator, Mapping

from ml_module.research_trial_registry import append_records, make_record


class ArenaFitRegistrationError(RuntimeError):
    """登錄或讀回失敗時不得繼續擬合或轉為 GPU fallback。"""


class _Scope:
    def __init__(self, path: Path, run_id: str, input_hashes: Mapping[str, str]) -> None:
        if (not isinstance(run_id, str) or not run_id.strip() or not input_hashes
                or any(not isinstance(k, str) or not k.strip() or not isinstance(v, str)
                       or not re.fullmatch(r'[0-9a-f]{64}', v) for k, v in input_hashes.items())):
            raise ValueError('run identity and input digests are required')
        self.path = Path(path)
        self.run_id = run_id
        self.input_hashes = dict(input_hashes)
        self.counter = 0


_scope: ContextVar[_Scope | None] = ContextVar('arena_fit_registration', default=None)


@contextmanager
def registered_arena_run(path: Path, *, run_id: str, input_hashes: Mapping[str, str]) -> Iterator[None]:
    """呼叫端須先凍結執行身分及輸入摘要；不同次執行不可重用身分。"""
    if _scope.get() is not None:
        raise ArenaFitRegistrationError('nested arena registration scope is forbidden')
    token = _scope.set(_Scope(path, run_id, input_hashes))
    try:
        yield
    finally:
        _scope.reset(token)


def registered_fit(model, x, y, *, source_path=None):
    """每次 fit 均先持久化並讀回計畫；終止結果寫入相同帳本。"""
    scope = _scope.get()
    if scope is None:
        raise ArenaFitRegistrationError('P0_UNREGISTERED_FIT_BLOCKED: arena registration required')
    scope.counter += 1
    key = f'arena-fit-{scope.counter:06d}'
    try:
        source_path = Path(source_path) if source_path is not None else Path(__file__).with_name('arena_offline_skeleton.py')
        spec = {
            'model_class': f'{type(model).__module__}.{type(model).__qualname__}',
            'model_parameters_repr': repr(model.get_params(deep=True)),
            'training_data_sha256': hashlib.sha256(pickle.dumps((x, y), protocol=4)).hexdigest(),
            'source_sha256': hashlib.sha256(source_path.read_bytes()).hexdigest(),
            'input_hashes': scope.input_hashes,
        }
        evidence = {'source_digests': scope.input_hashes, 'source_digests_are_claims': True}
        planned = make_record(run_id=scope.run_id, fit_key=f'{key}:planned', spec=spec,
                              evidence=evidence, details={'status': 'planned'})
        if append_records(scope.path, [planned]) != 1:
            raise ValueError('run identity or fit key already exists')
        append_records(scope.path, [], required_existing=(planned,))
    except Exception as exc:
        raise ArenaFitRegistrationError('arena fit plan could not be persisted and verified') from exc
    try:
        result = model.fit(x, y)
    except Exception:
        status = 'fit_failed'
        try:
            terminal = make_record(run_id=scope.run_id, fit_key=f'{key}:{status}', spec=spec,
                                   evidence=evidence, details={'status': status})
            if append_records(scope.path, [terminal], required_existing=(planned,)) != 1:
                raise ValueError('duplicate terminal event')
        except Exception as exc:
            raise ArenaFitRegistrationError('failed fit could not be recorded') from exc
        raise
    try:
        terminal = make_record(run_id=scope.run_id, fit_key=f'{key}:fit_succeeded', spec=spec,
                               evidence=evidence, details={'status': 'fit_succeeded'})
        if append_records(scope.path, [terminal], required_existing=(planned,)) != 1:
            raise ValueError('duplicate terminal event')
    except Exception as exc:
        raise ArenaFitRegistrationError('successful fit could not be recorded') from exc
    return result
