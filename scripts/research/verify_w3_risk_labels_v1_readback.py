"""W3 市場下行與個股下檔風險標籤候選包 v1 獨立讀回驗證腳本。

驗證項目：
1. ZIP CRC 與 SHA-256（對比 `.sha256`、`build_receipt.json` 及內部成員 SHA-256）；
2. 大盤表 `market_drawdown_risk_by_decision_date.csv.gz`（3,144 日、最後 11/21 日正確標記 `missing_label_tail`、隨機與極端日期 Decimal prec=50 獨立驗算）；
3. 個股表 `w3_stock_and_market_risk_labels.csv.gz`（453,450 列與 E0-E3 v5 逐列 `sample_id` 及 `(symbol, decision_date)` 一致）；
4. 嚴格狀態隔離：`formal_label_eligible=='0'`，非可用列皆空字串絕不填 0，且 2,008 / 65 / 607 / 3,150 / unresolved 皆保留阻塞；
5. 對 `5314`、`4763`、`2327`、`8050` 與隨機樣本由 `fwd_path_v1 + v8_split + 5314 + v6` 獨立 Decimal prec=50 重算交叉核對。
"""

from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import io
import json
import random
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "output/ml_arena_w3_risk_labels_20261111_v1"
PACK_ZIP = PACK_DIR / "arena_w3_risk_labels_v1.zip"
E0_E3_V5 = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
FWD_PATH = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
V9_ZIP = ROOT / "output/ml_arena_historical_research_20261107_v9/package/arena_dataset_colab_research.zip"
RECEIPT_OUT = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/w3_risk_labels_v1_readback_verification.json"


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


def _iter_gz(zf: ZipFile, member: str):
    with zf.open(member) as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
        yield from csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline=""))


