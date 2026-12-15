"""比較相同日期的 V27 原始價與研究用還原價結果。"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import numpy as np

from scripts.research.audit_v27_trees import NAMES, audit, paired


def compare(original: dict, adjusted: dict) -> dict:
    result = {}
    for period, years in (("oof", ("2022", "2023", "2024")), ("dev", ("2025",))):
        result[period] = {}
        for name in NAMES:
            old = {day: row for year in years for day, row in original["folds"][year]["fits"][name]["daily"].items()}
            new = {day: row for year in years for day, row in adjusted["folds"][year]["fits"][name]["daily"].items()}
            dates = sorted(old.keys() & new.keys())
            if not dates:
                raise ValueError("no common dates")
            metrics = {}
            for metric in ("ic", "top_bp"):
                values = [new[d][metric] - old[d][metric]
                          if new[d][metric] is not None and old[d][metric] is not None else np.nan
                          for d in dates]
                metrics[metric] = {"paired_days": int(np.isfinite(values).sum()), "delta_ci": paired(values)}
            result[period][name] = {"common_days": len(dates), **metrics}
    return result


def read_report(folder: Path) -> dict:
    with gzip.open(folder / "report.json.gz", "rt", encoding="utf8") as source:
        return json.load(source)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("original", type=Path)
    parser.add_argument("adjusted", type=Path)
    args = parser.parse_args()
    audit(args.original)
    audit(args.adjusted, adjusted=True)
    result = compare(read_report(args.original), read_report(args.adjusted))
    with (args.adjusted / "paired_adjusted.json").open("x", encoding="utf8") as output:
        json.dump(result, output, indent=2, allow_nan=False)
    for period, models in result.items():
        for name in ("hgb_combined", "lgbm_combined"):
            print(period, name, models[name])


if __name__ == "__main__":
    main()
