"""UI 本機追蹤探針（ui_qt/perf_trace.py）單元測試。"""

from __future__ import annotations

import json
from pathlib import Path

from ui_qt import perf_trace


def test_perf_trace_disabled_is_noop() -> None:
    perf_trace.disable_trace()
    perf_trace.clear_records()
    assert perf_trace.is_trace_enabled() is False
    intent_id = perf_trace.begin_intent("overview", "lists")
    assert intent_id is None
    assert perf_trace.current_intent_id() is None
    perf_trace.mark("workspace_switched")
    perf_trace.count("sync_rows_calls")
    assert perf_trace.end_intent(intent_id) is None
    assert perf_trace.get_records() == []


def test_perf_trace_records_marks_counters_and_exports_json(tmp_path: Path) -> None:
    perf_trace.enable_trace(clear=True)
    try:
        intent_id = perf_trace.begin_intent("market", "themes", preserve_view_state=False)
        assert intent_id is not None
        assert perf_trace.current_intent_id() == intent_id
        perf_trace.mark("route_resolved", intent_id=intent_id, tag="market_explore")
        perf_trace.count("market_workspace_tab_dispatch")
        perf_trace.count("sync_rows_calls", 2)
        record = perf_trace.end_intent(intent_id)
        assert record is not None
        assert record.duration_ms() is not None
        assert record.duration_ms() >= 0.0
        assert perf_trace.current_intent_id() is None

        records = perf_trace.get_records()
        assert len(records) == 1
        item = records[0]
        assert item["from_route"] == "market"
        assert item["to_route"] == "themes"
        assert item["counters"]["market_workspace_tab_dispatch"] == 1
        assert item["counters"]["sync_rows_calls"] == 2
        assert item["tags"]["route_resolved"] == "market_explore"

        out_path = perf_trace.export_json(tmp_path / "trace.json")
        loaded = json.loads(out_path.read_text(encoding="utf-8"))
        assert len(loaded) == 1
        assert loaded[0]["to_route"] == "themes"
    finally:
        perf_trace.disable_trace()
        perf_trace.clear_records()
