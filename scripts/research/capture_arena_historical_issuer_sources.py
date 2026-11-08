"""Capture official TWSE/TPEx roster and annual termination source responses.

This research collector writes immutable raw source bytes and a per-request
receipt under ignored output. It never touches the formal database.
"""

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
from urllib.request import Request, urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PARENT = PROJECT_ROOT / "output/historical_issuer_denominator_research"
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
TIMEOUT_SECONDS = 30
USER_AGENT = "Baldr-Arena-Research/1.0 (offline dataset preparation)"


class CaptureError(RuntimeError):
    """A bounded source-capture contract failed."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    payload = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    with temporary.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _request_plan() -> list[tuple[str, str]]:
    requests: list[tuple[str, str]] = [
        ("twse_current_roster", "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"),
        ("tpex_current_roster", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"),
    ]
    for year in range(2014, 2027):
        requests.append(
            (
                f"twse_terminated_{year}",
                "https://www.twse.com.tw/company/suspendListingCsvAndHtml"
                f"?lang=en&selectYear={year}&type=html",
            )
        )
        requests.append(
            (
                f"tpex_terminated_{year}",
                "https://www.tpex.org.tw/www/zh-tw/company/deListed"
                f"?code=&date={year}&reason=-1&response=csv",
            )
        )
    return requests


def _selected_headers(headers: Any) -> dict[str, str]:
    wanted = {"content-type", "content-length", "date", "last-modified", "etag", "cache-control"}
    return {
        key: str(value)
        for key, value in headers.items()
        if key.casefold() in wanted
    }


def _read_bounded(response: Any) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = response.read(min(1024 * 1024, MAX_SOURCE_BYTES + 1 - total))
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        total += len(chunk)
        if total > MAX_SOURCE_BYTES:
            raise CaptureError("response exceeded per-source cap")


def _write_body(raw_dir: Path, source_id: str, body: bytes, *, suffix: str = "") -> str:
    filename = source_id + suffix + ".bin"
    path = raw_dir / filename
    with path.open("xb") as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    return f"raw/{filename}"


def _capture_one(source_id: str, url: str, raw_dir: Path, *, suffix: str = "") -> dict[str, Any]:
    request_record: dict[str, Any] = {
        "source_id": source_id,
        "requested_url": url,
        "method": "GET",
        "captured_at_started_utc": _utc_now(),
        "timeout_seconds": TIMEOUT_SECONDS,
        "response_cap_bytes": MAX_SOURCE_BYTES,
    }
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/html,*/*"})
    try:
        with urlopen(req, timeout=TIMEOUT_SECONDS) as response:
            body = _read_bounded(response)
            request_record.update(
                {
                    "status_code": int(response.status),
                    "final_url": response.geturl(),
                    "response_headers": _selected_headers(response.headers),
                    "received_bytes": len(body),
                    "sha256": _sha256(body),
                    "raw_path": _write_body(raw_dir, source_id, body, suffix=suffix),
                    "capture_status": "captured_http_200" if response.status == 200 else "captured_non_200",
                }
            )
    except HTTPError as exc:
        body = exc.read(MAX_SOURCE_BYTES + 1)
        request_record.update(
            {
                "status_code": int(exc.code),
                "final_url": exc.geturl(),
                "response_headers": _selected_headers(exc.headers),
                "received_bytes": len(body),
                "sha256": _sha256(body),
                "raw_path": _write_body(raw_dir, source_id, body, suffix=suffix) if len(body) <= MAX_SOURCE_BYTES else None,
                "capture_status": "captured_non_200",
            }
        )
    except (URLError, TimeoutError, OSError, CaptureError) as exc:
        request_record.update(
            {
                "capture_status": "capture_failed",
                "error_type": type(exc).__name__,
                "error": str(exc)[:500],
            }
        )
    request_record["captured_at_finished_utc"] = _utc_now()
    return request_record


def _retry_after_seconds(run_dir: Path, failed_record: dict[str, Any]) -> int:
    raw_path = failed_record.get("raw_path")
    if not isinstance(raw_path, str):
        return 0
    path = (run_dir / raw_path).resolve()
    if not path.is_relative_to(run_dir.resolve()):
        raise CaptureError("retry response raw path escaped run directory")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return 0
    retry_after = payload.get("retry_after") if isinstance(payload, dict) else None
    retryable = payload.get("retryable") if isinstance(payload, dict) else None
    if retryable is True and type(retry_after) is int and 0 <= retry_after <= 300:
        return retry_after
    return 0


def retry_source(run_dir: Path, source_id: str) -> dict[str, Any]:
    output_root = (PROJECT_ROOT / "output").resolve()
    resolved_run = run_dir.resolve(strict=True)
    if not resolved_run.is_relative_to(output_root):
        raise CaptureError("retry run must remain under the repository output tree")
    receipt_path = resolved_run / "capture_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    plan = dict(_request_plan())
    if source_id not in plan:
        raise CaptureError("retry source is not in the bounded official request plan")
    previous = [item for item in receipt.get("requests", []) if item.get("source_id") == source_id]
    if len(previous) != 1 or previous[0].get("status_code") == 200:
        raise CaptureError("retry is allowed only for one previously failed source")
    retry_attempts = receipt.setdefault("retry_attempts", [])
    if any(item.get("source_id") == source_id for item in retry_attempts):
        raise CaptureError("a retry attempt is already recorded for this source")
    wait_seconds = _retry_after_seconds(resolved_run, previous[0])
    try:
        completed_at = datetime.fromisoformat(previous[0]["captured_at_finished_utc"])
        elapsed = (datetime.now(timezone.utc) - completed_at.astimezone(timezone.utc)).total_seconds()
    except (KeyError, TypeError, ValueError):
        elapsed = float(wait_seconds)
    if elapsed < wait_seconds:
        time.sleep(wait_seconds - elapsed)

    retry = _capture_one(source_id, plan[source_id], resolved_run / "raw", suffix="_retry1")
    retry_attempts.append(retry)
    receipt["total_received_bytes"] = sum(
        int(item.get("received_bytes", 0))
        for item in list(receipt.get("requests", [])) + retry_attempts
    )
    if receipt["total_received_bytes"] > MAX_TOTAL_BYTES:
        receipt["status"] = "failed_total_byte_cap"
        _atomic_json(receipt_path, receipt)
        raise CaptureError("aggregate response bytes exceeded cap")
    successful_ids = {
        item.get("source_id")
        for item in list(receipt.get("requests", [])) + retry_attempts
        if item.get("status_code") == 200
    }
    receipt["http_200_count"] = len(successful_ids)
    receipt["status"] = "complete" if len(successful_ids) == receipt["planned_request_count"] else "partial"
    receipt["completed_at_utc"] = _utc_now()
    _atomic_json(receipt_path, receipt)
    return {
        "status": receipt["status"],
        "source_id": source_id,
        "retry_status": retry["capture_status"],
        "http_200_count": receipt["http_200_count"],
        "output_dir": str(resolved_run),
    }


def capture(output_parent: Path) -> dict[str, Any]:
    resolved_parent = output_parent.resolve()
    if not resolved_parent.is_relative_to((PROJECT_ROOT / "output").resolve()):
        raise CaptureError("output must remain under the repository output tree")
    run_id = "official-issuer-capture-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_dir = resolved_parent / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    raw_dir = output_dir / "raw"
    raw_dir.mkdir(exist_ok=False)

    plan = _request_plan()
    receipt: dict[str, Any] = {
        "schema_version": "baldr.arena.issuer_source_capture.v1",
        "run_id": run_id,
        "purpose": "candidate historical venue and issuer episode coverage for Arena data",
        "created_at_utc": _utc_now(),
        "planned_request_count": len(plan),
        "max_source_bytes": MAX_SOURCE_BYTES,
        "max_total_bytes": MAX_TOTAL_BYTES,
        "timeout_seconds": TIMEOUT_SECONDS,
        "formal_database_written": False,
        "requests": [],
        "total_received_bytes": 0,
        "status": "in_progress",
    }
    receipt_path = output_dir / "capture_receipt.json"
    _atomic_json(receipt_path, receipt)

    for index, (source_id, url) in enumerate(plan, start=1):
        request_record = _capture_one(source_id, url, raw_dir)
        receipt["requests"].append(request_record)
        receipt["total_received_bytes"] = sum(
            int(item.get("received_bytes", 0)) for item in receipt["requests"]
        )
        if receipt["total_received_bytes"] > MAX_TOTAL_BYTES:
            receipt["status"] = "failed_total_byte_cap"
            _atomic_json(receipt_path, receipt)
            raise CaptureError("aggregate response bytes exceeded cap")
        _atomic_json(receipt_path, receipt)
        print(f"{index}/{len(plan)} {source_id}: {request_record['capture_status']}", flush=True)
        if index < len(plan):
            time.sleep(0.2)

    success_count = sum(item.get("status_code") == 200 for item in receipt["requests"])
    receipt["http_200_count"] = success_count
    receipt["status"] = "complete" if success_count == len(plan) else "partial"
    receipt["completed_at_utc"] = _utc_now()
    _atomic_json(receipt_path, receipt)
    return {
        "status": receipt["status"],
        "output_dir": str(output_dir),
        "request_count": len(plan),
        "http_200_count": success_count,
        "total_received_bytes": receipt["total_received_bytes"],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture current issuer rosters and 2014-2026 termination records.")
    parser.add_argument(
        "--output-parent",
        type=Path,
        default=DEFAULT_PARENT / "official_historical_issuer_sources_2014_2026",
    )
    parser.add_argument("--retry-run-dir", type=Path)
    parser.add_argument("--retry-source")
    args = parser.parse_args(argv)
    if bool(args.retry_run_dir) != bool(args.retry_source):
        parser.error("--retry-run-dir and --retry-source must be supplied together")
    if args.retry_run_dir:
        result = retry_source(args.retry_run_dir, args.retry_source)
    else:
        args.output_parent.mkdir(parents=True, exist_ok=True)
        result = capture(args.output_parent)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
