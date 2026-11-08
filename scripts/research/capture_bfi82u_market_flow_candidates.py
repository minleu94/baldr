from __future__ import annotations

"""擷取 TWSE BFI82U 每日市場級法人金額，供隔離 Arena 研究包使用。"""

import argparse
import atexit
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any

import requests


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SESSIONS = REPO_ROOT / "output/ml_arena_historical_research_20261107_v7/taiex_price_index_daily.csv"
DEFAULT_RAW_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v8/bfi82u_source"
ENDPOINT = "https://www.twse.com.tw/rwd/zh/fund/BFI82U"
USER_AGENT = "BaldrResearchDataset/1.0 (read-only historical research data capture)"
THREAD_LOCAL = threading.local()
RATE_LOCK = threading.Lock()
LAST_REQUEST_START = 0.0
RAW_LOCK_HANDLE: Any = None
try:
    import msvcrt
except ImportError:  # pragma: no cover - 非 Windows 開發環境的備援
    msvcrt = None
    import fcntl


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="擷取官方 TWSE BFI82U 市場級法人金額報表")
    parser.add_argument("--sessions-csv", type=Path, default=DEFAULT_SESSIONS)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--start-date", help="含起日，格式 YYYY-MM-DD")
    parser.add_argument("--end-date", help="含迄日，格式 YYYY-MM-DD")
    parser.add_argument("--max-days", type=int, help="限制本次最多擷取交易日數，供小批次執行")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--min-interval-seconds", type=float, default=1.3)
    parser.add_argument("--connect-timeout", type=float, default=15.0)
    parser.add_argument("--read-timeout", type=float, default=45.0)
    parser.add_argument("--retry-count", type=int, default=3)
    return parser.parse_args()


def _date_key(value: str) -> str:
    value = value.strip()
    if len(value) == 8 and value.isdigit():
        return value
    return datetime.strptime(value, "%Y-%m-%d").strftime("%Y%m%d")


def _read_sessions(path: Path, start_date: str | None, end_date: str | None, max_days: int | None) -> list[str]:
    start_key = _date_key(start_date) if start_date else None
    end_key = _date_key(end_date) if end_date else None
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        sessions = [_date_key(row["date"]) for row in csv.DictReader(stream) if row.get("date")]
    if len(sessions) != len(set(sessions)):
        raise ValueError("duplicate_session_date_in_sessions_csv")
    sessions = sorted(sessions)
    if start_key:
        sessions = [day for day in sessions if day >= start_key]
    if end_key:
        sessions = [day for day in sessions if day <= end_key]
    if max_days is not None:
        if max_days < 1:
            raise ValueError("--max-days 必須大於 0")
        sessions = sessions[:max_days]
    if not sessions:
        raise ValueError("session_date_range_empty")
    return sessions


def _write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp_path, path)


def _session() -> requests.Session:
    value = getattr(THREAD_LOCAL, "session", None)
    if value is None:
        value = requests.Session()
        value.headers.update({"User-Agent": USER_AGENT})
        THREAD_LOCAL.session = value
    return value


def _throttle(interval_seconds: float) -> None:
    global LAST_REQUEST_START
    with RATE_LOCK:
        wait_seconds = max(0.0, interval_seconds - (time.monotonic() - LAST_REQUEST_START))
        if wait_seconds:
            time.sleep(wait_seconds)
        LAST_REQUEST_START = time.monotonic()


