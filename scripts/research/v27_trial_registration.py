"""V27 遠端訓練事前計畫及已驗報告的 append-only 登錄。"""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from collections import Counter

from ml_module.research_trial_registry import append_records, make_record

TREE_WORKER = "28f671046a6dfc8fad3f6a8c2917bd8d07ba6513cd23e5e44a16c021ab4d4377"
HORIZON_WORKER = "d891072667194f12be11851f95c3d6b93bfbe3349d60a9bc42f393e8f32ddefa"
HORIZON_PENDING_WORKER = "92f1b216bd9b1ea3d2aae3fb99d7b9f471446838f77af752c23943a0c2a86a4d"
HORIZON_LEGACY = "3c1f6a5415bc1a819350218fc23c80db18edfba797f3ec004568a77aeecec525"
HORIZON_WARMUP = "00a7a5b9cd79dc82c7244050ce78ca0eef57b247f5b2f03f00ff5bce8c2f3926"
FOLDS = ("2022", "2023", "2024", "2025")
PROFILES = {"price": [*range(10), *range(22, 26)],
            "flow": [*range(16), *range(22, 26)],
            "quarter": [*range(10), *range(18, 26)],
            "combined": [*range(16), *range(18, 26)],
            "full": [*range(26)]}
HORIZONS = (5, 10, 20, 60, 120, 180, 240, 360)


def plan(files: dict[str, bytes], *, report_only: bool) -> dict[str, dict]:
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in sorted(files.items())}
    worker = hashes.get("worker.py")
    if worker not in ((HORIZON_WORKER, HORIZON_PENDING_WORKER) if report_only else (TREE_WORKER,)):
        raise ValueError("unsupported worker: registration cannot prove fit plan")
    if report_only and hashes.get("legacy.py") not in (HORIZON_LEGACY, HORIZON_WARMUP):
        raise ValueError("unsupported horizon source")
    if not hashes.get("input_license_manifest.json") or not hashes.get("stage2_features.py"):
        raise ValueError("missing source or input manifest")
    common = {"source_hashes": hashes, "worker_sha256": worker}
    result = {}
    if report_only:
        for fold in FOLDS:
            for horizon in HORIZONS:
                for model in ("hgb", "lgbm", "ridge") + (("core",) if horizon >= 120 else ()):
                    key = f"{fold}-H{horizon}:{model}"
                    result[key] = {**common, "family": "v27_horizons", "model": model, "horizon": horizon}
    else:
        for fold in FOLDS:
            for profile, cols in PROFILES.items():
                for model in ("hgb", "lgbm"):
                    key = f"{fold}:{model}_{profile}"
                    result[key] = {**common, "family": "v27_trees", "model": model, "horizon": 20,
                                   "profile": profile, "feature_indices": cols}
    return result


def register_planned(registry: Path, run_id: str, planned: dict[str, dict]) -> int:
    records = [make_record(run_id=run_id, fit_key="planned:" + key, spec=spec,
                           evidence={"plan_source": "pinned_worker_and_inputs"},
                           details={"status": "planned_not_proof_of_fit"})
               for key, spec in sorted(planned.items())]
    return append_records(registry, records)


def verify_planned(registry: Path, run_id: str, planned: dict[str, dict]) -> None:
    """重核持久帳本完整計畫，不將計畫視為擬合證據。"""
    if not planned:
        raise ValueError('empty fit plan')
    required = tuple(make_record(run_id=run_id, fit_key='planned:' + key, spec=spec,
                                 evidence={'plan_source': 'pinned_worker_and_inputs'},
                                 details={'status': 'planned_not_proof_of_fit'})
                     for key, spec in sorted(planned.items()))
    append_records(registry, [], required_existing=required)


def validate_pending(doc: dict) -> None:
    counts, seen = Counter(), set()
    for item in doc['pending']:
        if (set(item) != {'fold', 'horizon', 'model', 'decision', 'entry', 'scheduled_exit', 'symbol', 'rank',
                         'missing_target', 'missing_raw'} or item['fold'] not in FOLDS
                or item['horizon'] not in HORIZONS or not isinstance(item['symbol'], str) or not item['symbol']
                or type(item['rank']) is not int or not 1 <= item['rank'] <= 10
                or type(item['missing_target']) is not bool or type(item['missing_raw']) is not bool
                or not (item['missing_target'] or item['missing_raw'])
                or not item['decision'] < item['entry'] <= item['scheduled_exit']):
            raise ValueError('invalid pending evidence')
        key = (f"{item['fold']}-H{item['horizon']}", item['decision'], item['model'])
        slot = (*key, item['rank'])
        if slot in seen:
            raise ValueError('duplicate pending slot')
        seen.add(slot)
        counts[key] += 1
    expected = {(fold, day, model): item[1] for fold, days in doc['daily'].items()
                for day, models in days.items() for model, item in models.items() if model != 'pool'}
    if set(counts) - set(expected) or any(counts[key] != value for key, value in expected.items()):
        raise ValueError('pending counts do not match reported slots')


def register_completed(registry: Path, run_id: str, planned: dict[str, dict],
                       report_raw: bytes, expected_sha: str, *, report_only: bool) -> int:
    if hashlib.sha256(report_raw).hexdigest() != expected_sha:
        raise ValueError("report hash mismatch")
    doc = json.loads(gzip.decompress(report_raw))
    if doc.get("candidate_only") is not True or doc.get("formal_pit") is not False or doc.get("promotion_eligible") is not False:
        raise ValueError("invalid report governance")
    if report_only and planned and next(iter(planned.values()))['worker_sha256'] == HORIZON_PENDING_WORKER:
        validate_pending(doc)
    completed = {}
    if report_only:
        for key, model, train_rows, last_exit, first in doc["fits"]:
            identity = f"{key}:{model}"
            if identity in completed or last_exit >= first:
                raise ValueError("duplicate fit or overlapping train exit")
            completed[identity] = {"train_rows": train_rows, "latest_train_exit": last_exit, "first": first}
    else:
        if doc.get("profiles") != PROFILES:
            raise ValueError("report feature profiles differ from registered plan")
        for fold, detail in doc["folds"].items():
            if detail["latest_train_exit"] >= detail["first"]:
                raise ValueError("overlapping train exit")
            for name in detail["fits"]:
                completed[f"{fold}:{name}"] = {k: detail[k] for k in ("train_rows", "latest_train_exit", "first")}
    if not completed or not set(completed) <= set(planned):
        raise ValueError("unexpected or empty completed fits")
    records = [make_record(run_id=run_id, fit_key="completed:" + key, spec=planned[key],
                           evidence={"report_sha256": expected_sha}, details={"status": "completed", **detail})
               for key, detail in sorted(completed.items())]
    required = tuple(make_record(run_id=run_id, fit_key='planned:' + key, spec=planned[key],
                                 evidence={'plan_source': 'pinned_worker_and_inputs'},
                                 details={'status': 'planned_not_proof_of_fit'})
                     for key in sorted(completed))
    return append_records(registry, records, required_existing=required)
