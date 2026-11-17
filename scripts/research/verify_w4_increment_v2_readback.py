#!/usr/bin/env python3
"""
獨立讀回驗證腳本：arena_w4_universe_core_factors_2024_increment_v2.zip（驗證 1:1 對齊 E0–E3 v7 460,950 列 + 2330 2024-01-11）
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
W4_V1_ZIP = ROOT / "output/ml_arena_w4_universe_core_factors_20261111_v1/arena_w4_universe_core_factors_v1.zip"
W4_INC_V2_DIR = ROOT / "output/ml_arena_w4_universe_core_factors_2024_increment_20261111_v2"
W4_INC_V2_ZIP = W4_INC_V2_DIR / "arena_w4_universe_core_factors_2024_increment_v2.zip"
W4_INC_V2_SHA = W4_INC_V2_DIR / "arena_w4_universe_core_factors_2024_increment_v2.zip.sha256"
E0_E3_V7_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    actual = sha256_file(W4_INC_V2_ZIP)
    assert actual == W4_INC_V2_SHA.read_text(encoding="ascii").strip().split()[0], "w4_v2_sidecar_sha_mismatch"

    e7_sids: set[str] = set()
    with ZipFile(E0_E3_V7_ZIP) as e7:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(e7.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig")):
            e7_sids.add(r["sample_id"])
    assert len(e7_sids) == 460950

    with ZipFile(W4_INC_V2_ZIP) as z2:
        assert z2.testzip() is None
        manifest = json.loads(z2.read("manifest.json").decode("utf-8"))
        rem_sids = {
            r["sample_id"]
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w4_removed_v1_top150_sample_ids.csv.gz")), encoding="utf-8-sig"))
        }
        top77 = {
            r["sample_id"]: r
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w4_top150_core_factors_2024_77d_patch_and_increment.csv.gz")), encoding="utf-8-sig"))
        }
        ranks = {
            r["sample_id"]: r["e0_e3_v7_liquidity_rank20_amount"]
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w4_e0_e3_v7_top150_membership.csv.gz")), encoding="utf-8-sig"))
        }
        broad_n = sum(1 for _ in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w4_broad_universe_core_factors_2024_patch.csv.gz")), encoding="utf-8-sig")))
        sum_rows = list(csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w4_daily_universe_eligibility_summary_2024_patch.csv.gz")), encoding="utf-8-sig")))

    assert len(rem_sids) == 1866 and len(top77) == 11550 and len(ranks) == 11550
    assert ranks["observed-2330-2024-01-11"] == "1"
    assert top77["observed-2330-2024-01-11"]["turnover_amount_average20_twd"] == "15732064184"
    assert len(sum_rows) == 77 and all(r["in_e0_e3_v7_top150_count"] == "150" for r in sum_rows)

    merged_sids: set[str] = set()
    with ZipFile(W4_V1_ZIP) as z1:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(z1.open("w4_top150_core_factors.csv.gz")), encoding="utf-8-sig")):
            sid = r["sample_id"]
            if sid not in rem_sids:
                merged_sids.add(sid)
    merged_sids.update(top77.keys())
    assert merged_sids == e7_sids
    assert manifest["anchor_parity_mismatches"] == 0

    print(f"READBACK PASSED W4 v2: sha256={actual}, top77={len(top77)}, broad_patch={broad_n}, merged_sids={len(merged_sids)}, 2330_20240111_rank={ranks['observed-2330-2024-01-11']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
