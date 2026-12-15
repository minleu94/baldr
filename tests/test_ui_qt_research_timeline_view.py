from __future__ import annotations

import os
import sys
import time
from dataclasses import replace
from typing import cast

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication, QBoxLayout, QGridLayout, QGroupBox, QLabel

from app_module.dtos.decision_continuity_dtos import (
    ACTION_ACCEPTED,
    DecisionContinuityRevision,
    DecisionIdentity,
)
from app_module.dtos.portfolio_dtos import JournalEntryDTO
from app_module.decision_outcome_journey import DecisionOutcomeJourney
from app_module.research_evidence_comparison_dtos import (
    EvidenceComparisonColumn,
    ResearchEvidenceComparison,
)
from app_module.research_timeline_dtos import ResearchTimelineEntry, ResearchTimelineReadResult
from ui_qt.views.research_timeline_view import ResearchTimelineView

_APPLICATION: QApplication | None = None


def _app() -> QApplication:
    global _APPLICATION
    if _APPLICATION is not None:
        return _APPLICATION
    instance = QApplication.instance()
    _APPLICATION = instance if instance is not None else QApplication(sys.argv)
    return _APPLICATION


@pytest.fixture(autouse=True)
def _keep_qt_application_and_drain_deferred_deletes():
    application = _app()
    existing_windows = set(application.topLevelWidgets())
    yield
    owned_windows = [
        widget for widget in application.topLevelWidgets()
        if widget not in existing_windows
    ]
    for widget in owned_windows:
        shutdown = getattr(widget, "begin_shutdown", None)
        if callable(shutdown):
            shutdown()
        close_request = getattr(widget, "request_close", None)
        if callable(close_request):
            close_request()
        workers = set(getattr(widget, "_workers", ()))
        for name in ("_active_worker", "_refresh_worker"):
            worker = getattr(widget, name, None)
            if worker is not None:
                workers.add(worker)
        journey = getattr(widget, "journey_widget", None)
        if journey is not None:
            workers.update(getattr(journey, "_workers", ()))
            worker = getattr(journey, "_active_worker", None)
            if worker is not None:
                workers.add(worker)
        for worker in workers:
            if worker.isRunning():
                worker.cancel(cooperative=True, wait=False)
                assert worker.wait(5000), "測試結束時 TaskWorker 未能自然停止"
    application.processEvents()
    for widget in owned_windows:
        widget.close()
        widget.deleteLater()
    application.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()


def _entry(kind: str, record_id: str, text: str, *, stock: str = "2330", result_id: str = ""):
    reference = JournalEntryDTO(
        journal_id=record_id,
        portfolio_id="default",
        body=text,
        stock_code=stock,
        created_at="2026-10-19T10:00:00+00:00",
        revision_id=record_id,
    )
    return ResearchTimelineEntry(
        kind=kind,
        record_id=record_id,
        recorded_at="2026-10-19T10:00:00+00:00",
        text=text,
        reference=reference,
        stock_code=stock,
        data_date="2026-10-18",
        source_identity="saved-source-identity",
        result_id=result_id,
        revision_of="prior-note" if kind != "manual" else "",
    )


class _Reader:
    def __init__(
        self,
        result: ResearchTimelineReadResult,
        *,
        search_results: dict[str, ResearchTimelineReadResult] | None = None,
    ):
        self.result = result
        self.search_results = dict(search_results or {})
        self.calls = 0
        self.search_queries: list[str] = []

    def read(self, cancel_callback=None, *, search_query=""):
        self.calls += 1
        self.search_queries.append(search_query)
        if cancel_callback is not None and cancel_callback():
            return ResearchTimelineReadResult((), ("已取消",))
        return self.search_results.get(search_query, self.result)


class _JourneyReader:
    def __init__(self) -> None:
        self.requested_result_ids: list[str] = []

    def build(self, result_id: str, *, query_boundary=None):
        self.requested_result_ids.append(result_id)
        return cast(DecisionOutcomeJourney, object())


def _wait(application: QApplication, predicate, timeout_ms: int = 3000) -> None:
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        application.processEvents()
        if predicate():
            application.processEvents()
            return
        time.sleep(0.01)
    raise AssertionError("timeline UI did not reach the expected state")


def _timeline_idle(view: ResearchTimelineView) -> bool:
    journey = view.journey_widget
    return (
        not view.is_busy()
        and view._active_worker is None
        and (journey is None or journey._active_worker is None)
    )


