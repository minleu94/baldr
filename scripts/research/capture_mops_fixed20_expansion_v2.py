"""擴充固定 20 檔中尚未查詢且具公司行動／權利缺口之 8 檔標的 MOPS 歷史事件與詳頁 (v2)。

針對與固定 20 檔交集檢查後尚未查詢且 `rights_unknown_excluded_rows > 0` 的
8 檔標的（2308, 2313, 2367, 2408, 3017, 3037, 3189, 3715），以半年小窗查詢
2024-01-01..2025-12-31 官方 MOPS EZSearch，並對公司行動／身份／交易限制相關
公告（M11, M14, M36, M06, M35, M42）擷取 `ajax_t05sr01_1` 詳頁 HTML，
解析事實發生日 (`event_date_taipei`)、序號與更正版本。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time
from typing import Any

RESEARCH_DIR = Path(__file__).resolve().parent
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

from mops_historical_events_pipeline import (  # noqa: E402
    MopsListEvent,
    fetch_mops_detail_url,
    fetch_mops_ezsearch_window,
    parse_ezsearch_json_bytes,
    sha256_bytes,
    write_events_csv,
)

TARGET_RIGHTS_UNKNOWN_8: tuple[str, ...] = (
    "2308", "2313", "2367", "2408", "3017", "3037", "3189", "3715"
)
WINDOWS_2024_2025: tuple[tuple[str, str], ...] = (
    ("2024-01-01", "2024-06-30"),
    ("2024-07-01", "2024-12-31"),
    ("2025-01-01", "2025-06-30"),
    ("2025-07-01", "2025-12-31"),
)
ACTION_IDENTITY_RESTRICTION_CODES = {"M06", "M11", "M14", "M35", "M36", "M42"}
MAX_DETAIL_FETCHES = 40


def main() -> None:
    out_dir = Path("output/tasks/ml-arena-first-price-20261117/mops_events_v2")
    raw_dir = out_dir / "raw"
    detail_dir = out_dir / "details"
    raw_dir.mkdir(parents=True, exist_ok=True)
    detail_dir.mkdir(parents=True, exist_ok=True)

    list_receipts: list[dict[str, Any]] = []
    detail_receipts: list[dict[str, Any]] = []
    detail_by_url: dict[str, tuple[str, str, bytes]] = {}
    parsed_raw_blobs: list[tuple[bytes, dict[str, Any], str]] = []

    empty_windows = 0
    error_windows = 0
    truncation_warnings = 0

    for company_id in TARGET_RIGHTS_UNKNOWN_8:
        for sdate, edate in WINDOWS_2024_2025:
            win_tag = f"{company_id}_{sdate.replace('-', '')}_{edate.replace('-', '')}"
            raw_file = f"mops_{win_tag}.json"
            try:
                raw_bytes, req_receipt = fetch_mops_ezsearch_window(
                    company_id=company_id,
                    market="sii",
                    sdate_iso=sdate,
                    edate_iso=edate,
                    pro_item="",
                )
                (raw_dir / raw_file).write_bytes(raw_bytes)
                evs, summary = parse_ezsearch_json_bytes(
                    raw_bytes,
                    fetched_at_utc=req_receipt["fetched_at_utc"],
                    raw_list_file=f"raw/{raw_file}",
                    query_window=f"{sdate}..{edate}",
                )
                if summary["returned_rows"] == 0:
                    empty_windows += 1
                if summary["truncation_suspected"]:
                    truncation_warnings += 1
                list_receipts.append({
                    **req_receipt,
                    "file": f"raw/{raw_file}",
                    "company_id": company_id,
                    "market": "sii",
                    "query_window": f"{sdate}..{edate}",
                    **summary,
                })
                parsed_raw_blobs.append((raw_bytes, req_receipt, f"raw/{raw_file}|{sdate}..{edate}"))
            except Exception as exc:
                error_windows += 1
                list_receipts.append({
                    "company_id": company_id,
                    "market": "sii",
                    "query_window": f"{sdate}..{edate}",
                    "source_status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                })
            time.sleep(0.25)

    # 篩選公司行動／身份／交易限制公告詳頁進行有限擷取
    candidate_detail_urls: list[tuple[str, str, str]] = []
    seen_urls: set[str] = set()
    for raw_bytes, req_receipt, meta_tag in parsed_raw_blobs:
        raw_file, qwin = meta_tag.split("|", 1)
        evs, _ = parse_ezsearch_json_bytes(
            raw_bytes,
            fetched_at_utc=req_receipt["fetched_at_utc"],
            raw_list_file=raw_file,
            query_window=qwin,
        )
        for ev in evs:
            if (
                ev.an_code in ACTION_IDENTITY_RESTRICTION_CODES
                and ev.endpoint_name == "ajax_t05sr01_1"
                and ev.source_url not in seen_urls
            ):
                seen_urls.add(ev.source_url)
                candidate_detail_urls.append((ev.company_id, ev.an_code, ev.source_url))

    for idx, (cid, an_code, url) in enumerate(candidate_detail_urls[:MAX_DETAIL_FETCHES]):
        d_file = f"detail_{idx:03d}_{cid}_{an_code}.html"
        try:
            d_bytes, d_rec = fetch_mops_detail_url(url)
            (detail_dir / d_file).write_bytes(d_bytes)
            detail_by_url[url] = (f"details/{d_file}", d_rec["sha256"], d_bytes)
            detail_receipts.append({**d_rec, "company_id": cid, "an_code": an_code, "file": f"details/{d_file}"})
        except Exception as exc:
            detail_receipts.append({
                "company_id": cid,
                "an_code": an_code,
                "url": url,
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            })
        time.sleep(0.25)

    # 帶入詳頁重解析事件
    all_events: list[MopsListEvent] = []
    for raw_bytes, req_receipt, meta_tag in parsed_raw_blobs:
        raw_file, qwin = meta_tag.split("|", 1)
        evs, _ = parse_ezsearch_json_bytes(
            raw_bytes,
            fetched_at_utc=req_receipt["fetched_at_utc"],
            raw_list_file=raw_file,
            query_window=qwin,
            detail_by_url=detail_by_url,
        )
        all_events.extend(evs)

    events_csv = out_dir / "mops_events_normalized_v2.csv"
    write_events_csv(events_csv, all_events)
    (out_dir / "mops_query_receipts_v2.json").write_text(
        json.dumps(list_receipts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "mops_detail_receipts_v2.json").write_text(
        json.dumps(detail_receipts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    summary_v2 = {
        "schema_version": "baldr.mops_events.v2",
        "target_symbols": list(TARGET_RIGHTS_UNKNOWN_8),
        "windows_queried": len(list_receipts),
        "empty_windows": empty_windows,
        "error_windows": error_windows,
        "truncation_warnings": truncation_warnings,
        "total_events_parsed": len(all_events),
        "correction_subject_events": sum(1 for e in all_events if e.is_correction_subject),
        "action_identity_restriction_candidate_details": len(candidate_detail_urls),
        "details_fetched": len(detail_by_url),
        "events_with_event_date_taipei": sum(1 for e in all_events if e.event_date_taipei),
        "events_csv": str(events_csv),
        "events_csv_sha256": sha256_bytes(events_csv.read_bytes()),
    }
    (out_dir / "summary_v2.json").write_text(
        json.dumps(summary_v2, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary_v2, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