def _fetch_day(day: str, interval_seconds: float, connect_timeout: float, read_timeout: float, retry_count: int) -> dict[str, Any]:
    last_error: str | None = None
    last_context: dict[str, Any] = {}
    for attempt in range(1, retry_count + 1):
        _throttle(interval_seconds)
        try:
            response = _session().get(
                ENDPOINT,
                params={"dayDate": day, "response": "json", "type": "day"},
                timeout=(connect_timeout, read_timeout),
            )
            body_hash = hashlib.sha256(response.content).hexdigest()
            last_context = {
                "http_status": response.status_code,
                "redirect_location": response.headers.get("Location", ""),
                "content_type": response.headers.get("Content-Type", ""),
                "response_body_bytes": len(response.content),
                "response_body_prefix": response.content[:160].decode("utf-8", errors="replace"),
            }
            if response.status_code != 200:
                last_error = f"http_{response.status_code}"
                non_retryable_client_error = (
                    400 <= response.status_code < 500
                    and response.status_code not in {408, 425, 429}
                )
                if attempt < retry_count and non_retryable_client_error:
                    break
                if attempt < retry_count:
                    time.sleep(min(2.0 * attempt, 8.0))
                    continue
                break
            try:
                payload = response.json()
            except ValueError as exc:
                last_error = f"invalid_json:{type(exc).__name__}:{exc}"
                if attempt < retry_count:
                    time.sleep(min(2.0 * attempt, 8.0))
                    continue
                break
            if not isinstance(payload, dict):
                raise ValueError("response_json_not_object")
            fields = payload.get("fields")
            rows = payload.get("data")
            if str(payload.get("date") or "") != day:
                last_error = f"returned_date_mismatch:{payload.get('date')}"
            elif str(payload.get("stat") or "").upper() != "OK":
                last_error = f"source_status:{payload.get('stat')}"
            elif not isinstance(fields, list) or not fields or not isinstance(rows, list) or not rows:
                last_error = "missing_fields_or_rows"
            elif any(not isinstance(row, list) or len(row) != len(fields) for row in rows):
                last_error = "row_field_count_mismatch"
            else:
                return {
                    "requested_date": day,
                    "capture_status": "success",
                    "attempt_count": attempt,
                    "http_status": response.status_code,
                    "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "response_sha256": body_hash,
                    "payload_sha256": hashlib.sha256(
                        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    ).hexdigest(),
                    "response_content_type": response.headers.get("Content-Type", ""),
                    "row_count": len(rows),
                    "field_count": len(fields),
                    "schema_sha256": hashlib.sha256(
                        json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                    ).hexdigest(),
                    "payload": payload,
                }
        except (requests.RequestException, ValueError, json.JSONDecodeError) as exc:
            last_error = f"{type(exc).__name__}:{exc}"
        if attempt < retry_count:
            time.sleep(min(2.0 * attempt, 8.0))
    return {
        "requested_date": day,
        "capture_status": "failed",
        "attempt_count": retry_count,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "error": last_error or "unknown_capture_error",
        "error_context": last_context,
    }


def _release_lock() -> None:
    global RAW_LOCK_HANDLE
    if RAW_LOCK_HANDLE is None:
        return
    try:
        RAW_LOCK_HANDLE.seek(0)
        if msvcrt is not None:
            msvcrt.locking(RAW_LOCK_HANDLE.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(RAW_LOCK_HANDLE.fileno(), fcntl.LOCK_UN)
    finally:
        RAW_LOCK_HANDLE.close()
        RAW_LOCK_HANDLE = None


def _acquire_lock(raw_dir: Path) -> None:
    global RAW_LOCK_HANDLE
    # Share a parent-level lock with the T86 collector to serialize all TWSE
    # history pulls that use this candidate package root.
    handle = (raw_dir.parent / "twse-public-endpoint-capture.lock").open("a+b")
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b"\0")
        handle.flush()
        os.fsync(handle.fileno())
    handle.seek(0)
    try:
        if msvcrt is not None:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise RuntimeError("twse_candidate_capture_already_running_under_shared_root") from exc
    RAW_LOCK_HANDLE = handle
    atexit.register(_release_lock)