def test_view_preserves_full_original_and_emits_only_selected_saved_entry():
    application = _app()
    original = "原始保存判斷\n完整第二行，必須原樣保留。"
    report = _entry("report", "report-1", original, result_id="explicit-result")
    manual = _entry("manual", "manual-1", "一般筆記")
    view = ResearchTimelineView(
        _Reader(ResearchTimelineReadResult((report, manual))),
    )
    controls_group = view.findChild(QGroupBox, "researchTimelineSearchControls")
    assert controls_group is not None
    assert controls_group.title() == "查找已保存研究紀錄"
    assert "不依賴今日 Advice 清單" in view.search_hint_label.text()
    assert "完整 result ID" in view.stock_filter.placeholderText()
    entries_heading = view.findChild(QLabel, "researchTimelineEntriesHeading")
    detail_heading = view.findChild(QLabel, "researchTimelineDetailHeading")
    assert entries_heading is not None and entries_heading.text() == "研究紀錄清單"
    assert detail_heading is not None and detail_heading.text() == "所選紀錄與延伸操作"
    assert view.follow_up_content.isHidden()
    assert "展開延伸核對與後續結果" in view.follow_up_toggle.text()
    view.follow_up_toggle.click()
    assert not view.follow_up_content.isHidden()
    assert "收合延伸核對與後續結果" in view.follow_up_toggle.text()
    view.follow_up_toggle.click()
    assert view.follow_up_content.isHidden()
    _wait(application, lambda: view._entries == (report, manual) and _timeline_idle(view))

    assert view.original_text.toPlainText() == original
    assert "來源資料日 2026-10-18" in view.detail_label.text()
    assert "前版 prior-note" in view.detail_label.text()
    assert view.detail_label.toolTip() == "完整來源版本：saved-source-identity"
    assert "已記錄結果 ID" in view.follow_up_journey_status_label.text()
    assert "後續結果待核對" in view.follow_up_journey_status_label.text()
    detail_layout = view.follow_up_summary_card.parentWidget().layout()
    assert detail_layout.indexOf(view.follow_up_summary_card) < detail_layout.indexOf(
        view.findChild(QLabel, "researchTimelineContentHeading")
    )
    source_item = view.entries_table.item(0, 0)
    saved_time_item = view.entries_table.item(0, 2)
    assert source_item is not None and source_item.font().bold()
    assert saved_time_item is not None and saved_time_item.font().bold()
    assert view.open_original_button.isEnabled()
    emitted: list[object] = []
    view.openOriginalRequested.connect(emitted.append)
    view.open_original_button.click()
    assert emitted == [report]

    view.source_filter.setCurrentIndex(view.source_filter.findData("manual"))
    assert view.entries_table.rowCount() == 1
    assert view.original_text.toPlainText() == "一般筆記"
    assert "未提供結果 ID" in view.follow_up_journey_status_label.text()
    assert "狀態未知" in view.follow_up_journey_status_label.text()
    assert not view.open_original_button.isEnabled()
    view.open_original_button.click()
    assert emitted == [report]

    view.source_filter.setCurrentIndex(view.source_filter.findData("all"))
    view.stock_filter.setText("2454")
    assert view.entries_table.rowCount() == 0
    assert "完整已載入的研究紀錄中沒有符合「2454」" in view.status_label.text()
    assert not view.open_original_button.isEnabled()
    view.close()


