from __future__ import annotations

"""擷取 TWSE T86 歷史日報，供隔離的 ML 競技場研究包使用。"""

import argparse
import atexit
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import requests


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SESSIONS = REPO_ROOT / "output/ml_arena_historical_research_20261107_v7/taiex_price_index_daily.csv"
DEFAULT_RAW_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v8/t86_source"
ENDPOINT = "https://www.twse.com.tw/rwd/zh/fund/T86"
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
    parser = argparse.ArgumentParser(description="擷取官方 TWSE T86 歷史法人日報候選原件")
    parser.add_argument("--sessions-csv", type=Path, default=DEFAULT_SESSIONS)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--start-date", help="含起日，格式 YYYY-MM-DD")
    parser.add_argument("--end-date", help="含迄日，格式 YYYY-MM-DD")
    parser.add_argument("--max-days", type=int, help="限制本次最多擷取交易日數，供小批次執行")
    parser.add_argument("--workers", type=int, default=3)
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
        sessions = [
            _date_key(row["date"])
            for row in csv.DictReader(stream)
            if row.get("date")
        ]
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


def _load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "successful_dates": [], "last_run_at_utc": None}
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("schema_version") != 1:
        raise ValueError("unsupported_capture_state_schema")
    return state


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
        now = time.monotonic()
        wait_seconds = max(0.0, interval_seconds - (now - LAST_REQUEST_START))
        if wait_seconds:
            time.sleep(wait_seconds)
        LAST_REQUEST_START = time.monotonic()


def _fetch_day(
    day: str,
    interval_seconds: float,
    connect_timeout: float,
    read_timeout: float,
    retry_count: int,
) -> dict[str, Any]:
    last_error: str | None = None
    last_context: dict[str, Any] = {}
    last_attempt_count = 0
    for attempt in range(1, retry_count + 1):
        last_attempt_count = attempt
        last_context = {}
        _throttle(interval_seconds)
        try:
            response = _session().get(
                ENDPOINT,
                params={"date": day, "response": "json", "selectType": "ALLBUT0999"},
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
            if response.status_code != 200:
                last_error = f"http_{response.status_code}"
            elif payload.get("date") != day:
                last_error = f"returned_date_mismatch:{payload.get('date')}"
            elif str(payload.get("stat", "")).upper() != "OK":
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
        "attempt_count": last_attempt_count,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "error": last_error or "unknown_capture_error",
        "error_context": last_context,
    }


def _release_raw_directory_lock() -> None:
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


def _acquire_raw_directory_lock(raw_dir: Path) -> None:
    global RAW_LOCK_HANDLE
    # T86 and BFI82U use the same parent-level lock so their independent
    # workers cannot accidentally double the request rate to TWSE.
    lock_path = raw_dir.parent / "twse-public-endpoint-capture.lock"
    handle = lock_path.open("a+b")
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
    atexit.register(_release_raw_directory_lock)


