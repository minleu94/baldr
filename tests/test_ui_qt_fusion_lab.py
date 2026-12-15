from __future__ import annotations

import os
import sys
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton

from app_module.storage_overview import StorageArtifact, StorageOverview
from tests.test_ui_qt_backtest_product_layout import _layout, qt_driver
from tests.test_ui_qt_update_view_workbench import FakeUpdateService, _TestableUpdateView
from ui_qt.views.runtime_view import RuntimeView
from ui_qt.views.storage_overview_view import StorageOverviewView
from ui_qt.views.strategy_library_view import StrategyLibraryView
from ui_qt.views.research_lab.run_registry_compare_widget import RunRegistryCompareWidget
from tests.test_ui_qt_run_registry_compare import FakeResearchRunService
from tests.test_personal_h20_research_cohort import saved_cohort, read_saved
from ui_qt.widgets.personal_h20_research_widget import PersonalH20ResearchWidget


def _app():
    return QApplication.instance() or QApplication(sys.argv)


def test_strategy_summary_uses_original_fields_and_retains_missing_values(qt_driver):
    _app()
    view = StrategyLibraryView()
    qt_driver.addWidget(view)
    assert set(view.strategy_summary_cards) == {
        "description", "entry", "exit", "regime", "risk_description"
    }
    for key, card in view.strategy_summary_cards.items():
        assert card.isAncestorOf(view.detail_labels[key])
    view._clear_details("尚未選取")
    assert all(view.detail_labels[key].text() == "未提供" for key in view.strategy_summary_cards)
    assert view.strategy_summary_grid.count() == 1
    view.detail_labels["risk_description"].setText("僅限研究")
    view._sync_missing_row_visibility()
    grid = view.strategy_summary_grid
    risk = view.strategy_summary_cards["risk_description"]
    assert grid.getItemPosition(grid.indexOf(risk)) == (1, 0, 1, 2)
    view.show_missing_fields_toggle.setChecked(True)
    assert grid.count() == 5
    assert not view.strategy_summary_cards["entry"].isHidden()
    view.show_missing_fields_toggle.setChecked(False)
    assert grid.count() == 2
    assert view.strategy_summary_cards["entry"].isHidden()
    assert view.detail_labels["risk_description"].text() == "僅限研究"


def test_backtest_summary_actions_open_existing_result_pages(qt_driver):
    _app()
    host, adapter = _layout(qt_driver)
    action = adapter._summary_action_buttons["charts"]
    assert action.isEnabled()
    action.click()
    assert adapter.navigator.currentData() == "charts/權益曲線"
    assert host.result_panel.chart_tabs.currentIndex() == 0


def test_update_overview_source_navigation_does_not_update_data(qt_driver):
    _app()
    service = FakeUpdateService()
    class UpdateViewForNavigation(_TestableUpdateView):
        def _check_source_detail(self, source, force=False):
            service.calls.append(("read_source_detail", source))
    view = UpdateViewForNavigation(service)
    qt_driver.addWidget(view)
    view.domain_overview_table.setCurrentCell(1, 0)
    view.domain_selected_action.click()
    assert view._nav_items[view.nav_list.currentRow()][0] == "industry"
    assert ("read_source_detail", "industry") in service.calls
    assert not any(call[0].startswith("update_") for call in service.calls)


def test_runtime_cards_open_relevant_existing_diagnostics(qt_driver):
    _app()
    view = RuntimeView()
    qt_driver.addWidget(view)
    view.findChild(QPushButton, "runtimeDomainInspect_storage").click()
    assert view.runtime_section_tabs.currentWidget() is view.runtime_diagnostics_tab
    view.findChild(QPushButton, "runtimeDomainInspect_governance").click()
    assert view.runtime_section_tabs.currentWidget() is view.runtime_governance_tab


def test_storage_selection_shows_actual_state_and_clears_on_filter(qt_driver, tmp_path: Path):
    _app()
    view = StorageOverviewView({}, None)
    qt_driver.addWidget(view)
    view._apply(StorageOverview(
        (), (StorageArtifact("保存版本", 1024, False, "引用未確認；保留"),),
        False, str(tmp_path), "完成", True,
    ))
    view.artifacts_table.setCurrentCell(0, 0)
    assert "保存版本" in view.artifact_inspector_text.text()
    assert "否／部分" in view.artifact_inspector_text.text()
    assert "引用未確認；保留" in view.artifact_inspector_text.text()
    view.artifacts_filter_input.setText("不存在")
    assert "選擇盤點項目" in view.artifact_inspector_text.text()
    view.artifact_references_button.click()
    assert view.section_tabs.currentWidget() is view.references_group


def test_performance_jumps_target_existing_result_sections_without_requery(qt_driver):
    _app()
    service = FakeResearchRunService()
    view = RunRegistryCompareWidget(service)
    qt_driver.addWidget(view)
    visited = []
    view._focus_comparison_result = visited.append
    view.chart_jump.click()
    view.metrics_jump.click()
    view.conditions_jump.click()
    assert visited == [view._normalized_group, view.original_metrics_group, view.difference_group]
    assert view._comparison_request is None


def test_ml_selection_keeps_exact_origin_and_marks_unknown(qt_driver, tmp_path: Path):
    _app()
    cohort = read_saved(saved_cohort(tmp_path))
    rows = tuple(
        replace(row, status="unknown", gross_return_bp=None, reason="來源缺件")
        if row.symbol == "2454" else row
        for row in cohort.rows
    )
    view = PersonalH20ResearchWidget()
    qt_driver.addWidget(view)
    view.set_cohort(replace(cohort, rows=rows))
    row = next(i for i in range(view.table.rowCount()) if view.table.item(i, 0).text() == "2454")
    view.table.selectRow(row)
    assert "2454" in view.selected_summary.text()
    assert "未知" in view.selected_summary.text()
    assert not view.research_button.isEnabled()
    assert "來源缺件" in view.diagnostic_text.toPlainText()
    view.search_edit.setText("1101")
    assert "2454" not in view.selected_summary.text()
