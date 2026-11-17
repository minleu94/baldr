#!/usr/bin/env python3
"""
獨立讀回驗證腳本：arena_cross_market_e0_e3_input_bundle_v7.zip
"""
from __future__ import annotations

from collections import Counter
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
V7_DIR = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7"
V7_ZIP = V7_DIR / "arena_cross_market_e0_e3_input_bundle_v7.zip"
V7_SHA = V7_DIR / "arena_cross_market_e0_e3_input_bundle_v7.zip.sha256"
V6_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip"
RIGHTS_V7_ZIP = ROOT / "output/arena_rights_label_candidates_20261111_v7/arena_rights_label_candidates_v7.zip"
W1_V2_ZIP = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip"
W1_PATCH_ZIP = ROOT / "output/ml_arena_w1_w5_regime_2024_patch_20261111_v1/arena_w1_w5_regime_2024_patch_v1.zip"

FEATURE_ALLOWLIST_30 = [
    "momentum20_adjusted_close_bp",
    "volatility20_adjusted_close_bp",
    "volume_change20_bp",
    "turnover_amount_change20_bp",
    "market_breadth_60ma_bp",
    "taiex_price_return20_bp",
    "taiex_realized_volatility20_bp",
    "taiex_price_return60_bp",
    "volume_average20_shares",
    "turnover_amount_average20_twd",
    "gspc_return_1_session_bp",
    "gspc_return_5_session_bp",
    "gspc_return_20_session_bp",
    "gspc_volatility_20_session_bp",
    "ixic_return_1_session_bp",
    "ixic_return_5_session_bp",
    "ixic_return_20_session_bp",
    "ixic_volatility_20_session_bp",
    "sox_return_1_session_bp",
    "sox_return_5_session_bp",
    "sox_return_20_session_bp",
    "sox_volatility_20_session_bp",
    "dji_return_1_session_bp",
    "dji_return_5_session_bp",
    "dji_return_20_session_bp",
    "dji_volatility_20_session_bp",
    "rut_return_1_session_bp",
    "rut_return_5_session_bp",
    "rut_return_20_session_bp",
    "rut_volatility_20_session_bp",
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    actual_sha = sha256_file(V7_ZIP)
    sidecar_sha = V7_SHA.read_text(encoding="ascii").strip().split()[0]
    assert actual_sha == sidecar_sha, "v7_sidecar_sha_mismatch"

    w1_breadth: dict[str, str] = {}
    with zipfile.ZipFile(W1_V2_ZIP) as zw1:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(zw1.open("market_regime_by_decision_date.csv.gz")), encoding="utf-8-sig")):
            w1_breadth[r["decision_date"]] = r["market_breadth_60ma_bp"]
    with zipfile.ZipFile(W1_PATCH_ZIP) as zwp:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(zwp.open("w1_w5_market_regime_2024_patch_rows.csv.gz")), encoding="utf-8-sig")):
            w1_breadth[r["decision_date"]] = r["market_breadth_60ma_bp"]

    with zipfile.ZipFile(RIGHTS_V7_ZIP) as zrv7:
        rv7_sids = {r["sample_id"] for r in csv.DictReader(io.TextIOWrapper(zrv7.open("rights_label_candidates.csv"), encoding="utf-8-sig"))}

    v6_unaff_digest = hashlib.sha256()
    v6_non2024_blocked_zero = 0
    with zipfile.ZipFile(V6_ZIP) as z6:
        for mm_r, sa_r in zip(
            csv.DictReader(io.TextIOWrapper(gzip.open(z6.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig")),
            csv.DictReader(io.TextIOWrapper(gzip.open(z6.open("arena_cross_market_sample_audit.csv.gz")), encoding="utf-8-sig")),
        ):
            dd = mm_r["decision_date"]
            if not ("2024-01-02" <= dd <= "2024-04-30"):
                v6_unaff_digest.update((mm_r["sample_id"] + "|" + "|".join(mm_r[c] for c in FEATURE_ALLOWLIST_30) + "\n").encode("utf-8"))
                if sa_r["unresolved_category"] == "blocked_zero_event_count_does_not_prove_factor_one" and not ("2023-12-01" <= dd <= "2023-12-29"):
                    v6_non2024_blocked_zero += 1

    with zipfile.ZipFile(V7_ZIP) as z7:
        bad = z7.testzip()
        assert bad is None, f"CRC:{bad}"
        manifest = json.loads(z7.read("manifest.json").decode("utf-8"))
        join_rep = json.loads(z7.read("sample_id_join_report.json").decode("utf-8"))

        mm_r = csv.DictReader(io.TextIOWrapper(gzip.open(z7.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig"))
        mk_r = csv.DictReader(io.TextIOWrapper(gzip.open(z7.open("arena_cross_market_e0_e3_state_and_missingness_mask.csv.gz")), encoding="utf-8-sig"))
        sa_r = csv.DictReader(io.TextIOWrapper(gzip.open(z7.open("arena_cross_market_sample_audit.csv.gz")), encoding="utf-8-sig"))

        rows = 0
        prev_key = None
        seen = set()
        date_counts = Counter()
        breadth_seen: dict[str, set[str]] = {}
        v7_unaff_digest = hashlib.sha256()
        v7_rv7_matched = set()
        v7_cat_counts = Counter()
        found_2330_20240111 = None
        halted_6472 = None
        eligible_rows = 0

        for mm, mk, sa in zip(mm_r, mk_r, sa_r):
            rows += 1
            sid = mm["sample_id"]
            assert sid == mk["sample_id"] == sa["sample_id"]
            assert sid not in seen
            seen.add(sid)
            k = (mm["symbol"], mm["decision_date"])
            if prev_key is not None:
                assert prev_key < k, f"unsorted:{prev_key}>={k}"
            prev_key = k

            dd = mm["decision_date"]
            date_counts[dd] += 1
            breadth_seen.setdefault(dd, set()).add(mm["market_breadth_60ma_bp"])
            for c in FEATURE_ALLOWLIST_30:
                assert mm[c] != ""
            if not ("2024-01-02" <= dd <= "2024-04-30"):
                v7_unaff_digest.update((sid + "|" + "|".join(mm[c] for c in FEATURE_ALLOWLIST_30) + "\n").encode("utf-8"))
            if sid in rv7_sids:
                v7_rv7_matched.add(sid)
            v7_cat_counts[mk["unresolved_category"]] += 1
            if mk["paired_e0_e3_label_eligible"] == "True":
                eligible_rows += 1
            if sid == "observed-2330-2024-01-11":
                found_2330_20240111 = mm
            if sid == "observed-6472-2023-12-15":
                halted_6472 = (mm, mk)

        assert rows == 460950
        assert len(date_counts) == 3073
        assert all(v == 150 for v in date_counts.values())
        assert v7_unaff_digest.hexdigest() == v6_unaff_digest.hexdigest()
        assert v7_rv7_matched == rv7_sids
        assert eligible_rows == 0
        assert found_2330_20240111 is not None and found_2330_20240111["market_breadth_60ma_bp"] == "5754"
        assert found_2330_20240111["turnover_amount_average20_twd"] == "15732064184"
        assert halted_6472 is not None and halted_6472[0]["forward_excess_return_total_return_bp"] == ""
        assert v7_cat_counts["blocked_zero_event_count_does_not_prove_factor_one"] == v6_non2024_blocked_zero == 956

        for dd in sorted(date_counts):
            vals = breadth_seen[dd]
            assert len(vals) == 1
            assert next(iter(vals)) == w1_breadth[dd], f"breadth_mismatch:{dd}:{vals}!={w1_breadth[dd]}"

        assert manifest["four_state_counts"] == join_rep["four_state_partition"]
        print(f"READBACK PASSED v7: sha256={actual_sha}, rows={rows}, dates={len(date_counts)}, breadth_0_diff=3073d, 2330_20240111_turnover={found_2330_20240111['turnover_amount_average20_twd']}, blocked_zero_preserved={v6_non2024_blocked_zero}")
        print("Categories:", dict(sorted(v7_cat_counts.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