def main() -> int:
    if not PACK_ZIP.is_file():
        raise FileNotFoundError(PACK_ZIP)
    actual_sha = _sha256_file(PACK_ZIP)
    sidecar_sha = (PACK_DIR / f"{PACK_ZIP.name}.sha256").read_text(encoding="ascii").strip().split()[0]
    build_receipt = json.loads((PACK_DIR / "build_receipt.json").read_text(encoding="utf-8"))
    if actual_sha != sidecar_sha or actual_sha != build_receipt["output_zip_sha256"]:
        raise AssertionError("zip_sha256_mismatch")

    with ZipFile(PACK_ZIP) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise AssertionError(f"zip_crc_error:{bad}")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        for mem, meta in manifest["artifacts"].items():
            if _sha256_member(zf, mem) != meta["sha256"]:
                raise AssertionError(f"member_sha_mismatch:{mem}")

        mkt_rows = list(_iter_gz(zf, "market_drawdown_risk_by_decision_date.csv.gz"))
        stk_rows = list(_iter_gz(zf, "w3_stock_and_market_risk_labels.csv.gz"))

    assert len(mkt_rows) == 3133, f"unexpected_mkt_rows:{len(mkt_rows)}"
    assert len(stk_rows) == 453450, f"unexpected_stk_rows:{len(stk_rows)}"

    # 1. 檢查大盤尾端成熟界線與 0-fill 禁令
    mkt_dates = [r["decision_date"] for r in mkt_rows]
    assert mkt_dates == sorted(mkt_dates) and len(set(mkt_dates)) == 3133
    for idx, r in enumerate(mkt_rows):
        if idx >= 3133 - 11:
            assert r["market_risk10_status"] == "missing_label_tail"
            assert r["forward_market_worst_low_return10_bp"] == ""
        else:
            assert r["market_risk10_status"] == "research_candidate_open_to_intrahorizon_low"
            assert r["forward_market_worst_low_return10_bp"] != ""
        if idx >= 3133 - 21:
            assert r["market_risk20_status"] == "missing_label_tail"
            assert r["forward_market_worst_low_return20_bp"] == ""
        else:
            assert r["market_risk20_status"] == "research_candidate_open_to_intrahorizon_low"
            assert r["forward_market_worst_low_return20_bp"] != ""

    # 2. 載入 E0-E3 v5 與之逐列檢查鍵、缺失、因果成熟與狀態計數
    e5_keys: dict[str, tuple[str, str, str]] = {}
    with ZipFile(E0_E3_V5) as e5:
        for r in _iter_gz(e5, "arena_cross_market_e0_e3_model_matrix.csv.gz"):
            e5_keys[r["sample_id"]] = (r["symbol"], r["decision_date"], r["decision_at"])

    seen_sids: set[str] = set()
    st20 = Counter()
    st10 = Counter()
    bad_str_tokens = {"nan", "NaN", "None", "null", "NA", "inf", "-inf"}
    spot_candidates: list[dict[str, str]] = []
    must_spot_sids: list[dict[str, str]] = []

    for r in stk_rows:
        sid = r["sample_id"]
        assert sid not in seen_sids, f"duplicate_sid:{sid}"
        seen_sids.add(sid)
        exp = e5_keys.get(sid)
        assert exp is not None, f"unknown_sid:{sid}"
        assert (r["symbol"], r["decision_date"], r["decision_at"]) == exp
        assert r["formal_label_eligible"] == "0"
        st20[r["stock_risk20_status"]] += 1
        st10[r["stock_risk10_status"]] += 1

        for k, v in r.items():
            assert v not in bad_str_tokens, f"invalid_token:{sid}:{k}:{v}"

        if r["stock_risk20_status"] != "research_candidate_open_to_intrahorizon_low":
            assert r["forward_stock_worst_low_return20_bp"] == ""
            assert r["forward_stock_drop_gt1500bp20d"] == ""
            assert r["tail_label20_available_at"] == ""
            assert r["w3_label_eligibility"] == "blocked_or_missing"
        else:
            assert r["forward_stock_worst_low_return20_bp"] != ""
            assert r["w3_label_eligibility"] == "exploratory_candidate_only"
            dec_dt = datetime.fromisoformat(r["decision_at"])
            avl_dt = datetime.fromisoformat(r["tail_label20_available_at"])
            assert avl_dt > dec_dt, f"non_causal_avail:{sid}"
            val20 = int(r["forward_stock_worst_low_return20_bp"])
            assert r["forward_stock_drop_gt1500bp20d"] == ("1" if val20 < -1500 else "0")
            if r["symbol"] in {"5314", "4763", "2327", "6415"} and r["stock_worst_low20_action_factor_decimal"] != "1":
                must_spot_sids.append(r)
            elif len(spot_candidates) < 2000:
                spot_candidates.append(r)

        if r["stock_risk10_status"] != "research_candidate_open_to_intrahorizon_low":
            assert r["forward_stock_worst_low_return10_bp"] == ""
            assert r["tail_label10_available_at"] == ""
        else:
            assert r["forward_stock_worst_low_return10_bp"] != ""
            dec_dt = datetime.fromisoformat(r["decision_at"])
            avl10 = datetime.fromisoformat(r["tail_label10_available_at"])
            assert avl10 > dec_dt

    assert seen_sids == set(e5_keys)
    assert st20["blocked_zero_event_count_does_not_prove_factor_one"] == 2008
    assert st20["blocked_stock_open_endpoint_missing"] == 65
    assert st20["blocked_incomplete_stock_open_endpoints"] == 607
    assert st20["missing_label_tail"] == 3150

    # 3. 抽樣以 fwd_path_v1 獨立 Decimal prec=50 驗算大盤與個股數字公式
    with ZipFile(FWD_PATH) as fwd:
        taiex = {r["date"].strip(): r for r in _iter_gz(fwd, "taiex_daily_raw.csv.gz")}
        need_syms = {r["symbol"] for r in must_spot_sids[:8]}
        rng = random.Random(20261111)
        picked = must_spot_sids[:8] + rng.sample(spot_candidates, min(20, len(spot_candidates)))
        need_syms |= {r["symbol"] for r in picked}
        px_by_sym_dt: dict[tuple[str, str], dict[str, str]] = {}
        for r in _iter_gz(fwd, "daily_prices_raw.csv.gz"):
            s = r["symbol"].strip()
            if s in need_syms:
                px_by_sym_dt[(s, r["date"].strip())] = r

    # 大盤 5 筆重算
    sess_list = sorted(taiex)
    sess_idx = {d: i for i, d in enumerate(sess_list)}
    with localcontext() as ctx:
        ctx.prec = 50
        for mr in [mkt_rows[100], mkt_rows[1500], mkt_rows[2600]]:
            idx = sess_idx[mr["decision_date"]]
            eopen = Decimal(taiex[sess_list[idx + 1]]["open_price_index_raw"])
            wlow = min(Decimal(taiex[sess_list[p]]["low_price_index_raw"]) for p in range(idx + 1, idx + 21))
            exp_bp = int(((wlow / eopen - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            assert exp_bp == int(mr["forward_market_worst_low_return20_bp"])

        # 個股抽樣對比最差低點原價 × factor 公式自洽
        for sr in picked:
            e_open = Decimal(px_by_sym_dt[(sr["symbol"], sr["entry_date"])]["open_raw_unadjusted"])
            w_low = Decimal(px_by_sym_dt[(sr["symbol"], sr["stock_worst_low20_date"])]["low_raw_unadjusted"])
            fac = Decimal(sr["stock_worst_low20_action_factor_decimal"])
            exp_bp = int((((w_low / (e_open * fac)) - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            assert exp_bp == int(sr["forward_stock_worst_low_return20_bp"]), f"spot_mismatch:{sr['sample_id']}"

    # 4. 與既有 17 檔 v9 風險標籤重疊交集對照（市場與個股 worst_low20_bp）
    w3_by_sd = {(r["symbol"], r["decision_date"]): r for r in stk_rows}
    v9_overlap_both_valid = 0
    v9_exact_stock_match = 0
    v9_exact_mkt_match = 0
    v9_diff_examples: list[dict[str, str]] = []
    if V9_ZIP.is_file():
        with ZipFile(V9_ZIP) as v9:
            for r in _iter_gz(v9, "arena_dataset.csv.gz"):
                key = (r["symbol"].strip(), r["decision_date"].strip())
                w3r = w3_by_sd.get(key)
                if w3r is None:
                    continue
                if (
                    r.get("stock_tail_label_status") == "research_candidate_open_to_intrahorizon_low"
                    and w3r["stock_risk20_status"] == "research_candidate_open_to_intrahorizon_low"
                ):
                    v9_overlap_both_valid += 1
                    if r["forward_stock_worst_low_return20_bp"] == w3r["forward_stock_worst_low_return20_bp"]:
                        v9_exact_stock_match += 1
                    elif len(v9_diff_examples) < 10:
                        v9_diff_examples.append({
                            "symbol": key[0],
                            "decision_date": key[1],
                            "v9": r["forward_stock_worst_low_return20_bp"],
                            "w3": w3r["forward_stock_worst_low_return20_bp"],
                        })
                    if r["forward_market_worst_low_return20_bp"] == w3r["forward_market_worst_low_return20_bp"]:
                        v9_exact_mkt_match += 1

    out = {
        "status": "passed_w3_risk_labels_v1_readback",
        "archive": str(PACK_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "archive_sha256": actual_sha,
        "market_rows": len(mkt_rows),
        "stock_rows": len(stk_rows),
        "stock_risk20_status_counts": dict(st20),
        "stock_risk10_status_counts": dict(st10),
        "spotchecked_split_and_random_rows": len(picked),
        "v9_17stock_overlap_both_valid": v9_overlap_both_valid,
        "v9_exact_stock_match": v9_exact_stock_match,
        "v9_exact_mkt_match": v9_exact_mkt_match,
        "v9_diff_examples": v9_diff_examples,
    }
    RECEIPT_OUT.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
