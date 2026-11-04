from __future__ import annotations

from app_module.task_scheduler_receipt_binding import verify_task_scheduler_receipt_binding


TASK_PATH = r"\baldr-decision-evidence-capture-daily"
INSTANCE = "{12345678-1234-5678-9012-123456789abc}"


def _events() -> list[dict[str, object]]:
    points = (
        (107, "2026-11-04T13:25:01.000Z", {"trigger_kind": "time_trigger"}),
        (129, "2026-11-04T13:25:01.005Z", {"action_pid": 900, "action_path": "cmd.exe"}),
        (100, "2026-11-04T13:25:01.010Z", {}),
        (200, "2026-11-04T13:25:01.030Z", {"action_pid": 900, "action_path": "cmd.exe"}),
        (201, "2026-11-04T13:25:03.000Z", {"action_pid": 900, "action_path": "cmd.exe", "return_code": 0}),
        (102, "2026-11-04T13:25:03.010Z", {}),
    )
    return [
        {
            "event_id": event_id,
            "record_id": index + 1,
            "time_created_utc": time_created,
            "task_name": TASK_PATH,
            "instance_id": INSTANCE,
            **details,
        }
        for index, (event_id, time_created, details) in enumerate(points)
    ]


def _receipt() -> dict[str, object]:
    return {
        "run_id": "capture-20261104-132501",
        "status": "passed",
        "run_started_at": "2026-11-04T13:25:01.100Z",
        "run_completed_at": "2026-11-04T13:25:02.500Z",
        "process_identity": {"process_id": 901, "parent_process_id": 900},
    }


def test_binds_successful_receipt_to_one_time_triggered_task_instance() -> None:
    result = verify_task_scheduler_receipt_binding(
        _receipt(), _events(), expected_task_path=TASK_PATH
    )

    assert result["status"] == "verified"
    assert result["binding_status"] == "verified"
    assert result["natural_trigger_verified"] is True
    assert result["instance_id"] == INSTANCE
    assert result["scheduler_action_pid"] == 900
    assert result["scheduler_return_code"] == 0
    assert result["gate_credit_allowed"] is False


