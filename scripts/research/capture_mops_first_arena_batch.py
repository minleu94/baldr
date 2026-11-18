"""執行第一場價格型競技場具名標的之 MOPS 歷史事件有界擷取與邊界驗證。

僅針對具名目標標的與小日期窗查詢，保存原始 JSON 回應、SHA-256 收據、
查詢狀態（含筆數上限／空結果／失敗檢查）與標準化事件 CSV。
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
    fetch_mops_ezsearch_window,
    parse_ezsearch_json_bytes,
    sha256_bytes,
    write_events_csv,
)


TARGET_BATCH = [
    ("2330", "sii", [("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"), ("2024-07-01", "2024-09-30"), ("2024-10-01", "2024-12-31")]),
    ("2303", "sii", [("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"), ("2024-07-01", "2024-09-30"), ("2024-10-01", "2024-12-31")]),
    ("2344", "sii", [("2024-01-01", "2024-06-30"), ("2024-07-01", "2024-12-31"), ("2026-10-01", "2026-11-17")]),
    ("2327", "sii", [("2024-01-01", "2024-06-30"), ("2024-07-01", "2024-12-31")]),
]


def main() -> None:
    out_dir = Path("output/tasks/ml-arena-first-price-20261117/mops_events_v1")
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    receipts: list[dict[str, Any]] = []
    all_events: list[MopsListEvent] = []
    empty_windows = 0
    error_windows = 0
    truncation_warnings = 0

    for company_id, market, windows in TARGET_BATCH:
        for sdate, edate in windows:
            win_tag = f"{company_id}_{sdate.replace('-', '')}_{edate.replace('-', '')}"
            raw_file = f"mops_{win_tag}.json"
            try:
                raw_bytes, req_receipt = fetch_mops_ezsearch_window(
                    company_id=company_id,
                    market=market,
                    sdate_iso=sdate,
                    edate_iso=edate,
                    pro_item="",
                )
                (raw_dir / raw_file).write_bytes(raw_bytes)
                events, summary = parse_ezsearch_json_bytes(
                    raw_bytes,
                    fetched_at_utc=req_receipt["fetched_at_utc"],
                    raw_list_file=f"raw/{raw_file}",
                    query_window=f"{sdate}..{edate}",
                )
                if summary["returned_rows"] == 0:
                    empty_windows += 1
                if summary["truncation_suspected"]:
                    truncation_warnings += 1
                all_events.extend(events)
                receipts.append({
                    **req_receipt,
                    "file": f"raw/{raw_file}",
                    "company_id": company_id,
                    "market": market,
                    "query_window": f"{sdate}..{edate}",
                    **summary,
                })
            except Exception as exc:
                error_windows += 1
                receipts.append({
                    "company_id": company_id,
                    "market": market,
                    "query_window": f"{sdate}..{edate}",
                    "source_status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                })
            time.sleep(0.4)

    events_csv = out_dir / "mops_events_normalized_v1.csv"
    write_events_csv(events_csv, all_events)
    receipts_path = out_dir / "mops_query_receipts_v1.json"
    receipts_path.write_text(json.dumps(receipts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summary_report = {
        "schema_version": "baldr.mops_events.v1",
        "target_symbols": [c for c, _, _ in TARGET_BATCH],
        "total_windows_queried": len(receipts),
        "empty_windows": empty_windows,
        "error_windows": error_windows,
        "truncation_warnings": truncation_warnings,
        "total_events_parsed": len(all_events),
        "correction_subject_events": sum(1 for e in all_events if e.is_correction_subject),
        "events_csv": str(events_csv),
        "events_csv_sha256": sha256_bytes(events_csv.read_bytes()),
        "receipts_json": str(receipts_path),
    }
    (out_dir / "summary_v1.json").write_text(
        json.dumps(summary_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary_report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
