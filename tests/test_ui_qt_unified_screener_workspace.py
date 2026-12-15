from __future__ import annotations

from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)

pytest_plugins = (
    "test_daily_market_technical_official_disposition_composite_query_v2",
    "test_daily_market_technical_universe_price_query_v1",
    "test_daily_market_technical_official_disposition_revenue_source_v1",
)

from app_module.daily_market_technical_universe_price_query_v1 import (
    DailyMarketTechnicalUniversePriceResultV1,
)
from tests.test_daily_market_technical_universe_price_query_v1 import _open_session
from tests.test_daily_market_technical_universe_v4_bookmark import pinned_bookmark
import tests.test_daily_market_technical_official_disposition_bundle_v1 as composite_fixtures
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views import daily_recommendation_list as daily_list_module
from ui_qt.views import unified_screener_workspace as workspace_module

from ui_qt.views.unified_screener_workspace import (
    FunnelMetric,
    FunnelProjection,
    _FUNNEL_DISTRIBUTION_STATES,
    UnifiedScreenerWorkspace,
    project_result_funnel,
)
from ui_qt.views.screener_workflow_contract import (
    ScreenerVersionIdentity,
    ScreenerWorkflowSnapshot,
    build_screener_empty_state_panel,
    update_screener_empty_state_panel,
)


class _Host:
    def __init__(self, splitter: QSplitter, scroll: QScrollArea, tabs: QTabWidget,
                 saved: QWidget, config: QWidget) -> None:
        self.main_splitter = splitter
        self.result_scroll = scroll
        self.result_source_tabs = tabs
        self.result_panel = saved
        self.config_scroll = config


class _Page(QWidget):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName(name)
        self.run_count = 0

    def run_query(self) -> None:
        self.run_count += 1


@pytest.fixture
def qtbot():
    app = QApplication.instance() or QApplication([])
    widgets = []

    class _WidgetCleanup:
        def addWidget(self, widget):
            widgets.append(widget)

    yield _WidgetCleanup()
    for widget in reversed(widgets):
        widget.close()
        widget.deleteLater()
    app.processEvents()


def _workspace(qtbot, *, daily_list=None):
    splitter = QSplitter(Qt.Orientation.Horizontal)
    config = QWidget()
    splitter.addWidget(config)
    tabs = QTabWidget()
    saved = _Page("savedStrategySource")
    daily = QWidget()
    daily.setObjectName("dailyMarketResearch")
    daily_layout = QVBoxLayout(daily)
    daily_layout.setContentsMargins(0, 0, 0, 0)
    nested = QTabWidget(daily)
    nested.setObjectName("dailyMarketResearchSections")
    daily_layout.addWidget(nested, 1)
    daily.research_sections = nested
    price = _Page("priceSource")
    price_layout = QVBoxLayout(price)
    price_table = QTableView(price)
    price_table.setMinimumHeight(240)
    price_layout.addWidget(price_table)
    nested.addTab(price, "價格選股")
    snapshot = _Page("dailySnapshot")
    nested.addTab(snapshot, "每日快照條件")
    official = _Page("officialSource")
    composite = _Page("compositeV2Source")
    composite_layout = QVBoxLayout(composite)
    composite_scroll = QScrollArea(composite)
    composite_scroll.setObjectName("compositeV2PageScroll")
    composite_scroll.setWidgetResizable(True)
    composite_layout.addWidget(composite_scroll, 1)
    h20 = _Page("personalH20Route")
    h20.setProperty("v2_screener_ml_route", True)
    tabs.addTab(saved, "已保存推薦／策略研究")
    tabs.addTab(daily, "每日研究條件")
    tabs.addTab(official, "官方市場／處置研究")
    tabs.addTab(composite, "官方條件與價格研究")
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(tabs)
    splitter.addWidget(scroll)
    host = _Host(splitter, scroll, tabs, saved, config)
    host.daily_market_research_view = daily
    daily.technical_universe_view = price
    qtbot.addWidget(splitter)
    workspace = UnifiedScreenerWorkspace(host, daily_list=daily_list)
    return host, workspace, (saved, daily, nested, price, snapshot, official, composite, h20)


@pytest.mark.parametrize(("count", "use_previous"), ((0, False), (1, False), (1, True)))
def test_daily_list_is_automatic_and_custom_queries_remain_explicit(qtbot, tmp_path, monkeypatch, count, use_previous):
    from app_module.recommendation.composition import build_recommendation_composition
    from app_module.scheduled_recommendation_status import read_daily_scheduled_recommendation
    from tests.test_r012_recommendation_artifact_persistence import _TmpConfig
    from tests.test_scheduled_recommendation_status import _write_status
    from tests.test_ui_qt_recommendation_execution import _execution

    root = tmp_path / "output"
    result_id = "exact-daily-landing"
    day = date(2026, 9, 23)
    _write_status(root, result_id=result_id, decision_date=day.isoformat(), recommendations_count=count)
    execution = _execution(result_id, empty=(count == 0))
    build_recommendation_composition(_TmpConfig(root)).save_service.save_execution(execution, label="隔離測試")
    issue = "2026-09-24 的每日排程未能發布名單。官方交易日曆未通過核驗。"

    def read_daily(output_root):
        result = read_daily_scheduled_recommendation(output_root, today=day)
        if use_previous:
            return replace(result, today=date(2026, 9, 24), latest_issue=issue, diagnostic="calendar_failed")
        return result

    monkeypatch.setattr(daily_list_module, "read_daily_scheduled_recommendation", read_daily)
    daily_list = daily_list_module.DailyRecommendationList(root)
    host, workspace, pages = _workspace(qtbot, daily_list=daily_list)
    opened = []

    def open_saved(value):
        opened.append(value)
        return True

    host.open_saved_recommendation_result = open_saved
    host.main_splitter.resize(1070, 620)
    host.main_splitter.show()
    app = QApplication.instance()
    assert app is not None
    worker = daily_list._worker
    assert worker is not None and worker.wait(10_000)
    app.processEvents()
    assert workspace.result_pages.currentWidget() is daily_list
    assert not workspace.context_header.isVisible()
    assert not host.config_scroll.isVisible()
    assert daily_list.reload_button.isEnabled()
    assert f"{count} 檔入選" in daily_list.status.text()
    assert daily_list.table.isVisible() == bool(count)
    assert daily_list._status_detail.isVisible() is use_previous
    if count:
        assert daily_list.table.model().rowCount() == count
        assert daily_list.table.model().index(0, 0).data() == "2330"
        assert daily_list.table.mapTo(host.main_splitter, QPoint()).y() < 190
        bottom = daily_list.table.mapTo(daily_list, daily_list.table.rect().bottomLeft()).y()
        assert daily_list.height() - bottom <= daily_list.layout().contentsMargins().bottom() + 2
    if use_previous:
        host.main_splitter.resize(760, 420)
        app.processEvents()
        summary = daily_list.status.text()
        assert "決策日 2026-09-23" in summary and "行情日 2026-09-23" in summary
        assert daily_list._status_badge.text() == "前次成功名單"
        assert daily_list._status_detail.text() == issue
        assert daily_list._status_detail.toolTip() == "calendar_failed"
        for label in (daily_list.status, daily_list._status_detail):
            assert label.height() >= label.heightForWidth(label.width())
        assert daily_list.table.mapTo(host.main_splitter, QPoint()).y() < 210
        viewport = daily_list.table.viewport()
        assert viewport.visibleRegion().boundingRect().height() == viewport.height()
        host.open_saved_recommendation_result = lambda _value: False
        host.result_status_label = QLabel("已保存結果正在讀取。")
        daily_list.open_result_button.click()
        assert daily_list.status.text() == summary
        assert issue in daily_list._status_detail.text()
        assert "已保存結果正在讀取。" in daily_list._status_detail.text()
        host.open_saved_recommendation_result = open_saved
    daily_list.open_result_button.click()
    assert opened == [result_id]
    assert workspace.result_pages.currentWidget() is workspace.scroll
    assert host.result_source_tabs.currentWidget() is host.result_panel
    workspace._custom_screener_button.click()
    assert workspace.result_pages.currentWidget() is workspace.custom_filter_workspace
    workspace.custom_filter_workspace.switch_snapshot_btn.click()
    assert host.result_source_tabs.currentWidget() is pages[1]
    assert workspace.result_pages.currentWidget() is workspace.combined_panel
    assert pages[3].run_count == 0


def test_lens_rail_resizes_and_selecting_recipe_does_not_query(qtbot, monkeypatch):
    class RecipePage(_Page):
        def __init__(self):
            super().__init__("recipePage")
            self.current_query = SimpleNamespace(method_rule_keys=("ma5_20_golden_cross",))
            self._rule_filters = {"ma5_20_golden_cross": object()}
            self._worker = None
            self._pending = None
            self._closing = False
            self.chosen = None

        def apply_condition_recipe(self, key):
            self.chosen = key
            return True

    host, workspace, pages = _workspace(qtbot)
    recipe = RecipePage()
    pages[2].addTab(recipe, "技術規則")
    monkeypatch.setattr(workspace, "_CONDITION_RECIPE_SOURCE", (type(recipe).__module__, type(recipe).__name__))
    workspace.sync_sources()
    assert workspace.select_widget(recipe)
    workspace._arrange_host_controls(1200)
    assert workspace.lens_rail.stack.currentWidget() is workspace.lens_rail.list_widget
    workspace._arrange_host_controls(700)
    assert workspace.lens_rail.stack.currentWidget() is workspace.lens_rail.combo
    workspace._select_lens("ma5_20_golden_cross")
    assert recipe.chosen == "ma5_20_golden_cross"
    assert recipe.run_count == 0
    assert workspace.lens_rail.current_key == "ma5_20_golden_cross"
    host.main_splitter.close()


def test_header_drawers_are_exclusive_and_refresh_preserves_result_position(qtbot):
    class ProviderPage(_Page):
        def __init__(self):
            super().__init__("providerDrawer")
            box = QVBoxLayout(self)
            self.filter_panel = QGroupBox("篩選條件")
            box.addWidget(self.filter_panel)
            self.snapshot = ScreenerWorkflowSnapshot(
                source_state="verified", source_summary="來源已核驗",
                workflow_mode="configure_then_verify_query",
                result_version=ScreenerVersionIdentity("結果", "2026-11-20", "v1"),
                selected_version=None, quality="資料時間未知", conditions_summary="條件",
                conditions_changed=True, query_state="complete", results_summary="結果",
            )

        def screener_workflow_snapshot(self):
            return self.snapshot

        def screener_workflow_execute(self):
            self.run_count += 1
            return True

    host, workspace, pages = _workspace(qtbot)
    assert [workspace.step_badges[index].text() for index in (1, 2, 3)] == [
        "1. 來源核驗", "2. 條件設定", "3. 查詢結果",
    ]
    assert workspace.source_details.is_collapsed()
    assert workspace.more_source_options.is_collapsed()
    page = ProviderPage()
    pages[2].addTab(page, "測試來源")
    workspace.sync_sources()
    assert workspace.select_widget(page)
    host.main_splitter.resize(1200, 720)
    host.main_splitter.show()
    QApplication.processEvents()
    result_geometry = workspace._screener_right_panel.geometry()
    header_height = workspace.context_header.height()
    assert "尚未套用" in workspace.context_header.notice_label.accessibleName()
    workspace.context_header.conditions_button.click()
    QApplication.processEvents()
    assert workspace.drawer.active_page == "conditions"
    assert page.filter_panel.parentWidget() is not page
    assert workspace._screener_right_panel.geometry() == result_geometry
    workspace.context_header.funnel_button.click()
    QApplication.processEvents()
    assert workspace.drawer.active_page == "funnel"
    assert page.filter_panel.parentWidget() is page
    assert page.run_count == 0
    page.snapshot = replace(page.snapshot, result_version=ScreenerVersionIdentity("結果", "2026-11-21", "v2"))
    workspace.refresh_workflow()
    workspace.refresh_funnel()
    assert workspace.drawer.active_page == "funnel"
    assert workspace._screener_right_panel.geometry() == result_geometry
    assert workspace.context_header.height() == header_height
    assert page.run_count == 0
    workspace.context_header.query_button.click()
    assert page.run_count == 1


def test_drawer_fallback_reveals_original_nested_conditions(qtbot):
    class NestedProvider(_Page):
        def __init__(self):
            super().__init__("nestedProvider")
            outer = QVBoxLayout(self)
            self.inner = QScrollArea()
            self.inner.setWidgetResizable(True)
            content = QWidget()
            grid = QGridLayout(content)
            spacer = QWidget()
            spacer.setFixedHeight(700)
            grid.addWidget(spacer, 0, 0)
            self.filter_panel = QGroupBox("篩選條件")
            grid.addWidget(self.filter_panel, 1, 0)
            self.inner.setWidget(content)
            outer.addWidget(self.inner)

        def screener_workflow_snapshot(self):
            return ScreenerWorkflowSnapshot(
                source_state="verified", source_summary="已核驗", workflow_mode="configure_then_verify_query",
                result_version=ScreenerVersionIdentity("來源", "2026-11-20", "pin"),
                selected_version=None, quality=None, conditions_summary="條件", conditions_changed=False,
                query_state="complete", results_summary="結果",
            )

        def screener_workflow_open(self, stage):
            return stage == "conditions"

        def screener_workflow_target(self, stage):
            return self.filter_panel if stage == "conditions" else None

    host, workspace, pages = _workspace(qtbot)
    page = NestedProvider()
    pages[2].addTab(page, "巢狀來源")
    host.main_splitter.resize(900, 600)
    host.main_splitter.show()
    workspace.sync_sources()
    assert workspace.select_widget(page)
    QApplication.processEvents()
    workspace.context_header.conditions_button.click()
    assert workspace.drawer._borrowed is None
    assert workspace._drawer_fallback_button.isVisible()
    workspace._drawer_fallback_button.click()
    QApplication.processEvents()
    assert workspace.drawer.isHidden()
    assert page.inner.verticalScrollBar().value() > 0
    assert page.run_count == 0
    host.main_splitter.close()


def test_sync_sources_restores_borrowed_conditions_before_switching_source(qtbot):
    host, workspace, pages = _workspace(qtbot)
    page = _Page("borrowedConditions")
    layout = QVBoxLayout(page)
    page.filter_panel = QGroupBox("篩選條件")
    layout.addWidget(page.filter_panel)
    pages[2].addTab(page, "有條件的來源")
    workspace.sync_sources()
    assert workspace.select_widget(page)
    workspace.context_header.conditions_button.click()
    assert page.filter_panel.parentWidget() is not page
    pages[2].blockSignals(True)
    pages[2].setCurrentWidget(pages[3])
    pages[2].blockSignals(False)
    workspace.sync_sources()
    assert workspace.drawer.active_page == ""
    assert page.filter_panel.parentWidget() is page
    assert page.run_count == 0
    host.main_splitter.close()


def test_sync_replaces_source_with_same_key_and_restores_its_controls(qtbot):
    host, workspace, pages = _workspace(qtbot)
    old = _Page("replacedSource")
    old.filter_panel = QGroupBox("舊條件")
    QVBoxLayout(old).addWidget(old.filter_panel)
    nested = pages[2]
    nested.addTab(old, "相同名稱")
    workspace.sync_sources()
    assert workspace.select_widget(old)
    old_key = workspace._active_key
    workspace.context_header.conditions_button.click()
    assert old.filter_panel.parentWidget() is not old
    replacement = _Page("replacedSource")
    replacement.filter_panel = QGroupBox("新條件")
    QVBoxLayout(replacement).addWidget(replacement.filter_panel)
    nested.blockSignals(True)
    index = nested.indexOf(old)
    nested.removeTab(index)
    nested.insertTab(index, replacement, "相同名稱")
    nested.setCurrentWidget(replacement)
    nested.blockSignals(False)
    workspace.sync_sources()
    assert workspace._active_key == old_key
    assert workspace.drawer.active_page == ""
    assert old.filter_panel.parentWidget() is old
    assert replacement.filter_panel.parentWidget() is replacement
    host.main_splitter.close()