def _recover_successful_dates(raw_dir: Path) -> set[str]:
    successful_dates: set[str] = set()
    response_hashes_by_date: dict[str, set[str]] = {}
    for raw_path in sorted(raw_dir.glob("*.jsonl.gz")):
        try:
            with gzip.open(raw_path, "rt", encoding="utf-8", newline="") as stream:
                for line_number, line in enumerate(stream, start=1):
                    if not line.strip():
                        continue
                    record = json.loads(line)
                    if record.get("capture_status") == "success":
                        day = str(record.get("requested_date") or "")
                        payload = record.get("payload")
                        fields = payload.get("fields") if isinstance(payload, dict) else None
                        rows = payload.get("data") if isinstance(payload, dict) else None
                        response_hash = str(record.get("response_sha256") or "")
                        schema_hash = hashlib.sha256(
                            json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                        ).hexdigest() if isinstance(fields, list) else ""
                        valid = (
                            len(day) == 8
                            and day.isdigit()
                            and isinstance(payload, dict)
                            and str(payload.get("date") or "") == day
                            and str(payload.get("stat") or "").upper() == "OK"
                            and isinstance(fields, list)
                            and bool(fields)
                            and isinstance(rows, list)
                            and bool(rows)
                            and all(isinstance(row, list) and len(row) == len(fields) for row in rows)
                            and int(record.get("row_count") or -1) == len(rows)
                            and int(record.get("field_count") or -1) == len(fields)
                            and str(record.get("schema_sha256") or "") == schema_hash
                            and bool(re.fullmatch(r"[0-9a-f]{64}", response_hash))
                        )
                        if not valid:
                            raise RuntimeError(f"capture_raw_success_record_invalid:{raw_path.name}:{line_number}")
                        payload_sha256 = hashlib.sha256(
                            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                        ).hexdigest()
                        stored_payload_sha256 = str(record.get("payload_sha256") or "")
                        if stored_payload_sha256 and stored_payload_sha256 != payload_sha256:
                            raise RuntimeError(f"capture_raw_payload_hash_mismatch:{raw_path.name}:{line_number}")
                        successful_dates.add(day)
                        response_hashes_by_date.setdefault(day, set()).add(payload_sha256)
        except (OSError, EOFError, gzip.BadGzipFile, json.JSONDecodeError) as exc:
            raise RuntimeError(f"capture_raw_file_corrupt:{raw_path.name}:{type(exc).__name__}") from exc
    conflicts = sorted(day for day, hashes in response_hashes_by_date.items() if len(hashes) > 1)
    if conflicts:
        raise RuntimeError(f"capture_raw_conflicting_success_records:{','.join(conflicts[:10])}")
    return successful_dates


def _write_raw_batch(
    raw_dir: Path,
    run_id: str,
    batch_number: int,
    records: list[dict[str, Any]],
) -> list[Path]:
    records_by_year: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        year = str(record["requested_date"])[:4]
        records_by_year.setdefault(year, []).append(record)
    paths: list[Path] = []
    for group_index, (year, year_records) in enumerate(sorted(records_by_year.items()), start=1):
        year_records.sort(key=lambda value: str(value["requested_date"]))
        first_day = str(year_records[0]["requested_date"])
        last_day = str(year_records[-1]["requested_date"])
        name = f"{year}_{run_id}_batch{batch_number:05d}_{group_index}_{first_day}_{last_day}.jsonl.gz"
        destination = raw_dir / name
        temp_path = raw_dir / f"{name}.tmp"
        if destination.exists() or temp_path.exists():
            raise FileExistsError(f"capture_batch_artifact_exists:{name}")
        with gzip.open(temp_path, "wt", encoding="utf-8", newline="") as stream:
            for record in year_records:
                stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        os.replace(temp_path, destination)
        paths.append(destination)
    return paths


