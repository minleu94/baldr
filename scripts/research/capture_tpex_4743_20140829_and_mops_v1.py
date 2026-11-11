#!/usr/bin/env python3
"""擷取 TPEx 4743 (合一) 2014-08-29 官方開盤端點與 MOPS 2014-08-25 除權息公告原始回應。

本腳本僅保存官方 HTTP 原始回應位元組、標頭、狀態碼與 SHA-256 收據，
不修改任何既有資料集、正式 SQLite 資料庫或上游候選矩陣。
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "output" / "arena_tpex_open_4743_20140829_v1"
RAW_DIR = OUT_DIR / "raw"

TPEX_REQUESTS = [
    {
        "source_id": "tpex_tradingStock_4743_201408",
        "url": "https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock",
        "form": {"code": "4743", "date": "2014/08/01", "response": "json"},
        "raw_filename": "tpex_tradingStock_4743_201408.json",
    },
    {
        "source_id": "tpex_otc_ew_20140829",
        "url": "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc",
        "form": {"date": "2014/08/29", "type": "EW", "response": "json"},
        "raw_filename": "tpex_otc_ew_20140829.json",
    },
    {
        "source_id": "tpex_dailyQuotes_20140829",
        "url": "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes",
        "form": {"date": "2014/08/29", "response": "json"},
        "raw_filename": "tpex_dailyQuotes_20140829.json",
    },
]

MOPS_REQUESTS = [
    {
        "source_id": "mops_4743_roc103_t05st01_list",
        "url": (
            "https://mopsov.twse.com.tw/mops/web/ajax_t05st01"
            "?TYPEK=all&co_id=4743&encodeURIComponent=1&firstin=1&inpuType=co_id&off=1&step=1&year=103"
        ),
        "method": "GET",
        "raw_filename": "mops_4743_roc103_t05st01_list.html",
    },
    {
        "source_id": "mops_4743_20140807_141111_exright_record_date",
        "url": (
            "https://mopsov.twse.com.tw/mops/web/ajax_t05st01"
            "?encodeURIComponent=1&step=2&firstin=1&off=1&TYPEK=otc"
            "&co_id=4743&spoke_date=20140807&spoke_time=141111&seq_no=1"
        ),
        "method": "GET",
        "raw_filename": "mops_4743_20140807_141111_detail.html",
    },
    {
        "source_id": "mops_4743_20140506_154350_dividend_board",
        "url": (
            "https://mopsov.twse.com.tw/mops/web/ajax_t05st01"
            "?encodeURIComponent=1&step=2&firstin=1&off=1&TYPEK=otc"
            "&co_id=4743&spoke_date=20140506&spoke_time=154350&seq_no=1"
        ),
        "method": "GET",
        "raw_filename": "mops_4743_20140506_154350_detail.html",
    },
    {
        "source_id": "mops_4743_20140506_165320_capitalization_board",
        "url": (
            "https://mopsov.twse.com.tw/mops/web/ajax_t05st01"
            "?encodeURIComponent=1&step=2&firstin=1&off=1&TYPEK=otc"
            "&co_id=4743&spoke_date=20140506&spoke_time=165320&seq_no=3"
        ),
        "method": "GET",
        "raw_filename": "mops_4743_20140506_165320_detail.html",
    },
]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _fetch_tpex_post(spec: dict) -> dict:
    """透過 HTTPS POST 擷取 TPEx 官方 JSON 並保留原始位元組與回應標頭。"""
    encoded = urllib.parse.urlencode(spec["form"]).encode("utf-8")
    req = urllib.request.Request(
        spec["url"],
        data=encoded,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.tpex.org.tw/zh-tw/mainboard/trading/info/pricing.html",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        },
        method="POST",
    )
    retrieved_at = datetime.now(timezone.utc).isoformat()
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw_bytes = resp.read()
        http_status = resp.status
        content_type = resp.headers.get("Content-Type", "")
    out_path = RAW_DIR / spec["raw_filename"]
    out_path.write_bytes(raw_bytes)
    payload = json.loads(raw_bytes.decode("utf-8"))
    matched_rows = []
    for tbl in payload.get("tables", []):
        for row in tbl.get("data", []):
            joined = " ".join(str(x).strip() for x in row)
            if spec["source_id"] == "tpex_tradingStock_4743_201408" and row and str(row[0]).strip() == "103/08/29":
                matched_rows.append({"fields": tbl.get("fields"), "row": row})
            elif spec["source_id"] != "tpex_tradingStock_4743_201408" and row and str(row[0]).strip() == "4743":
                matched_rows.append({"fields": tbl.get("fields"), "row": row})
    return {
        "source_id": spec["source_id"],
        "request_method": "POST",
        "request_url": spec["url"],
        "request_form": spec["form"],
        "http_status": http_status,
        "content_type": content_type,
        "retrieved_at_utc": retrieved_at,
        "bytes": len(raw_bytes),
        "sha256": _sha256_bytes(raw_bytes),
        "raw_path": f"raw/{spec['raw_filename']}",
        "tpex_stat": payload.get("stat"),
        "matched_rows": matched_rows,
    }


def _fetch_mops_curl(spec: dict) -> dict:
    """透過 Windows curl.exe 擷取 MOPS 公告頁原始位元組，避免 Python OpenSSL 握手相容問題。"""
    out_path = RAW_DIR / spec["raw_filename"]
    hdr_path = RAW_DIR / f"{spec['raw_filename']}.headers.txt"
    retrieved_at = datetime.now(timezone.utc).isoformat()
    cmd = [
        "curl.exe",
        "-sS",
        "-L",
        "-m",
        "25",
        "-A",
        "Mozilla/5.0",
        "-D",
        str(hdr_path),
        "-o",
        str(out_path),
        "-w",
        "%{http_code}",
        spec["url"],
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    raw_bytes = out_path.read_bytes()
    http_status = int(res.stdout.strip() or "0")
    headers_text = hdr_path.read_text(encoding="utf-8", errors="replace")
    hdr_bytes = hdr_path.read_bytes()
    return {
        "source_id": spec["source_id"],
        "request_method": spec["method"],
        "request_url": spec["url"],
        "http_status": http_status,
        "retrieved_at_utc": retrieved_at,
        "bytes": len(raw_bytes),
        "sha256": _sha256_bytes(raw_bytes),
        "raw_path": f"raw/{spec['raw_filename']}",
        "headers_path": f"raw/{spec['raw_filename']}.headers.txt",
        "headers_sha256": _sha256_bytes(hdr_bytes),
        "first_status_line": headers_text.splitlines()[0] if headers_text.splitlines() else "",
    }


def main() -> None:
    if OUT_DIR.exists():
        raise FileExistsError(f"拒絕覆寫已存在輸出目錄: {OUT_DIR}")
    RAW_DIR.mkdir(parents=True, exist_ok=False)

    tpex_records = []
    for spec in TPEX_REQUESTS:
        tpex_records.append(_fetch_tpex_post(spec))
        time.sleep(0.5)

    mops_records = []
    for spec in MOPS_REQUESTS:
        mops_records.append(_fetch_mops_curl(spec))
        time.sleep(0.5)

    manifest = {
        "schema_version": "baldr.arena.tpex_open_and_mops_capture.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "target_sample_id": "observed-4743-2014-07-31",
        "target_stock_date_key": "4743:2014-08-29",
        "target_event_key": "4743:2014-08-25",
        "paid_data_ordered": False,
        "cloud_upload_performed": False,
        "formal_database_written": False,
        "tpex_requests": tpex_records,
        "mops_requests": mops_records,
    }
    manifest_path = OUT_DIR / "capture_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {manifest_path} with {len(tpex_records)} TPEx + {len(mops_records)} MOPS raw captures.")
    for rec in tpex_records:
        print("TPEx:", rec["source_id"], rec["http_status"], rec["bytes"], rec["sha256"], rec["matched_rows"])
    for rec in mops_records:
        print("MOPS:", rec["source_id"], rec["http_status"], rec["bytes"], rec["sha256"])


if __name__ == "__main__":
    main()
