"""保存 TPEx 2014–2026 歷史暫停／恢復交易年度查詢原件。"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZIP_DEFLATED, ZipFile


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = PROJECT_ROOT / "output/ml_arena_tpex_halt_resume_history_20261109_v2"
ENDPOINT = "https://www.tpex.org.tw/www/zh-tw/bulletin/sprcHis"
PAGE_URL = "https://www.tpex.org.tw/zh-tw/announce/market/halt/historical.html"
OPENAPI_URL = "https://www.tpex.org.tw/openapi/"
SUPERSEDED_V1_ARCHIVE_SHA256 = "0caba20411bae76fb4dcacfc96ed888b4efb7f92f5ecac7d3feab5e5d3e1c695"
START_YEAR = 2014
END_YEAR = 2026
SECURITY_CATEGORY = "1"  # TPEx 歷史頁將 1 標示為上櫃股票。
LEGACY_FIELDS_WITH_CATEGORY_OMITTED = [
    "編號",
    "有價證券代號",
    "有價證券名稱",
    "暫停交易日期",
    "暫停交易時間",
    "恢復交易日期",
    "恢復交易時間",
]
STANDARD_FIELDS = [
    "編號",
    "有價證券類別",
    "有價證券代號",
    "有價證券名稱",
    "暫停交易日期",
    "暫停交易時間",
    "恢復交易日期",
    "恢復交易時間",
]
EXPECTED_ROW_WIDTH = 8
MAX_SOURCE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
TIMEOUT_SECONDS = 30
USER_AGENT = "Baldr-Arena-Research/1.0 (offline dataset preparation)"
RAW_DIR_NAME = "raw"


class CaptureError(RuntimeError):
    """官方歷史回應不符合本次受限擷取契約。"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _atomic_bytes(path: Path, payload: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _atomic_bytes(path, encoded)


def _bounded_read(stream: Any) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = stream.read(min(1024 * 1024, MAX_SOURCE_BYTES + 1 - size))
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        size += len(chunk)
        if size > MAX_SOURCE_BYTES:
            raise CaptureError("response exceeded 8 MiB per-year cap")


def _response_headers(headers: Any) -> dict[str, str]:
    wanted = {"content-type", "content-length", "date", "last-modified", "etag", "cache-control"}
    return {key: str(value) for key, value in headers.items() if key.casefold() in wanted}


