"""V2 正常 Qt view 對真實 257 列 bundle、F07 gate 與收藏回復的覆蓋。"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from typing import cast

import pytest

_REPO = next(
    path for path in Path(__file__).resolve().parents
    if (path / "tests").is_dir() and (path / "app_module").is_dir()
)
for _import_path in (str(_REPO), str(_REPO / "tests")):
    if _import_path not in sys.path:
        sys.path.insert(0, _import_path)

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QWidget,
)
import app_module.daily_market_technical_official_disposition_composite_bookmark_v2 as bookmark_v2
import app_module.daily_market_technical_official_disposition_query_reader_v1 as query_reader
from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
    DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
)
from app_module.daily_market_technical_official_disposition_composite_query_v2 import (
    DailyMarketTechnicalOfficialDispositionCompositeQueryV2,
    DailyMarketTechnicalOfficialDispositionCompositeQueryPageV2,
    DailyMarketTechnicalOfficialDispositionCompositeSortClauseV2,
    DailyMarketTechnicalOfficialDispositionCompositeVerifiedQueryResultV2,
    execute_composite_query_v2,
)
from app_module.daily_market_technical_official_disposition_composite_query_v1 import (
    DailyMarketTechnicalOfficialDispositionCompositeQueryV1,
)
from app_module.daily_market_technical_universe_projection_group_session_v3 import (
    DailyMarketTechnicalUniverseProjectionGroupSessionV3,
)
from test_daily_market_technical_official_disposition_bundle_v1 import (
    _BundleFixture,
    _tree_signature,
)
from ui_qt.views.daily_market_technical_official_disposition_composite_view_v2 import (
    DailyMarketTechnicalOfficialDispositionCompositeViewV2,
    _ConditionsV2,
    _SourceChoiceV2,
    _execute_fresh_query_v2,
)
from ui_qt.views.unified_screener_workspace import UnifiedScreenerWorkspace
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
from ui_qt.main import MainWindow, _drain_qt_deferred_deletes


pytest_plugins = (
    "test_daily_market_technical_official_disposition_composite_reader_v1",
    "test_daily_market_technical_official_disposition_composite_query_v2",
)


@pytest.fixture(scope="module")
def app() -> QApplication:
    instance = cast(QApplication | None, QApplication.instance())
    if instance is None:
        instance = QApplication([])
    return instance


def _wait_for_settled(
    app: QApplication,
    events: list[tuple[str, bool]],
    previous_count: int,
    *,
    timeout_seconds: float = 600.0,
) -> tuple[str, bool]:
    deadline = time.monotonic() + timeout_seconds
    while len(events) <= previous_count:
        app.processEvents()
        if time.monotonic() >= deadline:
            raise AssertionError("複合研究 V2 View 背景工作逾時")
        time.sleep(0.005)
    app.processEvents()
    return events[previous_count]


def _close_view_and_wait_for_native_workers(
    app: QApplication,
    view: DailyMarketTechnicalOfficialDispositionCompositeViewV2,
) -> None:
    view.begin_shutdown()
    deadline = time.monotonic() + 600.0
    while view.active_worker is not None or view._has_running_worker():
        app.processEvents()
        if time.monotonic() >= deadline:
            raise AssertionError("複合研究 V2 View worker 未在期限內到達原生終態")
        time.sleep(0.005)
    app.processEvents()
    assert view.active_worker is None
    assert not view._has_running_worker()
    assert not view._live_workers
    view.close()
    app.processEvents()
    assert not view.isVisible()
    _drain_qt_deferred_deletes(app, (view,))


def _assert_source_trees_unchanged(bundle_fixture: _BundleFixture) -> None:
    assert bundle_fixture.original_signatures == tuple(
        (path, _tree_signature(Path(path)))
        for path, _signature in bundle_fixture.original_signatures
    )


def _open_selected_bundle(
    app: QApplication,
    view: DailyMarketTechnicalOfficialDispositionCompositeViewV2,
    events: list[tuple[str, bool]],
) -> None:
    previous = len(events)
    view.refresh_catalog()
    kind, succeeded = _wait_for_settled(app, events, previous)
    assert kind == "盤點已保存來源清單" and succeeded
    assert view.catalog_list.count() == 1
    view.catalog_list.setCurrentRow(0)
    app.processEvents()
    previous = len(events)
    view.open_selected_candidate()
    kind, succeeded = _wait_for_settled(app, events, previous)
    assert kind == "精確核驗並執行 V2 全域複合查詢" and succeeded


def test_v2_real_result_opens_and_returns_to_exact_stock_origin(
    app: QApplication, bundle_fixture: _BundleFixture,
) -> None:
    view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(bundle_fixture.bundle_root)
    events: list[tuple[str, bool]] = []
    view.operationSettled.connect(lambda kind, success: events.append((kind, success)))
    tabs = QTabWidget()
    tabs.addTab(QWidget(), "其他")
    tabs.addTab(view, "股價條件")
    opened: list[object] = []
    host = SimpleNamespace(
        technical_official_composite_price_research_view=view,
        _shutdown_close_requested=False,
        _open_stock_research_context=opened.append,
        recommendation_view=SimpleNamespace(result_source_tabs=tabs),
        _select_main_workspace=lambda _name: None,
        statusBar=lambda: SimpleNamespace(showMessage=lambda _message: None),
    )
    view.stockResearchRequested.connect(lambda origin: MainWindow._open_composite_price_stock_research(host, origin))
    try:
        _open_selected_bundle(app, view, events)
        deadline = time.monotonic() + 30.0
        while not view._can_start() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        assert view._can_start()
        page = view.current_page
        assert page is not None and len(page.rows) >= 2
        assert view.select_stock_code(page.rows[0].stock_code)
        origin = view.create_stock_research_origin()
        assert origin is not None
        view.open_stock_research_button.click()
        assert len(opened) == 1
        context = opened[0]
        assert context.stock_code == origin.stock_code
        assert context.source_snapshot_hash == origin.selection_identity_sha256
        assert context.decision_date == "" and context.data_date == ""
        assert f"股價條件選股決策日 {view.screener_workflow_snapshot().result_version.decision_date}" in context.source_label
        assert "個股行情另讀" in context.source_label
        tabs.setCurrentIndex(0)
        assert MainWindow._return_to_composite_price_stock_research(host, context)
        assert tabs.currentWidget() is view
        assert view.select_stock_code(page.rows[1].stock_code)
        assert not view.restore_stock_research_origin(origin)
        assert not MainWindow._return_to_composite_price_stock_research(host, context)
        assert len(opened) == 1
    finally:
        _close_view_and_wait_for_native_workers(app, view)
        tabs.close()


def test_v2_workflow_snapshot_keeps_new_candidate_separate_from_old_verified_result(
    app: QApplication,
    bundle_fixture: _BundleFixture,
    tmp_path: Path,
) -> None:
    view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(bundle_fixture.bundle_root)
    events: list[tuple[str, bool]] = []
    view.operationSettled.connect(lambda kind, success: events.append((kind, success)))
    try:
        assert view.results_stack.isHidden()
        assert not view.empty_results_hint.isHidden()
        assert view.screener_workflow_target("results") is view.empty_results_hint
        _open_selected_bundle(app, view, events)
        old_result = view.current_result
        old_page = view.current_page
        assert old_result is not None
        assert old_page is not None
        assert "候選資訊" in view.catalog_list.currentItem().text()
        assert "尚未核驗" not in view.catalog_list.currentItem().text()
        assert view.results_stack.isHidden() is (not bool(old_page.rows))
        assert view.empty_results_hint.isHidden() is bool(old_page.rows)
        assert view.empty_page_spacer.isHidden() is bool(old_page.rows)
        assert view.screener_workflow_target("results") is (
            view.results_table if old_page.rows else view.empty_results_hint
        )
        old_baseline = view._workflow_input_baseline
        assert old_baseline is not None
        assert old_baseline.query_identity_sha256 == old_result.query.query_identity_sha256
        assert old_baseline.conditions == view._read_conditions()
        assert old_baseline.page_size == old_page.page_size
        assert view.screener_workflow_snapshot().conditions_changed is False

        def assert_dirty_after_change(change, restore) -> None:
            view._workflow_conditions_dirty = False
            change()
            assert view.screener_workflow_snapshot().conditions_changed is True
            restore()
            view._workflow_conditions_dirty = False

        tracked_checkboxes = (
            *view.scope_checks.values(),
            *(check for group in view.rule_state_checks.values() for check in group.values()),
            *view.ma_state_checks.values(),
            *view.kdj_state_checks.values(),
            *view.market_checks.values(),
            *view.disposal_checks.values(),
            view.market_enabled,
            view.disposal_enabled,
            view.stock_filter_enabled,
            view.price_min_inclusive,
            view.price_max_inclusive,
        )
        for checkbox in tracked_checkboxes:
            assert isinstance(checkbox, QCheckBox)
            previous = checkbox.isChecked()
            assert_dirty_after_change(
                lambda control=checkbox, value=previous: control.setChecked(not value),
                lambda control=checkbox, value=previous: control.setChecked(value),
            )
        tracked_edits = (
            view.stock_code_input,
            view.bandwidth_min_input,
            view.bandwidth_max_input,
            view.atr14_min_input,
            view.atr14_max_input,
            view.price_min_input,
            view.price_max_input,
        )
        for edit in tracked_edits:
            assert isinstance(edit, QLineEdit)
            previous = edit.text()
            assert_dirty_after_change(
                lambda control=edit, value=previous: control.setText(value + "x"),
                lambda control=edit, value=previous: control.setText(value),
            )
        tracked_combos = (
            view.technical_combine_box,
            view.combine_box,
            view.unknown_box,
            view.unknown_price_box,
            view.sort_field_box,
            view.sort_direction_box,
        )
        for combo in tracked_combos:
            assert isinstance(combo, QComboBox)
            previous = combo.currentIndex()
            alternate = (previous + 1) % combo.count()
            assert_dirty_after_change(
                lambda control=combo, value=alternate: control.setCurrentIndex(value),
                lambda control=combo, value=previous: control.setCurrentIndex(value),
            )
        page_size = view.page_size_box.value()
        page_size_alternate = page_size + 1 if page_size < view.page_size_box.maximum() else page_size - 1
        assert isinstance(view.page_size_box, QSpinBox)
        assert_dirty_after_change(
            lambda: view.page_size_box.setValue(page_size_alternate),
            lambda: view.page_size_box.setValue(page_size),
        )

        view.price_min_input.setText("not-a-decimal")
        changed_snapshot = view.screener_workflow_snapshot()
        assert changed_snapshot.conditions_changed is True
        assert changed_snapshot.query_state == "needs_query"
        original_entry = view._catalog_entries[0]
        metadata = original_entry.metadata
        assert metadata is not None
        alternate_metadata = replace(metadata, manifest_sha256="a" * 64)
        view._catalog_entries = (replace(original_entry, metadata=alternate_metadata),)

        snapshot = view.screener_workflow_snapshot()
        assert snapshot.workflow_mode == "configure_then_verify_query"
        expected_state = (
            "verified" if old_result.result_status == "complete"
            and old_result.official_source_coverage_status == "complete" else "degraded"
        )
        assert snapshot.source_state == expected_state
        assert snapshot.result_version is not None
        assert snapshot.selected_version is not None
        assert snapshot.result_version.identity != snapshot.selected_version.identity
        assert snapshot.result_version.decision_date == old_result.query.base_query.f17_query.decision_date.isoformat()
        assert snapshot.query_state == "needs_query"
        assert snapshot.results_summary == (
            f"通過篩選：{old_result.visible_count} 檔；依當次未知政策，結果可能含無法判定的股票。最終五態分布可在來源結果查看。"
        )
        view._worker_kind = "精確核驗並執行 V2 全域複合查詢"
        view._workflow_query_operation_active = True
        view._busy_token = 777
        view._revision = 778
        view._task_cancelled(777)
        after_cancel = view.screener_workflow_snapshot()
        assert after_cancel.source_state == expected_state
        assert after_cancel.query_state == "cancelled"
        assert after_cancel.result_version == snapshot.result_version
        assert after_cancel.conditions_changed is True
        assert view._workflow_input_baseline is old_baseline
        assert view.current_result is old_result
        view._workflow_query_operation_active = True
        view._busy_token = 779
        view._revision = 780
        view._task_error(779, "synthetic_query_error")
        after_failure = view.screener_workflow_snapshot()
        assert after_failure.source_state == expected_state
        assert after_failure.query_state == "failed"
        assert after_failure.result_version == snapshot.result_version
        assert after_failure.conditions_changed is True
        assert view._workflow_input_baseline is old_baseline
        assert view.current_result is old_result
        view._workflow_query_outcome = "complete"
        assert view._source is not None
        view._record_workflow_input_baseline(
            query_identity_sha256=old_result.query.query_identity_sha256,
            page_size=old_page.page_size,
            source=view._source,
        )
        malformed_baseline_snapshot = view.screener_workflow_snapshot()
        assert view.current_result is old_result
        assert view._workflow_input_baseline is None
        assert malformed_baseline_snapshot.conditions_changed is None
        assert malformed_baseline_snapshot.query_state == "unknown"
        switched_root = tmp_path / "different-source-root"
        switched_root.mkdir()
        assert view.set_bundle_output_root(switched_root)
        switched_snapshot = view.screener_workflow_snapshot()
        assert view._workflow_input_baseline is None
        assert switched_snapshot.conditions_changed is None
        assert switched_snapshot.result_version is None
        assert view.current_result is None
    finally:
        _close_view_and_wait_for_native_workers(app, view)


def test_v2_workflow_allows_condition_setup_before_verification_and_open_never_queries(
    app: QApplication,
    bundle_fixture: _BundleFixture,
) -> None:
    view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(bundle_fixture.bundle_root)
    view.show()
    app.processEvents()
    try:
        UnifiedScreenerWorkspace._adapt_source_preparation(view)
        source_disclosure = view.findChild(
            CollapsibleSectionPanel, "screenerSourcePreparationDisclosure"
        )
        conditions_disclosure = view.findChild(
            CollapsibleSectionPanel, "screenerAdvancedConditionsDisclosure"
        )
        assert source_disclosure is not None and source_disclosure.is_collapsed()
        assert conditions_disclosure is not None and conditions_disclosure.is_collapsed()
        snapshot = view.screener_workflow_snapshot()
        assert snapshot.workflow_mode == "configure_then_verify_query"
        assert snapshot.source_state == "unknown"
        assert snapshot.selected_version is None
        assert snapshot.result_version is None
        assert snapshot.conditions_changed is None
        assert snapshot.query_state == "not_ready"
        view.price_min_input.setText("10.25")
        assert view.screener_workflow_target("conditions") is view.price_min_input
        assert view.screener_workflow_open("source")
        assert not source_disclosure.is_collapsed()
        assert view.screener_workflow_open("conditions")
        assert not conditions_disclosure.is_collapsed()
        assert view.price_min_input.text() == "10.25"
        assert view._source is None
        assert view.current_result is None
        assert view.active_worker is None
        assert not view.screener_workflow_execute()
        assert view.active_worker is None
    finally:
        _close_view_and_wait_for_native_workers(app, view)


def test_v2_unsupported_saved_multisort_is_rejected_before_any_view_state_changes(
    app: QApplication,
    exact_query,
    projection_group_session_v3,
) -> None:
    group = projection_group_session_v3
    base = DailyMarketTechnicalOfficialDispositionCompositeQueryV1.create(
        exact_query, projection_group_session_identity_sha256=group.identity_sha256,
    )
    query = DailyMarketTechnicalOfficialDispositionCompositeQueryV2.create(
        base,
        sort_clauses=(
            DailyMarketTechnicalOfficialDispositionCompositeSortClauseV2("price.close_price", "asc"),
            DailyMarketTechnicalOfficialDispositionCompositeSortClauseV2("decision_date", "asc"),
        ),
    )
    result = execute_composite_query_v2(query, group)
    page = result.read_page(0, 1)
    bookmark = bookmark_v2.DailyMarketTechnicalOfficialDispositionCompositeBookmarkV2.create_from_real_row_context(
        result, page, page.rows[0].stock_code,
    )
    envelope = DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2.create(bookmark)
    view = DailyMarketTechnicalOfficialDispositionCompositeViewV2()
    try:
        before = (view.current_result, view.current_page, view._source)
        assert view.restore_bookmark(envelope) is False
        assert "sort_not_supported" in view.status_label.text()
        assert (view.current_result, view.current_page, view._source) == before
        assert view.active_worker is None and not view._has_running_worker()
    finally:
        _close_view_and_wait_for_native_workers(app, view)


def test_v2_price_controls_are_decimal_and_separate_from_four_group_unknown_policy(
    app: QApplication,
) -> None:
    view = DailyMarketTechnicalOfficialDispositionCompositeViewV2()
    try:
        view.price_min_input.setText("10.125")
        view.price_max_input.setText("20.250")
        view.price_min_inclusive.setChecked(False)
        view.price_max_inclusive.setChecked(True)
        view.unknown_price_box.setCurrentIndex(view.unknown_price_box.findData("exclude"))
        view.ma_state_checks["match"].setChecked(True)
        view.kdj_state_checks["match"].setChecked(True)
        view.combine_box.setCurrentIndex(view.combine_box.findData("OR"))
        view.unknown_box.setCurrentIndex(view.unknown_box.findData("only"))

        conditions = view._read_conditions()
        assert type(conditions) is _ConditionsV2
        assert conditions.min_close_price == Decimal("10.125")
        assert conditions.max_close_price == Decimal("20.250")
        assert conditions.min_inclusive is False
        assert conditions.max_inclusive is True
        assert conditions.unknown_price_policy == "exclude"
        assert conditions.condition_combine_mode == "OR"
        assert conditions.unknown_policy == "only"

        view.price_min_input.setText("20")
        view.price_max_input.setText("10")
        with pytest.raises(ValueError, match="price_range_invalid"):
            _execute_fresh_query_v2(
                _SourceChoiceV2("C:/unused", "0" * 64, "0" * 64),
                view._read_conditions(),
                page_size=1,
                cancel_callback=lambda: False,
            )
    finally:
        _close_view_and_wait_for_native_workers(app, view)


def test_v2_query_actions_have_primary_hierarchy_and_reflow_without_stretching(
    app: QApplication,
) -> None:
    view = DailyMarketTechnicalOfficialDispositionCompositeViewV2()
    try:
        view.resize(1200, 800)
        view.show()
        app.processEvents()

        assert view.query_action_layout.direction() == QBoxLayout.Direction.LeftToRight
        assert view.apply_query_button.property("variant") == "primary"
        assert view.clear_filters_button.property("variant") == "ghost"
        assert view.cancel_button.property("variant") == "secondary"
        assert all(
            button.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Fixed
            and button.width() <= 280
            for button in (
                view.apply_query_button,
                view.clear_filters_button,
                view.cancel_button,
            )
        )
        assert view.apply_query_button.geometry().left() <= 20

        view.resize(390, 800)
        app.processEvents()
        assert view.query_action_layout.direction() == QBoxLayout.Direction.TopToBottom
        action_bounds = view.query_action_layout.geometry()
        assert all(
            button.geometry().right() <= action_bounds.right()
            for button in (
                view.apply_query_button,
                view.clear_filters_button,
                view.cancel_button,
            )
        )
    finally:
        _close_view_and_wait_for_native_workers(app, view)


def test_v2_view_runs_real_two_parent_257_cohort_f07_sort_pages_and_restores_bookmark(
    app: QApplication,
    bundle_fixture: _BundleFixture,
) -> None:
    view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(bundle_fixture.bundle_root)
    view.resize(900, 900)
    view.show()
    app.processEvents()
    events: list[tuple[str, bool]] = []
    view.operationSettled.connect(lambda kind, success: events.append((kind, success)))
    captured: list[object] = []
    view.bookmarkPrepared.connect(captured.append)
    try:
        assert view.bundle_output_root == bundle_fixture.bundle_root
        disclosure_text = " ".join(label.text() for label in view.findChildren(QLabel))
        assert "官方資料可得時間未知" in disclosure_text
        assert "研究用途" in disclosure_text
        view.page_size_box.setValue(256)
        for scope, check in view.scope_checks.items():
            check.setChecked(scope == "included_processed")
        _open_selected_bundle(app, view, events)

        baseline = view.current_result
        baseline_page = view.current_page
        group = view._projection_group_session
        assert type(baseline) is DailyMarketTechnicalOfficialDispositionCompositeVerifiedQueryResultV2
        assert type(baseline_page) is DailyMarketTechnicalOfficialDispositionCompositeQueryPageV2
        assert type(group) is DailyMarketTechnicalUniverseProjectionGroupSessionV3
        assert group.parent_segment_indexes == (0, 1)
        assert len(group.price_facts) == len(bundle_fixture.included_codes) == 257
        population = baseline.counts.base_f17_counts.population
        assert (
            population.declared_count,
            population.included_count,
            population.processed_count,
            population.excluded_count,
            population.pending_count,
        ) == (258, 257, 257, 1, 0)
        assert baseline.visible_count == 257
        assert baseline_page.page_size == 256 and baseline_page.page_count == 2
        assert tuple(row.stock_code for row in baseline_page.rows) == bundle_fixture.included_codes[:256]

        known_prices = tuple(
            (fact.close_price, fact.stock_code)
            for fact in group.price_facts
            if fact.status == "known" and fact.close_price is not None
        )
        assert len(known_prices) >= 2
        expected_order = tuple(
            stock_code
            for _price, stock_code in sorted(known_prices, key=lambda item: (item[0], item[1]))
        )
        view.price_min_input.setText(str(min(price for price, _code in known_prices)))
        view.price_max_input.setText(str(max(price for price, _code in known_prices)))
        view.price_min_inclusive.setChecked(True)
        view.price_max_inclusive.setChecked(True)
        view.unknown_price_box.setCurrentIndex(view.unknown_price_box.findData("exclude"))
        view.sort_field_box.setCurrentIndex(view.sort_field_box.findData("price.close_price"))
        view.sort_direction_box.setCurrentIndex(view.sort_direction_box.findData("asc"))
        view.page_size_box.setValue(max(1, min(256, len(expected_order) // 2)))

        previous = len(events)
        view.apply_filters()
        kind, succeeded = _wait_for_settled(app, events, previous)
        assert kind == "精確核驗並執行 V2 全域複合查詢" and succeeded
        result = view.current_result
        page0 = view.current_page
        assert result is not None and page0 is not None
        assert result.query.min_close_price == min(price for price, _code in known_prices)
        assert result.query.max_close_price == max(price for price, _code in known_prices)
        assert result.query.min_inclusive is True and result.query.max_inclusive is True
        assert result.query.unknown_price_policy == "exclude"
        assert result.query.sort_clauses[0].field == "price.close_price"
        assert result.ordered_stock_codes == expected_order
        assert result.visible_count == len(expected_order)
        assert page0.page_index == 0 and page0.page_count >= 2
        assert tuple(row.stock_code for row in page0.rows) == expected_order[:page0.page_size]
        assert f"通過篩選 {result.visible_count} 檔" in view.counts_label.text()
        assert "可得時間未知" in view.counts_label.text()
        assert view.counts_details.is_collapsed()
        assert "四群原複合結果" in view.counts_details_label.text()
        assert "F07 價格列" in view.counts_details_label.text()
        assert "最終複合結果" in view.counts_details_label.text()
        assert "通過篩選" in view.page_label.text()

        first_code = page0.rows[0].stock_code
        assert view.select_stock_code(first_code)
        view.add_comparison_button.click()
        assert tuple(item.selection.stock_code for item in view._basket) == (first_code,)

        page_size = page0.page_size
        second_index = 1
        second_expected_code = expected_order[second_index * page_size]
        previous = len(events)
        view.navigate_page(second_index)
        kind, succeeded = _wait_for_settled(app, events, previous)
        assert kind == "讀取 V2 全域排序結果的指定頁" and succeeded
        page1 = view.current_page
        assert page1 is not None and page1.page_index == second_index
        assert page1._result is result
        assert page1.rows[0].stock_code == second_expected_code
        assert view.select_stock_code(second_expected_code)
        view.add_comparison_button.click()
        assert tuple(item.selection.stock_code for item in view._basket) == (
            first_code,
            second_expected_code,
        )
        assert view.compare_button.isEnabled()

        view.detail_button.click()
        app.processEvents()
        assert view.results_stack.currentIndex() == 1
        assert "四群結果 AND 價格閘門" in view.detail_text.toPlainText()
        view.back_button.click()
        app.processEvents()
        assert view.results_stack.currentIndex() == 0
        assert view.current_result is result
        assert view.current_page is page1
        assert view._selected_row is not None
        assert view._selected_row.stock_code == second_expected_code

        view.page_scroll.verticalScrollBar().setValue(
            min(41, view.page_scroll.verticalScrollBar().maximum())
        )
        saved_scroll = view.page_scroll.verticalScrollBar().value()
        saved_query_json = result.query.to_json()
        saved_pins = result.source_pins
        saved_basket = tuple(item.selection.stock_code for item in view._basket)
        view.prepare_bookmark()
        assert len(captured) == 1
        envelope = captured[0]
        assert type(envelope) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2
        bookmark = bookmark_v2.DailyMarketTechnicalOfficialDispositionCompositeBookmarkV2.from_json(
            envelope.bookmark_json
        )
        assert bookmark.query_json == saved_query_json
        assert bookmark.source_pins == saved_pins
        assert bookmark.basket_stock_codes == saved_basket
        assert bookmark.scroll_position == saved_scroll

        previous = len(events)
        assert view.restore_bookmark(envelope)
        kind, succeeded = _wait_for_settled(app, events, previous)
        assert kind == "saved pins fresh exact 重開 V2 複合收藏" and succeeded
        restored = view.current_result
        restored_page = view.current_page
        assert restored is not None and restored_page is not None
        assert restored.query.to_json() == saved_query_json
        restored_workflow = view.screener_workflow_snapshot()
        assert restored_workflow.conditions_changed is False
        assert restored_workflow.query_state == "complete"
        assert view._workflow_input_baseline is not None
        assert view._workflow_input_baseline.query_identity_sha256 == restored.query.query_identity_sha256
        assert restored.source_pins == saved_pins
        assert restored_page.page_index == second_index
        assert view._selected_row is not None
        assert view._selected_row.stock_code == second_expected_code
        assert tuple(item.selection.stock_code for item in view._basket) == saved_basket
        assert view.page_scroll.verticalScrollBar().value() == saved_scroll
        assert view.price_min_input.text() == str(bookmark.query.min_close_price)
        assert view.price_max_input.text() == str(bookmark.query.max_close_price)
        _assert_source_trees_unchanged(bundle_fixture)
    finally:
        _close_view_and_wait_for_native_workers(app, view)


def test_v2_execution_honors_early_cancel_and_rejects_poisoned_real_group(
    app: QApplication,
    bundle_fixture: _BundleFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(bundle_fixture.bundle_root)
    try:
        source = _SourceChoiceV2(
            str(bundle_fixture.bundle_root),
            bundle_fixture.reference.bundle_identity_sha256,
            bundle_fixture.reference.manifest_sha256,
        )
        conditions = view._read_conditions()
        with pytest.raises(ValueError, match="cancelled"):
            _execute_fresh_query_v2(
                source,
                conditions,
                page_size=1,
                cancel_callback=lambda: True,
            )

        group = query_reader.open_daily_market_technical_official_disposition_bundle_projection_group_session_v3(
            bundle_output_root=source.output_root,
            bundle_identity_sha256=source.bundle_identity_sha256,
            expected_manifest_sha256=source.manifest_sha256,
            row_scope_filter=conditions.row_scope_filter,
            rule_state_filters=conditions.rule_state_filters,
            combine_mode=conditions.technical_combine_mode,
            market_assignment_states=conditions.market_assignment_states,
            official_disposal_states=conditions.official_disposal_states,
            outer_stock_filter_mode=conditions.outer_stock_filter_mode,
            outer_stock_codes=conditions.outer_stock_codes,
            sort_clauses=(),
        )
        group._require_active().group._failed = True
        monkeypatch.setattr(
            "ui_qt.views.daily_market_technical_official_disposition_composite_view_v2.open_daily_market_technical_official_disposition_bundle_projection_group_session_v3",
            lambda **_kwargs: group,
        )
        with pytest.raises(ValueError, match="poisoned|not_reader_issued"):
            _execute_fresh_query_v2(
                source,
                conditions,
                page_size=1,
                cancel_callback=None,
            )
    finally:
        _close_view_and_wait_for_native_workers(app, view)


def test_v2_brand_new_view_waits_for_scroll_range_before_settling_restore(
    app: QApplication,
    bundle_fixture: _BundleFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(bundle_fixture.bundle_root)
    source_view.resize(720, 360)
    source_view.show()
    app.processEvents()
    source_events: list[tuple[str, bool]] = []
    source_view.operationSettled.connect(
        lambda kind, success: source_events.append((kind, success))
    )
    captured: list[object] = []
    source_view.bookmarkPrepared.connect(captured.append)
    try:
        _open_selected_bundle(app, source_view, source_events)
        page = source_view.current_page
        assert page is not None and page.rows
        assert source_view.select_stock_code(page.rows[0].stock_code)
        scrollbar = source_view.page_scroll.verticalScrollBar()
        assert scrollbar.maximum() > 0
        saved_scroll = min(41, scrollbar.maximum())
        assert saved_scroll > 0
        scrollbar.setValue(saved_scroll)
        source_view.prepare_bookmark()
        assert len(captured) == 1
        envelope = captured[0]
        assert type(envelope) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2
        bookmark = bookmark_v2.DailyMarketTechnicalOfficialDispositionCompositeBookmarkV2.from_json(
            envelope.bookmark_json
        )
        assert bookmark.scroll_position == saved_scroll
    finally:
        _close_view_and_wait_for_native_workers(app, source_view)

    restored_view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(bundle_fixture.bundle_root)
    restored_view.resize(720, 360)
    restored_view.show()
    app.processEvents()
    restored_events: list[tuple[str, bool]] = []
    restored_view.operationSettled.connect(
        lambda kind, success: restored_events.append((kind, success))
    )
    original_metrics = restored_view._restore_scroll_layout_metrics_v2
    metric_reads = 0

    def delayed_initial_range() -> tuple[int, int, int]:
        nonlocal metric_reads
        metric_reads += 1
        minimum, maximum, current = original_metrics()
        if metric_reads <= 2:
            return minimum, min(maximum, saved_scroll - 1), current
        return minimum, maximum, current

    monkeypatch.setattr(restored_view, "_restore_scroll_layout_metrics_v2", delayed_initial_range)
    try:
        previous = len(restored_events)
        assert restored_view.restore_bookmark(envelope)
        kind, succeeded = _wait_for_settled(app, restored_events, previous)
        assert kind == "saved pins fresh exact 重開 V2 複合收藏"
        assert succeeded
        assert metric_reads >= 4
        assert restored_view.page_scroll.verticalScrollBar().value() == saved_scroll
        assert not restored_view._has_running_worker()
    finally:
        _close_view_and_wait_for_native_workers(app, restored_view)
