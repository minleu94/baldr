"""Private offline sensitivity study. No deployment or independent holdout."""
import gzip
import json
from pathlib import Path

import numpy as np

H = (20, 5, 10, 60, 120, 180, 240, 360)


def select(symbols, scores):
    if len(set(symbols)) != len(symbols) or not np.isfinite(scores).all():
        raise ValueError("invalid universe or scores")
    return np.lexsort((symbols, -np.rint(scores * 1000000)))[:10]


def charges(amount, sell=False):
    commission = np.maximum(20, amount * 498 // 1000000)
    return commission + (amount * 3 // 1000 if sell else 0)


def evaluate(y, raw):
    # 缺失不代表零報酬；保留全部槽位並拒絕輸出未完成的績效。
    if len(y) == 0 or len(y) != len(raw):
        raise ValueError("invalid outcome slots")
    valid = np.isfinite(y) & np.isfinite(raw)
    if np.any(raw[valid] < -1):
        raise ValueError("raw return below total loss")
    if not valid.all():
        return [len(y), int((~valid).sum()), None, None]
    sell = np.floor(100000 * (1 + raw[valid])).astype(np.int64)
    fees = int((charges(100000) + charges(sell, True)).sum())
    return [len(y), 0, float(y.sum()/len(y)), fees/(10*len(y))]


def train_mask(idx, h, first, y):
    return (idx + h + 1 < first) & np.isfinite(y)


def summarize(daily_values):
    if not daily_values:
        raise ValueError("empty evaluation days")
    unknown = sum(item[1] for item in daily_values)
    return dict(slots=sum(item[0] for item in daily_values), unknown=unknown,
                complete=sum(item[1] == 0 for item in daily_values),
                gross_bp=None if unknown else float(np.mean([item[2] for item in daily_values])),
                fee_bp=None if unknown else float(np.mean([item[3] for item in daily_values])))


def run():
    try:
        from v27_fit_guard import load_plan, require_fit
    except ModuleNotFoundError:
        from colab_distribution.v27_fit_guard import load_plan, require_fit
    fit_plan = load_plan(__file__, 'v27_horizons')
    import legacy as old
    from v27_tree_worker import model, FOLDS, FLAGS
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import Ridge

    old.HORIZONS = H
    original = old._observed_factor
    financial = set(old.FAMILY_MAP["Fundamental_Quarterly"])

    def observed(row, name, day):
        if name in financial and row and row.get("available_dates", {}).get(name) == day:
            return np.nan
        return original(row, name, day)

    old._observed_factor = observed
    ds = old.build_multi_horizon_dataset(Path("data"), Path("input_license_manifest.json"), Path("."))
    x, idx, cal = ds["X"], ds["day_idx"], ds["full_cal"]
    rules = old.build_rule_scores(x)
    unique, starts, sizes = np.unique(idx, return_index=True, return_counts=True)
    assert (np.diff(idx) >= 0).all()
    report = dict(**FLAGS, holdout="unavailable", net="unassessed", fits=[], summary={}, daily={},
                  features=old.ALL_FEATURES, shape=x.shape)
    for year, end in FOLDS:
        first = next(i for i, d in enumerate(cal) if d >= year+"-01-01")
        last = max(i for i, d in enumerate(cal) if d <= min(end+"-12-31", old.CUTOFF_DATE))
        boundary = max(i for i, d in enumerate(cal) if d <= ("2024-12-31" if year < "2025" else old.CUTOFF_DATE))
        test = (idx >= first) & (idx <= last)
        rows = [(int(i), slice(int(a), int(a+n))) for i, a, n in zip(unique, starts, sizes)
                if first <= i <= last]
        transfer = {}
        for h in H:
            key = year+"-H"+str(h)
            eligible = [(i, sl) for i, sl in rows if i+h+1 <= boundary]
            summary = report["summary"][key] = dict(days=len(eligible), immature=len(rows)-len(eligible))
            if not eligible:
                continue
            y, raw = ds["Y"][h], ds["RAW"][h]
            train = train_mask(idx, h, first, y) & np.isin(idx, unique[::5 if h <= 20 else 10])
            scores = {**rules, **transfer}
            for name in ["hgb", "lgbm", "ridge"] + (["core"] if h >= 120 else []):
                reg = (model(name) if name in ("hgb", "lgbm") else
                       make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=1000)))
                z = x[:, old.LONG_CORE_INDICES] if name == "core" else x
                require_fit(fit_plan, key + ':' + name)
                reg.fit(z[train], y[train])
                pred = np.full(len(x), np.nan)
                pred[test] = reg.predict(z[test])
                scores[name] = pred
                if h == 20:
                    transfer[name+"_20"] = pred
                report["fits"].append([key, name, int(train.sum()), cal[int(idx[train].max())+h+1], cal[first]])
            daily = report["daily"][key] = {}
            for i, sl in eligible:
                symbols = ds["symbols"][sl]
                picks = {k: select(symbols, s[sl]) for k, s in scores.items()}
                values = {"pool": evaluate(y[sl], raw[sl])}
                for k, p in picks.items():
                    values[k] = evaluate(y[sl][p], raw[sl][p])
                daily[cal[i]] = values
            for k in ["pool", *scores]:
                a = [v[k] for v in daily.values()]
                summary[k] = summarize(a)
            print(key, len(eligible), len(report["fits"]), flush=True)
    with gzip.open("report.json.gz", "wt") as f:
        json.dump(report, f, allow_nan=False)


if __name__ == "__main__":
    run()
