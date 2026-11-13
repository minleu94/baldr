"""綜合選股工作區與各研究來源共用的導覽契約。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from PySide6.QtWidgets import QWidget


ScreenerWorkflowStage = Literal["source", "conditions", "results"]
ScreenerSourceState = Literal[
    "not_loaded", "loading", "verified", "stale", "degraded", "failed", "cancelled", "unknown"
]
ScreenerQueryState = Literal[
    "not_ready", "ready", "needs_query", "running", "complete", "failed", "cancelled", "unknown"
]
ScreenerWorkflowMode = Literal["verify_then_query", "configure_then_verify_query", "unknown"]


@dataclass(frozen=True, slots=True)
class ScreenerVersionIdentity:
    """來源原有版本身份與資料日；未知不推定為相同版本。"""

    label: str
    decision_date: str | None
    identity: str | None


def same_screener_version(
    result: ScreenerVersionIdentity | None,
    selected: ScreenerVersionIdentity | None,
) -> bool | None:
    """只依明確身份比較；日期相同不足以證明是同一版本。"""

    if result is None or selected is None:
        return None
    if (
        not result.identity or result.identity != result.identity.strip()
        or not selected.identity or selected.identity != selected.identity.strip()
    ):
        return None
    if result.identity != selected.identity:
        return False
    if result.decision_date and selected.decision_date and result.decision_date != selected.decision_date:
        return None
    return True


@dataclass(frozen=True, slots=True)
class ScreenerWorkflowSnapshot:
    """來源 owner 對既有狀態的唯讀投影；不在工作區保存第二份來源狀態。"""

    source_state: ScreenerSourceState
    source_summary: str
    workflow_mode: ScreenerWorkflowMode
    result_version: ScreenerVersionIdentity | None
    selected_version: ScreenerVersionIdentity | None
    quality: str | None
    conditions_summary: str
    conditions_changed: bool | None
    query_state: ScreenerQueryState
    results_summary: str


class ScreenerWorkflowProvider(Protocol):
    """讓工作區以固定入口導覽來源，而不猜測來源 widget 名稱。"""

    def screener_workflow_snapshot(self) -> ScreenerWorkflowSnapshot:
        """依目前權威來源狀態回報顯示摘要。"""
        ...

    def screener_workflow_target(self, stage: ScreenerWorkflowStage) -> QWidget | None:
        """回傳來源、條件或結果步驟中可定位的既有控制。"""
        ...

    def screener_workflow_open(self, stage: ScreenerWorkflowStage) -> bool:
        """展開並定位既有控制，不讀取來源、不改條件、不執行查詢。"""
        ...

    def screener_workflow_execute(self) -> bool:
        """重查目前結果綁定的已核驗來源，不以候選 metadata 替換。"""
        ...
