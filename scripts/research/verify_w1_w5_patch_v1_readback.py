#!/usr/bin/env python3
"""Independent full readback verifier for W1/W5 2024 Regime Patch v1."""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
W1_V2_ZIP = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip"
PATCH_DIR = ROOT / "output/ml_arena_w1_w5_regime_2024_patch_20261111_v1"
PATCH_ZIP = PATCH_DIR / "arena_w1_w5_regime_2024_patch_v1.zip"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    actual_sha = sha256_file(PATCH_ZIP)
    side_sha = (PATCH_DIR / f"{PATCH_ZIP.name}.sha256").read_text(encoding="ascii").strip().split()[0]
    assert actual_sha == side_sha

    with zipfile.ZipFile(W1_V2_ZIP) as zv2:
        v2_rows = {
            r["decision_date"]: r
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(zv2.open("market_regime_by_decision_date.csv.gz")), encoding="utf-8-sig"))
        }

    with zipfile.ZipFile(PATCH_ZIP) as zp:
        assert zp.testzip() is None
        manifest = json.loads(zp.read("manifest.json").decode("utf-8"))
        patch_rows = list(csv.DictReader(io.TextIOWrapper(gzip.open(zp.open("w1_w5_market_regime_2024_patch_rows.csv.gz")), encoding="utf-8-sig")))
        assert list(patch_rows[0].keys()) == manifest["columns"]
        for r in patch_rows:
            d = r["decision_date"]
            assert d in v2_rows
            v2_rows[d] = r

    # Verify across merged 3,073 rows: ZERO missing market_breadth_60ma_bp anywhere, ZERO missing ew_momentum20 anywhere >= 2014-07-04!
    missing_breadth = [d for d, r in v2_rows.items() if r["market_breadth_60ma_bp"] == ""]
    missing_mom20 = [d for d, r in v2_rows.items() if d >= "2014-07-04" and r["observed_ew_momentum20_mean_bp"] == ""]
    assert len(v2_rows) == 3073
    assert len(missing_breadth) == 0, f"remaining_missing_breadth:{missing_breadth[:5]}"
    assert len(missing_mom20) == 0, f"remaining_missing_mom20:{missing_mom20[:5]}"

    print(
        json.dumps({
            "status": "passed_w1_w5_patch_v1_readback",
            "zip_sha256": actual_sha,
            "patched_rows": len(patch_rows),
            "merged_total_dates": len(v2_rows),
            "merged_missing_breadth": len(missing_breadth),
            "merged_missing_mom20": len(missing_mom20),
        }, ensure_ascii=False, indent=2)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