def test_revenue_threshold_does_not_claim_unverified_quality_count(qtbot):
    class RevenuePage(_Page):
        def __init__(self):
            super().__init__("revenueCount")
            self._result = SimpleNamespace(
                query=SimpleNamespace(minimum_yoy_percent="10"),
                counts=SimpleNamespace(predicate_match_count=42),
            )

        def screener_workflow_snapshot(self):
            return ScreenerWorkflowSnapshot(
                source_state="verified", source_summary="來源已核驗",
                workflow_mode="configure_then_verify_query",
                result_version=ScreenerVersionIdentity("結果", "2026-11-20", "v1"),
                selected_version=None, quality="未知", conditions_summary="月營收",
                conditions_changed=False, query_state="complete", results_summary="結果",
            )

    host, workspace, pages = _workspace(qtbot)
    page = RevenuePage()
    pages[2].addTab(page, "月營收")
    workspace._RECIPE_CLASSES = {
        **workspace._RECIPE_CLASSES,
        "official_technical_revenue": (type(page).__module__, type(page).__name__),
    }
    workspace.sync_sources()
    assert workspace.select_widget(page)
    current = next(item for item in workspace.lens_rail._items if item.key == "current")
    assert current.count_text == "月營收逐列品質待核對"
    assert "42" not in current.count_text
    host.main_splitter.close()


def test_preview_does_not_interrupt_an_existing_source_operation(qtbot):
    class PreviewPage(_Page):
        stockPreviewReady = Signal(object, object)

        def __init__(self):
            super().__init__("previewPage")
            self.table = QTableView(self)
            QVBoxLayout(self).addWidget(self.table)
            self._worker = None
            self._pending = None
            self._worker_kind = ""
            self.preview_count = 0

        def open_selected_preview(self):
            self.preview_count += 1

    host, workspace, pages = _workspace(qtbot)
    page = PreviewPage()
    pages[2].addTab(page, "預覽來源")
    workspace._RECIPE_CLASSES = {
        **workspace._RECIPE_CLASSES,
        "price_universe": (type(page).__module__, type(page).__name__),
    }
    workspace.sync_sources()
    assert workspace.select_widget(page)
    host.main_splitter.show()
    QApplication.processEvents()
    page._worker = object()
    page._worker_kind = "query"
    workspace._request_native_preview(page)
    assert page.preview_count == 0
    page._worker_kind = "stock_preview"
    page._pending = SimpleNamespace(kind="query")
    workspace._request_native_preview(page)
    assert page.preview_count == 0
    page._worker = None
    page._pending = None
    workspace._request_native_preview(page)
    assert page.preview_count == 1
    host.main_splitter.close()


def test_changed_native_result_marks_old_detail_without_collapsing(qtbot):
    host, workspace, pages = _workspace(qtbot)
    page = pages[3]
    page.current_query = "new query"
    page.current_page = object()
    workspace.native_detail_layout.addWidget(QLabel("舊個股"))
    workspace._native_detail_source = page
    workspace._native_detail_query = "old query"
    workspace._native_detail_page = object()
    workspace.native_results.setCurrentIndex(1)
    workspace._on_native_result_reset(page)
    assert workspace.native_results.currentIndex() == 1
    assert "來源結果已變更" in workspace._native_detail_notice.text()
    assert workspace.native_detail_layout.count() == 2
    host.main_splitter.close()


@pytest.mark.parametrize("width,height", [(1280, 720), (1024, 576), (853, 480), (640, 720)])
def test_list_remains_visible_at_scaled_and_split_window_sizes(qtbot, width, height):
    host, workspace, pages = _workspace(qtbot)
    assert workspace.select_widget(pages[3])
    host.main_splitter.resize(width, height)
    host.main_splitter.show()
    QApplication.processEvents()
    workspace._arrange_host_controls(width)
    QApplication.processEvents()
    table = pages[3].findChild(QTableView)
    assert table is not None and table.isVisible()
    assert table.viewport().height() >= 10 * table.verticalHeader().defaultSectionSize()
    assert not workspace.context_header.notice_label.isHidden()
    if width < 900:
        assert workspace.lens_rail.stack.currentWidget() is workspace.lens_rail.combo
        assert workspace.lens_rail.height() <= workspace.lens_rail.combo.sizeHint().height() + 15
    host.main_splitter.close()


def test_combined_panel_accepts_only_source_bound_complete_cache_and_invalidates(qtbot):
    from app_module.screener_lens_projection import LensCandidate, LensResult, LensSourcePin

    class CachedProvider(_Page):
        def __init__(self):
            super().__init__("cachedProvider")
            self.revision = "r1"
            self.selected = []
            self.snapshot = ScreenerWorkflowSnapshot(
                source_state="verified", source_summary="已核驗", workflow_mode="verify_then_query",
                result_version=ScreenerVersionIdentity("結果", "2026-11-20", "pin", "2026-11-19"),
                selected_version=None, quality="已核對", conditions_summary="條件",
                conditions_changed=False, query_state="complete", results_summary="結果",
            )
            pin = LensSourcePin("技術來源", "pin", "2026-11-20", "2026-11-19")
            self.results = (
                LensResult("ma", "均線", "q1", pin, (LensCandidate("2330", "match"),), 1, 1, True, True, True),
                LensResult("kd", "KD", "q2", pin, (LensCandidate("2330", "match"),), 1, 1, True, True, True),
            )

        def screener_workflow_snapshot(self):
            return self.snapshot

        def screener_lens_cache_identity(self):
            return self.revision

        def screener_lens_cached_results(self):
            return self.results

        def screener_lens_select_cached(self, key):
            self.selected.append(key)
            return True

    host, workspace, pages = _workspace(qtbot)
    provider = CachedProvider()
    pages[2].addTab(provider, "測試來源")
    workspace.sync_sources()
    assert workspace.select_widget(provider)
    assert "資料日：2026-11-19" in workspace.context_header.date_label.toolTip()
    assert workspace.context_header.version_label.toolTip() == "版本：pin"
    workspace._select_lens("all")
    assert workspace.result_pages.currentWidget() is workspace.combined_panel
    assert workspace.combined_panel.model.rowCount() == 1
    assert workspace.combined_panel.model.data(workspace.combined_panel.model.index(0, 1)) == "2/2"
    provider.snapshot = replace(provider.snapshot, result_version=replace(provider.snapshot.result_version, data_date=None))
    workspace.refresh_workflow()
    assert "資料日：2026-11-19" in workspace.context_header.date_label.toolTip()
    assert provider.run_count == 0
    workspace.combined_panel.table.setCurrentIndex(workspace.combined_panel.model.index(0, 0))
    workspace.combined_panel.lens_buttons.itemAt(0).widget().click()
    assert provider.selected == ["ma"]
    assert workspace.result_pages.currentWidget() is workspace.scroll
    assert provider.run_count == 0
    workspace._select_lens("all")
    workspace.combined_panel.table.setCurrentIndex(workspace.combined_panel.model.index(0, 0))
    provider.snapshot = replace(provider.snapshot, conditions_changed=True, query_state="needs_query")
    workspace.refresh_workflow()
    workspace.refresh_funnel()
    assert workspace.combined_panel.model.rowCount() == 1
    assert workspace.combined_panel.table.currentIndex().row() == 0
    assert not workspace.combined_panel.detail.isHidden()
    assert "保留上次結果" in workspace.combined_panel.status.text()
    assert next(item for item in workspace.lens_rail._items if item.key == "all").count_text == "上次符合 1 檔"
    old_projection = workspace._combined_projection
    workspace._select_lens("current")
    workspace._select_lens("all")
    assert workspace._combined_projection is old_projection
    assert workspace.combined_panel.model.rowCount() == 1
    assert workspace.combined_panel.table.currentIndex().row() == 0
    assert not workspace.combined_panel.detail.isHidden()
    assert "保留上次結果" in workspace.combined_panel.status.text()
    assert provider.run_count == 0
    # 重複點來源時仍回到第一次離開的名單，保留原列與詳情。
    workspace.combined_panel.source_setup_requested.emit()
    workspace._open_source_from_combined()
    assert workspace.result_pages.currentWidget() is workspace.scroll
    assert not workspace._return_from_source_button.isHidden()
    workspace._return_from_source_button.click()
    assert workspace.result_pages.currentWidget() is workspace.combined_panel
    assert workspace._combined_projection is old_projection
    assert workspace.combined_panel.table.currentIndex().row() == 0
    assert not workspace.combined_panel.detail.isHidden()
    assert workspace._return_from_source_button.isHidden()
    assert workspace.drawer is None or workspace.drawer.isHidden()
    assert provider.run_count == 0
    provider.snapshot = replace(provider.snapshot, conditions_changed=False, query_state="complete")
    workspace.refresh_workflow()
    assert "保留上次結果" not in workspace.combined_panel.status.text()
    provider.snapshot = replace(provider.snapshot, result_version=replace(provider.snapshot.result_version, data_date="2026-11-18"))
    workspace.refresh_workflow()
    assert workspace.combined_panel.model.rowCount() == 0
    assert "不可彙整" in workspace.combined_panel.status.text()
    provider.snapshot = replace(provider.snapshot, result_version=replace(provider.snapshot.result_version, data_date="2026-11-19"))
    workspace._select_lens("all")
    assert workspace.combined_panel.model.rowCount() == 1
    provider.revision = "r2"
    workspace.refresh_workflow()
    assert workspace.combined_panel.model.rowCount() == 0
    assert "不可彙整" in workspace.combined_panel.status.text()


def test_lens_rail_excludes_source_routes_and_never_switches_source(qtbot, monkeypatch):
    class TechnicalPage(_Page):
        pass

    host, workspace, pages = _workspace(qtbot)
    other_source = pages[0]
    technical_source = TechnicalPage("technicalPage")
    pages[2].addTab(technical_source, "技術母體")
    monkeypatch.setattr(workspace, "_CONDITION_RECIPE_SOURCE", (
        type(technical_source).__module__, type(technical_source).__name__,
    ))
    workspace.sync_sources()
    assert workspace.select_widget(other_source)
    active = workspace._active_key
    workspace.refresh_workflow()
    keys = [item.key for item in workspace.lens_rail._items]
    assert not set(workspace._RECIPE_CLASSES) & set(keys)
    workspace._select_lens("ma5_20_golden_cross")
    assert workspace._active_key == active
    assert workspace._source_by_key[active].widget is other_source
    host.main_splitter.close()


def test_combined_panel_refuses_unknown_time_without_running_query(qtbot):
    from app_module.screener_lens_projection import LensCandidate, LensResult, LensSourcePin

    class TimeUnknownProvider(_Page):
        def screener_workflow_snapshot(self):
            return ScreenerWorkflowSnapshot(
                source_state="verified", source_summary="已核驗", workflow_mode="verify_then_query",
                result_version=ScreenerVersionIdentity("結果", "2026-11-20", "pin"),
                selected_version=None, quality="可得時間未知", conditions_summary="條件",
                conditions_changed=False, query_state="complete", results_summary="結果",
            )

        def screener_lens_cache_identity(self):
            return "r1"

        def screener_lens_cached_results(self):
            pin = LensSourcePin("來源", "pin", "2026-11-20", "2026-11-19")
            return (LensResult("ma", "均線", "q1", pin, (LensCandidate("2330", "match"),), 1, 1, True, True, False),)

    _host, workspace, pages = _workspace(qtbot)
    provider = TimeUnknownProvider("timeUnknown")
    pages[2].addTab(provider, "測試來源")
    workspace.sync_sources()
    assert workspace.select_widget(provider)
    workspace._select_lens("all")
    assert workspace.combined_panel.model.rowCount() == 0
    assert "可得時間" in workspace.combined_panel.status.text()
    assert provider.run_count == 0


def test_research_scope_keeps_date_and_short_identities_visible(qtbot, monkeypatch):
    _host, workspace, _pages = _workspace(qtbot)
    source = workspace._sources[0]
    source_identity = "a" * 64
    query_identity = "b" * 64
    monkeypatch.setattr(
        workspace_module,
        "project_result_funnel",
        lambda _view: FunnelProjection(
            schema="test-v1",
            data_date="2026-11-12",
            source_identity=source_identity,
            query_identity=query_identity,
            metrics=(),
            available=True,
        ),
    )
    workspace._active_key = source.key

    workspace.refresh_funnel()

    assert "查詢截至：2026-11-12" in workspace.research_scope.text()
    assert f"來源識別：{source_identity[:12]}" in workspace.research_scope.text()
    assert f"查詢識別：{query_identity[:12]}" in workspace.research_scope.text()
    assert source_identity in workspace.research_scope.toolTip()
    assert query_identity in workspace.research_scope.toolTip()