def test_failed_producer_remains_bound_but_does_not_pass() -> None:
    events = _events()
    events[4]["return_code"] = 2
    receipt = _receipt()
    receipt["status"] = "failed"

    result = verify_task_scheduler_receipt_binding(
        receipt, events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "failed"
    assert result["binding_status"] == "verified"
    assert result["reason"] == "scheduler_bound_producer_failed"
    assert result["scheduler_return_code"] == 2
    assert result["gate_credit_allowed"] is False


def test_rejects_parent_process_mismatch() -> None:
    events = _events()
    events[1]["action_pid"] = 333

    result = verify_task_scheduler_receipt_binding(
        _receipt(), events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "failed"
    assert result["reason"] == "scheduler_action_pid_does_not_match_receipt_parent"
    assert result["gate_credit_allowed"] is False


def test_legacy_receipt_can_bind_by_unique_natural_instance_time_window() -> None:
    receipt = _receipt()
    receipt.pop("process_identity")
    result = verify_task_scheduler_receipt_binding(
        receipt,
        _events(),
        expected_task_path=TASK_PATH,
        allow_legacy_time_window_binding=True,
    )

    assert result["status"] == "verified"
    assert result["binding_status"] == "verified"
    assert result["natural_trigger_verified"] is True
    assert result["binding_method"] == "unique_natural_scheduler_instance_time_window"
    assert result["producer_pid_binding_status"] == "not_attested_legacy_time_window"
    assert result["gate_credit_allowed"] is False


def test_legacy_time_window_can_reconcile_wrapper_pid_mismatch_without_claiming_pid_match() -> None:
    events = _events()
    for index in (1, 3, 4):
        events[index]["action_pid"] = 333

    result = verify_task_scheduler_receipt_binding(
        _receipt(),
        events,
        expected_task_path=TASK_PATH,
        allow_legacy_time_window_binding=True,
    )

    assert result["status"] == "verified"
    assert result["binding_method"] == "unique_natural_scheduler_instance_time_window"
    assert result["producer_pid_binding_status"] == "not_attested_legacy_time_window"
    assert result["scheduler_action_pid"] == 333


def test_legacy_time_window_fails_when_receipt_is_outside_scheduler_action_interval() -> None:
    receipt = _receipt()
    receipt["run_started_at"] = "2026-11-04T13:25:03.000Z"
    receipt["run_completed_at"] = "2026-11-04T13:25:03.001Z"

    result = verify_task_scheduler_receipt_binding(
        receipt,
        _events(),
        expected_task_path=TASK_PATH,
        allow_legacy_time_window_binding=True,
    )

    assert result["status"] == "failed"
    assert result["reason"] == "producer_receipt_outside_scheduler_instance_window"


def test_legacy_time_window_does_not_accept_manual_trigger() -> None:
    events = _events()
    events[0]["trigger_kind"] = "manual"

    result = verify_task_scheduler_receipt_binding(
        _receipt(),
        events,
        expected_task_path=TASK_PATH,
        allow_legacy_time_window_binding=True,
    )

    assert result["status"] == "failed"
    assert result["reason"] == "scheduler_trigger_is_not_natural_time_trigger"


def test_legacy_time_window_rejects_ambiguous_matching_instances() -> None:
    receipt = _receipt()
    receipt.pop("process_identity")
    events = _events()
    second = [dict(event) for event in events]
    for event in second:
        event["instance_id"] = "{22345678-1234-5678-9012-123456789abc}"
        event["record_id"] = int(event["record_id"]) + 100

    result = verify_task_scheduler_receipt_binding(
        receipt,
        events + second,
        expected_task_path=TASK_PATH,
        allow_legacy_time_window_binding=True,
    )

    assert result["status"] == "failed"
    assert result["reason"] == "multiple_scheduler_instances_match_receipt_time_window"


def test_action_pid_may_match_receipt_ancestor_process_id() -> None:
    events = _events()
    events[1]["action_pid"] = 777
    events[3]["action_pid"] = 777
    events[4]["action_pid"] = 777
    receipt = _receipt()
    receipt["process_identity"] = {
        "process_id": 901,
        "parent_process_id": 900,
        "ancestor_process_ids": [900, 800, 777],
        "ancestor_chain_status": "verified_process_snapshot",
    }

    result = verify_task_scheduler_receipt_binding(
        receipt, events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "verified"
    assert result["scheduler_action_pid"] == 777
    assert result["producer_process_identity_pids"] == [777, 800, 900, 901]


def test_accepts_flat_receipt_process_identity_fields() -> None:
    receipt = _receipt()
    receipt.pop("process_identity")
    receipt.update(
        {
            "process_id": 901,
            "parent_process_id": 900,
            "ancestor_process_ids": [900, 777],
            "ancestor_chain_status": "verified_process_snapshot",
        }
    )
    events = _events()
    events[1]["action_pid"] = 777
    events[3]["action_pid"] = 777
    events[4]["action_pid"] = 777

    result = verify_task_scheduler_receipt_binding(
        receipt, events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "verified"
    assert result["scheduler_action_pid"] == 777


def test_indirect_ancestor_requires_verified_process_snapshot() -> None:
    for chain_status in ("ancestor_chain_unavailable", None):
        events = _events()
        events[1]["action_pid"] = 777
        events[3]["action_pid"] = 777
        events[4]["action_pid"] = 777
        identity: dict[str, object] = {
            "process_id": 901,
            "parent_process_id": 900,
            "ancestor_process_ids": [900, 800, 777],
        }
        if chain_status is not None:
            identity["ancestor_chain_status"] = chain_status
        receipt = _receipt()
        receipt["process_identity"] = identity

        result = verify_task_scheduler_receipt_binding(
            receipt, events, expected_task_path=TASK_PATH
        )

        assert result["status"] == "unavailable"
        assert result["reason"] == "producer_indirect_ancestor_chain_unverified"
        assert result["gate_credit_allowed"] is False


def test_indirect_ancestor_requires_direct_parent_first_and_unique_chain() -> None:
    for ancestors in ([800, 900, 777], [900, 800, 800, 777], [901, 900, 777]):
        events = _events()
        events[1]["action_pid"] = 777
        events[3]["action_pid"] = 777
        events[4]["action_pid"] = 777
        receipt = _receipt()
        receipt["process_identity"] = {
            "process_id": 901,
            "parent_process_id": 900,
            "ancestor_process_ids": ancestors,
            "ancestor_chain_status": "verified_process_snapshot",
        }

        result = verify_task_scheduler_receipt_binding(
            receipt, events, expected_task_path=TASK_PATH
        )

        assert result["status"] == "unavailable"
        assert result["reason"] == "producer_ancestor_process_ids_invalid"


def test_direct_parent_match_does_not_require_ancestor_snapshot() -> None:
    receipt = _receipt()
    receipt["process_identity"] = {
        "process_id": 901,
        "parent_process_id": 900,
        "ancestor_process_ids": [900],
        "ancestor_chain_status": "ancestor_chain_unavailable",
    }

    result = verify_task_scheduler_receipt_binding(
        receipt, _events(), expected_task_path=TASK_PATH
    )

    assert result["status"] == "verified"
    assert result["scheduler_action_pid"] == 900


def test_other_task_path_is_unavailable_and_cannot_be_inferred() -> None:
    events = _events()
    for event in events:
        event["task_name"] = r"\some-other-task"

    result = verify_task_scheduler_receipt_binding(
        _receipt(), events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "unavailable"
    assert result["reason"] == "no_events_for_expected_task_path"
    assert result["gate_credit_allowed"] is False


def test_incomplete_event_history_is_unavailable() -> None:
    events = _events()[:-1]

    result = verify_task_scheduler_receipt_binding(
        _receipt(), events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "unavailable"
    assert result["reason"] == "scheduler_instance_history_incomplete_or_ambiguous"


def test_malformed_event_record_fails_closed() -> None:
    events = _events()
    events[1]["record_id"] = None

    result = verify_task_scheduler_receipt_binding(
        _receipt(), events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "unavailable"
    assert result["reason"] == "scheduler_event_record_format_invalid"


def test_duplicate_event_record_id_fails_closed() -> None:
    events = _events()
    events[1]["record_id"] = events[0]["record_id"]

    result = verify_task_scheduler_receipt_binding(
        _receipt(), events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "failed"
    assert result["reason"] == "duplicate_scheduler_event_record"


def test_inconsistent_action_pid_across_event_records_fails_closed() -> None:
    events = _events()
    events[3]["action_pid"] = 901

    result = verify_task_scheduler_receipt_binding(
        _receipt(), events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "failed"
    assert result["reason"] == "scheduler_action_identity_incomplete"


def test_receipt_must_start_after_scheduler_action_started() -> None:
    receipt = _receipt()
    receipt["run_started_at"] = "2026-11-04T13:25:01.025Z"

    result = verify_task_scheduler_receipt_binding(
        receipt, _events(), expected_task_path=TASK_PATH
    )

    assert result["status"] == "failed"
    assert result["reason"] == "producer_receipt_outside_scheduler_instance_window"


def test_manual_trigger_is_bound_as_non_natural_and_fails() -> None:
    events = _events()
    events[0]["trigger_kind"] = "manual"

    result = verify_task_scheduler_receipt_binding(
        _receipt(), events, expected_task_path=TASK_PATH
    )

    assert result["status"] == "failed"
    assert result["reason"] == "scheduler_trigger_is_not_natural_time_trigger"
    assert result["natural_trigger_verified"] is False