def _recover_successful_dates(raw_dir: Path) -> set[str]:
    successful: set[str] = set()
    hashes_by_date: dict[str, set[str]] = {}
    for path in sorted(raw_dir.glob("*.jsonl.gz")):
        try:
            with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
                for line_number, line in enumerate(stream, start=1):
                    if not line.strip():
                        continue
                    record = json.loads(line)
                    if record.get("capture_status") != "success":
                        continue
                    day = str(record.get("requested_date") or "")
                    payload = record.get("payload")
                    fields = payload.get("fields") if isinstance(payload, dict) else None
                    rows = payload.get("data") if isinstance(payload, dict) else None
                    response_hash = str(record.get("response_sha256") or "")
                    schema_hash = hashlib.sha256(
                        json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                    ).hexdigest() if isinstance(fields, list) else ""
                    valid = (
                        len(day) == 8 and day.isdigit()
                        and isinstance(payload, dict) and str(payload.get("date") or "") == day
                        and str(payload.get("stat") or "").upper() == "OK"
                        and isinstance(fields, list) and bool(fields)
                        and isinstance(rows, list) and bool(rows)
                        and all(isinstance(row, list) and len(row) == len(fields) for row in rows)
                        and int(record.get("row_count") or -1) == len(rows)
                        and int(record.get("field_count") or -1) == len(fields)
                        and str(record.get("schema_sha256") or "") == schema_hash
                        and bool(re.fullmatch(r"[0-9a-f]{64}", response_hash))
                    )
                    if not valid:
                        raise RuntimeError(f"capture_raw_success_record_invalid:{path.name}:{line_number}")
                    payload_sha256 = hashlib.sha256(
                        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    ).hexdigest()
                    stored_payload_sha256 = str(record.get("payload_sha256") or "")
                    if stored_payload_sha256 and stored_payload_sha256 != payload_sha256:
                        raise RuntimeError(f"capture_raw_payload_hash_mismatch:{path.name}:{line_number}")
                    successful.add(day)
                    hashes_by_date.setdefault(day, set()).add(payload_sha256)
        except (OSError, EOFError, gzip.BadGzipFile, json.JSONDecodeError) as exc:
            raise RuntimeError(f"capture_raw_file_corrupt:{path.name}:{type(exc).__name__}") from exc
    conflicts = sorted(day for day, hashes in hashes_by_date.items() if len(hashes) > 1)
    if conflicts:
        raise RuntimeError(f"capture_raw_conflicting_success_records:{','.join(conflicts[:10])}")
    return successful