def test_research_timeline_reflows_search_and_detail_for_narrow_windows():
    application = _app()
    view = ResearchTimelineView(
        _Reader(
            ResearchTimelineReadResult(
                (
                    _entry(
                        "decision",
                        "decision-1",
                        "已納入研究",
                        stock="1569",
                        result_id="rec_example_123",
                    ),
                    _entry("report", "report-1", "長原文摘要" * 30),
                )
            )
        ),
        auto_refresh=False,
    )
    try:
        assert isinstance(view.search_controls_layout, QGridLayout)
        view.resize(390, 760)
        view.show()
        view._apply_responsive_layout()
        application.processEvents()
        assert view.splitter.orientation() == Qt.Orientation.Vertical
        assert view.evidence_actions_layout.direction() == QBoxLayout.TopToBottom
        assert view.entries_table.isColumnHidden(3)
        assert not view.entries_table.verticalHeader().isVisible()
        assert view.entries_table.horizontalScrollBar().maximum() == 0
        assert view.search_controls_layout.getItemPosition(
            view.search_controls_layout.indexOf(view.source_filter)
        ) == (0, 1, 1, 3)
        assert view.search_controls_layout.getItemPosition(
            view.search_controls_layout.indexOf(view.stock_filter)
        ) == (1, 1, 1, 2)
        view.stock_filter.setText("rec_example_123")

        view.resize(900, 700)
        view._apply_responsive_layout()
        application.processEvents()
        assert view.splitter.orientation() == Qt.Orientation.Horizontal
        assert view.entries_table.isColumnHidden(3)
        assert view.entries_table.horizontalScrollBar().maximum() == 0

        view.resize(1280, 900)
        view._apply_responsive_layout()
        application.processEvents()
        assert view.splitter.orientation() == Qt.Orientation.Horizontal
        assert view.evidence_actions_layout.direction() == QBoxLayout.LeftToRight
        assert not view.entries_table.isColumnHidden(3)
        assert view.search_controls_layout.getItemPosition(
            view.search_controls_layout.indexOf(view.source_filter)
        ) == (0, 1, 1, 1)
        assert view.stock_filter.text() == "rec_example_123"
    finally:
        view.close()
        application.processEvents()


def test_historical_decision_can_be_found_by_result_id_after_advice_changes():
    _app()
    revision = DecisionContinuityRevision(
        revision_id="decision-revision-1",
        continuity_event_id="decision-event-1",
        action=ACTION_ACCEPTED,
        entity_type="decision",
        entity_id="decision-entity-1",
        decision_identity=DecisionIdentity(
            result_id="rec_old_recommendation",
            stock_code="1569",
            decision_date="2026-10-28",
            source_snapshot_id="snapshot-1",
        ),
        created_at="2026-10-28T08:00:00+00:00",
    )
    entry = ResearchTimelineEntry(
        kind="decision",
        record_id=revision.revision_id,
        recorded_at=revision.created_at,
        text="已納入研究｜result_id=rec_old_recommendation｜決策日=2026-10-28",
        reference=revision,
        stock_code="1569",
        data_date="",
        source_identity="snapshot-1",
        result_id="rec_old_recommendation",
    )
    result = ResearchTimelineReadResult((entry,))
    reader = _Reader(result)
    view = ResearchTimelineView(reader, auto_refresh=False)
    view._receive(view._generation, result)

    # The Advice cross-page action must find its decision even if Journal was
    # previously narrowed to another source.
    view.source_filter.setCurrentIndex(view.source_filter.findData("manual"))
    assert view.search_result_id("rec_old_recommendation")
    _wait(
        _app(),
        lambda: reader.search_queries[-1:] == ["rec_old_recommendation"]
        and _timeline_idle(view),
    )

    assert view.source_filter.currentData() == "decision"
    assert view.entries_table.rowCount() == 1
    assert view._selected is entry
    assert "result ID rec_old_recommendation" in view.detail_label.text()
    assert "來源 snapshot ID：snapshot-1" in view.original_text.toPlainText()
    assert "完整 Journal 搜尋「rec_old_recommendation」找到 1 筆" in view.status_label.text()
    assert not view.compare_evidence_button.isEnabled()
    assert not view.paper_prerequisites_button.isEnabled()
    view.close()


def test_limited_timeline_searches_complete_history_by_stock_or_result_id():
    application = _app()
    newest = _entry("decision", "newest", "最新決定", stock="2330", result_id="rec_new")
    older = _entry("decision", "older", "舊決定", stock="1569", result_id="rec_old")
    reader = _Reader(
        ResearchTimelineReadResult((newest,), limited=True),
        search_results={
            "1569": ResearchTimelineReadResult((older,)),
            "rec_old": ResearchTimelineReadResult((older,)),
        },
    )
    view = ResearchTimelineView(reader, auto_refresh=False)
    view._receive(view._generation, reader.result)

    assert "搜尋完整 Journal 歷史" in view.status_label.text()
    view.stock_filter.setText("1569")
    _wait(application, lambda: reader.search_queries[-1:] == ["1569"] and _timeline_idle(view))
    assert view._entries == (older,)

    assert view.search_result_id("rec_old")
    _wait(application, lambda: reader.search_queries[-1:] == ["rec_old"] and _timeline_idle(view))
    assert reader.search_queries.count("rec_old") == 1
    assert view.entries_table.rowCount() == 1
    assert view._selected is older
    assert "完整 Journal 搜尋「rec_old」找到 1 筆" in view.status_label.text()
    assert view._full_history_limited is True
    view.close()


