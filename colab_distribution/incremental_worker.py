"""Colab 端的隔離增量研究。只接受去識別、整數分的開收盤價。"""
from __future__ import annotations

import gzip
import hashlib
import json
import platform
import re
import uuid
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def persist(path, raw):
    """在同一目錄發布完整物件，部分寫入永遠不作為 checkpoint。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("immutable_object_conflict")
        return
    tmp = path.with_name(uuid.uuid4().hex + ".partial")
    tmp.write_bytes(raw)
    tmp.replace(path)


def load(path):
    obj = json.loads(path.read_bytes())
    if sha(encode(obj["body"])) != obj["sha256"]:
        raise ValueError("checkpoint_hash")
    return obj["body"]


def save(path, obj):
    persist(path, encode({"body": obj, "sha256": sha(encode(obj))}))


def rounded(n, d):
    return int((Decimal(n) / d).to_integral_value(rounding=ROUND_HALF_UP))


def returns(blob):
    rows = json.loads(gzip.decompress(blob))
    result = {}
    for key, opening, closing in rows:
        if (not re.fullmatch("[a-f0-9]{32}", key) or key in result
                or any(type(x) is not int or x <= 0 for x in (opening, closing))):
            raise ValueError("invalid_price_projection")
        result[key] = rounded((closing - opening) * 10000, opening)
    if not result:
        raise ValueError("empty_projection")
    return result


def fit(stats, *, planned_path=None):
    """單特徵 Ridge；先讀回並單次認領已持久化的遠端擬合計畫。"""
    if planned_path is None:
        raise ValueError('incremental_fit_plan_required')
    planned_path = Path(planned_path)
    planned = json.loads(planned_path.read_bytes())
    spec = planned.get('spec', {})
    if (planned_path.name != 'planned.json' or planned.get('status') != 'planned'
            or not re.fullmatch('[a-f0-9]{32}', planned.get('attempt', ''))
            or planned_path.parent.name != planned['attempt']
            or spec.get('family') != 'incremental_ridge_closed_form'
            or spec.get('stats_sha256') != sha(encode(stats))):
        raise ValueError('incremental_fit_plan_mismatch')
    # exclusive create 保留已認領但中斷的未知狀態，不可用同計畫重做。
    with (planned_path.parent / 'claimed.json').open('xb') as claim:
        claim.write(encode({'attempt': planned['attempt'], 'plan_sha256': sha(encode(planned))}))
    n, sx, sy, xx, xy = stats
    den = n * (xx + 10000) - sx * sx
    num = n * xy - sx * sy
    return [n * num, sy * den - sx * num, n * den]


def step(state, current, minimum, fit_callback=None):
    # 前一日的預測已鎖定。先結算，再由截至前一日已成熟的樣本擬合，隔離當日標籤。
    past, stats = state["last"], state["stats"]
    keys = past.keys() & current.keys()
    if past and not keys:
        raise ValueError("no_matched_labels")
    if state["pred"]:
        state["oof_days"] += 1
        state["missing"] += len(past) - len(keys)
        for k in keys:
            state["errors"] += abs(current[k] - state["pred"][k])
            state["paired"] += 1
    if state['mature'] >= minimum and not callable(fit_callback):
        raise ValueError('incremental_fit_plan_required')
    model = fit_callback(stats) if state["mature"] >= minimum else None
    state["pred"] = {}
    if model:
        a, b, d = model
        state["pred"] = {k: rounded(a * x + b, d) for k, x in current.items()}
    state["model"] = model
    state["fit_days"] = state["mature"]
    state["fit_rows"] = stats[0]
    if keys:
        state["mature"] += 1
        for k in keys:
            x, y = past[k], current[k]
            for i, value in enumerate((1, x, y, x*x, x*y)):
                stats[i] += value
    state["last"] = current


def chain_ids(plan, version):
    prefix = sha(encode([plan["policy"], plan["minimum"], version]))
    result = []
    for item in plan["items"]:
        prefix = sha(encode([prefix, item]))
        result.append(prefix)
    return result


def run(root, plan, action, payloads, resume=None):
    """以來源分片與程式版本建立前綴鏈，修訂只重算受影響的尾段。"""
    items = plan["items"]
    ids = [key for day, key in items]
    if (not ids or any(not re.fullmatch("[a-f0-9]{64}", key) for key in ids)
            or [day for day, key in items] != sorted(set(day for day, key in items))
            or len(set(ids)) != len(ids) or plan["minimum"] < 3):
        raise ValueError("invalid_plan")
    root = Path(root)
    blobs = root / "shards"
    version = platform.python_version()
    chain = [root / "checkpoints" / h for h in chain_ids(plan, version)]
    prefix = chain[-1].name
    anchor = -1
    if resume:
        anchor = next((i for i, p in enumerate(chain) if p.name == resume["prefix"]), -1)
        if anchor < 0:
            raise ValueError("resume_version_or_prefix_mismatch")
    if action == "probe":
        last = next((i for i in reversed(range(len(chain))) if chain[i].exists()), -1)
        begin = anchor if anchor > last else last + 1
        return {"missing": [key for key in ids[begin:] if not (blobs / key).is_file()
                            or not (blobs / (key + ".sha256")).is_file()]}
    if action == "put":
        for key, data in payloads.items():
            if key not in ids:
                raise ValueError("unexpected_shard")
            returns(data)
            persist(blobs / key, data)
            persist(blobs / (key + ".sha256"), sha(data).encode())
        return {"accepted": sorted(payloads)}
    if action != "train":
        raise ValueError("unknown_action")
    state = dict(stats=[0]*5, mature=0, last={}, pred={}, oof_days=0, paired=0, errors=0,
                 missing=0, model=None, fit_days=0, fit_rows=0)
    start = 0
    for i in reversed(range(len(chain))):
        if chain[i].exists():
            state = load(chain[i])
            if state["prefix"] != chain[i].name:
                raise ValueError("checkpoint_identity")
            start = i + 1
            break
    if resume and anchor >= start:
        # 新 VM 只重讀交界日，還原前一日已鎖定預測；不重新估計舊模型。
        state = dict(resume, stats=list(resume["stats"]))
        data = (blobs / ids[anchor]).read_bytes()
        if sha(data) != state["anchor_sha256"]:
            raise ValueError("resume_anchor_hash")
        state["last"] = returns(data)
        state["pred"] = {}
        if state["model"]:
            a, b, d = state["model"]
            state["pred"] = {k: rounded(a*x+b, d) for k, x in state["last"].items()}
        start = anchor + 1
    fit_events = []
    for i in range(start, len(items)):
        path = blobs / ids[i]
        data = path.read_bytes()
        if sha(data) != path.with_name(ids[i]+".sha256").read_text():
            raise ValueError("shard_hash")
        def registered_fit(stats):
            attempt = uuid.uuid4().hex
            spec = {"family": "incremental_ridge_closed_form", "chain_prefix": chain[i].name,
                    "policy": plan["policy"], "decision_day": items[i][0],
                    "minimum": plan["minimum"], "stats_sha256": sha(encode(stats)),
                    "fit_rows": stats[0], "mature_days": state["mature"], "python": version}
            event_dir = root / "fit_events" / attempt
            planned = {"attempt": attempt, "status": "planned", "spec": spec}
            persist(event_dir / "planned.json", encode(planned))
            try:
                model = fit(stats, planned_path=event_dir / 'planned.json')
            except Exception:
                persist(event_dir / "fit_failed.json", encode({"attempt": attempt, "status": "fit_failed", "spec": spec}))
                raise
            completed = {"attempt": attempt, "status": "fit_succeeded", "spec": spec,
                         "model_sha256": sha(encode(model))}
            persist(event_dir / "fit_succeeded.json", encode(completed))
            fit_events.extend([planned, completed])
            return model
        step(state, returns(data), plan["minimum"], registered_fit)
        state["anchor_sha256"] = sha(data)
        state["prefix"] = chain[i].name
        save(chain[i], state)
    report = {k: state[k] for k in ("mature", "fit_days", "fit_rows", "model", "paired", "missing", "oof_days")}
    report.update(run_id=prefix, plan_sha256=sha(encode(plan)), python=platform.python_version(),
                  candidate_only=True, formal_pit=False, promotion_eligible=False,
                  status="research_only" if state["model"] else "insufficient_mature_days",
                  mae_bp=rounded(state["errors"], state["paired"]) if state["paired"] else None,
                  prediction_hash=sha(encode(state["pred"])))
    report["resume"] = {k: v for k, v in state.items() if k not in {"last", "pred"}}
    save(root / "results" / prefix, report)
    return dict(report, processed_days=len(items)-start, reused_days=start, fit_events=fit_events)