def _reader_issued_composite_v2_result(tmp_path: Path, monkeypatch):
    """在 pytest 實體暫存根建立同一組真實 exact readers。"""
    from app_module.daily_market_technical_official_disposition_bundle_v1 import (
        DailyMarketTechnicalOfficialDispositionBundleReaderV1,
        DailyMarketTechnicalOfficialDispositionBundleWriterV1,
    )
    from app_module.daily_market_technical_official_disposition_query_v1 import (
        DailyMarketTechnicalOfficialDispositionQueryV1,
    )
    from app_module.daily_market_technical_official_disposition_query_reader_v1 import (
        open_daily_market_technical_official_disposition_projection_group_session_v3,
    )
    from app_module.daily_market_technical_official_disposition_composite_query_v1 import (
        DailyMarketTechnicalOfficialDispositionCompositeQueryV1,
    )
    from app_module.daily_market_technical_official_disposition_composite_query_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeQueryV2,
        execute_composite_query_v2,
    )
    from app_module.daily_market_technical_universe_v4_producer import (
        DailyMarketTechnicalUniverseV4ProductionRequest,
        produce_daily_market_technical_universe_v4,
    )
    from app_module.daily_market_technical_universe_v4_query import (
        open_daily_market_technical_universe_v4_read_session,
    )
    from app_module.daily_market_technical_universe_v4_store import (
        DailyMarketTechnicalUniverseV4Cohort,
        DailyMarketTechnicalUniverseV4StoreReader,
    )
    from app_module.rule_research_sample_capture import ResearchCaptureWriteScope
    from data_module.selection_market_assignments import CurrentMarketAssignmentReader
    from data_module.selection_official_events import CurrentOfficialDisposalReader

    root = tmp_path.resolve(strict=True)
    decision_date = composite_fixtures._DECISION_DATE
    cutoff = composite_fixtures._CUTOFF
    database = root / "synthetic_prices.sqlite"
    included_codes = ("1000", "1001")
    excluded_code = "9999"
    composite_fixtures._write_prices(database, included_codes)
    cohort = DailyMarketTechnicalUniverseV4Cohort.create(
        universe_id="ui-funnel-composite-v2",
        population_version="synthetic-ui-funnel-v1",
        decision_date=decision_date,
        raw_stock_codes=(*included_codes, excluded_code),
        excluded_stock_codes=(excluded_code,),
        exclusion_reasons={excluded_code: "合成來源明示排除"},
    )
    scope = ResearchCaptureWriteScope(root / "technical-output", database)
    store_root = scope.root / "technical-store"
    produced = produce_daily_market_technical_universe_v4(
        DailyMarketTechnicalUniverseV4ProductionRequest(
            source_database=database,
            cohort=cohort,
            decision_cutoff=cutoff,
            store_output_root=store_root,
            research_scope=scope,
        )
    )
    assert produced.status == "complete"
    assert produced.plan is not None and produced.receipt is not None

    composite_fixtures._FrozenDateTime.fixed_now = composite_fixtures._PUBLISHED_AT
    monkeypatch.setattr(
        composite_fixtures.capture_module,
        "datetime",
        composite_fixtures._FrozenDateTime,
    )
    market_pointer = composite_fixtures._capture_market_sources(
        root / "market-capture", (included_codes[0],), included_codes[1]
    )
    disposal_pointer = composite_fixtures._capture_disposal_sources(
        root / "disposal-capture", included_codes[0], included_codes[1]
    )
    market_pin = CurrentMarketAssignmentReader.from_pointer(
        market_pointer, cutoff_at=cutoff
    ).source_pin
    disposal_pin = CurrentOfficialDisposalReader.from_pointer(
        disposal_pointer, cutoff_at=cutoff
    ).source_pin

    verified_store = DailyMarketTechnicalUniverseV4StoreReader(store_root).read_exact(
        produced.generation_identity_sha256,
        produced.plan_identity_sha256,
        produced.receipt_identity_sha256,
        expected_receipt_sha256=produced.receipt_content_sha256,
        expected_plan_sha256=produced.plan_sha256,
    )
    plan_sha = produced.plan_sha256
    receipt_sha = produced.receipt_content_sha256
    assert plan_sha is not None and receipt_sha is not None
    technical_session = open_daily_market_technical_universe_v4_read_session(
        store_output_root=store_root,
        generation_identity_sha256=produced.generation_identity_sha256,
        plan_identity_sha256=produced.plan_identity_sha256,
        plan_sha256=plan_sha,
        receipt_identity_sha256=produced.receipt_identity_sha256,
        receipt_sha256=receipt_sha,
    )
    technical_query = technical_session.create_query(
        rule_state_filters=(),
        combine_mode="AND",
        stock_filter=(),
        sort_key="stock_code",
        descending=False,
        page_index=0,
        page_size=1,
    )
    bundle_root = scope.root / "official-disposition-bundle"
    bundle_reference = DailyMarketTechnicalOfficialDispositionBundleWriterV1(
        bundle_root, research_scope=scope
    ).create_from_pins(
        store_output_root=store_root,
        generation_identity_sha256=produced.generation_identity_sha256,
        plan_identity_sha256=produced.plan_identity_sha256,
        expected_plan_sha256=plan_sha,
        receipt_identity_sha256=produced.receipt_identity_sha256,
        expected_receipt_sha256=receipt_sha,
        market_assignment_source_pin=market_pin,
        official_disposal_source_pin=disposal_pin,
    )
    bundle_state = DailyMarketTechnicalOfficialDispositionBundleReaderV1(
        bundle_root
    ).read_exact(
        bundle_reference.bundle_identity_sha256,
        expected_manifest_sha256=bundle_reference.manifest_sha256,
    )
    query = DailyMarketTechnicalOfficialDispositionQueryV1.create(
        technical_query=technical_query,
        decision_cutoff=cutoff,
        bundle_output_root=bundle_root,
        bundle_identity_sha256=bundle_reference.bundle_identity_sha256,
        expected_manifest_sha256=bundle_reference.manifest_sha256,
        market_assignment_pin_identity_sha256=market_pin.identity_sha256,
        official_disposal_pin_identity_sha256=disposal_pin.identity_sha256,
        row_scope_filter=("included_processed", "included_pending", "excluded"),
    )
    projection_session = open_daily_market_technical_official_disposition_projection_group_session_v3(
        query
    )
    base_query = DailyMarketTechnicalOfficialDispositionCompositeQueryV1.create(
        query,
        projection_group_session_identity_sha256=projection_session.identity_sha256,
    )
    composite_query = DailyMarketTechnicalOfficialDispositionCompositeQueryV2.create(
        base_query
    )
    result = execute_composite_query_v2(composite_query, projection_session)
    assert bundle_state.reference.bundle_identity_sha256 == bundle_reference.bundle_identity_sha256
    assert projection_session.reader_issued is True
    return result, projection_session


def test_source_selection_keeps_original_tabs_and_does_not_run_queries(qtbot):
    host, workspace, pages = _workspace(qtbot)
    saved, _daily, _nested, price, _snapshot, official, _composite, _h20 = pages
    hidden_details_scroll = QScrollArea(saved)
    hidden_details_scroll.setObjectName("collapsedSavedSourceDetailsScroll")
    hidden_details_scroll.hide()
    workspace.sync_sources()
    original_tabs = host.result_source_tabs
    original_pages = [original_tabs.widget(index) for index in range(original_tabs.count())]

    saved_entry = next(item for item in workspace._sources if item.widget is saved)
    assert workspace.select_source(saved_entry.key)
    assert host.result_source_tabs.currentWidget() is saved
    assert host.result_scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    assert host.result_source_tabs.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Preferred

    price_entry = next(item for item in workspace._sources if item.widget is price)
    assert workspace.select_source(price_entry.key)
    assert host.result_source_tabs.currentWidget() is pages[1]
    assert pages[2].currentWidget() is price
    assert workspace.combo.currentData() == price_entry.key
    assert price.run_count == official.run_count == saved.run_count == 0
    assert host.result_source_tabs is original_tabs
    assert [original_tabs.widget(index) for index in range(original_tabs.count())] == original_pages
    assert host.result_source_tabs.tabBar().isHidden()
    assert pages[2].tabBar().isHidden()
    assert host.result_source_tabs.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Preferred
    assert host.result_scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded


def test_empty_state_keeps_action_and_status_without_decorative_glyphs(qtbot):
    app = QApplication.instance() or QApplication([])
    container = QWidget()
    qtbot.addWidget(container)
    actions = []
    widgets = build_screener_empty_state_panel(
        container, object_name="testEmptyState", icon_symbol="┼╂ ⌕",
        cta_callback=lambda: actions.append("clicked"),
    )
    container.show()
    app.processEvents()
    assert widgets.icon_badge.isHidden()
    assert widgets.icon_badge.text() == ""
    update_screener_empty_state_panel(widgets, source_name="股價條件", verified=False)
    assert widgets.title_label.text() == "尚無結果"
    widgets.cta_button.click()
    assert actions == ["clicked"]
    update_screener_empty_state_panel(widgets, source_name="股價條件", verified=True)
    assert widgets.title_label.text() == "目前沒有符合條件的股票"
    assert widgets.icon_badge.isHidden()


def test_external_navigation_updates_combo_and_keeps_original_callback_surface(qtbot):
    host, workspace, pages = _workspace(qtbot)
    _saved, _daily, _nested, _price, _snapshot, official, _composite, _h20 = pages
    host.result_source_tabs.setCurrentWidget(official)
    entry = next(item for item in workspace._sources if item.widget is official)
    assert workspace.combo.currentData() == entry.key
    assert host.result_source_tabs.widget(host.result_source_tabs.indexOf(official)) is official
    host.result_source_tabs.setCurrentWidget(pages[1])
    snapshot = pages[4]
    pages[2].setCurrentWidget(snapshot)
    nested_entry = next(item for item in workspace._sources if item.widget is snapshot)
    assert workspace.combo.currentData() == nested_entry.key


def test_nested_scroll_source_fills_the_result_viewport(qtbot):
    _host, workspace, pages = _workspace(qtbot)
    composite = pages[-2]
    entry = next(item for item in workspace._sources if item.widget is composite)
    assert workspace.select_source(entry.key)
    assert workspace.tabs.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Ignored
    assert workspace.scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert composite.findChild(QScrollArea).widgetResizable()


def test_funnel_uses_result_counts_and_leaves_missing_denominator_unknown():
    view = SimpleNamespace(
        current_result=None,
        current_page=SimpleNamespace(rows=tuple(range(500)), matching_count=500),
    )
    projection = project_result_funnel(view)
    assert not projection.available
    assert projection.metrics == ()

    counts = SimpleNamespace(
        source_counts=SimpleNamespace(declared_count=40, processed_count=37, pending_count=3),
        price_counts=SimpleNamespace(
            base_matching_count=37,
            pass_count=10,
            fail_count=20,
            unknown_count=7,
            matching_count=10,
        ),
    )
    result = SimpleNamespace(
        query=SimpleNamespace(schema_version="daily-market-technical-universe-price-query.v1"),
        counts=None,
        source_counts=counts.source_counts,
        price_counts=counts.price_counts,
    )
    projection = project_result_funnel(SimpleNamespace(current_result=result, current_page=None))
    assert projection.available
    assert projection.schema == "daily-market-technical-universe-price-query.v1"
    assert projection.source_identity is None
    assert projection.query_identity is None
    assert projection.data_date is None
    assert projection.metrics[0].domain == "來源母體"
    assert projection.metrics[0].denominator == 40
    price_metric = next(item for item in projection.metrics if item.domain == "價格條件")
    assert (price_metric.denominator, price_metric.match, price_metric.no_match, price_metric.unknown) == (
        37, 10, 20, 7
    )


def test_funnel_distribution_bars_are_bounded_exact_and_keep_original_counts(
    qtbot, monkeypatch
):
    _host, workspace, pages = _workspace(qtbot)
    metrics = tuple(
        FunnelMetric(f"條件 {index}", 10, 4, 2, 1, 2, 1)
        for index in range(8)
    ) + (
        FunnelMetric("真零條件", 0, 0, 0, 0, 0, 0),
        FunnelMetric("不一致條件", 5, 1, 1, 1, 1, 0),
        FunnelMetric("缺值條件", None),
    )
    projection = FunnelProjection(
        "synthetic.v1", "2026-10-23", "a" * 12, "b" * 12, metrics, True
    )
    current = [projection]
    monkeypatch.setattr(
        "ui_qt.views.unified_screener_workspace.project_result_funnel",
        lambda _view: current[0],
    )

    page = pages[3]
    key = next(item.key for item in workspace._sources if item.widget is page)
    assert workspace.select_source(key)
    workspace.refresh_funnel()

    bars = workspace.funnel_distribution_rows.findChildren(
        QWidget, "unifiedScreenerDistributionBar"
    )
    assert len(bars) == 6
    assert "真零條件" not in workspace._distribution_rows
    assert "不一致條件" not in workspace._distribution_rows
    assert "缺值條件" not in workspace._distribution_rows
    assert workspace.funnel_details.is_collapsed()
    assert "可能重疊" in workspace.funnel_distribution_notice.text()
    assert "不代表逐步淘汰" in workspace.funnel_distribution_notice.text()
    assert "另有 2 項圖條省略" in workspace.funnel_distribution_notice.text()
    assert "分母為 0 的 1 項保留原始 0 計數" in workspace.funnel_distribution_notice.text()
    assert "符合／不符合／未知 4／2／1" in workspace.funnel_detail_text.text()
    assert "未評估／不適用 2／1" in workspace.funnel_detail_text.text()
    assert "真零條件 0 · 符合／不符合／未知 0／0／0" in workspace.funnel_detail_text.text()
    assert "缺值條件 未提供" in workspace.funnel_detail_text.text()
    assert "來源識別：aaaaaaaaaaaa" in workspace.banner.text()
    assert "查詢識別：bbbbbbbbbbbb" in workspace.banner.text()

    previous_bar = bars[0]
    current[0] = FunnelProjection(
        "synthetic.v1", "2026-10-23", "a" * 12, "c" * 12, metrics, True
    )
    workspace.refresh_funnel()
    updated_bars = workspace.funnel_distribution_rows.findChildren(
        QWidget, "unifiedScreenerDistributionBar"
    )
    assert len(updated_bars) == 6
    assert updated_bars[0] is not previous_bar
    assert "查詢識別：cccccccccccc" in workspace.banner.text()


def test_funnel_distribution_match_colors_do_not_reuse_market_direction_colors():
    colors = {key: color for key, _label, color in _FUNNEL_DISTRIBUTION_STATES}
    market_direction_colors = {
        MIDNIGHT_ANALYST.market_up,
        MIDNIGHT_ANALYST.market_down,
    }

    assert colors["match"] == "#60A5FA"
    assert colors["no_match"] == "#52677E"
    assert colors["match"] not in market_direction_colors
    assert colors["no_match"] not in market_direction_colors


def test_funnel_distribution_bars_clear_on_busy_failure_and_no_result(
    qtbot, monkeypatch
):
    _host, workspace, pages = _workspace(qtbot)
    metric = FunnelMetric("完整條件", 5, 1, 1, 1, 1, 1)
    current = [FunnelProjection("synthetic.v1", None, "a" * 12, "b" * 12, (metric,), True)]
    monkeypatch.setattr(
        "ui_qt.views.unified_screener_workspace.project_result_funnel",
        lambda _view: current[0],
    )
    page = pages[3]
    page.status = QLabel("查詢完成", page)
    key = next(item.key for item in workspace._sources if item.widget is page)
    assert workspace.select_source(key)
    workspace.refresh_funnel()
    assert len(workspace.funnel_distribution_rows.findChildren(
        QWidget, "unifiedScreenerDistributionBar"
    )) == 1
    first_inline = workspace.inline_funnel_bar_slot.itemAt(0).widget()
    workspace.refresh_funnel()
    assert workspace.inline_funnel_bar_slot.itemAt(0).widget() is first_inline

    workspace._on_source_operation_settled(page, "查詢", False)
    assert workspace.inline_funnel_bar_slot.count() == 0
    assert workspace.funnel_distribution_rows.findChildren(
        QWidget, "unifiedScreenerDistributionBar"
    ) == []
    page.status.setText("原結果仍保留")
    workspace._on_source_operation_settled(page, "查詢", True)
    assert len(workspace.funnel_distribution_rows.findChildren(
        QWidget, "unifiedScreenerDistributionBar"
    )) == 1

    page.busy = True
    workspace.refresh_funnel()
    assert workspace.inline_funnel_bar_slot.count() == 0
    assert workspace.funnel_distribution_rows.findChildren(
        QWidget, "unifiedScreenerDistributionBar"
    ) == []
    assert "來源操作進行中" in workspace.funnel.text()
    page.busy = False
    page.status.setText("查詢失敗；原已核驗結果保留。")
    workspace.refresh_funnel()
    assert workspace.funnel_distribution_rows.findChildren(
        QWidget, "unifiedScreenerDistributionBar"
    ) == []
    assert "失敗或取消" in workspace.funnel.text()

    page.status.setText("查詢完成")
    current[0] = FunnelProjection("synthetic.v1", None, "a" * 12, "c" * 12, (), False)
    workspace.refresh_funnel()
    assert workspace.funnel_distribution_rows.findChildren(
        QWidget, "unifiedScreenerDistributionBar"
    ) == []
    assert "此來源尚無已核結果計數" in workspace.funnel_detail_text.text()


