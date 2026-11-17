#!/usr/bin/env python3
"""Independent full readback verifier for W4 2024 Increment & Broad Patch v1."""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
E0_E3_V6_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip"
W4_V1_ZIP = ROOT / "output/ml_arena_w4_universe_core_factors_20261111_v1/arena_w4_universe_core_factors_v1.zip"
INC_DIR = ROOT / "output/ml_arena_w4_universe_core_factors_2024_increment_20261111_v1"
INC_ZIP = INC_DIR / "arena_w4_universe_core_factors_2024_increment_v1.zip"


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
    with zipfile.ZipFile(W4_V1_ZIP) as zw4:
        w4_top_sids = {
            r["sample_id"]
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(zw4.open("w4_top150_core_factors.csv.gz")), encoding="utf-8-sig"))
        }

    with zipfile.ZipFile(INC_ZIP) as zinc:
        assert zinc.testzip() is None
        manifest = json.loads(zinc.read("manifest.json").decode("utf-8"))
        cols = manifest["columns_factor"]

        top_inc = list(csv.DictReader(io.TextIOWrapper(gzip.open(zinc.open("w4_top150_core_factors_50d_increment.csv.gz")), encoding="utf-8-sig")))
        ranks = {
            r["sample_id"]: r["recovered_50d_liquidity_rank20_amount"]
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(zinc.open("w4_recovered_50d_top150_membership.csv.gz")), encoding="utf-8-sig"))
        }
        broad_patch = list(csv.DictReader(io.TextIOWrapper(gzip.open(zinc.open("w4_broad_universe_core_factors_2024_patch.csv.gz")), encoding="utf-8-sig")))
        summary_patch = list(csv.DictReader(io.TextIOWrapper(gzip.open(zinc.open("w4_daily_universe_eligibility_summary_2024_patch.csv.gz")), encoding="utf-8-sig")))

        assert len(top_inc) == 7500 and len(ranks) == 7500
        inc_sids = set()
        el20_cnt = 0
        el60_cnt = 0
        for r in top_inc:
            sid = r["sample_id"]
            assert list(r.keys()) == cols
            assert "2024-01-24" <= r["decision_date"] <= "2024-04-16"
            assert sid not in w4_top_sids and sid not in inc_sids
            assert r["in_v8_top150"] == "0"
            assert sid in ranks and 1 <= int(ranks[sid]) <= 150
            assert r["w4_core_20d_eligible"] == "1"
            el20_cnt += 1
            if r["w4_core_60d_eligible"] == "1":
                el60_cnt += 1
            else:
                assert any(r[k] == "" for k in ("ret60_adj_bp", "vol60_adj_bp", "close_vs_ma60_bp", "drawdown_from_60d_high_bp"))
            inc_sids.add(sid)

        assert (w4_top_sids | inc_sids) == e6_sids

        seen_broad = set()
        for r in broad_patch:
            sid = r["sample_id"]
            assert list(r.keys()) == cols
            assert "2024-01-02" <= r["decision_date"] <= "2024-05-02"
            assert sid not in seen_broad
            seen_broad.add(sid)

    print(
        json.dumps({
            "status": "passed_w4_increment_v1_readback",
            "zip_sha256": actual_sha,
            "top150_inc_rows": len(top_inc),
            "top150_inc_core20_eligible": el20_cnt,
            "top150_inc_core60_eligible": el60_cnt,
            "merged_top150_matches_e0_e3_v6": True,
            "broad_patch_rows": len(broad_patch),
            "summary_patch_dates": len(summary_patch),
        }, ensure_ascii=False, indent=2)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
