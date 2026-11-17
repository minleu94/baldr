#!/usr/bin/env python3
"""Independent full readback verifier for W5 Stock Attributes 2024 50d Increment v1."""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
W5_V1_ZIP = ROOT / "output/ml_arena_w5_stock_attributes_20261111_v1/arena_w5_stock_attributes_v1.zip"
E0_E3_V6_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip"
INC_DIR = ROOT / "output/ml_arena_w5_stock_attributes_2024_50d_increment_20261111_v1"
INC_ZIP = INC_DIR / "arena_w5_stock_attributes_2024_50d_increment_v1.zip"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    actual_sha = sha256_file(INC_ZIP)
    side_sha = (INC_DIR / f"{INC_ZIP.name}.sha256").read_text(encoding="ascii").strip().split()[0]
    assert actual_sha == side_sha

    with zipfile.ZipFile(E0_E3_V6_ZIP) as zv6:
        e6_sids = {
            r["sample_id"]
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(zv6.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig"))
        }

    with zipfile.ZipFile(W5_V1_ZIP) as zw5:
        v1_sids = {
            r["sample_id"]
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(zw5.open("w5_stock_attributes_by_sample.csv.gz")), encoding="utf-8-sig"))
        }

    with zipfile.ZipFile(INC_ZIP) as zinc:
        assert zinc.testzip() is None
        manifest = json.loads(zinc.read("manifest.json").decode("utf-8"))
        cols = manifest["columns"]
        rows = list(csv.DictReader(io.TextIOWrapper(gzip.open(zinc.open("w5_stock_attributes_50d_increment.csv.gz")), encoding="utf-8-sig")))
        assert len(rows) == 7500
        inc_sids = set()
        for r in rows:
            sid = r["sample_id"]
            assert list(r.keys()) == cols
            assert "2024-01-24" <= r["decision_date"] <= "2024-04-16"
            assert sid not in v1_sids and sid not in inc_sids
            assert r["shares_source_tier"] != "today_backfill"
            assert r["liquidity_tercile"] in {"1", "2", "3"}
            assert r["volatility_tercile"] in {"1", "2", "3"}
            inc_sids.add(sid)

    assert len(v1_sids) + len(inc_sids) == 460950
    assert (v1_sids | inc_sids) == e6_sids

    print(
        json.dumps({
            "status": "passed_w5_increment_v1_readback",
            "zip_sha256": actual_sha,
            "inc_rows": len(inc_sids),
            "merged_total_rows": len(v1_sids | inc_sids),
            "mcap_status_counts": manifest["increment_counts"]["mcap_status_counts"],
        }, ensure_ascii=False, indent=2)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
