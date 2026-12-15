"""Verify and pool day-level diagnostics only. No training data access."""
import gzip
import hashlib
import json
from pathlib import Path
import sys

import numpy as np


def pool_days(items, *, name):
    if not items or any(len(item) != 4 for item in items):
        raise ValueError("invalid daily outcomes")
    slots = np.array([item[0] for item in items])
    missing = np.array([item[1] for item in items])
    if (slots < 10).any() or (missing < 0).any() or (missing > slots).any() or (name != "pool" and (slots != 10).any()):
        raise ValueError("weights")
    total_missing = int(missing.sum())
    if total_missing:
        gross = fee = stress = None
    else:
        gross_values = np.array([item[2] for item in items], dtype=float)
        fee_values = np.array([item[3] for item in items], dtype=float)
        if not np.isfinite(gross_values).all() or not np.isfinite(fee_values).all():
            raise ValueError("complete day has invalid outcome")
        gross, fee = float(gross_values.mean()), float(fee_values.mean())
        stress = {str(b): float((gross_values-fee_values-b).mean()) for b in [30, 50, 80]}
    return dict(days=len(items), slots=int(slots.sum()), missing=total_missing,
                complete_days=int((missing == 0).sum()), gross=gross, fee=fee, stress=stress)


def read(folder):
    src = folder/"report.json.gz"
    digest = json.loads((folder/"hashes.json").read_text())["outputs"][src.name]
    if hashlib.sha256(src.read_bytes()).hexdigest() != digest:
        raise ValueError("report hash")
    with gzip.open(src, "rt") as f:
        data = json.load(f)
    if any(exit_day >= first for _, _, _, exit_day, first in data["fits"]):
        raise ValueError("purge")
    print(data["shape"], len(data["fits"]), digest)
    result = {}
    for h in [5, 10, 20, 60, 120, 180, 240, 360]:
        for period, years in [("OOF", [2022, 2023, 2024]), ("DEV", [2025])]:
            keys = [f"{y}-H{h}" for y in years]
            days = [d for k in keys for d in data["daily"].get(k, {}).values()]
            if not days or len(days) != sum(data["summary"][k]["days"] for k in keys):
                raise ValueError("date coverage")
            group = result[f"{period}-{h}"] = {}
            for name in days[0]:
                group[name] = pool_days([d[name] for d in days], name=name)
            print(h, period, len(days), *((round(group[k]["gross"], 1) if group[k]["gross"] is not None else "pending") for k in
                  ["pool", "hgb", "lgbm", "ridge", "hgb_20", "lgbm_20"] if k in group),
                  "missing", group["pool"]["missing"], group["lgbm"]["missing"])
    with (folder/"paired.json").open("x") as f:
        json.dump(result, f, allow_nan=False, indent=2)


if __name__ == "__main__":
    read(Path(sys.argv[1]))
