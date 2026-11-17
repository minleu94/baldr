"""獨立受控讀回驗證 W1／W5 市場狀態側寫資料包 v2。"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
SIDECAR_V2_DIR = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2"
SIDECAR_V2_ZIP = SIDECAR_V2_DIR / "arena_w1_w5_market_regime_sidecar_v2.zip"
SIDECAR_V1_ZIP = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261109_v1/arena_w1_w5_market_regime_sidecar_v1.zip"
E0_E3_V5_ZIP = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
V12_ZIP = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
OUT_RECEIPT = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/w1_w5_sidecar_v2_readback_verification.json"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    if not SIDECAR_V2_ZIP.is_file():
        raise FileNotFoundError(SIDECAR_V2_ZIP)
    actual_zip_sha = _sha256_file(SIDECAR_V2_ZIP)
    sha_txt = (SIDECAR_V2_DIR / f"{SIDECAR_V2_ZIP.name}.sha256").read_text(encoding="ascii").strip()
    if not sha_txt.startswith(actual_zip_sha):
        raise AssertionError("sha256_sidecar_file_mismatch")

    with ZipFile(SIDECAR_V2_ZIP) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise AssertionError(f"zip_crc_error:{bad}")
        names = set(zf.namelist())
        expected_names = {"market_regime_by_decision_date.csv.gz", "manifest.json", "quality_report.md", "README.md"}
        if names != expected_names:
            raise AssertionError(f"unexpected_members:{names}")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        csv_bytes = zf.read("market_regime_by_decision_date.csv.gz")
        csv_sha = _sha256_bytes(csv_bytes)
        if csv_sha != manifest["artifact"]["sha256"]:
            raise AssertionError("csv_member_sha256_mismatch")

        with gzip.GzipFile(fileobj=io.BytesIO(csv_bytes), mode="rb") as gz:
            rows = list(csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8", newline="")))

    if len(rows) != 3073:
        raise AssertionError(f"unexpected_row_count:{len(rows)}")
    dates = [r["decision_date"] for r in rows]
    if dates != sorted(dates) or len(set(dates)) != 3073:
        raise AssertionError("dates_not_strictly_increasing_unique")

    # 驗證 Top-150 日期、E0-E3 v5 日期、W1/W5 v1 共用欄位逐列相等，以及 2024-01..04 無 Top-150 日期之寬度保持空白
    with ZipFile(SIDECAR_V1_ZIP) as v1z:
        with gzip.GzipFile(fileobj=v1z.open("market_regime_by_decision_date.csv.gz"), mode="rb") as gz:
            v1_rows = {
                f"{r['decision_date'][:4]}-{r['decision_date'][4:6]}-{r['decision_date'][6:]}": r
                for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline=""))
            }

    e5_dates: set[str] = set()
    with ZipFile(E0_E3_V5_ZIP) as e5z:
        with gzip.GzipFile(fileobj=e5z.open("arena_cross_market_e0_e3_model_matrix.csv.gz"), mode="rb") as gz:
            for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8", newline="")):
                e5_dates.add(r["decision_date"])

    top150_seen: set[str] = set()
    missing_breadth_days = 0
    legacy_cnt = 0
    split_cnt = 0
    warmup_cnt = 0
    for idx, r in enumerate(rows):
        day = r["decision_date"]
        assert r["decision_date_yyyymmdd"] == day.replace("-", "")
        assert r["decision_at"] == f"{day}T15:00:00+08:00"
        assert r["bfi_cutoff_eligibility"] == "unknown_intraday_publication_time"
        assert r["bfi_pit_qualified"] == "false"
        if r["bfi_source_regime"] == "foreign_legacy":
            legacy_cnt += 1
            assert r["market_foreign_legacy_net_amount_twd_lag1"] != ""
            assert r["market_foreign_ex_dealer_net_amount_twd_lag1"] == ""
            assert r["market_foreign_ex_dealer_net_amount_20d_z_milli_lag1"] == ""
        elif r["bfi_source_regime"] == "foreign_split_ex_dealer":
            split_cnt += 1
            assert r["market_foreign_ex_dealer_net_amount_twd_lag1"] != ""
            assert r["market_foreign_legacy_net_amount_twd_lag1"] == ""
            assert r["market_foreign_legacy_net_amount_20d_z_milli_lag1"] == ""
        else:
            raise AssertionError(f"unknown_regime:{r['bfi_source_regime']}")

        if idx < 59:
            warmup_cnt += 1
            assert r["w5_regime_2x2_causal"] == "missing_warmup"
            assert r["w5_regime_6quad_causal"] == "missing_warmup"
            assert r["taiex_vol20_causal_pct_rank_252d_bp"] == ""
        else:
            assert r["w5_regime_2x2_causal"] in {"bull_low_vol", "bull_high_vol", "bear_low_vol", "bear_high_vol"}
            assert r["w5_regime_6quad_causal"] in {
                "bull_low_vol", "bull_mid_vol", "bull_high_vol",
                "bear_low_vol", "bear_mid_vol", "bear_high_vol",
            }

        if r["in_v8_top150_decision_dates"] == "1":
            top150_seen.add(day)
            assert day in v1_rows
            assert r["market_breadth_60ma_bp"] == v1_rows[day]["market_breadth_60ma_bp"]
            assert r["taiex_price_return20_bp"] == v1_rows[day]["taiex_price_return20_bp"]
            assert r["taiex_realized_volatility20_bp"] == v1_rows[day]["taiex_realized_volatility20_bp"]
            assert r["taiex_price_return60_bp"] == v1_rows[day]["taiex_price_return60_bp"]
            assert r["market_foreign_legacy_net_amount_20d_z_milli_lag1"] == v1_rows[day]["market_foreign_legacy_net_amount_20d_z_milli_lag1"]
            assert r["market_foreign_ex_dealer_net_amount_20d_z_milli_lag1"] == v1_rows[day]["market_foreign_ex_dealer_net_amount_20d_z_milli_lag1"]
        else:
            assert r["market_breadth_60ma_bp"] == ""
            missing_breadth_days += 1

    assert top150_seen == e5_dates and len(top150_seen) == 3023
    assert missing_breadth_days == 50
    assert warmup_cnt == 59

    result = {
        "schema_version": "baldr.arena.w1_w5_sidecar_v2_readback.v1",
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "passed",
        "zip_path": str(SIDECAR_V2_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "zip_sha256": actual_zip_sha,
        "zip_bytes": SIDECAR_V2_ZIP.stat().st_size,
        "csv_member_sha256": csv_sha,
        "row_count": len(rows),
        "top150_date_match_count": len(top150_seen),
        "v12_only_missing_breadth_date_count": missing_breadth_days,
        "bfi_regime_counts": {"foreign_legacy": legacy_cnt, "foreign_split_ex_dealer": split_cnt},
        "w5_warmup_rows": warmup_cnt,
        "v1_parity_verified": True,
    }
    OUT_RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    OUT_RECEIPT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
