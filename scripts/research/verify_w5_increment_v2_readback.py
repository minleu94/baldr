#!/usr/bin/env python3
"""
獨立讀回驗證腳本：arena_w5_stock_attributes_2024_increment_v2.zip（驗證 1:1 對齊 E0–E3 v7 460,950 列）
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
W5_V1_ZIP = ROOT / "output/ml_arena_w5_stock_attributes_20261111_v1/arena_w5_stock_attributes_v1.zip"
W5_INC_V2_DIR = ROOT / "output/ml_arena_w5_stock_attributes_2024_increment_20261111_v2"
W5_INC_V2_ZIP = W5_INC_V2_DIR / "arena_w5_stock_attributes_2024_increment_v2.zip"
W5_INC_V2_SHA = W5_INC_V2_DIR / "arena_w5_stock_attributes_2024_increment_v2.zip.sha256"
E0_E3_V7_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    actual = sha256_file(W5_INC_V2_ZIP)
    assert actual == W5_INC_V2_SHA.read_text(encoding="ascii").strip().split()[0], "w5_v2_sidecar_sha_mismatch"

    e7_sids: set[str] = set()
    with ZipFile(E0_E3_V7_ZIP) as e7:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(e7.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig")):
            e7_sids.add(r["sample_id"])
    assert len(e7_sids) == 460950

    with ZipFile(W5_INC_V2_ZIP) as z2:
        assert z2.testzip() is None
        manifest = json.loads(z2.read("manifest.json").decode("utf-8"))
        rem_sids = {
            r["sample_id"]
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w5_removed_v1_sample_ids.csv.gz")), encoding="utf-8-sig"))
        }
        inc66_map = {
            r["sample_id"]: r
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w5_stock_attributes_2024_66d_patch_and_increment.csv.gz")), encoding="utf-8-sig"))
        }

    assert len(rem_sids) == 1866 and len(inc66_map) == 9900
    assert not (rem_sids & set(inc66_map))
    assert "observed-2330-2024-01-11" in inc66_map
    assert inc66_map["observed-2330-2024-01-11"]["mcap_rank_desc"] == "1"
    assert manifest["anchor_parity_mismatches"] == 0

    merged: set[str] = set()
    with ZipFile(W5_V1_ZIP) as z1:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(z1.open("w5_stock_attributes_by_sample.csv.gz")), encoding="utf-8-sig")):
            sid = r["sample_id"]
            if sid in rem_sids:
                continue
            merged.add(sid)
    merged.update(inc66_map.keys())
    assert merged == e7_sids
    print(f"READBACK PASSED W5 v2: sha256={actual}, inc66={len(inc66_map)}, removed={len(rem_sids)}, merged_sids={len(merged)}, 2330_20240111_mcap={inc66_map['observed-2330-2024-01-11']['historical_mcap_twd']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
