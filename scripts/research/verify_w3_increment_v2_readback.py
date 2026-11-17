#!/usr/bin/env python3
"""
獨立讀回驗證腳本：arena_w3_risk_labels_2024_increment_v2.zip（驗證 1:1 對齊 E0–E3 v7 全部 460,950 列）
"""
from __future__ import annotations

from collections import Counter
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
W3_V1_ZIP = ROOT / "output/ml_arena_w3_risk_labels_20261111_v1/arena_w3_risk_labels_v1.zip"
W3_INC_V2_DIR = ROOT / "output/ml_arena_w3_risk_labels_2024_increment_20261111_v2"
W3_INC_V2_ZIP = W3_INC_V2_DIR / "arena_w3_risk_labels_2024_increment_v2.zip"
W3_INC_V2_SHA = W3_INC_V2_DIR / "arena_w3_risk_labels_2024_increment_v2.zip.sha256"
E0_E3_V7_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    actual = sha256_file(W3_INC_V2_ZIP)
    assert actual == W3_INC_V2_SHA.read_text(encoding="ascii").strip().split()[0], "w3_v2_sidecar_sha_mismatch"

    e7_sids: set[str] = set()
    e7_unres_cat: dict[str, str] = {}
    with ZipFile(E0_E3_V7_ZIP) as e7:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(e7.open("arena_cross_market_sample_audit.csv.gz")), encoding="utf-8-sig")):
            e7_sids.add(r["sample_id"])
            e7_unres_cat[r["sample_id"]] = r["unresolved_category"]
    assert len(e7_sids) == 460950

    with ZipFile(W3_INC_V2_ZIP) as z2:
        assert z2.testzip() is None
        manifest = json.loads(z2.read("manifest.json").decode("utf-8"))
        rem_sids = {
            r["sample_id"]
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w3_removed_v1_sample_ids.csv.gz")), encoding="utf-8-sig"))
        }
        inc66_map = {
            r["sample_id"]: r
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w3_stock_risk_labels_2024_66d_patch_and_increment.csv.gz")), encoding="utf-8-sig"))
        }
        pat_map = {
            r["sample_id"]: r
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w3_stock_risk_labels_v1_boundary_patch.csv.gz")), encoding="utf-8-sig"))
        }

    assert len(rem_sids) == 1866
    assert len(inc66_map) == 9900
    assert not (rem_sids & set(inc66_map))
    assert not (set(inc66_map) & set(pat_map))

    merged: dict[str, dict[str, str]] = {}
    with ZipFile(W3_V1_ZIP) as z1:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(z1.open("w3_stock_and_market_risk_labels.csv.gz")), encoding="utf-8-sig")):
            sid = r["sample_id"]
            if sid in rem_sids:
                continue
            merged[sid] = r
    merged.update(pat_map)
    merged.update(inc66_map)

    assert len(merged) == 460950, f"merged_len={len(merged)}"
    assert set(merged.keys()) == e7_sids, f"diff_vs_e7:{len(set(merged) - e7_sids)}:{len(e7_sids - set(merged))}"

    status_counts = Counter()
    for sid, r in merged.items():
        assert r["formal_label_eligible"] == "0"
        if r["stock_risk20_status"] == "research_candidate_open_to_intrahorizon_low":
            assert r["forward_stock_worst_low_return20_bp"] != ""
            assert r["tail_label20_available_at"].endswith("T09:05:00+08:00")
            assert e7_unres_cat[sid] != "blocked_zero_event_count_does_not_prove_factor_one"
        else:
            assert r["forward_stock_worst_low_return20_bp"] == ""
            assert r["tail_label20_available_at"] == ""
        status_counts[r["stock_risk20_status"]] += 1

    print(f"READBACK PASSED W3 v2: sha256={actual}, merged_rows={len(merged)}, patch={len(pat_map)}, inc66={len(inc66_map)}, removed={len(rem_sids)}")
    print("Merged risk20 statuses:", dict(sorted(status_counts.items())))
    assert manifest["anchor_parity_mismatches"] == 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