@pytest.mark.parametrize(
    "states",
    (
        (("match", 2), ("no_match", -1), ("unknown", 1), ("not_evaluated", 0), ("not_applicable", 0)),
        (("match", 2), ("no_match", 1), ("not_evaluated", 0), ("not_applicable", 0)),
        (("match", 2), ("no_match", True), ("unknown", 1), ("not_evaluated", 0), ("not_applicable", 0)),
    ),
)
def test_invalid_or_incomplete_domain_counts_never_shrink_the_denominator(states):
    result = SimpleNamespace(
        counts=SimpleNamespace(composite_truth_counts=states),
        query=SimpleNamespace(query_identity_sha256="a" * 64),
        source_pins=(),
    )
    projection = project_result_funnel(SimpleNamespace(current_result=result, current_page=None))
    domain = next(item for item in projection.metrics if item.domain == "官方＋技術條件")
    assert domain.denominator is None
    assert domain.match is None
    assert domain.no_match is None
    assert domain.unknown is None


def test_funnel_projects_reader_issued_f07_counts(exact_price_store):
    session = _open_session(exact_price_store)
    query = session.create_query(unknown_price_policy="include")
    result = session.execute(query)
    assert isinstance(result, DailyMarketTechnicalUniversePriceResultV1)
    projection = project_result_funnel(SimpleNamespace(current_result=result, current_page=None))
    source = next(item for item in projection.metrics if item.domain == "來源母體")
    price = next(item for item in projection.metrics if item.domain == "價格條件")
    assert source.denominator == result.source_counts.declared_count
    assert price.denominator == result.price_counts.base_matching_count
    assert (price.match, price.no_match, price.unknown) == (
        result.price_counts.pass_count,
        result.price_counts.fail_count,
        result.price_counts.unknown_count,
    )
    assert projection.data_date == result.query.source.decision_date.isoformat()
    assert projection.source_identity == result.query.source.source_identity_sha256[:12]
    assert projection.query_identity == result.query.query_identity_sha256[:12]


def test_funnel_projects_reader_issued_composite_v2_counts(tmp_path, monkeypatch):
    result, session = _reader_issued_composite_v2_result(tmp_path, monkeypatch)
    projection = project_result_funnel(SimpleNamespace(current_result=result, current_page=None))
    final = next(item for item in projection.metrics if item.domain == "最終條件")
    technical = next(item for item in projection.metrics if item.domain == "技術")
    expected = dict(result.counts.final_truth_counts)
    expected_technical = dict(result.counts.base_composite_counts.technical_truth_counts)
    assert final.denominator == result.counts.declared_count
    assert (final.match, final.no_match, final.unknown) == (
        expected["match"], expected["no_match"], expected["unknown"]
    )
    assert technical.denominator == result.counts.declared_count
    assert (technical.match, technical.no_match, technical.unknown) == (
        expected_technical["match"],
        expected_technical["no_match"],
        expected_technical["unknown"],
    )
    assert projection.data_date == result.query.f17_query.decision_date.isoformat()
    assert projection.source_identity == session.identity_sha256[:12]
    assert projection.query_identity == result.query.query_identity_sha256[:12]
    assert projection.schema == type(result.query).__name__


def test_ml_mode_isolates_h20_source_and_never_merges_its_counts(qtbot):
    host, workspace, pages = _workspace(qtbot)
    h20 = pages[-1]
    host.result_source_tabs.addTab(h20, "個人化 H20")
    workspace.sync_sources()
    normal = pages[-3]
    normal_entry = next(item for item in workspace._sources if item.widget is normal)
    assert workspace.select_source(normal_entry.key)
    assert workspace.set_ml_mode(True)
    h20_entry = next(item for item in workspace._sources if item.widget is h20)
    assert workspace.combo.count() == 1
    assert workspace.combo.itemData(0) == h20_entry.key
    assert workspace.select_source(h20_entry.key)
    assert workspace.tabs.currentWidget() is h20
    assert workspace.select_source(0)
    assert workspace.tabs.currentWidget() is h20
    assert workspace.set_ml_mode(False)
    assert workspace.tabs.currentWidget() is normal
    assert workspace.combo.currentData() == normal_entry.key
    assert workspace.set_ml_mode(True)
    assert workspace.tabs.currentWidget() is h20
    assert h20.run_count == normal.run_count == 0
    assert workspace.set_ml_mode(False)
    assert workspace.tabs.currentWidget() is normal
    assert workspace.combo.count() == sum(not item.ml for item in workspace._sources) + 2
    assert workspace.combo.findData("__unwired_revenue__") == -1
    assert workspace.combo.findData("__unwired_institutional__") >= 0
    assert not workspace.combo.model().item(workspace.combo.findData("__unwired_institutional__")).isEnabled()


def test_real_v4_saved_query_keeps_identity_after_controls_are_collapsed(qtbot, pinned_bookmark, monkeypatch, tmp_path):
    import sqlite3
    import time
    from app_module.daily_market_technical_universe_v4_bookmark import (
        read_daily_market_technical_universe_v4_bookmark,
    )
    import ui_qt.views.daily_market_technical_universe_v4_view as view_module
    from ui_qt.views.daily_market_technical_universe_v4_view import DailyMarketTechnicalUniverseV4View

    def wait_for(predicate):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            QApplication.processEvents()
            if predicate():
                return
            time.sleep(0.005)
        assert predicate(), "原保存查詢未在期限內讀回"

    host, workspace, pages = _workspace(qtbot)
    saved = pinned_bookmark["bookmark"]
    state = read_daily_market_technical_universe_v4_bookmark(saved)
    view = DailyMarketTechnicalUniverseV4View(saved.origin_query.store_output_root)
    pages[2].addTab(view, "原技術來源")
    host.main_splitter.resize(1280, 720)
    host.main_splitter.show()
    workspace.sync_sources()
    key = next(item.key for item in workspace._sources if item.widget is view)
    assert workspace.select_source(key)
    view.restore_bookmark_state(state)
    wait_for(lambda: view._worker is None and view.current_query == saved.origin_query)
    preparation = view.findChild(QWidget, "screenerSourcePreparationDisclosure")
    advanced = view.findChild(QWidget, "screenerAdvancedConditionsDisclosure")
    assert preparation is not None and preparation.is_collapsed()
    assert advanced is not None and advanced.is_collapsed()
    assert view.current_page is state.origin_page
    projection = project_result_funnel(view)
    assert projection.available
    assert projection.data_date == saved.origin_query.decision_date.isoformat()
    assert projection.query_identity == saved.origin_query.query_identity_sha256[:12]
    actual = {metric.domain: metric.denominator for metric in projection.metrics}
    original = state.origin_page.counts
    assert actual == {
        "來源母體": original.declared_count,
        "來源已處理": original.processed_count,
        "尚待處理": original.pending_count,
        "來源排除": original.excluded_count,
        "來源納入": original.included_count,
        "已處理但缺資料": original.missing_data_count,
        "待處理且缺資料": original.missing_data_pending_count,
    }
    workspace.refresh_funnel()
    assert f"來源母體 {original.declared_count}" in workspace.funnel.text()
    assert "此來源尚無已核結果計數" not in workspace.funnel.text()
    assert workspace.funnel_details.is_collapsed()
    assert f"來源母體 {original.declared_count}" in workspace.funnel_detail_text.text()
    assert view.page_size.currentData() == saved.origin_query.page_size
    assert view._selected_row().stock_code == saved.selected_stock_code
    assert view.apply_button.parentWidget() is advanced.parentWidget()
    assert not view.apply_button.isHidden()
    assert view.table.isHidden()
    view.open_selected_stock()
    assert view._worker is None
    previews = []
    view.stockPreviewReady.connect(previews.append)
    view._emit_selected_preview((saved.origin_query, view._selected_row(), state.selected_stock))
    assert previews == []
    database = tmp_path / "formal-monthly.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)")
        connection.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (row.stock_code, "2026-09", "2026-10-05", "observed", "100", "mops.monthly_revenue_static_snapshot", "v1")
            for row in state.origin_page.rows
        ])

    class Calendar:
        def __init__(self, **_kwargs):
            pass

        def read_operation(self, **_kwargs):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def is_official_trading_day(self, day):
            return day.weekday() < 5, "fixture_calendar"

    monkeypatch.setattr(view_module, "TWStockConfig", lambda: SimpleNamespace(
        db_file=database, official_calendar_cache_path=tmp_path / "calendar.json"))
    monkeypatch.setattr(view_module, "OfficialTradingCalendar", Calendar)
    view.apply_query()
    wait_for(lambda: view._worker is None and view._manual_quality is not None)
    assert not view.table.isHidden()
    assert view.current_query.generation_identity_sha256 == saved.origin_query.generation_identity_sha256
    selected = next(index for index, row in enumerate(view.current_page.rows) if row.stock_code == saved.selected_stock_code)
    view.table.selectRow(selected)
    QApplication.processEvents()
    original_page = view.current_page
    view.table.clicked.emit(view.table.currentIndex())
    wait_for(lambda: view._worker is None and workspace.native_results.currentIndex() == 1)
    assert workspace._native_detail_source is view
    assert saved.selected_stock_code in workspace.native_detail_host.findChild(QLabel).text()
    from ui_qt.views.daily_market_technical_stock_v4_view import DailyMarketTechnicalStockV4View
    detail = workspace.native_detail_host.findChild(DailyMarketTechnicalStockV4View)
    assert "期別：2026-09" in detail.evidence.toPlainText()
    assert "可得日：2026-10-05" in detail.evidence.toPlainText()
    assert view._manual_quality.monthly_quality.identity_sha256 in detail.evidence.toPlainText()
    workspace.native_detail_host.findChild(QPushButton).click()
    assert workspace.native_results.currentIndex() == 0
    assert view.current_page is original_page
    assert view._selected_row().stock_code == saved.selected_stock_code
    original_query = view.current_query
    assert view.apply_condition_recipe("macd_golden_cross")
    assert view.current_query is original_query
    assert view._worker is None
    view.apply_button.click()
    wait_for(lambda: view._worker is None and not view._condition_recipe_dirty)
    assert view.current_query.generation_identity_sha256 == saved.origin_query.generation_identity_sha256
    assert view.stock_filter.text() == ""
    assert set(view.current_query.stock_filter) == {row.stock_code for row in state.origin_page.rows}
    assert view.current_query.rule_state_filters != saved.origin_query.rule_state_filters
    macd_query = view.current_query
    macd_count = view.screener_workflow_lens_count("macd_golden_cross")
    assert type(macd_count) is int
    assert view.apply_condition_recipe("kd_golden_cross")
    view.apply_button.click()
    wait_for(lambda: view._worker is None and not view._condition_recipe_dirty)
    kd_count = view.screener_workflow_lens_count("kd_golden_cross")
    assert type(kd_count) is int
    assert view.screener_workflow_lens_count("macd_golden_cross") == macd_count
    monkeypatch.setattr(view, "_start", lambda *_args, **_kwargs: pytest.fail("不應重新查詢已完成組合"))
    workspace._select_lens("macd_golden_cross")
    assert view.current_query == macd_query
    assert view._worker is None
    assert view.screener_workflow_lens_count("kd_golden_cross") == kd_count
    workspace._select_lens("all")
    assert "一鍵查詢各組合" in workspace.combined_panel.status.text()
    assert view._worker is None
    view.stock_filter.setText("1234")
    assert view.screener_workflow_lens_count("macd_golden_cross") is None
    assert not view.screener_workflow_select_cached_lens("kd_golden_cross")
    view._show_page(state.origin_page)
    assert view._read_session is None
    assert not view._lens_results
    view.begin_shutdown()


@pytest.mark.parametrize("invalid", (None, -1, True))
def test_flat_population_missing_data_is_unknown_not_zero(invalid):
    page = SimpleNamespace(
        counts=SimpleNamespace(declared_count=20, processed_count=17,
                               included_count=19, pending_count=2, excluded_count=1,
                               missing_data_count=invalid),
        rows=(object(),),
    )
    projection = project_result_funnel(SimpleNamespace(current_page=page))
    counts = {item.domain: item.denominator for item in projection.metrics}
    assert counts["來源母體"] == 20
    assert counts["已處理但缺資料"] is None
    assert counts["待處理且缺資料"] is None


def test_source_preparation_disclosure_preserves_original_controls_and_explicit_action(qtbot):
    _host, workspace, pages = _workspace(qtbot)
    price = pages[3]
    group = QGroupBox("原保存來源", price)
    group.setObjectName("screenerSourcePreparation")
    group_layout = QVBoxLayout(group)
    original_load = QPushButton("核驗原來源", group)
    original_load.clicked.connect(price.run_query)
    group_layout.addWidget(original_load)
    price.layout().insertWidget(0, group)
    pins = QLabel("原來源完整識別", price)
    price.source_pins = pins
    price.layout().insertWidget(1, pins)
    filters = QGroupBox("原條件", price)
    filters.setObjectName("screenerAdvancedConditions")
    filter_layout = QVBoxLayout(filters)
    selected_rule = QComboBox(filters)
    selected_rule.addItem("原規則符合", "original-rule-match")
    filter_layout.addWidget(selected_rule)
    original_apply = QPushButton("套用全域查詢", filters)
    original_apply.clicked.connect(price.run_query)
    filter_layout.addWidget(original_apply)
    price.apply_button = original_apply
    price.layout().insertWidget(2, filters)
    key = next(item.key for item in workspace._sources if item.widget is price)
    assert workspace.select_source(key)
    disclosure = price.findChild(QWidget, "screenerSourcePreparationDisclosure")
    assert disclosure is not None and disclosure.is_collapsed()
    assert disclosure.toggle_button.maximumWidth() > 48
    assert group.parentWidget() is disclosure.content_widget
    assert pins.parentWidget() is disclosure.content_widget
    advanced = price.findChild(QWidget, "screenerAdvancedConditionsDisclosure")
    assert advanced is not None and advanced.is_collapsed()
    assert filters.parentWidget() is advanced.content_widget
    assert original_apply.parentWidget() is price
    assert selected_rule.currentData() == "original-rule-match"
    assert price.run_count == 0
    disclosure.toggle_button.click()
    assert not group.isHidden()
    assert price.run_count == 0
    original_load.click()
    assert price.run_count == 1
    original_apply.click()
    assert price.run_count == 2
    assert workspace.select_source(key)
    assert len(price.findChildren(QWidget, "screenerSourcePreparationDisclosure")) == 1
    assert workspace.combo.currentData() == key


