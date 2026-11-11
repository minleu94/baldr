"""Capture TPEx official face-value and ETF split resumption tables as raw Arena candidates.

This script preserves the source responses unchanged. It does not infer action factors,
apply adjustments, modify parent labels, write the formal database, train, or upload.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any
from zipfile import ZIP_STORED, ZipFile

import requests


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "output/tpex_action_reference_candidates_20261109_v1"
DEFAULT_STAGING_ROOT = ROOT / "output/.staging/tpex_action_reference_candidates"
QUERY_START = date(2014, 1, 1)
QUERY_END = date(2026, 11, 6)
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_RETRIES = 3
USER_AGENT = "BaldrArenaResearch/1.0 (offline candidate data capture)"

SOURCES = (
    {
        "source_id": "par_value_resume_reference",
        "source_page": "https://www.tpex.org.tw/zh-tw/announce/market/change/reference.html",
        "endpoint": "https://www.tpex.org.tw/www/zh-tw/bulletin/pvChgRslt",
        "category": "par_value_change_resume_reference",
    },
    {
        "source_id": "etf_split_resume_reference",
        "source_page": "https://www.tpex.org.tw/zh-tw/announce/market/etf-split/reference.html",
        "endpoint": "https://www.tpex.org.tw/www/zh-tw/bulletin/etfSplitRslt",
        "category": "etf_split_resume_reference",
    },
    {
        "source_id": "etf_reverse_split_resume_reference",
        "source_page": "https://www.tpex.org.tw/zh-tw/announce/market/etf-rev-split/reference.html",
        "endpoint": "https://www.tpex.org.tw/www/zh-tw/bulletin/etfRvsRslt",
        "category": "etf_reverse_split_resume_reference",
    },
)


class CaptureError(RuntimeError):
    """A path, size, or source response violated the bounded capture contract."""


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _bounded_response(response: requests.Response) -> bytes:
    chunks: list[bytes] = []
    size = 0
    for chunk in response.iter_content(chunk_size=1024 * 1024):
        if not chunk:
            continue
        size += len(chunk)
        if size > MAX_SOURCE_BYTES:
            raise CaptureError("response_exceeded_16_mib_cap")
        chunks.append(chunk)
    return b"".join(chunks)


def _inspect_payload(body: bytes) -> dict[str, Any]:
    result: dict[str, Any] = {
        "json_valid": False,
        "source_stat": "",
        "source_date": "",
        "table_count": 0,
        "row_count": 0,
        "tables": [],
        "schema_status": "unknown",
    }
    try:
        payload = json.loads(body.decode("utf-8-sig", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        result["schema_status"] = "not_json"
        return result
    result["json_valid"] = True
    if not isinstance(payload, dict):
        result["schema_status"] = "json_root_not_object"
        return result
    result["source_stat"] = str(payload.get("stat") or "")
    result["source_date"] = str(payload.get("date") or "")
    raw_tables = payload.get("tables")
    if not isinstance(raw_tables, list):
        result["schema_status"] = "tables_missing_or_invalid"
        return result
    table_receipts: list[dict[str, Any]] = []
    all_valid = True
    total_rows = 0
    for table_index, table in enumerate(raw_tables):
        if not isinstance(table, dict):
            all_valid = False
            table_receipts.append({"table_index": table_index, "valid": False, "reason": "table_not_object"})
            continue
        fields = table.get("fields")
        rows = table.get("data")
        total_count = table.get("totalCount")
        fields_valid = isinstance(fields, list) and all(isinstance(field, str) for field in fields)
        rows_valid = isinstance(rows, list) and all(
            isinstance(row, list) and fields_valid and len(row) == len(fields) for row in rows
        )
        count_valid = type(total_count) is int and isinstance(rows, list) and total_count == len(rows)
        valid = fields_valid and rows_valid and count_valid
        if not valid:
            all_valid = False
        row_count = len(rows) if isinstance(rows, list) else 0
        total_rows += row_count
        table_receipts.append(
            {
                "table_index": table_index,
                "valid": valid,
                "field_count": len(fields) if isinstance(fields, list) else None,
                "fields": fields if fields_valid else None,
                "total_count": total_count if type(total_count) is int else None,
                "row_count": row_count,
                "field_names_sha256": _sha256_bytes(
                    json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                ) if fields_valid else None,
            }
        )
    result.update(
        {
            "table_count": len(raw_tables),
            "row_count": total_rows,
            "tables": table_receipts,
            "schema_status": "valid" if all_valid and result["source_stat"] == "ok" else "invalid_or_source_not_ok",
        }
    )
    return result


def _query_year(
    session: requests.Session,
    source: dict[str, str],
    start: date,
    end: date,
    raw_dir: Path,
) -> tuple[list[dict[str, Any]], int]:
    params = {
        "startDate": start.strftime("%Y/%m/%d"),
        "endDate": end.strftime("%Y/%m/%d"),
        "response": "json",
    }
    attempts: list[dict[str, Any]] = []
    saved_bytes = 0
    raw_base = f"{source['source_id']}_{start.year}"
    for attempt_number in range(1, MAX_RETRIES + 1):
        captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        status_code: int | None = None
        content_type = ""
        body = b""
        request_error = ""
        try:
            with session.post(
                source["endpoint"],
                data=params,
                timeout=(15, 60),
                stream=True,
            ) as response:
                status_code = response.status_code
                content_type = response.headers.get("Content-Type", "")
                body = _bounded_response(response)
        except (requests.RequestException, CaptureError) as exc:
            request_error = f"{type(exc).__name__}:{exc}"
        raw_name = f"{raw_base}_attempt{attempt_number}.bin"
        raw_path = raw_dir / raw_name
        raw_path.write_bytes(body)
        saved_bytes += len(body)
        payload_info = _inspect_payload(body)
        success = status_code == 200 and payload_info["schema_status"] == "valid"
        attempts.append(
            {
                "attempt": attempt_number,
                "request_started_at_utc": captured_at,
                "source_id": source["source_id"],
                "category": source["category"],
                "source_page": source["source_page"],
                "endpoint": source["endpoint"],
                "request_parameters": params,
                "http_status": status_code,
                "content_type": content_type,
                "request_error": request_error,
                "response_path": f"raw/{raw_name}",
                "response_bytes": len(body),
                "response_sha256": _sha256_bytes(body),
                **payload_info,
                "status": "success" if success else "failed",
            }
        )
        if success:
            break
        if attempt_number < MAX_RETRIES:
            time.sleep(1.0 * attempt_number)
    return attempts, saved_bytes


def capture(output_dir: Path, staging_root: Path, interval_seconds: float) -> dict[str, Any]:
    output_dir = output_dir if output_dir.is_absolute() else ROOT / output_dir
    output_dir = Path(os.path.abspath(os.fspath(output_dir)))
    output_root = Path(os.path.abspath(os.fspath(ROOT / "output")))
    if output_dir == output_root or not output_dir.is_relative_to(output_root):
        raise CaptureError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise CaptureError("output_exists_create_only")
    staging_root = staging_root if staging_root.is_absolute() else ROOT / staging_root
    staging_root = Path(os.path.abspath(os.fspath(staging_root)))
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_root.mkdir(parents=True, exist_ok=True)
    if staging_root.resolve().drive != output_dir.parent.resolve().drive:
        raise CaptureError("staging_and_destination_must_share_volume")

    staging_dir = Path(tempfile.mkdtemp(prefix="tpex-action-reference-", dir=staging_root))
    raw_dir = staging_dir / "raw"
    raw_dir.mkdir()
    receipts: list[dict[str, Any]] = []
    total_bytes = 0
    years = range(QUERY_START.year, QUERY_END.year + 1)
    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})
        for source in SOURCES:
            session.headers["Referer"] = source["source_page"]
            for year in years:
                start = max(QUERY_START, date(year, 1, 1))
                end = min(QUERY_END, date(year, 12, 31))
                attempts, response_bytes = _query_year(session, source, start, end, raw_dir)
                total_bytes += response_bytes
                if total_bytes > MAX_TOTAL_BYTES:
                    raise CaptureError("aggregate_response_exceeded_128_mib_cap")
                receipts.extend(attempts)
                final = attempts[-1]
                print(
                    f"{source['source_id']}:{year}:status={final['status']}:rows={final['row_count']}:attempts={len(attempts)}",
                    flush=True,
                )
                if interval_seconds > 0:
                    time.sleep(interval_seconds)

    successful = sum(item["status"] == "success" for item in receipts if item["attempt"] == 1 or item["status"] == "success")
    request_groups = len(SOURCES) * len(years)
    final_receipts: dict[tuple[str, int], dict[str, Any]] = {}
    for item in receipts:
        year = int(item["request_parameters"]["startDate"][:4])
        key = (item["source_id"], year)
        final_receipts[key] = item
    successful_groups = sum(item["status"] == "success" for item in final_receipts.values())
    row_counts: dict[str, int] = {source["source_id"]: 0 for source in SOURCES}
    for item in final_receipts.values():
        if item["status"] == "success":
            row_counts[item["source_id"]] += int(item["row_count"])

    raw_files = [
        {"path": f"raw/{path.name}", "size_bytes": path.stat().st_size, "sha256": _sha256_file(path)}
        for path in sorted(raw_dir.glob("*.bin"))
    ]
    capture_status = "complete_responses" if successful_groups == request_groups else "partial_responses"
    _write_json(staging_dir / "request_receipts.json", receipts)
    _write_json(
        staging_dir / "manifest.json",
        {
            "schema_version": "baldr.tpex_action_reference_candidates.v1",
            "status": capture_status,
            "query_start_date": QUERY_START.isoformat(),
            "query_end_date": QUERY_END.isoformat(),
            "requested_source_year_groups": request_groups,
            "successful_source_year_groups": successful_groups,
            "source_row_counts_by_category": row_counts,
            "source_descriptions": list(SOURCES),
            "annual_response_receipts": receipts,
            "raw_files": raw_files,
            "limits": {
                "max_response_bytes": MAX_SOURCE_BYTES,
                "max_total_response_bytes": MAX_TOTAL_BYTES,
                "max_attempts_per_source_year": MAX_RETRIES,
                "query_interval_seconds": interval_seconds,
            },
            "qualification": {
                "raw_source_candidates_only": True,
                "historical_source_completeness_proven": False,
                "action_factor_applied": False,
                "parent_label_modified": False,
                "formal_database_written": False,
                "model_training_performed": False,
                "cloud_upload_performed": False,
                "missing_rows_mean_no_action": False,
            },
            "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    )
    lines = [
        "# TPEx 面額變更與 ETF 分割／反分割恢復交易原始候選",
        "",
        f"- Query span: {QUERY_START.isoformat()} through {QUERY_END.isoformat()}.",
        f"- Successful source/year responses: {successful_groups}/{request_groups}.",
        "- Raw response bytes are retained unchanged with per-attempt receipts and SHA-256.",
        "- Empty responses or an unobserved event do not prove historical source completeness or no corporate action.",
        "- No ratio was inferred from rounded prices; no factor was applied and no parent label was modified.",
        "- Candidate originals only; no formal database write, model training, or cloud upload.",
        "",
        "| Source | Rows in successfully parsed responses | Successful year groups |",
        "|---|---:|---:|",
    ]
    lines.extend(
        f"| {source['source_id']} | {row_counts[source['source_id']]:,} | "
        f"{sum(item['source_id'] == source['source_id'] and item['status'] == 'success' for item in final_receipts.values())}/{len(years)} |"
        for source in SOURCES
    )
    (staging_dir / "quality_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    archive_path = staging_dir / "tpex_action_reference_candidates_v1.zip"
    with ZipFile(archive_path, "w", ZIP_STORED) as archive:
        for path in sorted(staging_dir.rglob("*")):
            if path.is_file() and path != archive_path and not path.name.endswith(".sha256"):
                archive.write(path, arcname=path.relative_to(staging_dir).as_posix())
    archive_sha = _sha256_file(archive_path)
    (staging_dir / (archive_path.name + ".sha256")).write_text(
        f"{archive_sha}  {archive_path.name}\n", encoding="ascii", newline="\n"
    )
    with ZipFile(archive_path) as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise CaptureError(f"zip_crc_failure:{bad_member}")
    receipt = {
        "status": capture_status,
        "destination": str(output_dir),
        "requested_source_year_groups": request_groups,
        "successful_source_year_groups": successful_groups,
        "source_row_counts_by_category": row_counts,
        "response_bytes": total_bytes,
        "raw_file_count": len(raw_files),
        "archive_size_bytes": archive_path.stat().st_size,
        "archive_sha256": archive_sha,
    }
    _write_json(staging_dir / "capture_report.json", receipt)
    try:
        staging_dir.rename(output_dir)
    except FileExistsError as exc:
        raise CaptureError("output_exists_create_only") from exc
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True), flush=True)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--staging-root", type=Path, default=DEFAULT_STAGING_ROOT)
    parser.add_argument("--interval-seconds", type=float, default=0.75)
    args = parser.parse_args()
    try:
        receipt = capture(args.output, args.staging_root, args.interval_seconds)
    except Exception as exc:
        print(f"capture_failed:{type(exc).__name__}:{exc}", flush=True)
        return 1
    return 0 if receipt["status"] == "complete_responses" else 2


if __name__ == "__main__":
    raise SystemExit(main())
