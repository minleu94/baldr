"""隔離測試的研究與維運旅程；不連正式資料或實際排程。"""

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from app_module.dtos.runtime_dtos import (
    ScheduledOperationStatusDTO,
    ScheduledOperationsSnapshotDTO,
)
from app_module.research_run_service import ResearchRunService
from app_module.storage_overview import StorageArtifact, StorageOverview
from decision_module.strategies import StrategyRegistry
from tests.test_research_run_service import _config, _equity_frame, _metadata, _trades_frame
from tests.test_ui_qt_backtest_product_layout import qt_driver
from tests.test_ui_qt_run_registry_compare import _compare_and_wait
from tests.test_ui_qt_strategy_library_view import (
    _select_strategy,
    _VersionReader,
    _wait_for_version_load,
)
from tests.test_ui_qt_update_view_workbench import FakeUpdateService, _TestableUpdateView
from tests.test_ui_qt_v2_integrated_routes import _BacktestHost, _Status
from ui_qt.main import MainWindow
from ui_qt.views.research_lab.run_registry_compare_widget import RunRegistryCompareWidget
from ui_qt.views.runtime_view import RuntimeView
from ui_qt.views.storage_overview_view import StorageOverviewView
from ui_qt.views.strategy_library_view import StrategyLibraryView


def test_strategy_to_isolated_saved_runs_and_performance(qt_driver, tmp_path: Path):
    """真實策略頁及保存服務；回測主機為替身，run 數據是明確的測試輸入。"""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    strategy_id = "baseline_score_threshold"
    metadata = StrategyRegistry.get_strategy_meta(strategy_id)
    assert metadata is not None
    version = metadata.get("version", metadata.get("strategy_version"))
    library = StrategyLibraryView(StrategyRegistry, _VersionReader())
    qt_driver.addWidget(library)
    assert _wait_for_version_load(library, app)
    _select_strategy(library, strategy_id)
    assert _wait_for_version_load(library, app)

    routes = []
    backtest = _BacktestHost(strategy_id, metadata["name"])
    backtest.saved_parameter_source_label = QLabel()
    qt_driver.addWidget(backtest.saved_parameter_source_label)
    host = SimpleNamespace(
        _shutdown_close_requested=False,
        backtest_view=backtest,
        product_shell=SimpleNamespace(activate_route=routes.append),
        statusBar=lambda: _Status(),
    )
    library.strategySelected.connect(
        lambda sid, ver: MainWindow._open_library_strategy(host, sid, ver)
    )
    library.select_button.click()
    assert routes == ["backtests"]
    assert backtest._library_strategy_pin == (strategy_id, version)
    assert metadata["name"] in backtest.saved_parameter_source_label.text()
    assert f"登記版 {version}" in backtest.saved_parameter_source_label.text()

    # 在暫存根保存兩筆合成 run，以原 ResearchRunService 寫入並由比較視圖讀回。
    registry = ResearchRunService(_config(tmp_path))
    saved = []
    for index in (1, 2):
        run = replace(
            _metadata(f"journey-{index}", f"sha256:journey-{index}"),
            strategy_id=strategy_id,
        )
        saved.append(registry.save_run(run, _equity_frame(), _trades_frame()))
    assert all(Path(run.equity_path).is_file() for run in saved)
    comparison = RunRegistryCompareWidget(registry, page_size=10)
    qt_driver.addWidget(comparison)
    comparison.refresh_runs()
    wanted = {run.run_id for run in saved}
    for i in range(comparison.run_list.count()):
        item = comparison.run_list.item(i)
        item.setSelected(item.data(Qt.ItemDataRole.UserRole) in wanted)
    assert set(comparison.selected_run_ids()) == wanted
    _compare_and_wait(comparison, app)
    assert {run.run_id for run in comparison._last_compared_runs} == wanted
    assert all(run.strategy_id == strategy_id for run in comparison._last_compared_runs)
    # 來源資料未含完整比較假設，結果仍需遵循既有相容性判斷。
    assert comparison.comparability_badge.text()


