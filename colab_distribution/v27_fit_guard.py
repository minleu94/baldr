"""V27 研究 worker 的事前計畫防呆，不是跨系統安全認證。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re


def load_plan(worker_file: str, expected_family: str):
    path_text = os.environ.get('BALDR_V27_PLAN_PATH')
    session = os.environ.get('BALDR_V27_SESSION')
    if not path_text or not session or not re.fullmatch(r'baldr-v27-[0-9a-f]{10}', session):
        raise ValueError('registered fit plan required')
    path = Path(path_text)
    if not path.is_file():
        raise ValueError('registered fit plan missing')
    payload = json.loads(path.read_bytes())
    if (payload.get('schema') != 'baldr.v27.fit-plan.v1'
            or payload.get('session') != session or payload.get('family') != expected_family
            or payload.get('worker_sha256') != hashlib.sha256(Path(worker_file).read_bytes()).hexdigest()
            or payload.get('guard_sha256') != hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
            or payload.get('plan_status') != 'registered_not_proof_of_fit'
            or not re.fullmatch(r'[0-9a-f]{64}', payload.get('registry_plan_sha256', ''))):
        raise ValueError('invalid registered fit plan')
    keys = payload.get('fit_keys')
    folds = ('2022', '2023', '2024', '2025')
    if expected_family == 'v27_trees':
        expected = {f'{fold}:{model}_{profile}' for fold in folds for profile in
                    ('price', 'flow', 'quarter', 'combined', 'full') for model in ('hgb', 'lgbm')}
    elif expected_family == 'v27_horizons':
        expected = {f'{fold}-H{horizon}:{model}' for fold in folds
                    for horizon in (5, 10, 20, 60, 120, 180, 240, 360)
                    for model in ('hgb', 'lgbm', 'ridge') + (('core',) if horizon >= 120 else ())}
    else:
        expected = set()
    if (not isinstance(keys, list) or not expected or len(keys) != len(expected)
            or any(not isinstance(key, str) or not key for key in keys) or set(keys) != expected):
        raise ValueError('invalid registered fit keys')
    return frozenset(keys)


def require_fit(plan, key):
    if key not in plan:
        raise ValueError('fit absent from registered plan')
