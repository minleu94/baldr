"""Capture missing TPEx server-paginated termination rows for Arena research."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE_DIR = (
    PROJECT_ROOT
    / "output/historical_issuer_denominator_research/official_historical_issuer_sources_2014_2026/"
    "official-issuer-capture-20261108T202246Z"
)
DEFAULT_OUTPUT_PARENT = (
    PROJECT_ROOT
    / "output/historical_issuer_denominator_research/official_historical_issuer_sources_2014_2026/pagination"
)
ENDPOINT = "https://www.tpex.org.tw/www/zh-tw/company/deListed"
PAGE_SIZE = 10
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
TIMEOUT_SECONDS = 30
USER_AGENT = "Baldr-Arena-Research/1.0 (offline dataset preparation)"


class CaptureError(RuntimeError):
    """A paginated source response violated its capture contract."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    data = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    with temporary.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _page_counts(source_dir: Path) -> tuple[dict[int, tuple[int, int]], str]:
    receipt = json.loads((source_dir / "capture_receipt.json").read_text(encoding="utf-8"))
    if receipt.get("status") != "complete" or receipt.get("http_200_count") != 28:
        raise CaptureError("base 2014-2026 source capture is incomplete")
    attempts = list(receipt.get("requests", [])) + list(receipt.get("retry_attempts", []))
    records: dict[str, dict[str, Any]] = {}
    for item in attempts:
        if item.get("status_code") == 200:
            records[item["source_id"]] = item
    expected_years: dict[int, tuple[int, int]] = {}
    for year in range(2014, 2027):
        source_id = f"tpex_terminated_{year}"
        item = records.get(source_id)
        if not item:
            raise CaptureError(f"successful TPEx first page missing: {year}")
        raw_path = source_dir / str(item["raw_path"])
        body = raw_path.read_bytes()
        if _sha256(body) != item.get("sha256"):
            raise CaptureError(f"TPEx first page hash mismatch: {year}")
        payload = json.loads(body.decode("utf-8-sig", errors="strict"))
        table = payload["tables"][0]
        total = int(table["totalCount"])
        returned = len(table["data"])
        if payload.get("stat") != "ok" or returned > PAGE_SIZE or total < returned:
            raise CaptureError(f"TPEx first page shape invalid: {year}")
        expected_years[year] = (total, returned)
    return expected_years, hashlib.sha256((source_dir / "capture_receipt.json").read_bytes()).hexdigest()


def _read_limited(stream: Any) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = stream.read(min(1024 * 1024, MAX_SOURCE_BYTES + 1 - size))
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        size += len(chunk)
        if size > MAX_SOURCE_BYTES:
            raise CaptureError("page response exceeded per-source limit")


