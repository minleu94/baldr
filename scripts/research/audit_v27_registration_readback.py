"""用已封存報告驗證登錄解析器，寫入獨立測試帳本。"""
from __future__ import annotations

import json
from pathlib import Path

from scripts.research.v27_trial_registration import plan, register_completed, register_planned

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/tasks/p0-ml-research-20261215/v27_registration_readback_v1"
RUNS = (
    ("trees", "v27_tree_worker.py", "output/tasks/colab-trees-20261214/evidence/result2/report.json.gz",
     "0fde17f6991019fa84ddc84be9e26ec72aa6976850150bfdf090bff288197157", False, 40),
    ("horizons", "v27_horizons.py", "output/tasks/colab-horizons-20261214/evidence/result1/report.json.gz",
     "56cccdd4f9909bdbe587224c94498510348378cdce3cf34d5dde9ee0ac6ff0e0", True, 108),
)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=False)
    registry = OUT / "master_trial_registry_v2.jsonl"
    results = {}
    for name, worker, path, digest, report_only, expected in RUNS:
        files = {"worker.py": (ROOT / "colab_distribution" / worker).read_bytes(),
                 "stage2_features.py": (ROOT / "output/tasks/ml-arena-stage2-20261123/src/stage2_features.py").read_bytes(),
                 "input_license_manifest.json": (ROOT / "output/tasks/ml-arena-stage2-20261123/preflight/input_license_manifest.json").read_bytes(),
                 "v27_fit_guard.py": (ROOT / "colab_distribution/v27_fit_guard.py").read_bytes()}
        if report_only:
            from scripts.research.v27_horizon_source import transform
            legacy = ROOT / 'output/tasks/horizon-h180-h360-study-20261207/src/horizon_study_worker.py'
            files['legacy.py'] = transform(legacy.read_bytes())
        planned = plan(files, report_only=report_only)
        planned_count = register_planned(registry, "readback-" + name, planned)
        completed = register_completed(registry, "readback-" + name, planned, (ROOT / path).read_bytes(), digest,
                                       report_only=report_only)
        if completed != expected:
            raise ValueError("archived fit count mismatch")
        results[name] = {"planned": planned_count, "reported_completed": completed,
                         "planned_not_reported": planned_count - completed}
    print(json.dumps({"results": results, "scope": "獨立測試帳本；不是新擬合，也不是主登錄表"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