def test_exact_advice_history_search_refreshes_an_unlimited_stale_list():
    application = _app()
    cached = _entry("decision", "cached", "目前載入的較新決定", result_id="rec_cached")
    saved = _entry(
        "decision",
        "saved-after-timeline-load",
        "剛保存的納入研究決定",
        stock="1569",
        result_id="rec_saved_after_load",
    )
    reader = _Reader(
        ResearchTimelineReadResult((cached,), limited=False),
        search_results={
            "rec_saved_after_load": ResearchTimelineReadResult((saved,)),
        },
    )
    view = ResearchTimelineView(reader, auto_refresh=False)
    view._receive(view._generation, reader.result)

    assert view._full_history_limited is False
    assert view.entries_table.rowCount() == 1
    assert view.entries_table.item(0, 1).text() == "2330"

    assert view.search_result_id("rec_saved_after_load")
    _wait(
        application,
        lambda: reader.search_queries[-1:] == ["rec_saved_after_load"]
        and _timeline_idle(view),
    )

    assert view.source_filter.currentData() == "decision"
    assert view.stock_filter.text() == "rec_saved_after_load"
    assert view._entries == (saved,)
    assert view.entries_table.rowCount() == 1
    assert view.entries_table.item(0, 1).text() == "1569"
    assert "完整 Journal 搜尋「rec_saved_after_load」找到 1 筆" in view.status_label.text()
    view.close()


def test_clear_exact_query_restores_unlimited_list_and_empty_action_resets_source():
    app = _app()
    saved = _entry("decision", "one", "保存", result_id="rec_one")
    other = _entry("theme", "two", "觀察")
    reader = _Reader(ResearchTimelineReadResult((saved, other)),
                     search_results={"rec_one": ResearchTimelineReadResult((saved,))})
    view = ResearchTimelineView(reader)
    _wait(app, lambda: _timeline_idle(view))
    assert view.search_result_id("rec_one")
    _wait(app, lambda: _timeline_idle(view) and view._entries == (saved,))
    view.stock_filter.clear()
    _wait(app, lambda: _timeline_idle(view) and view._entries == (saved, other))
    assert reader.search_queries[-1] == ""
    view.stock_filter.setText("9999")
    assert view.empty_state_card.action_button.text() == "清除篩選"
    view.empty_state_card.action_button.click()
    _wait(app, lambda: _timeline_idle(view))
    assert view.source_filter.currentData() == "all"
    assert view.entries_table.rowCount() == 2
    view.close()


def test_queued_reads_keep_latest_generation_and_ignore_closed_view(monkeypatch):
    from PySide6.QtCore import QThread

    application = _app()
    stale = _entry("theme", "stale", "舊紀錄")
    current = _entry("report", "current", "最新紀錄")
    reader = _Reader(ResearchTimelineReadResult((stale,)))
    view = ResearchTimelineView(reader, auto_refresh=False)
    received = []
    original = view._receive

    def record(generation, result):
        received.append((generation, QThread.currentThread()))
        original(generation, result)

    monkeypatch.setattr(view, "_receive", record)
    # Finish the read but hold back delivery until another generation is queued.
    view.refresh()
    assert view._active_worker.wait(3000)
    reader.result = ResearchTimelineReadResult((current,))
    view.refresh()
    assert view._active_worker.wait(3000)
    assert received == []
    _wait(application, lambda: not view._workers)
    assert received == [(1, application.thread()), (2, application.thread())]
    assert view._entries == (current,)

    reader.result = ResearchTimelineReadResult((stale,))
    view.refresh()
    assert view._active_worker.wait(3000)
    assert view.request_close()
    _wait(application, lambda: not view._workers)
    assert view._entries == (current,)
    assert view._active_worker is None
    view.close()


def test_late_generation_cannot_replace_newer_timeline_result():
    application = _app()
    current = _entry("theme", "current", "目前原文")
    stale = _entry("report", "stale", "較晚抵達的舊原文")
    view = ResearchTimelineView(_Reader(ResearchTimelineReadResult((current,))))
    _wait(application, lambda: view._entries == (current,) and _timeline_idle(view))
    view._generation += 1
    current_generation = view._generation

    view._receive(current_generation - 1, ResearchTimelineReadResult((stale,)))

    assert view._entries == (current,)
    assert view.original_text.toPlainText() == "目前原文"
    view.close()


