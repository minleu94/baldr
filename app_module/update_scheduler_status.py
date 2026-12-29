"""唯讀彙整排程狀態，失敗時保留可診斷的 fail-closed 結果。"""

from pathlib import Path
from typing import Any, Dict


def read_scheduler_status(output_root: Path) -> Dict[str, Any]:
    """以唯讀方式彙整排程 latest_status artifacts，供 Update 分頁下鑽。"""

    scheduled_root = Path(
        output_root
    ) / "scheduled"
    try:
        from app_module.runtime_services.scheduled_operations_service import (
            ScheduledOperationsStatusService,
        )

        snapshot = ScheduledOperationsStatusService(
            scheduled_root,
            formal_status_path=(
                scheduled_root.parent
                / "formal_daily_publications"
                / "scheduler"
                / "latest_status.json"
            ),
        ).get_snapshot()
        operations: list[dict[str, Any]] = []
        diagnostics: list[str] = []
        counts = {
            "operational": 0,
            "guarded": 0,
            "attention": 0,
            "unavailable": 0,
        }
        for operation in snapshot.operations:
            state = str(operation.state or "unavailable").strip().lower()
            if state in counts:
                counts[state] += 1
            if operation.diagnostic:
                diagnostics.append(
                    f"{operation.job_id}:{operation.diagnostic}"
                )
            operations.append(
                {
                    "job_id": operation.job_id,
                    "label": operation.label,
                    "raw_status": operation.raw_status,
                    "state": state,
                    "updated_at": (
                        operation.updated_at.isoformat()
                        if operation.updated_at is not None
                        else None
                    ),
                    "lane": operation.lane,
                    "observed_at_source": operation.observed_at_source,
                    "source_path": operation.source_path,
                    "read_state": operation.read_state,
                    "diagnostic": operation.diagnostic,
                }
            )
        status = "ok" if snapshot.overall_state == "operational" else "attention"
        return {
            "status": status,
            "scheduler_state": snapshot.overall_state,
            "latest_date": snapshot.observed_at.isoformat(),
            "total_records": len(operations),
            "operation_count": len(operations),
            "core_ready_count": int(snapshot.core_ready_count),
            "core_job_count": int(snapshot.core_job_count),
            "operational_count": counts["operational"],
            "guarded_count": counts["guarded"],
            "attention_count": counts["attention"],
            "unavailable_count": counts["unavailable"],
            "operations": operations,
            "scheduled_root": snapshot.scheduled_root,
            "read_only": True,
            "warnings": list(dict.fromkeys(diagnostics[:12])),
        }
    except Exception as exc:
        # 分頁狀態讀取失敗仍要顯示可排錯的 fail-closed 結果，且不建立
        # 任何 output 目錄／狀態檔。
        return {
            "status": "error",
            "scheduler_state": "attention",
            "latest_date": None,
            "total_records": 0,
            "operation_count": 0,
            "core_ready_count": 0,
            "core_job_count": 0,
            "operational_count": 0,
            "guarded_count": 0,
            "attention_count": 0,
            "unavailable_count": 0,
            "operations": [],
            "scheduled_root": str(scheduled_root),
            "read_only": True,
            "warnings": [
                f"scheduled_operations_read_failed:{type(exc).__name__}:{exc}"
            ],
        }
