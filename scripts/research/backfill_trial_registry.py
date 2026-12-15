"""Backfill observed completed fits from pinned Colab reports into an isolated registry."""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

from ml_module.research_trial_registry import append_records, make_record

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_SHA = "c0fdd66c87c454fc1f1d3e9d9037a89171c96172ecd2e214d23e558ad2499104"
RUNS = {
    "colab-trees-20261214": ("result2", "0fde17f6991019fa84ddc84be9e26ec72aa6976850150bfdf090bff288197157", "28f671046a6dfc8fad3f6a8c2917bd8d07ba6513cd23e5e44a16c021ab4d4377"),
    "colab-horizons-20261214": ("result1", "56cccdd4f9909bdbe587224c94498510348378cdce3cf34d5dde9ee0ac6ff0e0", "514c43e463c376442067fd0314d2d3e138a777b0c58fd16e8ff33001e27971fe"),
}


def read_pinned(run_id: str) -> tuple[dict, dict]:
    result_dir, expected_report, expected_worker = RUNS[run_id]
    base = ROOT / "output" / "tasks" / run_id / "evidence" / result_dir
    hashes = json.loads((base / "hashes.json").read_text(encoding="utf-8"))
    raw = (base / "report.json.gz").read_bytes()
    if (hashlib.sha256(raw).hexdigest() != expected_report
            or hashes["outputs"]["report.json.gz"] != expected_report
            or hashes["inputs"]["input_license_manifest.json"] != MANIFEST_SHA
            or hashes["inputs"]["worker.py"] != expected_worker):
        raise ValueError("report or receipt differs from pinned evidence")
    manifest_raw = (ROOT / "output/tasks/ml-arena-stage2-20261123/preflight/input_license_manifest.json").read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != MANIFEST_SHA:
        raise ValueError("manifest changed")
    manifest = json.loads(manifest_raw)
    for item in manifest["inputs"]:
        if hashes["inputs"].get("data/" + Path(item["path"]).name) != item["sha256"]:
            raise ValueError("input receipt differs from manifest")
    report = json.loads(gzip.decompress(raw))
    if report.get("candidate_only") is not True or report.get("formal_pit") is not False or report.get("promotion_eligible") is not False:
        raise ValueError("invalid report governance flags")
    return report, {"report_sha256": expected_report, "manifest_sha256": MANIFEST_SHA,
                    "worker_sha256": expected_worker, "input_hashes": hashes["inputs"],
                    "source": str(base.relative_to(ROOT)).replace("\\", "/")}


def build_records(run_id: str, report: dict, evidence: dict) -> list[dict]:
    records = []
    common = {"input_manifest_sha256": evidence["manifest_sha256"], "worker_sha256": evidence["worker_sha256"]}
    if run_id == "colab-trees-20261214":
        if set(report["folds"]) != {"2022", "2023", "2024", "2025"}:
            raise ValueError("unexpected folds")
        for fold, info in report["folds"].items():
            expected = {f"{kind}_{profile}" for profile in report["profiles"] for kind in ("hgb", "lgbm")}
            if len(expected) != 10 or set(info["fits"]) != expected:
                raise ValueError("unexpected tree fits")
            for key in sorted(expected):
                kind, profile = key.split("_", 1)
                spec = {**common, "family": "v27_trees", "model": kind, "profile": profile,
                        "horizon": 20, "feature_indices": report["profiles"][profile]}
                details = {k: info[k] for k in ("train_rows", "latest_train_exit", "first", "last")}
                if details["latest_train_exit"] >= details["first"]:
                    raise ValueError("training exit overlaps validation")
                records.append(make_record(run_id=run_id, fit_key=f"{fold}:{key}", spec=spec,
                                           evidence=evidence, details=details))
    elif run_id == "colab-horizons-20261214":
        for key, model, train_rows, last_exit, first in report["fits"]:
            fold, horizon = key.split("-H")
            if fold not in {"2022", "2023", "2024", "2025"} or int(horizon) not in {5, 10, 20, 60, 120, 180, 240, 360} or model not in {"hgb", "lgbm", "ridge", "core"}:
                raise ValueError("unexpected horizon fit")
            spec = {**common, "family": "v27_horizons", "model": model, "horizon": int(horizon)}
            details = {"train_rows": train_rows, "latest_train_exit": last_exit, "first": first}
            if last_exit >= first:
                raise ValueError("training exit overlaps validation")
            records.append(make_record(run_id=run_id, fit_key=f"{key}:{model}", spec=spec,
                                       evidence=evidence, details=details))
        if len(records) != 108 or len({row["fit_key"] for row in records}) != 108:
            raise ValueError("unexpected horizon fit count")
    else:
        raise ValueError("unsupported run")
    return records


def main() -> None:
    out = ROOT / "output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl"
    records = []
    for run_id in RUNS:
        report, evidence = read_pinned(run_id)
        records.extend(build_records(run_id, report, evidence))
    written = append_records(out, records)
    print(json.dumps({"records": len(records), "appended": written,
                      "distinct_within_scoped_specs": len({r["canonical_spec_hash"] for r in records}),
                      "registry": str(out), "limitation": "scoped hashes are not global independent trial counts"}))


if __name__ == "__main__":
    main()