def test_first_screen_entry_opens_technical_source_preparation_without_selecting_or_running(qtbot):
    _host, workspace, pages = _workspace(qtbot)

    class _TechnicalPage(_Page):
        pass

    page = _TechnicalPage("dailyTechnicalV4SourceEntry")
    page_layout = QVBoxLayout(page)
    source_group = QGroupBox("已保存來源", page)
    source_group.setObjectName("screenerSourcePreparation")
    source_layout = QVBoxLayout(source_group)
    page.sources = QComboBox(source_group)
    page.sources.addItem("請明確選擇版本", None)
    source_layout.addWidget(page.sources)
    refresh = QPushButton("查詢保存版本", source_group)
    load = QPushButton("嚴格核驗並讀取", source_group)
    refresh.clicked.connect(page.run_query)
    load.clicked.connect(page.run_query)
    source_layout.addWidget(refresh)
    source_layout.addWidget(load)
    page_layout.addWidget(source_group)
    page.current_query = object()
    page.workflow_source_summary = lambda: "已核驗：測試來源｜決策日 2026-10-01"
    page.workflow_conditions_summary = lambda: "MA5／MA20 金叉：符合"
    pending_query = [False]
    page.workflow_has_unapplied_query_changes = lambda: pending_query[0]
    page.workflow_results_summary = lambda: (
        "條件已變更，尚未查詢；結果表位於下方。"
        if pending_query[0]
        else "查詢完成：符合 1 筆；結果表位於下方。"
    )
    conditions = QGroupBox("條件控制", page)
    conditions.setObjectName("screenerAdvancedConditions")
    conditions_layout = QVBoxLayout(conditions)
    page.rule_filter_container = QWidget(conditions)
    conditions_layout.addWidget(page.rule_filter_container)
    apply_calls = []
    page.apply_button = QPushButton("套用全域查詢", conditions)
    page.apply_button.clicked.connect(lambda: apply_calls.append(True))
    conditions_layout.addWidget(page.apply_button)

    def apply_query() -> None:
        apply_calls.append(True)
        page.run_count += 1
    page.apply_query = apply_query
    page_layout.addWidget(conditions)
    page.table = QTableView(page)
    page_layout.addWidget(page.table)
    pages[2].addTab(page, "每日技術規則研究")
    workspace._CONDITION_RECIPE_SOURCE = (type(page).__module__, type(page).__name__)
    workspace._QUERY_ACTIONS = {
        (type(page).__module__, type(page).__name__): ("current_query", "apply_query")
    }
    workspace.sync_sources()
    assert workspace.select_widget(page)

    entry = workspace.technical_source_entry_button
    assert not entry.isHidden()
    assert entry.isEnabled()
    assert "不會替你選版本" in entry.toolTip()
    entry.click()

    preparation = page.findChild(QWidget, "screenerSourcePreparationDisclosure")
    assert preparation is not None
    assert not preparation.is_collapsed()
    assert pages[2].currentWidget() is page
    assert page.sources.currentData() is None
    assert "已核驗：測試來源" in workspace.workflow_data_status.text()
    assert "MA5／MA20 金叉：符合" in workspace.workflow_condition_status.text()
    assert "查詢完成" in workspace.workflow_results_status.text()
    assert workspace.workflow_condition_button.isEnabled()
    workspace.workflow_condition_button.click()
    conditions_disclosure = page.findChild(
        QWidget, "screenerAdvancedConditionsDisclosure"
    )
    assert conditions_disclosure is not None
    assert not conditions_disclosure.is_collapsed()
    assert page.run_count == 0

    pending_query[0] = True
    workspace.refresh_workflow()
    assert "尚未查詢" in workspace.workflow_results_status.text()
    assert workspace.workflow_results_button.text() == "執行查詢"
    workspace.workflow_results_button.click()
    assert not conditions_disclosure.is_collapsed()
    assert apply_calls == [True]
    assert page.run_count == 1
    assert workspace.combo.currentData() == next(
        source.key for source in workspace._sources if source.widget is page
    )


def test_provider_workflow_keeps_result_and_selected_versions_distinct(qtbot):
    _host, workspace, pages = _workspace(qtbot)

    class _ProviderPage(_Page):
        def __init__(self):
            super().__init__("providerSource")
            self.target = QWidget(self)
            self.opened = []
            self.snapshot = ScreenerWorkflowSnapshot(
                source_state="verified", source_summary="已核驗保存來源",
                workflow_mode="configure_then_verify_query",
                result_version=ScreenerVersionIdentity("11/10 版", "2026-11-10", "old"),
                selected_version=ScreenerVersionIdentity("11/11 版", "2026-11-11", "new"),
                quality="未知", conditions_summary="價格條件",
                conditions_changed=None, query_state="unknown", results_summary="通過篩選 42 檔",
            )

        def screener_workflow_snapshot(self):
            return self.snapshot

        def screener_workflow_target(self, stage):
            return self.target

        def screener_workflow_open(self, stage):
            self.opened.append(stage)
            return True

        def screener_workflow_execute(self):
            self.run_count += 1
            return True

    page = _ProviderPage()
    pages[2].addTab(page, "測試來源")
    workspace._RECIPE_CLASSES = {
        **workspace._RECIPE_CLASSES,
        "price_universe": (type(page).__module__, type(page).__name__),
    }
    workspace.sync_sources()
    assert workspace.select_recipe("price_universe")
    assert workspace.condition_recipe_state.isHidden()
    assert workspace.source_route_choices.isHidden()
    assert "目前研究資料" in workspace.source_route_group_label.text()
    assert workspace.source_choices_toggle.text() == "更換研究資料"
    assert page.run_count == 0
    workspace.source_choices_toggle.click()
    assert not workspace.source_route_choices.isHidden()
    assert "結果使用：11/10 版" in workspace.workflow_data_status.text()
    assert "決策日 2026-11-10" in workspace.workflow_data_status.text()
    assert "來源狀態：保存來源已核驗" in workspace.workflow_data_status.text()
    assert "清單選取：11/11 版" in workspace.workflow_data_status.text()
    assert "選取版本與目前結果不同" in workspace.workflow_data_status.text()
    # 新工作區不因結果到達而自動收合；明確使用舊流程控制時仍可操作。
    assert workspace.drawer.isHidden()
    assert "條件變更狀態未知" in workspace.context_header.notice_label.accessibleName()
    workspace._collapse_compact_workflow()
    assert workspace.workflow_panel.isHidden()
    assert not workspace.workflow_compact_bar.isHidden()
    assert "選取版本與目前結果不同" in workspace.workflow_compact_summary.text()
    assert "條件變更狀態未知" in workspace.workflow_compact_summary.text()
    assert "通過篩選 42 檔" in workspace.workflow_compact_summary.text()
    assert "資料與版本" in workspace.workflow_compact_summary.text()
    assert workspace.more_source_options.isHidden()
    assert workspace.funnel_details.isHidden()
    assert workspace.source_details.isHidden()
    workspace.workflow_compact_results_button.click()
    assert page.opened == ["results"]
    assert page.run_count == 0
    workspace.workflow_expand_button.click()
    assert not workspace.workflow_panel.isHidden()
    assert workspace.workflow_compact_bar.isHidden()
    assert not workspace.more_source_options.isHidden()
    assert workspace.funnel_details.isHidden()
    workspace.context_header.funnel_button.click()
    assert workspace.drawer.active_page == "funnel"
    assert not workspace.funnel_details.isHidden()
    workspace.drawer.close_panel()
    assert not workspace.source_details.isHidden()
    workspace.workflow_collapse_button.click()
    assert workspace.workflow_panel.isHidden()
    assert workspace.technical_source_entry_button.text() == "前往核驗所選版本（2026-11-11）"
    assert "條件變更狀態未知" in workspace.workflow_condition_status.text()
    assert workspace.workflow_results_button.text() == "用目前結果版本重新查詢（2026-11-10）"
    workspace.workflow_condition_button.click()
    assert page.opened == ["results", "conditions"]
    assert page.run_count == 0
    workspace.workflow_results_button.click()
    assert page.run_count == 1
    page.snapshot = replace(
        page.snapshot,
        selected_version=ScreenerVersionIdentity("候選版", "2026-11-10", None),
        query_state="cancelled", results_summary="已取消；原結果保留。",
    )
    workspace.refresh_workflow()
    assert "無法確認選取版本是否與結果相同" in workspace.workflow_data_status.text()
    assert "本次操作已取消；下方保留原結果" in workspace.workflow_results_status.text()
    assert "已取消；原結果保留" in workspace.workflow_results_status.text()
    assert "無法確認選取版本是否與結果相同" in workspace.workflow_compact_summary.text()
    assert "本次操作已取消；下方保留原結果" in workspace.workflow_compact_summary.text()
    assert workspace.workflow_results_button.isEnabled()
    page.snapshot = replace(
        page.snapshot, source_state="not_loaded", result_version=None,
        query_state="not_ready", conditions_changed=None,
    )
    workspace.refresh_workflow()
    assert workspace.workflow_condition_button.isEnabled()
    assert workspace.workflow_results_button.text() == "前往核驗所選版本"
    workspace.workflow_results_button.click()
    assert page.opened[-1] == "source"
    assert page.run_count == 1
    page.snapshot = replace(page.snapshot, workflow_mode="verify_then_query")
    workspace.refresh_workflow()
    assert not workspace.workflow_condition_button.isEnabled()


@pytest.mark.parametrize("source_name", ("composite", "revenue"))
def test_real_sources_keep_empty_preparation_section_compact(qtbot, source_name):
    from ui_qt.views.daily_market_technical_official_disposition_composite_view_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewV2,
    )
    from ui_qt.views.daily_market_technical_official_disposition_revenue_view import (
        DailyMarketTechnicalOfficialDispositionRevenueView,
    )

    host, workspace, pages = _workspace(qtbot)
    view = (
        DailyMarketTechnicalOfficialDispositionCompositeViewV2()
        if source_name == "composite"
        else DailyMarketTechnicalOfficialDispositionRevenueView()
    )
    pages[2].addTab(view, source_name)
    host.main_splitter.resize(1280, 720)
    host.main_splitter.show()
    workspace.sync_sources()
    assert workspace.select_widget(view)
    QApplication.processEvents()
    preparation = view.findChild(QWidget, "screenerSourcePreparationDisclosure")
    assert preparation is not None
    assert preparation.is_collapsed()
    assert preparation.height() <= preparation.sizeHint().height() + 12
    assert view.results_stack.isHidden()
    assert not view.empty_page_spacer.isHidden()


def test_real_price_source_result_action_reveals_table(qtbot, exact_price_store):
    from PySide6.QtCore import QPoint
    from tests.test_ui_qt_daily_market_technical_universe_price_view_v1 import _entry_index, _wait
    from ui_qt.views.daily_market_technical_universe_price_view_v1 import (
        DailyMarketTechnicalUniversePriceV1View,
    )

    host, workspace, pages = _workspace(qtbot)
    view = DailyMarketTechnicalUniversePriceV1View(exact_price_store["store_root"])
    pages[2].addTab(view, "價格研究")
    host.main_splitter.resize(1280, 720)
    host.main_splitter.show()
    workspace.sync_sources()
    assert workspace.select_widget(view)
    view.refresh_sources()
    _wait(QApplication.instance(), lambda: not view.busy)
    view.sources.setCurrentIndex(_entry_index(view, "complete"))
    view.load_selected_source()
    _wait(QApplication.instance(), lambda: not view.busy)
    assert view.current_page is not None and view.current_page.rows
    workspace.refresh_workflow()
    workspace.workflow_results_button.click()
    QApplication.processEvents()
    assert host.main_splitter.size() == QSize(1280, 720)
    top_left = view.table.mapTo(host.result_scroll.viewport(), QPoint(0, 0))
    assert host.result_scroll.viewport().rect().contains(top_left)
    page = view.current_page
    first = page.rows[0].technical_row.stock_code
    assert view.select_stock_code(first)
    view.table.clicked.emit(view.table.currentIndex())
    _wait(QApplication.instance(), lambda: not view.busy)
    QApplication.processEvents()
    assert workspace.native_results.currentIndex() == 1
    assert workspace._native_detail_source is view
    assert view.current_page is page
    assert workspace.native_detail_host.findChild(QPushButton, "priceStockOpenLatestResearch") is not None
    detail = workspace.native_detail_layout.itemAt(0).widget()
    workspace._return_native_detail(view, object())
    assert workspace.native_results.currentIndex() == 1
    host.main_splitter.resize(1500, 720)
    QApplication.processEvents()
    assert workspace.native_results.width() >= 760
    assert workspace.result_pages.isVisible() and detail.isVisible()
    host.main_splitter.resize(640, 720)
    QApplication.processEvents()
    assert workspace.native_results.width() < 760
    assert workspace.result_pages.isHidden() and detail.isVisible()
    assert view.current_page is page
    detail.return_button.click()
    assert workspace.native_results.currentIndex() == 0
    assert not workspace.result_pages.isHidden()
    assert view.current_page is page
    assert view._selected_row().technical_row.stock_code == first
    host.main_splitter.resize(1280, 720)
    QApplication.processEvents()
    view.table.clicked.emit(view.table.currentIndex())
    assert view._worker is not None
    assert workspace.select_widget(pages[0])
    _wait(QApplication.instance(), lambda: not view.busy)
    assert workspace.native_results.currentIndex() == 0
    assert workspace._native_detail_source is None


def _apply_optional_screener_theme():
    import os
    if os.environ.get("SCREENER_APPLY_THEME") == "1":
        from PySide6.QtGui import QFont
        from ui_qt.theme import build_global_stylesheet
        from ui_qt.theme.fonts import preferred_qt_chinese_font_family, register_qt_chinese_fonts
        app = QApplication.instance() or QApplication([])
        app.setStyle("Fusion")
        family = preferred_qt_chinese_font_family(register_qt_chinese_fonts())
        if family:
            app.setFont(QFont(family, app.font().pointSize()))
        app.setStyleSheet(build_global_stylesheet())


def test_scaled_price_source_keeps_ten_rows_of_viewport(qtbot, exact_price_store):
    import os
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from tests.test_ui_qt_daily_market_technical_universe_price_view_v1 import _entry_index, _wait
    from ui_qt.views.daily_market_technical_universe_price_view_v1 import DailyMarketTechnicalUniversePriceV1View

    scale = float(os.environ.get("QT_SCALE_FACTOR", "1"))
    physical_width = int(os.environ.get("SCREENER_TEST_PHYSICAL_WIDTH", "1280"))
    physical_height = int(os.environ.get("SCREENER_TEST_PHYSICAL_HEIGHT", "720"))
    _apply_optional_screener_theme()
    host, workspace, pages = _workspace(qtbot)
    view = DailyMarketTechnicalUniversePriceV1View(exact_price_store["store_root"])
    pages[2].addTab(view, "價格研究")
    host.main_splitter.resize(round(physical_width / scale), round(physical_height / scale))
    host.main_splitter.show()
    workspace.sync_sources()
    assert workspace.select_widget(view)
    view.refresh_sources()
    _wait(QApplication.instance(), lambda: not view.busy)
    view.sources.setCurrentIndex(_entry_index(view, "complete"))
    view.load_selected_source()
    _wait(QApplication.instance(), lambda: not view.busy)
    workspace.refresh_workflow()
    workspace.workflow_results_button.click()
    QApplication.processEvents()
    QTest.qWait(50)
    assert abs(host.main_splitter.devicePixelRatioF() - scale) < 0.01
    assert host.main_splitter.height() == round(physical_height / scale)
    table_top = view.table.viewport().mapTo(host.main_splitter, QPoint(0, 0)).y()
    table_bottom = table_top + view.table.viewport().height()
    outer_top = host.result_scroll.viewport().mapTo(host.main_splitter, QPoint(0, 0)).y()
    outer_bottom = outer_top + host.result_scroll.viewport().height()
    visible = min(table_bottom, outer_bottom, host.main_splitter.height()) - max(table_top, outer_top, 0)
    assert table_top <= outer_top + view.table.horizontalHeader().height() + 30
    capture_path = os.environ.get("SCREENER_CAPTURE_PATH")
    if capture_path:
        assert host.main_splitter.grab().save(capture_path)
    assert visible >= 10 * view.table.verticalHeader().defaultSectionSize(), (
        f"table={table_top}:{table_bottom}, outer={outer_top}:{outer_bottom}, "
        f"bar={host.result_scroll.verticalScrollBar().value()}/{host.result_scroll.verticalScrollBar().maximum()}, "
        f"tab={workspace.tabs.size()}/{workspace.tabs.minimumSizeHint()}"
    )
    assert "非推薦" in workspace.context_header.notice_label.text()
    table_position = view.table.mapTo(host.main_splitter, QPoint(0, 0))
    scroll_position = host.result_scroll.verticalScrollBar().value()
    current_query = view.current_query
    workspace.context_header.conditions_button.click()
    QApplication.processEvents()
    QTest.qWait(50)
    assert workspace.drawer.active_page == "conditions"
    assert workspace.drawer._borrowed is not None
    assert view.current_query == current_query and not view.busy
    assert view.table.mapTo(host.main_splitter, QPoint(0, 0)) == table_position
    assert host.result_scroll.verticalScrollBar().value() == scroll_position
    workspace.drawer.close_panel()
    QApplication.processEvents()
    QTest.qWait(50)
    assert view.table.mapTo(host.main_splitter, QPoint(0, 0)) == table_position
    assert host.result_scroll.verticalScrollBar().value() == scroll_position
    advanced = view.findChild(QWidget, "screenerAdvancedConditionsDisclosure")
    assert advanced is not None
    advanced.set_collapsed(False)
    view.query_controls_toggle.setChecked(True)
    QApplication.processEvents()
    host.result_scroll.ensureWidgetVisible(view.table, 0, 0)
    QTest.qWait(50)
    assert view.controls_group.isVisible()
    expanded_table_position = view.table.mapTo(host.main_splitter, QPoint(0, 0))
    expanded_scroll_position = host.result_scroll.verticalScrollBar().value()
    workspace.context_header.conditions_button.click()
    QApplication.processEvents()
    QTest.qWait(50)
    assert workspace.drawer._borrowed is not None
    assert view.table.mapTo(host.main_splitter, QPoint(0, 0)) == expanded_table_position
    assert host.result_scroll.verticalScrollBar().value() == expanded_scroll_position
    workspace.drawer.close_panel()
    QApplication.processEvents()
    QTest.qWait(50)
    assert view.table.mapTo(host.main_splitter, QPoint(0, 0)) == expanded_table_position
    assert host.result_scroll.verticalScrollBar().value() == expanded_scroll_position
    host.main_splitter.close()


