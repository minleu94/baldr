"""V27 雲端實驗的日級配對讀回。只核對模型雜湊，不反序列化。"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from colab_distribution.v27_tree_worker import FLAGS, FOLDS, SEED
from scripts.research.run_v27_trees import STAGE, MANIFEST, SOURCES, ROOT

PROFILES = ("price", "flow", "quarter", "combined", "full")
NAMES = [k+"_"+p for k in ("hgb", "lgbm") for p in PROFILES]
HISTORICAL_WARMUP_FEATURES = "d0f01ce9683c83d50043c01df980e241311f9f4e0a77150aa908dc26b3075506"
HISTORICAL_TREE_WORKER = "28f671046a6dfc8fad3f6a8c2917bd8d07ba6513cd23e5e44a16c021ab4d4377"


def paired(values):
    """循環移動區塊重抽。保留缺值日的位置以維持時間間距。"""
    x = np.array(values, dtype=float)
    if not np.isfinite(x).any():
        return None
    rng = np.random.default_rng(SEED)
    idx = rng.integers(0, len(x), size=(2000, (len(x)+20)//21, 1))
    idx = ((idx + np.arange(21)) % len(x)).reshape(2000, -1)[:, :len(x)]
    sims = np.nanmean(x[idx], axis=1)
    return [round(float(v), 6) for v in (np.nanmean(x), *np.nanquantile(sims, [.025, .975]))]


def summarise(folds):
    daily = {name: {} for name in NAMES}
    for fold in folds:
        if fold["latest_train_exit"] >= fold["first"] or set(fold["fits"]) != set(NAMES):
            raise ValueError("purge_or_profile")
        for name in NAMES:
            rows = fold["fits"][name]["daily"]
            if (len(rows) != fold["days"] or daily[name].keys() & rows.keys()
                    or any(len(set(r["top"])) != 10 or (r["top_bp"] is None) != bool(r["missing"])
                           for r in rows.values())):
                raise ValueError("incomplete_daily")
            daily[name].update(rows)
    dates = sorted(daily[NAMES[0]])
    if not all(sorted(d) == dates for d in daily.values()):
        raise ValueError("misaligned_days")
    complete = [d for d in dates if all(rows[d]["top_bp"] is not None for rows in daily.values())]
    defined = [d for d in dates if all(rows[d]["ic"] is not None for rows in daily.values())]
    if not complete or not defined:
        raise ValueError("no_common_dates")
    metrics = {}
    for name, rows in daily.items():
        metrics[name] = {
            "ic": round(np.mean([rows[d]["ic"] for d in defined]), 6),
            "top_bp": round(np.mean([rows[d]["top_bp"] for d in complete]), 2),
            "vs_pool_bp": round(np.mean([rows[d]["top_bp"]-rows[d]["pool_bp"] for d in complete]), 2),
            "missing": sum(r["missing"] for r in rows.values()),
        }
    contrasts = {}
    pairs = [("lgbm_"+p, "hgb_"+p) for p in PROFILES]
    pairs.extend((k+"_"+p, k+"_"+base) for k in ("hgb", "lgbm")
                 for p, base in (("flow","price"), ("quarter","price"), ("combined","price"),
                                 ("combined","flow"), ("combined","quarter"), ("full","combined")))
    for a, b in pairs:
        contrasts[a+"-"+b] = {
            metric: paired([daily[a][d][metric]-daily[b][d][metric] if d in keep else np.nan
                            for d in dates])
            for metric, keep in (("ic", set(defined)), ("top_bp", set(complete)))}
    return dict(days=len(dates), ic_days=len(defined), top_days=len(complete),
                metrics=metrics, contrasts=contrasts)


def audit(folder, *, adjusted=False, warmup=False):
    pins = json.loads((folder/"hashes.json").read_bytes())
    raw = (STAGE/"preflight/input_license_manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != MANIFEST:
        raise ValueError("manifest")
    inputs = {Path(i["path"]).name:i["sha256"] for i in json.loads(raw)["inputs"]}
    worker = ROOT/"colab_distribution/v27_tree_worker.py"
    current_worker = hashlib.sha256(worker.read_bytes()).hexdigest()
    recorded_worker = pins['inputs'].get('worker.py')
    from scripts.research.v27_trial_registration import TREE_WORKER, GUARD_SHA
    if recorded_worker not in (HISTORICAL_TREE_WORKER, TREE_WORKER):
        raise ValueError('worker_source_pin')
    expected = {"data/"+k:v for k,v in inputs.items()}
    expected.update(SOURCES, **{"worker.py":recorded_worker,
                               "input_license_manifest.json":MANIFEST})
    if recorded_worker != HISTORICAL_TREE_WORKER:
        if current_worker != TREE_WORKER:
            raise ValueError('current_worker_source_pin')
        if hashlib.sha256((ROOT/'colab_distribution/v27_fit_guard.py').read_bytes()).hexdigest() != GUARD_SHA:
            raise ValueError('guard_source_pin')
        expected['v27_fit_guard.py'] = GUARD_SHA
    if adjusted or warmup:
        if warmup:
            from scripts.research.v27_warmup_source import transform
            current = hashlib.sha256((ROOT/"ml_module/research_causal_price_features.py").read_bytes()).hexdigest()
            recorded = pins["inputs"].get("research_causal_price_features.py")
            if recorded not in (HISTORICAL_WARMUP_FEATURES, current):
                raise ValueError("warmup_feature_source_pin")
            expected["research_causal_price_features.py"] = recorded
        else:
            from scripts.research.v27_adjusted_source import transform
        source = (STAGE/"src/stage2_features.py").read_bytes()
        converted = transform(source, legacy_volume=recorded == HISTORICAL_WARMUP_FEATURES) if warmup else transform(source)
        expected["stage2_features.py"] = hashlib.sha256(converted).hexdigest()
        expected["causal_adjusted_prices.py"] = hashlib.sha256(
            (ROOT/"colab_distribution/causal_adjusted_prices.py").read_bytes()).hexdigest()
    if pins["inputs"] != expected:
        raise ValueError("input_pin")
    models = {kind+"_"+p for kind in ("hgb","lgbm") for p in ("combined","full")}
    if set(pins["outputs"]) != {"report.json.gz"} | {m+".joblib" for m in models}:
        raise ValueError("output_set")
    for name, sha in pins["outputs"].items():
        if hashlib.sha256((folder/name).read_bytes()).hexdigest() != sha:
            raise ValueError("output_pin")
    with gzip.open(folder/"report.json.gz", "rt", encoding="utf8") as f:
        obj = json.load(f)
    if (obj["hashes"] != inputs or any(obj[k] is not v for k,v in FLAGS.items())
            or set(obj["models"]) != models or set(obj["folds"]) != {a for a,b in FOLDS}):
        raise ValueError("receipt_mismatch")
    for name, m in obj["models"].items():
        if m["sha"] != pins["outputs"][name+".joblib"] or not 0 <= m["parity"] <= 1e-6:
            raise ValueError("model_parity")
    folds = obj["folds"]
    results = {"oof":summarise([folds[k] for k in ("2022","2023","2024")]),
               "dev":summarise([folds["2025"]])}
    for key, fold in folds.items():
        if key != "2025":
            results[key] = summarise([fold])
    return dict(**FLAGS, results=results, versions=obj["versions"], models=obj["models"],
                features=obj["features"], profiles=obj["profiles"],
                folds={k:{a:b for a,b in f.items() if a!="fits"} for k,f in folds.items()})


if __name__ == "__main__":
    from scripts.research.v27_tree_report import write_report

    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--adjusted", action="store_true")
    parser.add_argument("--warmup", action="store_true")
    args = parser.parse_args()
    result = audit(args.folder, adjusted=args.adjusted, warmup=args.warmup)
    with (args.folder/"summary_trees.json").open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    write_report(args.folder, result)
    for key in ("oof","dev"):
        print(key, result["results"][key]["metrics"])