def test_exact_forward_identity_is_required_and_unlinked_note_stays_unlinked():
    application = _app()
    entry = _entry("price", "price-1", "價格原文", result_id="")
    journey_reader = _JourneyReader()
    view = ResearchTimelineView(
        _Reader(ResearchTimelineReadResult((entry,))),
        journey_service=journey_reader,
    )
    _wait(application, lambda: view._entries == (entry,) and _timeline_idle(view))

    assert "未連結保存的推薦結果" in view.status_label.text()
    assert view.journey_widget is not None
    assert view.journey_widget.context.result_id == ""
    assert view.journey_widget.context.stock_code == "2330"
    assert view.journey_widget.is_busy() is False
    assert view.journey_widget.continuity_controls is None
    assert view.journey_widget.isHidden()
    assert not view.journey_placeholder.isHidden()
    assert journey_reader.requested_result_ids == []
    view.request_close()
    view.close()


def test_forward_reader_receives_only_the_entry_exact_result_id():
    application = _app()
    entry = _entry("report", "report-2", "保存報告原文", result_id="exact-result-42")
    journey_reader = _JourneyReader()
    view = ResearchTimelineView(
        _Reader(ResearchTimelineReadResult((entry,))),
        journey_service=journey_reader,
    )
    _wait(application, lambda: view._entries == (entry,))
    _wait(application, lambda: journey_reader.requested_result_ids == ["exact-result-42"])
    _wait(application, lambda: _timeline_idle(view))

    assert journey_reader.requested_result_ids == ["exact-result-42"]
    assert view.journey_widget is not None
    assert view.journey_widget.context.result_id == "exact-result-42"
    view.request_close()
    view.close()


def test_auto_refresh_can_be_disabled_and_ready_emits_the_same_read_result():
    _app()
    entry = _entry("manual", "manual-no-auto", "既有原文")
    result = ResearchTimelineReadResult((entry,))
    reader = _Reader(result)
    view = ResearchTimelineView(reader, auto_refresh=False)
    emitted: list[object] = []
    view.resultReady.connect(emitted.append)

    assert reader.calls == 0
    assert view.last_result is None

    view._receive(view._generation, result)

    assert reader.calls == 0
    assert emitted == [result]
    assert emitted[0] is result
    assert view.last_result is result
    view.close()


def test_select_entry_requires_exact_current_object_and_clears_filters():
    _app()
    target = _entry("report", "same-record", "本次保存判斷")
    other = replace(
        _entry("manual", "other-record", "另一筆研究\n第二行保留於原文"),
        recorded_at="2026-10-18T16:30:00+08:00",
    )
    result = ResearchTimelineReadResult((target, other))
    view = ResearchTimelineView(_Reader(result), auto_refresh=False)
    view._receive(view._generation, result)

    equivalent_but_stale_object = replace(target)
    assert equivalent_but_stale_object == target
    assert equivalent_but_stale_object is not target
    assert not view.select_entry(equivalent_but_stale_object)

    view.source_filter.setCurrentIndex(view.source_filter.findData("theme"))
    view.stock_filter.setText("2454")
    assert view.entries_table.rowCount() == 0

    assert view.select_entry(target)
    assert view.source_filter.currentData() == "all"
    assert view.stock_filter.text() == ""
    assert view.entries_table.rowCount() == 2
    assert view.entries_table.group_days == {0: "2026-10-19（台北）", 1: "2026-10-18（台北）"}
    assert view.entries_table.item(1, 3).text() == "另一筆研究"
    assert view._selected is target
    assert view.original_text.toPlainText() == "本次保存判斷"
    origin = view.capture_view_state()
    view.entries_table.setCurrentCell(1, 0)
    assert view.selected_entry is other
    assert view.restore_view_state(origin)
    assert view.selected_entry is target
    assert not view.restore_view_state((equivalent_but_stale_object, 0))
    view.close()


