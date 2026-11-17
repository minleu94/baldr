"""擷取並封存 W5 歷史股本、面額與發行股數官方原始來源候選包 v1。

來源限定官方公開端點（不修改正式 DB、不用今日股數回填歷史）：
1. TWSE OpenAPI t187ap03_L 與 TPEx OpenAPI mopsfin_t187ap03_O（僅作現行面額與股本參照對照）；
2. MOPS 彙總資產負債表 ajax_t163sb05（2013-Q3 至 2026-Q2，TWSE sii 與 TPEx otc 各 52 季，含股本、預收股款約當股數、待註銷股本股數、庫藏股股數、每股參考淨值與權益總計）；
3. TPEx 上櫃股票每日收盤行情 dailyQuotes（依 v8 benchmark 交易日曆每月底最後交易日共 155 日，含官方當日「發行股數」）。
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import requests


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_module.mops_current_statement_html import parse_current_statement_html  # noqa: E402


V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
EXPECTED_V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
OUTPUT_DIR = ROOT / "output/arena_w5_historical_shares_sources_20261111_v1"
OUTPUT_ZIP = OUTPUT_DIR / "arena_w5_historical_shares_sources_v1.zip"
CACHE_DIR = ROOT / "output/.w5_historical_shares_raw_cache_v1"

HEADERS = {"User-Agent": "Baldr-Arena-Research/1.0"}
TIMEOUT = (8, 25)
TARGET_ITEMS = {
    "balance_sheet:股本": "capital_stock_twd",
    "balance_sheet:預收股款（權益項下）之約當發行股數（單位：股）": "advance_receipt_shares",
    "balance_sheet:待註銷股本股數（單位：股）": "shares_pending_cancellation",
    "balance_sheet:母公司暨子公司所持有之母公司庫藏股股數（單位：股）": "treasury_shares",
    "balance_sheet:母公司暨子公司持有之母公司庫藏股股數（單位：股）": "treasury_shares",
    "balance_sheet:每股參考淨值": "nav_per_share",
    "balance_sheet:歸屬於母公司業主之權益合計": "owner_equity_twd",
    "balance_sheet:歸屬於母公司業主之權益": "owner_equity_twd",
    "balance_sheet:歸屬於母公司業主權益合計": "owner_equity_twd",
    "balance_sheet:權益總計": "total_equity_twd",
    "balance_sheet:權益總額": "total_equity_twd",
    "balance_sheet:特別股負債": "preferred_liability_twd",
}

MOPS_FIELDS = (
    "period",
    "market",
    "symbol",
    "as_of_date",
    "statutory_safe_available_date",
    "capital_stock_twd",
    "owner_equity_twd",
    "total_equity_twd",
    "nav_per_share",
    "advance_receipt_shares",
    "shares_pending_cancellation",
    "treasury_shares",
    "preferred_liability_twd",
    "raw_member",
    "raw_sha256",
)

TPEX_MONTHEND_FIELDS = (
    "quote_date",
    "symbol",
    "name",
    "close_raw",
    "issued_shares",
    "raw_member",
    "raw_sha256",
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _month_end_sessions_from_v8() -> list[str]:
    if _sha256_file(V8_ARCHIVE) != EXPECTED_V8_SHA256:
        raise ValueError("v8_archive_hash_mismatch")
    by_ym: dict[str, str] = {}
    with ZipFile(V8_ARCHIVE) as v8:
        with gzip.GzipFile(fileobj=v8.open("benchmark_daily_endpoints.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                day = row["session_date"].strip()
                ym = day[:7]
                if ym not in by_ym or day > by_ym[ym]:
                    by_ym[ym] = day
    return [by_ym[ym] for ym in sorted(by_ym)]


def _quarter_list() -> list[tuple[int, int, str]]:
    # 2013-Q3 至 2026-Q2（共 52 季）
    out: list[tuple[int, int, str]] = []
    for year in range(2013, 2027):
        for q in range(1, 5):
            if year == 2013 and q < 3:
                continue
            if year == 2026 and q > 2:
                continue
            out.append((year, q, f"{year}-Q{q}"))
    return out


def _statutory_safe_available_date(year: int, quarter: int) -> str:
    # 依台灣證交法 §36（含金控／銀行／保險最長申報期限後之次月 1 日保守推算，無真實申報時間戳故明確標示）
    if quarter == 1:
        return f"{year}-06-01"
    if quarter == 2:
        return f"{year}-09-01"
    if quarter == 3:
        return f"{year}-12-01"
    return f"{year + 1}-04-01"


def _http_fetch_cached(session: requests.Session, rel_key: str, method: str, url: str, data: dict[str, str] | None = None, *, sleep_sec: float = 0.06) -> tuple[int, bytes, bool]:
    cache_path = CACHE_DIR / rel_key
    if cache_path.is_file() and cache_path.stat().st_size > 0:
        return 200, cache_path.read_bytes(), True
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            if method == "POST":
                resp = session.post(url, data=data, headers=HEADERS, timeout=TIMEOUT)
            else:
                resp = session.get(url, headers=HEADERS, timeout=TIMEOUT)
            if resp.status_code == 200 and len(resp.content) > 0:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(resp.content)
                time.sleep(sleep_sec)
                return resp.status_code, resp.content, False
            last_err = RuntimeError(f"http_{resp.status_code}_len_{len(resp.content)}")
        except Exception as exc:
            last_err = exc
        time.sleep(0.8 * attempt)
    raise RuntimeError(f"fetch_failed:{url}:{data}:{last_err}")


def _csv_gzip_bytes(fieldnames: tuple[str, ...], rows: list[dict[str, str]]) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            w = csv.DictWriter(text, fieldnames=fieldnames, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    return raw.getvalue()


def main() -> int:
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")

    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=OUTPUT_DIR.parent))
    try:
        zip_path = staging / OUTPUT_ZIP.name
        session = requests.Session()
        receipts: list[dict[str, Any]] = []
        mops_rows_out: list[dict[str, str]] = []
        tpex_rows_out: list[dict[str, str]] = []
        observed_now = datetime.now(timezone.utc)

        with ZipFile(zip_path, "x", compression=ZIP_DEFLATED, compresslevel=9) as zf:
            def _write_member(arcname: str, payload: bytes) -> str:
                info = ZipInfo(arcname, date_time=(2026, 11, 11, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
                return _sha256_bytes(payload)

            # 1. 現行名錄對照原件（僅作非 10 元面額現行名單與核對，絕不回填歷史）
            for src_id, url in (
                ("twse_t187ap03_L", "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"),
                ("tpex_mopsfin_t187ap03_O", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"),
            ):
                code, raw_bytes, cached = _http_fetch_cached(session, f"raw/{src_id}.json", "GET", url)
                member = f"raw/{src_id}.json"
                sha = _write_member(member, raw_bytes)
                receipts.append({"source_id": src_id, "url": url, "http_status": code, "from_cache": cached, "bytes": len(raw_bytes), "sha256": sha, "member": member})
                print(f"[roster] {src_id}: bytes={len(raw_bytes)}", flush=True)

            # 2. MOPS t163sb05 52 季 × 2 市場
            quarters = _quarter_list()
            for q_idx, (year, q, period) in enumerate(quarters, start=1):
                safe_avail = _statutory_safe_available_date(year, q)
                for typek, mkt in (("sii", "twse"), ("otc", "tpex")):
                    url = "https://mopsov.twse.com.tw/mops/web/ajax_t163sb05"
                    params = {
                        "encodeURIComponent": "1",
                        "step": "1",
                        "firstin": "1",
                        "off": "1",
                        "isQuery": "Y",
                        "TYPEK": typek,
                        "year": str(year - 1911),
                        "season": f"{q:02d}",
                    }
                    member = f"raw/mops_t163sb05/{period}_{mkt}.html"
                    code, raw_bytes, cached = _http_fetch_cached(session, member, "POST", url, params)
                    sha = _write_member(member, raw_bytes)
                    html_text = raw_bytes.decode("utf-8", errors="replace")
                    parsed_rows, summary = parse_current_statement_html(
                        html_text,
                        market=mkt,
                        period=period,
                        statement="balance",
                        observed_at=observed_now,
                        source_available_at=observed_now,
                    )
                    by_sym: dict[str, dict[str, str]] = {}
                    as_of = ""
                    for item in parsed_rows:
                        col = TARGET_ITEMS.get(item["item_code"])
                        sym = item["stock_code"]
                        as_of = item["as_of_date"]
                        rec = by_sym.setdefault(sym, {})
                        if col and col not in rec:
                            rec[col] = item["value"]
                    for sym in sorted(by_sym):
                        rec = by_sym[sym]
                        mops_rows_out.append({
                            "period": period,
                            "market": mkt,
                            "symbol": sym,
                            "as_of_date": as_of,
                            "statutory_safe_available_date": safe_avail,
                            "capital_stock_twd": rec.get("capital_stock_twd", ""),
                            "owner_equity_twd": rec.get("owner_equity_twd", ""),
                            "total_equity_twd": rec.get("total_equity_twd", ""),
                            "nav_per_share": rec.get("nav_per_share", ""),
                            "advance_receipt_shares": rec.get("advance_receipt_shares", ""),
                            "shares_pending_cancellation": rec.get("shares_pending_cancellation", ""),
                            "treasury_shares": rec.get("treasury_shares", ""),
                            "preferred_liability_twd": rec.get("preferred_liability_twd", ""),
                            "raw_member": member,
                            "raw_sha256": sha,
                        })
                    receipts.append({
                        "source_id": f"mops_t163sb05_{period}_{mkt}",
                        "url": url,
                        "params": params,
                        "http_status": code,
                        "from_cache": cached,
                        "bytes": len(raw_bytes),
                        "sha256": sha,
                        "member": member,
                        "stock_count": summary["stock_count"],
                    })
                if q_idx % 8 == 0 or q_idx == len(quarters):
                    print(f"[mops] {q_idx}/{len(quarters)} {period} done (total stock-quarter rows={len(mops_rows_out):,})", flush=True)

            # 3. TPEx dailyQuotes 月底代表日（155 日，取得官方直接「發行股數」）
            month_ends = _month_end_sessions_from_v8()
            for m_idx, day in enumerate(month_ends, start=1):
                slash_day = day.replace("-", "/")
                url = f"https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date={slash_day}&response=json"
                member = f"raw/tpex_daily_quotes/{day}.json"
                code, raw_bytes, cached = _http_fetch_cached(session, member, "GET", url)
                sha = _write_member(member, raw_bytes)
                payload = json.loads(raw_bytes.decode("utf-8", errors="replace"))
                row_cnt_day = 0
                for tbl in payload.get("tables", []):
                    fields = tbl.get("fields") or []
                    if "發行股數" not in fields or "代號" not in fields:
                        continue
                    idx_sym = fields.index("代號")
                    idx_name = fields.index("名稱") if "名稱" in fields else -1
                    idx_close = fields.index("收盤") if "收盤" in fields else -1
                    idx_shares = fields.index("發行股數")
                    for r in tbl.get("data", []):
                        if not isinstance(r, list) or len(r) <= max(idx_sym, idx_shares):
                            continue
                        sym = str(r[idx_sym]).strip()
                        sh_raw = str(r[idx_shares]).replace(",", "").strip()
                        if not sym or not sh_raw or not sh_raw.isdigit():
                            continue
                        cls_raw = str(r[idx_close]).replace(",", "").strip() if idx_close >= 0 else ""
                        if cls_raw in {"---", "--", "-", ""}:
                            cls_raw = ""
                        tpex_rows_out.append({
                            "quote_date": day,
                            "symbol": sym,
                            "name": str(r[idx_name]).strip() if idx_name >= 0 else "",
                            "close_raw": cls_raw,
                            "issued_shares": sh_raw,
                            "raw_member": member,
                            "raw_sha256": sha,
                        })
                        row_cnt_day += 1
                receipts.append({
                    "source_id": f"tpex_daily_quotes_{day}",
                    "url": url,
                    "http_status": code,
                    "from_cache": cached,
                    "bytes": len(raw_bytes),
                    "sha256": sha,
                    "member": member,
                    "parsed_rows": row_cnt_day,
                })
                if m_idx % 25 == 0 or m_idx == len(month_ends):
                    print(f"[tpex_quotes] {m_idx}/{len(month_ends)} {day} done (total tpex month-end rows={len(tpex_rows_out):,})", flush=True)

            mops_csv_bytes = _csv_gzip_bytes(MOPS_FIELDS, mops_rows_out)
            mops_csv_sha = _write_member("normalized/mops_t163sb05_quarterly_capital.csv.gz", mops_csv_bytes)
            tpex_csv_bytes = _csv_gzip_bytes(TPEX_MONTHEND_FIELDS, tpex_rows_out)
            tpex_csv_sha = _write_member("normalized/tpex_monthend_issued_shares.csv.gz", tpex_csv_bytes)
            receipts_bytes = (json.dumps(receipts, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            receipts_sha = _write_member("request_receipts.json", receipts_bytes)

            manifest = {
                "schema_version": "baldr.arena.w5_historical_shares_sources.v1",
                "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "status": "candidate_raw_sources_only",
                "counts": {
                    "requests_total": len(receipts),
                    "mops_quarter_market_pages": len(quarters) * 2,
                    "mops_stock_quarter_rows": len(mops_rows_out),
                    "tpex_month_end_dates": len(month_ends),
                    "tpex_month_end_stock_rows": len(tpex_rows_out),
                },
                "pit_note": "MOPS ajax_t163sb05 不含逐家公司實際申報時刻；statutory_safe_available_date 採證交法§36最長申報期限後次月1日之保守探索假設 (Q1->06-01, Q2->09-01, Q3->12-01, Q4->次年04-01)，actual_filing_timestamp 標示 unknown。TPEx dailyQuotes 依當日盤後報表對齊次一決策日。",
                "artifacts": {
                    "mops_quarterly_capital": {"member": "normalized/mops_t163sb05_quarterly_capital.csv.gz", "sha256": mops_csv_sha, "rows": len(mops_rows_out)},
                    "tpex_monthend_shares": {"member": "normalized/tpex_monthend_issued_shares.csv.gz", "sha256": tpex_csv_sha, "rows": len(tpex_rows_out)},
                    "request_receipts": {"member": "request_receipts.json", "sha256": receipts_sha},
                },
            }
            manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
            _write_member("manifest.json", manifest_bytes)

        with ZipFile(zip_path) as check_zf:
            bad = check_zf.testzip()
            if bad is not None:
                raise RuntimeError(f"zip_crc_error:{bad}")
        zip_sha = _sha256_file(zip_path)
        (staging / f"{OUTPUT_ZIP.name}.sha256").write_text(f"{zip_sha}  {OUTPUT_ZIP.name}\n", encoding="ascii", newline="\n")
        (staging / "manifest.json").write_bytes(manifest_bytes)
        out_receipt = {
            "status": "captured_w5_historical_shares_sources_v1",
            "output_zip": str(OUTPUT_ZIP.relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": zip_sha,
            "output_zip_bytes": zip_path.stat().st_size,
            "mops_stock_quarter_rows": len(mops_rows_out),
            "tpex_month_end_stock_rows": len(tpex_rows_out),
        }
        (staging / "capture_receipt.json").write_text(json.dumps(out_receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if OUTPUT_DIR.exists():
            raise FileExistsError(OUTPUT_DIR)
        os.replace(staging, OUTPUT_DIR)
        print(json.dumps(out_receipt, ensure_ascii=False), flush=True)
        return 0
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
