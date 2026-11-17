#!/usr/bin/env python3
"""Independent full readback verifier for W3 2024 Increment & Boundary Patch v1."""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
W3_V1_ZIP = ROOT / "output/ml_arena_w3_risk_labels_20261111_v1/arena_w3_risk_labels_v1.zip"
E0_E3_V6_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip"
INC_DIR = ROOT / "output/ml_arena_w3_risk_labels_2024_50d_increment_20261111_v1"
INC_ZIP = INC_DIR / "arena_w3_risk_labels_2024_50d_increment_v1.zip"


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
            r["sample_id"]: r["decision_date"]
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(zv6.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig"))
        }
    assert len(e6_sids) == 460950

    with zipfile.ZipFile(W3_V1_ZIP) as zv1:
        w3_map = {
            r["sample_id"]: r
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(zv1.open("w3_stock_and_market_risk_labels.csv.gz")), encoding="utf-8-sig"))
        }
    assert len(w3_map) == 453450

    with zipfile.ZipFile(INC_ZIP) as zinc:
        assert zinc.testzip() is None
        manifest = json.loads(zinc.read("manifest.json").decode("utf-8"))
        cols = manifest["columns"]

        patch_rows = list(csv.DictReader(io.TextIOWrapper(gzip.open(zinc.open("w3_stock_risk_labels_v1_boundary_patch.csv.gz")), encoding="utf-8-sig")))
        inc_rows = list(csv.DictReader(io.TextIOWrapper(gzip.open(zinc.open("w3_stock_risk_labels_50d_increment.csv.gz")), encoding="utf-8-sig")))

        assert len(inc_rows) == 7500
        seen_patch_sids = set()
        for r in patch_rows:
            sid = r["sample_id"]
            assert sid in w3_map and sid not in seen_patch_sids
            assert list(r.keys()) == cols
            assert r["formal_label_eligible"] == "0"
            if r["stock_risk20_status"] != "research_candidate_open_to_intrahorizon_low":
                assert r["forward_stock_worst_low_return20_bp"] == ""
            seen_patch_sids.add(sid)
            w3_map[sid] = r

        seen_inc_sids = set()
        for r in inc_rows:
            sid = r["sample_id"]
            assert sid not in w3_map and sid not in seen_inc_sids
            assert "2024-01-24" <= r["decision_date"] <= "2024-04-16"
            assert list(r.keys()) == cols
            assert r["formal_label_eligible"] == "0"
            if r["stock_risk20_status"] != "research_candidate_open_to_intrahorizon_low":
                assert r["forward_stock_worst_low_return20_bp"] == ""
            else:
                assert r["forward_stock_worst_low_return20_bp"] != ""
            seen_inc_sids.add(sid)
            w3_map[sid] = r

    assert set(w3_map.keys()) == set(e6_sids.keys()), f"key_diff={len(set(e6_sids) ^ set(w3_map))}"

    print(
        json.dumps({
            "status": "passed_w3_increment_v1_readback",
            "zip_sha256": actual_sha,
            "merged_rows": len(w3_map),
            "inc50_rows": len(inc_rows),
            "boundary_patch_rows": len(patch_rows),
            "matches_e0_e3_v6_1to1": True,
        }, ensure_ascii=False, indent=2)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
