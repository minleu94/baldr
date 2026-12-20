"""將巢狀研究擬合事件寫入隔離 append-only 試驗帳本。"""
from __future__ import annotations

from pathlib import Path
import re
from threading import Lock
from typing import Mapping

from ml_module.research_trial_registry import append_records, make_record


class NestedFitRegistrar:
    """每次執行及外折須有獨立識別；中斷後不得用相同識別重啟擬合。"""

    def __init__(self, registry: Path, *, run_id: str, outer_id: str, input_hashes: Mapping[str, str]):
        if (not isinstance(run_id, str) or not run_id.strip() or not isinstance(outer_id, str)
                or not outer_id.strip() or not input_hashes
                or any(not isinstance(k, str) or not k.strip() or not isinstance(v, str)
                       or not re.fullmatch(r'[0-9a-f]{64}', v) for k, v in input_hashes.items())):
            raise ValueError('missing run identity or input digests')
        self.registry = registry
        self.run_id = run_id
        self.outer_id = outer_id
        self.input_hashes = dict(input_hashes)
        self.pending: dict[str, dict] = {}
        self.claimed: set[str] = set()
        self._claim_lock = Lock()

    def __call__(self, event: dict) -> bool:
        required = {'fit_key', 'model_spec_sha256', 'test_start', 'test_end', 'training_cutoff', 'train_rows',
                    'status', 'selection_metric', 'feature_names', 'top_n', 'mode', 'stress'}
        if (set(event) != required or not isinstance(event['fit_key'], str) or not event['fit_key'].strip()
                or not isinstance(event['model_spec_sha256'], str)
                or not re.fullmatch(r'[0-9a-f]{64}', event['model_spec_sha256'])
                or type(event['train_rows']) is not int or event['train_rows'] < 1
                or not isinstance(event['feature_names'], list) or not event['feature_names']
                or any(not isinstance(name, str) or not name.strip() for name in event['feature_names'])
                or len(set(event['feature_names'])) != len(event['feature_names'])
                or event['selection_metric'] not in ('mean_squared_error', 'top_n_mean_target')
                or (event['selection_metric'] == 'mean_squared_error' and event['top_n'] is not None)
                or (event['selection_metric'] == 'top_n_mean_target'
                    and (type(event['top_n']) is not int or event['top_n'] < 1))
                or event['mode'] not in ('main', 'proxy_sensitivity')
                or event['stress'] not in (None, 'loss_50_pct', 'loss_85_pct', 'loss_100_pct')
                or (event['stress'] is not None and event['mode'] != 'proxy_sensitivity')
                or event['status'] not in ('planned', 'fit_succeeded', 'fit_failed')):
            raise ValueError('invalid nested fit event')
        key, status = event['fit_key'], event['status']
        spec = {name: value for name, value in event.items() if name != 'status'}
        spec['outer_id'] = self.outer_id
        spec['input_hashes'] = self.input_hashes
        if status != 'planned' and self.pending.get(key) != spec:
            raise ValueError('terminal event has no matching plan in this process')
        if status == 'planned' and key in self.pending:
            raise ValueError('fit already planned in this process')
        record = make_record(run_id=self.run_id, fit_key=f'{self.outer_id}:{status}:{key}', spec=spec,
                             evidence={'source_digests': self.input_hashes},
                             details={'status': status, 'source_digests_are_claims': True})
        if append_records(self.registry, [record]) != 1:
            raise ValueError('fit event already exists; use a new run identity')
        if status == 'planned':
            self.pending[key] = spec
        else:
            del self.pending[key]
        return True

    def require_planned(self, event: dict) -> None:
        """擬合前重讀持久帳本，確認本程序與持久計畫內容一致。"""
        if not isinstance(event, dict) or event.get('status') != 'planned':
            raise ValueError('planned fit event required')
        key = event.get('fit_key')
        spec = {name: value for name, value in event.items() if name != 'status'}
        spec['outer_id'] = self.outer_id
        spec['input_hashes'] = self.input_hashes
        if self.pending.get(key) != spec:
            raise ValueError('matching planned fit required')
        record = make_record(run_id=self.run_id, fit_key=f'{self.outer_id}:planned:{key}', spec=spec,
                             evidence={'source_digests': self.input_hashes},
                             details={'status': 'planned', 'source_digests_are_claims': True})
        with self._claim_lock:
            if key in self.claimed:
                raise ValueError('planned fit already claimed')
            append_records(self.registry, [], required_existing=(record,))
            self.claimed.add(key)