def test_revenue_result_alignment_inside_nested_scroll(qtbot):
    from PySide6.QtCore import QPoint
    from ui_qt.views.daily_market_technical_official_disposition_revenue_view import DailyMarketTechnicalOfficialDispositionRevenueView

    _apply_optional_screener_theme()
    host, workspace, pages = _workspace(qtbot)
    view = DailyMarketTechnicalOfficialDispositionRevenueView()
    pages[2].addTab(view, "月營收")
    host.main_splitter.resize(853, 480)
    host.main_splitter.show()
    workspace.sync_sources()
    assert workspace.select_widget(view)
    assert view.status_label.parentWidget() is view.page_body
    assert not view.status_label.isHidden()
    view.source_setup_toggle.setChecked(False)
    view.query_controls_toggle.setChecked(False)
    view.results_stack.show()
    view.empty_page_spacer.hide()
    QApplication.processEvents()
    view.page_body.setMinimumHeight(0)
    source = next(item for item in workspace._sources if item.widget is view)
    workspace._ensure_source_target_visible(source, view.results_table, align_top=True)
    QApplication.processEvents()
    table_top = view.results_table.viewport().mapTo(host.main_splitter, QPoint()).y()
    table_bottom = table_top + view.results_table.viewport().height()
    inner_top = view.page_scroll.viewport().mapTo(host.main_splitter, QPoint()).y()
    inner_bottom = inner_top + view.page_scroll.viewport().height()
    visible = min(table_bottom, inner_bottom, host.main_splitter.height()) - max(table_top, inner_top, 0)
    bar = view.page_scroll.verticalScrollBar()
    parent = view.page_scroll
    ancestry = []
    while parent is not None:
        ancestry.append(f"{parent.metaObject().className()}:{parent.objectName()}:{parent.geometry()}")
        parent = parent.parentWidget()
    assert bar.maximum() > 0
    assert visible >= 10 * view.results_table.verticalHeader().defaultSectionSize(), (
        f"table={table_top}:{table_bottom}, inner={inner_top}:{inner_bottom}, "
        f"bar={bar.value()}/{bar.maximum()}, body={view.page_body.size()}, "
        f"result={view.results_stack.size()}, table_visible={view.results_table.isVisible()}, "
        f"ancestry={ancestry}"
    )
    host.main_splitter.close()


def test_real_composite_source_workspace_tracks_verified_result(qtbot, bundle_fixture):
    import os
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from tests.test_ui_qt_technical_official_composite_view_v2 import _open_selected_bundle
    from ui_qt.views.daily_market_technical_official_disposition_composite_view_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewV2,
    )

    _apply_optional_screener_theme()
    host, workspace, pages = _workspace(qtbot)
    view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(bundle_fixture.bundle_root)
    pages[2].addTab(view, "股價條件")
    scale = float(os.environ.get("SCREENER_TEST_PHYSICAL_SCALE", "1"))
    target_size = QSize(round(1280 / scale), round(720 / scale))
    host.main_splitter.resize(target_size)
    host.main_splitter.show()
    assert abs(host.main_splitter.devicePixelRatioF() - scale) < 0.01
    workspace.sync_sources()
    assert workspace.select_widget(view)
    assert view.status_label.parentWidget() is view.page_scroll.widget()
    assert not view.status_label.isHidden()
    outcomes = []
    view.operationSettled.connect(lambda kind, success: outcomes.append((kind, success)))
    _open_selected_bundle(QApplication.instance(), view, outcomes)
    workspace.refresh_workflow()
    result = view.current_result
    assert result is not None
    assert "結果使用：已核結果" in workspace.workflow_data_status.text()
    assert f"通過篩選：{result.visible_count} 檔" in workspace.workflow_results_status.text()
    assert "可得時間未知" in workspace.workflow_data_status.text()
    assert workspace.workflow_results_button.text() == "查看目前結果"
    QApplication.processEvents()
    assert workspace.drawer.isHidden()
    assert "可得時間未知" in workspace.workflow_compact_summary.text()
    before_geometry = workspace.scroll.geometry()
    workspace.context_header.source_button.click()
    QApplication.processEvents()
    assert workspace.drawer.active_page == "source"
    assert workspace.scroll.geometry() == before_geometry
    workspace.drawer.close_panel()
    QApplication.processEvents()
    workspace.workflow_results_button.click()
    QApplication.processEvents()
    QTest.qWait(50)
    assert host.main_splitter.size() == target_size
    top_left = view.results_table.mapTo(host.result_scroll.viewport(), QPoint(0, 0))
    assert host.result_scroll.viewport().rect().contains(top_left)
    table_top = view.results_table.viewport().mapTo(host.main_splitter, QPoint(0, 0)).y()
    table_bottom = table_top + view.results_table.viewport().height()
    outer_top = host.result_scroll.viewport().mapTo(host.main_splitter, QPoint(0, 0)).y()
    outer_bottom = outer_top + host.result_scroll.viewport().height()
    inner_top = view.page_scroll.viewport().mapTo(host.main_splitter, QPoint(0, 0)).y()
    inner_bottom = inner_top + view.page_scroll.viewport().height()
    visible_height = min(table_bottom, outer_bottom, inner_bottom, host.main_splitter.height()) - max(table_top, outer_top, inner_top, 0)
    assert visible_height >= 10 * view.results_table.verticalHeader().defaultSectionSize()
    assert view.current_result is result
    view.price_min_input.setText("100")
    workspace.refresh_workflow()
    assert "條件曾變更" in workspace.workflow_condition_status.text()
    assert view.current_result is result


def test_real_revenue_source_workspace_tracks_verified_result(
    qtbot, bundle_fixture, monthly_source_reference, tmp_path,
):
    import os
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from tests.test_ui_qt_daily_market_technical_official_disposition_revenue_view import (
        _wait_for_operation,
    )
    from ui_qt.views.daily_market_technical_official_disposition_revenue_view import (
        DailyMarketTechnicalOfficialDispositionRevenueView,
    )

    reference_path = tmp_path / "reference.json"
    reference_path.write_text(monthly_source_reference.to_json(), encoding="utf-8")
    operations = tmp_path / "operations"
    operations.mkdir()
    _apply_optional_screener_theme()
    host, workspace, pages = _workspace(qtbot)
    view = DailyMarketTechnicalOfficialDispositionRevenueView(
        bundle_output_root=bundle_fixture.bundle_root,
        monthly_reference_path=reference_path,
        operation_root_parent=operations,
    )
    pages[2].addTab(view, "月營收")
    scale = float(os.environ.get("SCREENER_TEST_PHYSICAL_SCALE", "1"))
    target_size = QSize(round(1280 / scale), round(720 / scale))
    host.main_splitter.resize(target_size)
    host.main_splitter.show()
    assert abs(host.main_splitter.devicePixelRatioF() - scale) < 0.01
    workspace.sync_sources()
    assert workspace.select_widget(view)
    outcomes = []
    view.operationSettled.connect(lambda kind, success: outcomes.append((kind, success)))
    view.refresh_catalog()
    _wait_for_operation(QApplication.instance(), outcomes, 0, expected_kind="盤點保存來源 metadata")
    view.catalog_list.setCurrentRow(0)
    view.open_selected_candidate()
    _wait_for_operation(QApplication.instance(), outcomes, 1, expected_kind="核驗雙來源並執行全母體查詢")
    workspace.refresh_workflow()
    result = view.current_result
    assert result is not None
    assert "結果使用" in workspace.workflow_data_status.text()
    assert workspace.workflow_data_status.text().count("決策日 2026-10-07") == 2
    assert "月營收版本待核對" in workspace.workflow_data_status.text()
    assert "無法確認選取版本是否與結果相同" in workspace.workflow_data_status.text()
    assert f"政策後可見 {result.counts.visible_count} 檔" in workspace.workflow_results_status.text()
    assert "可得時間未知" in workspace.workflow_data_status.text()
    assert workspace.workflow_results_button.text() == "查看目前結果"
    assert workspace.drawer.isHidden()
    assert "無法確認選取版本是否與結果相同" in workspace.workflow_compact_summary.text()
    assert "可得時間未知" in workspace.workflow_compact_summary.text()
    assert workspace.workflow_results_button.isEnabled()
    workspace.workflow_results_button.click()
    assert workspace._pending_reveal is not None
    QApplication.processEvents()
    assert workspace._pending_reveal is None
    QTest.qWait(50)
    assert host.main_splitter.size() == target_size
    top_left = view.results_table.mapTo(host.result_scroll.viewport(), QPoint(0, 0))
    assert host.result_scroll.viewport().rect().contains(top_left)
    table_top = view.results_table.viewport().mapTo(host.main_splitter, QPoint(0, 0)).y()
    table_bottom = table_top + view.results_table.viewport().height()
    outer_top = host.result_scroll.viewport().mapTo(host.main_splitter, QPoint(0, 0)).y()
    outer_bottom = outer_top + host.result_scroll.viewport().height()
    inner_top = view.page_scroll.viewport().mapTo(host.main_splitter, QPoint(0, 0)).y()
    inner_bottom = inner_top + view.page_scroll.viewport().height()
    visible_height = min(table_bottom, outer_bottom, inner_bottom, host.main_splitter.height()) - max(table_top, outer_top, inner_top, 0)
    assert visible_height >= 10 * view.results_table.verticalHeader().defaultSectionSize(), (
        f"table={table_top}:{table_bottom}, outer={outer_top}:{outer_bottom}, "
        f"inner={inner_top}:{inner_bottom}, host={host.main_splitter.size()}, "
        f"compact={workspace.workflow_compact_bar.size()}, scroll={workspace.scroll.size()}, "
        f"bar={view.page_scroll.verticalScrollBar().value()}/{view.page_scroll.verticalScrollBar().maximum()}, "
        f"body={view.page_body.size()}, body_hint={view.page_body.minimumSizeHint()}, "
        f"body_min={view.page_body.minimumSize()}, body_layout={view.page_body.layout().minimumSize()}, "
        f"split={view.workspace_splitter.size()}/{view.workspace_splitter.minimumSizeHint()}, "
        f"result={view.results_stack.size()}/{view.results_stack.minimumSizeHint()}"
    )
    assert len(outcomes) == 2
    workspace.context_header.conditions_button.click()
    QApplication.processEvents()
    assert workspace.drawer.active_page == "conditions"
    assert workspace.drawer.conditions_layout.indexOf(view.filter_panel) >= 0
    assert len(outcomes) == 2
    workspace.drawer.close_panel()
    QApplication.processEvents()
    assert workspace.drawer.active_page == ""
    assert len(outcomes) == 2
    assert view.current_result is result
    view.yoy_threshold_input.setText("20")
    workspace.refresh_workflow()
    assert "條件曾變更" in workspace.workflow_condition_status.text()
    assert view.current_result is result


def test_quick_routes_require_exact_mounted_source_class_and_show_missing_reason(qtbot):
    _host, workspace, _pages = _workspace(qtbot)
    assert workspace.entry_guidance.objectName() == "unifiedScreenerEntryGuidance"
    assert "選研究資料" in workspace.entry_guidance.text()
    assert "各來源的核驗順序不同" in workspace.entry_guidance.text()
    assert workspace.technical_source_entry_button.text() == "前往來源核驗區"
    assert workspace.source_details.is_collapsed()
    assert workspace.source_details.title_label.text() == "資料日期、來源版本與可用條件"
    assert workspace.source_details.toggle_button.maximumWidth() > 48
    assert workspace.more_source_options.title_label.text() == "其他研究來源（進階）"
    assert workspace.more_source_options.is_collapsed()
    assert workspace.more_source_options.content_layout.indexOf(workspace.source_selector_label) >= 0
    assert workspace.more_source_options.content_layout.indexOf(workspace.combo) >= 0
    assert workspace.host.layout().indexOf(workspace.combo) < 0
    original_key = workspace.combo.currentData()
    workspace.source_details.toggle_button.click()
    assert not workspace.source_details.is_collapsed()
    assert workspace.combo.currentData() == original_key
    assert all(page.run_count == 0 for page in _pages if isinstance(page, _Page))
    assert "主要研究來源" in workspace.source_route_group_label.text()
    assert "非推薦" in workspace.source_route_group_label.text()
    assert "篩選用，非推薦" in workspace.condition_recipe_group_label.text()
    assert workspace.condition_recipe_buttons["ma5_20_golden_cross"].text() == "均線｜MA5 上穿 MA20"
    assert workspace.condition_recipe_buttons["kd_golden_cross"].text() == "KD｜K 上穿 D"
    assert workspace.condition_recipe_buttons["macd_golden_cross"].text() == "MACD｜快線上穿訊號線"
    assert "條件：MACD 快線" in workspace.condition_recipe_buttons["macd_golden_cross"].toolTip()
    assert workspace.combo.accessibleName() == "選擇其他研究資料來源"
    assert workspace.source_selector_label.text() == "完整研究來源清單"
    assert workspace.quick_routes.spacing() == 4
    assert "取代全部技術規則篩選" in workspace.condition_recipe_hint.text()
    assert "來源、股票與排序等非規則條件保留" in workspace.condition_recipe_hint.text()
    assert "按下後會使用目前已核驗的來源執行查詢" in workspace.condition_recipe_hint.text()
    assert workspace.quick_routes.indexOf(workspace.condition_recipe_hint) + 1 == (
        workspace.quick_routes.indexOf(workspace.disabled_note)
    )
    assert all(button.isHidden() for button in workspace.condition_recipe_buttons.values())
    assert workspace.condition_recipe_state.isHidden() is False
    assert workspace.disabled_note.property("statusLevel") == "info"
    assert "border-left: 3px solid" in workspace.disabled_note.styleSheet()
    assert all(button.minimumHeight() >= 28 for button in workspace.condition_recipe_buttons.values())
    assert "條件捷徑會替換技術規則條件" in workspace.disabled_note.text()
    revenue = workspace.quick_route_buttons["official_technical_revenue"]
    composite = workspace.quick_route_buttons["official_technical_price"]
    price = workspace.quick_route_buttons["price_universe"]
    assert "主要研究來源" in workspace.source_route_group_label.text()
    assert "篩選用，非推薦" in workspace.source_route_group_label.text()
    assert "月營收研究" in revenue.text()
    assert "股價條件研究" in composite.text()
    assert revenue.accessibleName() == "選擇月營收研究｜官方＋技術來源"
    assert revenue.minimumHeight() >= 32
    assert not revenue.isHidden()
    assert not composite.isHidden()
    assert not price.isHidden()
    assert "月營收變化與技術條件" in workspace.source_route_description_labels[
        "official_technical_revenue"
    ].text()
    assert "股價區間、技術條件與官方限制" in workspace.source_route_description_labels[
        "official_technical_price"
    ].text()
    assert "不含月營收或官方限制資料" in workspace.source_route_description_labels[
        "price_universe"
    ].text()
    assert "尚未掛載" in workspace.source_route_status_labels[
        "official_technical_revenue"
    ].text()
    assert not revenue.isEnabled()
    assert not composite.isEnabled()
    assert not price.isEnabled()
    assert not workspace.technical_source_entry_button.isEnabled()
    assert not workspace.source_recovery_panel.isHidden()
    assert workspace.source_recovery_button.isEnabled()
    assert workspace.source_recovery_button.text() == "選擇已載入來源"
    assert "主要來源捷徑未掛載" in workspace.source_recovery_status.text()
    workspace.source_recovery_button.click()
    assert not workspace.more_source_options.is_collapsed()
    assert workspace.combo.focusPolicy() != Qt.FocusPolicy.NoFocus
    assert "尚未掛載" in revenue.toolTip()
    assert not workspace.select_recipe("official_technical_revenue")
    assert not workspace.select_recipe("unknown_recipe")
    assert "題材條件" in workspace.unavailable_conditions.text()
    assert "財報條件" in workspace.unavailable_conditions.text()
    assert "月營收條件需選" in workspace.unavailable_conditions.text()


