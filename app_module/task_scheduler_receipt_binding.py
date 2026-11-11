"""Bind a producer receipt to one Windows Task Scheduler invocation.

The caller supplies a normalized, read-only projection of Task Scheduler
Operational events. This module performs no filesystem, database, scheduler,
or process inspection. A successful binding proves origin and exit status only;
it never grants Gate or formal-evidence credit.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import ntpath
from typing import Any


SCHEMA_VERSION = "windows-task-scheduler-receipt-binding.v1"
_REQUIRED_EVENT_IDS = (107, 129, 100, 200, 201, 102)
_NATURAL_TRIGGER_KINDS = frozenset({"time", "time_trigger", "calendar", "calendar_trigger"})


def _path_key(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return ntpath.normcase(ntpath.normpath(value.strip()))


def _instant(value: object) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _integer(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str):
        candidate = value.strip()
        try:
            return int(candidate, 16 if candidate.lower().startswith("0x") else 10)
        except ValueError:
            return None
    return None


def _result(
    status: str,
    reason: str,
    *,
    binding_status: str | None = None,
    **details: Any,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "binding_status": binding_status or status,
        "reason": reason,
        "gate_credit_allowed": False,
        **details,
    }


def _matches_unique_time_window(
    records: Sequence[Mapping[str, Any]], *, started: datetime, completed: datetime
) -> bool:
    """以完整自然排程 action 時窗匹配舊收據。"""

    by_id: dict[int, list[Mapping[str, Any]]] = {}
    for record in records:
        event_id = record.get("event_id")
        if isinstance(event_id, int):
            by_id.setdefault(event_id, []).append(record)
    if any(len(by_id.get(event_id, [])) != 1 for event_id in _REQUIRED_EVENT_IDS):
        return False
    ordered = [by_id[event_id][0] for event_id in _REQUIRED_EVENT_IDS]
    times = [record.get("time") for record in ordered]
    if any(not isinstance(value, datetime) for value in times):
        return False
    event_times = [value for value in times if isinstance(value, datetime)]
    if any(right < left for left, right in zip(event_times, event_times[1:])):
        return False
    trigger = ordered[0].get("raw", {}).get("trigger_kind")
    trigger_kind = trigger.strip().casefold() if isinstance(trigger, str) else ""
    if trigger_kind not in _NATURAL_TRIGGER_KINDS:
        return False
    if not (event_times[3] <= started <= completed <= event_times[4] <= event_times[5]):
        return False
    action_records = [ordered[index]["raw"] for index in (1, 3, 4)]
    action_pids = [_integer(record.get("action_pid")) for record in action_records]
    action_paths = [record.get("action_path") for record in action_records]
    return (
        action_pids[0] is not None
        and action_pids[0] > 0
        and set(action_pids) == {action_pids[0]}
        and all(isinstance(path, str) and path.strip() for path in action_paths)
        and len({path.casefold() for path in action_paths if isinstance(path, str)}) == 1
        and _integer(action_records[2].get("return_code")) == 0
    )


def verify_task_scheduler_receipt_binding(
    producer_receipt: Mapping[str, Any],
    event_records: Sequence[Mapping[str, Any]],
    *,
    expected_task_path: str,
    allow_legacy_time_window_binding: bool = False,
) -> dict[str, Any]:
    """將收據核對至一個自然排程實例。

    ``event_records`` contains normalized Event IDs 107, 129, 100, 200, 201,
    and 102 in their observed Task Scheduler sequence. Each record uses ``event_id``, ``record_id``,
    ``time_created_utc``, ``task_name``, and ``instance_id``. Event 107 also
    supplies ``trigger_kind``; event 129 supplies ``action_pid`` and
    ``action_path``; event 201 supplies ``return_code``. The expected task
    path is trusted caller configuration, never inferred from the event log.

    A nonzero action return code yields ``status=failed`` while retaining
    ``binding_status=verified``: the invocation is still proven natural, but
    the producer did not succeed.

    ``allow_legacy_time_window_binding`` 僅供尚未保存程序祖先鏈的歷史收據使用。
    必須只有一個完整自然排程實例，其成功 action 時窗完整涵蓋收據執行區間；
    結果會標示為時間窗綁定，不宣稱 producer PID 相符。新收據仍走 PID 祖先鏈核對。
    """

    expected_path = _path_key(expected_task_path)
    if expected_path is None:
        return _result("unavailable", "expected_task_path_missing")
    if not isinstance(producer_receipt, Mapping):
        return _result("unavailable", "producer_receipt_missing")

    started = _instant(producer_receipt.get("run_started_at"))
    completed = _instant(producer_receipt.get("run_completed_at"))
    identity = producer_receipt.get("process_identity")
    if identity is None:
        identity = producer_receipt
    if not isinstance(identity, Mapping):
        return _result("unavailable", "producer_process_identity_missing_or_invalid")
    process_id = _integer(identity.get("process_id"))
    parent_pid = _integer(identity.get("parent_process_id"))
    ancestor_chain_status = identity.get("ancestor_chain_status")
    raw_ancestors = identity.get("ancestor_process_ids", [])
    if not isinstance(raw_ancestors, Sequence) or isinstance(raw_ancestors, (str, bytes)):
        return _result("unavailable", "producer_ancestor_process_ids_invalid")
    ancestor_pids = [_integer(value) for value in raw_ancestors]
    if started is None or completed is None or completed < started:
        return _result("unavailable", "producer_run_time_missing_or_invalid")
    identity_invalid = (
        process_id is None
        or process_id == 0
        or (parent_pid is not None and (parent_pid == 0 or process_id == parent_pid))
    )
    if identity_invalid and not allow_legacy_time_window_binding:
        return _result("unavailable", "producer_process_identity_missing_or_invalid")
    ancestors_invalid = (
        any(value is None or value == 0 for value in ancestor_pids)
        or len(set(ancestor_pids)) != len(ancestor_pids)
        or process_id in ancestor_pids
        or (ancestor_pids and (parent_pid is None or ancestor_pids[0] != parent_pid))
    )
    if ancestors_invalid and not allow_legacy_time_window_binding:
        return _result("unavailable", "producer_ancestor_process_ids_invalid")
    receipt_pids: set[int] = set()
    if process_id is not None:
        receipt_pids.add(process_id)
    if parent_pid is not None:
        receipt_pids.add(parent_pid)
    receipt_pids.update(value for value in ancestor_pids if value is not None)
    run_id = producer_receipt.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip():
        return _result("unavailable", "producer_run_id_missing")
    if not isinstance(event_records, Sequence) or isinstance(event_records, (str, bytes)):
        return _result("unavailable", "scheduler_event_records_invalid")
    if not event_records:
        return _result("unavailable", "scheduler_event_records_empty")

    task_records: list[dict[str, Any]] = []
    seen_record_ids: set[int] = set()
    for raw in event_records:
        if not isinstance(raw, Mapping):
            return _result("unavailable", "scheduler_event_record_invalid")
        event_id = _integer(raw.get("event_id"))
        path = _path_key(raw.get("task_name"))
        instance = raw.get("instance_id")
        when = _instant(raw.get("time_created_utc"))
        record_id = raw.get("record_id")
        if path != expected_path:
            continue
        if event_id is None:
            return _result("unavailable", "scheduler_event_id_invalid")
        if event_id not in _REQUIRED_EVENT_IDS:
            continue
        normalized_record_id = _integer(record_id)
        if (
            normalized_record_id is None
            or normalized_record_id == 0
            or not isinstance(instance, str)
            or not instance.strip()
            or when is None
        ):
            return _result("unavailable", "scheduler_event_record_format_invalid")
        if normalized_record_id in seen_record_ids:
            return _result("failed", "duplicate_scheduler_event_record")
        seen_record_ids.add(normalized_record_id)
        task_records.append(
            {
                "event_id": event_id,
                "record_id": normalized_record_id,
                "time": when,
                "task_path": path,
                "instance_id": instance.strip(),
                "raw": raw,
            }
        )

    if not task_records:
        return _result("unavailable", "no_events_for_expected_task_path")

    instances: dict[str, list[dict[str, Any]]] = {}
    for record in task_records:
        instances.setdefault(record["instance_id"].casefold(), []).append(record)

    candidates: list[tuple[str, list[dict[str, Any]]]] = []
    contradictory_pid = False
    unverified_indirect_ancestor = False
    verified_ancestor_chain = ancestor_chain_status == "verified_process_snapshot"
    for instance_key, records in instances.items():
        action_events = [record for record in records if record["event_id"] == 129]
        action_pids = [_integer(record["raw"].get("action_pid")) for record in action_events]
        direct_identity_pids = {process_id} if process_id is not None else set()
        if parent_pid is not None:
            direct_identity_pids.add(parent_pid)
        if any(pid in direct_identity_pids for pid in action_pids):
            candidates.append((instance_key, records))
        elif any(pid in ancestor_pids for pid in action_pids):
            if verified_ancestor_chain:
                candidates.append((instance_key, records))
            else:
                unverified_indirect_ancestor = True
        elif action_events:
            contradictory_pid = True
    if not candidates:
        if allow_legacy_time_window_binding and started is not None and completed is not None:
            time_candidates = [
                (instance_key, records)
                for instance_key, records in instances.items()
                if _matches_unique_time_window(records, started=started, completed=completed)
            ]
            if len(time_candidates) == 1:
                candidates = time_candidates
            elif len(time_candidates) > 1:
                return _result("failed", "multiple_scheduler_instances_match_receipt_time_window")
            else:
                return _result("failed", "scheduler_instance_time_window_does_not_match_receipt")
    if not candidates:
        if unverified_indirect_ancestor:
            return _result("unavailable", "producer_indirect_ancestor_chain_unverified")
        reason = "scheduler_action_pid_does_not_match_receipt_parent" if contradictory_pid else "scheduler_action_pid_missing"
        return _result("failed" if contradictory_pid else "unavailable", reason)
    if len(candidates) != 1:
        return _result("failed", "multiple_scheduler_instances_match_receipt_parent")

    instance_key, records = candidates[0]
    by_id: dict[int, list[dict[str, Any]]] = {}
    for record in records:
        by_id.setdefault(record["event_id"], []).append(record)
    if any(len(by_id.get(event_id, [])) != 1 for event_id in _REQUIRED_EVENT_IDS):
        return _result(
            "unavailable",
            "scheduler_instance_history_incomplete_or_ambiguous",
            task_path=expected_task_path,
            instance_id=records[0]["instance_id"],
            producer_run_id=run_id,
        )

    ordered = [by_id[event_id][0] for event_id in _REQUIRED_EVENT_IDS]
    event_times = [record["time"] for record in ordered]
    if any(right < left for left, right in zip(event_times, event_times[1:])):
        return _result(
            "failed",
            "scheduler_event_order_invalid",
            task_path=expected_task_path,
            instance_id=records[0]["instance_id"],
            producer_run_id=run_id,
        )

    trigger = ordered[0]["raw"].get("trigger_kind")
    trigger_kind = trigger.strip().casefold() if isinstance(trigger, str) else ""
    action_start = ordered[1]["raw"]
    action_pid = _integer(action_start.get("action_pid"))
    action_path = action_start.get("action_path")
    return_code = _integer(ordered[4]["raw"].get("return_code"))
    trigger_is_natural = trigger_kind in _NATURAL_TRIGGER_KINDS
    details = {
        "task_path": expected_task_path,
        "instance_id": ordered[0]["instance_id"],
        "trigger_kind": trigger_kind or None,
        "natural_trigger_verified": trigger_is_natural,
        "producer_run_id": run_id,
        "producer_process_id": process_id,
        "producer_parent_process_id": parent_pid,
        "producer_ancestor_chain_status": ancestor_chain_status,
        "producer_ancestor_process_ids": [value for value in ancestor_pids if value is not None],
        "producer_process_identity_pids": sorted(receipt_pids),
        "scheduler_action_pid": action_pid,
        "scheduler_action_path": action_path if isinstance(action_path, str) else None,
        "scheduler_return_code": return_code,
        "triggered_at_utc": event_times[0].isoformat().replace("+00:00", "Z"),
        "producer_started_at_utc": started.isoformat().replace("+00:00", "Z"),
        "producer_completed_at_utc": completed.isoformat().replace("+00:00", "Z"),
        "scheduler_action_completed_at_utc": event_times[4].isoformat().replace("+00:00", "Z"),
        "scheduler_task_completed_at_utc": event_times[5].isoformat().replace("+00:00", "Z"),
    }
    pid_matches = action_pid in receipt_pids
    details["producer_pid_binding_status"] = (
        "verified_pid_match" if pid_matches else "not_attested_legacy_time_window"
    )
    details["binding_method"] = (
        "producer_pid_and_scheduler_instance"
        if pid_matches
        else "unique_natural_scheduler_instance_time_window"
    )

    action_pids = [
        _integer(ordered[index]["raw"].get("action_pid"))
        for index in (1, 3, 4)
    ]
    action_paths = [ordered[index]["raw"].get("action_path") for index in (1, 3, 4)]
    if (
        action_pid is None
        or action_pid == 0
        or (not pid_matches and not allow_legacy_time_window_binding)
        or not isinstance(action_path, str)
        or not action_path.strip()
        or any(pid is None or pid == 0 for pid in action_pids)
        or set(action_pids) != {action_pid}
        or any(not isinstance(path, str) or not path.strip() for path in action_paths)
        or len({path.casefold() for path in action_paths if isinstance(path, str)}) != 1
    ):
        return _result("failed", "scheduler_action_identity_incomplete", **details)
    if not trigger_is_natural:
        return _result("failed", "scheduler_trigger_is_not_natural_time_trigger", **details)
    if not (event_times[3] <= started <= completed <= event_times[4] <= event_times[5]):
        return _result("failed", "producer_receipt_outside_scheduler_instance_window", **details)
    if return_code is None:
        return _result("unavailable", "scheduler_action_return_code_missing", **details)

    receipt_status = producer_receipt.get("status")
    successful_receipt = receipt_status in {"passed", "complete", "completed", "ready"}
    if return_code != 0 or not successful_receipt:
        return _result(
            "failed",
            "scheduler_bound_producer_failed",
            binding_status="verified",
            producer_status=receipt_status,
            **details,
        )
    return _result(
        "verified",
        (
            "scheduler_instance_bound_to_successful_producer_receipt"
            if pid_matches
            else "scheduler_instance_uniquely_matched_by_time_window_pid_not_attested"
        ),
        binding_status="verified",
        producer_status=receipt_status,
        **details,
    )
