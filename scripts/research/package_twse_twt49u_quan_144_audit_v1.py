#!/usr/bin/env python3
"""封裝 TWSE TWT49U「權」類 144 個有鍵事件條款稽核產物並執行獨立讀回驗證。

讀取 `output/arena_twse_twt49u_quan_144_terms_audit_20261111_v1/` 的全部原始回應、
擷取紀錄與稽核 CSV/JSON，寫入 README 與完整 SHA-256 `manifest.json`，
打包為不可變 `arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip` 並驗證 CRC 與雜湊。
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AUDIT_DIR = ROOT / "output" / "arena_twse_twt49u_quan_144_terms_audit_20261111_v1"
OUT_ZIP = ROOT / "output" / "arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip"

EXPECTED_V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    if not AUDIT_DIR.exists():
        raise FileNotFoundError(f"找不到稽核目錄: {AUDIT_DIR}")
    if OUT_ZIP.exists():
        raise FileExistsError(f"拒絕覆寫已存在產物: {OUT_ZIP}")

    audit_manifest = json.loads((AUDIT_DIR / "audit_manifest.json").read_text(encoding="utf-8"))
    if audit_manifest["captured_events"] != 144 or audit_manifest["captured_pairs"] != 2268:
        raise ValueError(f"事件／配對數不符預期: {audit_manifest}")

    with (AUDIT_DIR / "twt49u_quan_144_event_audit.csv").open("r", encoding="utf-8-sig") as f:
        audit_rows = list(csv.DictReader(f))
    if len(audit_rows) != 144:
        raise ValueError(f"CSV 列數非 144: {len(audit_rows)}")

    for row in audit_rows:
        raw_path = AUDIT_DIR / row["raw_response_path"]
        if not raw_path.exists():
            raise FileNotFoundError(f"缺少原始回應檔: {raw_path}")
        if _sha256_file(raw_path) != row["raw_response_sha256"]:
            raise ValueError(f"原始回應 SHA-256 不符: {raw_path}")

    readme_path = AUDIT_DIR / "README.md"
    readme_text = (
        "# TWSE TWT49U「權」類 144 個有鍵事件詳細條款稽核包 v1\n\n"
        "- 範圍界定：由 v8 `rights_unknown_sample_events.csv.gz` 對應 `release_v4/.../year=YYYY/response.json` "
        "具查詢鍵（`詳細資料` `<代號>,<YYYYMMDD>`）之 **144 個事件／2,268 組樣本－事件配對**。\n"
        "- 全數擷取：分 6 批（每批 24 事件）查詢官方 `https://www.twse.com.tw/rwd/zh/exRight/TWT49UDetail`，"
        "**144/144 皆回傳 HTTP 200 JSON (`stat=\"ok\"`)**，逐筆保留原始回應、SHA-256、12 欄解析結果及對應樣本。\n"
        "- 公式核對結果（`Decimal prec=50`）：\n"
        "  - `exact_reconciled`：**128 事件 / 1,976 組配對**（含現金增資 105、純無償配股 22、複合配股兼現增 1；"
        "其中單一視窗且端點完整共 1,928 組，扣除已收錄於 v4 之 `3016` 40 組後，淨增 1,888 組）。\n"
        "  - `reconciled_within_detail_1dp_display_rounding_needs_exact_notice`：**8 事件**（`TWT49UDetail` 無償配股欄位僅顯示小數 1 位，需發行人／MOPS 原公告精確股數）。\n"
        "  - `formula_mismatch_requires_issuer_review`：**6 事件**（含 `2327:2024-08-15`、`6446:2025-09-11` 高價股 1 位顯示差、`2353:2015-01-05`、`2456:2017-09-15`、`6443:2022-06-21`、`3563:2020-03-27` 負權值現增）。\n"
        "  - `contains_cash_div_or_emp_bonus_requires_separate_review`：**2 事件**（`2385:2014-07-09`、`2385:2015-08-11`，含員工紅利轉增資 `B > 0`）。\n"
        "- 明示未解排除範圍：4 個基線無鍵事件 / 42 組配對（`1727:2026-10-13`、`2890:2026-10-07`、`6830:2026-09-16`、`8021:2026-10-06`；"
        "僅加註實務查核備忘：較新 `twt49u_2026.json` 其實已有該 4 鍵，惟本輪依權威任務範圍嚴格維持未解，不予處理或納編），"
        "以及 TWSE「權息」類 **251 事件 / 3,957 組配對**（扣除已處理 `1101` 20 組後餘 250 事件 / 3,937 組）。\n"
    )
    readme_path.write_text(readme_text, encoding="utf-8")

    # 列出所有待封裝成員（排除尚未產生的 manifest.json 與 package_readback.json）
    excluded_names = {"manifest.json", "package_readback.json"}
    member_files = sorted(
        p for p in AUDIT_DIR.rglob("*") if p.is_file() and p.relative_to(AUDIT_DIR).as_posix() not in excluded_names
    )
    members_meta = {
        p.relative_to(AUDIT_DIR).as_posix(): {"bytes": p.stat().st_size, "sha256": _sha256_file(p)}
        for p in member_files
    }

    pkg_manifest = {
        "schema_version": "baldr.arena.twse_twt49u_quan_144_terms_audit_package.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "parent_v8_sha256": EXPECTED_V8_SHA256,
        "audit_summary": audit_manifest,
        "qualification": {
            "parent_archive_modified": False,
            "formal_database_written": False,
            "formal_label_eligible_rows_added": 0,
            "historical_pit_qualified": False,
            "training_or_cloud_upload_performed": False,
        },
        "members": members_meta,
    }
    manifest_path = AUDIT_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(pkg_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    all_to_zip = sorted(p for p in AUDIT_DIR.rglob("*") if p.is_file() and p.name != "package_readback.json")
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
        for mf in all_to_zip:
            zout.write(mf, arcname=mf.relative_to(AUDIT_DIR).as_posix())

    zip_sha = _sha256_file(OUT_ZIP)
    with zipfile.ZipFile(OUT_ZIP, "r") as zin:
        bad = zin.testzip()
        if bad is not None:
            raise ValueError(f"ZIP CRC 損壞: {bad}")
        read_manifest = json.loads(zin.read("manifest.json").decode("utf-8"))
        for rel, meta in read_manifest["members"].items():
            raw = zin.read(rel)
            assert len(raw) == meta["bytes"] and _sha256_bytes(raw) == meta["sha256"]
        read_csv = list(
            csv.DictReader(io.TextIOWrapper(io.BytesIO(zin.read("twt49u_quan_144_event_audit.csv")), encoding="utf-8-sig"))
        )
        assert len(read_csv) == 144
        assert sum(int(r["pair_count"]) for r in read_csv) == 2268

    readback = {
        "schema_version": "baldr.arena.twse_twt49u_quan_144_terms_audit_readback.v1",
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "zip_path": OUT_ZIP.relative_to(ROOT).as_posix(),
        "zip_bytes": OUT_ZIP.stat().st_size,
        "zip_sha256": zip_sha,
        "crc_check_passed": True,
        "verified_member_count": len(read_manifest["members"]) + 1,
        "verified_event_rows": len(read_csv),
        "verified_pair_sum": 2268,
        "formula_status_counts": audit_manifest["formula_status_counts"],
        "formal_label_eligible_rows_added": 0,
    }
    (AUDIT_DIR / "package_readback.json").write_text(json.dumps(readback, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Packaged", OUT_ZIP, "bytes=", OUT_ZIP.stat().st_size, "sha256=", zip_sha)


if __name__ == "__main__":
    main()