def test_source_route_cards_reflow_at_three_widths(qtbot):
    _host, workspace, _pages = _workspace(qtbot)

    for width, expected_columns in ((1200, 3), (800, 2), (390, 1)):
        workspace._arrange_source_route_cards(width)
        positions = [
            workspace.source_route_grid.getItemPosition(
                workspace.source_route_grid.indexOf(card)
            )[:2]
            for card in workspace.source_route_cards.values()
        ]
        assert all(column < expected_columns for _row, column in positions)
        assert len({row for row, _column in positions}) == (3 + expected_columns - 1) // expected_columns


def test_condition_recipe_shortcuts_reflow_at_three_widths(qtbot):
    host, workspace, pages = _workspace(qtbot)
    assert workspace.select_widget(pages[3])
    host.main_splitter.show()
    app = QApplication.instance()
    assert app is not None

    for width, expected_columns in ((1200, 3), (800, 2), (390, 1)):
        host.main_splitter.resize(width, 700)
        app.processEvents()
        # Use the available control width directly; the splitter reserves width for its
        # source pane, so its total width is not the responsive breakpoint input.
        workspace._arrange_host_controls(width)
        workflow_layout = workspace.workflow_panel.layout()
        assert isinstance(workflow_layout, QBoxLayout)
        expected_direction = (
            QBoxLayout.Direction.LeftToRight
            if width >= 920
            else QBoxLayout.Direction.TopToBottom
        )
        assert workflow_layout.direction() == expected_direction
        assert all(card.minimumWidth() == 0 for card in (
            workspace.workflow_data_card,
            workspace.workflow_condition_card,
            workspace.workflow_results_card,
        ))
        layout = workspace.condition_recipe_layout
        assert isinstance(layout, QGridLayout)
        positions = [
            layout.getItemPosition(layout.indexOf(button))[:2]
            for button in workspace.condition_recipe_buttons.values()
        ]
        assert positions == [
            (index // expected_columns, index % expected_columns)
            for index in range(len(workspace.condition_recipe_buttons))
        ]
        assert all(
            button.maximumWidth() <= 300
            and button.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Fixed
            for button in workspace.condition_recipe_buttons.values()
        )
        if expected_columns == 3:
            first_button = next(iter(workspace.condition_recipe_buttons.values()))
            assert first_button.x() <= 80


def test_unified_save_filter_proxies_only_the_exact_native_bookmark_button(qtbot):
    _host, workspace, pages = _workspace(qtbot)
    calls = []

    class _BookmarkPage(_Page):
        def __init__(self, name):
            super().__init__(name)
            self.bookmark_button = QPushButton("原生收藏", self)
            self.bookmark_button.clicked.connect(lambda: calls.append("native"))

    supported = _BookmarkPage("supportedBookmarkPage")
    workspace.tabs.addTab(supported, "測試來源")
    key = (type(supported).__module__, type(supported).__name__)
    workspace._BOOKMARK_BUTTON_SOURCES = {
        **workspace._BOOKMARK_BUTTON_SOURCES,
        key: "bookmark_button",
    }
    workspace.sync_sources()
    source = next(item for item in workspace._sources if item.widget is supported)
    assert workspace.select_source(source.key)
    assert workspace.save_filter_button.isEnabled()
    assert not workspace.save_filter_button.isHidden()
    assert workspace.save_filter_status_label.isHidden()

    workspace.save_filter_button.click()
    assert calls == ["native"]

    supported.bookmark_button.setEnabled(False)
    workspace.refresh_funnel()
    assert not workspace.save_filter_button.isEnabled()
    assert workspace.save_filter_button.isHidden()
    assert not workspace.save_filter_status_label.isHidden()
    assert workspace.save_filter_status_label.text() == "目前無法收藏"
    assert workspace.save_filter_status_label.property("statusTone") == "warning"
    assert workspace.save_current_filter() is False
    assert calls == ["native"]

    unsupported = pages[0]
    unsupported.bookmark_button = QPushButton("未登錄的收藏按鈕", unsupported)
    unsupported_source = next(item for item in workspace._sources if item.widget is unsupported)
    assert workspace.select_source(unsupported_source.key)
    assert not workspace.save_filter_button.isEnabled()
    assert workspace.save_filter_button.isHidden()
    assert not workspace.save_filter_status_label.isHidden()
    assert workspace.save_filter_status_label.text() == "此來源未提供收藏"
    assert workspace.save_filter_status_label.property("statusTone") == "info"
    assert "尚未提供" in workspace.save_filter_status_label.toolTip()


def test_primary_date_preserves_rejected_selection_and_clears_missing_source(qtbot):
    _host, workspace, _pages = _workspace(qtbot)
    workspace.research_scope.setText("研究用｜查詢截至：2026-10-21；逐筆資料日依原表。")
    active_key = workspace._active_key
    assert workspace.select_source("不存在的來源") is False
    assert workspace._active_key == active_key
    assert "2026-10-21" in workspace.research_scope.text()

    workspace._active_key = None
    workspace.refresh_funnel()
    assert "查詢截至：未提供" in workspace.research_scope.text()
    assert "2026-10-21" not in workspace.research_scope.text()


def test_unified_save_filter_preserves_v4_dirty_bookmark_gate(qtbot):
    _host, workspace, pages = _workspace(qtbot)
    view = QWidget()
    view.bookmark_button = QPushButton("收藏目前查詢與比較籃", view)
    view.bookmark_button.clicked.connect(lambda: None)
    key = (type(view).__module__, type(view).__name__)
    workspace._BOOKMARK_BUTTON_SOURCES = {
        **workspace._BOOKMARK_BUTTON_SOURCES,
        key: "bookmark_button",
    }
    # 以輕量元件核對精確登錄的適配器；共用入口沿用原生按鈕的
    # 範本未查詢、忙碌或沒有結果等停用門檻。
    pages[2].addTab(view, "V4 規則研究")
    workspace.sync_sources()
    source = next(item for item in workspace._sources if item.widget is view)
    assert workspace.select_source(source.key)
    view.bookmark_button.setEnabled(False)
    workspace.refresh_funnel()
    assert not workspace.save_filter_button.isEnabled()
    assert workspace.save_filter_button.isHidden()
    assert workspace.save_filter_status_label.text() == "目前無法收藏"
    assert workspace.save_current_filter() is False


def test_condition_recipe_requires_verified_source_and_keeps_return_source(qtbot):
    host, workspace, pages = _workspace(qtbot)
    applied = []

    class _RecipePage(_Page):
        def apply_condition_recipe_and_query(self, key):
            applied.append(key)
            self._condition_recipe_dirty = True
            self.run_count += 1
            self.status = QLabel(
                "條件已套用，正在查詢核驗來源；完成後查看結果表。"
            )
            return True

    recipe_page = _RecipePage("dailyTechnicalV4RecipeSource")
    recipe_page.sources = QComboBox(recipe_page)
    recipe_page.sources.addItem("請明確選擇版本", None)
    recipe_page.current_query = None
    recipe_page._rule_filters = {key: object() for key in workspace.condition_recipe_buttons}
    nested = pages[2]
    nested.addTab(recipe_page, "每日技術規則研究")
    workspace._CONDITION_RECIPE_SOURCE = (
        type(recipe_page).__module__, type(recipe_page).__name__
    )
    workspace.sync_sources()
    assert workspace.select_widget(recipe_page)
    assert all(not item.isEnabled() for item in workspace.condition_recipe_buttons.values())
    assert "尚未核驗保存來源" in workspace.condition_recipe_state.text()
    assert "查詢版本" in workspace.condition_recipe_state.text()
    assert "不會自動核驗" in workspace.condition_recipe_state.text()
    assert workspace.technical_source_entry_button.isEnabled()
    assert workspace.technical_source_entry_button.text() == "前往來源核驗區"
    assert workspace.condition_recipe_explanation.isHidden()
    assert "不是完整策略或推薦" in workspace.condition_recipe_explanation.text()

    recipe_page.current_query = SimpleNamespace(
        decision_date="2026-06-15", method_rule_keys=tuple(workspace.condition_recipe_buttons),
    )
    workspace.refresh_workflow()
    assert "2026-06-15" in workspace.condition_recipe_state.text()
    assert "取代所有技術規則" in workspace.condition_recipe_state.text()
    assert "按下後會立即查詢" in workspace.condition_recipe_state.text()
    assert not workspace.condition_recipe_explanation.isHidden()
    assert not workspace.condition_recipe_buttons["macd_golden_cross"].isHidden()
    recipe_page.current_query.method_rule_keys = ("macd_golden_cross",)
    workspace.refresh_workflow()
    assert workspace.condition_recipe_buttons["macd_golden_cross"].isEnabled()
    assert not workspace.condition_recipe_buttons["kd_golden_cross"].isEnabled()
    recipe_page.current_query.method_rule_keys = tuple(workspace.condition_recipe_buttons)
    workspace.refresh_workflow()

    original = next(item for item in workspace._sources if item.widget is pages[3])
    assert workspace.select_source(original.key)
    button = workspace.condition_recipe_buttons["macd_golden_cross"]
    assert button.isEnabled()
    assert "並查詢已核驗來源" in button.toolTip()
    button.click()

    assert applied == ["macd_golden_cross"]
    assert host.result_source_tabs.currentWidget() is pages[1]
    assert nested.currentWidget() is recipe_page
    assert recipe_page.run_count == 1
    assert "已開始查詢" in workspace.disabled_note.text()
    assert "其他技術規則已清除" in workspace.disabled_note.text()
    assert workspace.disabled_note.property("statusLevel") == "warning"
    assert "#221a10" in workspace.disabled_note.styleSheet()
    workspace._sync_condition_recipe_status()
    assert "已開始查詢" in workspace.disabled_note.text()
    recipe_page._worker = object()
    workspace.refresh_workflow()
    assert not button.isEnabled()
    assert "正在處理" in workspace.condition_recipe_state.text()
    workspace._sync_condition_recipe_status()
    assert "進行中" in workspace.disabled_note.text()
    assert workspace.disabled_note.property("statusLevel") == "info"
    recipe_page._worker = None
    workspace.refresh_workflow()
    assert button.isEnabled()
    recipe_page.status.setText(
        "查詢來源或 selection pin 不符；目前已核驗結果保留。"
    )
    workspace._sync_condition_recipe_status()
    assert "失敗或取消" in workspace.disabled_note.text()
    assert workspace.disabled_note.property("statusLevel") == "error"
    recipe_page.status.setText("查詢完成。")
    recipe_page._condition_recipe_dirty = False
    workspace.refresh_funnel()
    assert "查詢完成" in workspace.disabled_note.text()
    assert workspace.disabled_note.property("statusLevel") == "success"
    assert workspace._condition_recipe_pending_widget is None
    assert workspace.select_source(original.key)
    assert nested.currentWidget() is pages[3]


def test_v4_condition_recipe_changes_only_rule_controls_and_never_queries(qtbot):
    from ui_qt.views.daily_market_technical_universe_v4_view import (
        DailyMarketTechnicalUniverseV4View,
    )

    rule_keys = (
        "ma5_20_golden_cross",
        "kd_golden_cross",
        "macd_golden_cross",
        "volume_ratio_20_including_current",
        "volume_ratio_5_including_current",
    )
    rule_filters = {}
    emitted = []
    for key in rule_keys:
        combo = QComboBox()
        combo.addItem("不限制", "all")
        combo.addItem("符合", "match")
        combo.addItem("未知", "unknown")
        combo.setCurrentIndex(2)
        combo.currentIndexChanged.connect(lambda _index, name=key: emitted.append(name))
        rule_filters[key] = combo
        qtbot.addWidget(combo)
    mode = QComboBox()
    mode.addItem("OR", "OR")
    mode.addItem("AND", "AND")
    mode.setCurrentIndex(0)
    mode.currentIndexChanged.connect(lambda _index: emitted.append("mode"))
    stock_filter = QLineEdit("2330")
    qtbot.addWidget(mode)
    qtbot.addWidget(stock_filter)
    bookmark_button = QPushButton("收藏目前查詢與比較籃")
    qtbot.addWidget(bookmark_button)
    status_messages = []
    start_calls = []
    original_page = object()
    original_query = SimpleNamespace(method_rule_keys=rule_keys)
    view = SimpleNamespace(
        _query=original_query,
        _page=original_page,
        _condition_recipe_dirty=False,
        _closing=False,
        _worker=None,
        _pending=None,
        _rule_filters=rule_filters,
        mode=mode,
        stock_filter=stock_filter,
        bookmark_button=bookmark_button,
        status=SimpleNamespace(setText=status_messages.append),
        _start=lambda *args, **kwargs: start_calls.append((args, kwargs)),
    )

    for recipe, target in (
        ("ma5_20_golden_cross", "ma5_20_golden_cross"),
        ("kd_golden_cross", "kd_golden_cross"),
        ("macd_golden_cross", "macd_golden_cross"),
    ):
        assert DailyMarketTechnicalUniverseV4View.apply_condition_recipe(view, recipe)
        assert mode.currentData() == "AND"
        assert all(
            combo.currentData() == ("match" if key == target else "all")
            for key, combo in rule_filters.items()
        )
        assert view._query is original_query
        assert view._page is original_page
        assert view._condition_recipe_dirty is True
        assert bookmark_button.isEnabled() is False
        assert stock_filter.text() == "2330"
        assert emitted == []

    DailyMarketTechnicalUniverseV4View.prepare_bookmark(view)
    assert view._query is original_query
    assert view._page is original_page
    assert start_calls == []
    assert "未收藏舊查詢" in status_messages[-1]

    before = (mode.currentData(), tuple(combo.currentData() for combo in rule_filters.values()))
    assert not DailyMarketTechnicalUniverseV4View.apply_condition_recipe(view, "unknown")
    view._query = None
    assert not DailyMarketTechnicalUniverseV4View.apply_condition_recipe(
        view, "ma5_20_golden_cross"
    )
    view._query = original_query
    view._worker = object()
    assert not DailyMarketTechnicalUniverseV4View.apply_condition_recipe(
        view, "ma5_20_golden_cross"
    )
    assert (mode.currentData(), tuple(combo.currentData() for combo in rule_filters.values())) == before


def test_explicit_recipe_and_query_shortcut_delegates_to_existing_readonly_query():
    from ui_qt.views.daily_market_technical_universe_v4_view import (
        DailyMarketTechnicalUniverseV4View,
    )

    calls = []
    view = SimpleNamespace(
        status=SimpleNamespace(setText=lambda _text: None),
        apply_condition_recipe=lambda key: calls.append(("recipe", key)) or True,
        apply_query=lambda: calls.append(("query",)),
    )
    assert DailyMarketTechnicalUniverseV4View.apply_condition_recipe_and_query(
        view, "macd_golden_cross"
    )
    assert calls == [("recipe", "macd_golden_cross"), ("query",)]


def _pending_recipe_view(qtbot):
    from ui_qt.views.daily_market_technical_universe_v4_view import (
        DailyMarketTechnicalUniverseV4View,
    )

    rule_keys = ("ma5_20_golden_cross", "kd_golden_cross", "macd_golden_cross")
    rule_filters = {}
    for key in rule_keys:
        combo = QComboBox()
        combo.addItem("不限制", "all")
        combo.addItem("符合", "match")
        combo.addItem("未知", "unknown")
        qtbot.addWidget(combo)
        rule_filters[key] = combo
    mode = QComboBox()
    mode.addItem("OR", "OR")
    mode.addItem("AND", "AND")
    qtbot.addWidget(mode)
    stock_filter = QLineEdit()
    qtbot.addWidget(stock_filter)
    sort = QComboBox()
    sort.addItem("代號", "stock_code")
    qtbot.addWidget(sort)
    descending = QComboBox()
    descending.addItem("升冪", False)
    qtbot.addWidget(descending)
    page_size = QComboBox()
    page_size.addItem("100", 100)
    qtbot.addWidget(page_size)
    bookmark_button = QPushButton("收藏目前查詢與比較籃")
    qtbot.addWidget(bookmark_button)
    status_messages = []
    operations = []
    old_query = SimpleNamespace(method_rule_keys=("macd_golden_cross",))
    old_page = object()
    new_query, new_page = object(), object()
    table = SimpleNamespace(
        verticalScrollBar=lambda: SimpleNamespace(value=lambda: 17)
    )
    view = SimpleNamespace(
        _query=old_query,
        _page=old_page,
        _condition_recipe_dirty=False,
        _closing=False,
        _worker=None,
        _pending=None,
        _rule_filters=rule_filters,
        _selected_rule_state_filters=lambda: (),
        _parse_stock_filter=lambda _text: (),
        _stock_filter_rejected_text=None,
        _read_session=object(),
        _quality_required=False,
        _lens_batch=None,
        _manual_quality=None,
        _quality_basket_allowed=lambda: True,
        _comparison_basket=[],
        _selected_row=lambda: SimpleNamespace(stock_code="2330"),
        table=table,
        mode=mode,
        stock_filter=stock_filter,
        sort=sort,
        descending=descending,
        page_size=page_size,
        bookmark_button=bookmark_button,
        status=SimpleNamespace(setText=status_messages.append),
        _start=lambda name, operation, apply, **kwargs: operations.append(
            (name, operation, apply, kwargs)
        ),
    )
    view._apply_query_result = lambda _value: (
        setattr(view, "_query", new_query),
        setattr(view, "_page", new_page),
        True,
    )[-1]
    view._apply_condition_recipe_query_result = lambda value: (
        DailyMarketTechnicalUniverseV4View._apply_condition_recipe_query_result(
            view, value
        )
    )
    view._set_page_controls = lambda: bookmark_button.setEnabled(
        not view._condition_recipe_dirty
    )
    return view, old_query, old_page, new_query, new_page, operations, status_messages


def test_recipe_bookmark_unlocks_only_after_successful_new_query(qtbot, monkeypatch):
    from ui_qt.views.daily_market_technical_universe_v4_view import (
        DailyMarketTechnicalUniverseV4View,
    )

    view, old_query, old_page, new_query, new_page, operations, _status = (
        _pending_recipe_view(qtbot)
    )
    assert DailyMarketTechnicalUniverseV4View.apply_condition_recipe(
        view, "macd_golden_cross"
    )
    assert view._query is old_query
    assert view._page is old_page
    assert view._condition_recipe_dirty is True

    DailyMarketTechnicalUniverseV4View.apply_query(view)
    assert len(operations) == 1
    assert view._condition_recipe_dirty is True
    assert view.bookmark_button.isEnabled() is False

    query_apply = operations[-1][2]
    query_apply(object())
    assert view._query is new_query
    assert view._page is new_page
    assert view._condition_recipe_dirty is False
    assert view.bookmark_button.isEnabled() is True

    saved_queries = []
    monkeypatch.setattr(
        "ui_qt.views.daily_market_technical_universe_v4_view.create_daily_market_technical_universe_v4_bookmark_fresh",
        lambda query, *_args, **_kwargs: saved_queries.append(query),
    )
    DailyMarketTechnicalUniverseV4View.prepare_bookmark(view)
    assert len(operations) == 2
    operations[-1][1]()
    assert saved_queries == [new_query]


@pytest.mark.parametrize("outcome", ["failed", "cancelled"])
def test_failed_or_cancelled_recipe_query_keeps_bookmark_locked(qtbot, outcome):
    from ui_qt.views.daily_market_technical_universe_v4_view import (
        DailyMarketTechnicalUniverseV4View,
    )

    view, _old_query, old_page, _new_query, _new_page, operations, _status = (
        _pending_recipe_view(qtbot)
    )
    assert DailyMarketTechnicalUniverseV4View.apply_condition_recipe(
        view, "macd_golden_cross"
    )
    DailyMarketTechnicalUniverseV4View.apply_query(view)
    callback = operations[-1][2]
    if outcome == "failed":
        view._apply_query_result = lambda _value: False
        callback(object())
    else:
        DailyMarketTechnicalUniverseV4View._show_worker_cancelled(
            view, "更新全域查詢"
        )

    assert view._condition_recipe_dirty is True
    assert view._page is old_page
    assert view.bookmark_button.isEnabled() is False
    operation_count = len(operations)
    DailyMarketTechnicalUniverseV4View.prepare_bookmark(view)
    assert len(operations) == operation_count


def test_scheme_a_single_main_workspace_eliminates_nested_left_columns_and_collapses_condition_drawer(qtbot):
    from ui_qt.views.daily_market_technical_official_disposition_composite_view_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewV2,
    )
    from ui_qt.views.daily_market_technical_official_disposition_revenue_view import (
        DailyMarketTechnicalOfficialDispositionRevenueView,
    )

    host, workspace, pages = _workspace(qtbot)
    revenue_view = DailyMarketTechnicalOfficialDispositionRevenueView()
    composite_view = DailyMarketTechnicalOfficialDispositionCompositeViewV2()
    pages[2].addTab(revenue_view, "月營收")
    pages[2].addTab(composite_view, "股價條件")
    host.main_splitter.resize(1280, 760)
    host.main_splitter.show()
    workspace.sync_sources()

    # 外層不再於寬視窗切出獨立左欄，讓下方來源工作區擁有 100% 寬度
    assert workspace._workspace_body_layout.direction() == QBoxLayout.Direction.TopToBottom
    workspace._arrange_host_controls(1280)
    assert workspace._workspace_body_layout.direction() == QBoxLayout.Direction.TopToBottom

    for view in (revenue_view, composite_view):
        assert workspace.select_widget(view)
        QApplication.processEvents()
        assert hasattr(view, "conditions_scroll")
        assert hasattr(view, "query_controls_toggle")
        # 透過步驟 2 展開條件抽屜後，左側條件抽屜完整顯示
        workspace.workflow_condition_button.click()
        QApplication.processEvents()
        assert view.query_controls_toggle.isChecked()
        assert not view.conditions_scroll.isHidden()
        assert "收合條件欄" in view.query_controls_toggle.text()

        # 收合左側條件抽屜時，整個條件捲動欄完全隱藏，按鈕仍留在右側結果標頭列供隨時展開
        view.query_controls_toggle.setChecked(False)
        QApplication.processEvents()
        assert view.conditions_scroll.isHidden()
        assert not view.query_controls_toggle.isHidden()
        assert "展開條件欄" in view.query_controls_toggle.text()

        # 重新展開條件抽屜
        view.query_controls_toggle.setChecked(True)
        QApplication.processEvents()
        assert not view.conditions_scroll.isHidden()
        assert "收合條件欄" in view.query_controls_toggle.text()


