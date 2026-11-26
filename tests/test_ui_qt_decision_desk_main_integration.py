import os
import sys
import types
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QTabWidget
from app_module.decision_desk_dtos import (
    DecisionDeskQuality,
    DecisionDeskSnapshot,
    MarketBreadthSummary,
    MarketRegimeSummary,
    PortfolioAlertSummary,
    SectorRotationSummary,
    WatchlistTriggerSummary,
    RelativeStrengthLiquiditySummary,
    DecisionDeskRiskPromptSummary,
)

import ui_qt.main as main_module
from PySide6.QtWidgets import QWidget
from app_module.research_console_source_service import ResearchConsoleSourceService
from app_module.journal_service import JournalService


class _DummySignal:
    def __init__(self):
        self.calls = []

    def connect(self, slot):
        self.calls.append(slot)


class _DummyView(QWidget):
    def __init__(self, *args, **kwargs):
        parent = kwargs.get("parent")
        super().__init__(parent)
        self.load_data_if_needed_calls = 0
        self.resultPresented = _DummySignal()
        self.savedRecommendationRequested = _DummySignal()
        self.returnToDailyDecisionRequested = _DummySignal()

    def load_data_if_needed(self):
        self.load_data_if_needed_calls += 1


class _DummyDailyMarketResearchView(_DummyView):
    """提供原cohort掛載所需協定，不建立或重讀研究資料。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.bookmarkSaved = _DummySignal()
        self.snapshotAccepted = _DummySignal()
        self.snapshotCleared = _DummySignal()
        self.snapshotReadStateChanged = _DummySignal()
        self.originalRankingAccepted = _DummySignal()
        self.originalRankingCleared = _DummySignal()
        self.priceStockResearchRequested = _DummySignal()
        self.technical_universe_view = _DummyView(parent=self)

    def reload_published_snapshot(self):
        pass

    def on_first_open(self):
        pass


class _DummyRecommendationView(_DummyView):
    instances = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.kwargs = kwargs
        self.result_source_tabs = QTabWidget(self)
        self.daily_market_research_view = _DummyDailyMarketResearchView(parent=self)
        self.sendToBacktestRequested = _DummySignal()
        self.result_status_label = QLabel("reader is busy", self)
        self.open_saved_result = True
        self.opened_result_ids = []
        self.return_available = False
        type(self).instances.append(self)

    def open_saved_recommendation_result(self, result_id):
        self.opened_result_ids.append(result_id)
        return self.open_saved_result

    def set_daily_decision_return_available(self, available):
        self.return_available = available


class _RecordedDecisionDeskView(_DummyView):
    instances: list["_RecordedDecisionDeskView"] = []

    def __init__(
        self,
        decision_desk_builder,
        as_of_date=None,
        navigate_to_smart_money_callback=None,
        parent=None,
        *,
        snapshot_repository=None,
    ):
        self.decision_desk_builder = decision_desk_builder
        self.snapshot_repository = snapshot_repository
        self.as_of_date = as_of_date
        self.navigate_to_smart_money_callback = navigate_to_smart_money_callback
        super().__init__(parent=parent)
        self.saved_recommendation_open_status = QLabel(self)
        self.saved_recommendation_open_status.hide()
        _RecordedDecisionDeskView.instances.append(self)

    def clear_saved_recommendation_open_error(self):
        self.saved_recommendation_open_status.clear()
        self.saved_recommendation_open_status.hide()

    def show_saved_recommendation_open_error(self, message):
        self.saved_recommendation_open_status.setText(message)
        self.saved_recommendation_open_status.show()


class _RecordedWorkbenchView(_DummyView):
    def __init__(self, source_service=None, auto_refresh=True, parent=None, **kwargs):
        self.source_service = source_service
        self.auto_refresh = auto_refresh
        self.kwargs = kwargs
        super().__init__(parent=parent)

    def set_theme_research_snapshot(self, snapshot):
        self.theme_research_snapshot = snapshot


class _DummyUnifiedScreenerWorkspace(_DummyView):
    def select_widget(self, widget):
        self.selected_widget = widget

    def set_ml_mode(self, enabled):
        self.ml_mode = enabled

    def show_combined_lenses(self):
        self.combined_lenses_shown = True


class _DummyBacktestView(_DummyView):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.comparisonRunRequested = _DummySignal()
        self.analysisResultRequested = _DummySignal()
        self.returnToComparisonRequested = _DummySignal()
        self.run_registry_compare_widget = types.SimpleNamespace(openBacktestRequested=_DummySignal())

    def can_select_registered_strategy(self, *_args, **_kwargs):
        return False


class _DummyStrategyLibraryView(_DummyView):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.strategySelected = _DummySignal()
        self.savedParametersSelected = _DummySignal()


class _DummyResearchTimelineView(_DummyView):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.openOriginalRequested = _DummySignal()
        self.compareEvidenceRequested = _DummySignal()
        self.paperPrerequisitesRequested = _DummySignal()

    def refresh(self):
        pass

    def invalidate_evidence_comparison(self):
        pass


class _RecordedSmartMoneyFlowView(_DummyView):
    def __init__(self, *args, **kwargs):
        self.smart_money_semantic_service = kwargs.get("smart_money_semantic_service")
        super().__init__(*args, **kwargs)


def _snapshot() -> DecisionDeskSnapshot:
    sample_date = date(2026, 6, 15)
    return DecisionDeskSnapshot(
        as_of_date=sample_date,
        generated_at=None,
        schema_version=1,
        overall_quality=DecisionDeskQuality.MISSING,
        market_regime=MarketRegimeSummary(as_of_date=sample_date, quality=DecisionDeskQuality.MISSING, warnings=("market_regime_missing",)),
        market_breadth=MarketBreadthSummary(as_of_date=sample_date, quality=DecisionDeskQuality.MISSING, warnings=("market_breadth_missing",)),
        sector_rotation=SectorRotationSummary(as_of_date=sample_date, quality=DecisionDeskQuality.MISSING, warnings=("sector_rotation_missing",)),
        relative_strength_liquidity=RelativeStrengthLiquiditySummary(as_of_date=sample_date, quality=DecisionDeskQuality.MISSING, warnings=("relative_strength_liquidity_missing",)),
        watchlist_triggers=WatchlistTriggerSummary(as_of_date=sample_date, quality=DecisionDeskQuality.MISSING, warnings=("watchlist_triggers_missing",), trigger_count=0),
        portfolio_alerts=PortfolioAlertSummary(as_of_date=sample_date, quality=DecisionDeskQuality.MISSING, warnings=("portfolio_alerts_missing",), alert_count=0),
        risk_prompts=DecisionDeskRiskPromptSummary(as_of_date=sample_date, quality=DecisionDeskQuality.MISSING, warnings=("risk_prompts_missing",)),
        warnings=(),
    )


class _TrackingDecisionDeskBuilder:
    instances: list["_TrackingDecisionDeskBuilder"] = []

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.provider = kwargs.get("provider")
        _TrackingDecisionDeskBuilder.instances.append(self)

    def build_snapshot(self, as_of_date):
        _snapshot()
        return _snapshot()


class _TrackingWorkbenchSourceService:
    instances: list["_TrackingWorkbenchSourceService"] = []

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        _TrackingWorkbenchSourceService.instances.append(self)

    def inspect(self, **kwargs):
        self.inspect_kwargs = kwargs
        return None


class _FailingDecisionDeskBuilder:
    def __init__(self):
        raise RuntimeError("Decision desk service unavailable")


def app():
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication(sys.argv)
    return instance


class _RuntimeController:
    def __init__(self, *_args, **_kwargs):
        self.event_bus = object()

    def poll_updates(self):
        pass


class _RuntimeBridge:
    def __init__(self, *_args, **_kwargs):
        self.state_updated = _DummySignal()
        self.health_updated = _DummySignal()
        self.event_received = _DummySignal()
        self.scheduled_operations_updated = _DummySignal()


class _RuntimeView(QWidget):
    def on_state_updated(self, *args, **kwargs):
        pass

    def on_health_updated(self, *args, **kwargs):
        pass

    def on_event_received(self, *args, **kwargs):
        pass

    def on_scheduled_operations_updated(self, *args, **kwargs):
        pass


class _SessionContextStrip(QWidget):
    def __init__(self, *args, **kwargs):
        parent = kwargs.pop("parent", None)
        if parent is None and len(args) >= 2:
            parent = args[1]
        super().__init__(parent)


class _DummyUpdateView(_DummyView):
    pass


def _install_fake_dependencies(monkeypatch, decision_desk_builder_cls):
    fake_tabs = {
        "UpdateView": _DummyUpdateView,
        "MarketRegimeView": _DummyView,
        "MarketStrengthBoardView": _DummyView,
        "RecommendationView": _DummyRecommendationView,
        "BacktestView": _DummyBacktestView,
        "WatchlistView": _DummyView,
        "SmartMoneyFlowView": _RecordedSmartMoneyFlowView,
        "DecisionDeskView": _RecordedDecisionDeskView,
        "UnifiedDecisionWorkbenchView": _RecordedWorkbenchView,
        "SessionContextStrip": _SessionContextStrip,
        "RuntimeController": _RuntimeController,
        "QtRuntimeBridge": _RuntimeBridge,
        "RuntimeView": _RuntimeView,
        "UnifiedScreenerWorkspace": _DummyUnifiedScreenerWorkspace,
        "StrategyLibraryView": _DummyStrategyLibraryView,
        "StorageOverviewView": _DummyView,
        "ResearchTimelineView": _DummyResearchTimelineView,
    }
    for name, value in fake_tabs.items():
        monkeypatch.setattr(main_module, name, value)
    fake_portfolio_module = types.ModuleType("ui_qt.views.portfolio_view")
    fake_portfolio_module.PortfolioView = _DummyView
    monkeypatch.setitem(sys.modules, "ui_qt.views.portfolio_view", fake_portfolio_module)
    monkeypatch.setattr(main_module, "DecisionDeskSnapshotBuilder", decision_desk_builder_cls)
    monkeypatch.setattr(main_module, "WorkbenchSourceService", _TrackingWorkbenchSourceService)


def _build_main_window(*, regime_service=None, portfolio_service=None, config=None):
    main_window = main_module.MainWindow.__new__(main_module.MainWindow)
    from PySide6.QtWidgets import QMainWindow

    QMainWindow.__init__(main_window)
    main_window.config = config or types.SimpleNamespace()
    main_window.personal_policy_config_path = None
    main_window.screening_service = object()
    main_window.regime_service = regime_service or object()
    main_window.recommendation_service = object()
    main_window.update_service = object()
    main_window.backtest_service = object()
    main_window.broker_flow_service = object()
    main_window.watchlist_service = object()
    main_window.universe_service = object()
    main_window.research_session_store = object()
    main_window.stock_research_report_service = object()
    main_window.decision_outcome_journey_service = object()
    main_window.decision_continuity_controller = object()
    main_window.portfolio_service = portfolio_service or object()
    # Main now constructs note and timeline services that validate JournalService.
    # Keep this integration fixture isolated from any configured personal journal.
    main_window._test_journal_temp = TemporaryDirectory(prefix="baldr_main_fixture_")
    fixture_root = Path(main_window._test_journal_temp.name)
    if not hasattr(main_window.config, "db_file"):
        main_window.config.db_file = fixture_root / "not-used.db"
    if not hasattr(main_window.config, "output_root"):
        main_window.config.output_root = fixture_root / "output"
    if not hasattr(main_window.config, "data_root"):
        main_window.config.data_root = fixture_root / "data"
    if not hasattr(main_window.config, "meta_data_dir"):
        main_window.config.meta_data_dir = fixture_root / "data" / "meta_data"
    if not hasattr(main_window.config, "official_calendar_cache_path"):
        main_window.config.official_calendar_cache_path = fixture_root / "calendar-cache.json"
    main_window.application_settings = types.SimpleNamespace(
        environment={}, runtime_state_root=fixture_root / "runtime_state"
    )
    main_window.journal_service = JournalService(
        types.SimpleNamespace(output_root=fixture_root / "journal")
    )
    main_window.journal_storage_selection = types.SimpleNamespace(
        paths=None,
        legacy_read_only=False,
    )
    main_window.strategy_version_service = object()
    main_window.paper_checkpoint_account_service = None
    main_window.paper_checkpoint_disabled_reason = ""
    main_window.calendar_daily_acceptances = None
    main_window.calendar_daily_acceptance_error = ""
    main_window.daily_market_research_screener_service = object()
    main_window._personal_portfolio_view_kwargs = {}
    main_window.broker_flow_service = object()
    return main_window


def _get_nav_labels(main_window) -> list[str]:
    return [
        main_window.left_navigation.label_for_key(key)
        for key in main_window.left_navigation.item_keys()
    ]


def test_main_window_owns_one_decision_desk_as_market_overview_index_zero(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _RecordedDecisionDeskView.instances = []
    _DummyRecommendationView.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)

    saved_recommendation_calls = []
    monkeypatch.setattr(
        main_module.MainWindow,
        "_open_decision_desk_saved_recommendation",
        lambda _self, result_id: saved_recommendation_calls.append(result_id),
    )
    target_window = _build_main_window()
    target_window._setup_ui()

    assert _DummyRecommendationView.instances[-1].kwargs["personal_policy_path"] is None
    assert "每日決策" not in _get_nav_labels(target_window)
    assert isinstance(target_window.decision_desk_view, _RecordedDecisionDeskView)
    assert (
        target_window.decision_desk_view.navigate_to_smart_money_callback
        == target_window.show_smart_money_flow_for_stock
    )
    assert len(_RecordedDecisionDeskView.instances) == 1
    assert target_window.market_tabs.tabText(0) == "市場總覽"
    assert target_window.market_tabs.widget(0) is target_window.decision_desk_view
    assert target_window.recommendation_view.kwargs["journal_service"] is target_window.journal_service
    assert "decision_source_widget" not in target_window.workbench_view.kwargs
    assert _TrackingDecisionDeskBuilder.instances
    builder = _TrackingDecisionDeskBuilder.instances[-1]
    assert builder.provider is not None
    assert callable(getattr(builder.provider, "fetch_market_regime", None))
    connected_slots = target_window.decision_desk_view.savedRecommendationRequested.calls
    assert len(connected_slots) == 1
    connected_slots[0]("saved-result-exact-id")
    assert saved_recommendation_calls == ["saved-result-exact-id"]


def test_saved_recommendation_route_reports_rejection_and_returns_to_same_desk(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _RecordedDecisionDeskView.instances = []
    _DummyRecommendationView.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)
    target_window = _build_main_window()
    target_window._setup_ui()

    desk = target_window.decision_desk_view
    recommendation = target_window.recommendation_view
    recommendation.open_saved_result = False
    assert not target_window._open_workbench_saved_recommendation("workbench-id")
    assert desk.saved_recommendation_open_status.isHidden()
    assert not recommendation.return_available
    assert recommendation.opened_result_ids == ["workbench-id"]

    recommendation.open_saved_result = True
    assert target_window._open_workbench_saved_recommendation("workbench-id")
    assert not recommendation.return_available
    target_window._select_main_workspace("market_explore")
    original_workspace = target_window.workspace_stack.currentWidget()

    recommendation.open_saved_result = False
    assert not target_window._open_decision_desk_saved_recommendation("exact-id")
    assert target_window.workspace_stack.currentWidget() is original_workspace
    assert not desk.saved_recommendation_open_status.isHidden()
    assert desk.saved_recommendation_open_status.text() == "reader is busy"
    assert recommendation.opened_result_ids == [
        "workbench-id", "workbench-id", "exact-id"
    ]
    assert not recommendation.return_available

    recommendation.open_saved_result = True
    assert target_window._open_decision_desk_saved_recommendation("exact-id")
    assert recommendation.opened_result_ids == [
        "workbench-id", "workbench-id", "exact-id", "exact-id"
    ]
    assert recommendation.return_available
    assert target_window.workspace_stack.currentWidget() is (
        target_window.workspace_widgets["recommendation"]
    )

    return_slots = recommendation.returnToDailyDecisionRequested.calls
    assert len(return_slots) == 1
    return_slots[0]()
    assert target_window.workspace_stack.currentWidget() is (
        target_window.workspace_widgets["market_explore"]
    )
    assert target_window.market_tabs.currentWidget() is desk
    assert not recommendation.return_available


def test_market_exploration_lazy_loading_uses_widget_identity_after_overview_insert(
    monkeypatch,
):
    app()
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)
    target_window = _build_main_window()
    target_window._setup_ui()

    expected_tabs = (
        "市場總覽",
        "大盤走勢與狀態",
        "強弱勢排行",
        main_module.BROKER_FLOW_PAGE_LABEL,
        "產業與題材",
        main_module.COHORT_PAGE_LABEL,
    )
    assert tuple(
        target_window.market_tabs.tabText(index)
        for index in range(target_window.market_tabs.count())
    ) == expected_tabs
    assert target_window.market_tabs.widget(expected_tabs.index(main_module.COHORT_PAGE_LABEL)) is (
        target_window.daily_market_cohort_view
    )
    index_page = target_window.market_tabs.widget(expected_tabs.index("大盤走勢與狀態"))
    assert index_page.isAncestorOf(target_window.taiex_history_view)

    for label in expected_tabs:
        index = expected_tabs.index(label)
        target_window._on_market_tab_changed(index)

    for label in ("強弱勢排行", main_module.BROKER_FLOW_PAGE_LABEL):
        widget = target_window.market_tabs.widget(expected_tabs.index(label))
        assert widget.load_data_if_needed_calls == 1


def test_main_window_adds_unified_decision_workbench_tab(monkeypatch, tmp_path):
    app()
    _TrackingWorkbenchSourceService.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)
    output_root = tmp_path / "output"
    replay_summary_path = (
        output_root
        / "evidence_pipeline"
        / "historical_replay_reference_fix_20260706"
        / "historical_replay_2026-01-06_2026-07-06_reference_fix.json"
    )
    replay_summary_path.parent.mkdir(parents=True)
    replay_summary_path.write_text("{}", encoding="utf-8")

    target_window = _build_main_window(config=types.SimpleNamespace(output_root=output_root))
    target_window._setup_ui()

    assert _get_nav_labels(target_window) == [
        "今日總覽",
        "探索與研究",
        "我的投資",
        "策略實驗室",
        "系統管理",
    ]
    assert target_window.left_navigation.current_key() == "workbench"
    workbench_tab = target_window.workspace_widgets["workbench"]
    assert isinstance(workbench_tab, _RecordedWorkbenchView)
    assert _TrackingWorkbenchSourceService.instances
    assert workbench_tab.source_service is _TrackingWorkbenchSourceService.instances[-1]
    assert workbench_tab.auto_refresh is True
    assert workbench_tab.kwargs["async_refresh"] is True
    assert workbench_tab.kwargs["replay_summary_json"] == replay_summary_path
    assert isinstance(
        workbench_tab.kwargs["research_console_source_service"],
        ResearchConsoleSourceService,
    )
    assert callable(workbench_tab.kwargs["navigate_to_daily_decision_callback"])
    assert callable(workbench_tab.kwargs["navigate_to_market_explore_callback"])
    assert callable(workbench_tab.kwargs["navigate_to_evidence_review_callback"])
    assert callable(workbench_tab.kwargs["navigate_to_portfolio_callback"])

    workbench_tab.kwargs["navigate_to_daily_decision_callback"]()
    assert target_window.left_navigation.current_key() == "explore"
    assert target_window.market_tabs.currentIndex() == 0

    target_window.market_tabs.setCurrentIndex(3)
    workbench_tab.kwargs["navigate_to_market_explore_callback"]()
    assert target_window.left_navigation.current_key() == "explore"
    assert target_window.market_tabs.currentIndex() == 0

    workbench_tab.kwargs["navigate_to_evidence_review_callback"]()
    assert target_window.left_navigation.current_key() == "laboratory"

    workbench_tab.kwargs["navigate_to_portfolio_callback"]()
    assert target_window.left_navigation.current_key() == "investment"


def test_main_window_composes_controlled_rehearsal_dashboard_from_explicit_read_only_report(
    monkeypatch, tmp_path
):
    app()
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)
    report_path = tmp_path / "rehearsal-report.json"
    report_path.write_text(
        """{
  "scenario": {"scenario_id": "controlled", "decision_date": "2026-07-13", "source_db_path": "C:/fixture/source.db", "working_copy_db_path": "C:/fixture/copy.db", "tier": "engineering_fixture", "production_actions_allowed": false},
  "coverage_metrics": [],
  "artifacts": [],
  "p0_source_shadow": {"items": [{"source_id": "institutional_flows", "blockers": ["source_not_ingested"]}]},
  "ml_shadow": {"status": "insufficient_sample"}
}""",
        encoding="utf-8",
    )
    monkeypatch.setenv("EVIDENCE_REHEARSAL_REPORT", str(report_path))

    target_window = _build_main_window()
    target_window._setup_ui()

    rehearsal_dashboard = target_window.workbench_view.kwargs[
        "evidence_rehearsal_dashboard"
    ]
    assert rehearsal_dashboard.status == "blocked"
    assert "source_not_ingested" in rehearsal_dashboard.blockers
    assert "ml_shadow:insufficient_sample" in rehearsal_dashboard.blockers
    assert rehearsal_dashboard.write_intent is False


class _FakeRegimeService:
    def __init__(self):
        self.calls: list[str] = []

    def detect_regime(self, date: str = None):
        self.calls.append(date)
        class _Dto:
            pass
        dto = _Dto()
        dto.confidence = 0.77
        dto.details = {"ma20_slope": 1.2}
        dto.regime_name_cn = "趨勢循環"
        dto.regime = "Trend"
        return dto


def test_market_regime_provider_is_injected_and_callable(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)

    fake_regime_service = _FakeRegimeService()
    target_window = _build_main_window(regime_service=fake_regime_service)
    target_window._setup_ui()

    assert _TrackingDecisionDeskBuilder.instances
    provider = _TrackingDecisionDeskBuilder.instances[-1].provider
    summary = provider.fetch_market_regime(date(2026, 6, 15))

    assert fake_regime_service.calls == ["2026-06-15"]
    assert summary.regime_label == "趨勢循環"
    assert summary.regime_confidence == 7700
    assert summary.regime_score == 120


def test_market_breadth_service_is_injected_into_decision_desk_builder(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)

    target_window = _build_main_window()
    target_window._setup_ui()

    assert _TrackingDecisionDeskBuilder.instances
    builder = _TrackingDecisionDeskBuilder.instances[-1]
    assert builder.kwargs["market_breadth_service"] is not None
    assert callable(getattr(builder.kwargs["market_breadth_service"], "build_snapshot", None))


def test_sector_rotation_service_is_injected_into_decision_desk_builder(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)

    target_window = _build_main_window()
    target_window._setup_ui()

    assert _TrackingDecisionDeskBuilder.instances
    builder = _TrackingDecisionDeskBuilder.instances[-1]
    assert builder.kwargs["sector_rotation_service"] is not None
    assert callable(getattr(builder.kwargs["sector_rotation_service"], "build_snapshot", None))


def test_main_window_degrades_workbench_decision_source_when_builder_fails(monkeypatch):
    app()
    _install_fake_dependencies(monkeypatch, _FailingDecisionDeskBuilder)

    target_window = _build_main_window()
    target_window._setup_ui()

    assert "每日決策" not in _get_nav_labels(target_window)
    widget = target_window.decision_desk_view
    assert isinstance(widget, QLabel)
    assert "初始化失敗" in widget.text()


def test_watchlist_trigger_service_is_injected_into_decision_desk_builder(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)

    target_window = _build_main_window()
    target_window._setup_ui()

    assert _TrackingDecisionDeskBuilder.instances
    builder = _TrackingDecisionDeskBuilder.instances[-1]
    assert builder.kwargs["watchlist_trigger_service"] is not None
    assert callable(getattr(builder.kwargs["watchlist_trigger_service"], "build_snapshot", None))


class _FakePortfolioChipService:
    instances = []

    def __init__(self, config, broker_flow_service=None):
        self.config = config
        self.broker_flow_service = broker_flow_service
        _FakePortfolioChipService.instances.append(self)

    def get_stock_chip_summary(self, stock_code: str, period_days: int = 5):
        return {"risk_level": "neutral", "lots_available": True}


def test_portfolio_alert_service_receives_portfolio_chip_provider(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _FakePortfolioChipService.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)
    monkeypatch.setattr(main_module, "PortfolioChipService", _FakePortfolioChipService)

    target_window = _build_main_window()
    target_window._setup_ui()

    assert _TrackingDecisionDeskBuilder.instances
    assert _FakePortfolioChipService.instances
    portfolio_alert_service = _TrackingDecisionDeskBuilder.instances[-1].kwargs["portfolio_alert_service"]
    assert portfolio_alert_service is not None
    assert portfolio_alert_service.chip_summary_provider is _FakePortfolioChipService.instances[-1]


def test_relative_strength_liquidity_service_is_injected_into_decision_desk_builder(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)

    target_window = _build_main_window()
    target_window._setup_ui()

    assert _TrackingDecisionDeskBuilder.instances
    builder = _TrackingDecisionDeskBuilder.instances[-1]
    assert builder.kwargs["relative_strength_liquidity_service"] is not None
    assert callable(getattr(builder.kwargs["relative_strength_liquidity_service"], "build_snapshot", None))


def test_smart_money_semantic_service_is_shared_by_market_and_decision_tabs(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)

    target_window = _build_main_window()
    target_window._setup_ui()

    assert target_window.smart_money_flow.smart_money_semantic_service is not None
    builder = _TrackingDecisionDeskBuilder.instances[-1]
    assert builder.kwargs["smart_money_service"] is target_window.smart_money_flow.smart_money_semantic_service


def test_main_window_shares_one_market_frame_loader_across_decision_providers(monkeypatch):
    app()
    _TrackingDecisionDeskBuilder.instances = []
    _install_fake_dependencies(monkeypatch, _TrackingDecisionDeskBuilder)

    target_window = _build_main_window()
    target_window._setup_ui()

    builder = _TrackingDecisionDeskBuilder.instances[-1]
    loader = builder.kwargs["market_frame_loader"]
    assert loader is not None
    assert builder.kwargs["market_breadth_service"].provider.market_frame_loader is loader
    assert (
        builder.kwargs["relative_strength_liquidity_service"].provider.market_frame_loader
        is loader
    )
    assert builder.kwargs["smart_money_service"].price_provider.market_frame_loader is loader
