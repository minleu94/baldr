#!/usr/bin/env python3
"""建置 TPEx 4743 (合一) 2014-08-25 權利候選旁表 v2（補齊 2014-08-29 官方開盤與 MOPS 佐證）。

本建置器嚴格保持唯讀輸入（v8、forward_price_path_v1、4743 v1 條款/候選旁表）不可變，
將由三大官方 TPEx 端點擷取確認的 4743/2014-08-29 開盤價 63.80 與 MOPS 公告條款佐證納入
獨立版本化輸出 `output/arena_tpex_rights_label_candidates_4743_20140825_v2(.zip)`，
使 `4743:2014-08-25` 全數 20 組樣本－事件配對達成精確候選標籤重算，未解視窗降為 0。
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V8_ZIP = ROOT / "output" / "ml_arena_liquid150_open_recovered_20261109_v8" / "arena_liquid150_full_candidate_matrix_v8.zip"
FWD_ZIP = ROOT / "output" / "ml_arena_liquid150_forward_price_path_20261109_v1" / "arena_liquid150_forward_price_path_v1.zip"
TERMS_ZIP = ROOT / "output" / "arena_tpex_rights_terms_4743_20140825_v1.zip"
V1_ZIP = ROOT / "output" / "arena_tpex_rights_label_candidates_4743_20140825_v1.zip"
CAPTURE_DIR = ROOT / "output" / "arena_tpex_open_4743_20140829_v1"

OUT_DIR = ROOT / "output" / "arena_tpex_rights_label_candidates_4743_20140825_v2"
OUT_ZIP = ROOT / "output" / "arena_tpex_rights_label_candidates_4743_20140825_v2.zip"

EVENT_KEY = "4743:2014-08-25"
TARGET_SYMBOL = "4743"
RECOVERED_DATE = "2014-08-29"
EXPECTED_V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_FWD_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"
EXPECTED_TERMS_SHA256 = "344389dca7785294cea8799ca49de528858e8a0ad2782657880a8edc5afeeb7c"
EXPECTED_V1_SHA256 = "62a0a0224c290f814243a5f67207be947a52918ddcb32ab2ef27e8ec379c8045"

PAIR_FIELDS = [
    "sample_id",
    "decision_date",
    "decision_at",
    "symbol",
    "entry_date",
    "exit_date",
    "event_key",
    "source_event_id",
    "event_type",
    "action_label",
    "effective_date",
    "sample_event_count",
    "entry_stock_open_raw",
    "exit_stock_open_raw",
    "entry_taiex_price_index_open",
    "exit_taiex_price_index_open",
    "entry_taiex_total_return_open_proxy",
    "exit_taiex_total_return_open_proxy",
    "benchmark_total_return_open_proxy_basis",
    "parent_adjustment_factor",
    "candidate_stock_action_factor_product_decimal",
    "parent_label_status",
    "parent_forward_excess_return_total_return_bp",
    "candidate_label_status",
    "candidate_label_available_at",
    "candidate_stock_total_return_bp",
    "candidate_benchmark_price_return_bp",
    "candidate_forward_excess_return_price_index_bp",
    "candidate_benchmark_total_return_bp",
    "candidate_forward_excess_return_total_return_bp",
    "terms_package_sha256",
    "terms_event_state",
    "historical_pit_qualified",
]

UNRESOLVED_FIELDS = [
    "sample_id",
    "event_key",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "source_event_id",
    "missing_stock_open_key",
    "stock_open_status",
    "parent_label_status",
    "resolution_blocker",
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _round_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _compute_targets(
    stock_entry: Decimal,
    stock_exit: Decimal,
    price_entry: Decimal,
    price_exit: Decimal,
    tri_entry: Decimal,
    tri_exit: Decimal,
    factor: Decimal,
) -> dict[str, int]:
    """使用 Decimal(prec=50) 與先減後四捨五入 (ROUND_HALF_EVEN) 重算五項候選報酬指標 (bp)。"""
    with localcontext() as ctx:
        ctx.prec = 50
        stock_ratio = stock_exit / (stock_entry * factor)
        price_ratio = price_exit / price_entry
        tri_ratio = tri_exit / tri_entry
        return {
            "candidate_stock_total_return_bp": _round_bp((stock_ratio - Decimal("1")) * Decimal("10000")),
            "candidate_benchmark_price_return_bp": _round_bp((price_ratio - Decimal("1")) * Decimal("10000")),
            "candidate_forward_excess_return_price_index_bp": _round_bp((stock_ratio - price_ratio) * Decimal("10000")),
            "candidate_benchmark_total_return_bp": _round_bp((tri_ratio - Decimal("1")) * Decimal("10000")),
            "candidate_forward_excess_return_total_return_bp": _round_bp((stock_ratio - tri_ratio) * Decimal("10000")),
        }


def _verify_recovered_open_from_raw(capture_manifest: dict) -> Decimal:
    """從 3 個官方 TPEx 原始 JSON 驗證 4743/2014-08-29 開盤價一致且正數。"""
    opens: dict[str, Decimal] = {}
    for req in capture_manifest["tpex_requests"]:
        raw_path = CAPTURE_DIR / req["raw_path"]
        raw_bytes = raw_path.read_bytes()
        if _sha256_bytes(raw_bytes) != req["sha256"]:
            raise ValueError(f"TPEx 原始回應 SHA-256 驗證失敗: {raw_path}")
        payload = json.loads(raw_bytes.decode("utf-8"))
        if payload.get("stat") != "ok":
            raise ValueError(f"TPEx stat 非 ok: {raw_path}")
        sid = req["source_id"]
        matched = []
        for tbl in payload.get("tables", []):
            fields = tbl.get("fields") or []
            for row in tbl.get("data", []):
                if sid == "tpex_tradingStock_4743_201408" and row and str(row[0]).strip() == "103/08/29":
                    open_idx = [i for i, c in enumerate(fields) if "開盤" in c][0]
                    matched.append(Decimal(str(row[open_idx]).replace(",", "").strip()))
                elif sid != "tpex_tradingStock_4743_201408" and row and str(row[0]).strip() == TARGET_SYMBOL:
                    open_idx = [i for i, c in enumerate(fields) if "開盤" in c][0]
                    matched.append(Decimal(str(row[open_idx]).replace(",", "").strip()))
        if len(matched) != 1 or matched[0] <= 0:
            raise ValueError(f"TPEx {sid} 未取得唯一正開盤價: {matched}")
        opens[sid] = matched[0]
    unique_vals = set(opens.values())
    if len(unique_vals) != 1:
        raise ValueError(f"TPEx 三來源開盤價不一致: {opens}")
    return next(iter(unique_vals))


def _verify_mops_notices(capture_manifest: dict) -> dict:
    """驗證 MOPS 3 筆 4743 公告原始 HTML 並擷取現金／無償配股／員工紅利條款。"""
    checked = {}
    for req in capture_manifest["mops_requests"]:
        raw_path = CAPTURE_DIR / req["raw_path"]
        raw_bytes = raw_path.read_bytes()
        if _sha256_bytes(raw_bytes) != req["sha256"]:
            raise ValueError(f"MOPS 原始回應 SHA-256 驗證失敗: {raw_path}")
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw_bytes.decode("utf-8", errors="replace"))).strip()
        checked[req["source_id"]] = {"sha256": req["sha256"], "bytes": len(raw_bytes), "clean_text": text}

    t_ex = checked["mops_4743_20140807_141111_exright_record_date"]["clean_text"]
    t_div = checked["mops_4743_20140506_154350_dividend_board"]["clean_text"]
    t_cap = checked["mops_4743_20140506_165320_capitalization_board"]["clean_text"]
    assert "4743" in t_ex and "103/08/25" in t_ex and "0.2元" in t_ex and "1.8元" in t_ex
    assert "0.20000000" in t_div and "1.80000000" in t_div and "股票紅利金額(元)：0" in t_div
    assert "每仟股無償配發180股" in t_cap and "23,183,100股" in t_cap
    return {
        "schema_version": "baldr.arena.tpex_4743_mops_corroboration.v1",
        "event_key": EVENT_KEY,
        "cash_dividend_per_share": "0.20000000",
        "free_stock_per_share_ntd": "1.80000000",
        "free_stock_shares_per_1000": "180",
        "employee_stock_bonus_ntd": "0",
        "cash_capital_increase": "none",
        "ex_right_dividend_date_roc": "103/08/25",
        "mops_records": [
            {"source_id": k, "sha256": v["sha256"], "bytes": v["bytes"]} for k, v in checked.items()
        ],
    }


def main() -> None:
    if OUT_DIR.exists() or OUT_ZIP.exists():
        raise FileExistsError(f"拒絕覆寫已存在產物: {OUT_DIR} / {OUT_ZIP}")
    for inp, exp in [
        (V8_ZIP, EXPECTED_V8_SHA256),
        (FWD_ZIP, EXPECTED_FWD_SHA256),
        (TERMS_ZIP, EXPECTED_TERMS_SHA256),
        (V1_ZIP, EXPECTED_V1_SHA256),
    ]:
        actual = _sha256_file(inp)
        if actual != exp:
            raise ValueError(f"輸入檔 SHA-256 不符 {inp}: {actual} != {exp}")

    capture_manifest = json.loads((CAPTURE_DIR / "capture_manifest.json").read_text(encoding="utf-8"))
    recovered_open_dec = _verify_recovered_open_from_raw(capture_manifest)
    mops_corroboration = _verify_mops_notices(capture_manifest)

    with zipfile.ZipFile(TERMS_ZIP) as zt:
        terms_review = json.loads(zt.read("event_terms_review.json").decode("utf-8"))
    factor_dec = Decimal(terms_review["formula_review"]["parent_adjustment_factor"])
    rights_source_id = terms_review["source_event_id"]

    # 讀取 v8 權利視窗與基準端點
    with zipfile.ZipFile(V8_ZIP) as z8:
        with gzip.open(z8.open("rights_unknown_sample_events.csv.gz"), "rt", encoding="utf-8-sig") as f:
            event_pairs = [
                r
                for r in csv.DictReader(f)
                if r["symbol"] == TARGET_SYMBOL and r["effective_date"] == "2014-08-25"
            ]
        needed_sids = {r["sample_id"] for r in event_pairs}
        matrix_rows = {}
        with gzip.open(z8.open("arena_liquid150_full_candidate_matrix.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["sample_id"] in needed_sids:
                    matrix_rows[r["sample_id"]] = r
        bench = {}
        with gzip.open(z8.open("benchmark_daily_endpoints.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                bench[r["session_date"]] = r

    # 讀取 v1 既有 19 筆做逐欄比對，並從 forward_price_path_v1 讀取其餘正開盤價
    fwd_opens: dict[tuple[str, str], str] = {}
    with zipfile.ZipFile(FWD_ZIP) as zf:
        with gzip.open(zf.open("daily_prices_raw.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["symbol"] == TARGET_SYMBOL and r["date"].startswith("2014-"):
                    fwd_opens[(r["symbol"], r["date"])] = r["open_raw_unadjusted"]

    with zipfile.ZipFile(V1_ZIP) as zv1:
        v1_rows = {
            r["sample_id"]: r
            for r in csv.DictReader(io.TextIOWrapper(zv1.open("rights_label_candidates.csv"), encoding="utf-8-sig"))
        }

    candidates_out = []
    for p in event_pairs:
        sid = p["sample_id"]
        mr = matrix_rows[sid]
        assert mr["label_status"] == "excluded_rights_consideration_unknown_in_holding_window"
        assert p["sample_event_count"] == "1" and mr["action_event_count_holding20"] == "1"
        assert p["entry_date"] < p["effective_date"] <= p["exit_date"]
        assert Decimal(p["adjustment_factor"]) == factor_dec

        entry_open_raw = fwd_opens.get((TARGET_SYMBOL, p["entry_date"]))
        if p["exit_date"] == RECOVERED_DATE:
            exit_open_raw = str(recovered_open_dec)
        else:
            exit_open_raw = fwd_opens.get((TARGET_SYMBOL, p["exit_date"]))
        assert entry_open_raw and exit_open_raw

        b_in = bench[p["entry_date"]]
        b_out = bench[p["exit_date"]]
        targets = _compute_targets(
            Decimal(entry_open_raw),
            Decimal(exit_open_raw),
            Decimal(b_in["taiex_price_index_open"]),
            Decimal(b_out["taiex_price_index_open"]),
            Decimal(b_in["total_return_index_open_proxy"]),
            Decimal(b_out["total_return_index_open_proxy"]),
            factor_dec,
        )

        # 若該列於 v1 已存在，驗證重算與 v1 完全一致
        if sid in v1_rows:
            r1 = v1_rows[sid]
            for k, val in targets.items():
                assert str(val) == r1[k], f"v1 不一致 {sid} {k}: {val} != {r1[k]}"

        row_dict = {
            "sample_id": sid,
            "decision_date": p["decision_date"],
            "decision_at": mr["decision_at"],
            "symbol": TARGET_SYMBOL,
            "entry_date": p["entry_date"],
            "exit_date": p["exit_date"],
            "event_key": EVENT_KEY,
            "source_event_id": rights_source_id,
            "event_type": p["event_type"],
            "action_label": p["action_label"],
            "effective_date": p["effective_date"],
            "sample_event_count": p["sample_event_count"],
            "entry_stock_open_raw": entry_open_raw,
            "exit_stock_open_raw": exit_open_raw,
            "entry_taiex_price_index_open": b_in["taiex_price_index_open"],
            "exit_taiex_price_index_open": b_out["taiex_price_index_open"],
            "entry_taiex_total_return_open_proxy": b_in["total_return_index_open_proxy"],
            "exit_taiex_total_return_open_proxy": b_out["total_return_index_open_proxy"],
            "benchmark_total_return_open_proxy_basis": b_in["total_return_index_open_proxy_basis"],
            "parent_adjustment_factor": str(factor_dec),
            "candidate_stock_action_factor_product_decimal": str(factor_dec),
            "parent_label_status": mr["label_status"],
            "parent_forward_excess_return_total_return_bp": mr["forward_excess_return_total_return_bp"],
            "candidate_label_status": "research_candidate_scoped_action_total_return_excess",
            "candidate_label_available_at": f"{p['exit_date']}T09:05:00+08:00",
            "candidate_stock_total_return_bp": str(targets["candidate_stock_total_return_bp"]),
            "candidate_benchmark_price_return_bp": str(targets["candidate_benchmark_price_return_bp"]),
            "candidate_forward_excess_return_price_index_bp": str(targets["candidate_forward_excess_return_price_index_bp"]),
            "candidate_benchmark_total_return_bp": str(targets["candidate_benchmark_total_return_bp"]),
            "candidate_forward_excess_return_total_return_bp": str(targets["candidate_forward_excess_return_total_return_bp"]),
            "terms_package_sha256": EXPECTED_TERMS_SHA256,
            "terms_event_state": "official_tpex_event_exact_mops_corroborated",
            "historical_pit_qualified": "False",
        }
        candidates_out.append(row_dict)

    assert len(candidates_out) == 20

    # 寫入版本化目錄與打包 ZIP
    (OUT_DIR / "sources" / "tpex_4743_20140829_open_and_mops_capture" / "raw").mkdir(parents=True, exist_ok=False)
    (OUT_DIR / "sources" / "tpex_4743_20140825_terms_v1.zip").write_bytes(TERMS_ZIP.read_bytes())
    cap_dst = OUT_DIR / "sources" / "tpex_4743_20140829_open_and_mops_capture"
    (cap_dst / "capture_manifest.json").write_bytes((CAPTURE_DIR / "capture_manifest.json").read_bytes())
    for item in (CAPTURE_DIR / "raw").iterdir():
        (cap_dst / "raw" / item.name).write_bytes(item.read_bytes())

    with (OUT_DIR / "rights_label_candidates.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PAIR_FIELDS)
        w.writeheader()
        w.writerows(candidates_out)

    with (OUT_DIR / "unresolved_event_windows.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=UNRESOLVED_FIELDS)
        w.writeheader()

    (OUT_DIR / "mops_corroboration_summary.json").write_text(
        json.dumps(mops_corroboration, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    readme_text = (
        "# Baldr TPEx 4743 (2014-08-25) 權利事件候選標籤旁表 v2\n\n"
        "- 事件鍵：`4743:2014-08-25`（20 組配對，全數重算為 `research_candidate_scoped_action_total_return_excess`，未解視窗 `0` 筆）。\n"
        "- 與 v1 差異：透過官方 TPEx `tradingStock`、`afterTrading/otc`、`afterTrading/dailyQuotes` 三端點原始回應一致補齊 `4743:2014-08-29` 開盤價 `63.80`，"
        "補齊原先缺端點樣本 `observed-4743-2014-07-31`；並補附 MOPS ROC 103 年三份原始公告（無員工股票紅利、無現金增資、現金股利 0.2 元、無償配股 180 股/千股）。\n"
        "- 不動界線：不覆寫 `v8`、`E0–E3 v4` 或 `4743 v1`；`historical_pit_qualified = False`、`formal_label_eligible_rows_added = 0`。\n"
    )
    (OUT_DIR / "README.md").write_text(readme_text, encoding="utf-8")

    # 計算成員雜湊並產生 manifest.json（暫不包含 package_readback.json 以免循環依賴）
    member_files = sorted(p for p in OUT_DIR.rglob("*") if p.is_file())
    members_meta = {}
    for mf in member_files:
        rel = mf.relative_to(OUT_DIR).as_posix()
        members_meta[rel] = {"bytes": mf.stat().st_size, "sha256": _sha256_file(mf)}

    manifest = {
        "schema_version": "baldr.arena.tpex_rights_label_candidates.v2",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "event_key": EVENT_KEY,
        "parent_v8_archive_sha256": EXPECTED_V8_SHA256,
        "raw_forward_path_archive_sha256": EXPECTED_FWD_SHA256,
        "terms_archive_sha256": EXPECTED_TERMS_SHA256,
        "supersedes_v1_archive_sha256": EXPECTED_V1_SHA256,
        "recovered_endpoint": {
            "stock_date_key": f"{TARGET_SYMBOL}:{RECOVERED_DATE}",
            "sample_id": "observed-4743-2014-07-31",
            "stock_open_raw": str(recovered_open_dec),
            "verified_tpex_sources": [r["source_id"] for r in capture_manifest["tpex_requests"]],
        },
        "counts": {
            "source_event_windows": 20,
            "candidate_rows": 20,
            "unresolved_windows": 0,
            "stock_price_endpoints_expected": 40,
            "stock_price_endpoints_found": 40,
            "benchmark_dates_expected": 40,
            "benchmark_dates_found": 40,
            "formal_label_eligible_rows_added": 0,
        },
        "qualification": {
            "parent_archive_modified": False,
            "parent_statuses_changed": False,
            "formal_database_written": False,
            "historical_pit_qualified": False,
            "global_source_action_coverage_complete": False,
            "global_label_comparability_gate_passed": False,
            "training_or_cloud_upload_performed": False,
        },
        "members": members_meta,
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 打包 ZIP 後獨立讀回驗證
    all_to_zip = sorted(p for p in OUT_DIR.rglob("*") if p.is_file())
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
        for mf in all_to_zip:
            zout.write(mf, arcname=mf.relative_to(OUT_DIR).as_posix())

    zip_sha = _sha256_file(OUT_ZIP)
    with zipfile.ZipFile(OUT_ZIP, "r") as zin:
        bad = zin.testzip()
        if bad is not None:
            raise ValueError(f"ZIP CRC 損壞: {bad}")
        read_manifest = json.loads(zin.read("manifest.json").decode("utf-8"))
        for rel, meta in read_manifest["members"].items():
            raw = zin.read(rel)
            assert len(raw) == meta["bytes"] and _sha256_bytes(raw) == meta["sha256"]
        read_rows = list(csv.DictReader(io.TextIOWrapper(io.BytesIO(zin.read("rights_label_candidates.csv")), encoding="utf-8-sig")))
        read_unres = list(csv.DictReader(io.TextIOWrapper(io.BytesIO(zin.read("unresolved_event_windows.csv")), encoding="utf-8-sig")))
        assert len(read_rows) == 20 and len(read_unres) == 0
        recov = [r for r in read_rows if r["sample_id"] == "observed-4743-2014-07-31"][0]

    readback = {
        "schema_version": "baldr.arena.tpex_rights_label_candidates_readback.v2",
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "zip_path": OUT_ZIP.relative_to(ROOT).as_posix(),
        "zip_bytes": OUT_ZIP.stat().st_size,
        "zip_sha256": zip_sha,
        "crc_check_passed": True,
        "candidate_row_count": len(read_rows),
        "unresolved_row_count": len(read_unres),
        "recovered_sample_row": recov,
        "formal_label_eligible_rows_added": 0,
        "historical_pit_qualified": False,
    }
    (OUT_DIR / "package_readback.json").write_text(json.dumps(readback, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Built", OUT_ZIP, "bytes=", OUT_ZIP.stat().st_size, "sha256=", zip_sha)
    print("Recovered observed-4743-2014-07-31:", recov)


if __name__ == "__main__":
    main()