def _save_state(state_path: Path, successful_dates: set[str], failed_dates: dict[str, str]) -> None:
    _write_json_atomic(
        state_path,
        {
            "schema_version": 1,
            "successful_dates": sorted(successful_dates),
            "failed_dates": dict(sorted(failed_dates.items())),
            "last_run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "endpoint": ENDPOINT,
            "selection": "ALLBUT0999",
        },
    )


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    args = _parse_args()
    if args.workers < 1 or args.workers > 6:
        raise ValueError("--workers 必須在 1 到 6 之間")
    if args.min_interval_seconds < 1.3:
        raise ValueError("為避免對公開端點施加過高負載，請保留至少 1.3 秒請求間隔")
    if args.retry_count < 1:
        raise ValueError("--retry-count 必須大於 0")
    if args.connect_timeout <= 0 or args.read_timeout <= 0:
        raise ValueError("連線與讀取逾時都必須大於 0")
    all_sessions = _read_sessions(args.sessions_csv, None, None, None)
    sessions = _read_sessions(args.sessions_csv, args.start_date, args.end_date, args.max_days)
    raw_dir = args.raw_dir.resolve()
    raw_dir.mkdir(parents=True, exist_ok=True)
    _acquire_raw_directory_lock(raw_dir)
    state_path = raw_dir / "capture_state.json"
    report_path = raw_dir / "collection_report.json"
    state = _load_state(state_path)
    state_successful_dates = set(state.get("successful_dates", []))
    successful_dates = _recover_successful_dates(raw_dir)
    failed_dates = dict(state.get("failed_dates", {}))
    for day in state_successful_dates - successful_dates:
        failed_dates[day] = "capture_state_success_missing_raw_record"
    for day in successful_dates:
        failed_dates.pop(day, None)
    pending = [day for day in sessions if day not in successful_dates]
    print(
        json.dumps(
            {
                "event": "capture_started",
                "session_count": len(sessions),
                "already_captured_count": sum(day in successful_dates for day in sessions),
                "pending_count": len(pending),
                "first_date": sessions[0],
                "last_date": sessions[-1],
                "workers": args.workers,
                "min_interval_seconds": args.min_interval_seconds,
                "raw_dir": str(raw_dir),
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
        flush=True,
    )
    completed = 0
    next_progress_mark = 50
    batch_size = args.workers * 4
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for batch_number, start_index in enumerate(range(0, len(pending), batch_size), start=1):
            batch_dates = pending[start_index : start_index + batch_size]
            future_to_day = {
                pool.submit(
                    _fetch_day,
                    day,
                    args.min_interval_seconds,
                    args.connect_timeout,
                    args.read_timeout,
                    args.retry_count,
                ): day
                for day in batch_dates
            }
            batch_records: list[dict[str, Any]] = []
            for future in as_completed(future_to_day):
                batch_records.append(future.result())
            _write_raw_batch(raw_dir, run_id, batch_number, batch_records)
            for record in batch_records:
                completed += 1
                day = str(record["requested_date"])
                if record["capture_status"] == "success":
                    successful_dates.add(day)
                    failed_dates.pop(day, None)
                else:
                    failed_dates[day] = str(record.get("error") or "capture_failed")
            _save_state(state_path, successful_dates, failed_dates)
            if completed >= next_progress_mark or completed == len(pending):
                progress = {
                    "event": "capture_progress",
                    "status": "incomplete",
                    "completed_this_run": completed,
                    "pending_this_run": len(pending),
                    "session_success_count": sum(day in successful_dates for day in sessions),
                    "session_count": len(sessions),
                    "remaining_count": sum(day not in successful_dates for day in sessions),
                    "last_completed_date": max(str(record["requested_date"]) for record in batch_records),
                    "last_status_counts": {
                        status: sum(record["capture_status"] == status for record in batch_records)
                        for status in {str(record["capture_status"]) for record in batch_records}
                    },
                    "failed_count": len(failed_dates),
                }
                print(json.dumps(progress, ensure_ascii=False, sort_keys=True), flush=True)
                _write_json_atomic(report_path, progress)
                while next_progress_mark <= completed:
                    next_progress_mark += 50
            del future_to_day, batch_records
    _save_state(state_path, successful_dates, failed_dates)
    expected = set(all_sessions)
    covered = expected & successful_dates
    raw_files = sorted(raw_dir.glob("*.jsonl.gz"))
    report = {
        "schema_version": 1,
        "status": "complete" if covered == expected else "incomplete",
        "endpoint": ENDPOINT,
        "selection": "ALLBUT0999",
        "source_publication_time_per_response": None,
        "availability_policy": "use_each_report_only_from_the_next_session; exact historical publication timestamp not captured",
        "session_first_date": all_sessions[0],
        "session_last_date": all_sessions[-1],
        "expected_session_count": len(all_sessions),
        "last_run_session_first_date": sessions[0],
        "last_run_session_last_date": sessions[-1],
        "last_run_session_count": len(sessions),
        "successful_session_count": len(covered),
        "missing_session_count": len(expected - covered),
        "missing_dates": sorted(expected - covered),
        "failed_dates": dict(sorted((day, failed_dates[day]) for day in expected if day in failed_dates)),
        "raw_files": [
            {"path": path.name, "bytes": path.stat().st_size, "sha256": _file_hash(path)}
            for path in raw_files
        ],
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _write_json_atomic(report_path, report)
    print(json.dumps({"event": "capture_finished", **report}, ensure_ascii=False, sort_keys=True), flush=True)
    return 0 if report["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
