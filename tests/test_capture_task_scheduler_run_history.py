from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from scripts.scheduled.capture_task_scheduler_run_history import (
    EventHistoryExportError,
    build_history_artifact,
    normalize_event_xmls,
    validate_task_path,
    write_create_only_json,
)


TASK = r"\baldr-decision-evidence-capture-daily"
INSTANCE = "{4aa97746-673e-4298-9e61-a618840fffaf}"
EVENT_NS = "http://schemas.microsoft.com/win/2004/08/events/event"


def _xml(
    event_id: int,
    record_id: int,
    time: str,
    data_name: str,
    data: dict[str, str],
    *,
    activity_id: str = INSTANCE,
    user_id: str = "S-1-5-18",
) -> str:
    data_xml = "".join(
        f'<Data Name="{name}">{value}</Data>' for name, value in data.items()
    )
    correlation = f'<Correlation ActivityID="{activity_id}"/>' if activity_id else "<Correlation/>"
    return (
        f'<Event xmlns="{EVENT_NS}"><System>'
        f'<Provider Name="Microsoft-Windows-TaskScheduler"/>'
        f"<EventID>{event_id}</EventID>"
        f'<TimeCreated SystemTime="{time}"/>'
        f"<EventRecordID>{record_id}</EventRecordID>{correlation}"
        f'<Channel>Microsoft-Windows-TaskScheduler/Operational</Channel>'
        f'<Security UserID="{user_id}"/>'
        f"</System><EventData Name=\"{data_name}\">{data_xml}</EventData></Event>"
    )


def _event_xmls() -> list[str]:
    return [
        _xml(107, 74920, "2026-11-04T13:25:01.7880696Z", "TimeTriggerEvent", {"TaskName": TASK, "InstanceId": INSTANCE}),
        _xml(100, 74922, "2026-11-04T13:25:01.7965442Z", "TaskStartEvent", {"TaskName": TASK, "UserContext": r"DESKTOP-4663E62\archi", "InstanceId": INSTANCE}),
        _xml(129, 74921, "2026-11-04T13:25:01.7962645Z", "CreatedTaskProcess", {"TaskName": TASK, "Path": "cmd.exe", "ProcessID": "48424", "Priority": "16384"}, activity_id=""),
        _xml(200, 74923, "2026-11-04T13:25:01.7965461Z", "ActionStart", {"TaskName": TASK, "ActionName": "cmd.exe", "TaskInstanceId": INSTANCE, "EnginePID": "48424"}),
        _xml(201, 74924, "2026-11-04T13:26:40.7821165Z", "ActionSuccess", {"TaskName": TASK, "TaskInstanceId": INSTANCE, "ActionName": "cmd.exe", "ResultCode": "0", "EnginePID": "48424"}),
        _xml(102, 74925, "2026-11-04T13:26:40.7824640Z", "TaskSuccessEvent", {"TaskName": TASK, "UserContext": r"DESKTOP-4663E62\archi", "InstanceId": INSTANCE}),
    ]


def _build(event_xmls: list[str]) -> dict[str, object]:
    receipt = {
        "run_id": "capture-20261104T132501",
        "status": "passed",
        "run_started_at": "2026-11-04T13:25:02Z",
        "run_completed_at": "2026-11-04T13:26:39Z",
    }
    receipt_bytes = json.dumps(receipt).encode("utf-8")
    return build_history_artifact(
        receipt_payload=receipt,
        receipt_bytes=receipt_bytes,
        started_at=datetime(2026, 11, 4, 13, 25, 2, tzinfo=timezone.utc),
        completed_at=datetime(2026, 11, 4, 13, 26, 39, tzinfo=timezone.utc),
        expected_task_path=TASK,
        event_xmls=event_xmls,
    )


def test_normalizes_scheduler_fields_and_correlates_129_pid_to_instance() -> None:
    events = normalize_event_xmls(_event_xmls(), expected_task_path=TASK)

    assert [event["event_id"] for event in events] == [107, 129, 100, 200, 201, 102]
    assert events[0]["trigger_kind"] == "time_trigger"
    assert events[1]["instance_id"] == INSTANCE
    assert events[1]["action_pid"] == 48424
    assert events[1]["action_path"] == "cmd.exe"
    assert events[3]["action_pid"] == 48424
    assert events[4]["return_code"] == 0
    assert events[2]["user_context"] == r"DESKTOP-4663E62\archi"


def test_no_matching_events_is_an_explicit_read_only_no_events_artifact() -> None:
    artifact = _build([])

    assert artifact["schema_version"] == "windows-task-scheduler-event-history.v1"
    assert artifact["source_channel"] == "Microsoft-Windows-TaskScheduler/Operational"
    assert artifact["read_only"] is True
    assert artifact["status"] == "no_events"
    assert artifact["events"] == []
    assert artifact["scheduler_modified"] is False


@pytest.mark.parametrize("task", ["baldr-task", "\\", r"\..\task", r"\bad;Remove-Item", r"\bad`x"])
def test_rejects_invalid_task_paths(task: str) -> None:
    with pytest.raises(EventHistoryExportError, match="task_path_invalid"):
        validate_task_path(task)


def test_filters_records_to_expected_task_path() -> None:
    records = _event_xmls()
    records[0] = records[0].replace(TASK, r"\other-task")

    events = normalize_event_xmls(records, expected_task_path=TASK)

    assert [event["event_id"] for event in events] == [129, 100, 200, 201, 102]


def test_create_only_output_refuses_collision_without_changing_existing_bytes(tmp_path: Path) -> None:
    output = tmp_path / "history.json"
    original = b"owner artifact, do not replace"
    output.write_bytes(original)

    with pytest.raises(EventHistoryExportError, match="output_collision_refused"):
        write_create_only_json(_build([]), output)

    assert output.read_bytes() == original


def test_create_only_output_writes_once_to_selected_absolute_path(tmp_path: Path) -> None:
    output = tmp_path / "history.json"
    result = write_create_only_json(_build(_event_xmls()), output)

    assert result == output.absolute()
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "captured"
    assert payload["event_count"] == 6
    assert payload["producer_receipt_sha256"].startswith("sha256:")