def test_phase1_phase2_flexible_splitters_catalog_drawer_and_compact_chrome(qtbot):
    from PySide6.QtWidgets import QSplitter
    from ui_qt.views.daily_market_technical_official_disposition_composite_view_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewV2,
    )
    from ui_qt.views.daily_market_technical_official_disposition_revenue_view import (
        DailyMarketTechnicalOfficialDispositionRevenueView,
    )

    host, workspace, pages = _workspace(qtbot)
    revenue_view = DailyMarketTechnicalOfficialDispositionRevenueView()
    composite_view = DailyMarketTechnicalOfficialDispositionCompositeViewV2()
    pages[2].addTab(revenue_view, "月營收")
    pages[2].addTab(composite_view, "股價條件")
    host.main_splitter.resize(1280, 760)
    host.main_splitter.show()
    workspace.sync_sources()

    # Phase 2: 捷徑與來源工具抽屜可一鍵收合，且緊湊狀態列提供直接切換條件欄按鈕
    assert hasattr(workspace, "shortcut_drawer_toggle")
    assert hasattr(workspace, "workflow_compact_conditions_button")
    assert not workspace._screener_tools_body.isHidden()
    workspace.shortcut_drawer_toggle.setChecked(False)
    QApplication.processEvents()
    assert workspace._screener_tools_body.isHidden()
    assert "展開捷徑工具" in workspace.shortcut_drawer_toggle.text()
    workspace.shortcut_drawer_toggle.setChecked(True)
    QApplication.processEvents()
    assert not workspace._screener_tools_body.isHidden()

    # Phase 1: Revenue 與 Composite V2 皆具備可拖曳雙向 QSplitter、可收合版本清單與解除寫死最小高度
    for view in (revenue_view, composite_view):
        assert workspace.select_widget(view)
        QApplication.processEvents()
        assert isinstance(view.workspace_splitter, QSplitter)
        assert isinstance(view.detail_splitter, QSplitter)
        assert view.results_table.minimumHeight() <= 335
        assert view.detail_text.minimumHeight() <= 140
        assert view.audit_text.minimumHeight() <= 120
        assert view.catalog_list.maximumHeight() >= 200
        assert view.source_catalog_toggle.isChecked()
        assert not view.source_catalog_panel.isHidden()
        view.source_catalog_toggle.setChecked(False)
        QApplication.processEvents()
        assert view.source_catalog_panel.isHidden()
        assert "切換來源版本" in view.source_catalog_toggle.text()
        workspace.workflow_compact_conditions_button.click()
        QApplication.processEvents()
        assert view.query_controls_toggle.isChecked()


@pytest.mark.parametrize("width", [670, 1200])
def test_four_tab_navigation_and_ml_placeholder_slot(qtbot, tmp_path, width):
    from ui_qt.views.daily_recommendation_list import DailyRecommendationList

    daily_list = DailyRecommendationList(tmp_path)
    host, workspace, _pages = _workspace(qtbot, daily_list=daily_list)
    host.main_splitter.resize(width, 720)
    host.main_splitter.show()
    QApplication.processEvents()

    assert daily_list._engine_badge.text() == "純規則引擎"
    assert workspace._daily_list_button.isChecked()

    QTest.mouseClick(workspace._strategy_research_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert host.config_scroll.isVisible()
    assert workspace._strategy_research_button.isChecked()

    assert workspace._ml_research_button.isVisible()
    assert workspace._daily_navigation.isVisible()
    workspace._ml_research_button.click()
    QApplication.processEvents()
    assert workspace.result_pages.currentWidget() is workspace._ml_placeholder_panel
    assert workspace._daily_navigation.isVisible()

    workspace._custom_screener_button.click()
    QApplication.processEvents()
    assert workspace._custom_screener_button.isChecked()
    assert workspace.result_pages.currentWidget() is workspace.custom_filter_workspace
    assert not workspace._inline_source_toolbar.isVisible()
    assert not host.config_scroll.isVisible()

    # 由實驗室進入 ML 也要顯示同一個無來源畫面。
    assert not workspace.set_ml_mode(True)
    assert workspace.result_pages.currentWidget() is workspace._ml_placeholder_panel
    assert not host.config_scroll.isVisible()
    assert workspace.set_ml_mode(False)
    assert workspace._custom_screener_button.isChecked()

    h20 = _pages[-1]
    host.result_source_tabs.addTab(h20, "ML 研究")
    workspace.sync_sources()
    workspace._ml_research_button.click()
    assert workspace.result_pages.currentWidget() is workspace.scroll
    assert host.result_source_tabs.currentWidget() is h20
    workspace._daily_list_button.click()
    assert workspace.result_pages.currentWidget() is daily_list
    assert workspace._daily_list_button.isChecked()
    host.main_splitter.close()


@pytest.mark.parametrize("width", [540, 1120])
def test_product_source_switch_and_statistics_stay_in_the_page(qtbot, tmp_path, width):
    host, workspace, pages = _workspace(qtbot, daily_list=daily_list_module.DailyRecommendationList(tmp_path))
    host.main_splitter.resize(width, 720)
    host.main_splitter.show()
    QApplication.processEvents()

    workspace._custom_screener_button.click()
    assert workspace.drawer is None
    assert workspace.result_pages.currentWidget() is workspace.custom_filter_workspace
    workspace.custom_filter_workspace.switch_snapshot_btn.click()
    QApplication.processEvents()
    assert all(button.isVisible() for button in workspace._inline_source_buttons.values())
    assert all(button.visibleRegion().boundingRect().width() == button.width()
               for button in workspace._inline_source_buttons.values())
    workspace._more_inline_sources.click()
    QApplication.processEvents()
    assert workspace.combo.isVisible()
    official = pages[5]
    entry = next(item for item in workspace._sources if item.widget is official)
    workspace.combo.setCurrentIndex(workspace.combo.findData(entry.key))
    assert workspace.result_pages.currentWidget() is workspace.scroll
    assert host.result_source_tabs.currentWidget() is official
    assert host.config_scroll.isHidden()
    workspace.context_header.funnel_button.click()
    QApplication.processEvents()
    assert workspace.funnel_details.isVisible()
    assert workspace.result_pages.isVisible()
    assert workspace.funnel_details.mapTo(workspace._screener_right_panel, QPoint()).y() < (
        workspace.result_pages.mapTo(workspace._screener_right_panel, QPoint()).y()
    )
    workspace._strategy_research_button.click()
    workspace._custom_screener_button.click()
    assert host.result_source_tabs.currentWidget() is official
    assert not workspace.funnel_details.isVisible()
    host.main_splitter.close()