def test_refresh_result_rejects_entry_from_previous_result_even_with_same_id():
    _app()
    old_entry = _entry("report", "same-record", "舊保存判斷")
    first_result = ResearchTimelineReadResult((old_entry,))
    view = ResearchTimelineView(_Reader(first_result), auto_refresh=False)
    view._receive(view._generation, first_result)

    new_entry = _entry("report", "same-record", "新修訂判斷")
    refreshed_result = ResearchTimelineReadResult((new_entry,))
    view._generation += 1
    view._receive(view._generation, refreshed_result)

    assert view.last_result is refreshed_result
    assert view._entries == (new_entry,)
    assert not view.select_entry(old_entry)
    assert view.select_entry(new_entry)
    assert view._selected is new_entry
    assert view.original_text.toPlainText() == "新修訂判斷"
    view.close()


def test_current_error_and_cancel_notify_home_while_preserving_timeline_selection():
    _app()
    entry = _entry("report", "preserved", "仍可查看的原文")
    view = ResearchTimelineView(
        _Reader(ResearchTimelineReadResult((entry,))), auto_refresh=False
    )
    view._receive(view._generation, ResearchTimelineReadResult((entry,)))
    emitted: list[str] = []
    view.readUnavailable.connect(emitted.append)

    view._receive_error(view._generation, "reader unavailable")
    assert emitted == ["讀取失敗；保留原畫面：reader unavailable"]
    assert view.status_label.text() == emitted[-1]
    assert view._entries == (entry,)
    assert view._selected is entry
    assert view.original_text.toPlainText() == "仍可查看的原文"

    view._receive_cancelled(view._generation)
    assert emitted[-1] == "讀取已安全取消；保留目前可用紀錄。"
    assert len(emitted) == 2
    assert view._entries == (entry,)
    assert view._selected is entry
    assert view.original_text.toPlainText() == "仍可查看的原文"
    view.close()


def test_late_error_and_cancel_do_not_notify_home_or_replace_timeline():
    _app()
    entry = _entry("theme", "newer", "較新的原文")
    view = ResearchTimelineView(
        _Reader(ResearchTimelineReadResult((entry,))), auto_refresh=False
    )
    view._receive(view._generation, ResearchTimelineReadResult((entry,)))
    emitted: list[str] = []
    view.readUnavailable.connect(emitted.append)
    stale_generation = view._generation
    view._generation += 1

    view._receive_error(stale_generation, "late error")
    view._receive_cancelled(stale_generation)

    assert emitted == []
    assert view._entries == (entry,)
    assert view._selected is entry
    assert view.original_text.toPlainText() == "較新的原文"
    view.close()


def test_closing_error_and_cancel_do_not_notify_home():
    _app()
    view = ResearchTimelineView(_Reader(ResearchTimelineReadResult(())), auto_refresh=False)
    emitted: list[str] = []
    view.readUnavailable.connect(emitted.append)
    generation = view._generation
    view.request_close()

    view._receive_error(generation, "shutdown error")
    view._receive_cancelled(generation)

    assert emitted == []
    view.close()


def test_manual_entry_can_request_comparison_without_a_saved_result_id():
    _app()
    entry = _entry("manual", "manual-comparison", "手動保存研究", result_id="")
    view = ResearchTimelineView(
        _Reader(ResearchTimelineReadResult((entry,))), auto_refresh=False
    )
    view._receive(view._generation, ResearchTimelineReadResult((entry,)))
    emitted: list[object] = []
    view.compareEvidenceRequested.connect(emitted.append)

    assert view._selected is entry
    assert view.journey_widget is None
    assert view.compare_evidence_button.isEnabled()
    view.follow_up_toggle.click()
    view.compare_evidence_button.click()
    request_revision = view.evidence_comparison_revision
    assert emitted == [entry]
    assert not view.compare_evidence_button.isEnabled()

    comparison = ResearchEvidenceComparison(
        EvidenceComparisonColumn("當時固定證據", "available", (("來源", "筆記"),)),
        EvidenceComparisonColumn("目前可讀資料", "unavailable", (), ("未設定來源",)),
        "2026-10-21T12:00:00+00:00",
    )
    assert view.set_evidence_comparison(
        entry, comparison, expected_revision=request_revision
    )
    assert "對照時間" in view.evidence_comparison_widget.status_label.text()
    assert view.compare_evidence_button.isEnabled()
    view.close()


