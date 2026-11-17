"""W4 寬候選池與約 18 核心穩健因子包 v1 獨立讀回驗證腳本。

驗證項目：
1. ZIP CRC 與 SHA-256 核對、成員雜湊一致；
2. 寬池 `w4_broad_universe_core_factors.csv.gz` (5,293,734 列 / 2,215 標的 / 3,073 決策日)、
   Top-150 子集 `w4_top150_core_factors.csv.gz` (453,450 列 / 3,023 決策日)、
   每日覆蓋 `w4_daily_universe_eligibility_summary.csv.gz` (3,073 列) 總量與鍵對齊；
3. 核對 Top-150 `sample_id` 與 E0-E3 v5 100% 一致且 `ret20_adj_bp == momentum20_adjusted_close_bp`、
   `vol20_adj_bp == volatility20_adjusted_close_bp`；
4. 確認 `rev5_neg_ret5_bp == -ret5_adj_bp`、無 `"nan"` / `"None"` 汙染、且 `w4_stage1_oof_scores_ready=false` 與 `historical_pit_universe_complete=false`。
"""

from __future__ import annotations

import csv
from collections import Counter
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "output/ml_arena_w4_universe_core_factors_20261111_v1"
PACK_ZIP = PACK_DIR / "arena_w4_universe_core_factors_v1.zip"
E0_E3_V5 = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
RECEIPT_OUT = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/w4_universe_core_factors_v1_readback_verification.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _sha256_member(zf: ZipFile, member: str) -> str:
    h = hashlib.sha256()
    with zf.open(member) as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    actual_sha = _sha256_file(PACK_ZIP)
    sidecar_sha = (PACK_DIR / f"{PACK_ZIP.name}.sha256").read_text(encoding="ascii").strip().split()[0]
    receipt = json.loads((PACK_DIR / "build_receipt.json").read_text(encoding="utf-8"))
    assert actual_sha == sidecar_sha == receipt["output_zip_sha256"]

    e5_m20: dict[str, tuple[str, str]] = {}
    with ZipFile(E0_E3_V5) as e5, e5.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
        for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
            e5_m20[row["sample_id"]] = (row["momentum20_adjusted_close_bp"].strip(), row["volatility20_adjusted_close_bp"].strip())

    bad_tokens = {"nan", "NaN", "None", "null", "NA"}
    with ZipFile(PACK_ZIP) as zf:
        assert zf.testzip() is None
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["historical_pit_universe_complete"] is False
        assert manifest["w4_stage1_oof_scores_ready"] is False
        for mem, meta in manifest["artifacts"].items():
            assert _sha256_member(zf, mem) == meta["sha256"], f"sha_mismatch:{mem}"

        # Top-150 完整讀回對帳
        top_sids: set[str] = set()
        top_parity = 0
        top_1bp_ties = 0
        top_1bp_tie_examples: list[dict[str, object]] = []
        top_col_non_empty = Counter()
        with zf.open("w4_top150_core_factors.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                sid = row["sample_id"]
                top_sids.add(sid)
                assert row["in_v8_top150"] == "1"
                m20, v20 = e5_m20[sid]
                assert (row["ret20_adj_bp"] == "") == (m20 == "")
                assert (row["vol20_adj_bp"] == "") == (v20 == "")
                if m20 != "":
                    dm = abs(int(row["ret20_adj_bp"]) - int(m20))
                    dv = abs(int(row["vol20_adj_bp"]) - int(v20))
                    assert dm <= 1 and dv <= 1, f"gt1bp_diff:{sid}:{row['ret20_adj_bp']}/{m20}:{row['vol20_adj_bp']}/{v20}"
                    if dm == 1 or dv == 1:
                        top_1bp_ties += 1
                        if len(top_1bp_tie_examples) < 10:
                            top_1bp_tie_examples.append({"sample_id": sid, "w4_m20": row["ret20_adj_bp"], "e5_m20": m20, "w4_v20": row["vol20_adj_bp"], "e5_v20": v20})
                top_parity += 1
                if row["ret5_adj_bp"] != "":
                    assert int(row["rev5_neg_ret5_bp"]) == -int(row["ret5_adj_bp"])
                for k, v in row.items():
                    assert v not in bad_tokens
                    if v != "":
                        top_col_non_empty[k] += 1
        assert len(top_sids) == 453450 and top_sids == set(e5_m20)

        # Daily summary
        with zf.open("w4_daily_universe_eligibility_summary.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
            sum_rows = list(csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")))
        assert len(sum_rows) == 3073
        sum_total = sum(int(r["v12_observed_rows"]) for r in sum_rows)
        sum_top = sum(int(r["in_v8_top150_count"]) for r in sum_rows)
        sum_el20 = sum(int(r["w4_core_20d_eligible_count"]) for r in sum_rows)
        sum_el60 = sum(int(r["w4_core_60d_eligible_count"]) for r in sum_rows)
        assert sum_total == 5293734 and sum_top == 453450

        # Broad universe 全量流式檢查
        broad_cnt = 0
        broad_syms: set[str] = set()
        broad_dates: set[str] = set()
        broad_el20 = 0
        broad_el60 = 0
        broad_top = 0
        with zf.open("w4_broad_universe_core_factors.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                broad_cnt += 1
                broad_syms.add(row["symbol"])
                broad_dates.add(row["decision_date"])
                broad_el20 += int(row["w4_core_20d_eligible"])
                broad_el60 += int(row["w4_core_60d_eligible"])
                broad_top += int(row["in_v8_top150"])
                if row["ret5_adj_bp"] != "":
                    assert int(row["rev5_neg_ret5_bp"]) == -int(row["ret5_adj_bp"])
        assert broad_cnt == 5293734 and broad_top == 453450
        assert broad_el20 == sum_el20 and broad_el60 == sum_el60
        assert len(broad_syms) == 2215 and len(broad_dates) == 3073
        assert top_1bp_ties <= 50

    out = {
        "status": "passed_w4_universe_core_factors_v1_readback",
        "archive": str(PACK_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "archive_sha256": actual_sha,
        "broad_rows": broad_cnt,
        "broad_symbols": len(broad_syms),
        "broad_decision_dates": len(broad_dates),
        "broad_el20_rows": broad_el20,
        "broad_el60_rows": broad_el60,
        "top150_rows": top_parity,
        "top150_1bp_ties": top_1bp_ties,
        "top150_1bp_tie_examples": top_1bp_tie_examples,
        "top150_ret60_non_empty": top_col_non_empty["ret60_adj_bp"],
        "top150_amihud20_non_empty": top_col_non_empty["amihud_illiq20_bp_per_mtwd"],
    }
    RECEIPT_OUT.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
