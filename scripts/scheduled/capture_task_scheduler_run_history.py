"""Read-only export of Task Scheduler Operational events for one receipt.

This CLI never starts, stops, enables, disables, registers, or edits a task. It
reads only ``Microsoft-Windows-TaskScheduler/Operational`` and writes a
create-only JSON projection at the caller-selected path.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from typing import Any, Sequence


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCHEMA_VERSION = "windows-task-scheduler-event-history.v1"
SOURCE_CHANNEL = "Microsoft-Windows-TaskScheduler/Operational"
SOURCE_PROVIDER = "Microsoft-Windows-TaskScheduler"
RECEIPT_WINDOW_PADDING_SECONDS = 120
MAX_RECEIPT_DURATION_SECONDS = 6 * 60 * 60
MAX_QUERY_EVENTS = 5000
EVENT_IDS = (107, 100, 129, 200, 201, 102)
_TASK_PATH_SEGMENT = re.compile(r"^[A-Za-z0-9_. -]+$")


class EventHistoryExportError(ValueError):
    """The receipt or event-log projection cannot be safely exported."""


def _aware_utc(value: object, *, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise EventHistoryExportError(f"{field}_missing")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise EventHistoryExportError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise EventHistoryExportError(f"{field}_timezone_missing")
    return parsed.astimezone(timezone.utc)


def validate_task_path(value: object) -> str:
    """Accept a canonical absolute Task Scheduler path, excluding PS syntax."""

    if not isinstance(value, str):
        raise EventHistoryExportError("task_path_invalid")
    path = value.strip()
    if not path.startswith("\\") or path == "\\" or path.endswith("\\"):
        raise EventHistoryExportError("task_path_invalid")
    segments = path[1:].split("\\")
    if any(
        not segment
        or segment in {".", ".."}
        or not _TASK_PATH_SEGMENT.fullmatch(segment)
        for segment in segments
    ):
        raise EventHistoryExportError("task_path_invalid")
    return path


def load_receipt(receipt_path: str | Path) -> tuple[dict[str, Any], bytes, datetime, datetime]:
    path = Path(receipt_path).expanduser()
    try:
        if path.is_symlink() or not path.is_file():
            raise EventHistoryExportError("receipt_must_be_regular_file")
        raw = path.read_bytes()
    except OSError as exc:
        raise EventHistoryExportError(f"receipt_unreadable:{type(exc).__name__}") from exc
    if len(raw) > 2 * 1024 * 1024:
        raise EventHistoryExportError("receipt_too_large")
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EventHistoryExportError("receipt_invalid_json") from exc
    if not isinstance(payload, dict):
        raise EventHistoryExportError("receipt_must_be_json_object")
    started = _aware_utc(payload.get("run_started_at"), field="run_started_at")
    completed = _aware_utc(payload.get("run_completed_at"), field="run_completed_at")
    if completed < started:
        raise EventHistoryExportError("receipt_time_order_invalid")
    if (completed - started).total_seconds() > MAX_RECEIPT_DURATION_SECONDS:
        raise EventHistoryExportError("receipt_duration_exceeds_query_limit")
    return payload, raw, started, completed


def query_window(started: datetime, completed: datetime) -> tuple[datetime, datetime]:
    return (
        started - timedelta(seconds=RECEIPT_WINDOW_PADDING_SECONDS),
        completed + timedelta(seconds=RECEIPT_WINDOW_PADDING_SECONDS),
    )


def _powershell_query(start: datetime, end: datetime, task_path: str) -> list[str]:
    """Read bounded XML records. User values enter through environment only."""

    if os.name != "nt":
        raise EventHistoryExportError("windows_event_log_query_requires_windows")
    safe_path = validate_task_path(task_path)
    script = r'''
$ErrorActionPreference = 'Stop'
$taskPath = [Environment]::GetEnvironmentVariable('BALDR_TASK_HISTORY_PATH')
if ($taskPath -notmatch '^\\[A-Za-z0-9_. -]+(?:\\[A-Za-z0-9_. -]+)*$' -or $taskPath -match '\.\.') {
  throw 'task_path_invalid'
}
$start = [DateTimeOffset]::Parse([Environment]::GetEnvironmentVariable('BALDR_TASK_HISTORY_START_UTC')).LocalDateTime
$end = [DateTimeOffset]::Parse([Environment]::GetEnvironmentVariable('BALDR_TASK_HISTORY_END_UTC')).LocalDateTime
$ids = @(107,100,129,200,201,102)
$records = @()
try {
  $records = @(Get-WinEvent -FilterHashtable @{ LogName='Microsoft-Windows-TaskScheduler/Operational'; StartTime=$start; EndTime=$end; Id=$ids } -ErrorAction Stop)
} catch {
  if ($_.FullyQualifiedErrorId -notmatch '^NoMatchingEventsFound') { throw }
}
if ($records.Count -gt 5000) { throw 'task_scheduler_event_window_too_large' }
$xmlRecords = @()
foreach ($record in $records) {
  $xml = [xml]$record.ToXml()
  if ($xml.Event.System.Provider.Name -ne 'Microsoft-Windows-TaskScheduler') { continue }
  if ($xml.Event.System.Channel -ne 'Microsoft-Windows-TaskScheduler/Operational') { continue }
  $taskNode = $xml.SelectSingleNode("//*[local-name()='EventData']/*[local-name()='Data' and @Name='TaskName']")
  if ($null -eq $taskNode -or $taskNode.InnerText -ine $taskPath) { continue }
  $xmlRecords += $record.ToXml()
}
ConvertTo-Json -InputObject @($xmlRecords) -Depth 3 -Compress
'''
    encoded = __import__("base64").b64encode(script.encode("utf-16le")).decode("ascii")
    env = os.environ.copy()
    env.update(
        {
            "BALDR_TASK_HISTORY_PATH": safe_path,
            "BALDR_TASK_HISTORY_START_UTC": start.isoformat().replace("+00:00", "Z"),
            "BALDR_TASK_HISTORY_END_UTC": end.isoformat().replace("+00:00", "Z"),
        }
    )
    completed = subprocess.run(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        env=env,
    )
    if completed.returncode != 0:
        raise EventHistoryExportError(
            "task_scheduler_event_query_failed:" + _safe_error(completed.stderr or completed.stdout)
        )
    try:
        value = json.loads(completed.stdout.strip() or "[]")
    except json.JSONDecodeError as exc:
        raise EventHistoryExportError("task_scheduler_event_query_returned_invalid_json") from exc
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise EventHistoryExportError("task_scheduler_event_query_shape_invalid")
    return value


def _safe_error(value: str) -> str:
    normalized = " ".join(value.split())
    return normalized[:300] if normalized else "unknown"


def _xml_data_map(root: ET.Element) -> dict[str, str]:
    result: dict[str, str] = {}
    for node in root.findall(".//{*}EventData/{*}Data"):
        name = node.attrib.get("Name")
        if name and node.text is not None:
            result[name] = node.text
    return result


def _iso_utc(value: str) -> str | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _int_or_none(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value, 0)
    except ValueError:
        try:
            return int(value, 10)
        except ValueError:
            return None


def normalize_event_xmls(
    xml_records: Sequence[str],
    *,
    expected_task_path: str,
) -> list[dict[str, Any]]:
    """Normalize selected Windows event XML and link 129 PID to instance ID."""

    task_path = validate_task_path(expected_task_path)
    parsed: list[dict[str, Any]] = []
    for raw_xml in xml_records:
        if not isinstance(raw_xml, str) or not raw_xml.strip():
            continue
        try:
            root = ET.fromstring(raw_xml)
        except ET.ParseError:
            continue
        event_id = _int_or_none(root.findtext("./{*}System/{*}EventID"))
        if event_id not in EVENT_IDS:
            continue
        system = root.find("./{*}System")
        if system is None:
            continue
        provider = system.find("./{*}Provider")
        channel = system.findtext("./{*}Channel")
        if provider is None or provider.attrib.get("Name") != SOURCE_PROVIDER or channel != SOURCE_CHANNEL:
            continue
        event_data = root.find("./{*}EventData")
        event_data_name = event_data.attrib.get("Name", "") if event_data is not None else ""
        data = _xml_data_map(root)
        actual_task_path = data.get("TaskName")
        if not isinstance(actual_task_path, str) or actual_task_path.casefold() != task_path.casefold():
            continue
        time_node = system.find("./{*}TimeCreated")
        time_created = _iso_utc(time_node.attrib.get("SystemTime", "")) if time_node is not None else None
        record_id = _int_or_none(system.findtext("./{*}EventRecordID"))
        correlation = system.find("./{*}Correlation")
        activity_id = correlation.attrib.get("ActivityID") if correlation is not None else None
        instance_id = data.get("InstanceId") or data.get("TaskInstanceId") or activity_id
        action_pid = None
        action_path = None
        return_code = None
        if event_id == 129:
            action_pid = _int_or_none(data.get("ProcessID"))
            action_path = data.get("Path")
        elif event_id in {200, 201}:
            action_pid = _int_or_none(data.get("EnginePID"))
            action_path = data.get("ActionName")
        if event_id == 201:
            return_code = _int_or_none(data.get("ResultCode"))
        security = system.find("./{*}Security")
        parsed.append(
            {
                "event_id": event_id,
                "record_id": record_id,
                "time_created_utc": time_created,
                "task_name": actual_task_path,
                "instance_id": instance_id,
                "action_pid": action_pid,
                "action_path": action_path,
                "return_code": return_code,
                "trigger_kind": "time_trigger" if event_id == 107 and event_data_name == "TimeTriggerEvent" else None,
                "user_context": data.get("UserContext"),
                "security_user_id": security.attrib.get("UserID") if security is not None else None,
            }
        )

    # Event 129 does not include ActivityID/InstanceId in Windows Task
    # Scheduler XML. Link it only when a nearby action event has the same PID.
    action_events = [record for record in parsed if record["event_id"] in {200, 201} and record["instance_id"]]
    for record in parsed:
        if record["event_id"] != 129 or record["instance_id"]:
            continue
        candidates = {
            str(action["instance_id"])
            for action in action_events
            if action["action_pid"] == record["action_pid"]
            and action["task_name"].casefold() == record["task_name"].casefold()
            and _within_seconds(record["time_created_utc"], action["time_created_utc"], 10)
        }
        if len(candidates) == 1:
            record["instance_id"] = next(iter(candidates))

    return sorted(
        parsed,
        key=lambda record: (
            record["time_created_utc"] or "",
            record["record_id"] if isinstance(record["record_id"], int) else -1,
        ),
    )


def _within_seconds(left: object, right: object, seconds: int) -> bool:
    left_dt = _aware_utc(left, field="event_time") if isinstance(left, str) else None
    right_dt = _aware_utc(right, field="event_time") if isinstance(right, str) else None
    return bool(left_dt is not None and right_dt is not None and abs((left_dt - right_dt).total_seconds()) <= seconds)


def build_history_artifact(
    *,
    receipt_payload: dict[str, Any],
    receipt_bytes: bytes,
    started_at: datetime,
    completed_at: datetime,
    expected_task_path: str,
    event_xmls: Sequence[str],
) -> dict[str, Any]:
    task_path = validate_task_path(expected_task_path)
    window_start, window_end = query_window(started_at, completed_at)
    events = normalize_event_xmls(event_xmls, expected_task_path=task_path)
    run_started = started_at.astimezone(timezone.utc)
    run_completed = completed_at.astimezone(timezone.utc)
    events = [
        event
        for event in events
        if event.get("time_created_utc") is not None
        and window_start <= _aware_utc(event["time_created_utc"], field="event_time") <= window_end
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "artifact_role": "task_scheduler_run_history_readback",
        "status": "captured" if events else "no_events",
        "source_provider": SOURCE_PROVIDER,
        "source_channel": SOURCE_CHANNEL,
        "read_only": True,
        "expected_task_path": task_path,
        "producer_receipt_sha256": "sha256:" + hashlib.sha256(receipt_bytes).hexdigest(),
        "producer_run_id": receipt_payload.get("run_id"),
        "producer_run_started_at_utc": run_started.isoformat().replace("+00:00", "Z"),
        "producer_run_completed_at_utc": run_completed.isoformat().replace("+00:00", "Z"),
        "query_window_start_utc": window_start.isoformat().replace("+00:00", "Z"),
        "query_window_end_utc": window_end.isoformat().replace("+00:00", "Z"),
        "event_count": len(events),
        "events": events,
        "scheduler_modified": False,
        "producer_started_by_exporter": False,
    }


def write_create_only_json(payload: dict[str, Any], output_path: str | Path) -> Path:
    output = Path(output_path).expanduser()
    if not output.is_absolute():
        raise EventHistoryExportError("output_path_must_be_absolute")
    if output.is_symlink():
        raise EventHistoryExportError("output_path_must_not_be_symlink")
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    try:
        with output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
    except FileExistsError as exc:
        raise EventHistoryExportError("output_collision_refused") from exc
    except OSError as exc:
        raise EventHistoryExportError(f"output_write_failed:{type(exc).__name__}") from exc
    # Do not dereference parent directories here: the caller may use the
    # repository's approved output junction, while the create-only write itself
    # already establishes that the destination was created successfully.
    return Path(os.path.abspath(output))


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Read Task Scheduler Operational event history for one producer receipt. "
            "This command never changes or starts scheduled tasks."
        )
    )
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--task-path", required=True)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        task_path = validate_task_path(args.task_path)
        receipt_payload, receipt_bytes, started, completed = load_receipt(args.receipt)
        window_start, window_end = query_window(started, completed)
        event_xmls = _powershell_query(window_start, window_end, task_path)
        artifact = build_history_artifact(
            receipt_payload=receipt_payload,
            receipt_bytes=receipt_bytes,
            started_at=started,
            completed_at=completed,
            expected_task_path=task_path,
            event_xmls=event_xmls,
        )
        output = write_create_only_json(artifact, args.output)
    except (EventHistoryExportError, OSError, subprocess.SubprocessError) as exc:
        print(f"Task Scheduler history export failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"output": str(output), "status": artifact["status"], "event_count": artifact["event_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