def _write_batch(raw_dir: Path, run_id: str, batch_number: int, records: list[dict[str, Any]]) -> list[Path]:
    by_year: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        by_year.setdefault(str(record["requested_date"])[:4], []).append(record)
    output: list[Path] = []
    for index, (year, group) in enumerate(sorted(by_year.items()), start=1):
        group.sort(key=lambda record: str(record["requested_date"]))
        name = (
            f"{year}_{run_id}_batch{batch_number:05d}_{index}_"
            f"{group[0]['requested_date']}_{group[-1]['requested_date']}.jsonl.gz"
        )
        destination = raw_dir / name
        temp = raw_dir / f"{name}.tmp"
        if destination.exists() or temp.exists():
            raise FileExistsError(f"capture_batch_artifact_exists:{name}")
        with gzip.open(temp, "wt", encoding="utf-8", newline="") as stream:
            for record in group:
                stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        os.replace(temp, destination)
        output.append(destination)
    return output


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    args = _parse_args()
    if args.workers < 1 or args.workers > 4:
        raise ValueError("--workers 必須在 1 到 4 之間")
    if args.min_interval_seconds < 1.3:
        raise ValueError("公開端點請求間隔不得低於 1.3 秒")
    if args.retry_count < 1 or args.connect_timeout <= 0 or args.read_timeout <= 0:
        raise ValueError("retry-count 與連線／讀取逾時皆須大於 0")
    all_sessions = _read_sessions(args.sessions_csv, None, None, None)
    sessions = _read_sessions(args.sessions_csv, args.start_date, args.end_date, args.max_days)
    raw_dir = args.raw_dir.resolve()
    raw_dir.mkdir(parents=True, exist_ok=True)
    _acquire_lock(raw_dir)
    state_path = raw_dir / "capture_state.json"
    report_path = raw_dir / "collection_report.json"
    previous_state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    if previous_state and previous_state.get("schema_version") != 1:
        raise ValueError("unsupported_capture_state_schema")
    successful = _recover_successful_dates(raw_dir)
    failed = dict(previous_state.get("failed_dates") or {})
    for day in successful:
        failed.pop(day, None)
    pending = [day for day in sessions if day not in successful]
    current_raw_files = sorted(raw_dir.glob("*.jsonl.gz"))
    expected_dates = set(all_sessions)
    _write_json_atomic(report_path, {
        "schema_version": 1,
        "status": "incomplete",
        "endpoint": ENDPOINT,
        "query": "dayDate=YYYYMMDD&type=day&response=json",
        "source_product": "BFI82U",
        "session_first_date": all_sessions[0],
        "session_last_date": all_sessions[-1],
        "expected_session_count": len(all_sessions),
        "successful_session_count": len(expected_dates & successful),
        "missing_session_count": len(expected_dates - successful),
        "missing_dates": sorted(expected_dates - successful),
        "failed_dates": dict(sorted((day, failed[day]) for day in expected_dates if day in failed)),
        "raw_files": [
            {"path": path.name, "bytes": path.stat().st_size, "sha256": _sha256(path)}
            for path in current_raw_files
        ],
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "capture_status_note": "Capture is in progress or was interrupted; full-history completion has not been established.",
    })
    print(json.dumps({
        "event": "capture_started", "session_count": len(sessions),
        "already_captured_count": sum(day in successful for day in sessions),
        "pending_count": len(pending), "first_date": sessions[0], "last_date": sessions[-1],
        "workers": args.workers, "min_interval_seconds": args.min_interval_seconds,
        "endpoint": ENDPOINT, "raw_dir": str(raw_dir),
    }, ensure_ascii=False, sort_keys=True), flush=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    completed = 0
    batch_size = args.workers * 4
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for batch_number, start in enumerate(range(0, len(pending), batch_size), start=1):
            batch_dates = pending[start:start + batch_size]
            futures = {
                pool.submit(_fetch_day, day, args.min_interval_seconds, args.connect_timeout, args.read_timeout, args.retry_count): day
                for day in batch_dates
            }
            records = [future.result() for future in as_completed(futures)]
            _write_batch(raw_dir, run_id, batch_number, records)
            for record in records:
                completed += 1
                day = str(record["requested_date"])
                if record["capture_status"] == "success":
                    successful.add(day)
                    failed.pop(day, None)
                else:
                    failed[day] = str(record.get("error") or "capture_failed")
            state = {
                "schema_version": 1, "successful_dates": sorted(successful),
                "failed_dates": dict(sorted(failed.items())),
                "last_run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "endpoint": ENDPOINT, "query": "dayDate=YYYYMMDD&type=day&response=json",
            }
            _write_json_atomic(state_path, state)
            if completed % 50 < batch_size or completed == len(pending):
                print(json.dumps({
                    "event": "capture_progress", "completed_this_run": completed,
                    "pending_this_run": len(pending),
                    "session_success_count": sum(day in successful for day in sessions),
                    "session_count": len(sessions),
                    "remaining_count": sum(day not in successful for day in sessions),
                    "failed_count": len(failed),
                }, sort_keys=True), flush=True)
            del futures, records
    expected = set(all_sessions)
    covered = expected & successful
    raw_files = sorted(raw_dir.glob("*.jsonl.gz"))
    report = {
        "schema_version": 1,
        "status": "complete" if covered == expected else "incomplete",
        "endpoint": ENDPOINT,
        "query": "dayDate=YYYYMMDD&type=day&response=json",
        "source_product": "BFI82U",
        "source_publication_time_per_response": None,
        "availability_policy": "use_each_report_only_from_the_next_TWSE_session; final 19:40 report is after the 17:00 decision cutoff",
        "session_first_date": all_sessions[0], "session_last_date": all_sessions[-1],
        "expected_session_count": len(all_sessions),
        "last_run_session_first_date": sessions[0], "last_run_session_last_date": sessions[-1],
        "last_run_session_count": len(sessions),
        "successful_session_count": len(covered), "missing_session_count": len(expected - covered),
        "missing_dates": sorted(expected - covered),
        "failed_dates": dict(sorted((day, failed[day]) for day in expected if day in failed)),
        "raw_files": [
            {"path": path.name, "bytes": path.stat().st_size, "sha256": _sha256(path)}
            for path in raw_files
        ],
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _write_json_atomic(report_path, report)
    print(json.dumps({"event": "capture_finished", **report}, ensure_ascii=False, sort_keys=True), flush=True)
    return 0 if report["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
