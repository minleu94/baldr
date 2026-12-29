from app_module.update_scheduler_status import read_scheduler_status
from app_module.runtime_services import scheduled_operations_service


def test_scheduler_read_failure_is_explicit_and_does_not_create_output(tmp_path, monkeypatch):
    output_root = tmp_path / "not-created"

    class BrokenStatusService:
        def __init__(self, *args, **kwargs):
            raise OSError("unavailable")

    monkeypatch.setattr(scheduled_operations_service, "ScheduledOperationsStatusService", BrokenStatusService)
    result = read_scheduler_status(output_root)
    assert result["status"] == "error"
    assert result["scheduler_state"] == "attention"
    assert result["read_only"] is True
    assert result["operations"] == []
    assert result["warnings"] == ["scheduled_operations_read_failed:OSError:unavailable"]
    assert not output_root.exists()
