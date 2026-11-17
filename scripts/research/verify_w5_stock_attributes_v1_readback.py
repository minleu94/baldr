"""獨立讀回驗證 W5 個股屬性與雙條件分組包 v1。"""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
from decimal import Decimal, ROUND_HALF_EVEN
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
E0_E3_V5 = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
PACK_DIR = ROOT / "output/ml_arena_w5_stock_attributes_20261111_v1"
PACK_ZIP = PACK_DIR / "arena_w5_stock_attributes_v1.zip"
RECEIPT_OUT = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/w5_stock_attributes_v1_readback_verification.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _sha256_member(zf: ZipFile, member: str) -> str:
    h = hashlib.sha256()
    with zf.open(member) as raw:
        for blk in iter(lambda: raw.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    actual_sha = _sha256_file(PACK_ZIP)
    sidecar_sha = (PACK_DIR / f"{PACK_ZIP.name}.sha256").read_text(encoding="ascii").strip().split()[0]
    receipt = json.loads((PACK_DIR / "build_receipt.json").read_text(encoding="utf-8"))
    assert actual_sha == sidecar_sha == receipt["output_zip_sha256"]

    e5_order: list[tuple[str, str, str, str, str]] = []
    with ZipFile(E0_E3_V5) as e5, e5.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
        for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
            e5_order.append((
                r["sample_id"].strip(),
                r["symbol"].strip(),
                r["decision_date"].strip(),
                r["turnover_amount_average20_twd"].strip(),
                r["volatility20_adjusted_close_bp"].strip(),
            ))

    bad_tokens = {"nan", "NaN", "None", "null", "NA"}
    mcap_stats = Counter()
    asset_cls_cnt = Counter()
    same_mcap_liq = 0
    same_mcap_vol = 0
    tercile_by_date_m: dict[str, Counter[str]] = defaultdict(Counter)
    tercile_by_date_l: dict[str, Counter[str]] = defaultdict(Counter)
    tercile_by_date_v: dict[str, Counter[str]] = defaultdict(Counter)
    era_checks: dict[str, list[tuple[str, int, str]]] = defaultdict(list)

    with ZipFile(PACK_ZIP) as zf:
        assert zf.testzip() is None
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["w5_model_calibration_ready"] is False
        assert manifest["today_shares_backfill_prohibited"] is True
        assert manifest["liquidity_volatility_separate_from_mcap"] is True
        for mem, meta in manifest["artifacts"].items():
            assert _sha256_member(zf, mem) == meta["sha256"], f"member_sha_mismatch:{mem}"

        with zf.open("w5_stock_attributes_by_sample.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
            rows_cnt = 0
            for idx, r in enumerate(csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline=""))):
                rows_cnt += 1
                exp_sid, exp_sym, exp_day, exp_turn, exp_vol = e5_order[idx]
                assert r["sample_id"] == exp_sid and r["symbol"] == exp_sym and r["decision_date"] == exp_day
                assert r["turnover_amount_average20_twd"] == exp_turn
                assert r["volatility20_adjusted_close_bp"] == exp_vol
                for k, v in r.items():
                    assert v not in bad_tokens, f"bad_token:{exp_sid}:{k}={v}"

                mcap_stats[r["mcap_status"]] += 1
                asset_cls_cnt[r["asset_class"]] += 1

                if r["historical_shares_candidate"] != "":
                    sh = int(r["historical_shares_candidate"])
                    assert sh > 0
                    assert r["shares_snapshot_date"] < exp_day
                    assert r["shares_available_at"] <= r["decision_at"]
                    expected_mcap = int((Decimal(r["close_raw_twd"]) * Decimal(sh)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                    assert int(r["historical_mcap_twd"]) == expected_mcap

                if r["asset_class"] in {"etf", "tdr"}:
                    assert r["mcap_tercile_common_stock_only"] == ""
                else:
                    assert r["mcap_tercile_common_stock_only"] in {"1", "2", "3"}

                if r["mcap_tercile"] == r["liquidity_tercile"]:
                    same_mcap_liq += 1
                if r["mcap_tercile"] == r["volatility_tercile"]:
                    same_mcap_vol += 1
                tercile_by_date_m[exp_day][r["mcap_tercile"]] += 1
                tercile_by_date_l[exp_day][r["liquidity_tercile"]] += 1
                tercile_by_date_v[exp_day][r["volatility_tercile"]] += 1

                if exp_sym in {"2327", "6415", "4763", "6548", "2311", "2888", "3474", "2881", "0050", "9103"}:
                    era_checks[exp_sym].append((exp_day, int(r["historical_shares_candidate"]), r["mcap_status"]))

        assert rows_cnt == 453450
        with zf.open("w5_historical_shares_panel_reference.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
            panel_cnt = sum(1 for _ in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")))
        assert panel_cnt == manifest["counts"]["panel_reference_rows"]

    for d_map in (tercile_by_date_m, tercile_by_date_l, tercile_by_date_v):
        assert len(d_map) == 3023
        for day, cnts in d_map.items():
            assert set(cnts.keys()) == {"1", "2", "3"}, f"incomplete_terciles:{day}:{cnts}"
            assert max(cnts.values()) - min(cnts.values()) <= 1, f"unbalanced_tercile:{day}:{cnts}"

    # 嚴禁今日股數回填：查驗減資／分割前後實際歷史股數變化
    pre_2327_2014 = [s for d, s, _ in era_checks["2327"] if d < "2014-08-01"]
    pre_2327 = [s for d, s, _ in era_checks["2327"] if "2015-01-01" <= d < "2025-08-25"]
    post_2327 = [s for d, s, _ in era_checks["2327"] if d > "2025-08-25"]
    assert pre_2327_2014 and max(pre_2327_2014) > 2_000_000_000
    assert pre_2327 and max(pre_2327) < 700_000_000 and post_2327 and min(post_2327) > 2_000_000_000

    pre_6415 = [s for d, s, _ in era_checks["6415"] if d < "2022-07-13"]
    post_6415 = [s for d, s, _ in era_checks["6415"] if d > "2022-07-13"]
    assert pre_6415 and max(pre_6415) < 120_000_000 and post_6415 and min(post_6415) > 350_000_000

    pre_4763 = [s for d, s, _ in era_checks["4763"] if d < "2025-06-30"]
    post_4763 = [s for d, s, _ in era_checks["4763"] if d > "2025-06-30"]
    assert pre_4763 and max(pre_4763) < 150_000_000 and post_4763 and min(post_4763) > 900_000_000

    for delisted_sym in ("2311", "2888", "3474"):
        assert len(era_checks[delisted_sym]) > 500

    assert same_mcap_liq < rows_cnt * 0.70
    assert same_mcap_vol < rows_cnt * 0.55

    out = {
        "status": "passed_w5_stock_attributes_v1_readback",
        "archive": str(PACK_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "archive_sha256": actual_sha,
        "rows_verified": rows_cnt,
        "panel_reference_rows": panel_cnt,
        "mcap_status_counts": dict(mcap_stats),
        "asset_class_counts": dict(asset_cls_cnt),
        "mcap_eq_liquidity_tercile_rows": same_mcap_liq,
        "mcap_eq_volatility_tercile_rows": same_mcap_vol,
        "spotcheck_counts": {k: len(v) for k, v in era_checks.items()},
        "spotcheck_2327_pre_max_post_min": [max(pre_2327), min(post_2327)],
        "spotcheck_6415_pre_max_post_min": [max(pre_6415), min(post_6415)],
        "spotcheck_4763_pre_max_post_min": [max(pre_4763), min(post_4763)],
    }
    RECEIPT_OUT.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
