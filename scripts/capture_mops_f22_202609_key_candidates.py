"""擷取五個 2026-09 MOPS F22 明細頁的隔離候選原件。"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


_KEYS = (
    ("3390", "TPEX"),
    ("4426", "TWSE"),
    ("4577", "TPEX"),
    ("4739", "TWSE"),
    ("6441", "TPEX"),
)
_PERIOD = "2026-09"
_ROC_YEAR = "115"
_MONTH = "09"
_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_MAX_TOTAL_BYTES = 40 * 1024 * 1024
_TIMEOUT_SECONDS = 30
_ENDPOINT = "https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs"
_DENIAL_MARKERS = ("安全性考量", "無法呈現")


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _url(code: str) -> str:
    query = urlencode(
        {
            "encodeURIComponent": "1",
            "step": "1",
            "firstin": "1",
            "off": "1",
            "keyword4": "",
            "code1": "",
            "TYPEK2": "",
            "checkbtn": "",
            "queryName": "co_id",
            "inpuType": "co_id",
            "TYPEK": "all",
            "isnew": "false",
            "co_id": code,
            "year": _ROC_YEAR,
            "month": _MONTH,
        }
    )
    return f"{_ENDPOINT}?{query}"


def _decode_for_guard(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp950", "big5"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return ""


def _selected_headers(headers: Any) -> dict[str, str]:
    allowed = {"content-length", "content-type", "date", "etag", "last-modified"}
    return {
        key: str(value)
        for key, value in headers.items()
        if key.casefold() in allowed
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _capture_one(code: str, market: str, run_dir: Path) -> dict[str, Any]:
    request_url = _url(code)
    receipt: dict[str, Any] = {
        "code": code,
        "market": market,
        "period": _PERIOD,
        "request_method": "GET",
        "request_url": request_url,
        "request_started_at_utc": _now_utc(),
        "timeout_seconds": _TIMEOUT_SECONDS,
        "max_response_bytes": _MAX_RESPONSE_BYTES,
        "retries": 0,
        "status": "not_started",
    }
    request = Request(
        request_url,
        headers={
            "Accept": "text/html,application/xhtml+xml",
            "User-Agent": "Baldr public-data candidate research/1.0",
        },
        method="GET",
    )

    try:
        with urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            status_code = int(response.status)
            headers = _selected_headers(response.headers)
            receipt["http_status"] = status_code
            receipt["response_headers"] = headers
            declared_length = response.headers.get("Content-Length")
            if declared_length:
                try:
                    receipt["content_length_bytes"] = int(declared_length)
                except ValueError:
                    receipt["content_length_bytes"] = None
                    receipt["status"] = "invalid_content_length"
                    return receipt
                if int(declared_length) > _MAX_RESPONSE_BYTES:
                    receipt["status"] = "rejected_declared_response_over_cap"
                    return receipt
            if status_code != 200:
                receipt["status"] = "rejected_non_200"
                return receipt
            content_type = str(response.headers.get("Content-Type", ""))
            if "html" not in content_type.casefold():
                receipt["status"] = "rejected_unexpected_content_type"
                return receipt
            body = response.read(_MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        receipt["http_status"] = int(exc.code)
        receipt["response_headers"] = _selected_headers(exc.headers)
        receipt["status"] = "rejected_http_error"
        return receipt
    except (TimeoutError, URLError, OSError) as exc:
        receipt["status"] = "request_error"
        receipt["error_type"] = type(exc).__name__
        return receipt

    receipt["response_bytes"] = len(body)
    if len(body) > _MAX_RESPONSE_BYTES:
        receipt["status"] = "rejected_streamed_response_over_cap"
        return receipt

    text = _decode_for_guard(body)
    if all(marker in text for marker in _DENIAL_MARKERS):
        receipt["status"] = "blocked_security_response"
        receipt["response_sha256"] = _sha256(body)
        return receipt

    file_name = f"{market.lower()}_{code}_{_PERIOD}.html"
    raw_path = run_dir / "raw" / file_name
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(body)
    receipt.update(
        {
            "status": "captured_unparsed_candidate",
            "response_file": f"raw/{file_name}",
            "response_sha256": _sha256(body),
            "content_identity_verified": False,
            "source_available_at": None,
        }
    )
    return receipt


def capture() -> tuple[Path, dict[str, Any]]:
    repo_root = Path(__file__).resolve().parents[1]
    output_root = repo_root / "output/fundamental_research_candidates/mops_f22_202609_key_review"
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = output_root / f"f22-202609-keys-{run_id}"
    run_dir.mkdir(parents=True, exist_ok=False)
    manifest: dict[str, Any] = {
        "schema_version": "mops-f22-key-candidate-capture.v1",
        "run_id": run_dir.name,
        "created_at_utc": _now_utc(),
        "period": _PERIOD,
        "endpoint": _ENDPOINT,
        "scope": [{"code": code, "market": market} for code, market in _KEYS],
        "limits": {
            "request_count_max": len(_KEYS),
            "max_response_bytes": _MAX_RESPONSE_BYTES,
            "max_total_bytes": _MAX_TOTAL_BYTES,
            "timeout_seconds": _TIMEOUT_SECONDS,
            "retries": 0,
        },
        "receipts": [],
        "formal_database_write": False,
        "pit_eligible": False,
        "ml_eligible": False,
        "actual_tradability_verified": False,
        "status": "planned",
    }
    _write_json(run_dir / "manifest.json", manifest)

    total_bytes = 0
    for code, market in _KEYS:
        if total_bytes >= _MAX_TOTAL_BYTES:
            manifest["status"] = "stopped_aggregate_cap"
            break
        receipt = _capture_one(code, market, run_dir)
        receipt["request_completed_at_utc"] = _now_utc()
        manifest["receipts"].append(receipt)
        total_bytes += int(receipt.get("response_bytes", 0))
        if total_bytes > _MAX_TOTAL_BYTES:
            receipt["status"] = "rejected_aggregate_response_over_cap"
            manifest["status"] = "stopped_aggregate_cap"
            break
        if receipt["status"] != "captured_unparsed_candidate":
            manifest["status"] = f"stopped_{receipt['status']}"
            break
        manifest["status"] = "capturing"
        _write_json(run_dir / "manifest.json", manifest)

    manifest["total_response_bytes"] = total_bytes
    manifest["completed_at_utc"] = _now_utc()
    if manifest["status"] == "capturing" and len(manifest["receipts"]) == len(_KEYS):
        manifest["status"] = "captured_unparsed_candidates"
    _write_json(run_dir / "manifest.json", manifest)
    return run_dir, manifest


def main() -> int:
    try:
        run_dir, manifest = capture()
    except FileExistsError as exc:
        print(f"run directory already exists: {exc}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "run_dir": str(run_dir),
                "status": manifest["status"],
                "receipt_count": len(manifest["receipts"]),
                "total_response_bytes": manifest.get("total_response_bytes", 0),
                "formal_database_write": False,
                "pit_eligible": False,
                "ml_eligible": False,
            },
            ensure_ascii=True,
            indent=2,
        )
    )
    return 0 if manifest["status"] == "captured_unparsed_candidates" else 1


if __name__ == "__main__":
    raise SystemExit(main())