def _validate_payload(raw: bytes, year: int) -> dict[str, Any]:
    try:
        payload = json.loads(raw.decode("utf-8-sig", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CaptureError(f"year {year}: response is not valid UTF-8 JSON") from exc
    if not isinstance(payload, dict) or payload.get("stat") != "ok" or str(payload.get("date")) != str(year):
        raise CaptureError(f"year {year}: response status/date mismatch")
    tables = payload.get("tables")
    if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
        raise CaptureError(f"year {year}: expected one table")
    table = tables[0]
    fields = table.get("fields")
    rows = table.get("data")
    total = table.get("totalCount")
    expected_fields = (
        LEGACY_FIELDS_WITH_CATEGORY_OMITTED if year <= 2019 else STANDARD_FIELDS
    )
    if not isinstance(fields, list) or fields != expected_fields:
        raise CaptureError(f"year {year}: source field names do not match the pinned TPEx annual schema")
    if not isinstance(rows, list) or type(total) is not int or total != len(rows):
        raise CaptureError(f"year {year}: field/count contract mismatch")
    if any(not isinstance(row, list) or len(row) != EXPECTED_ROW_WIDTH for row in rows):
        raise CaptureError(f"year {year}: one or more rows do not match the observed eight-value row shape")

    header_row_width_mismatch = len(fields) != EXPECTED_ROW_WIDTH
    if header_row_width_mismatch:
        suspended_rows = None
        resumed_rows = None
        both_rows = None
        category_counts = {"unknown_due_header_row_width_mismatch": len(rows)}
    else:
        field_indices = {str(name): index for index, name in enumerate(fields)}
        suspended_index = field_indices["暫停交易日期"]
        resumed_index = field_indices["恢復交易日期"]
        category_index = field_indices["有價證券類別"]
        suspended_rows = sum(
            1 for row in rows if str(row[suspended_index]).strip() not in {"", "-"}
        )
        resumed_rows = sum(
            1 for row in rows if str(row[resumed_index]).strip() not in {"", "-"}
        )
        both_rows = sum(
            1
            for row in rows
            if str(row[suspended_index]).strip() not in {"", "-"}
            and str(row[resumed_index]).strip() not in {"", "-"}
        )
        category_counts: dict[str, int] = {}
        for row in rows:
            category = str(row[category_index]).strip() or "missing_in_source"
            category_counts[category] = category_counts.get(category, 0) + 1
    return {
        "reported_total_count": total,
        "raw_row_count": len(rows),
        "fields": [str(field) for field in fields],
        "row_value_width": EXPECTED_ROW_WIDTH,
        "header_row_width_mismatch": len(fields) != EXPECTED_ROW_WIDTH,
        "schema_version_candidate": (
            "legacy_header_omits_category_value_slot"
            if fields == LEGACY_FIELDS_WITH_CATEGORY_OMITTED
            else "standard_eight_field_header"
        ),
        "derived_event_field_stats_status": (
            "unknown_due_header_row_width_mismatch"
            if header_row_width_mismatch
            else "validated_header_mapping"
        ),
        "rows_with_suspension_date": suspended_rows,
        "rows_with_resumption_date": resumed_rows,
        "rows_with_both_event_dates": both_rows,
        "source_category_counts": dict(sorted(category_counts.items())),
    }


def _capture_year(year: int, raw_dir: Path) -> dict[str, Any]:
    query = urlencode({"date": str(year), "cate": SECURITY_CATEGORY})
    url = f"{ENDPOINT}?{query}"
    record: dict[str, Any] = {
        "year_parameter": year,
        "source_id": f"tpex_sprc_historical_{year}",
        "requested_url": url,
        "method": "GET",
        "started_at_utc": _utc_now(),
        "timeout_seconds": TIMEOUT_SECONDS,
        "response_cap_bytes": MAX_SOURCE_BYTES,
    }
    request = Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            raw = _bounded_read(response)
            status_code = int(response.status)
            record.update(
                {
                    "status_code": status_code,
                    "final_url": response.geturl(),
                    "response_headers": _response_headers(response.headers),
                }
            )
    except HTTPError as exc:
        raw = exc.read(MAX_SOURCE_BYTES + 1)
        status_code = int(exc.code)
        record.update(
            {
                "status_code": status_code,
                "final_url": exc.geturl(),
                "response_headers": _response_headers(exc.headers),
            }
        )
    except (URLError, TimeoutError, OSError, CaptureError) as exc:
        record.update(
            {
                "capture_status": "capture_failed",
                "error_type": type(exc).__name__,
                "error": str(exc)[:500],
                "finished_at_utc": _utc_now(),
            }
        )
        return record

    record["received_bytes"] = len(raw)
    record["sha256"] = _sha256(raw)
    record["finished_at_utc"] = _utc_now()
    if len(raw) > MAX_SOURCE_BYTES:
        record["capture_status"] = "response_over_source_cap_not_saved"
        return record

    filename = f"tpex_sprc_historical_{year}.json"
    _atomic_bytes(raw_dir / filename, raw)
    record["raw_path"] = f"{RAW_DIR_NAME}/{filename}"
    record["capture_status"] = "captured_http_200" if status_code == 200 else "captured_non_200"
    if status_code == 200:
        try:
            record["validation"] = _validate_payload(raw, year)
        except CaptureError as exc:
            record["validation_error"] = str(exc)
            record["capture_status"] = "captured_http_200_invalid_payload"
    return record


def _write_text(path: Path, text: str) -> None:
    _atomic_bytes(path, text.encode("utf-8"))


def _make_manifest(requests: list[dict[str, Any]], output_dir: Path) -> dict[str, Any]:
    complete = len(requests) == END_YEAR - START_YEAR + 1 and all(
        item.get("status_code") == 200
        and item.get("capture_status") == "captured_http_200"
        and isinstance(item.get("validation"), dict)
        for item in requests
    )
    total_rows = sum(int(item.get("validation", {}).get("raw_row_count", 0)) for item in requests)
    def sum_known(key: str) -> int:
        return sum(
            int(item["validation"][key])
            for item in requests
            if isinstance(item.get("validation"), dict)
            and type(item["validation"].get(key)) is int
        )

    legacy_rows = sum(
        int(item.get("validation", {}).get("raw_row_count", 0))
        for item in requests
        if item.get("validation", {}).get("header_row_width_mismatch") is True
    )
    standard_rows = sum(
        int(item.get("validation", {}).get("raw_row_count", 0))
        for item in requests
        if item.get("validation", {}).get("header_row_width_mismatch") is False
    )
    return {
        "schema_version": "baldr.arena.tpex_halt_resume_raw_research.v2",
        "status": "complete_candidate_raw_capture" if complete else "partial_candidate_raw_capture",
        "supersedes": {
            "output_dir": "output/ml_arena_tpex_halt_resume_history_20261109_v1",
            "archive_sha256": SUPERSEDED_V1_ARCHIVE_SHA256,
            "reason": "v1 derived event-date/category row counts from positional indices for the 2014–2019 seven-header/eight-value schema; v2 preserves raw rows and reports those derived fields as unknown.",
            "v1_raw_source_bytes_preserved": True,
            "v1_derived_event_field_statistics_authoritative": False,
        },
        "source": {
            "venue": "TPEx",
            "description": "歷史公布暫停／恢復交易有價證券年度查詢",
            "historical_page_url": PAGE_URL,
            "openapi_catalog_url": OPENAPI_URL,
            "endpoint": ENDPOINT,
            "method": "GET",
            "query_parameters": {"date": "Gregorian year", "cate": SECURITY_CATEGORY},
            "security_category_label": "查詢參數 cate=1；歷史頁 UI 將值 1 標示為上櫃股票",
            "requested_year_range": [START_YEAR, END_YEAR],
            "captured_at_utc": _utc_now(),
        },
        "counts": {
            "planned_year_responses": END_YEAR - START_YEAR + 1,
            "http_200_valid_responses": sum(
                1 for item in requests if item.get("status_code") == 200 and isinstance(item.get("validation"), dict)
            ),
            "raw_source_rows": total_rows,
            "legacy_schema_rows_with_unknown_event_field_positions": legacy_rows,
            "standard_schema_rows_with_header_mapped_fields": standard_rows,
            "standard_schema_confirmed_rows_with_suspension_date": sum_known("rows_with_suspension_date"),
            "standard_schema_confirmed_rows_with_resumption_date": sum_known("rows_with_resumption_date"),
        },
        "annual_sources": requests,
        "source_schema_notes": [
            "2014–2019 回應欄名少了「有價證券類別」，但資料列仍有 8 個值；原始回應照原樣保存，不補欄名、不重排值，也不計算事件欄位位置。",
            "2020–2026 回應使用 8 個欄名與 8 個資料值；只有這些欄頭與值位置一致的列才計算類別／事件日期列數。",
            "查詢以 cate=1 請求上櫃股票；舊版回應未回傳類別欄，不能由該欄位獨立確認每列種類。",
        ],
        "interpretation": {
            "payloads_preserved_as_original_json_bytes": True,
            "event_rows_normalized_or_joined": False,
            "halt_intervals_inferred": False,
            "daily_tradability_status_complete": False,
            "price_limit_or_fill_feasibility_added": False,
            "transaction_costs_added": False,
            "parent_labels_modified": False,
            "formal_database_written": False,
            "model_trained": False,
            "cloud_upload_performed": False,
        },
        "output_dir_name": output_dir.name,
    }


def _report(manifest: dict[str, Any]) -> str:
    lines = [
        "# TPEx 歷史停復牌原始候選資料",
        "",
        f"狀態：`{manifest['status']}`。來源為 TPEx 歷史查詢頁，依年度及 `cate=1`（上櫃股票）逐年請求。",
        f"官方歷史查詢：[TPEx 歷史停復牌查詢]({PAGE_URL})；API 目錄：[TPEx OpenAPI]({OPENAPI_URL})。",
        "",
        "| 年度 | HTTP | 原始列數 | 有停牌日期 | 有復牌日期 | 回應 SHA-256 |",
        "|---:|---:|---:|---:|---:|---|",
    ]
    for item in manifest["annual_sources"]:
        validation = item.get("validation", {})
        def metric_text(name: str) -> Any:
            value = validation.get(name)
            return "unknown" if value is None else value

        lines.append(
            "| {year} | {status} | {rows} | {halt} | {resume} | `{sha}` |".format(
                year=item["year_parameter"],
                status=item.get("status_code", "failed"),
                rows=validation.get("raw_row_count", "—"),
                halt=metric_text("rows_with_suspension_date"),
                resume=metric_text("rows_with_resumption_date"),
                sha=item.get("sha256", "—"),
            )
        )
    lines.extend(
        [
            "",
            f"年度回應共 {manifest['counts']['planned_year_responses']} 份，通過 HTTP 200 與結構檢查的年度數為 {manifest['counts']['http_200_valid_responses']}，原始資料列 {manifest['counts']['raw_source_rows']}；舊 schema 有 {manifest['counts']['legacy_schema_rows_with_unknown_event_field_positions']} 列保留為事件欄位位置 unknown。",
            "",
            f"v2 取代 v1（ZIP SHA-256 `{SUPERSEDED_V1_ARCHIVE_SHA256}`）的衍生欄位統計判讀；v1 原始來源 bytes 保留，但不要沿用其 2014–2019 事件日期／類別統計。",
            "",
            "來源 schema 限制：2014–2019 欄名少了「有價證券類別」，但資料列仍有 8 個值；本包保留原始回應，不補欄名、不重排值，該期間類別與事件欄位位置維持 unknown。2020–2026 才是 8 欄標頭與 8 值資料列，僅此期間統計事件欄位。`cate=1` 是請求參數，不是每列身份的獨立驗證。",
            "",
            "封包保留年度 JSON 原始 bytes，不推論停牌區間、有效市場、個股代碼 episode、每日是否可成交、漲跌停鎖死、成交成本或成交結果。來源中缺少類別欄位仍留在原件；後續身份核對需保留 unknown。這不是每日可交易狀態表，也未修改 Top-150 父標籤或正式資料庫。",
            "",
            "未訓練、未上傳 Colab／Drive。",
            "",
        ]
    )
    return "\n".join(lines)


def capture(output_dir: Path) -> dict[str, Any]:
    output_root = (PROJECT_ROOT / "output").resolve()
    output_dir = output_dir.resolve()
    if not output_dir.is_relative_to(output_root):
        raise CaptureError("output directory must remain inside the repository output tree")
    if output_dir.exists():
        raise CaptureError("output directory already exists; immutable package will not be overwritten")
    output_dir.mkdir(parents=True, exist_ok=False)
    raw_dir = output_dir / RAW_DIR_NAME
    raw_dir.mkdir(exist_ok=False)
    receipt_path = output_dir / "capture_receipt.json"
    receipt: dict[str, Any] = {
        "schema_version": "baldr.arena.tpex_halt_resume_capture_receipt.v2",
        "capture_started_at_utc": _utc_now(),
        "endpoint": ENDPOINT,
        "start_year": START_YEAR,
        "end_year": END_YEAR,
        "security_category": SECURITY_CATEGORY,
        "max_source_bytes": MAX_SOURCE_BYTES,
        "max_total_bytes": MAX_TOTAL_BYTES,
        "timeout_seconds": TIMEOUT_SECONDS,
        "requests": [],
        "total_received_bytes": 0,
        "formal_database_written": False,
        "parent_package_modified": False,
        "model_trained": False,
        "cloud_upload_performed": False,
        "status": "in_progress",
    }
    _atomic_json(receipt_path, receipt)

    for year in range(START_YEAR, END_YEAR + 1):
        item = _capture_year(year, raw_dir)
        receipt["requests"].append(item)
        receipt["total_received_bytes"] += int(item.get("received_bytes", 0))
        if receipt["total_received_bytes"] > MAX_TOTAL_BYTES:
            receipt["status"] = "failed_total_byte_cap"
            _atomic_json(receipt_path, receipt)
            raise CaptureError("aggregate responses exceeded 64 MiB cap")
        _atomic_json(receipt_path, receipt)
        time.sleep(0.2)

    manifest = _make_manifest(receipt["requests"], output_dir)
    _atomic_json(output_dir / "manifest.json", manifest)
    _write_text(output_dir / "quality_report.md", _report(manifest))
    _write_text(
        output_dir / "README.md",
        "# TPEx 2014–2026 歷史停復牌原件候選 v2\n\n"
        "此目錄保存 TPEx 官方歷史查詢逐年 JSON 原始回應及其雜湊。欄位語意與限制見 `manifest.json`、`quality_report.md`。"
        "本包不代表每日停牌／可成交狀態完整。\n",
    )
    zip_path = output_dir / "arena_tpex_halt_resume_history_2014_2026_v2.zip"
    with ZipFile(zip_path, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(output_dir.rglob("*")):
            if path.is_file() and path != zip_path and path.name != receipt_path.name:
                archive.write(path, path.relative_to(output_dir).as_posix())
    archive_bytes = zip_path.read_bytes()
    receipt["capture_finished_at_utc"] = _utc_now()
    receipt["status"] = manifest["status"]
    receipt["manifest_sha256"] = _sha256((output_dir / "manifest.json").read_bytes())
    receipt["archive_path"] = zip_path.name
    receipt["archive_sha256"] = _sha256(archive_bytes)
    receipt["archive_size_bytes"] = len(archive_bytes)
    _atomic_json(receipt_path, receipt)
    return {
        "status": receipt["status"],
        "output_dir": str(output_dir),
        "archive_path": str(zip_path),
        "archive_sha256": receipt["archive_sha256"],
        "total_received_bytes": receipt["total_received_bytes"],
        "http_200_valid_responses": manifest["counts"]["http_200_valid_responses"],
        "raw_source_rows": manifest["counts"]["raw_source_rows"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        result = capture(args.output_dir)
    except (CaptureError, OSError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "complete_candidate_raw_capture" else 2


if __name__ == "__main__":
    raise SystemExit(main())
