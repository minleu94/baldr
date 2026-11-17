#!/usr/bin/env python3
"""Independent full readback verifier for E0-E3 v6 bundle."""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "output" / "ml_arena_cross_market_e0_e3_input_bundle_20261111_v6"
OUT_ZIP = OUT_DIR / "arena_cross_market_e0_e3_input_bundle_v6.zip"
RIGHTS_V7_ZIP = ROOT / "output" / "arena_rights_label_candidates_20261111_v7" / "arena_rights_label_candidates_v7.zip"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    actual_sha = sha256_file(OUT_ZIP)
    side_sha = (OUT_DIR / f"{OUT_ZIP.name}.sha256").read_text(encoding="ascii").strip().split()[0]
    assert actual_sha == side_sha, f"sha_file_mismatch:{actual_sha}!={side_sha}"

    with zipfile.ZipFile(RIGHTS_V7_ZIP) as z7:
        v7_cands = {r["sample_id"]: r for r in csv.DictReader(io.TextIOWrapper(z7.open("rights_label_candidates.csv"), encoding="utf-8-sig"))}

    with zipfile.ZipFile(OUT_ZIP) as zv6:
        assert zv6.testzip() is None
        manifest = json.loads(zv6.read("manifest.json").decode("utf-8"))
        join_rep = json.loads(zv6.read("sample_id_join_report.json").decode("utf-8"))

        feat_cols = manifest["model_matrix"]["feature_columns"]
        assert len(feat_cols) == 30

        seen_sids: set[str] = set()
        seen_keys: set[tuple[str, str]] = set()
        recovered_50_dates = set()
        yahoo_dates = set()

        with zv6.open("yahoo_source_audit_by_decision_date.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                yahoo_dates.add(r["decision_date"])
        assert len(yahoo_dates) == 3073

        mm_r = csv.DictReader(io.TextIOWrapper(gzip.open(zv6.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig"))
        mk_r = csv.DictReader(io.TextIOWrapper(gzip.open(zv6.open("arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz")), encoding="utf-8-sig"))
        sa_r = csv.DictReader(io.TextIOWrapper(gzip.open(zv6.open("arena_cross_market_sample_audit.csv.gz")), encoding="utf-8-sig"))

        rows = 0
        scoped_count = 0
        unres_count = 0
        v7_joined_matched = 0
        zero_target_when_missing = 0
        prev_sort_key = ("", "")

        for mm, mk, sa in zip(mm_r, mk_r, sa_r):
            rows += 1
            sid = mm["sample_id"]
            assert sid == mk["sample_id"] == sa["sample_id"]
            assert sid not in seen_sids, f"duplicate_sid:{sid}"
            seen_sids.add(sid)

            sk = (mm["symbol"], mm["decision_date"])
            assert sk not in seen_keys and sk > prev_sort_key, f"sort_or_dup_error:{sk}"
            prev_sort_key = sk
            seen_keys.add(sk)

            for fc in feat_cols:
                assert mm[fc] not in ("", None), f"missing_feature:{sid}:{fc}"
            assert mk["paired_e0_e3_label_eligible"] == "False"
            assert mk["historical_pit_qualified"] == "False"

            if "2024-01-24" <= mm["decision_date"] <= "2024-04-16":
                recovered_50_dates.add(mm["decision_date"])

            if mk["exploratory_scoped_label_candidate_present"] == "True":
                scoped_count += 1
                assert mm["forward_excess_return_total_return_bp"] != ""
                assert mm["label_available_at"] != ""
            else:
                unres_count += 1
                assert mm["forward_excess_return_total_return_bp"] == "", f"unresolved_nonzero:{sid}"
                zero_target_when_missing += 1

            if sid in v7_cands:
                cand = v7_cands[sid]
                assert mm["forward_excess_return_total_return_bp"] == cand["candidate_forward_excess_return_total_return_bp"]
                assert mm["label_available_at"] == cand["candidate_label_available_at"]
                assert mm["label_status"] == cand["candidate_label_status"]
                v7_joined_matched += 1

        assert rows == 460950
        assert len(recovered_50_dates) == 50
        assert v7_joined_matched == 5980
        assert scoped_count == 453386 and unres_count == 7564
        assert manifest["four_state_counts"]["formal_label_eligible_rows"] == 0
        assert join_rep["rights_v7_integration"]["net_new_v7_rows_joined"] == 40

        print(
            json.dumps({
                "status": "passed_e0_e3_v6_full_readback",
                "zip_sha256": actual_sha,
                "total_rows": rows,
                "unique_decision_dates": len({k[1] for k in seen_keys}),
                "recovered_50_dates": len(recovered_50_dates),
                "scoped_candidates": scoped_count,
                "unresolved": unres_count,
                "rights_v7_verified_all_5980": v7_joined_matched,
                "yahoo_audit_dates": len(yahoo_dates),
            }, ensure_ascii=False, indent=2)
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