def test_update_status_to_source_and_original_log(qt_driver, tmp_path: Path):
    """狀態與來源讀取由測試替身提供，導覽不得啟動資料更新。"""
    service = FakeUpdateService()
    service.config.data_root = tmp_path / "data"
    service.config.output_root = tmp_path / "output"
    service.config.db_file = tmp_path / "test.db"

    class IsolatedUpdateView(_TestableUpdateView):
        def _read_decision_and_theme_readonly_summary(self):
            return {"decision_date": None, "decision_rows": 0, "decision_status": "未提供"}

        def _check_source_detail(self, source, force=False):
            service.calls.append(("read_source_detail", source))
            self._on_source_detail_checked({
                "source": source,
                "status": {"industry_index": {
                    "latest_date": "2026-06-19", "total_records": 20,
                    "status": "ok", "freshness_status": "lagging",
                }},
            })

    view = IsolatedUpdateView(
        service,
        data_update_status_path=tmp_path / "missing-update.json",
        data_freshness_status_path=tmp_path / "missing-freshness.json",
        tpex_status_path=tmp_path / "missing-tpex.json",
    )
    qt_driver.addWidget(view)
    view._sync_update_overview_dashboard({
        "daily_data": {"latest_date": "2026-06-22", "status": "ok", "total_records": 10},
        "industry_index": {"latest_date": "2026-06-19", "status": "ok", "total_records": 20},
        "technical_indicators": {"latest_date": "2026-06-20", "status": "ok", "total_records": 20},
    })
    view.domain_overview_table.setCurrentCell(1, 0)
    view.domain_selected_action.click()
    assert view._nav_items[view.nav_list.currentRow()][0] == "industry"
    assert "2026-06-19" in view.industry_detail_status_label.text()
    assert ("read_source_detail", "industry") in service.calls
    assert not any(name.startswith("update_") for name, *_ in service.calls)

    view._jump_to_nav_key("all")
    view._render_data_update_timeline({
        "status": "failed", "last_success_at": "2026-06-18T09:00:00+08:00",
        "steps": [{"name": "SQLite", "status": "failed", "message": "隔離測試錯誤"}],
    })
    view.timeline_details_button.setChecked(True)
    assert "2026-06-18" in view.data_update_timeline_summary_label.text()
    assert view.data_update_timeline_table.item(0, 2).text() == "隔離測試錯誤"
    assert not any(name.startswith("update_") for name, *_ in service.calls)


def test_runtime_to_saved_operation_and_storage_reference(qt_driver, tmp_path: Path):
    """Runtime 與儲存頁均以隔離 DTO 渲染，不查詢 OS 排程或正式資料。"""
    view = RuntimeView()
    qt_driver.addWidget(view)
    stamp = datetime(2026, 6, 22, 9, 0, tzinfo=timezone.utc)
    view.on_scheduled_operations_updated(ScheduledOperationsSnapshotDTO(
        overall_state="attention",
        core_ready_count=0,
        core_job_count=1,
        operations=(ScheduledOperationStatusDTO(
            job_id="data_update_quick",
            label="每日資料更新",
            raw_status="failed",
            state="attention",
            updated_at=stamp,
            lane="core",
            observed_at_source="checked_at",
            source_path=str(tmp_path / "scheduled.json"),
            diagnostic="isolated_failure",
        ),),
        observed_at=stamp,
    ))
    view._focus_domain("schedule")
    view.operations_list.setCurrentRow(0)
    view.operations_details_button.setChecked(True)
    assert view.runtime_section_tabs.currentWidget() is view.runtime_now_tab
    assert "每日資料更新" in view.operations_list.currentItem().text()
    assert "isolated_failure" in view.operations_raw_text.toPlainText()
    view._focus_domain("storage")
    assert view.runtime_section_tabs.currentWidget() is view.runtime_diagnostics_tab

    storage = StorageOverviewView({}, None)
    qt_driver.addWidget(storage)
    storage._apply(StorageOverview(
        (), (StorageArtifact("測試版本", 1024, False, "引用未核對，保留"),),
        False, str(tmp_path), "隔離盤點完成", True,
    ))
    storage.section_tabs.setCurrentWidget(storage.artifacts_group)
    storage.artifacts_table.setCurrentCell(0, 0)
    assert "測試版本" in storage.artifact_inspector_text.text()
    assert "否／部分" in storage.artifact_inspector_text.text()
    assert "引用未核對" in storage.artifact_inspector_text.text()
    storage.artifact_references_button.click()
    assert storage.section_tabs.currentWidget() is storage.references_group
    assert str(tmp_path) in storage.references_detail_label.text()
    assert "唯讀" in storage.references_detail_label.text()