def test_evidence_comparison_rejects_stale_selection_and_late_close_result():
    _app()
    first = _entry("manual", "manual-first", "第一筆")
    second = _entry("report", "report-second", "第二筆")
    result = ResearchTimelineReadResult((first, second))
    view = ResearchTimelineView(_Reader(result), auto_refresh=False)
    view._receive(view._generation, result)
    view.follow_up_toggle.click()
    view.compare_evidence_button.click()
    assert view._comparison_loading

    assert view.select_entry(second)
    assert not view._comparison_loading
    comparison = ResearchEvidenceComparison(
        EvidenceComparisonColumn("當時固定證據", "available", (("版本", "v1"),)),
        EvidenceComparisonColumn("目前可讀資料", "limited", (), ("缺少行情",)),
        "2026-10-21T12:00:00+00:00",
    )
    assert not view.set_evidence_comparison(first, comparison)
    assert view._selected is second
    assert "對照目前可讀資料" in view.evidence_comparison_widget.status_label.text()

    view.compare_evidence_button.click()
    assert view._comparison_loading
    view.request_close()
    assert not view.set_evidence_comparison(second, comparison)
    assert not view.set_evidence_comparison_error(second, "late error")
    assert not view._comparison_loading
    assert not view.compare_evidence_button.isEnabled()
    view.close()


def test_evidence_comparison_revision_rejects_a_to_b_to_a_response():
    _app()
    first = _entry("manual", "manual-a", "第一筆")
    second = _entry("report", "report-b", "第二筆")
    result = ResearchTimelineReadResult((first, second))
    view = ResearchTimelineView(_Reader(result), auto_refresh=False)
    view._receive(view._generation, result)
    view.follow_up_toggle.click()
    view.compare_evidence_button.click()
    request_revision = view.evidence_comparison_revision

    assert view.select_entry(second)
    assert view.select_entry(first)
    comparison = ResearchEvidenceComparison(
        EvidenceComparisonColumn("當時固定證據", "available", (("版本", "v1"),)),
        EvidenceComparisonColumn("目前可讀資料", "available", (("版本", "v2"),)),
        "2026-10-21T12:00:00+00:00",
    )

    assert view._selected is first
    assert view.evidence_comparison_revision != request_revision
    assert not view.set_evidence_comparison(
        first, comparison, expected_revision=request_revision
    )
    view.close()


def test_refresh_revision_rejects_late_response_when_entry_object_is_preserved():
    application = _app()
    entry = _entry("manual", "manual-refresh", "重新讀取仍是同一原件")
    result = ResearchTimelineReadResult((entry,))
    reader = _Reader(result)
    view = ResearchTimelineView(reader, auto_refresh=False)
    view._receive(view._generation, result)
    view.follow_up_toggle.click()
    view.compare_evidence_button.click()
    request_revision = view.evidence_comparison_revision

    view.refresh()
    view._receive_error(view._generation, "本次刷新失敗")
    _wait(application, lambda: _timeline_idle(view))
    assert view._selected is entry
    comparison = ResearchEvidenceComparison(
        EvidenceComparisonColumn("當時固定證據", "available"),
        EvidenceComparisonColumn("目前可讀資料", "limited"),
        "2026-10-21T12:00:00+00:00",
    )
    assert view.evidence_comparison_revision != request_revision
    assert not view.set_evidence_comparison(
        entry, comparison, expected_revision=request_revision
    )
    view.close()


def test_leaving_timeline_invalidates_response_for_same_selected_entry():
    _app()
    entry = _entry("manual", "manual-leave", "原件仍選取")
    result = ResearchTimelineReadResult((entry,))
    view = ResearchTimelineView(_Reader(result), auto_refresh=False)
    view._receive(view._generation, result)
    view.follow_up_toggle.click()
    view.compare_evidence_button.click()
    revision = view.evidence_comparison_revision
    view.invalidate_evidence_comparison()
    comparison = ResearchEvidenceComparison(
        EvidenceComparisonColumn("原件", "available"),
        EvidenceComparisonColumn("現況", "unavailable"), "now",
    )
    assert view.selected_entry is entry
    assert not view.set_evidence_comparison(entry, comparison, expected_revision=revision)
    assert not view._comparison_loading
    assert view.compare_evidence_button.isEnabled()
    view.close()


def test_date_grouped_timeline_paint_event_renders_without_error():
    application = _app()
    entry = _entry("manual", "manual-paint", "繪製日期分組與摘要列")
    result = ResearchTimelineReadResult((entry,))
    view = ResearchTimelineView(_Reader(result), auto_refresh=False)
    view.resize(900, 600)
    view.show()
    view._receive(view._generation, result)
    application.processEvents()
    pixmap = view.entries_table.viewport().grab()
    assert not pixmap.isNull()
    view.close()
