"""V27 私有 Colab 比較。浮點只在隔離模型與研究評估內使用。"""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
import platform
import time

import numpy as np
from scipy.stats import rankdata

SEED = 20261123
FLAGS = dict(candidate_only=True, formal_pit=False, promotion_eligible=False)
FOLDS = (("2022", "2022"), ("2023", "2023"), ("2024", "2024"), ("2025", "2026"))


def columns(sf):
    base = sf.PRICE_NAMES + sf.MARKET_NAMES
    inst = sf.CHIP_NAMES[:6]
    fin = sf.FUNDAMENTAL_NAMES
    if (len(base), len(inst), len(fin), len(set(sf.FEATURE_NAMES))) != (14, 6, 4, 26):
        raise ValueError("feature_contract")
    return {key: [i for i, f in enumerate(sf.FEATURE_NAMES) if f in use]
            for key, use in dict(price=base, flow=base+inst, quarter=base+fin,
                                 combined=base+inst+fin, full=sf.FEATURE_NAMES).items()}


def split(days, exits, y, first, last):
    stop = "2024-12-31" if first < "2025" else "2026-10-05"
    test = (days >= first+"-01-01") & (days <= last+"-12-31") & (exits <= stop)
    cutoff = min(days[test])
    train = (days < cutoff) & (exits < cutoff) & np.isfinite(y)
    if not train.any() or max(exits[train]) >= cutoff:
        raise ValueError("purge")
    return train, test


def measure(scores, labels, symbols):
    if not np.isfinite(scores).all() or len(set(symbols)) != len(symbols) or len(scores) < 10:
        raise ValueError("invalid_universe")
    # 先鎖定名單，再判斷標籤。缺退出價格時不以第十一名補位。
    top = np.lexsort((symbols, -scores))[:10]
    valid = np.isfinite(labels)
    x, y = rankdata(scores[valid]), rankdata(labels[valid])
    ic = np.corrcoef(x, y)[0, 1] if len(x) > 1 and np.ptp(x) and np.ptp(y) else None
    excess = labels[top].mean() if valid[top].all() else None
    return dict(ic=ic, top_bp=excess, pool_bp=labels[valid].mean() if valid.any() else None,
                top=symbols[top].tolist(), missing=int((~valid[top]).sum()))


def model(kind):
    if kind == "hgb":
        from sklearn.ensemble import HistGradientBoostingRegressor
        from sklearn.impute import SimpleImputer
        from sklearn.pipeline import make_pipeline
        return make_pipeline(SimpleImputer(strategy="median"), HistGradientBoostingRegressor(
            max_iter=100, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=8,
            early_stopping=False, random_state=SEED))
    from lightgbm import LGBMRegressor
    return LGBMRegressor(n_estimators=140, learning_rate=0.035, num_leaves=15,
                         min_child_samples=50, reg_lambda=10, random_state=SEED,
                         n_jobs=4, verbosity=-1, deterministic=True, force_col_wise=True)


def main():
    try:
        from v27_fit_guard import load_plan, require_fit
    except ModuleNotFoundError:
        from colab_distribution.v27_fit_guard import load_plan, require_fit
    fit_plan = load_plan(__file__, 'v27_trees')
    import joblib
    import lightgbm
    import sklearn
    import scipy
    import stage2_features as sf

    print("building", flush=True)
    data = sf.build_dataset(Path("data"), Path("input_license_manifest.json"))
    features = columns(sf)
    days, exits, y, X = [data[k] for k in ("days", "exits", "y", "X")]
    if data["feature_names"] != sf.FEATURE_NAMES or np.any(days[:-1] > days[1:]):
        raise ValueError("schema_or_order")
    report = dict(**FLAGS, features=sf.FEATURE_NAMES, profiles=features, hashes=data["hashes"],
                  versions=[platform.python_version(), np.__version__, sklearn.__version__,
                            lightgbm.__version__, scipy.__version__, joblib.__version__],
                  folds={}, models={})
    for first, last in FOLDS:
        train, test = split(days, exits, y, first, last)
        idx = np.flatnonzero(test)
        dates, starts = np.unique(days[idx], return_index=True)
        ranges = list(zip(starts, list(starts[1:])+[len(idx)]))
        detail = dict(train_rows=int(train.sum()), latest_train_exit=max(exits[train]),
                      first=dates[0], last=dates[-1], days=len(dates), rows=len(idx),
                      labeled=int(np.isfinite(y[idx]).sum()),
                      coverage=np.isfinite(X[idx]).sum(axis=0).tolist(),
                      train_coverage=np.isfinite(X[train]).sum(axis=0).tolist(), fits={})
        report["folds"][first] = detail
        for profile, cols in features.items():
            tx, vx = X[np.ix_(train, cols)], X[np.ix_(test, cols)]
            for kind in ("hgb", "lgbm"):
                name = kind+"_"+profile
                print("fitting", first, name, flush=True)
                t = time.monotonic()
                reg = model(kind)
                require_fit(fit_plan, first + ':' + name)
                reg.fit(tx, y[train])
                scores = reg.predict(vx)
                metrics = {}
                for day, (a, b) in zip(dates, ranges, strict=True):
                    rows = idx[a:b]
                    metrics[day] = measure(scores[a:b], y[rows], data["symbols"][rows])
                detail["fits"][name] = dict(seconds=round(time.monotonic()-t, 3), daily=metrics)
                if first == "2025" and profile in ("combined", "full"):
                    target = Path(name+".joblib")
                    joblib.dump(reg, target, compress=3)
                    reread = joblib.load(target)
                    err = np.max(np.abs(scores[:512] - reread.predict(vx[:512])))
                    if not err <= 1e-6:
                        raise ValueError("serialization_parity")
                    report["models"][name] = dict(sha=hashlib.sha256(target.read_bytes()).hexdigest(),
                                                  bytes=target.stat().st_size, parity=err)
    with gzip.open("report.json.gz", "wt", encoding="utf-8") as out:
        json.dump(report, out, allow_nan=False, ensure_ascii=False)
    print("complete", flush=True)


if __name__ == "__main__":
    main()