def _page_table(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise CaptureError("TPEx page response must be an object")
    if "tables" in payload:
        tables = payload.get("tables")
        if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
            raise CaptureError("TPEx page response has an invalid tables array")
        return tables[0]
    return payload


def _validate_page_payload(payload: Any, item: dict[str, Any]) -> int:
    table = _page_table(payload)
    rows = table.get("data")
    if (
        payload.get("stat") != "ok"
        or int(table.get("totalCount", -1)) != item["total_count"]
        or not isinstance(rows, list)
        or len(rows) != item["expected_rows"]
    ):
        raise CaptureError(f"TPEx page contract mismatch: {item['source_id']}")
    return len(rows)


def _plan(pages: dict[int, tuple[int, int]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for year, (total, first_returned) in sorted(pages.items()):
        if total == first_returned:
            continue
        for offset in range(first_returned, total, PAGE_SIZE):
            items.append(
                {
                    "source_id": f"tpex_terminated_{year}_offset_{offset}",
                    "year": year,
                    "offset": offset,
                    "expected_rows": min(PAGE_SIZE, total - offset),
                    "total_count": total,
                }
            )
    return items


def capture(source_dir: Path, output_parent: Path) -> dict[str, Any]:
    output_root = (PROJECT_ROOT / "output").resolve()
    source_dir = source_dir.resolve(strict=True)
    output_parent.mkdir(parents=True, exist_ok=True)
    output_parent = output_parent.resolve(strict=True)
    if not source_dir.is_relative_to(output_root) or not output_parent.is_relative_to(output_root):
        raise CaptureError("input and output must remain under repository ignored output")
    pages, source_receipt_sha = _page_counts(source_dir)
    plan = _plan(pages)
    run_id = "tpex-issuer-pagination-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = output_parent / run_id
    run_dir.mkdir(exist_ok=False)
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(exist_ok=False)
    receipt: dict[str, Any] = {
        "schema_version": "baldr.arena.tpex_issuer_pagination_capture.v1",
        "run_id": run_id,
        "created_at_utc": _utc_now(),
        "source_capture_dir": str(source_dir),
        "source_capture_receipt_sha256": source_receipt_sha,
        "endpoint": ENDPOINT,
        "method": "POST",
        "page_size": PAGE_SIZE,
        "planned_page_count": len(plan),
        "max_source_bytes": MAX_SOURCE_BYTES,
        "max_total_bytes": MAX_TOTAL_BYTES,
        "timeout_seconds": TIMEOUT_SECONDS,
        "requests": [],
        "total_received_bytes": 0,
        "formal_database_written": False,
        "status": "in_progress",
    }
    receipt_path = run_dir / "pagination_capture_receipt.json"
    _atomic_json(receipt_path, receipt)

    for index, item in enumerate(plan, start=1):
        params = [
            ("code", ""),
            ("date", str(item["year"])),
            ("reason", "-1"),
            ("response", "json"),
            ("paging-table", "0"),
            ("paging-size", str(PAGE_SIZE)),
            ("paging-offset", str(item["offset"])),
            ("paging-order", "0"),
            ("paging-dir", "asc"),
        ]
        body = urlencode(params).encode("ascii")
        request_record: dict[str, Any] = {
            **item,
            "requested_url": ENDPOINT,
            "method": "POST",
            "form_sha256": _sha256(body),
            "form_fields": dict(params),
            "captured_at_started_utc": _utc_now(),
            "timeout_seconds": TIMEOUT_SECONDS,
            "response_cap_bytes": MAX_SOURCE_BYTES,
        }
        req = Request(
            ENDPOINT,
            data=body,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "X-Requested-With": "XMLHttpRequest",
                "Origin": "https://www.tpex.org.tw",
                "Referer": "https://www.tpex.org.tw/zh-tw/mainboard/listed/delisted.html",
            },
            method="POST",
        )
        try:
            with urlopen(req, timeout=TIMEOUT_SECONDS) as response:
                response_raw = _read_limited(response)
                raw_path = raw_dir / f"{item['source_id']}.bin"
                with raw_path.open("xb") as stream:
                    stream.write(response_raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                request_record.update(
                    {
                        "status_code": int(response.status),
                        "final_url": response.geturl(),
                        "content_type": response.headers.get("Content-Type"),
                        "received_bytes": len(response_raw),
                        "sha256": _sha256(response_raw),
                        "raw_path": f"raw/{raw_path.name}",
                    }
                )
                payload = json.loads(response_raw.decode("utf-8-sig", errors="strict"))
                returned_rows = _validate_page_payload(payload, item)
                request_record.update(
                    {
                        "capture_status": "captured_and_pagination_validated",
                        "returned_row_count": returned_rows,
                    }
                )
        except HTTPError as exc:
            raw = exc.read(MAX_SOURCE_BYTES + 1)
            request_record.update(
                {
                    "status_code": int(exc.code),
                    "final_url": exc.geturl(),
                    "content_type": exc.headers.get("Content-Type"),
                    "received_bytes": len(raw),
                    "sha256": _sha256(raw),
                    "capture_status": "captured_non_200",
                }
            )
        except (URLError, TimeoutError, OSError, CaptureError, ValueError, KeyError, TypeError) as exc:
            request_record.update(
                {
                    "capture_status": "capture_or_parse_failed",
                    "error_type": type(exc).__name__,
                    "error": str(exc)[:500],
                }
            )
        request_record["captured_at_finished_utc"] = _utc_now()
        receipt["requests"].append(request_record)
        receipt["total_received_bytes"] = sum(int(value.get("received_bytes", 0)) for value in receipt["requests"])
        if receipt["total_received_bytes"] > MAX_TOTAL_BYTES:
            receipt["status"] = "failed_total_byte_cap"
            _atomic_json(receipt_path, receipt)
            raise CaptureError("aggregate pagination response bytes exceeded cap")
        _atomic_json(receipt_path, receipt)
        print(f"{index}/{len(plan)} {item['source_id']}: {request_record['capture_status']}", flush=True)
        if index < len(plan):
            time.sleep(0.2)

    success_count = sum(item.get("capture_status") == "captured_and_pagination_validated" for item in receipt["requests"])
    receipt["status"] = "complete" if success_count == len(plan) else "partial"
    receipt["completed_at_utc"] = _utc_now()
    _atomic_json(receipt_path, receipt)
    return {
        "status": receipt["status"],
        "run_id": run_id,
        "output_dir": str(run_dir),
        "request_count": len(plan),
        "validated_page_count": success_count,
        "total_received_bytes": receipt["total_received_bytes"],
    }


def validate_existing(run_dir: Path) -> dict[str, Any]:
    output_root = (PROJECT_ROOT / "output").resolve()
    run_dir = run_dir.resolve(strict=True)
    if not run_dir.is_relative_to(output_root):
        raise CaptureError("pagination run must remain under repository ignored output")
    receipt_path = run_dir / "pagination_capture_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("schema_version") != "baldr.arena.tpex_issuer_pagination_capture.v1":
        raise CaptureError("unsupported pagination receipt")
    validated = 0
    for item in receipt.get("requests", []):
        raw_path_text = item.get("raw_path")
        if not isinstance(raw_path_text, str):
            continue
        raw_path = (run_dir / raw_path_text).resolve(strict=True)
        if not raw_path.is_relative_to(run_dir):
            raise CaptureError("pagination raw response escaped run directory")
        raw = raw_path.read_bytes()
        if len(raw) != item.get("received_bytes") or _sha256(raw) != item.get("sha256"):
            raise CaptureError(f"pagination raw hash mismatch: {item.get('source_id')}")
        item_plan = {
            "source_id": item["source_id"],
            "year": item["year"],
            "offset": item["offset"],
            "expected_rows": item["expected_rows"],
            "total_count": item["total_count"],
        }
        payload = json.loads(raw.decode("utf-8-sig", errors="strict"))
        returned_rows = _validate_page_payload(payload, item_plan)
        item["capture_status"] = "captured_and_pagination_validated"
        item["returned_row_count"] = returned_rows
        validated += 1
    receipt["validated_page_count"] = validated
    receipt["status"] = "complete" if validated == receipt.get("planned_page_count") else "partial"
    receipt["readback_validated_at_utc"] = _utc_now()
    _atomic_json(receipt_path, receipt)
    return {
        "status": receipt["status"],
        "run_id": receipt["run_id"],
        "validated_page_count": validated,
        "output_dir": str(run_dir),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture TPEx server-paginated historical issuer termination rows.")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    parser.add_argument("--output-parent", type=Path, default=DEFAULT_OUTPUT_PARENT)
    parser.add_argument("--validate-existing-run", type=Path)
    args = parser.parse_args(argv)
    result = validate_existing(args.validate_existing_run) if args.validate_existing_run else capture(args.source_dir, args.output_parent)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
