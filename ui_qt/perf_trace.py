"""本機可關閉的 UI 切頁追蹤探針（去識別化、預設關閉）。

設計原則：
1. 預設關閉（僅在環境變數 `BALDR_UI_TRACE=1` 或明確呼叫 `enable_trace()` 時啟用）。
2. 關閉時所有記錄函式皆為 O(1) 布林判斷並立即返回，不改變任何 UI 行為。
3. 嚴禁記錄真實股票代號、帳戶 ID、本機路徑或查詢字串，僅記錄路由鍵、區段鍵、
   單調時鐘（`perf_counter_ns`）與整數計數器。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import time
from typing import Any


def _env_enabled() -> bool:
    raw = str(os.environ.get("BALDR_UI_TRACE", "")).strip().lower()
    return raw in {"1", "true", "yes", "on"}


_ENABLED: bool = _env_enabled()
_INTENT_SEQ: int = 0
_ACTIVE_INTENT_ID: int | None = None
_RECORDS: dict[int, "RouteTraceRecord"] = {}
_COMPLETED_ORDER: list[int] = []
_MAX_RECORDS: int = 2000


@dataclass
class RouteTraceRecord:
    """單次切頁意圖的去識別化追蹤紀錄。"""

    intent_id: int
    from_route: str
    to_route: str
    preserve_view_state: bool
    t_start_ns: int
    t_end_ns: int | None = None
    marks_ns: dict[str, int] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)
    tags: dict[str, str] = field(default_factory=dict)

    def duration_ms(self) -> float | None:
        if self.t_end_ns is None:
            return None
        return (self.t_end_ns - self.t_start_ns) / 1_000_000.0

    def to_dict(self) -> dict[str, Any]:
        marks_ms = {
            name: round((ts - self.t_start_ns) / 1_000_000.0, 4)
            for name, ts in self.marks_ns.items()
        }
        return {
            "intent_id": self.intent_id,
            "from_route": self.from_route,
            "to_route": self.to_route,
            "preserve_view_state": self.preserve_view_state,
            "duration_ms": round(self.duration_ms(), 4) if self.duration_ms() is not None else None,
            "marks_ms": marks_ms,
            "counters": dict(self.counters),
            "tags": dict(self.tags),
        }


def is_trace_enabled() -> bool:
    """回傳追蹤探針目前是否啟用。"""
    return _ENABLED


def enable_trace(*, clear: bool = False) -> None:
    """於程式內啟用追蹤探針（供基準量測與單元測試使用）。"""
    global _ENABLED
    _ENABLED = True
    if clear:
        clear_records()


def disable_trace() -> None:
    """關閉追蹤探針。"""
    global _ENABLED, _ACTIVE_INTENT_ID
    _ENABLED = False
    _ACTIVE_INTENT_ID = None


def clear_records() -> None:
    """清除記憶體中既有追蹤紀錄。"""
    global _ACTIVE_INTENT_ID
    _ACTIVE_INTENT_ID = None
    _RECORDS.clear()
    _COMPLETED_ORDER.clear()


def current_intent_id() -> int | None:
    """回傳目前作用中的切頁意圖編號；未啟用或無作用中意圖時回傳 None。"""
    if not _ENABLED:
        return None
    return _ACTIVE_INTENT_ID


def begin_intent(
    from_route: str,
    to_route: str,
    *,
    preserve_view_state: bool = False,
) -> int | None:
    """開始一次切頁意圖追蹤；關閉時直接回傳 None。"""
    global _INTENT_SEQ, _ACTIVE_INTENT_ID
    if not _ENABLED:
        return None
    _INTENT_SEQ += 1
    intent_id = _INTENT_SEQ
    record = RouteTraceRecord(
        intent_id=intent_id,
        from_route=str(from_route or ""),
        to_route=str(to_route or ""),
        preserve_view_state=bool(preserve_view_state),
        t_start_ns=time.perf_counter_ns(),
    )
    _RECORDS[intent_id] = record
    _ACTIVE_INTENT_ID = intent_id
    return intent_id


def mark(stage: str, *, intent_id: int | None = None, tag: str | None = None) -> None:
    """於當前或指定意圖記錄單調時鐘階段點。"""
    if not _ENABLED:
        return
    target_id = _ACTIVE_INTENT_ID if intent_id is None else intent_id
    if target_id is None:
        return
    record = _RECORDS.get(target_id)
    if record is None:
        return
    now_ns = time.perf_counter_ns()
    if stage not in record.marks_ns:
        record.marks_ns[stage] = now_ns
    if tag is not None:
        record.tags[stage] = str(tag)


def count(metric: str, delta: int = 1, *, intent_id: int | None = None) -> None:
    """累計當前或指定意圖的事件計數器。"""
    if not _ENABLED:
        return
    target_id = _ACTIVE_INTENT_ID if intent_id is None else intent_id
    if target_id is None:
        return
    record = _RECORDS.get(target_id)
    if record is None:
        return
    record.counters[metric] = record.counters.get(metric, 0) + int(delta)


def end_intent(intent_id: int | None = None) -> RouteTraceRecord | None:
    """結束當前或指定切頁意圖並封存紀錄。"""
    global _ACTIVE_INTENT_ID
    if not _ENABLED:
        return None
    target_id = _ACTIVE_INTENT_ID if intent_id is None else intent_id
    if target_id is None:
        return None
    record = _RECORDS.get(target_id)
    if record is None:
        return None
    if record.t_end_ns is None:
        record.t_end_ns = time.perf_counter_ns()
        _COMPLETED_ORDER.append(target_id)
        if len(_COMPLETED_ORDER) > _MAX_RECORDS:
            oldest = _COMPLETED_ORDER.pop(0)
            _RECORDS.pop(oldest, None)
    if _ACTIVE_INTENT_ID == target_id:
        _ACTIVE_INTENT_ID = None
    return record


def get_records() -> list[dict[str, Any]]:
    """依完成順序回傳已封存的追蹤紀錄列表。"""
    return [
        _RECORDS[item_id].to_dict()
        for item_id in _COMPLETED_ORDER
        if item_id in _RECORDS
    ]


def export_json(output_path: str | Path) -> Path:
    """將追蹤紀錄匯出為 UTF-8 JSON 檔。"""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(get_records(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path
