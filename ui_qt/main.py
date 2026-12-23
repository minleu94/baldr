"""
PySide6 主應用程式
"""

import os
import sys
import time
from dataclasses import dataclass, replace as dataclass_replace
from pathlib import Path

# 添加項目根目錄到系統路徑
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
# 直接 script 與 -m 入口在任何服務／Qt 匯入前轉入共同 launcher。
if __name__ == "__main__":
    from baldr_launcher import main as launch_application
    raise SystemExit(launch_application())

from app_module.application_bootstrap import (
    ApplicationSettings, configured_daily_monthly_revenue_cohort_reader,
    configured_daily_monthly_revenue_series_reader_factory,
    configured_daily_monthly_revenue_exact_pin_reader_factory,
    configured_portfolio_calendar_acceptance_binding,
    resolve_application_settings,
)
from app_module.build_identity import BuildIdentity, detect_build_identity
from app_module.decision_presentation import PositionHealthReadModel
from data_module.phase3c_backfill_runner import configured_candidate_db_path

from ui_qt.crash_diagnostics import (
    install_crash_diagnostics,
    record_diagnostic,
    record_exception,
)
from ui_qt.views.strategy_library_view import StrategyLibraryView
from ui_qt.views.backtest_product_layout import BacktestProductLayout
from ui_qt.views.storage_overview_view import StorageOverviewView
from ui_qt.views.research_timeline_view import ResearchTimelineView
from app_module.research_timeline_service import ResearchTimelineService
from app_module.research_timeline_dtos import ResearchTimelineEntry
from app_module.research_evidence_comparison_dtos import ResearchEvidenceComparison
from app_module.research_evidence_comparison_service import ResearchEvidenceComparisonService
from ui_qt.widgets.recent_research_widget import RecentResearchWidget
from ui_qt.views.theme_member_navigation import ThemeMemberNavigation


def _configure_console_streams() -> None:
    """讓 Windows 非 UTF-8 console 不會因為啟動訊息而中止 App。"""

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="backslashreplace")
        except (OSError, ValueError):
            # Console／test capture stream 可能不允許重新設定；啟動流程
            # 仍應繼續，真正的 exception 會由 crash diagnostics 記錄。
            continue


def _default_theme_catalog_root(output_root: Path) -> Path:
    """選標準版本庫；不存在時只回退到已知的開發版 snapshots 位置。"""

    default = Path(output_root) / "theme_research_snapshots"
    if default.is_dir():
        return default
    known_snapshot_root = (
        Path(__file__).resolve().parents[1]
        / "output"
        / "tasks"
        / "baldr-post-completion-execution"
        / "snapshots"
    )
    if known_snapshot_root.is_dir():
        return known_snapshot_root
    return default


# 直接啟動桌面 App 時，在載入 Qt 與各服務前先裝上 crash hooks；單元測試匯入
# ui_qt.main 時不會碰觸正式 DATA_ROOT。
_crash_diagnostics_log_path: Path | None = None
if __name__ == "__main__":
    _configure_console_streams()
    try:
        _crash_diagnostics_log_path = install_crash_diagnostics()
    except Exception as diagnostics_error:
        print(f"[Main] 無法啟用 crash diagnostics: {diagnostics_error}")

from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QTabWidget,
    QMessageBox,
    QLabel,
    QSizePolicy,
    QWidget,
    QPushButton,
    QVBoxLayout,
)
from typing import Dict, Any
from collections.abc import Mapping
from PySide6.QtCore import QCoreApplication, QEvent, QSignalBlocker, QStandardPaths, Qt
from PySide6.QtGui import QFont, QIcon

from data_module.config import TWStockConfig
from app_module.market_breadth_service import (
    MarketBreadthService,
    SQLiteDailyPriceMarketBreadthProvider,
)
from app_module.sector_rotation_service import (
    SectorRotationService,
    SQLiteIndustryIndexSectorRotationProvider,
)
from app_module.industry_strength_service import IndustryStrengthService
from app_module.watchlist_trigger_service import (
    WatchlistTriggerService,
    WatchlistServiceWatchlistProvider,
    SQLiteRankingProvider,
)
from app_module.relative_strength_liquidity_service import (
    RelativeStrengthLiquidityService,
    SQLiteDailyPriceRelativeStrengthLiquidityProvider,
)
from app_module.portfolio_alert_service import PortfolioAlertService
from app_module.portfolio_condition_monitor import PortfolioConditionMonitor
from app_module.portfolio_chip_service import PortfolioChipService
from app_module.update_service import UpdateService
from app_module.backtest_service import BacktestService
from app_module.universe_service import UniverseService
from app_module.research_session import (
    ResearchSessionStore,
    ResearchSessionSnapshotDTO,
    ResearchStockContextDTO,
)
from app_module.decision_continuity_controller import DecisionContinuityController
from app_module.decision_outcome_journey import DecisionOutcomeJourneyService
from app_module.stock_research_report_service import StockResearchReportReadService
from app_module.daily_market_research_screener import DailyMarketResearchScreenerService
from ui_qt.views.daily_market_cohort_view import DailyMarketCohortView
from app_module.stock_research_report_provider_adapters import (
    CurrentRestatedMLRegistryError,
    CurrentRestatedMLRunRegistry,
)
from data_module.ml_research_output_boundary import MLResearchOutputBoundaryError

# 導入策略模組以觸發註冊
import decision_module.strategies
from ui_qt.views.market_strength_board_view import MarketStrengthBoardView
from ui_qt.views.market_regime_view import MarketRegimeView
from ui_qt.views.taiex_history_view import TaiexHistoryView
from app_module.taiex_history_presentation import TaiexHistoryReader
from ui_qt.views.industry_theme_map_view import IndustryThemeMapView
from app_module.theme_research_notes import ThemeResearchNoteService
from app_module.pinned_stock_research_notes import PinnedStockResearchNoteService
from app_module.stock_research_report_notes import StockResearchReportNoteService
from ui_qt.widgets.theme_research_notes_widget import ThemeResearchNotesWidget
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
from ui_qt.views.recommendation_view import RecommendationView
from ui_qt.views.update_view import UpdateView
from ui_qt.views.backtest_view import BacktestView
from ui_qt.views.advice_contract_backtest_context import AdviceContractBacktestNavigation
from ui_qt.views.watchlist_view import WatchlistView
from ui_qt.views.watchlist_product_layout import WatchlistProductLayout
from ui_qt.views.stock_research_workspace import HistoricalResearchViewToken, StockResearchWorkspace
from ui_qt.views.stock_research_report_view import StockResearchReportDialog
from ui_qt.widgets.session_context_strip import SessionContextStrip
from ui_qt.views.smart_money.smart_money_flow_view import SmartMoneyFlowView
from app_module.broker_flow_service import BrokerFlowService
from app_module.smart_money_semantic_service import (
    SmartMoneySemanticService,
    SQLiteSmartMoneyPriceProvider,
)
from app_module.decision_market_frame import DecisionMarketFrameLoader
from app_module.decision_desk_service import (
    DecisionDeskSnapshotBuilder,
    SavedRecommendationDeskProvider,
)
from app_module.decision_desk_snapshot_repository import DecisionDeskSnapshotRepository
from app_module.market_data_visibility_service import MarketDataVisibilityService
from ui_qt.views.decision_desk_view import DecisionDeskView
from app_module.workbench_source_service import WorkbenchSourceService
from app_module.recommendation_learning_evidence_projection_service import (
    RecommendationLearningEvidenceProjectionService,
)
from app_module.research_console_source_service import ResearchConsoleSourceService
from app_module.engineering_closure_dashboard_service import (
    EngineeringClosureDashboardService,
    EvidenceRehearsalDashboard,
)
from ui_qt.views.workbench_view import UnifiedDecisionWorkbenchView
from ui_qt.theme import build_global_stylesheet
from ui_qt.theme.fonts import (
    preferred_qt_chinese_font_family,
    register_qt_chinese_fonts,
)
from ui_qt.widgets.left_navigation import LeftNavigationWidget, NavigationItem
from ui_qt.widgets.adaptive_workspace_stack import AdaptiveWorkspaceStack
from ui_qt.widgets.layout_helpers import bounded_initial_window_geometry, set_scroll_content_constraints
from ui_qt.widgets.text_sanitizer import sanitize_button_texts
from ui_qt.main_window_coordinator import PRODUCT_ROUTES, WORKSPACE_DEFINITIONS, PRIMARY_NAVIGATION, resolve_workspace_key
from ui_qt.v2_shell import ProductShell
from ui_qt.views.stock_lookup_landing import StockLookupLanding
from ui_qt.views.realtime_market_view import InlineRealtimeQuoteWidget, RealtimeMarketView
from ui_qt.views.market_analysis_workspace import (
    BROKER_FLOW_PAGE_LABEL,
    COHORT_PAGE_LABEL,
    MarketAnalysisWorkspace,
)
from ui_qt.views.daily_recommendation_list import DailyRecommendationList
from ui_qt.views.unified_screener_workspace import UnifiedScreenerWorkspace
from ui_qt.runtime_composition import build_runtime_ui_composition
from ui_qt.workers.task_worker import (
    request_cooperative_task_worker_shutdown,
    running_task_workers,
)
from app_module.decision_desk_composition import (
    DecisionDeskMarketRegimeProvider,
    build_decision_desk_composition,
    build_smart_money_composition,
)
from app_module.decision_service_composition import build_decision_service_composition

# Runtime Observatory Imports
from app_module.runtime_services.runtime_controller import RuntimeController
from app_module.runtime_services.environment_readiness_service import (
    EnvironmentReadinessService,
)
from ui_qt.bridges.runtime_event_bridge import QtRuntimeBridge
from ui_qt.views.runtime_view import RuntimeView
from PySide6.QtCore import QTimer


def apply_app_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    loaded_families = register_qt_chinese_fonts()
    preferred_family = preferred_qt_chinese_font_family(loaded_families)
    if preferred_family:
        font = QFont(preferred_family, app.font().pointSize())
        app.setFont(font)
    from ui_qt.theme.qss import build_dark_palette
    app.setPalette(build_dark_palette())
    app.setStyleSheet(build_global_stylesheet())


def _drain_qt_deferred_deletes(
    app: QApplication,
    windows: tuple[Any, ...],
) -> None:
    """在 QApplication 有效期間釋放已關閉的 GUI QObject。"""

    record_diagnostic("qt_deferred_delete_drain_started")

    for window in windows:
        try:
            delete_later = getattr(window, "deleteLater", None)
        except RuntimeError:
            continue
        if not callable(delete_later):
            continue
        try:
            delete_later()
        except RuntimeError:
            # 其他關閉路徑可能已先釋放 wrapper；不要再次觸碰失效 C++ object。
            continue
    try:
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
    except RuntimeError:
        # A queued Qt callback may touch a child widget whose C++ object was
        # already deleted during close.  The window teardown is already in
        # progress; do not turn that late callback into a second shutdown error.
        record_diagnostic("qt_deferred_delete_drain_stopped_invalid_object")
        return
    # processEvents 可能才配送 QThread.finished 的 queued cleanup；若該回呼
    # 在視窗釋放後呼叫 worker.deleteLater，第二次有限 flush 會在 Qt 尚有效時
    # 一併排空新建立的 DeferredDelete。
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    record_diagnostic("qt_deferred_delete_drain_finished")


def _resolve_personal_policy_config_path(
    explicit_path: str | Path | None,
    *,
    configured_path: str | Path | None = None,
) -> Path | None:
    """明示 caller 優先，其次共用 config，最後本機 AppConfigLocation。"""

    if explicit_path is None:
        explicit_path = configured_path
    if explicit_path is not None:
        requested_path = Path(explicit_path).expanduser()
        if not requested_path.is_absolute():
            raise ValueError("policy_config_path 必須是明示的絕對路徑")
        return requested_path.resolve()
    if QCoreApplication.instance() is None:
        return None
    location = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppConfigLocation
    )
    if not location:
        return None
    return (Path(location) / "personal_use_policy.json").resolve()


@dataclass(frozen=True)
class _HistoricalResearchReturn:
    token: HistoricalResearchViewToken
    origin_route: str
    timeline_entry: ResearchTimelineEntry | None
    latest_context: ResearchStockContextDTO


@dataclass(frozen=True)
class _BrokerOrigin:
    route: str
    workspace_key: str
    market_page: Any = None
    theme_selection: ThemeMemberNavigation | None = None
    strength_selection: Any = None
    realtime_selection: Any = None
    research_context: Any = None
    research_page: Any = None
    research_tab: Any = None
    research_origin: str | None = None
    research_detail_tab: str | None = None
    research_section_index: int | None = None
    portfolio_state: dict[str, Any] | None = None
    historical_return: Any = None
    timeline_pending: Any = None
    timeline_detail: Any = None
    scroll_position: int | None = None

    def return_label(self, code: str) -> str:
        if self.theme_selection is not None:
            selection = self.theme_selection
            return f"題材「{selection.theme_key[1]}」 · {selection.origin_stock_code} · {selection.source_data_date}"
        if self.workspace_key == "stock_research":
            label = "個股研究"
        elif self.workspace_key == "portfolio":
            acct = (
                self.portfolio_state.get("account_kind")
                if isinstance(self.portfolio_state, Mapping)
                else None
            )
            label = {
                "manual": "手動登錄帳",
                "user_declared": "聲明持倉",
                "paper": "Paper 模擬帳",
            }.get(str(acct or ""), "持倉")
        elif self.strength_selection is not None:
            label = "強弱勢排行"
        else:
            label = next((r.label for r in PRODUCT_ROUTES if r.route_id == self.route), "來源")
        return f"{label} · {code}"


@dataclass(frozen=True)
class _PortfolioTimelineOrigin:
    route: str
    stock_code: str
    portfolio_state: dict[str, Any]

    def return_label(self) -> str:
        acct = self.portfolio_state.get("account_kind")
        label = {
            "manual": "手動登錄帳",
            "user_declared": "聲明持倉",
            "paper": "Paper 模擬帳",
        }.get(str(acct or ""), "持倉")
        return f"{label} · {self.stock_code}"


@dataclass(frozen=True)
class _BrokerReportReturn:
    stock_code: str
    data_date: str
    period: object
    scope: object
    requested_date: object
    snapshot: object
    selection: object
    scroll_position: int


class MainWindow(QMainWindow):
    """主窗口"""

    # Keep a usable compact viewport while allowing the responsive navigation
    # and workspace pages to shrink below their desktop size hints.  The
    # previous implicit QMainWindow minimum could be inherited from whichever
    # page was active (Runtime was about 480--800 px wide), so a narrow-window
    # smoke probe was constrained before the navigation-collapse logic ran.
    RESPONSIVE_MIN_WIDTH = 320

    _DecisionDeskMarketRegimeProvider = DecisionDeskMarketRegimeProvider

    def _create_decision_desk_builder(self) -> DecisionDeskSnapshotBuilder:
        composition = build_decision_desk_composition(
            config=self.config,
            regime_service=self.regime_service,
            portfolio_service=self.portfolio_service,
            watchlist_service=self.watchlist_service,
            broker_flow_service=getattr(self, "broker_flow_service", None),
            smart_money_service=getattr(self, "smart_money_semantic_service", None),
            market_frame_loader=getattr(self, "decision_market_frame_loader", None),
            industry_strength_service=getattr(self, "industry_strength_service", None),
            dependencies={
                "DecisionMarketFrameLoader": DecisionMarketFrameLoader,
                "MarketBreadthService": MarketBreadthService,
                "SQLiteDailyPriceMarketBreadthProvider": SQLiteDailyPriceMarketBreadthProvider,
                "SectorRotationService": SectorRotationService,
                "SQLiteIndustryIndexSectorRotationProvider": SQLiteIndustryIndexSectorRotationProvider,
                "IndustryStrengthService": IndustryStrengthService,
                "PortfolioConditionMonitor": PortfolioConditionMonitor,
                "PortfolioChipService": PortfolioChipService,
                "PortfolioAlertService": PortfolioAlertService,
                "WatchlistServiceWatchlistProvider": WatchlistServiceWatchlistProvider,
                "SQLiteRankingProvider": SQLiteRankingProvider,
                "WatchlistTriggerService": WatchlistTriggerService,
                "SQLiteDailyPriceRelativeStrengthLiquidityProvider": SQLiteDailyPriceRelativeStrengthLiquidityProvider,
                "RelativeStrengthLiquidityService": RelativeStrengthLiquidityService,
                "DecisionDeskSnapshotBuilder": DecisionDeskSnapshotBuilder,
                "MarketDataVisibilityService": MarketDataVisibilityService,
            },
        )
        self.decision_market_frame_loader = composition.market_frame_loader
        if getattr(self.config, "output_root", None) is not None:
            composition.builder.recommendation_provider = (
                SavedRecommendationDeskProvider(self.config)
            )
        return composition.builder

    def _capture_latest_decision_desk_snapshot(self, target_date: Any):
        """依最新本機行情建立並保存今日共用決策快照（於背景執行緒呼叫）。"""
        from app_module.decision_desk_snapshot_storage_dtos import (
            build_stored_decision_desk_snapshot,
        )

        snapshot = self.decision_desk_builder.build_snapshot(target_date)
        stored = build_stored_decision_desk_snapshot(
            snapshot,
            decision_date=target_date.isoformat(),
        )
        writer = DecisionDeskSnapshotRepository(self.config, read_only=False)
        return writer.save_snapshot(stored)

    def _on_decision_desk_snapshot_captured(self) -> None:
        workbench_view = getattr(self, "workbench_view", None)
        if workbench_view is not None and hasattr(workbench_view, "refresh_dashboard"):
            workbench_view.refresh_dashboard()

    def _build_latest_theme_research_snapshot(self, catalog_root: Path):
        """依最新本機行情建立題材研究快照（於背景執行緒呼叫）。"""
        from app_module.theme_research_snapshot_builder import build_theme_research_snapshot

        return build_theme_research_snapshot(
            db_path=Path(self.config.db_file),
            mapping_csv=Path(self.config.meta_data_dir) / "industry_theme_stock_map.csv",
            catalog_root=catalog_root,
            overwrite=True,
        )

    def _on_theme_snapshot_built(self) -> None:
        workbench_view = getattr(self, "workbench_view", None)
        if workbench_view is not None and hasattr(workbench_view, "refresh_dashboard"):
            workbench_view.refresh_dashboard()

    def _bind_selected_journey_readers(self) -> None:
        from app_module.stock_research_chart_marker_composition import (
            ChartMarkerSource, SelectedPortfolioTradeReadAdapter, SelectedJournalReadAdapter,
        )
        from app_module.stock_research_chart_marker_reader import StockChartMarkerRecordSource
        store = self.portfolio_service.store
        route = getattr(store, "route", None)
        if route is not None:
            self.decision_outcome_journey_service.portfolio_trade_reader = SelectedPortfolioTradeReadAdapter(
                ChartMarkerSource(store.trades_file, StockChartMarkerRecordSource.ACTUAL_TRADES,
                                  store._io_custody.guard), account_id=route.identity.key)
        paths = self.journal_storage_selection.paths
        if paths is not None:
            legacy = self.journal_storage_selection.legacy_read_only
            def guard(path: Path) -> Path:
                paths.assert_selected(path, legacy_read_only=legacy)
                return path
            self.decision_outcome_journey_service.journal_reader = SelectedJournalReadAdapter(
                ChartMarkerSource(self.journal_service.store.journal_file,
                                  StockChartMarkerRecordSource.RECOMMENDATION_CONFIRMATIONS, guard),
                journal_paths=paths, legacy_read_only=legacy)

    def _clear_stock_chart_markers(self, _context: object = None) -> None:
        self._chart_marker_generation = getattr(self, "_chart_marker_generation", 0) + 1
        worker = getattr(self, "_chart_marker_worker", None)
        if worker is not None:
            try:
                if worker.isRunning():
                    worker.cancel(wait=False)
            except RuntimeError:
                pass
        workspace = getattr(self, "stock_research_workspace", None)
        if workspace is not None:
            workspace.report_view.set_chart_marker_reader(None, None)

    def _load_stock_chart_markers(self, report: object) -> None:
        from app_module.stock_research_chart_marker_composition import ChartMarkerSource, compose_saved_chart_markers
        from app_module.stock_research_chart_marker_reader import StockChartMarkerRecordSource, StockChartMarkerReadResult
        from app_module.stock_research_report_dtos import StockResearchReportDTO
        from ui_qt.views.stock_research_report_view import _stock_chart_cutoff_date
        from ui_qt.workers.task_worker import TaskWorker

        self._clear_stock_chart_markers()
        workspace = self.stock_research_workspace
        if workspace is None or not isinstance(report, StockResearchReportDTO):
            return
        view = workspace.report_view
        context = view._loaded_request_context
        if context is None or view._loaded_report is not report or not context.source_id:
            return
        cutoff = _stock_chart_cutoff_date(report, context)
        if not cutoff or context.stock_code != report.stock_code:
            return
        generation = self._chart_marker_generation
        store = self.portfolio_service.store
        route = getattr(store, "route", None)
        account_id = route.identity.key if route is not None else "default"
        journal_paths = self.journal_storage_selection.paths
        legacy_journal = self.journal_storage_selection.legacy_read_only
        def journal_guard(path: Path) -> Path:
            if journal_paths is not None:
                journal_paths.assert_selected(path, legacy_read_only=legacy_journal)
            return path
        sources = (
            ChartMarkerSource(store.trades_file, StockChartMarkerRecordSource.ACTUAL_TRADES,
                              store._io_custody.guard),
            ChartMarkerSource(self.journal_service.store.journal_file,
                              StockChartMarkerRecordSource.RECOMMENDATION_CONFIRMATIONS, journal_guard),
        )
        worker = TaskWorker(compose_saved_chart_markers, report, cutoff_date=cutoff,
                            account_id=account_id, expected_source_id=context.source_id, sources=sources)
        self._chart_marker_worker = worker
        def apply(result: object) -> None:
            if (generation != self._chart_marker_generation or view._closing
                    or getattr(self, "_shutdown_close_requested", False)
                    or view._loaded_report is not report or view._loaded_request_context != context):
                return
            if isinstance(result, StockChartMarkerReadResult):
                view._chart_marker_diagnostics = result.diagnostics
                view.set_chart_marker_evidence(result.candidates, result.identities)
        worker.finished.connect(apply)
        worker.native_thread_finished.connect(
            lambda: setattr(self, "_chart_marker_worker", None)
            if getattr(self, "_chart_marker_worker", None) is worker else None
        )
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _clear_personal_h20_product(self, _context: object = None) -> None:
        self._personal_h20_generation = getattr(self, "_personal_h20_generation", 0) + 1
        worker = getattr(self, "_personal_h20_worker", None)
        if worker is not None:
            try:
                if worker.isRunning():
                    worker.cancel(wait=False)
            except RuntimeError:
                pass
        self._personal_h20_saved_context = None
        self._personal_h20_saved_reference = None
        self._personal_h20_saved_evidence = None
        self._personal_h20_bookmark_evidence = None
        workspace = getattr(self, "stock_research_workspace", None)
        if workspace is not None:
            clear_chart = getattr(workspace.report_view, "clear_personal_h20_price_chart", None)
            if callable(clear_chart):
                clear_chart()
            workspace.report_view.personal_h20_label.setText("個人 H20 模型：等待此股受驗預測")
            workspace.clear_personal_h20_saved_summary()

    def _open_personal_h20_bookmark_state(self, value: object) -> None:
        """只沿收藏控制項已核的原版本開啟歷史研究。"""
        from app_module.recommendation.personal_h20_research_bookmark import PersonalH20ResearchBookmarkState
        from app_module.recommendation.personal_h20_bookmark_product_evidence import project_personal_h20_bookmark_product_evidence

        if not isinstance(value, PersonalH20ResearchBookmarkState) or getattr(self, "_shutdown_close_requested", False):
            return
        try:
            project_personal_h20_bookmark_product_evidence(value)
            market_root, config_path = self._personal_h20_configuration()
        except (OSError, TypeError, ValueError) as exc:
            self.statusBar().showMessage("原 H20 收藏無法核驗：" + str(exc)[:300])
            return
        bookmark, row = value.bookmark, value.selected_row
        context = ResearchStockContextDTO(
            stock_code=row.symbol, decision_date=bookmark.decision_date,
            data_date=row.source_date or "", result_id="", identity_status="personal_research_only",
            source_snapshot_id=bookmark.cycle_id, source_snapshot_hash=bookmark.manifest_sha256,
            profile_id=bookmark.source_candidate_id, source_id=bookmark.bookmark_id,
            source_version=bookmark.source_contract_hash, source_kind="personal_h20_research_bookmark",
            source_label="原版本個人 H20 研究收藏；效果與自然結果尚待核驗", source_workspace="watchlist",
        )
        self._personal_h20_bookmark_origin = (context, value, market_root, config_path)
        self._open_stock_research_context(context)

    def _personal_h20_bookmark_origin_for_context(self, context: object) -> tuple[Any, ...] | None:
        from app_module.recommendation.personal_h20_research_bookmark import PersonalH20ResearchBookmarkState

        origin = getattr(self, "_personal_h20_bookmark_origin", None)
        if (getattr(context, "source_kind", None) != "personal_h20_research_bookmark"
                or not isinstance(origin, tuple) or len(origin) != 4 or origin[0] != context
                or not isinstance(origin[1], PersonalH20ResearchBookmarkState)):
            return None
        bookmark = origin[1].bookmark
        try:
            configured = self._personal_h20_configuration() == (origin[2], origin[3])
        except (OSError, TypeError, ValueError):
            configured = False
        if (not configured or getattr(context, "source_workspace", None) != "watchlist"
                or getattr(context, "stock_code", None) != bookmark.stock_code
                or getattr(context, "source_id", None) != bookmark.bookmark_id
                or getattr(context, "source_snapshot_hash", None) != bookmark.manifest_sha256
                or getattr(context, "source_snapshot_id", None) != bookmark.cycle_id
                or getattr(context, "source_version", None) != bookmark.source_contract_hash
                or getattr(context, "profile_id", None) != bookmark.source_candidate_id
                or getattr(context, "decision_date", None) != bookmark.decision_date):
            return None
        return origin

    def _handle_personal_h20_bookmark_context(self, context: object, *, force: bool = False) -> None:
        """收藏摘要與報告獨立；重驗只讀原 bookmark，不碰 current reference。"""
        from app_module.recommendation.personal_h20_research_bookmark import PersonalH20ResearchBookmarkState
        from app_module.recommendation.personal_h20_bookmark_product_evidence import project_personal_h20_bookmark_product_evidence
        from app_module.recommendation.personal_h20_product_evidence import PersonalH20ProductEvidence
        from app_module.recommendation.personal_h20_price_chart import (
            PersonalH20BookmarkVerifiedViewV1,
            personal_h20_bookmark_identity_sha256,
            project_personal_h20_bookmark_price_chart,
        )
        from scripts.scheduled.personal_h20_bookmark_read_session import (
            read_personal_h20_research_bookmark_view_with_session,
        )
        from ui_qt.workers.task_worker import TaskWorker

        workspace = getattr(self, "stock_research_workspace", None)
        if workspace is None:
            return
        origin = self._personal_h20_bookmark_origin_for_context(context)
        if origin is None:
            self._clear_personal_h20_product()
            workspace.set_personal_h20_saved_evidence(PersonalH20ProductEvidence(
                stock_code=str(getattr(context, "stock_code", "") or "unknown"), status="unavailable",
                reason="personal_h20_bookmark_origin_identity_mismatch"), context=context, retry_allowed=False)
            return
        if getattr(self, "_shutdown_close_requested", False) or workspace.report_view._closing:
            return
        _context, state, market_root, config_path = origin
        bookmark = state.bookmark
        sqlite_read_root = self._personal_h20_sqlite_read_root()
        self._clear_personal_h20_product()
        generation = self._personal_h20_generation

        def current() -> bool:
            latest_origin = self._personal_h20_bookmark_origin_for_context(context)
            return (generation == self._personal_h20_generation
                and not getattr(self, "_shutdown_close_requested", False)
                and not workspace.report_view._closing and workspace.report_view.context == context
                and self._personal_h20_sqlite_read_root() == sqlite_read_root
                and latest_origin is not None and latest_origin[1].bookmark.to_dict() == bookmark.to_dict())

        def publish(value: object) -> None:
            if not current():
                return
            view = workspace.report_view
            chart_projection = None
            chart_reason_code: str | None = None
            if type(value) is PersonalH20BookmarkVerifiedViewV1:
                checked_state = value.state
                try:
                    if type(checked_state) is not PersonalH20ResearchBookmarkState:
                        raise ValueError("personal_h20_bookmark_recheck_state_invalid")
                    if checked_state.bookmark.to_dict() != bookmark.to_dict():
                        raise ValueError("personal_h20_bookmark_recheck_identity_mismatch")
                    evidence = project_personal_h20_bookmark_product_evidence(checked_state)
                except (TypeError, ValueError) as exc:
                    evidence = PersonalH20ProductEvidence(bookmark.stock_code, "unavailable", str(exc))
                else:
                    self._personal_h20_bookmark_origin = (context, checked_state, market_root, config_path)
                    try:
                        chart_projection = project_personal_h20_bookmark_price_chart(
                            checked_state,
                            value.price_chart,
                            stock_code=bookmark.stock_code,
                        )
                    except (TypeError, ValueError):
                        # 圖表旁路失敗不得改變已核收藏 evidence。
                        chart_projection = None
                        chart_reason_code = value.price_chart_reason_code or "chart_observer_failed"
                    else:
                        chart_reason_code = value.price_chart_reason_code
            elif isinstance(value, PersonalH20ResearchBookmarkState):
                try:
                    if value.bookmark.to_dict() != bookmark.to_dict():
                        raise ValueError("personal_h20_bookmark_recheck_identity_mismatch")
                    evidence = project_personal_h20_bookmark_product_evidence(value)
                except (TypeError, ValueError) as exc:
                    evidence = PersonalH20ProductEvidence(bookmark.stock_code, "unavailable", str(exc))
                else:
                    self._personal_h20_bookmark_origin = (context, value, market_root, config_path)
            elif isinstance(value, PersonalH20ProductEvidence) and value.stock_code == bookmark.stock_code:
                evidence = value
            else:
                evidence = PersonalH20ProductEvidence(bookmark.stock_code, "unavailable", "personal_h20_bookmark_reader_invalid_state")
            self._personal_h20_bookmark_evidence = evidence
            workspace.set_personal_h20_saved_evidence(evidence, context=context)
            if (view._loaded_report is not None
                    and view._loaded_report.stock_code == bookmark.stock_code
                    and view._loaded_request_context == context
                    and view.context == context):
                view.set_personal_h20_evidence(evidence)
            if type(value) is PersonalH20BookmarkVerifiedViewV1:
                view.set_personal_h20_price_chart(
                    chart_projection,
                    context=context,
                    expected_capture_sha256=bookmark.selected_row.capture_sha256,
                    expected_origin_identity_sha256=personal_h20_bookmark_identity_sha256(bookmark),
                    reason_code=chart_reason_code,
                )
            if evidence.status == "available":
                workspace.personal_h20_saved_summary.setText(
                    workspace.personal_h20_saved_summary.text() + "\n原保存研究收藏：" + evidence.reason)

        if not force:
            publish(state)
            return
        workspace.show_personal_h20_saved_loading(context, feature_date=state.selected_row.feature_as_of_date or "")
        workspace.set_personal_h20_saved_busy(True)
        worker = TaskWorker(read_personal_h20_research_bookmark_view_with_session, bookmark,
            config_path=config_path, market_root=market_root,
            sqlite_read_root=sqlite_read_root,
            progress_callback=lambda message: worker.progress.emit(message, 0))
        self._personal_h20_worker = worker
        worker.progress.connect(lambda message, _percent: workspace.personal_h20_saved_summary.setText(
            "正在重驗原收藏：" + message) if current() else None)
        worker.finished.connect(publish)
        worker.error.connect(lambda message: publish(PersonalH20ProductEvidence(
            bookmark.stock_code, "unavailable", str(message).splitlines()[0][:300] or "personal_h20_bookmark_recheck_failed")))
        def cleanup() -> None:
            if getattr(self, "_personal_h20_worker", None) is worker:
                self._personal_h20_worker = None
                workspace.set_personal_h20_saved_busy(False)
        worker.native_thread_finished.connect(cleanup)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _personal_h20_saved_origin_for_context(self, context: object) -> tuple[object, object] | None:
        """只接受目前已核驗母體中精確選取的保存 H20 列。"""

        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductReference,
        )
        from app_module.recommendation.personal_h20_research_cohort import (
            PersonalH20ResearchSelection,
        )

        if getattr(context, "source_kind", None) != "personal_h20_saved_cohort":
            return None
        origin = getattr(self, "_personal_h20_research_origin", None)
        if not isinstance(origin, tuple) or len(origin) != 3 or origin[0] != context:
            return None
        _, selection, reference = origin
        if (not isinstance(selection, PersonalH20ResearchSelection)
                or not isinstance(reference, PersonalH20ProductReference)):
            return None
        try:
            market_root, _config_path = self._personal_h20_configuration()
            activation = reference.activation
            pins_match = (
                context.source_workspace == "recommendation"
                and context.identity_status == "personal_research_only"
                and context.stock_code == selection.symbol
                and context.source_id == selection.prediction_id
                and context.source_snapshot_id == selection.cycle_id == reference.cycle_id
                and context.source_snapshot_hash == selection.manifest_sha256 == reference.manifest_sha256
                and context.profile_id == selection.candidate_id == activation.candidate_id
                and context.source_version == selection.contract_hash == activation.model_contract_hash
                and context.decision_date == reference.decision_date
                and bool(context.data_date)
                and len(selection.capture_sha256) == 71
                and selection.capture_sha256.startswith("sha256:")
                and all(char in "0123456789abcdef" for char in selection.capture_sha256[7:])
                and activation.enabled
                and Path(activation.market_root) == market_root
            )
        except (AttributeError, OSError, TypeError, ValueError):
            return None
        return (selection, reference) if pins_match else None

    def _personal_h20_saved_feature_date(
        self, context: object, selection: object, reference: object
    ) -> str:
        """從同一份已核驗 cohort 回填預測特徵日，不猜測缺失日期。"""

        from datetime import date

        cohort = getattr(getattr(self, "personal_h20_research_widget", None), "_cohort", None)
        if cohort is None or (
            cohort.manifest_sha256 != getattr(selection, "manifest_sha256", None)
            or cohort.manifest_sha256 != getattr(reference, "manifest_sha256", None)
            or cohort.candidate_id != getattr(selection, "candidate_id", None)
            or cohort.contract_hash != getattr(selection, "contract_hash", None)
            or cohort.cycle_id != getattr(selection, "cycle_id", None)
            or cohort.decision_date != getattr(reference, "decision_date", None)
        ):
            return ""
        for row in cohort.rows:
            if row.symbol != getattr(selection, "symbol", None):
                continue
            feature_date = str(row.feature_as_of_date or "")
            if (row.status != "available"
                    or row.sample_id != getattr(selection, "sample_id", None)
                    or row.prediction_id != getattr(selection, "prediction_id", None)
                    or row.capture_sha256 != getattr(selection, "capture_sha256", None)
                    or row.decision_date != getattr(context, "decision_date", None)
                    or row.source_date != getattr(context, "data_date", None)
                    or not feature_date):
                return ""
            try:
                if date.fromisoformat(feature_date) >= date.fromisoformat(str(context.decision_date)):
                    return ""
            except (TypeError, ValueError):
                return ""
            return feature_date
        return ""

    def _handle_personal_h20_context_changed(self, context: object, *, force: bool = False) -> None:
        """對精確保存 H20 下鑽獨立讀取；報告分域成功與否不影響此路徑。"""
        if getattr(context, "source_kind", None) == "personal_h20_research_bookmark":
            self._handle_personal_h20_bookmark_context(context, force=force)
            return

        workspace = getattr(self, "stock_research_workspace", None)
        if workspace is None or getattr(context, "source_kind", None) != "personal_h20_saved_cohort":
            self._clear_personal_h20_product()
            return
        if (getattr(self, "_shutdown_close_requested", False)
                or workspace.report_view._closing):
            self._clear_personal_h20_product()
            return
        origin = self._personal_h20_saved_origin_for_context(context)
        if origin is None:
            self._clear_personal_h20_product()
            from app_module.recommendation.personal_h20_product_evidence import (
                PersonalH20ProductEvidence,
            )

            workspace.set_personal_h20_saved_evidence(PersonalH20ProductEvidence(
                stock_code=str(getattr(context, "stock_code", "") or "unknown"),
                status="unavailable",
                reason="saved_h20_selection_reference_pin_mismatch",
            ), context=context, retry_allowed=False)
            return
        selection, reference = origin
        worker = getattr(self, "_personal_h20_worker", None)
        same_read = (
            getattr(self, "_personal_h20_saved_context", None) == context
            and getattr(self, "_personal_h20_saved_reference", None) == reference
            and (getattr(self, "_personal_h20_saved_evidence", None) is not None
                 or worker is not None and not worker.isFinished())
        )
        if same_read and not force:
            return
        self._clear_personal_h20_product()
        self._personal_h20_saved_context = context
        self._personal_h20_saved_reference = reference
        workspace.show_personal_h20_saved_loading(
            context,
            feature_date=self._personal_h20_saved_feature_date(context, selection, reference),
        )
        market_root, config_path = self._personal_h20_configuration()
        self._start_personal_h20_saved_product_read(
            context, selection, reference, market_root=market_root, config_path=config_path
        )

    def _recheck_personal_h20_saved_evidence(self) -> None:
        """由明確按鈕重驗目前保存來源，不重新選 latest。"""

        workspace = getattr(self, "stock_research_workspace", None)
        context = getattr(getattr(workspace, "report_view", None), "context", None)
        if getattr(context, "source_kind", None) == "personal_h20_research_bookmark":
            self._handle_personal_h20_bookmark_context(context, force=True)
            return
        if (workspace is None or context is None
                or getattr(context, "source_kind", None) != "personal_h20_saved_cohort"
                or self._personal_h20_saved_origin_for_context(context) is None):
            return
        origin = self._personal_h20_saved_origin_for_context(context)
        if getattr(self, "_personal_h20_origin_view", None) is not None and origin is not None:
            self._clear_personal_h20_product()
            workspace.show_personal_h20_saved_loading(context)
            self._refresh_personal_h20_cohort(origin[0], open_research=True)
            return
        self._handle_personal_h20_context_changed(context, force=True)

    def _start_personal_h20_saved_product_read(
        self,
        context: object,
        selection: object,
        reference: object,
        *,
        market_root: Path,
        config_path: Path,
    ) -> None:
        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductEvidence,
        )
        from scripts.scheduled.personal_h20_daily_hook import (
            read_personal_h20_product_for_stock_with_session,
            project_personal_h20_verified_cohort_selection_with_chart_reference,
        )
        from app_module.recommendation.personal_h20_verified_cohort_view import (
            PersonalH20VerifiedCohortView,
        )
        from app_module.recommendation.personal_h20_price_chart import (
            PersonalH20SelectedProductProjectionV1,
            personal_h20_reference_identity_sha256,
        )
        from ui_qt.workers.task_worker import TaskWorker

        workspace = self.stock_research_workspace
        view = workspace.report_view
        generation = self._personal_h20_generation
        stock_code = str(getattr(context, "stock_code", ""))
        sqlite_read_root = self._personal_h20_sqlite_read_root()
        cohort_view = getattr(self, "_personal_h20_origin_view", None)
        use_verified_view = (
            type(cohort_view) is PersonalH20VerifiedCohortView
            and cohort_view is getattr(self, "_personal_h20_cohort_view", None)
            and cohort_view.reference == reference
            and sqlite_read_root is not None
        )
        def current() -> bool:
            try:
                configured = self._personal_h20_configuration() == (market_root, config_path)
            except (OSError, TypeError, ValueError):
                configured = False
            return (
                generation == self._personal_h20_generation
                and not view._closing
                and not getattr(self, "_shutdown_close_requested", False)
                and view.context == context
                and self._personal_h20_saved_origin_for_context(context) == (selection, reference)
                and getattr(self, "_personal_h20_saved_context", None) == context
                and getattr(self, "_personal_h20_saved_reference", None) == reference
                and self._personal_h20_sqlite_read_root() == sqlite_read_root
                and configured
                and (not use_verified_view or (
                    getattr(self, "_personal_h20_origin_view", None) is cohort_view
                    and getattr(self, "_personal_h20_cohort_view", None) is cohort_view
                ))
            )

        def checked_evidence(value: object) -> PersonalH20ProductEvidence:
            if not isinstance(value, PersonalH20ProductEvidence):
                return PersonalH20ProductEvidence(
                    stock_code=stock_code,
                    status="unavailable",
                    reason="saved_h20_reader_returned_invalid_evidence",
                )
            if value.stock_code != stock_code:
                return PersonalH20ProductEvidence(
                    stock_code=stock_code,
                    status="unavailable",
                    reason="saved_h20_reader_stock_mismatch",
                )
            if value.status == "available" and (
                value.candidate_id != getattr(selection, "candidate_id", None)
                or value.sample_id != getattr(selection, "sample_id", None)
                or value.prediction_id != getattr(selection, "prediction_id", None)
                or value.decision_date != getattr(reference, "decision_date", None)
                or value.decision_date != getattr(context, "decision_date", None)
                or value.source_date != getattr(context, "data_date", None)
                or getattr(selection, "symbol", None) != stock_code
            ):
                return PersonalH20ProductEvidence(
                    stock_code=stock_code,
                    status="unavailable",
                    reason="saved_h20_evidence_does_not_match_selected_pins",
                )
            return value

        def publish(value: object) -> None:
            if not current():
                return
            price_chart_projection = None
            if type(value) is PersonalH20SelectedProductProjectionV1:
                price_chart_projection = value.price_chart
                value = value.evidence
            evidence = checked_evidence(value)
            self._personal_h20_saved_evidence = evidence
            workspace.set_personal_h20_saved_evidence(evidence, context=context)
            view.set_personal_h20_evidence(evidence)
            if use_verified_view:
                chart_reason_code = (
                    None if price_chart_projection is not None
                    else getattr(getattr(cohort_view, "price_chart", None), "reason_code", None)
                    or "chart_observer_failed"
                )
                workspace.report_view.set_personal_h20_price_chart(
                    price_chart_projection,
                    context=context,
                    expected_capture_sha256=selection.capture_sha256,
                    expected_origin_identity_sha256=personal_h20_reference_identity_sha256(reference),
                    reason_code=chart_reason_code,
                )
            if use_verified_view and evidence.status == "available":
                workspace.personal_h20_saved_summary.setText(
                    workspace.personal_h20_saved_summary.text()
                    + f"\n沿用完整名單核驗（UTC）：{cohort_view.completed_at_utc.isoformat()}；來源未持續監測。"
                )
            workspace.set_personal_h20_saved_busy(True)

        if use_verified_view:
            worker = TaskWorker(
                project_personal_h20_verified_cohort_selection_with_chart_reference,
                cohort_view, selection, config_path=config_path,
                market_root=market_root, sqlite_read_root=sqlite_read_root,
            )
        else:
            worker = TaskWorker(
                read_personal_h20_product_for_stock_with_session,
                config_path,
                stock_code=stock_code,
                market_root=market_root,
                expected_reference=reference,
                sqlite_read_root=sqlite_read_root,
                require_sqlite_copy=True,
                progress_callback=lambda message: worker.progress.emit(message, 0),
            )
        self._personal_h20_worker = worker
        workspace.set_personal_h20_saved_busy(True)
        worker.progress.connect(lambda message, _percent: workspace.personal_h20_saved_summary.setText(
            "正在核驗所選保存來源：" + message) if current() else None)
        worker.finished.connect(publish)
        worker.error.connect(lambda message: publish(PersonalH20ProductEvidence(
            stock_code=stock_code,
            status="unavailable",
            reason=str(message).splitlines()[0][:300] or "saved_h20_reader_failed",
        )))
        def cleanup() -> None:
            if getattr(self, "_personal_h20_worker", None) is worker:
                self._personal_h20_worker = None
                workspace.set_personal_h20_saved_busy(False)

        worker.native_thread_finished.connect(cleanup)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _load_personal_h20_product(self, report: object) -> None:
        from app_module.stock_research_report_dtos import StockResearchReportDTO
        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductEvidence,
        )
        from ui_qt.workers.task_worker import TaskWorker
        from scripts.scheduled.personal_h20_daily_hook import read_personal_h20_product_for_stock_with_session

        workspace = getattr(self, "stock_research_workspace", None)
        if workspace is None or not isinstance(report, StockResearchReportDTO):
            self._clear_personal_h20_product()
            return
        view = workspace.report_view
        context = view._loaded_request_context
        if context is None or view._loaded_report is not report or context.stock_code != report.stock_code:
            self._clear_personal_h20_product()
            return
        if context.source_kind == "personal_h20_research_bookmark":
            evidence = getattr(self, "_personal_h20_bookmark_evidence", None)
            if evidence is not None and self._personal_h20_bookmark_origin_for_context(context) is not None:
                view.set_personal_h20_evidence(evidence)
            return
        if context.source_kind == "personal_h20_saved_cohort":
            origin = self._personal_h20_saved_origin_for_context(context)
            if origin is None:
                self._handle_personal_h20_context_changed(context)
                return
            selection, reference = origin
            if (getattr(self, "_personal_h20_saved_context", None) != context
                    or getattr(self, "_personal_h20_saved_reference", None) != reference):
                self._handle_personal_h20_context_changed(context)
            evidence = getattr(self, "_personal_h20_saved_evidence", None)
            if (evidence is not None
                    and getattr(self, "_personal_h20_saved_context", None) == context
                    and getattr(self, "_personal_h20_saved_reference", None) == reference
                    and getattr(selection, "symbol", None) == report.stock_code):
                view.set_personal_h20_evidence(evidence)
            return
        existing_worker = getattr(self, "_personal_h20_worker", None)
        if existing_worker is not None and existing_worker.isRunning():
            self.statusBar().showMessage("H20 保存來源仍在核驗或安全收尾，請稍候。")
            return
        self._clear_personal_h20_product()
        generation = self._personal_h20_generation
        market_root = Path(self.config.data_root)
        sqlite_read_root = self._personal_h20_sqlite_read_root()
        configured = os.environ.get("PERSONAL_H20_ACTIVATION_CONFIG")
        config_path = Path(configured) if configured else market_root / "personal" / "recommendation_h20" / "activation.json"
        expected_reference = None
        if context.source_kind == "personal_h20_saved_cohort":
            origin = getattr(self, "_personal_h20_research_origin", None)
            if origin is None or origin[0] != context:
                return
            expected_reference = origin[2]
        worker = TaskWorker(read_personal_h20_product_for_stock_with_session, config_path,
            stock_code=report.stock_code, market_root=market_root,
            expected_reference=expected_reference,
            sqlite_read_root=sqlite_read_root, require_sqlite_copy=True,
            progress_callback=lambda message: worker.progress.emit(message, 0))
        self._personal_h20_worker = worker
        button = getattr(view, "personal_h20_load_button", None)
        if button is not None:
            button.setEnabled(False)
            view.personal_h20_label.setText("個人 H20 模型：正在背景核驗保存來源。")

        def current() -> bool:
            return (generation == self._personal_h20_generation and not view._closing
                    and not getattr(self, "_shutdown_close_requested", False)
                    and view._loaded_report is report and view._loaded_request_context == context
                    and self._personal_h20_sqlite_read_root() == sqlite_read_root)

        def apply(result: object) -> None:
            if not current():
                return
            if isinstance(result, PersonalH20ProductEvidence):
                view.set_personal_h20_evidence(result)

        worker.finished.connect(apply)
        worker.progress.connect(lambda message, _percent: self.statusBar().showMessage(
            "正在核驗 H20 保存來源：" + message) if current() else None)
        def failed(message: str) -> None:
            if not current():
                return
            view.set_personal_h20_evidence(PersonalH20ProductEvidence(
                stock_code=report.stock_code, status="unavailable", reason=str(message)))
            self.statusBar().showMessage("此股 H20 保存來源讀取失敗；摘要已列原因，未使用其他日期預測。")
        worker.error.connect(failed)
        worker.native_thread_finished.connect(
            lambda: button.setEnabled(True) if button is not None and current() else None
        )
        worker.native_thread_finished.connect(
            lambda: setattr(self, "_personal_h20_worker", None)
            if getattr(self, "_personal_h20_worker", None) is worker else None)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _personal_h20_configuration(self) -> tuple[Path, Path]:
        market_root = Path(self.config.data_root)
        configured = os.environ.get("PERSONAL_H20_ACTIVATION_CONFIG")
        return market_root, (Path(configured) if configured else
            market_root / "personal" / "recommendation_h20" / "activation.json")

    def _personal_h20_sqlite_read_root(self) -> Path | None:
        """回傳 bootstrap 已驗證的 H20 私有副本根；不自行推測預設路徑。"""

        configured = getattr(self.config, "personal_h20_sqlite_read_root", None)
        return None if configured is None else Path(configured)

    def _ensure_personal_h20_loading_visible(self) -> None:
        recommendation = getattr(self, "recommendation_view", None)
        tabs = getattr(recommendation, "result_source_tabs", None)
        panel = getattr(self, "personal_h20_research_panel", None)
        status_label = getattr(self, "_personal_h20_loading_label", None)
        reveal = getattr(recommendation, "ensure_result_widget_visible", None)
        if (tabs is not None and panel is not None and tabs.currentWidget() is panel
                and status_label is not None and callable(reveal)):
            reveal(status_label)

    def _mount_personal_h20_research(self, recommendation: Any) -> None:
        """既有推薦工作區掛入保存母體；選頁才唯讀載入。"""
        from ui_qt.widgets.personal_h20_research_widget import PersonalH20ResearchWidget

        panel = QWidget(recommendation)
        panel.setProperty("v2_screener_ml_route", True)
        panel.setProperty("v2_screener_source_key", "personal_h20")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)
        heading = QLabel("ML 研究", panel)
        heading.setStyleSheet("font-size: 18px; font-weight: 700;")
        refresh = QPushButton("重讀已保存名單", panel)
        refresh.setToolTip("依原 manifest 與保存 pins 重新核驗完整名單；讀取期間不會啟動第二次讀取。")
        loading_label = QLabel("尚未開始讀取保存的 H20 名單。", panel)
        loading_label.setWordWrap(True)
        loading_policy = loading_label.sizePolicy()
        loading_policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        loading_label.setSizePolicy(loading_policy)
        loading_label.setMinimumWidth(0)
        cancel_read = QPushButton("取消名單讀取", panel)
        cancel_read.setEnabled(False)
        cancel_read.hide()
        widget = PersonalH20ResearchWidget(panel)
        actions = QHBoxLayout()
        actions.addWidget(heading)
        actions.addStretch(1)
        actions.addWidget(refresh)
        actions.addWidget(cancel_read)
        layout.addLayout(actions)
        layout.addWidget(loading_label)
        layout.addWidget(widget, 1)
        set_scroll_content_constraints(panel)
        self.personal_h20_research_widget = widget
        self.personal_h20_research_panel = panel
        self._personal_h20_refresh_button = refresh
        self._personal_h20_loading_label = loading_label
        self._personal_h20_cancel_read_button = cancel_read
        timer = QTimer(panel)
        timer.setInterval(1000)
        self._personal_h20_loading_timer = timer
        def show_waiting() -> None:
            if widget._closing or getattr(self, "_shutdown_close_requested", False):
                timer.stop()
                return
            elapsed = int(time.monotonic() - self._personal_h20_read_started_at)
            phase = getattr(self, "_personal_h20_read_phase", "準備原保存名單")
            if getattr(self, "_personal_h20_cancel_requested", False):
                loading_label.setText(
                    f"已送出取消，仍在安全收尾；已等待 {elapsed} 秒。\n"
                    f"最後回報階段：{phase}。\n"
                    "背景讀取結束前不套用部分結果，也不啟動第二次讀取。"
                )
            else:
                loading_label.setText(
                    f"正在核驗原保存來源，已等待 {elapsed} 秒。\n"
                    f"目前階段：{phase}。\n"
                    "目前尚未完成；大型來源庫核驗可能耗時。完成後才顯示可下鑽的原名單。"
                )
        timer.timeout.connect(show_waiting)
        def cancel_loading() -> None:
            if widget._closing or getattr(self, "_shutdown_close_requested", False):
                return
            worker = getattr(self, "_personal_h20_cohort_worker", None)
            if worker is None:
                return
            self._personal_h20_cohort_generation += 1
            self._personal_h20_cancel_requested = True
            if worker.isRunning():
                worker.cancel(wait=False)
            cancel_read.setEnabled(False)
            refresh.setEnabled(False)
            widget.setEnabled(False)
            show_waiting()
        cancel_read.clicked.connect(cancel_loading)
        self._personal_h20_cohort_generation = 0
        self._personal_h20_cancel_requested = False
        self._personal_h20_cohort_reference = None
        self._personal_h20_cohort_view = None
        self._personal_h20_origin_view = None
        self._personal_h20_research_origin = None
        refresh.clicked.connect(lambda: self._refresh_personal_h20_cohort())
        widget.researchRequested.connect(self._request_personal_h20_research)
        widget.bookmarkRequested.connect(self._save_personal_h20_research)
        tabs = recommendation.result_source_tabs
        tabs.addTab(panel, "個人模型選股研究（H20毛報酬）")
        auto_read_requested = False

        def read_first_visit(_index: int) -> None:
            nonlocal auto_read_requested
            if tabs.currentWidget() is not panel:
                return
            if not auto_read_requested:
                auto_read_requested = True
                self._refresh_personal_h20_cohort()
            elif getattr(self, "_personal_h20_cohort_worker", None) is not None:
                self._ensure_personal_h20_loading_visible()

        tabs.currentChanged.connect(read_first_visit)

    def _save_personal_h20_research(self, selection: object) -> None:
        """先背景重驗原版本，再以不可取消的短 COW 寫入保存收藏。"""
        from app_module.recommendation.personal_h20_product_evidence import PersonalH20ProductReference
        from app_module.recommendation.personal_h20_research_bookmark import PersonalH20ResearchBookmark
        from app_module.recommendation.personal_h20_research_cohort import PersonalH20ResearchSelection
        from app_module.daily_market_research_bookmark import DailyMarketResearchBookmarkMutationResult
        from scripts.scheduled.personal_h20_bookmark_prepare import prepare_personal_h20_research_bookmark
        from ui_qt.workers.task_worker import TaskWorker

        widget = getattr(self, "personal_h20_research_widget", None)
        reference = getattr(self, "_personal_h20_cohort_reference", None)
        previous = getattr(self, "_personal_h20_bookmark_worker", None)
        if (widget is None or widget._closing or getattr(self, "_shutdown_close_requested", False)
                or not widget.isEnabled() or not isinstance(selection, PersonalH20ResearchSelection)
                or not widget._accepted(selection) or not isinstance(reference, PersonalH20ProductReference)
                or (previous is not None and previous.isRunning())):
            return
        market_root, config_path = self._personal_h20_configuration()
        sqlite_read_root = self._personal_h20_sqlite_read_root()
        service = self.watchlist_service
        if not callable(getattr(service, "add_research_bookmark", None)):
            widget.bookmark_status_label.setText("個人觀察清單來源不可用；未保存收藏。")
            return
        widget.set_bookmark_busy(True)
        widget.bookmark_status_label.setText("正在重新核驗原保存版本；尚未寫入收藏。")

        def current() -> bool:
            item = widget.table.currentItem()
            try:
                configured = self._personal_h20_configuration() == (market_root, config_path)
            except (OSError, TypeError, ValueError):
                configured = False
            return (not widget._closing and not getattr(self, "_shutdown_close_requested", False)
                and configured
                and self._personal_h20_sqlite_read_root() == sqlite_read_root
                and getattr(self, "_personal_h20_cohort_reference", None) == reference
                and item is not None and item.data(Qt.ItemDataRole.UserRole) == selection
                and bool(widget.table.selectedItems()) and widget._accepted(selection))

        def cleanup(worker: Any) -> None:
            if getattr(self, "_personal_h20_bookmark_worker", None) is worker:
                self._personal_h20_bookmark_worker = None
                if not widget._closing:
                    widget.set_bookmark_busy(False)

        def prepared(value: object) -> None:
            if not current():
                if not widget._closing and not getattr(self, "_shutdown_close_requested", False):
                    widget.bookmark_status_label.setText("選取或來源已變動；未寫入收藏，請重新選取。")
                return
            if not isinstance(value, PersonalH20ResearchBookmark) or value.selected_row != selection:
                widget.bookmark_status_label.setText("收藏準備結果無法核驗；未寫入。")
                return
            widget.bookmark_status_label.setText("原版本已核驗，正在保存收藏；寫入送出後會安全完成。")
            mutation = TaskWorker(service.add_research_bookmark, value)
            self._personal_h20_bookmark_worker = mutation

            def saved(result: object) -> None:
                if widget._closing or getattr(self, "_shutdown_close_requested", False):
                    return
                if (not isinstance(result, DailyMarketResearchBookmarkMutationResult)
                        or result.bookmark_id != value.bookmark_id):
                    widget.bookmark_status_label.setText("保存結果無法核驗；請重新整理觀察清單確認。")
                    return
                widget.bookmark_status_label.setText(
                    f"{value.stock_code}：{result.message}。"
                )
                if result.status in {"added", "already_present"}:
                    refresh = getattr(getattr(self, "watchlist_view", None), "_load_watchlist", None)
                    if callable(refresh):
                        refresh()

            mutation.finished.connect(saved)
            mutation.error.connect(lambda message: widget.bookmark_status_label.setText(
                "保存失敗：" + str(message)[:300]) if not widget._closing
                and not getattr(self, "_shutdown_close_requested", False) else None)
            mutation.native_thread_finished.connect(lambda: cleanup(mutation))
            mutation.native_thread_finished.connect(mutation.deleteLater)
            mutation.start()

        worker = TaskWorker(prepare_personal_h20_research_bookmark, config_path,
            market_root=market_root, expected_reference=reference, selection=selection,
            sort_descending=widget.sort_combo.currentIndex() == 0,
            scroll_position=widget.table.verticalScrollBar().value(),
            sqlite_read_root=sqlite_read_root, require_sqlite_copy=True,
            progress_callback=lambda message: worker.progress.emit(message, 0))
        self._personal_h20_bookmark_worker = worker
        worker.progress.connect(lambda message, _percent: widget.bookmark_status_label.setText(
            "正在核驗收藏來源：" + message) if current() else None)
        worker.finished.connect(prepared)
        worker.error.connect(lambda message: widget.bookmark_status_label.setText(
            "未保存收藏：" + str(message)[:300]) if not widget._closing
            and not getattr(self, "_shutdown_close_requested", False) else None)
        worker.native_thread_finished.connect(lambda: cleanup(worker))
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _request_personal_h20_research(self, selection: object) -> None:
        from app_module.recommendation.personal_h20_research_cohort import PersonalH20ResearchSelection
        widget = getattr(self, "personal_h20_research_widget", None)
        if (isinstance(selection, PersonalH20ResearchSelection) and widget is not None
                and widget.isEnabled() and widget.restore_selection(selection)):
            cohort = widget._cohort
            reference = getattr(self, "_personal_h20_cohort_reference", None)
            if (cohort is None or reference is None
                    or getattr(self, "_shutdown_close_requested", False)):
                return
            row = next((item for item in cohort.rows if item.symbol == selection.symbol), None)
            if row is None or row.status != "available":
                return
            # 同次完整核驗的 view 可供下鑽；reference 仍由背景 worker 重核。
            context = ResearchStockContextDTO(stock_code=row.symbol, decision_date=row.decision_date,
                data_date=row.source_date or "", result_id="", identity_status="personal_research_only",
                source_snapshot_id=cohort.cycle_id, source_snapshot_hash=cohort.manifest_sha256,
                profile_id=cohort.candidate_id, source_id=row.prediction_id,
                source_version=cohort.contract_hash, source_kind="personal_h20_saved_cohort",
                source_label="已保存個人 H20 毛報酬模型研究；效果未成熟",
                source_workspace="recommendation")
            self._personal_h20_research_origin = (context, selection, reference)
            self._personal_h20_origin_view = getattr(self, "_personal_h20_cohort_view", None)
            self._open_stock_research_context(context)

    def _refresh_personal_h20_cohort(self, selection: object = None, *, open_research: bool = False) -> None:
        from app_module.recommendation.personal_h20_research_cohort import (
            PersonalH20ResearchCohort, PersonalH20ResearchSelection,
        )
        from app_module.recommendation.personal_h20_verified_cohort_view import (
            PersonalH20VerifiedCohortView, assert_personal_h20_verified_cohort_view,
        )
        from scripts.scheduled.personal_h20_daily_hook import read_personal_h20_verified_cohort_view
        from ui_qt.workers.task_worker import TaskWorker

        widget = getattr(self, "personal_h20_research_widget", None)
        if widget is None or widget._closing or getattr(self, "_shutdown_close_requested", False):
            return
        previous = getattr(self, "_personal_h20_cohort_worker", None)
        if previous is not None:
            # TaskWorker.finished/error 早於 native_thread_finished；保持單一讀取
            # 到原背景執行緒真正結束，避免重複切頁或連點另開來源副本。
            reveal_status = getattr(self, "_ensure_personal_h20_loading_visible", None)
            if callable(reveal_status):
                reveal_status()
            return
        widget.clear_error_summary_text()
        loading_label = getattr(self, "_personal_h20_loading_label", None)
        if loading_label is not None:
            loading_label.show()
        self._personal_h20_cohort_generation += 1
        generation = self._personal_h20_cohort_generation
        product_generation = getattr(self, "_personal_h20_generation", 0)
        research_origin = getattr(self, "_personal_h20_research_origin", None)
        report_view = getattr(getattr(self, "stock_research_workspace", None), "report_view", None)
        research_context = getattr(report_view, "context", None)
        expected_reference = None
        if selection is not None:
            origin = getattr(self, "_personal_h20_research_origin", None)
            if (isinstance(origin, tuple) and len(origin) == 3 and origin[1] == selection):
                expected_reference = origin[2]
            else:
                expected_reference = getattr(self, "_personal_h20_cohort_reference", None)
        market_root, config_path = self._personal_h20_configuration()
        sqlite_read_root = self._personal_h20_sqlite_read_root()
        if sqlite_read_root is None:
            widget.setEnabled(True)
            refresh_button = getattr(self, "_personal_h20_refresh_button", None)
            if refresh_button is not None:
                refresh_button.setEnabled(True)
            loading_timer = getattr(self, "_personal_h20_loading_timer", None)
            if loading_timer is not None:
                loading_timer.stop()
                self._personal_h20_cancel_read_button.setEnabled(False)
                self._personal_h20_loading_label.setText("尚未設定安全副本目錄；本次讀取未開始。")
                self._personal_h20_loading_label.hide()
            widget.summary_label.setText("尚未設定 H20 安全副本目錄；未開始讀取原來源。")
            return
        widget.setEnabled(False)
        loading_label = getattr(self, "_personal_h20_loading_label", None)
        if loading_label is not None:
            loading_label.show()
        self._personal_h20_cancel_requested = False
        refresh_button = getattr(self, "_personal_h20_refresh_button", None)
        if refresh_button is not None:
            refresh_button.setEnabled(False)
        self._personal_h20_read_started_at = time.monotonic()
        self._personal_h20_read_phase = "準備原保存名單"
        loading_timer = getattr(self, "_personal_h20_loading_timer", None)
        if loading_timer is not None:
            self._personal_h20_loading_label.setText("正在核驗原保存來源，已等待 0 秒；尚未完成。")
            self._personal_h20_cancel_read_button.setEnabled(True)
            self._personal_h20_cancel_read_button.show()
            loading_timer.start()
            reveal_status = getattr(self, "_ensure_personal_h20_loading_visible", None)
            if callable(reveal_status):
                reveal_status()
        if selection is None:
            widget.summary_label.setText("正在完整核驗保存名單；完成前保留上次核驗結果，暫時不可下鑽。")
        else:
            widget.summary_label.setText("正在核對所選保存名單版本；完成前保留原清單與選取…")
        worker = TaskWorker(
            read_personal_h20_verified_cohort_view, config_path, market_root=market_root,
            sqlite_read_root=sqlite_read_root,
            progress_callback=lambda message: worker.progress.emit(message, 0),
        )
        self._personal_h20_cohort_worker = worker
        outcome_delivered = False
        def current() -> bool:
            return (generation == self._personal_h20_cohort_generation and not widget._closing
                and not getattr(self, "_shutdown_close_requested", False)
                and self._personal_h20_configuration() == (market_root, config_path)
                and self._personal_h20_sqlite_read_root() == sqlite_read_root
                and getattr(self, "_personal_h20_cohort_worker", None) is worker
                and (not open_research or (
                    getattr(self, "_personal_h20_generation", 0) == product_generation
                    and getattr(self, "_personal_h20_research_origin", None) == research_origin
                    and getattr(report_view, "context", None) == research_context
                )))
        def progress(message: str, _percentage: int) -> None:
            if current():
                self._personal_h20_read_phase = message
                if loading_timer is not None:
                    loading_timer.timeout.emit()
        worker.progress.connect(progress)
        def notify_recheck_failure(reason: str) -> None:
            if not open_research or research_context is None or not current():
                return
            from app_module.recommendation.personal_h20_product_evidence import PersonalH20ProductEvidence
            workspace = self.stock_research_workspace
            evidence = PersonalH20ProductEvidence(
                stock_code=str(getattr(research_context, "stock_code", "unknown")),
                status="unavailable", reason=reason,
            )
            self._personal_h20_saved_context = research_context
            self._personal_h20_saved_reference = expected_reference
            self._personal_h20_saved_evidence = evidence
            workspace.set_personal_h20_saved_evidence(evidence, context=research_context)
            workspace.set_personal_h20_saved_busy(False)
        def apply(result: object) -> None:
            nonlocal outcome_delivered
            if not current():
                return
            outcome_delivered = True
            if loading_timer is not None:
                loading_timer.stop()
                self._personal_h20_cancel_read_button.setEnabled(False)
                self._personal_h20_loading_label.setText("來源讀取已返回，正在核對名單與選取身份。")
            if type(result) is not PersonalH20VerifiedCohortView:
                widget.setEnabled(True)
                widget.summary_label.setText("保存名單回傳格式無法核驗；原清單與選取已保留。")
                notify_recheck_failure("saved_h20_full_recheck_invalid_view")
                self.statusBar().showMessage("保存模型名單回傳格式無法核驗；未替換目前名單。")
                return
            try:
                assert_personal_h20_verified_cohort_view(result)
            except (TypeError, ValueError):
                widget.setEnabled(True)
                widget.summary_label.setText("保存名單完整核驗身份無效；未替換上次結果。")
                notify_recheck_failure("saved_h20_full_recheck_invalid_identity")
                return
            reference, cohort = result.reference, result.cohort
            if not isinstance(cohort, PersonalH20ResearchCohort):
                widget.setEnabled(True)
                widget.summary_label.setText("保存名單內容無法核驗；原清單與選取已保留。")
                notify_recheck_failure("saved_h20_full_recheck_invalid_cohort")
                self.statusBar().showMessage("保存模型名單內容無法核驗；未替換目前名單。")
                return
            if selection is not None and (
                expected_reference is None or reference != expected_reference
            ):
                widget.setEnabled(True)
                widget.summary_label.setText("原保存名單版本已變動；已保留原清單與選取，未開啟新版本。")
                notify_recheck_failure("saved_h20_full_recheck_reference_changed")
                self.statusBar().showMessage("原保存模型名單版本已變動；保留原清單與選取，未以新版本替代。")
                return
            self._personal_h20_cohort_reference = reference
            self._personal_h20_cohort_view = result
            widget.set_cohort(cohort)
            total_count = len(cohort.rows)
            available_count = sum(row.status == "available" for row in cohort.rows)
            unknown_count = sum(row.status == "unknown" for row in cohort.rows)
            widget.setEnabled(True)
            if loading_timer is not None:
                elapsed = int(time.monotonic() - self._personal_h20_read_started_at)
                verification = (
                    f"原保存名單已核驗：{total_count} 列；可研究 {available_count} 列、"
                    f"未知 {unknown_count} 列，耗時 {elapsed} 秒。\n"
                    f"核驗完成時間（UTC）：{result.completed_at_utc.isoformat()}；下鑽沿用此次核驗，來源未持續監測。"
                )
                self._personal_h20_loading_label.setText(verification)
                self._personal_h20_loading_label.hide()
                widget.scope_verification.setText(verification)
                widget.scope_verification.show()
                widget.summary_label.setToolTip(f"{widget.summary_label.toolTip()}\n{verification}")
            if selection is None:
                return
            if not isinstance(selection, PersonalH20ResearchSelection) or not widget.restore_selection(selection):
                notify_recheck_failure("saved_h20_full_recheck_selection_restore_failed")
                self.statusBar().showMessage("原模型／母體／日期／預測 pins 已變動或缺件；無法精確返回或下鑽。")
                return
            if not open_research:
                return
            row = next(row for row in cohort.rows if row.symbol == selection.symbol)
            context = ResearchStockContextDTO(stock_code=row.symbol, decision_date=row.decision_date,
                data_date=row.source_date or "", result_id="", identity_status="personal_research_only",
                source_snapshot_id=cohort.cycle_id, source_snapshot_hash=cohort.manifest_sha256,
                profile_id=cohort.candidate_id, source_id=row.prediction_id,
                source_version=cohort.contract_hash, source_kind="personal_h20_saved_cohort",
                source_label="已保存個人 H20 毛報酬模型研究；效果未成熟",
                source_workspace="recommendation")
            self._personal_h20_research_origin = (context, selection, reference)
            self._personal_h20_origin_view = result
            self._open_stock_research_context(context)
        def failed(message: str) -> None:
            nonlocal outcome_delivered
            if current():
                outcome_delivered = True
                if loading_timer is not None:
                    loading_timer.stop()
                    self._personal_h20_cancel_read_button.setEnabled(False)
                    self._personal_h20_loading_label.setText(
                        "原保存名單核驗失敗，背景工作正在安全收尾；完整原因見下方提示。"
                    )
                widget.setEnabled(True)
                detail = str(message)
                notify_recheck_failure(detail[:300])
                if selection is None:
                    summary_prefix = "本次完整核驗失敗；上次名單若存在只代表上次完成時的結果："
                    widget.set_error_summary_text(summary_prefix + detail, summary_prefix)
                    self.statusBar().showMessage("原保存模型名單無法核驗；不以其他日期或QA樣本代替。")
                else:
                    summary_prefix = "原保存名單重新核驗失敗；已保留原清單與選取："
                    widget.set_error_summary_text(summary_prefix + detail, summary_prefix)
                    self.statusBar().showMessage("原保存模型名單重新核驗失敗；保留原清單與選取。")
        worker.finished.connect(apply)
        worker.error.connect(failed)
        def cleanup() -> None:
            if getattr(self, "_personal_h20_cohort_worker", None) is worker:
                if not outcome_delivered and not widget._closing:
                    widget.setEnabled(True)
                    if loading_timer is not None:
                        loading_timer.stop()
                        self._personal_h20_cancel_read_button.setEnabled(False)
                        if getattr(self, "_personal_h20_cancel_requested", False):
                            self._personal_h20_loading_label.setText(
                                "名單讀取已取消；未套用本次未完成結果。"
                            )
                        else:
                            self._personal_h20_loading_label.setText(
                                "本次讀取已過期；未套用未完成結果。"
                            )
                refresh_button = getattr(self, "_personal_h20_refresh_button", None)
                if refresh_button is not None and not widget._closing:
                    refresh_button.setEnabled(True)
                cancel_button = getattr(self, "_personal_h20_cancel_read_button", None)
                if cancel_button is not None and not widget._closing:
                    cancel_button.hide()
                self._personal_h20_cancel_requested = False
                self._personal_h20_cohort_worker = None
        worker.native_thread_finished.connect(cleanup)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _configure_personal_portfolio_services(self) -> None:
        """Bind existing account contracts once; no ledger creation or identity guesses."""
        from app_module.portfolio_service import PortfolioService
        from app_module.personal_store_selection import resolve_personal_store_selection
        from app_module.personal_store_routes import PersonalStoreDomain, PersonalStoreMode, StoreIdentity
        from app_module.user_declared_holding_research import UserDeclaredHoldingResearchStore
        from app_module.paper_portfolio_readiness_service import (
            PaperPortfolioReadinessService, DEFAULT_PORTFOLIO_ID, DEFAULT_BENCHMARK_ID,
        )
        from app_module.paper_portfolio_weekly_evidence_service import PaperPortfolioWeeklyEvidenceService
        from app_module.personal_paper_store_paths import PersonalPaperStorePaths
        from app_module.position_health_exact_paper_scope import PositionHealthExactPaperScopeFactory
        from app_module.position_health_saved_selection import SavedHealthSelectionStore
        from app_module.position_health_transition_read_service import PositionHealthTransitionReadService

        selection = resolve_personal_store_selection(self.config)
        self.personal_store_selection = selection
        from app_module.strategy_version_service import StrategyVersionService
        from app_module.paper_checkpoint_ui_composition import PaperCheckpointAccountInputs

        settings_paper_error = getattr(
            self.application_settings, "paper_contract_artifacts_root_error", None
        )
        config_paper_error = getattr(
            self.config, "paper_contract_artifacts_root_error", None
        )
        if (
            settings_paper_error
            and settings_paper_error.startswith("未提供 PAPER_CONTRACT_ARTIFACTS_ROOT")
        ):
            settings_paper_error = config_paper_error or settings_paper_error

        # Main、回測版本服務與 Paper exact reader 共用同一個版本根。
        self.strategy_version_service = StrategyVersionService(self.config)
        (
            self.paper_checkpoint_account_inputs,
            self.paper_checkpoint_disabled_reason,
        ) = PaperCheckpointAccountInputs.from_selection(
            selection,
            contract_artifacts_root=getattr(
                self.config, "paper_contract_artifacts_root", None
            ),
            disabled_reason=settings_paper_error or config_paper_error,
        )
        self.paper_checkpoint_account_service = (
            self.paper_checkpoint_account_inputs.build_account_service(
                self.strategy_version_service
            )
            if self.paper_checkpoint_account_inputs is not None
            else None
        )
        self._personal_portfolio_view_kwargs: dict[str, Any] = {}
        paper = selection.route(PersonalStoreDomain.PAPER, StoreIdentity(DEFAULT_PORTFOLIO_ID))
        paper_paths = PersonalPaperStorePaths.from_route(
            paper, portfolio_id=DEFAULT_PORTFOLIO_ID
        )
        output_root = Path(self.config.output_root).expanduser().absolute()
        health_reader = PositionHealthTransitionReadService(
            output_root / "position_health_transition"
        )
        exact_scope_factory = PositionHealthExactPaperScopeFactory(
            reader=health_reader,
            route=paper,
            personal_paths=selection.paths,
            state_db_path=paper_paths.state_db,
            status_path=paper_paths.status,
            ledger_db_path=paper_paths.cost_ledger_db,
            coverage_status_path=paper_paths.status,
        )
        selection_store = SavedHealthSelectionStore(
            output_root / "portfolio" / "saved_position_health_selection.json",
            allowed_root=output_root,
        )
        self._personal_portfolio_view_kwargs = {
            "position_health_read_service": health_reader,
            "position_health_exact_scope_factory": exact_scope_factory,
            "saved_health_selection_store": selection_store,
        }
        # 情境封存沿既有中央私人路由；建構 reader 不建立資料庫或回退別帳。
        from app_module.portfolio_research_scenario_repository import PortfolioResearchScenarioRepository
        from app_module.portfolio_research_scenario_workspace import PortfolioResearchScenarioWorkspace
        from app_module.portfolio_research_initial_source import PortfolioResearchInitialSourceProvider

        scenario_workspace = None
        scenario_disabled = "配置研究需明示 PERSONAL 或 LEGACY_READ_ONLY 私人 store；未自動建立或搬移來源。"
        if selection.mode in (PersonalStoreMode.PERSONAL, PersonalStoreMode.LEGACY_READ_ONLY):
            scenario_workspace = PortfolioResearchScenarioWorkspace(
                PortfolioResearchScenarioRepository(
                    route=selection.route(PersonalStoreDomain.PORTFOLIO_RESEARCH, StoreIdentity("portfolio-research")),
                    personal_paths=selection.paths,
                ),
                initial_source_provider=(PortfolioResearchInitialSourceProvider(
                    self.paper_checkpoint_account_service, health_reader,
                ) if self.paper_checkpoint_account_service is not None else None),
            )
            scenario_disabled = ""
        self._personal_portfolio_view_kwargs.update(
            portfolio_research_workspace=scenario_workspace,
            portfolio_research_disabled_reason=scenario_disabled,
        )
        if selection.mode is PersonalStoreMode.LEGACY_COMPAT:
            self.portfolio_service = PortfolioService(self.config)
            return
        # These are the existing single-account UI and Paper service contracts.
        actual = selection.route(PersonalStoreDomain.TRADES, StoreIdentity("default"))
        declared = selection.route(PersonalStoreDomain.DECLARED_HOLDINGS, StoreIdentity("default"))
        self.portfolio_service = PortfolioService(self.config, route=actual, personal_paths=selection.paths)
        shared = dict(output_root=self.config.output_root, route=paper, personal_paths=selection.paths,
                      config=self.config, portfolio_id=paper.identity.key, benchmark_id=DEFAULT_BENCHMARK_ID)
        self._personal_portfolio_view_kwargs.update(
            {
                "user_declared_store": UserDeclaredHoldingResearchStore.from_route(
                    declared, personal_paths=selection.paths
                ),
                "user_declared_portfolio_id": declared.identity.key,
                "paper_readiness_service": PaperPortfolioReadinessService(**shared),
                "paper_weekly_evidence_service": PaperPortfolioWeeklyEvidenceService(**shared),
            }
        )

    def _configure_portfolio_scenario_registry(self, backtest) -> None:
        """沿回測頁既有 Registry 與私人情境原件接線；建構不建表。"""
        from app_module.portfolio_research_registry import PortfolioScenarioRegistryService
        workspace = self._personal_portfolio_view_kwargs.get("portfolio_research_workspace")
        run_service = getattr(backtest, "research_run_service", None)
        registry_widget = getattr(backtest, "run_registry_compare_widget", None)
        if workspace is None or run_service is None or registry_widget is None:
            return
        workspace.registry = PortfolioScenarioRegistryService(run_service.repository, workspace.repository)
        registry_widget.configure_scenario_registry(workspace, self._open_registered_portfolio_scenario)

    def _open_registered_portfolio_scenario(self, value: object) -> None:
        from app_module.portfolio_research_registry import ScenarioRegistrySelection
        if not isinstance(value, ScenarioRegistrySelection):
            self.statusBar().showMessage("配置研究 Registry 選取型別不符；未開啟。")
            return
        panel = getattr(getattr(self, "portfolio_view", None), "portfolio_research_scenario_widget", None)
        if panel is None:
            self.statusBar().showMessage("配置研究頁尚未就緒；原登錄與情境仍保留。")
            return
        self._select_main_workspace("portfolio")
        self.portfolio_view._toggle_advanced_portfolio(True)
        tabs = getattr(self.portfolio_view, "portfolio_detail_tabs", None)
        if tabs is not None:
            tabs.setCurrentWidget(panel)
        panel.open_registered(value)

    def __init__(
        self,
        *,
        policy_config_path: str | Path | None = None,
        daily_market_snapshot_root: str | Path | None = None,
        daily_market_snapshot_cohort_id: str | None = None,
        original_stock_ranking_root: str | Path | None = None,
        application_settings: ApplicationSettings | None = None,
        build_identity: BuildIdentity | None = None,
    ):
        if (daily_market_snapshot_root is None) != (
            daily_market_snapshot_cohort_id is None
        ):
            raise ValueError(
                "daily_market_snapshot_root 與 daily_market_snapshot_cohort_id 必須一起明示"
            )
        for name, value in (
            ("daily_market_snapshot_root", daily_market_snapshot_root),
            ("daily_market_snapshot_cohort_id", daily_market_snapshot_cohort_id),
            ("original_stock_ranking_root", original_stock_ranking_root),
        ):
            if value is not None and not str(value).strip():
                raise ValueError(f"{name} 不可為空")
        if original_stock_ranking_root is not None and daily_market_snapshot_root is None:
            raise ValueError(
                "original_stock_ranking_root 必須搭配明示每日研究快照 root／cohort"
            )
        super().__init__()
        # Main持有自己的設定副本，呼叫端之後改原dict不會替換已選來源錨點。
        self.application_settings = dataclass_replace(application_settings or resolve_application_settings())
        explicit_build_identity = build_identity is not None
        self.build_identity = build_identity or detect_build_identity(repository_root=project_root)
        identity_display_text = self.build_identity.display_text
        if (
            self.build_identity.channel in {"development", "release"}
            and self.build_identity.source_commit != "unknown"
        ):
            if explicit_build_identity:
                readable_version = self.build_identity.version.partition("+")[0]
            else:
                from ui_qt.utils.date_format import taipei_today_str
                readable_version = taipei_today_str()
            channel_label = (
                "開發版"
                if self.build_identity.channel == "development"
                else "發布版"
            )
            identity_display_text = f"{readable_version}｜{channel_label}"
        elif (
            self.build_identity.channel == "unverified"
            or self.build_identity.source_commit == "unknown"
        ):
            identity_display_text = "未核實版本｜請檢查程式來源"
        self.setWindowTitle(f"baldr · {identity_display_text}")
        self.build_identity_label = QLabel(identity_display_text)
        self.build_identity_label.setObjectName("baldrBuildIdentity")
        self.build_identity_label.setToolTip(
            f"版本：{self.build_identity.version}\n"
            f"通道：{self.build_identity.channel}\n"
            f"來源 commit：{self.build_identity.source_commit}\n"
            f"含未提交變更：{'是' if self.build_identity.dirty else '否'}\n"
            f"依賴鎖 SHA-256：{self.build_identity.dependency_lock_sha256 or '未知'}\n"
            f"設定：{self.application_settings.config_path}\n"
            f"行情：{self.application_settings.environment['DATA_ROOT']}\n"
            f"輸出：{self.application_settings.environment['OUTPUT_ROOT']}\n"
            f"執行狀態：{self.application_settings.runtime_state_root}\n"
            f"研究紀錄：{self.application_settings.ml_registry_repository_root}\n"
            f"程式資源：{self.application_settings.resource_root}"
        )
        self.statusBar().addPermanentWidget(self.build_identity_label)
        primary_screen = QApplication.primaryScreen()
        available_geometry = (
            primary_screen.availableGeometry() if primary_screen is not None else None
        )
        self._initial_window_geometry = bounded_initial_window_geometry(
            available_geometry
        )
        self.setGeometry(self._initial_window_geometry)
        self._navigation_collapsed_by_window = False
        self._shutdown_close_requested = False
        self._shutdown_close_finalizing = False
        self._shutdown_close_started_monotonic: float | None = None
        self._shutdown_close_last_blockers: tuple[str, ...] = ()
        self._shutdown_close_last_diagnostic_monotonic: float | None = None
        self._personal_h20_current_research_dialogs: dict[tuple[str, ...], StockResearchReportDialog] = {}
        self._shutdown_close_timer = QTimer(self)
        self._shutdown_close_timer.setInterval(100)
        self._shutdown_close_timer.timeout.connect(self._poll_shutdown_close)
        self.personal_policy_config_path = _resolve_personal_policy_config_path(
            policy_config_path
        )

        # 設置窗口 icon
        icon_path = Path(__file__).parent / "app_icon.png"
        if icon_path.exists():
            icon_path_abs = icon_path.resolve()  # 使用絕對路徑
            self.setWindowIcon(QIcon(str(icon_path_abs)))

        import logging

        logger = logging.getLogger(__name__)

        try:
            # 初始化配置和服務
            if _startup_controller is not None:
                _startup_controller.window = self
                self.setEnabled(False)
            _startup_step("正在讀取資料設定")
            self.config = TWStockConfig()
            self.personal_policy_config_path = _resolve_personal_policy_config_path(
                policy_config_path,
                configured_path=getattr(self.config, "personal_model_policy_path", None),
            )
            self.calendar_daily_acceptances = None
            self.calendar_daily_acceptance_error = ""
            try:
                calendar_roots = tuple(
                    Path(value) for name in (
                        "data_root", "output_root", "personal_data_root", "personal_store_root", "personal_journal_root",
                    ) if (value := getattr(self.config, name, None)) is not None
                )
                calendar_binding = configured_portfolio_calendar_acceptance_binding(
                    self.application_settings, protected_roots=calendar_roots,
                )
                if calendar_binding is not None:
                    self.calendar_daily_acceptances = calendar_binding.trusted_acceptances
            except (OSError, TypeError, ValueError) as exc:
                self.calendar_daily_acceptance_error = str(exc).splitlines()[0][:512] or type(exc).__name__
                logger.warning("日曆用途接受設定未載入：%s", self.calendar_daily_acceptance_error)

            _startup_step("正在建立分析服務")
            monthly_cohort_reader = configured_daily_monthly_revenue_cohort_reader(
                self.application_settings
            )
            monthly_series_factory = configured_daily_monthly_revenue_series_reader_factory(
                self.application_settings
            )
            self.daily_monthly_revenue_research_reader = monthly_cohort_reader if monthly_series_factory is None else None
            self.daily_monthly_revenue_research_reader_factory = monthly_series_factory
            self.daily_monthly_revenue_research_exact_reader_factory = configured_daily_monthly_revenue_exact_pin_reader_factory(self.application_settings)
            if monthly_series_factory is not None:
                decision_services = build_decision_service_composition(
                    config=self.config, daily_monthly_cohort_reader_factory=monthly_series_factory,
                )
            elif monthly_cohort_reader is None:
                decision_services = build_decision_service_composition(config=self.config)
            else:
                decision_services = build_decision_service_composition(
                    config=self.config, daily_monthly_cohort_reader=monthly_cohort_reader,
                )
            self.screening_service = decision_services.screening_service
            self.industry_strength_service = decision_services.industry_strength_service
            self.regime_service = decision_services.regime_service
            self.recommendation_service = decision_services.recommendation_service
            self.update_service = UpdateService(
                self.config,
                monthly_revenue_availability_candidate_path=(
                    self._monthly_revenue_availability_candidate_path()
                ),
            )
            self.backtest_service = BacktestService(self.config)
            self.broker_flow_service = BrokerFlowService(self.config)
            self.research_session_store = ResearchSessionStore()

            # 初始化持倉與日記服務
            from app_module.portfolio_service import PortfolioService
            from app_module.journal_service import JournalService
            from app_module.personal_journal_paths import resolve_journal_storage_selection

            self._configure_personal_portfolio_services()
            self.journal_storage_selection = resolve_journal_storage_selection(self.config)
            self.journal_service = JournalService(
                self.config, journal_paths=self.journal_storage_selection.paths,
                legacy_read_only=self.journal_storage_selection.legacy_read_only,
            )
            self.decision_continuity_controller = DecisionContinuityController(
                self.journal_service
            )

            # 觀察清單服務初始化（可能失敗，需要特別處理）
            try:
                from app_module.personal_watchlist_service import build_watchlist_service
                self.watchlist_service = build_watchlist_service(self.config)
                self.watchlist_storage_status = self.watchlist_service.get_storage_status()
            except Exception as e:
                logger.error(f"初始化觀察清單服務失敗: {e}")
                # 創建一個空的服務實例，避免後續錯誤
                self.watchlist_service = None
                print(f"警告：觀察清單服務初始化失敗，將使用空服務: {e}")

            # 選股清單服務初始化（用於推薦結果自動創建選股清單）
            try:
                self.universe_service = UniverseService(self.config)
            except Exception as e:
                logger.error(f"初始化選股清單服務失敗: {e}")
                self.universe_service = None
                print(f"警告：選股清單服務初始化失敗: {e}")

            # 個股研究報告只組合既有 read contract；MainWindow 注入已驗證的
            # current-restated ML registry，不重算推薦，也不把 owner 邏輯搬入 UI。
            _startup_step("正在連接研究資料")
            self.stock_research_ml_registry = None
            self._stock_research_ml_registry_warning: str | None = None
            try:
                self.stock_research_ml_registry = CurrentRestatedMLRunRegistry(
                    repository_root=self.application_settings.ml_registry_repository_root,
                )
            except (CurrentRestatedMLRegistryError, MLResearchOutputBoundaryError) as exc:
                # ML 是個股規則研究的可選唯讀來源；已知登錄／路徑邊界錯誤
                # 應明示 ML 暫不可用，但不阻止其他研究頁啟動。
                self._stock_research_ml_registry_warning = (
                    "ML 模型登錄暫不可讀；個股規則研究仍可使用，ML 預測暫停。"
                )
                logger.warning(
                    "ML 研究登錄不可讀，將以規則研究模式啟動（%s）",
                    type(exc).__name__,
                )
            self.daily_market_snapshot_root = (
                Path(daily_market_snapshot_root).expanduser().resolve()
                if daily_market_snapshot_root is not None
                else None
            )
            self.daily_market_snapshot_cohort_id = (
                str(daily_market_snapshot_cohort_id).strip()
                if daily_market_snapshot_cohort_id is not None
                else None
            )
            self.original_stock_ranking_root = (
                Path(original_stock_ranking_root).expanduser().resolve()
                if original_stock_ranking_root is not None
                else None
            )
            self.daily_market_research_screener_service = DailyMarketResearchScreenerService(
                self.config,
                snapshot_root=self.daily_market_snapshot_root,
                original_ranking_root=self.original_stock_ranking_root,
            )
            self.stock_research_report_service = StockResearchReportReadService(
                self.config,
                portfolio_service=self.portfolio_service,
                portfolio_research_workspace=getattr(self, "_personal_portfolio_view_kwargs", {}).get("portfolio_research_workspace"),
                condition_monitor=PortfolioConditionMonitor(),
                ml_provider=self.stock_research_ml_registry,
                freshness_status_path=self._data_freshness_status_path(),
                candidate_db_file=configured_candidate_db_path() if self.config.profile != 'test' else None,
                daily_market_snapshot_root=self.daily_market_snapshot_root,
                daily_market_snapshot_cohort_id=self.daily_market_snapshot_cohort_id,
            )
            self.decision_outcome_journey_service = (
                DecisionOutcomeJourneyService.from_config(
                    self.config,
                    journal_path=(self.journal_service.store.journal_file
                                  if self.journal_storage_selection.paths is None else None),
                    journal_paths=self.journal_storage_selection.paths,
                    legacy_journal_read_only=self.journal_storage_selection.legacy_read_only,
                    portfolio_trades_path=self.portfolio_service.store.trades_file,
                )
            )
            self._bind_selected_journey_readers()
            self.stock_research_workspace: StockResearchWorkspace | None = None

            # 設置 UI
            self._setup_ui()
            self.company_mapping_warning_label = None
            mapper = getattr(self.recommendation_service, "industry_mapper", None)
            mapping_issue = getattr(mapper, "company_mapping_issue", "")
            if isinstance(mapping_issue, str) and mapping_issue:
                company_file = self.config.meta_data_dir / "companies.csv"
                reason = (
                    mapping_issue + "；產業篩選暫不可用。"
                    "請至「資料與更新」檢查公司名錄：" + str(company_file)
                )
                warning = QLabel("公司名錄缺件｜產業篩選不可用", self)
                warning.setObjectName("companyMappingWarning")
                warning.setAccessibleName(reason)
                warning.setToolTip(reason)
                self.statusBar().addPermanentWidget(warning)
                self.company_mapping_warning_label = warning
            if self._stock_research_ml_registry_warning is not None:
                self.statusBar().showMessage(self._stock_research_ml_registry_warning)
            if self.daily_market_snapshot_cohort_id is not None:
                # Keep the reader field aligned with the explicitly configured
                # source while leaving snapshot loading as a user action.
                self.recommendation_view.daily_market_research_view.cohort_id_input.setText(
                    self.daily_market_snapshot_cohort_id
                )
            self.setMinimumWidth(
                min(self.RESPONSIVE_MIN_WIDTH, self._initial_window_geometry.width())
            )
        except Exception as e:
            logger.error(f"初始化主窗口失敗: {e}")
            import traceback

            print(
                f"錯誤：初始化主窗口失敗\n{str(e)}\n\n詳細信息：\n{traceback.format_exc()}"
            )
            raise

    def _default_workbench_replay_summary_path(self) -> Path | None:
        output_root = getattr(self.config, "output_root", None)
        if output_root is None:
            return None
        candidate = (
            Path(output_root)
            / "evidence_pipeline"
            / "historical_replay_reference_fix_20260706"
            / "historical_replay_2026-01-06_2026-07-06_reference_fix.json"
        )
        return candidate if candidate.exists() else None

    def _research_console_projection_path(self) -> Path | None:
        """只接受顯式 sanitized projection；不掃描 development 或正式資料目錄。"""
        configured_path = os.environ.get("RESEARCH_CONSOLE_PROJECTION")
        return Path(configured_path).expanduser().resolve() if configured_path else None

    def _p0_source_audit_path(self) -> Path | None:
        """只接受顯式 P0 audit artifact；不掃描正式資料或 QA 目錄。"""
        configured_path = os.environ.get("P0_SOURCE_CONTROL_CENTER_AUDIT")
        return Path(configured_path).expanduser().resolve() if configured_path else None

    def _p0_source_decision_path(self) -> Path | None:
        """只接受顯式 P0 owner decision artifact；不掃描正式資料或 QA 目錄。"""
        configured_path = os.environ.get("P0_SOURCE_CONTROL_CENTER_DECISIONS")
        return Path(configured_path).expanduser().resolve() if configured_path else None

    def _p0_license_evidence_path(self) -> Path | None:
        """只接受顯式 P0 license candidate artifact；不掃描正式資料或 QA 目錄。"""
        configured_path = os.environ.get("P0_SOURCE_CONTROL_CENTER_LICENSE_EVIDENCE")
        return Path(configured_path).expanduser().resolve() if configured_path else None

    def _program_readiness_path(self) -> Path | None:
        """只接受顯式整體 readiness artifact；不掃描正式資料或暫存目錄。"""
        configured_path = os.environ.get("PROGRAM_READINESS_ARTIFACT")
        return Path(configured_path).expanduser().resolve() if configured_path else None

    def _monthly_revenue_availability_candidate_path(self) -> Path | None:
        """只接受顯式月營收 availability candidate；不掃描正式資料或暫存目錄。"""
        configured_path = os.environ.get("MONTHLY_REVENUE_AVAILABILITY_CANDIDATE")
        return Path(configured_path).expanduser().resolve() if configured_path else None

    def _data_update_status_path(self) -> Path | None:
        """資料更新時間軸只讀取明確 artifact；未設定時使用固定排程出口。"""
        configured_path = os.environ.get("DATA_UPDATE_STATUS_ARTIFACT")
        if configured_path:
            return Path(configured_path).expanduser().resolve()
        output_root = getattr(self.config, "output_root", None)
        if output_root is None:
            return None
        return (
            Path(output_root) / "scheduled" / "data_update_quick" / "latest_status.json"
        ).resolve()

    def _data_freshness_status_path(self) -> Path | None:
        """資料 freshness 時間軸出口；不搜尋其他 latest_status。"""
        configured_path = os.environ.get("DATA_FRESHNESS_STATUS_ARTIFACT")
        if configured_path:
            return Path(configured_path).expanduser().resolve()
        output_root = getattr(self.config, "output_root", None)
        if output_root is None:
            return None
        return (
            Path(output_root) / "scheduled" / "data_freshness" / "latest_status.json"
        ).resolve()

    def _data_update_history_path(self) -> Path | None:
        """資料更新 append-only history；只接受明確設定或固定排程出口。"""
        configured_path = os.environ.get("DATA_UPDATE_HISTORY_ARTIFACT")
        if configured_path:
            return Path(configured_path).expanduser().resolve()
        output_root = getattr(self.config, "output_root", None)
        if output_root is None:
            return None
        return (
            Path(output_root) / "scheduled" / "data_update_quick" / "history.jsonl"
        ).resolve()

    def _tpex_status_path(self) -> Path | None:
        """TPEX 背景流程狀態出口；只使用固定 meta_data 檔案。"""
        configured_path = os.environ.get("TPEX_REFRESH_STATUS_ARTIFACT")
        if configured_path:
            return Path(configured_path).expanduser().resolve()
        meta_data_dir = getattr(self.config, "meta_data_dir", None)
        if meta_data_dir is None:
            data_root = getattr(self.config, "data_root", None)
            if data_root is None:
                return None
            meta_data_dir = Path(data_root) / "meta_data"
        return (Path(meta_data_dir) / "tpex_full_refresh_status.json").resolve()

    def _controlled_rehearsal_dashboard(self) -> EvidenceRehearsalDashboard | None:
        """Read an explicitly configured controlled report without opening any database."""
        configured_path = os.environ.get("EVIDENCE_REHEARSAL_REPORT")
        if not configured_path:
            return None
        try:
            return EngineeringClosureDashboardService().load_rehearsal_report(
                Path(configured_path)
            )
        except ValueError as error:
            return EvidenceRehearsalDashboard(
                tier="engineering_fixture",
                status="blocked",
                coverage=(),
                blockers=(f"controlled_rehearsal_report_unavailable:{error}",),
            )

    def _prepare_shared_workspace_section(
        self,
        key: str,
        target_route_id: str | None,
        *,
        preserve_view_state: bool = False,
    ) -> tuple[bool, bool]:
        """在切換共用工作區前先對齊目標區段，避免舊區段誤觸發載入，同時保留 currentChanged 同步。

        Returns:
            (section_prepared, market_tab_already_dispatched)
        """
        if not target_route_id:
            return False, False
        if key == "backtest" and target_route_id in {"backtests", "performance"}:
            layout = getattr(self, "backtest_product_layout", None)
            if layout is not None and getattr(layout, "_installed", False):
                layout.set_workspace_section(target_route_id)
                return True, False
        if key == "market_explore" and target_route_id in {"market", "themes"}:
            market_tabs = getattr(self, "market_tabs", None)
            target = (
                getattr(self, "industry_theme_map_view", None)
                if target_route_id == "themes"
                else getattr(self, "decision_desk_view", None)
            )
            if market_tabs is not None and target is not None:
                dispatched = False
                if market_tabs.currentWidget() is not target:
                    # 刻意不阻斷 currentChanged，讓題材筆記、殼層同步與目標頁載入一次完成。
                    market_tabs.setCurrentWidget(target)
                    dispatched = True
                return True, dispatched
        elif key == "portfolio" and target_route_id in {"positions", "paper"}:
            portfolio_view = getattr(self, "portfolio_view", None)
            if (
                getattr(self, "_returning_from_broker", False)
                or getattr(self, "_returning_from_portfolio_timeline", False)
                or (
                    preserve_view_state
                    and getattr(portfolio_view, "_current_v2_section", None) == target_route_id
                )
            ):
                return True, False
            select = getattr(portfolio_view, "select_v2_section", None)
            if callable(select):
                defer_sync = not preserve_view_state
                if defer_sync:
                    setattr(portfolio_view, "_defer_show_sync_until_refresh", True)
                try:
                    select(target_route_id, defer_sync=defer_sync)
                except TypeError:
                    setattr(portfolio_view, "_defer_show_sync_until_refresh", False)
                    select(target_route_id)
                return True, False
        return False, False

    def _select_main_workspace(
        self,
        key_or_label: str,
        *,
        preserve_view_state: bool = False,
        target_route_id: str | None = None,
    ) -> bool:
        workspace_stack = getattr(self, "workspace_stack", None)
        workspace_widgets = getattr(self, "workspace_widgets", {})
        if workspace_stack is None:
            return False
        key = resolve_workspace_key(key_or_label)
        ensure_lazy = getattr(self, "_ensure_lazy_workspace", None)
        if callable(ensure_lazy):
            ensure_lazy(key)
        widget = workspace_widgets.get(key)
        if widget is None:
            return False
        recommendation_view = getattr(self, "recommendation_view", None)
        set_return_available = getattr(
            recommendation_view, "set_daily_decision_return_available", None
        )
        if callable(set_return_available):
            set_return_available(False)
        if not preserve_view_state:
            clear_origins = getattr(self, "_clear_stale_cross_page_origins", None)
            if callable(clear_origins):
                clear_origins()
        section_prepared, market_tab_dispatched = self._prepare_shared_workspace_section(
            key,
            target_route_id,
            preserve_view_state=preserve_view_state,
        )
        workspace_stack.setCurrentWidget(widget)
        left_navigation = getattr(self, "left_navigation", None)
        if left_navigation is not None:
            left_navigation.set_current_key(key)
        product_shell = getattr(self, "product_shell", None)
        if product_shell is not None:
            product_shell.workspace_selected(key)
        if preserve_view_state:
            self._on_workspace_selected(
                key,
                preserve_view_state=True,
                skip_market_tab_dispatch=market_tab_dispatched,
            )
        else:
            self._on_workspace_selected(
                key,
                skip_market_tab_dispatch=market_tab_dispatched,
            )
        return section_prepared

    def _select_main_tab(self, tab_name: str) -> None:
        self._select_main_workspace(tab_name)

    def _open_workbench_daily_decision(self) -> None:
        self._open_workbench_market_explore()

    def _open_workbench_advice_research_history(self, result_id: str) -> bool:
        query = str(result_id or "").strip()
        timeline = getattr(self, "research_timeline_view", None)
        shell = getattr(self, "product_shell", None)
        search = getattr(timeline, "search_result_id", None)
        if not query or timeline is None or shell is None or not callable(search):
            return False
        shell.activate_route("journal")
        if not search(query):
            return False
        timeline.stock_filter.setFocus()
        return True

    def _open_workbench_market_explore(self) -> None:
        self._select_main_workspace("market_explore")
        market_tabs = getattr(self, "market_tabs", None)
        decision_desk_view = getattr(self, "decision_desk_view", None)
        if market_tabs is not None and decision_desk_view is not None:
            market_tabs.setCurrentWidget(decision_desk_view)

    def _open_workbench_evidence_review(self) -> None:
        self._select_main_workspace("backtest")
        backtest_view = getattr(self, "backtest_view", None)
        result_tabs = getattr(backtest_view, "result_tabs", None)
        if result_tabs is None:
            return
        for index in range(result_tabs.count()):
            if result_tabs.tabText(index) == "證據覆盤":
                result_tabs.setCurrentIndex(index)
                return

    def _open_workbench_portfolio(self) -> None:
        self._select_main_workspace("portfolio")
        view = getattr(self, "portfolio_view", None)
        tabs = getattr(view, "portfolio_detail_tabs", None)
        if tabs is None:
            return
        for index in range(tabs.count()):
            if tabs.tabText(index) == "配置研究封存":
                tabs.setCurrentIndex(index)
                return

    def _on_workbench_paper_account_context_selected(self, comparison: object) -> None:
        source_service = getattr(self, "workbench_source_service", None)
        workbench_view = getattr(self, "workbench_view", None)
        select_context = getattr(source_service, "select_paper_account_context", None)
        if not callable(select_context) or workbench_view is None:
            return
        try:
            select_context(comparison)
        except (TypeError, ValueError) as exc:
            panel = getattr(
                getattr(self, "portfolio_view", None),
                "portfolio_research_scenario_widget",
                None,
            )
            status = getattr(panel, "initial_sources_status_label", None)
            if status is not None:
                status.setText(f"帳戶背景未傳送：{exc}")
            return
        self._select_main_workspace("workbench")
        workbench_view.refresh_dashboard()

    def _open_workbench_saved_recommendation(self, result_id: str) -> bool:
        """由一般工作台明選原保存結果；不建立每日決策返回脈絡。"""

        view = getattr(self, "recommendation_view", None)
        open_saved = getattr(view, "open_saved_recommendation_result", None)
        error_detail = ""
        try:
            accepted = callable(open_saved) and open_saved(result_id) is True
        except Exception as exc:  # noqa: BLE001 - 讀取準備失敗不切頁
            accepted = False
            error_detail = f"{type(exc).__name__}: {exc}"
        if not accepted:
            if not error_detail:
                status_label = getattr(view, "result_status_label", None)
                error_detail = str(getattr(status_label, "text", lambda: "")())
            message = error_detail or "原保存推薦尚未能讀取；未改選其他結果。"
            self._last_saved_recommendation_open_error = message
            self.statusBar().showMessage(message[:300], 10000)
            return False
        self._last_saved_recommendation_open_error = ""
        workspace = getattr(self, "unified_screener_workspace", None)
        show_saved_research = getattr(workspace, "show_saved_research", None)
        if callable(show_saved_research):
            show_saved_research()
        self._select_main_workspace("recommendation")
        return True

    def _open_backtest_for_workbench_advice_contract(
        self, context: AdviceContractBacktestNavigation
    ) -> bool:
        """將精確 Advice 身分帶至回測頁供核對，不套用設定或執行。"""

        backtest_view = getattr(self, "backtest_view", None)
        set_context = getattr(backtest_view, "set_advice_contract_navigation_context", None)
        if not isinstance(context, AdviceContractBacktestNavigation) or not callable(set_context):
            return False
        try:
            set_context(context)
        except (TypeError, ValueError):
            return False
        self._select_main_workspace("backtest")
        self.statusBar().showMessage(
            f"已帶入 {context.stock_code} 的 Advice 導覽身分供核對；未載入回測設定、執行或升版。",
            8000,
        )
        return True

    def _open_manual_saved_research_in_workbench(self, result_id: str) -> bool:
        """重讀明選 canonical 保存結果，放入獨立、記憶體內研究區。"""

        view = getattr(self, "workbench_view", None)
        source = getattr(self, "workbench_source_service", None)
        setter = getattr(view, "set_manual_saved_research_lane", None)
        if not callable(setter) or source is None:
            self.statusBar().showMessage("Workbench 研究區尚未建立；沒有套用保存結果。", 8000)
            return False
        try:
            lane = source.load_manual_saved_research(result_id)
        except Exception as exc:  # noqa: BLE001 - 明選來源讀回失敗須清除舊 lane
            setter(None, error=f"保存結果無法核驗；研究區已清除。原因：{type(exc).__name__}: {exc}")
            self._select_main_workspace("workbench")
            return False
        setter(lane)
        self._select_main_workspace("workbench")
        return True

    def _save_workbench_advice_research_decision(
        self,
        action: str,
        identity_payload: Mapping[str, str],
        note: str = "",
        *,
        next_review_at: str = "",
    ) -> object:
        """保存明選 Advice 的人工研究狀態；不建立交易。"""

        from app_module.dtos.decision_continuity_dtos import DecisionIdentity

        identity = DecisionIdentity.from_mapping(identity_payload)
        if not identity.is_linked or not identity.decision_date or not identity.source_snapshot_id:
            raise ValueError("需有 exact result、股票、決策日及來源 snapshot ID 才能保存")
        controller = getattr(self, "decision_continuity_controller", None)
        if controller is None:
            raise RuntimeError("研究決定 writer 未就緒")
        if action == "readback":
            return controller.read_state(identity)
        kwargs = {"source_id": "workbench_advice"}
        if action == "accepted":
            return controller.accept(identity, **kwargs)
        if action == "skipped":
            return controller.skip(identity, **kwargs)
        if action == "note":
            if not note.strip():
                raise ValueError("研究註記不可為空")
            return controller.note(identity, note=note.strip(), **kwargs)
        if action == "review_scheduled":
            if not next_review_at.strip():
                raise ValueError("下次檢視時間不可為空")
            return controller.schedule_review(
                identity,
                next_review_at=next_review_at.strip(),
                **kwargs,
            )
        raise ValueError(f"不支援的研究決定動作：{action}")

    def _open_decision_desk_saved_recommendation(self, result_id: str) -> bool:
        """每日決策來源專用入口；失敗留在原摘要，成功才允許返回。"""

        decision_desk = getattr(self, "decision_desk_view", None)
        clear_error = getattr(
            decision_desk, "clear_saved_recommendation_open_error", None
        )
        if callable(clear_error):
            clear_error()
        accepted = self._open_workbench_saved_recommendation(result_id)
        view = getattr(self, "recommendation_view", None)
        if not accepted:
            message = getattr(self, "_last_saved_recommendation_open_error", "")
            if not message:
                status_label = getattr(view, "result_status_label", None)
                message = str(getattr(status_label, "text", lambda: "")())
            show_error = getattr(
                decision_desk, "show_saved_recommendation_open_error", None
            )
            if callable(show_error):
                show_error(message or "原保存推薦尚未能讀取；未改選其他結果。")
            return False
        set_return_available = getattr(
            view, "set_daily_decision_return_available", None
        )
        if callable(set_return_available):
            set_return_available(True)
        return True

    def _return_to_daily_decision_source(self) -> None:
        """返回同一個已掛載的每日決策頁，不重新整理來源。"""

        self._open_workbench_market_explore()

    def _open_workbench_position_health(
        self, source: PositionHealthReadModel, position_id: str
    ) -> bool:
        """先綁定來源，再由持倉頁既有刷新流程核對與定位。"""

        portfolio = getattr(self, "portfolio_view", None)
        request_focus = getattr(portfolio, "request_position_health_focus", None)
        try:
            accepted = callable(request_focus) and request_focus(source, position_id) is True
        except Exception:  # noqa: BLE001 - 導覽準備失敗時保留原工作區
            self.statusBar().showMessage("持倉定位未能準備；原帳本未改選。", 10000)
            return False
        if not accepted:
            self.statusBar().showMessage("無法定位明選 Paper 部位；原帳本未改選。", 10000)
            return False
        self._select_main_workspace("portfolio")
        return True

    def _on_workspace_selected(
        self,
        key: str,
        *,
        preserve_view_state: bool = False,
        skip_market_tab_dispatch: bool = False,
    ) -> None:
        # 詳情返回沿用離開前的 model、選列與捲動；一般導覽仍依原流程刷新。
        if preserve_view_state and key in {"watchlist", "portfolio"}:
            return
        if key == "market_explore":
            if skip_market_tab_dispatch:
                return
            market_tabs = getattr(self, "market_tabs", None)
            on_market_tab_changed = getattr(self, "_on_market_tab_changed", None)
            if market_tabs is not None and on_market_tab_changed is not None:
                from ui_qt import perf_trace
                perf_trace.count("market_workspace_tab_dispatch")
                on_market_tab_changed(market_tabs.currentIndex())
        elif key == "watchlist":
            watchlist = getattr(self, "watchlist_view", None)
            sync_fallback = str(os.environ.get("BALDR_WATCHLIST_SYNC_FALLBACK", "")).strip().lower() in {
                "1", "true", "yes", "on",
            }
            if not sync_fallback and hasattr(watchlist, "refresh_all_async"):
                from ui_qt import perf_trace
                perf_trace.count("watchlist_refresh_all_async")
                watchlist.refresh_all_async()
            elif hasattr(watchlist, "refresh_all"):
                from ui_qt import perf_trace
                perf_trace.count("watchlist_refresh_all")
                watchlist.refresh_all()
                product_layout = getattr(self, "watchlist_product_layout", None)
                if product_layout is not None:
                    perf_trace.count("watchlist_tail_sync_rows")
                    product_layout.sync_rows()
        elif key == "portfolio":
            portfolio_view = getattr(self, "portfolio_view", None)
            if hasattr(portfolio_view, "refresh_all"):
                from ui_qt import perf_trace
                perf_trace.count("portfolio_refresh_all")
                refresh_visible = getattr(portfolio_view, "refresh_visible_account", None)
                if callable(refresh_visible):
                    refresh_visible()
                else:
                    portfolio_view.refresh_all()

    def _setup_ui(self):
        """設置 UI"""
        print("[MainWindow] 開始設置 UI...")

        try:
            shell = QWidget()
            shell_layout = QHBoxLayout(shell)
            shell_layout.setContentsMargins(0, 0, 0, 0)
            shell_layout.setSpacing(0)
            workspace_stack = AdaptiveWorkspaceStack()
            workspace_widgets: dict[str, QWidget] = {}

            def add_workspace(key: str, widget: QWidget) -> int:
                workspace_widgets[key] = widget
                return workspace_stack.addWidget(widget)

            # 數據更新標籤
            print("[MainWindow] 創建數據更新視圖...")
            _startup_step("正在建立更新工作區")
            update_view = UpdateView(
                update_service=self.update_service,
                parent=self,
                p0_source_audit_path=self._p0_source_audit_path(),
                p0_license_evidence_path=self._p0_license_evidence_path(),
                p0_source_decision_path=self._p0_source_decision_path(),
                data_update_status_path=self._data_update_status_path(),
                data_update_history_path=self._data_update_history_path(),
                data_freshness_status_path=self._data_freshness_status_path(),
                tpex_status_path=self._tpex_status_path(),
                program_readiness_path=self._program_readiness_path(),
                program_readiness_live_inspection=True,
            )
            self.update_view = update_view
            print("[MainWindow] 數據更新視圖創建成功")

            # 市場探索標籤頁（包含多個子標籤）
            print("[MainWindow] 創建市場探索視圖...")
            _startup_step("正在建立市場工作區")
            market_tabs = QTabWidget()

            # 大盤指數標籤（放在最前面）
            print("[MainWindow] 創建大盤指數視圖...")
            market_regime = MarketRegimeView(
                regime_service=self.regime_service, parent=self
            )
            market_tabs.addTab(market_regime, "大盤指數")
            print("[MainWindow] 大盤指數視圖創建成功")

            # 指數原始歷史價格獨立於 Regime 判斷，並由有界唯讀 reader 提供。
            self.taiex_history_view = TaiexHistoryView(
                TaiexHistoryReader(getattr(self.config, "db_file", None)).read,
                parent=self,
            )
            market_tabs.addTab(self.taiex_history_view, "加權指數走勢")

            self.industry_theme_map_view = IndustryThemeMapView(
                parent=self,
                build_latest_snapshot_callback=self._build_latest_theme_research_snapshot,
            )
            self.industry_theme_map_view.stockSelected.connect(self._open_theme_research_stock)
            if hasattr(self.industry_theme_map_view, "snapshotBuilt"):
                self.industry_theme_map_view.snapshotBuilt.connect(self._on_theme_snapshot_built)
            self.theme_note_service = ThemeResearchNoteService(self.journal_service)
            self.theme_research_notes_widget = ThemeResearchNotesWidget(
                self.theme_note_service, parent=self.industry_theme_map_view,
                auto_refresh=False,
            )
            theme_layout = self.industry_theme_map_view.content.layout()
            self.theme_research_notes_panel = CollapsibleSectionPanel(
                "研究筆記與已保存內容", collapsed=True,
                parent=self.industry_theme_map_view.content,
            )
            self.theme_research_notes_panel.setObjectName("industryThemeNotesDisclosure")
            self.theme_research_notes_panel.toggle_button.setAccessibleName("展開研究筆記與已保存內容")
            self.theme_research_notes_panel.content_layout.addWidget(self.theme_research_notes_widget)
            theme_layout.insertWidget(theme_layout.count() - 1, self.theme_research_notes_panel)
            if hasattr(self.industry_theme_map_view, "register_notes_panel"):
                self.industry_theme_map_view.register_notes_panel(self.theme_research_notes_panel)
            if hasattr(self.industry_theme_map_view, "enable_focus_tabs"):
                self.industry_theme_map_view.enable_focus_tabs("radar")
            self.industry_theme_map_view.snapshotChanged.connect(self.theme_research_notes_widget.set_snapshot)
            self.theme_research_notes_widget.openSnapshotRequested.connect(self._open_theme_note_snapshot)
            self._configure_product_theme_catalog()

            # 強弱勢排行整合標籤（取代原本四個獨立的強弱勢分頁，共用單次查詢）
            print("[MainWindow] 創建強弱勢排行整合視圖...")
            strength_board = MarketStrengthBoardView(
                screening_service=self.screening_service,
                watchlist_service=self.watchlist_service,
                parent=self,
            )
            if hasattr(strength_board, "stockResearchRequested"):
                strength_board.stockResearchRequested.connect(
                    self._open_stock_research_context
                )
            market_tabs.addTab(strength_board, "強弱勢排行")
            print("[MainWindow] 強弱勢排行整合視圖創建成功")

            # 主力流向標籤 (Smart Money Flow)
            print("[MainWindow] 創建主力流向視圖...")
            smart_money_composition = build_smart_money_composition(
                config=self.config,
                broker_flow_service=self.broker_flow_service,
                market_frame_loader=getattr(self, "decision_market_frame_loader", None),
                dependencies={
                    "DecisionMarketFrameLoader": DecisionMarketFrameLoader,
                    "SQLiteSmartMoneyPriceProvider": SQLiteSmartMoneyPriceProvider,
                    "SmartMoneySemanticService": SmartMoneySemanticService,
                },
            )
            self.decision_market_frame_loader = (
                smart_money_composition.market_frame_loader
            )
            self.smart_money_semantic_service = smart_money_composition.service
            smart_money_flow = SmartMoneyFlowView(
                broker_flow_service=self.broker_flow_service,
                watchlist_service=self.watchlist_service,
                smart_money_semantic_service=self.smart_money_semantic_service,
                parent=self,
            )
            market_tabs.addTab(smart_money_flow, BROKER_FLOW_PAGE_LABEL)
            print("[MainWindow] 主力流向視圖創建成功")
            market_tabs.addTab(self.industry_theme_map_view, "產業與題材")
            market_tabs.currentChanged.connect(
                lambda _index: self.theme_research_notes_widget.refresh_notes()
                if market_tabs.currentWidget() is self.industry_theme_map_view
                and self.industry_theme_map_view.snapshot is not None else None
            )

            # 監聽市場觀察 tab 切換事件
            def on_market_tab_changed(index):
                """當市場觀察 tab 被點擊時，檢查是否需要載入數據"""
                current_widget = market_tabs.widget(index)
                if current_widget is market_regime:
                    market_regime.load_data_if_needed()
                elif current_widget is self.taiex_history_view:
                    self.taiex_history_view.load_data_if_needed()
                elif current_widget is strength_board:
                    strength_board.load_data_if_needed()
                elif current_widget is smart_money_flow:
                    smart_money_flow.load_data_if_needed()

            market_tabs.currentChanged.connect(on_market_tab_changed)
            self._on_market_tab_changed = on_market_tab_changed
            print("[MainWindow] 市場探索標籤頁創建成功")

            # 市場總覽是 Decision Desk 的唯一實例，固定置於市場探索首頁。
            print("[MainWindow] 開始建立每日決策來源...")
            _startup_step("正在建立每日決策")
            try:
                self.decision_desk_snapshot_repository = DecisionDeskSnapshotRepository(
                    self.config,
                    read_only=True,
                )
                self.decision_desk_builder = self._create_decision_desk_builder()
                decision_desk_view = DecisionDeskView(
                    decision_desk_builder=self.decision_desk_builder,
                    snapshot_repository=self.decision_desk_snapshot_repository,
                    navigate_to_smart_money_callback=self.show_smart_money_flow_for_stock,
                    capture_snapshot_callback=self._capture_latest_decision_desk_snapshot,
                    parent=self,
                )
                self.decision_desk_view = decision_desk_view
                if hasattr(decision_desk_view, "snapshotCaptured"):
                    decision_desk_view.snapshotCaptured.connect(
                        self._on_decision_desk_snapshot_captured
                    )
                if hasattr(decision_desk_view, "stockResearchRequested"):
                    decision_desk_view.stockResearchRequested.connect(
                        self._open_stock_research_context
                    )
                if hasattr(decision_desk_view, "savedRecommendationRequested"):
                    decision_desk_view.savedRecommendationRequested.connect(
                        self._open_decision_desk_saved_recommendation
                    )
                print("[MainWindow] 每日決策來源建立成功")
            except Exception as e:
                print(f"[MainWindow] 警告：每日決策來源初始化失敗：{e}")
                decision_desk_view = QLabel(f"每日決策初始化失敗，已降級顯示：{e}")
                decision_desk_view.setWordWrap(True)
                self.decision_desk_view = decision_desk_view

            market_tabs.insertTab(0, decision_desk_view, "市場總覽")
            market_tabs.setCurrentIndex(0)

            # Phase 2 Unified Decision Workbench shell（唯讀 DTO/service 邊界）
            print("[MainWindow] 開始建立決策工作台...")
            _startup_step("正在建立決策工作台")
            try:
                self.learning_projection_service = (
                    RecommendationLearningEvidenceProjectionService(
                        self.config,
                        cost_lane="banktaiwan_estimated_research",
                    )
                )
                self.legacy_learning_projection_service = (
                    RecommendationLearningEvidenceProjectionService(
                        self.config,
                        cost_lane="legacy_fixed_bp",
                    )
                )
                self.workbench_source_service = WorkbenchSourceService(
                    self.config,
                    learning_evidence_projection_service=self.learning_projection_service,
                    journal_paths=self.journal_storage_selection.paths,
                    legacy_journal_read_only=self.journal_storage_selection.legacy_read_only,
                )
                self.research_console_source_service = ResearchConsoleSourceService(
                    projection_path=self._research_console_projection_path(),
                    p0_audit_path=self._p0_source_audit_path(),
                    p0_license_evidence_path=self._p0_license_evidence_path(),
                    p0_decision_path=self._p0_source_decision_path(),
                    p0_formal_db_path=getattr(self.config, "db_file", None),
                    p0_monthly_revenue_availability_path=getattr(
                        self.config, "monthly_revenue_availability_file", None
                    ),
                )
                workbench_view = UnifiedDecisionWorkbenchView(
                    source_service=self.workbench_source_service,
                    research_console_source_service=self.research_console_source_service,
                    learning_projection_service=self.learning_projection_service,
                    legacy_learning_projection_service=self.legacy_learning_projection_service,
                    replay_summary_json=self._default_workbench_replay_summary_path(),
                    evidence_rehearsal_dashboard=self._controlled_rehearsal_dashboard(),
                    navigate_to_daily_decision_callback=self._open_workbench_daily_decision,
                    navigate_to_market_explore_callback=self._open_workbench_market_explore,
                    navigate_to_industry_themes_callback=self._open_workbench_industry_themes,
                    navigate_to_evidence_review_callback=self._open_workbench_evidence_review,
                    navigate_to_portfolio_callback=self._open_workbench_portfolio,
                    navigate_to_portfolio_position_callback=self._open_workbench_position_health,
                    navigate_to_watchlist_callback=lambda: self._select_main_workspace(
                        "watchlist"
                    ),
                    navigate_to_stock_research_callback=self._open_stock_research_context,
                    navigate_to_update_callback=lambda: self._select_main_workspace(
                        "update"
                    ),
                    navigate_to_recommendation_callback=lambda: self._select_main_workspace(
                        "recommendation"
                    ),
                    navigate_to_backtest_callback=self._open_backtest_for_workbench_advice_contract,
                    navigate_to_saved_recommendation_callback=self._open_workbench_saved_recommendation,
                    navigate_to_research_history_callback=self._open_workbench_advice_research_history,
                    save_advice_research_decision_callback=self._save_workbench_advice_research_decision,
                    auto_refresh=True,
                    async_refresh=True,
                    parent=self,
                )
                self.workbench_view = workbench_view
                self.industry_theme_map_view.snapshotChanged.connect(workbench_view.set_theme_research_snapshot)
                workbench_view.set_theme_research_snapshot(self.industry_theme_map_view.snapshot)
                print("[MainWindow] 決策工作台建立成功")
            except Exception as e:
                print(f"[MainWindow] 警告：決策工作台初始化失敗：{e}")
                workbench_view = QLabel(f"決策工作台初始化失敗，已降級顯示：{e}")
                workbench_view.setWordWrap(True)
                self.workbench_view = workbench_view

            # 非首頁重型工作區延遲建構（均在 GUI thread 按需建立、訊號僅接一次）
            self._lazy_workspace_factories: dict[str, Any] = {}
            self._lazy_workspace_built: set[str] = set()
            self._backtest_view_instance: Any = None
            self._backtest_product_layout_instance: Any = None
            self._portfolio_view_instance: Any = None
            self._strategy_library_view_instance: Any = None
            self._storage_overview_view_instance: Any = None

            def _build_backtest_workspace() -> QWidget:
                print("[MainWindow] 創建策略回測視圖（按需建構）...")
                backtest = BacktestView(
                    backtest_service=self.backtest_service,
                    config=self.config,
                    watchlist_service=self.watchlist_service,
                    strategy_version_service=self.strategy_version_service,
                    paper_checkpoint_account_service=self.paper_checkpoint_account_service,
                    paper_checkpoint_disabled_reason=self.paper_checkpoint_disabled_reason,
                    calendar_daily_acceptances=self.calendar_daily_acceptances,
                    calendar_daily_acceptance_error=self.calendar_daily_acceptance_error,
                    defer_initial_history_load=True,
                    parent=self,
                )
                self._backtest_view_instance = backtest
                self._backtest_product_layout_instance = BacktestProductLayout(backtest)
                self._backtest_product_layout_instance.install()
                backtest.resultPresented.connect(self._backtest_product_layout_instance.refresh_assumptions)
                backtest.comparisonRunRequested.connect(self._open_backtest_comparison_basket)
                backtest.analysisResultRequested.connect(self._open_backtest_result_leaf)
                backtest.returnToComparisonRequested.connect(
                    lambda: self.product_shell.activate_route("performance", preserve_view_state=True)
                )
                backtest.run_registry_compare_widget.openBacktestRequested.connect(
                    lambda: self.product_shell.activate_route("backtests")
                )
                self._configure_portfolio_scenario_registry(backtest)
                sanitize_button_texts(backtest)
                print("[MainWindow] 策略回測視圖創建成功")
                return backtest

            self._lazy_workspace_factories["backtest"] = _build_backtest_workspace
            backtest_placeholder = QWidget(self)
            backtest_placeholder.setObjectName("lazyWorkspacePlaceholder_backtest")

            # 推薦分析標籤
            print("[MainWindow] 創建推薦分析視圖...")
            _startup_step("正在建立推薦工作區")
            recommendation = RecommendationView(
                recommendation_service=self.recommendation_service,
                daily_market_research_service=self.daily_market_research_screener_service,
                regime_service=self.regime_service,
                watchlist_service=self.watchlist_service,
                config=self.config,
                universe_service=self.universe_service,
                journal_service=self.journal_service,
                personal_policy_path=self.personal_policy_config_path,
                auto_load_daily=False,
                defer_initial_regime_load=True,
                parent=self,
            )
            # 連接一鍵送回測信號（Phase 3.3；透過 lazy property 按需建立回測頁）
            recommendation.sendToBacktestRequested.connect(
                lambda config: self._handle_send_to_backtest(self.backtest_view, config)
            )
            if hasattr(recommendation, "stockResearchRequested"):
                recommendation.stockResearchRequested.connect(
                    self._open_stock_research_context
                )
            if hasattr(recommendation, "returnToDailyDecisionRequested"):
                recommendation.returnToDailyDecisionRequested.connect(
                    self._return_to_daily_decision_source
                )
            if hasattr(recommendation, "savedResearchToWorkbenchRequested"):
                recommendation.savedResearchToWorkbenchRequested.connect(
                    self._open_manual_saved_research_in_workbench
                )
            self.recommendation_view = recommendation
            daily_price = recommendation.daily_market_research_view
            daily_price.priceStockResearchRequested.connect(self._open_price_stock_research)
            daily_price.price_stock_workspace_available = True
            self._mount_technical_official_research(recommendation)
            self._mount_personal_h20_research(recommendation)
            self._connect_daily_market_cohort_view(recommendation, market_tabs)
            print("[MainWindow] 推薦分析視圖創建成功")

            # 觀察清單標籤（作為獨立 Tab，方便管理）
            # 只有在 watchlist_service 可用時才創建
            _startup_step("正在建立觀察清單")
            watchlist_widget: QWidget
            if self.watchlist_service is not None:
                try:
                    print("[MainWindow] 創建觀察清單視圖...")
                    watchlist = WatchlistView(
                        watchlist_service=self.watchlist_service,
                        config=self.config,
                        parent=self,
                        async_initial_load=True,
                    )
                    if hasattr(watchlist, "sendToBacktestRequested"):
                        watchlist.sendToBacktestRequested.connect(
                            lambda config: self._handle_send_to_backtest(
                                self.backtest_view, config
                            )
                        )
                    self.watchlist_view = watchlist
                    self.watchlist_product_layout = WatchlistProductLayout(watchlist)
                    if not self.watchlist_product_layout.install():
                        raise RuntimeError("無法安裝自選與研究收藏導覽")
                    self.watchlist_product_layout.comparisonRequested.connect(
                        self._open_composite_research_bookmark
                    )
                    from scripts.scheduled.personal_h20_bookmark_read_session import (
                        read_personal_h20_research_bookmark_with_session,
                    )
                    h20_market_root, h20_config_path = self._personal_h20_configuration()
                    watchlist.configure_personal_h20_bookmarks(
                        config_path=h20_config_path, market_root=h20_market_root,
                        bookmark_state_reader=read_personal_h20_research_bookmark_with_session,
                        sqlite_read_root=self._personal_h20_sqlite_read_root(),
                        require_sqlite_copy=True,
                    )
                    watchlist.personalH20BookmarkStateReady.connect(self._open_personal_h20_bookmark_state)
                    self._connect_research_bookmark_routes(recommendation, watchlist)
                    if hasattr(watchlist, "stockResearchRequested"):
                        watchlist.stockResearchRequested.connect(
                            self._open_stock_research_context
                        )
                    elif hasattr(watchlist, "stockAnalysisRequested"):
                        watchlist.stockAnalysisRequested.connect(
                            self.show_smart_money_flow_for_stock
                        )
                    watchlist_widget = watchlist
                    print("[MainWindow] 觀察清單視圖創建成功")
                except Exception as e:
                    print(f"[MainWindow] 警告：無法創建觀察清單標籤: {e}")
                    import traceback

                    print(f"[MainWindow] 詳細堆疊追蹤:\n{traceback.format_exc()}")
                    watchlist_widget = QLabel(f"觀察清單初始化失敗，已降級顯示：{e}")
                    watchlist_widget.setWordWrap(True)
                    self.watchlist_view = watchlist_widget
            else:
                print("[MainWindow] 觀察清單服務不可用，跳過觀察清單標籤")
                watchlist_widget = QLabel("觀察清單服務不可用。")
                watchlist_widget.setWordWrap(True)
                self.watchlist_view = watchlist_widget

            # 持倉管理標籤 (Portfolio MVP) — 按需延遲建構
            def _build_portfolio_workspace() -> QWidget:
                try:
                    print("[MainWindow] 創建持倉管理視圖（按需建構）...")
                    from ui_qt.views.portfolio_view import PortfolioView

                    portfolio_view = PortfolioView(
                        portfolio_service=self.portfolio_service,
                        journal_service=self.journal_service,
                        recommendation_service=self.recommendation_service,
                        broker_flow_service=self.broker_flow_service,
                        async_refresh=True,
                        product_navigation=True,
                        parent=self,
                        **self._personal_portfolio_view_kwargs,
                    )
                    self._portfolio_view_instance = portfolio_view
                    scenario_panel = getattr(
                        portfolio_view, "portfolio_research_scenario_widget", None
                    )
                    if scenario_panel is not None:
                        scenario_panel.accountContextSelected.connect(
                            self._on_workbench_paper_account_context_selected
                        )
                    if hasattr(portfolio_view, "stockResearchRequested"):
                        portfolio_view.stockResearchRequested.connect(
                            self._open_stock_research_context
                        )
                    if hasattr(portfolio_view, "brokerResearchRequested"):
                        portfolio_view.brokerResearchRequested.connect(self.open_branch_research)
                    if hasattr(portfolio_view, "timelineResearchRequested"):
                        portfolio_view.timelineResearchRequested.connect(
                            self._open_portfolio_timeline_research
                        )
                    portfolio_section_signal = getattr(portfolio_view, "v2SectionChanged", None)
                    if portfolio_section_signal is not None and hasattr(self, "product_shell"):
                        portfolio_section_signal.connect(self.product_shell.portfolio_section_changed)
                    sanitize_button_texts(portfolio_view)
                    print("[MainWindow] 持倉管理視圖創建成功")
                    return portfolio_view
                except Exception as pe:
                    print(f"[MainWindow] 警告：無法創建持倉管理標籤: {pe}")
                    fallback = QLabel(f"持倉管理初始化失敗，已降級顯示：{pe}")
                    fallback.setWordWrap(True)
                    self._portfolio_view_instance = fallback
                    return fallback

            self._lazy_workspace_factories["portfolio"] = _build_portfolio_workspace
            portfolio_placeholder = QWidget(self)
            portfolio_placeholder.setObjectName("lazyWorkspacePlaceholder_portfolio")

            self.smart_money_flow = smart_money_flow
            self.market_tabs = market_tabs

            # --- Runtime Observatory MVP Integration ---
            _startup_step("正在建立執行監控")
            runtime_widget: QWidget
            try:
                print("[MainWindow] 初始化 Runtime Observatory...")
                runtime_composition = build_runtime_ui_composition(
                    project_root=self.application_settings.runtime_state_root,
                    parent=self,
                    scheduled_output_root=Path(self.config.output_root) / "scheduled",
                    dependencies={
                        "RuntimeController": RuntimeController,
                        "QtRuntimeBridge": QtRuntimeBridge,
                        "RuntimeView": RuntimeView,
                        "EnvironmentReadinessService": EnvironmentReadinessService,
                        "QTimer": QTimer,
                    },
                    environment_roots=(
                        Path(self.config.data_root),
                        Path(self.config.output_root),
                    ),
                    defer_until_visible=True,
                )
                self.runtime_controller = runtime_composition.controller
                self.runtime_bridge = runtime_composition.bridge
                self.runtime_view = runtime_composition.view
                self.runtime_timer = runtime_composition.timer
                runtime_widget = runtime_composition.view
                print("[MainWindow] Runtime Observatory 整合完成")
            except Exception as re:
                print(f"[MainWindow] 警告: Runtime Observatory 初始化失敗: {re}")
                runtime_widget = QLabel(f"Runtime 初始化失敗，已降級顯示：{re}")
                runtime_widget.setWordWrap(True)
            # --------------------------------------------

            _startup_step("正在建立個股研究")
            price_note_service = PinnedStockResearchNoteService(self.journal_service)
            report_note_service = StockResearchReportNoteService(self.journal_service)
            self.research_timeline_service = ResearchTimelineService(
                self.journal_service, price_note_service=price_note_service,
                report_note_service=report_note_service,
                theme_note_service=self.theme_note_service,
            )
            self.research_evidence_comparison_service = ResearchEvidenceComparisonService(
                self.research_timeline_service, self.stock_research_report_service,
            )
            self.stock_research_workspace = StockResearchWorkspace(
                self.stock_research_report_service,
                journey_service=self.decision_outcome_journey_service,
                continuity_controller=self.decision_continuity_controller,
                price_note_service=price_note_service,
                report_note_service=report_note_service,
                parent=self,
            )
            # 原入口與筆記共用同服務證明；每個 worker 仍重新核對全部來源原件。
            price_source_scope_factory = price_note_service.source_read_scope
            price_source_readers = (
                getattr(getattr(self, "watchlist_view", None), "price_bookmark_controls", None),
                getattr(
                    getattr(getattr(self, "recommendation_view", None), "daily_market_research_view", None),
                    "technical_price_view", None,
                ),
            )
            for price_source_reader in price_source_readers:
                configure_scope = getattr(price_source_reader, "set_source_read_scope_factory", None)
                if callable(configure_scope):
                    configure_scope(price_source_scope_factory)
            self.stock_research_workspace.returnRequested.connect(
                self._return_from_stock_research_report
            )
            self.stock_research_workspace.priceResearchReturnRequested.connect(
                self._return_from_price_stock_research
            )
            self.stock_research_workspace.priceNoteSourceRequested.connect(
                self._open_price_bookmark_state
            )
            self.stock_research_workspace.favoriteRequested.connect(self._favorite_stock_detail)
            self.stock_research_workspace.priceComparisonRequested.connect(self._compare_price_stock_detail)
            self.stock_research_workspace.prepareBacktestRequested.connect(self._prepare_stock_detail_backtest)
            self.stock_research_workspace.sourceContextShown.connect(
                lambda context: self.research_session_store.set_stock_context(context, source="stock_workspace")
            )
            self.stock_research_workspace.report_view.createAnalysisRequested.connect(self._prepare_stock_research_analysis)
            self.stock_research_workspace.report_view.research_bookmark_context_resolver = (
                self._resolve_research_bookmark_stock
            )
            self.stock_research_workspace.report_view.theme_member_context_resolver = (
                self._resolve_theme_member_stock
            )
            self.stock_research_workspace.report_view.rankBookmarkRequested.connect(
                self._save_original_ranking_bookmark
            )
            self.stock_research_workspace.latestResearchRequested.connect(
                self._open_latest_bookmark_research
            )
            self.stock_research_workspace.currentQuoteRequested.connect(
                self._open_current_stock_quote
            )
            self.stock_research_workspace.report_view.activeContextChanged.connect(
                lambda context: self.research_session_store.set_stock_context(
                    context, source="stock_research"
                )
            )
            self.stock_research_workspace.report_view.activeContextChanged.connect(
                self._clear_stock_chart_markers
            )
            self.stock_research_workspace.report_view.reportLoaded.connect(
                self._load_stock_chart_markers
            )
            self.stock_research_workspace.report_view.activeContextChanged.connect(
                self._handle_personal_h20_context_changed
            )
            self.stock_research_workspace.report_view.reportLoaded.connect(
                self._offer_personal_h20_product
            )
            self.stock_research_workspace.report_view.personalH20Requested.connect(
                self._load_personal_h20_product
            )
            self.stock_research_workspace.report_view.reportLoaded.connect(
                self._record_stock_lookup_recent_report
            )
            self.stock_research_workspace.personalH20SavedRecheckRequested.connect(
                self._recheck_personal_h20_saved_evidence
            )
            h20_widget = getattr(self, "personal_h20_research_widget", None)
            if h20_widget is not None:
                h20_widget.setProperty("v2_screener_ml_route", True)
            self.unified_screener_workspace = UnifiedScreenerWorkspace(
                recommendation, daily_list=DailyRecommendationList(self.config.output_root)
            )
            _startup_step("正在完成介面配置")
            workspace_instances = {
                "workbench": workbench_view,
                "market_explore": MarketAnalysisWorkspace(market_tabs, {
                    "summary": decision_desk_view, "index": market_regime,
                    "taiex_history": self.taiex_history_view,
                    "strength_board": strength_board,
                    "flow": smart_money_flow, "cohort": self.daily_market_cohort_view,
                }, parent=self),
                "recommendation": recommendation,
                "backtest": backtest_placeholder,
                "watchlist": watchlist_widget,
                "stock_research": self.stock_research_workspace,
                "portfolio": portfolio_placeholder,
                "update": update_view,
                "runtime": runtime_widget,
            }
            for definition in WORKSPACE_DEFINITIONS:
                add_workspace(definition.key, workspace_instances[definition.key])
            self.stock_lookup_landing = StockLookupLanding(self, embedded_search=False)
            add_workspace("stock_lookup", self.stock_lookup_landing)
            self.realtime_market_view = RealtimeMarketView(self.watchlist_service, parent=self)

            def read_live_positions() -> tuple[list[dict[str, str]], str]:
                return [
                    {"stock_code": item.stock_code, "stock_name": item.stock_name, "source": "manual"}
                    for item in self.portfolio_service.list_positions()
                ], "手動持倉帳本 · 行情由富邦更新"

            def read_live_recommendations() -> tuple[list[dict[str, str]], str]:
                from app_module.scheduled_recommendation_status import read_daily_scheduled_recommendation

                result = read_daily_scheduled_recommendation(self.config.output_root)
                model, pointer = result.read_model, result.pointer
                if model is None or pointer is None:
                    return [], "尚無可用的保存推薦名單"
                execution, legacy = model.execution, model.legacy_result
                items = execution.items if execution is not None else legacy.recommendations if legacy is not None else ()
                label = "每日推薦" if pointer.decision_date == result.today and not result.latest_issue else "前次保存推薦"
                return [
                    {"stock_code": item.stock_code, "stock_name": item.stock_name, "source": "manual"}
                    for item in items
                ], f"{label} · 決策日 {pointer.decision_date.isoformat()}"

            self.realtime_market_view.source_readers.update({
                "我的持倉": read_live_positions,
                "每日推薦": read_live_recommendations,
            })
            add_workspace("realtime_market", self.realtime_market_view)
            report_view = self.stock_research_workspace.report_view
            self.realtime_quote_panel = InlineRealtimeQuoteWidget(report_view.identity_quote_row)
            if hasattr(report_view, "attach_realtime_quote_panel"):
                report_view.attach_realtime_quote_panel(self.realtime_quote_panel)
            else:
                report_view.identity_quote_layout.insertWidget(
                    1, self.realtime_quote_panel, 0, Qt.AlignmentFlag.AlignVCenter,
                )
            self.realtime_market_view.attach_stock_panel(self.realtime_quote_panel)
            workspace_stack.currentChanged.connect(self._sync_realtime_market)
            self.stock_research_workspace.content_stack.currentChanged.connect(self._sync_realtime_market)
            self.stock_research_workspace.report_tabs.currentChanged.connect(self._sync_realtime_market)
            self.stock_research_workspace.report_view.activeContextChanged.connect(self._sync_realtime_market)
            def _build_strategy_library_workspace() -> QWidget:
                view = StrategyLibraryView(
                    version_service=self.strategy_version_service,
                    parent=self,
                    can_apply=lambda *args, **kwargs: self.backtest_view.can_select_registered_strategy(*args, **kwargs),
                )
                view.strategySelected.connect(self._open_library_strategy)
                view.savedParametersSelected.connect(self._copy_library_strategy_draft)
                sanitize_button_texts(view)
                self._strategy_library_view_instance = view
                return view

            self._lazy_workspace_factories["strategy_library"] = _build_strategy_library_workspace
            strategy_library_placeholder = QWidget(self)
            strategy_library_placeholder.setObjectName("lazyWorkspacePlaceholder_strategy_library")
            add_workspace("strategy_library", strategy_library_placeholder)

            def _build_storage_overview_workspace() -> QWidget:
                view = StorageOverviewView(
                    {"市場資料": Path(self.config.data_root), "產品輸出": Path(self.config.output_root),
                     "應用狀態": self.application_settings.runtime_state_root},
                    None if getattr(sys, "frozen", False) else (project_root / "dist").resolve(),
                    package_root=Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None,
                    parent=self,
                )
                sanitize_button_texts(view)
                self._storage_overview_view_instance = view
                return view

            self._lazy_workspace_factories["storage"] = _build_storage_overview_workspace
            storage_placeholder = QWidget(self)
            storage_placeholder.setObjectName("lazyWorkspacePlaceholder_storage")
            add_workspace("storage", storage_placeholder)
            self.research_timeline_view = ResearchTimelineView(
                self.research_timeline_service, self.decision_outcome_journey_service, parent=self,
                auto_refresh=False, db_path=self.config.db_file,
            )
            if hasattr(self.workbench_view, "overview_scroll_area"):
                self.recent_research_widget = RecentResearchWidget(self.workbench_view)
                self.workbench_view.mount_recent_research_widget(
                    self.recent_research_widget, self._open_recent_research,
                )
                self.research_timeline_view.resultReady.connect(self.recent_research_widget.set_result)
                self.research_timeline_view.readUnavailable.connect(self.recent_research_widget.set_unavailable)
                self.recent_research_widget.originalRequested.connect(self._open_recent_report_original)
            self.research_timeline_view.refresh()
            self.research_timeline_view.openOriginalRequested.connect(self._open_timeline_original)
            self.research_timeline_view.compareEvidenceRequested.connect(self._compare_timeline_evidence)
            self.research_timeline_view.paperPrerequisitesRequested.connect(self._check_timeline_paper_prerequisites)
            if hasattr(self.research_timeline_view, "returnRequested"):
                self.research_timeline_view.returnRequested.connect(self._return_from_portfolio_timeline)
            timeline_page = QWidget(self)
            timeline_layout = QVBoxLayout(timeline_page)
            timeline_layout.setContentsMargins(0, 0, 0, 0)
            for label, tab_key in (("手動筆記與編輯 →", "journal"), ("生命週期研究 →", "lifecycle")):
                button = QPushButton(label, self.research_timeline_view)
                button.setObjectName(f"timelineLegacyAction_{tab_key}")
                button.setProperty("variant", "secondary")
                button.clicked.connect(lambda _checked=False, key=tab_key: self._open_timeline_legacy(key))
                self.research_timeline_view.page_header.add_action(button)
            timeline_layout.addWidget(self.research_timeline_view, 1)
            add_workspace("research_timeline", timeline_page)
            workspace_stack.currentChanged.connect(self._timeline_evidence_workspace_changed)

            workspace_items = tuple(
                NavigationItem(definition.key, definition.label, icon=definition.icon)
                for definition in PRIMARY_NAVIGATION
            )
            self.left_navigation = LeftNavigationWidget(workspace_items, parent=self, primary_mode=True)

            self.workspace_stack = workspace_stack
            self.workspace_widgets = workspace_widgets
            self.tabs = workspace_stack
            self.product_shell = ProductShell(self, stock_directory=Path(self.config.meta_data_dir) / "companies.csv")
            self.stock_research_workspace.workspaceReturnRequested.connect(self.product_shell.return_to_source)
            self.stock_research_workspace.report_view.sourceBrokerRequested.connect(
                self._open_report_source_broker
            )
            self.stock_research_workspace.quickStockSelected.connect(self.product_shell._open_general_stock)
            self.stock_research_workspace.quickSearchRequested.connect(self.product_shell.search_query)
            self.stock_lookup_landing.stockSelected.connect(self.product_shell._open_general_stock)
            self.stock_lookup_landing.searchRequested.connect(self.product_shell.search_query)
            self.realtime_market_view.stockResearchRequested.connect(self.product_shell._open_general_stock)
            for source in (self.realtime_market_view, self.industry_theme_map_view, strength_board):
                if hasattr(source, "brokerResearchRequested"):
                    source.brokerResearchRequested.connect(self.open_branch_research)
            # portfolio_view 改採按需建構，相關訊號於 _build_portfolio_workspace 內一次接妥
            if hasattr(smart_money_flow, "stockResearchRequested"):
                smart_money_flow.stockResearchRequested.connect(self._open_broker_stock_research)
            smart_money_flow.returnRequested.connect(self._return_from_broker_research)
            workspace_stack.currentChanged.connect(self._invalidate_stale_origins_on_navigation)
            market_tabs.currentChanged.connect(self._invalidate_stale_origins_on_navigation)
            self.realtime_market_view.watchlistChanged.connect(self._on_realtime_watchlist_changed)
            watchlist_widget_ref = getattr(self, "watchlist_view", None)
            if watchlist_widget_ref is not None and hasattr(watchlist_widget_ref, "refresh_from_external"):
                self.realtime_market_view.watchlistGroupChanged.connect(watchlist_widget_ref.refresh_from_external)
            if watchlist_widget_ref is not None and hasattr(watchlist_widget_ref, "watchlistGroupChanged"):
                watchlist_widget_ref.watchlistGroupChanged.connect(self.realtime_market_view.refresh_from_external)
            if watchlist_widget_ref is not None and hasattr(watchlist_widget_ref, "watchlistUpdated"):
                watchlist_widget_ref.watchlistUpdated.connect(
                    lambda: self.realtime_market_view.refresh_from_external(
                        getattr(watchlist_widget_ref, "_active_watchlist_id", None)
                    )
                )
            self._refresh_stock_lookup_watchlist()
            market_tabs.currentChanged.connect(lambda _index: self.product_shell.market_section_changed())
            recommendation.result_source_tabs.currentChanged.connect(
                lambda _index: self.product_shell.research_section_changed()
            )
            screener_pages = getattr(self.unified_screener_workspace, "result_pages", None)
            if screener_pages is not None:
                screener_pages.currentChanged.connect(
                    lambda _index: self.product_shell.research_section_changed()
                )
            # portfolio_view.v2SectionChanged 已於按需建構時接妥
            self.left_navigation.workspaceSelected.connect(self.product_shell.activate_group)
            content = QWidget(shell)
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(0, 0, 0, 0)
            content_layout.setSpacing(0)
            content_layout.addWidget(self.product_shell)
            content_layout.addWidget(workspace_stack, 1)
            shell_layout.addWidget(self.left_navigation)
            shell_layout.addWidget(content, 1)
            self.left_navigation.set_current_key("workbench")
            self.workspace_stack.setCurrentWidget(workspace_widgets["workbench"])
            if self.width() <= 1260:
                self.left_navigation.set_collapsed(True)
                self._navigation_collapsed_by_window = True

            self.setCentralWidget(shell)
            print("[MainWindow] UI 設置完成")

            sanitize_button_texts(self)

            # 狀態欄
            self.statusBar().showMessage("就緒")
            self.session_context_strip = SessionContextStrip(
                self.research_session_store, self
            )
            if hasattr(self.session_context_strip, "returnToSourceRequested"):
                self.session_context_strip.returnToSourceRequested.connect(
                    self._return_to_research_source
                )
            if hasattr(self.session_context_strip, "returnToStockRequested"):
                self.session_context_strip.returnToStockRequested.connect(
                    lambda: self._select_main_workspace("stock_research")
                )
            self.statusBar().addPermanentWidget(self.session_context_strip, 1)
        except Exception as e:
            print(f"[MainWindow] 錯誤：設置 UI 失敗")
            print(f"[MainWindow] 錯誤類型: {type(e).__name__}")
            print(f"[MainWindow] 錯誤訊息: {str(e)}")
            import traceback

            print(f"[MainWindow] 詳細堆疊追蹤:\n{traceback.format_exc()}")
            raise

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        """在窄桌面視窗自動釋放導覽列空間，不覆寫使用者手動收合。"""

        super().resizeEvent(event)
        navigation = getattr(self, "left_navigation", None)
        if navigation is None:
            return

        if self.width() <= 1260:
            if not navigation.is_collapsed():
                navigation.set_collapsed(True)
                self._navigation_collapsed_by_window = True
            return

        if self.width() >= 1340 and self._navigation_collapsed_by_window:
            navigation.set_collapsed(False)
            self._navigation_collapsed_by_window = False

    def _handle_send_to_backtest(
        self, backtest_view: BacktestView, config: Dict[str, Any]
    ):
        """處理一鍵送回測請求（Phase 3.3）

        Args:
            backtest_view: 回測視圖實例
            config: 回測配置（包含股票清單、策略配置等）
        """
        try:
            # 切換到回測標籤
            self._select_main_workspace("backtest")

            # 調用回測視圖的方法來載入配置
            if hasattr(backtest_view, "load_from_recommendation"):
                backtest_view.load_from_recommendation(config)
            else:
                # 如果方法不存在，顯示提示
                QMessageBox.information(
                    self,
                    "提示",
                    f"已切換到策略回測標籤\n\n"
                    f"股票清單：{len(config.get('stock_list', []))} 檔\n"
                    f"請手動配置回測參數。",
                )
        except Exception as e:
            import traceback

            QMessageBox.critical(
                self, "錯誤", f"一鍵送回測失敗：\n{str(e)}\n\n{traceback.format_exc()}"
            )
        except Exception as e:
            print(f"[MainWindow] 錯誤：設置 UI 失敗")
            print(f"[MainWindow] 錯誤類型: {type(e).__name__}")
            print(f"[MainWindow] 錯誤訊息: {str(e)}")
            import traceback

            print(f"[MainWindow] 詳細堆疊追蹤:\n{traceback.format_exc()}")
            raise

    def _broker_strength_selection(self) -> object:
        board = self.workspace_widgets["market_explore"]._widgets.get("strength_board")
        if board is None:
            return None
        key = board._active_board
        row = board._selected_raw_row()
        representative = board.shared_rep_combo.currentData()
        code = (str((row or {}).get("證券代號") or "").strip()
                if key in {"strong_stocks", "weak_stocks"} else
                str(representative[0]).strip()
                if isinstance(representative, (tuple, list)) and representative else "")
        dto = board._current_dtos.get(key)
        return (key, board._period, board.search_input.text(), board.level_selector.currentData(),
                code, getattr(dto, "effective_date", None))

    def _capture_broker_origin(self, code: str) -> _BrokerOrigin | None:
        workspace_stack = getattr(self, "workspace_stack", None)
        workspace_widgets = getattr(self, "workspace_widgets", {})
        if workspace_stack is None or not isinstance(workspace_widgets, Mapping):
            return None
        active = workspace_stack.currentWidget()
        key = next((name for name, widget in workspace_widgets.items() if widget is active), "")
        if not key:
            return None
        market_tabs = getattr(self, "market_tabs", None)
        market_page = (
            market_tabs.currentWidget()
            if key == "market_explore" and market_tabs is not None
            else None
        )
        theme_selection = None
        strength_selection = None
        realtime_selection = None
        scroll_position = None
        if market_page is getattr(self, "smart_money_flow", None):
            return None
        theme_view = getattr(self, "industry_theme_map_view", None)
        if theme_view is not None and market_page is theme_view:
            theme_selection = theme_view.capture_selected_member_navigation(code)
            if theme_selection is None:
                return None
            scroll_position = theme_view.scroll_area.verticalScrollBar().value()
        market_explore_widget = workspace_widgets.get("market_explore")
        board = getattr(market_explore_widget, "_widgets", {}).get("strength_board")
        if board is not None and market_page is board:
            strength_selection = self._broker_strength_selection()
        realtime_view = getattr(self, "realtime_market_view", None)
        if key == "realtime_market" and realtime_view is not None:
            realtime_selection = (realtime_view._group_id, realtime_view._focus)
            scroll_position = realtime_view.scroll_area.verticalScrollBar().value()
        portfolio_state = None
        product_shell = getattr(self, "product_shell", None)
        route = str(getattr(product_shell, "route_id", "") or "")
        if key == "portfolio":
            portfolio_view = getattr(self, "portfolio_view", None)
            capture_state = getattr(portfolio_view, "capture_origin_state", None)
            if callable(capture_state):
                portfolio_state = capture_state()
                if isinstance(portfolio_state, Mapping) and portfolio_state.get("section") in {"positions", "paper"}:
                    route = str(portfolio_state["section"])
        research = getattr(self, "stock_research_workspace", None)
        report_view = getattr(research, "report_view", None) if research is not None else None
        research_section_index = None
        research_detail_tab = None
        if key == "stock_research" and report_view is not None:
            tabs = getattr(report_view, "tabs", None)
            if tabs is not None:
                research_section_index = tabs.currentIndex()
            current_detail_getter = getattr(report_view, "current_flow_detail_tab", None)
            if callable(current_detail_getter):
                research_detail_tab = current_detail_getter()
            else:
                detail_tabs = getattr(report_view, "detail_tabs", None)
                if detail_tabs is None and hasattr(report_view, "findChild"):
                    detail_tabs = report_view.findChild(QTabWidget, "stockResearchFlowDetailTabs")
                if detail_tabs is not None and detail_tabs.currentIndex() >= 0:
                    research_detail_tab = detail_tabs.tabText(detail_tabs.currentIndex())
        return _BrokerOrigin(
            route=route,
            workspace_key=key,
            market_page=market_page,
            theme_selection=theme_selection,
            strength_selection=strength_selection,
            realtime_selection=realtime_selection,
            research_context=getattr(report_view, "context", None) if key == "stock_research" and report_view is not None else None,
            research_page=research.content_stack.currentWidget() if key == "stock_research" and research is not None else None,
            research_tab=research.report_tabs.currentWidget() if key == "stock_research" and research is not None else None,
            research_origin=getattr(product_shell, "_detail_origin", None) if key == "stock_research" else None,
            research_detail_tab=research_detail_tab,
            research_section_index=research_section_index,
            portfolio_state=portfolio_state,
            historical_return=getattr(self, "_historical_research_return", None),
            timeline_pending=getattr(self, "_timeline_pending_price_entry", None),
            timeline_detail=getattr(self, "_timeline_detail_entry", None),
            scroll_position=scroll_position,
        )

    def _clear_stale_cross_page_origins(self) -> None:
        if not getattr(self, "_opening_broker_origin", False) and getattr(self, "_broker_origin", None) is not None:
            self._broker_origin = None
            flow = getattr(self, "smart_money_flow", None)
            if flow is not None and hasattr(flow, "set_return_available"):
                flow.set_return_available(False)
        if not getattr(self, "_opening_portfolio_timeline", False) and getattr(self, "_portfolio_timeline_origin", None) is not None:
            self._portfolio_timeline_origin = None
            timeline = getattr(self, "research_timeline_view", None)
            if timeline is not None and hasattr(timeline, "set_return_available"):
                timeline.set_return_available(False)

    def _invalidate_stale_origins_on_navigation(self, *_args: Any) -> None:
        workspace_stack = getattr(self, "workspace_stack", None)
        workspace_widgets = getattr(self, "workspace_widgets", {})
        market_tabs = getattr(self, "market_tabs", None)
        if workspace_stack is None:
            return
        if (
            not getattr(self, "_opening_broker_origin", False)
            and not getattr(self, "_returning_from_broker", False)
            and getattr(self, "_broker_origin", None) is not None
        ):
            flow = getattr(self, "smart_money_flow", None)
            in_flow = (
                workspace_stack.currentWidget() is workspace_widgets.get("market_explore")
                and (market_tabs is None or market_tabs.currentWidget() is flow)
            )
            if not in_flow:
                self._broker_origin = None
                if flow is not None and hasattr(flow, "set_return_available"):
                    flow.set_return_available(False)
        if (
            not getattr(self, "_opening_portfolio_timeline", False)
            and not getattr(self, "_returning_from_portfolio_timeline", False)
            and getattr(self, "_portfolio_timeline_origin", None) is not None
        ):
            if workspace_stack.currentWidget() is not workspace_widgets.get("research_timeline"):
                self._portfolio_timeline_origin = None
                timeline = getattr(self, "research_timeline_view", None)
                if timeline is not None and hasattr(timeline, "set_return_available"):
                    timeline.set_return_available(False)

    def open_branch_research(self, code: str, as_of_date: Any = None) -> bool:
        if isinstance(as_of_date, str):
            stripped_date = as_of_date.strip()
            as_of_date = stripped_date if stripped_date else None
        capture_origin = getattr(self, "_capture_broker_origin", None)
        origin = capture_origin(code) if callable(capture_origin) else None
        flow = getattr(self, "smart_money_flow", None)
        open_context = getattr(flow, "open_stock_context", None)
        if not callable(open_context) or not open_context(code, as_of_date):
            status_bar = getattr(self, "statusBar", None)
            if callable(status_bar):
                status_bar().showMessage("無法核對分點代號或截止日，請重新選取。", 6000)
            return False
        self._broker_origin = origin
        set_return_available = getattr(flow, "set_return_available", None)
        if callable(set_return_available):
            set_return_available(
                origin is not None, origin.return_label(code) if origin is not None else ""
            )
        self._opening_broker_origin = True
        try:
            shell = getattr(self, "product_shell", None)
            activate_route = getattr(shell, "activate_route", None)
            if callable(activate_route):
                activate_route("market", preserve_view_state=True)
            market_explore = getattr(self, "workspace_widgets", {}).get("market_explore")
            select_view = getattr(market_explore, "select_view", None)
            if callable(select_view):
                select_view("flow")
        finally:
            self._opening_broker_origin = False
        return True

    def _return_from_broker_research(self) -> None:
        origin = getattr(self, "_broker_origin", None)
        if not isinstance(origin, _BrokerOrigin):
            self.statusBar().showMessage("原來源已不可用，請重新選取。", 6000)
            return
        if origin.theme_selection is not None:
            current = self.industry_theme_map_view.capture_selected_member_navigation()
            if current is None or not origin.theme_selection.matches(current):
                self.statusBar().showMessage("原題材版本或選取已改變，未返回其他來源。", 6000)
                return
        if origin.strength_selection is not None and self._broker_strength_selection() != origin.strength_selection:
            self.statusBar().showMessage("原排行或選取已改變，未返回其他結果。", 6000)
            return
        if origin.realtime_selection is not None and (
            self.realtime_market_view._group_id, self.realtime_market_view._focus
        ) != origin.realtime_selection:
            self.statusBar().showMessage("原即時看盤組別或股票已改變，未改選其他來源。", 6000)
            return
        if origin.workspace_key == "portfolio":
            portfolio_view = getattr(self, "portfolio_view", None)
            restore_state = getattr(portfolio_view, "restore_origin_state", None)
            if (
                not isinstance(origin.portfolio_state, Mapping)
                or not callable(restore_state)
                or not restore_state(dict(origin.portfolio_state))
            ):
                self.statusBar().showMessage("原持倉項目或帳本狀態已改變，未返回其他列。", 6000)
                return
            self._returning_from_broker = True
            try:
                self.product_shell.activate_route(origin.route, preserve_view_state=True)
                restore_state(dict(origin.portfolio_state))
                self._broker_origin = None
                self.smart_money_flow.set_return_available(False)
            finally:
                self._returning_from_broker = False
            return
        research = getattr(self, "stock_research_workspace", None)
        if origin.workspace_key == "stock_research" and (
            research is None
            or research.report_view.context != origin.research_context
            or research.content_stack.currentWidget() is not origin.research_page
            or research.report_tabs.currentWidget() is not origin.research_tab
        ):
            self.statusBar().showMessage("原個股研究內容已改變，未返回其他報告。", 6000)
            return
        self._returning_from_broker = True
        try:
            self.product_shell.activate_route(origin.route, preserve_view_state=True)
            if origin.workspace_key == "stock_research" and research is not None:
                self._select_main_workspace("stock_research", preserve_view_state=True)
                if origin.research_origin:
                    self.product_shell.set_detail_origin(origin.research_origin)
                self._historical_research_return = origin.historical_return
                self._timeline_pending_price_entry = origin.timeline_pending
                self._timeline_detail_entry = origin.timeline_detail
                if origin.research_section_index is not None:
                    tabs = getattr(research.report_view, "tabs", None)
                    if tabs is not None and 0 <= origin.research_section_index < tabs.count():
                        tabs.setCurrentIndex(origin.research_section_index)
                if origin.research_detail_tab:
                    restored_tab = False
                    if origin.research_section_index == 3:
                        try:
                            restored_tab = bool(
                                research.report_view.focus_section(
                                    "flows", detail_tab=origin.research_detail_tab
                                )
                            )
                        except TypeError:
                            restored_tab = False
                    if not restored_tab:
                        detail_tabs = getattr(research.report_view, "detail_tabs", None)
                        if detail_tabs is None and hasattr(research.report_view, "findChild"):
                            detail_tabs = research.report_view.findChild(QTabWidget, "stockResearchFlowDetailTabs")
                        if detail_tabs is not None:
                            for idx in range(detail_tabs.count()):
                                if detail_tabs.tabText(idx) == origin.research_detail_tab:
                                    detail_tabs.setCurrentIndex(idx)
                                    break
            elif origin.market_page is not None:
                self.market_tabs.setCurrentWidget(origin.market_page)
            if origin.scroll_position is not None:
                position = origin.scroll_position
                source = (self.industry_theme_map_view if origin.theme_selection is not None
                          else self.realtime_market_view if origin.realtime_selection is not None else None)
                if source is not None:
                    source.scroll_area.verticalScrollBar().setValue(position)
                    def restore_source_scroll() -> None:
                        if (self.workspace_stack.currentWidget() is self.workspace_widgets.get(origin.workspace_key)
                                and (origin.market_page is None
                                     or self.market_tabs.currentWidget() is origin.market_page)):
                            source.scroll_area.verticalScrollBar().setValue(position)
                    QTimer.singleShot(0, self, restore_source_scroll)
            self._broker_origin = None
            self.smart_money_flow.set_return_available(False)
        finally:
            self._returning_from_broker = False

    def _open_portfolio_timeline_research(self, stock_code: str) -> None:
        """從持倉工作區開啟研究時間軸並保存精確來源狀態，供返回還原。"""
        code = str(stock_code or "").strip().upper()
        portfolio = getattr(self, "portfolio_view", None)
        timeline = getattr(self, "research_timeline_view", None)
        if not code or portfolio is None or timeline is None or getattr(self, "_shutdown_close_requested", False):
            return
        capture_state = getattr(portfolio, "capture_origin_state", None)
        portfolio_state = capture_state() if callable(capture_state) else {}
        if not isinstance(portfolio_state, dict):
            return
        route = (
            str(portfolio_state["section"])
            if portfolio_state.get("section") in {"positions", "paper"}
            else self.product_shell.route_id
        )
        origin = _PortfolioTimelineOrigin(
            route=route,
            stock_code=code,
            portfolio_state=portfolio_state,
        )
        self._opening_portfolio_timeline = True
        try:
            self.product_shell.activate_route("journal")
            opened = timeline.open_for_stock(code)
            if not opened:
                self._portfolio_timeline_origin = None
                timeline.set_return_available(False)
                return
            self._portfolio_timeline_origin = origin
            timeline.set_return_available(True, label=origin.return_label())
        finally:
            self._opening_portfolio_timeline = False

    def _return_from_portfolio_timeline(self) -> None:
        origin = getattr(self, "_portfolio_timeline_origin", None)
        if not isinstance(origin, _PortfolioTimelineOrigin):
            self.statusBar().showMessage("原持倉來源已不可用，請重新選取。", 6000)
            return
        portfolio = getattr(self, "portfolio_view", None)
        restore_state = getattr(portfolio, "restore_origin_state", None)
        if not callable(restore_state) or not restore_state(dict(origin.portfolio_state)):
            self.statusBar().showMessage("原持倉項目或帳本狀態已改變，未返回其他列。", 6000)
            return
        self._returning_from_portfolio_timeline = True
        try:
            self._portfolio_timeline_origin = None
            timeline = getattr(self, "research_timeline_view", None)
            if timeline is not None and hasattr(timeline, "set_return_available"):
                timeline.set_return_available(False)
            self.product_shell.activate_route(origin.route, preserve_view_state=True)
            restore_state(dict(origin.portfolio_state))
        finally:
            self._returning_from_portfolio_timeline = False

    def _open_broker_stock_research(self, context: ResearchStockContextDTO) -> None:
        flow = self.smart_money_flow
        if (not isinstance(context, ResearchStockContextDTO)
                or flow._dashboard_snapshot is None
                or flow._dashboard_as_of_date is None
                or context.stock_code != flow._requested_stock_code
                or context.data_date != flow._dashboard_as_of_date.isoformat()):
            self.statusBar().showMessage("分點來源已改變，未開啟其他股票。", 6000)
            return
        self._broker_report_return = _BrokerReportReturn(
            context.stock_code, context.data_date, flow._dashboard_period, flow._dashboard_scope,
            flow._requested_as_of_date, flow._dashboard_snapshot,
            flow.scanner_table.currentIndex().row(), flow.page_scroll_area.verticalScrollBar().value(),
        )
        self._open_stock_research_context(context)

    def show_smart_money_flow_for_stock(
        self, stock_code: str, as_of_date: str | None = None
    ) -> None:
        """切換至券商分點買賣超，並定位至該個股（優先保留來源日與返回上下文）。"""
        from datetime import date, datetime

        try:
            resolved_date: str | None = as_of_date
            if resolved_date is None:
                market_tabs = getattr(self, "market_tabs", None)
                desk = getattr(self, "decision_desk_view", None)
                if (
                    market_tabs is not None
                    and desk is not None
                    and market_tabs.currentWidget() is desk
                ):
                    snapshot = getattr(desk, "_last_snapshot", None)
                    snap_date = getattr(snapshot, "as_of_date", None)
                    if isinstance(snap_date, date) and not isinstance(snap_date, datetime):
                        resolved_date = snap_date.isoformat()
                    elif isinstance(snap_date, str) and snap_date.strip():
                        resolved_date = snap_date.strip()
            opener = getattr(self, "open_branch_research", None)
            flow = getattr(self, "smart_money_flow", None)
            if (
                callable(opener)
                and flow is not None
                and callable(getattr(flow, "open_stock_context", None))
                and opener(stock_code, resolved_date)
            ):
                return
            self._select_main_workspace("market_explore")
            if hasattr(self, "market_tabs") and hasattr(self, "smart_money_flow"):
                for j in range(self.market_tabs.count()):
                    if self.market_tabs.widget(j) == self.smart_money_flow:
                        self.market_tabs.setCurrentIndex(j)
                        break
                self.smart_money_flow.select_stock(stock_code)
        except Exception as e:
            import traceback

            QMessageBox.critical(
                self,
                "下鑽錯誤",
                f"無法開啟券商分點買賣超：\n{str(e)}\n\n{traceback.format_exc()}",
            )

    def _coerce_stock_research_context(
        self, value: object
    ) -> ResearchStockContextDTO | None:
        """將頁面 signal 正規化成可放入 session store 的唯讀 DTO。"""

        if isinstance(value, ResearchStockContextDTO):
            return value
        if isinstance(value, Mapping):
            fields = {
                "stock_code",
                "stock_name",
                "decision_date",
                "data_date",
                "result_id",
                "identity_status",
                "source_snapshot_id",
                "source_snapshot_hash",
                "profile_id",
                "profile_version",
                "source_id",
                "source_version",
                "mapping_source_id",
                "mapping_version",
                "mapping_observed_date",
                "source_kind",
                "source_label",
                "source_workspace",
                "ml_scope_mode",
                "daily_snapshot_root",
                "daily_snapshot_cohort_id",
                "daily_snapshot_condition_keys",
                "daily_snapshot_combine_mode",
                "rank_context",
            }
            payload = {key: value.get(key, "") for key in fields}
            # 舊頁面未提供排名來源時，保留 optional DTO 的 None；明示錯誤仍由 DTO 拒絕。
            payload["rank_context"] = value.get("rank_context")
            if not str(payload.get("stock_code") or "").strip():
                return None
            return ResearchStockContextDTO(**payload)
        return None

    def _prepare_stock_research_analysis(self, code: str) -> None:
        view = self.workspace_widgets.get("recommendation")
        scope = getattr(view, "research_scope_input", None)
        if scope is None:
            self.statusBar().showMessage("推薦分析入口未就緒，請檢查模組狀態。")
            return
        scope.setText(code)
        self._select_main_workspace("recommendation")
        self.statusBar().showMessage(f"已指定研究股票 {code}；檢查策略後執行並保存，再返回個股研究明確選取來源。")

    def _open_price_stock_research(self, stock: object, selection: object) -> None:
        """同源價格選股下鑽，不使用一般價庫或覆寫研究來源身份。"""
        if getattr(self, "_shutdown_close_requested", False):
            return
        workspace = getattr(self, "stock_research_workspace", None)
        if workspace is None:
            return
        try:
            workspace.show_price_research(stock, selection)
        except (TypeError, ValueError) as exc:
            self.statusBar().showMessage(f"原價格研究來源不一致，未切換個股：{exc}")
            return
        self._historical_research_return = None
        self._select_main_workspace("stock_research")
        pending = getattr(self, "_timeline_pending_price_entry", None)
        self._timeline_pending_price_entry = None
        self._timeline_detail_entry = None
        if pending is not None:
            from app_module.daily_market_technical_universe_price_bookmark_v1 import DailyMarketTechnicalUniversePriceBookmarkV1
            bookmark = DailyMarketTechnicalUniversePriceBookmarkV1.from_json(pending.reference.source.bookmark_json)
            if bookmark.selected.to_dict() == selection.to_dict():
                self._timeline_detail_entry = pending
                self.product_shell.set_detail_origin("journal")

    def _open_library_strategy(self, strategy_id: str, version: str) -> None:
        """策略庫只準備精確設定，運算仍需使用者在回測頁啟動。"""
        if getattr(self, "_shutdown_close_requested", False):
            return
        if not self.backtest_view.select_registered_strategy(strategy_id, version):
            self.statusBar().showMessage("此保存版本目前只供唯讀研究，未套用成其他版本。")
            return
        self.product_shell.activate_route("backtests")
        self.backtest_view._set_config_panel_collapsed(False)
        self.statusBar().showMessage(f"已選取 {strategy_id} 版本 {version}；請檢查期間、資料與成本後執行。")

    def _copy_library_strategy_draft(
        self, strategy_id: str, saved_version: str, saved_id: str, params: object,
    ) -> None:
        if getattr(self, "_shutdown_close_requested", False):
            return
        try:
            self.backtest_view.prepare_saved_strategy_draft(strategy_id, saved_version, saved_id, params)
        except (TypeError, ValueError) as exc:
            self.statusBar().showMessage(str(exc), 10000)
            return
        self.product_shell.activate_route("backtests")
        self.backtest_view._set_config_panel_collapsed(False)

    def _open_backtest_comparison_basket(self, run_id: str) -> None:
        self.product_shell.activate_route("performance")
        self.backtest_view.run_registry_compare_widget.add_run_to_basket(run_id)

    def _open_backtest_result_leaf(self, leaf: str) -> None:
        self.product_shell.activate_route("backtests", preserve_view_state=True)
        self.backtest_product_layout.select_result(leaf)
        self.backtest_view._show_finished_result_in_windowed_mode()

    def _favorite_stock_detail(self, value: object) -> None:
        """純自選只保存代號與名稱；不把研究脈絡降格成研究書籤。"""
        from ui_qt.workers.task_worker import TaskWorker

        workspace = self.stock_research_workspace
        service = self.watchlist_service
        if (type(value) is not ResearchStockContextDTO or service is None
                or getattr(self, "_shutdown_close_requested", False)
                or value != workspace._active_detail_context()):
            return
        previous = getattr(self, "_detail_favorite_worker", None)
        if previous is not None and previous.isRunning():
            self.statusBar().showMessage("純自選保存中，請等候完成。")
            return
        worker = TaskWorker(service.add_stocks, [
            {"stock_code": value.stock_code, "stock_name": value.stock_name},
        ], source="manual", watchlist_id="default")
        self._detail_favorite_worker = worker

        def finished(count: object) -> None:
            if not getattr(self, "_shutdown_close_requested", False):
                self._stock_lookup_watchlist_dirty = True
                self._refresh_stock_lookup_watchlist(force=True)
                self.statusBar().showMessage(f"{value.stock_code} 純自選已處理（新增 {count}）；原研究條件需另存研究書籤。")

        def cleanup() -> None:
            if getattr(self, "_detail_favorite_worker", None) is worker:
                self._detail_favorite_worker = None
            worker.deleteLater()

        worker.finished.connect(finished)
        worker.error.connect(lambda message: self.statusBar().showMessage("純自選未保存：" + str(message).splitlines()[0]))
        worker.native_thread_finished.connect(cleanup)
        worker.start()

    def _prepare_stock_detail_backtest(self, value: object) -> None:
        workspace = self.stock_research_workspace
        if (type(value) is not ResearchStockContextDTO
                or value != workspace._live_general_backtest_context()
                or getattr(self, "_shutdown_close_requested", False)):
            return
        if self.backtest_view.prepare_stock_research(value):
            self.product_shell.activate_route("backtests")
            self.statusBar().showMessage("只預填單股代號；請檢查回測自身資料、期間與成本後執行。")
        else:
            self.statusBar().showMessage("回測頁尚忙或一般來源不符；未變更設定。")

    def _compare_price_stock_detail(self, value: object) -> None:
        """只把目前原頁可重建的精確選取加入其既有比較籃。"""
        from app_module.daily_market_technical_universe_price_comparison_v1 import DailyMarketTechnicalUniversePriceSelectionV1

        workspace = self.stock_research_workspace
        daily = self.recommendation_view.daily_market_research_view
        view = daily.technical_price_view
        if (type(value) is not DailyMarketTechnicalUniversePriceSelectionV1
                or getattr(self, "_shutdown_close_requested", False)
                or not workspace._is_price_research_active()
                or value != getattr(workspace.price_research_view, "_origin_selection", None)
                or view.busy):
            return
        state = view._state
        try:
            current = DailyMarketTechnicalUniversePriceSelectionV1.from_page(state.query, state.page, value.stock_code)
            if current.to_dict() != value.to_dict():
                raise ValueError("原查詢與選取已改變")
        except (AttributeError, TypeError, ValueError):
            self.statusBar().showMessage("原比較頁身份已改變；請先返回原來源再加入比較，未用同股其他版本替代。")
            return
        for row in range(view.results_model.rowCount()):
            item = view.results_model.row_at(row)
            if item.technical_row.stock_code == value.stock_code:
                view.table.setCurrentIndex(view.results_model.index(row, 0))
                view.add_selected_to_comparison()
                self.statusBar().showMessage(view.status.text())
                return

    def _open_timeline_legacy(self, tab_key: str) -> None:
        """沿同一 Portfolio 服務保留原筆記編輯與生命週期研究。"""
        view = self.portfolio_view
        select = getattr(view, "select_v2_section", None)
        if tab_key not in {"journal", "lifecycle"} or not callable(select):
            return
        focused = QApplication.focusWidget()
        timeline = self.research_timeline_view
        self.product_shell._timeline_return_focus = (
            focused if focused is not None and timeline.isAncestorOf(focused) else timeline.entries_table
        )
        if select("journal"):
            self._select_main_workspace("portfolio")
            view._set_portfolio_detail_tab(tab_key)
            self.product_shell.portfolio_section_changed("journal")
            self.product_shell._timeline_legacy_open = True
            self.product_shell._refresh_navigation()

    def _open_recent_research(self, value: object) -> None:
        if type(value) is not ResearchTimelineEntry or getattr(self, "_shutdown_close_requested", False):
            return
        if self.research_timeline_view.select_entry(value):
            self.product_shell.activate_route("journal")
        else:
            self.statusBar().showMessage("研究時間軸已重新讀取，原首頁項目不再是目前選取；請到時間軸明選。")

    def _open_recent_report_original(self, value: object) -> None:
        """首頁明選保存報告；沿原時間軸核驗，返回仍回原首頁。"""
        if (type(value) is not ResearchTimelineEntry
                or getattr(self, "_shutdown_close_requested", False)
                or value.kind != "report" or not isinstance(value.data_date, str)
                or not value.data_date.strip() or not isinstance(value.source_identity, str)
                or not value.source_identity.strip()):
            return
        if not self.research_timeline_view.select_entry(value):
            self.statusBar().showMessage("研究時間軸已重新讀取，原首頁項目不再是目前選取；請到時間軸明選。")
            return
        self.product_shell.activate_route("journal")
        self._open_timeline_original(value, return_route="overview")

    def _timeline_evidence_workspace_changed(self, _index: int) -> None:
        timeline = getattr(self, "research_timeline_view", None)
        if (timeline is None or getattr(self, "_shutdown_close_requested", False)
                or self.workspace_stack.currentWidget() is self.workspace_widgets["research_timeline"]):
            return
        timeline.invalidate_evidence_comparison()
        dialog = getattr(self, "_research_paper_prerequisite_dialog", None)
        if dialog is not None:
            dialog.close()
        worker = getattr(self, "_timeline_comparison_worker", None)
        if worker is not None and worker.isRunning():
            worker.cancel(cooperative=True, wait=False)

    def _compare_timeline_evidence(self, value: object) -> None:
        """明選後背景讀取獨立現況；不替換原筆記、日期或來源脈絡。"""
        from ui_qt.workers.task_worker import TaskWorker

        if type(value) is not ResearchTimelineEntry or getattr(self, "_shutdown_close_requested", False):
            return
        timeline = self.research_timeline_view
        if (timeline.selected_entry is not value
                or self.workspace_stack.currentWidget() is not self.workspace_widgets["research_timeline"]):
            timeline.set_evidence_comparison_error(value, "請在研究時間軸明選原筆記後重新對照。")
            return
        revision = timeline.evidence_comparison_revision
        catalog_view = getattr(self, "industry_theme_map_view", None)
        catalog_root = getattr(catalog_view, "_catalog_root", None)
        if not isinstance(catalog_root, Path):
            catalog_root = None
        previous = getattr(self, "_timeline_comparison_worker", None)
        if previous is not None and previous.isRunning():
            previous.cancel(cooperative=True, wait=False)
        worker = TaskWorker(
            self.research_evidence_comparison_service.read, value,
            theme_catalog_root=catalog_root,
        )
        self._timeline_comparison_worker = worker
        workers = getattr(self, "_timeline_comparison_workers", None)
        if workers is None:
            workers = self._timeline_comparison_workers = set()
        workers.add(worker)

        def current() -> bool:
            return (not getattr(self, "_shutdown_close_requested", False)
                    and getattr(self, "_timeline_comparison_worker", None) is worker
                    and timeline.selected_entry is value
                    and timeline.evidence_comparison_revision == revision)

        def failed(message: str) -> None:
            if current():
                timeline.set_evidence_comparison_error(
                    value, str(message).splitlines()[0], expected_revision=revision,
                )

        def apply(result: object) -> None:
            if not current():
                return
            if self.workspace_stack.currentWidget() is not self.workspace_widgets["research_timeline"]:
                failed("已離開研究時間軸；返回後請重新對照。")
            elif value.kind == "theme" and getattr(catalog_view, "_catalog_root", None) != catalog_root:
                failed("題材版本目錄已變更；請重新對照。")
            elif type(result) is ResearchEvidenceComparison:
                timeline.set_evidence_comparison(value, result, expected_revision=revision)
            else:
                failed("唯讀對照回傳型別無效。")

        def cleanup() -> None:
            workers.discard(worker)
            if getattr(self, "_timeline_comparison_worker", None) is worker:
                self._timeline_comparison_worker = None
            worker.deleteLater()

        worker.finished.connect(apply)
        worker.error.connect(failed)
        worker.cancelled.connect(lambda: failed("讀取已取消；可重新對照。"))
        worker.native_thread_finished.connect(cleanup)
        worker.start()

    def _check_timeline_paper_prerequisites(self, value: object) -> None:
        """重核原件後，依明選證據開啟人工確認模擬或既有前置檢查。"""
        if type(value) is not ResearchTimelineEntry or getattr(self, "_shutdown_close_requested", False):
            return
        timeline = self.research_timeline_view
        if (timeline.selected_entry is not value
                or self.workspace_stack.currentWidget() is not self.workspace_widgets["research_timeline"]):
            return
        revision = timeline.evidence_comparison_revision

        def current() -> bool:
            return (not getattr(self, "_shutdown_close_requested", False)
                    and timeline.selected_entry is value
                    and timeline.evidence_comparison_revision == revision
                    and self.workspace_stack.currentWidget() is self.workspace_widgets["research_timeline"])

        def apply(result: object) -> None:
            if not current() or not isinstance(result, tuple) or len(result) != 2:
                return
            from app_module.research_paper_ui_composition import configured_research_paper_simulation
            from ui_qt.widgets.research_paper_prerequisite_dialog import ResearchPaperPrerequisiteDialog

            inputs = getattr(self, "paper_checkpoint_account_inputs", None)
            try:
                composition = configured_research_paper_simulation(
                    settings=self.application_settings, entry=value,
                    timeline_service=self.research_timeline_service,
                    account_service=getattr(self, "paper_checkpoint_account_service", None),
                    personal_paths=getattr(inputs, "personal_paths", None),
                    protected_roots=(Path(self.config.data_root), Path(self.config.output_root),
                                     self.application_settings.resource_root),
                )
            except (OSError, TypeError, ValueError) as exc:
                self.statusBar().showMessage(f"Paper 證據設定無法核驗：{str(exc).splitlines()[0]}")
                return

            previous = getattr(self, "_research_paper_prerequisite_dialog", None)
            if previous is not None:
                previous.close()
                if previous.isVisible():
                    self.statusBar().showMessage("原 Paper 模擬仍在執行，請待保存核驗完成。")
                    return
            dialog: Any
            if composition is None:
                dialog = ResearchPaperPrerequisiteDialog(value, parent=self)
            else:
                from ui_qt.widgets.research_paper_simulation_dialog import ResearchPaperSimulationDialog

                dialog = ResearchPaperSimulationDialog(
                    value, composition.provider, composition.producer_factory, parent=self,
                )
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            self._research_paper_prerequisite_dialog = dialog

            def closed(_result: int) -> None:
                if getattr(self, "_research_paper_prerequisite_dialog", None) is dialog:
                    self._research_paper_prerequisite_dialog = None

            def open_paper_status() -> None:
                if current() and getattr(self, "_research_paper_prerequisite_dialog", None) is dialog:
                    dialog.close()
                    self.product_shell.activate_route("paper")

            dialog.finished.connect(closed)
            dialog.paperStatusRequested.connect(open_paper_status)
            if composition is not None:
                def produced(_result: object) -> None:
                    if current():
                        self.statusBar().showMessage("Paper 模擬已保存到原帳本；研究原件與 Forward 資格維持原狀。")

                dialog.paperProduced.connect(produced)
                dialog.returnToEntryRequested.connect(
                    lambda original: timeline.select_entry(original) if current() and original is value else None
                )
            dialog.open()

        self._verify_timeline_entry(value, apply, evidence_baseline=True)

    def _verify_timeline_entry(self, entry: ResearchTimelineEntry, completed, *, evidence_baseline: bool = False) -> None:
        """同一 reader 背景重核原件；晚到或關閉回傳不改畫面。"""
        reader = (self.research_timeline_service.read_evidence_baseline
                  if evidence_baseline else self.research_timeline_service.read_original)
        self._start_original_verification(reader, (entry,), completed)

    def _start_original_verification(self, reader, arguments: tuple, completed) -> None:
        """原件回訪共用同一可取消、可收尾的背景讀取生命週期。"""
        from ui_qt.workers.task_worker import TaskWorker

        if getattr(self, "_shutdown_close_requested", False):
            return
        previous = getattr(self, "_timeline_original_worker", None)
        if previous is not None and previous.isRunning():
            previous.cancel(cooperative=True, wait=False)
        worker = TaskWorker(reader, *arguments)
        self._timeline_original_worker = worker
        workers = getattr(self, "_timeline_original_workers", None)
        if workers is None:
            workers = self._timeline_original_workers = set()
        workers.add(worker)

        def current() -> bool:
            return (not getattr(self, "_shutdown_close_requested", False)
                    and getattr(self, "_timeline_original_worker", None) is worker)

        def apply(value: object) -> None:
            if current():
                completed(value)

        def failed(message: str) -> None:
            if current():
                self.statusBar().showMessage("原版本回訪未完成；保留原畫面：" + str(message).splitlines()[0])

        def cleanup() -> None:
            workers.discard(worker)
            if getattr(self, "_timeline_original_worker", None) is worker:
                self._timeline_original_worker = None
            worker.deleteLater()

        worker.finished.connect(apply)
        worker.error.connect(failed)
        worker.native_thread_finished.connect(cleanup)
        self.statusBar().showMessage("正在重新核對所選筆記、修訂與原來源…")
        worker.start()

    def _open_timeline_original(self, value: object, *, return_route: str = "journal") -> None:
        if (type(value) is not ResearchTimelineEntry or return_route not in {"journal", "overview"}
                or (return_route == "overview" and (value.kind != "report"
                    or not isinstance(value.data_date, str) or not value.data_date.strip()
                    or not isinstance(value.source_identity, str) or not value.source_identity.strip()))):
            return
        entry = value
        timeline = self.research_timeline_view

        def apply(result: object) -> None:
            if (timeline._selected is not entry
                    or self.workspace_stack.currentWidget() is not self.workspace_widgets["research_timeline"]):
                return
            if not isinstance(result, tuple) or len(result) != 2:
                return
            note, price_state = result
            self._timeline_detail_view_state = timeline.capture_view_state()
            self._timeline_detail_entry = None
            if entry.kind == "report":
                self.stock_research_workspace.show_saved_report_snapshot(note.snapshot)
                self._select_main_workspace("stock_research")
                self._timeline_detail_entry = entry
                self.product_shell.set_detail_origin(return_route)
            elif entry.kind == "price":
                self._timeline_pending_price_entry = entry
                self._open_price_bookmark_state(price_state)
            elif entry.kind == "theme":
                self._open_theme_note_snapshot(note.snapshot_identity_sha256)

        self._verify_timeline_entry(entry, apply)

    def _return_from_timeline_detail(self) -> bool:
        """保存詳情返回前核原筆記；不以同股其他版本替代選取。"""
        entry = getattr(self, "_timeline_detail_entry", None)
        if entry is None:
            return False
        workspace = self.stock_research_workspace
        if entry.kind == "report":
            saved = workspace.saved_report_view
            snapshot = getattr(saved, "_saved_projection_snapshot", None)
            active = (workspace.content_stack.currentWidget() is workspace.general_report_page
                      and workspace.report_tabs.currentWidget() is saved
                      and snapshot is not None
                      and snapshot.canonical_json == entry.reference.snapshot.canonical_json)
        else:
            detail = workspace.price_research_view
            selection = getattr(detail, "_origin_selection", None)
            from app_module.daily_market_technical_universe_price_bookmark_v1 import DailyMarketTechnicalUniversePriceBookmarkV1
            bookmark = DailyMarketTechnicalUniversePriceBookmarkV1.from_json(entry.reference.source.bookmark_json)
            active = (workspace._is_price_research_active() and selection is not None
                      and selection.to_dict() == bookmark.selected.to_dict())
        if not active:
            self._timeline_detail_entry = None
            return False
        visible_page = workspace.content_stack.currentWidget()
        report_page = workspace.report_tabs.currentWidget()
        price_page = workspace.price_research_view
        origin_route = self.product_shell._detail_origin
        if origin_route not in {"journal", "overview"}:
            return False

        def apply(_result: object) -> None:
            if (getattr(self, "_timeline_detail_entry", None) is entry
                    and self.workspace_stack.currentWidget() is self.workspace_widgets["stock_research"]
                    and self.product_shell._detail_origin == origin_route
                    and workspace.content_stack.currentWidget() is visible_page
                    and workspace.report_tabs.currentWidget() is report_page
                    and workspace.price_research_view is price_page
                    and (entry.kind != "report" or getattr(
                        getattr(workspace.saved_report_view, "_saved_projection_snapshot", None),
                        "canonical_json", None) == entry.reference.snapshot.canonical_json)):
                view_state = getattr(self, "_timeline_detail_view_state", None)
                self.product_shell.activate_route(origin_route, preserve_view_state=True)
                if origin_route == "journal" and view_state is not None and view_state[0] is entry:
                    self.research_timeline_view.restore_view_state(view_state)
                self._timeline_detail_view_state = None
                self._timeline_detail_entry = None

        self._verify_timeline_entry(entry, apply)
        return True

    def _return_from_price_stock_research(self, selection: object) -> None:
        if getattr(self, "_shutdown_close_requested", False):
            return
        if MainWindow._return_from_timeline_detail(self):
            return
        recommendation = getattr(self, "recommendation_view", None)
        daily = getattr(recommendation, "daily_market_research_view", None)
        if daily is not None and daily.restore_price_research_origin(selection):
            recommendation.result_source_tabs.setCurrentWidget(daily)
            self._select_main_workspace("recommendation")
        else:
            self.statusBar().showMessage("原價格研究頁尚忙或來源已變動，請重新讀取原收藏；未切換其他來源。")

    def _open_workbench_industry_themes(self) -> None:
        """首頁接續現有題材頁，保留原明選來源與操作位置。"""
        view = getattr(self, "industry_theme_map_view", None)
        if view is None or getattr(self, "_shutdown_close_requested", False):
            return
        self._select_main_workspace("market_explore")
        self.market_tabs.setCurrentWidget(view)

    def _configure_product_theme_catalog(self) -> None:
        """只定位 Owner 配置或先前明選的版本目錄，不掃其他任務或正式根。"""
        from app_module.product_preferences import read_theme_catalog_root

        view = self.industry_theme_map_view
        explicit = self.application_settings.environment.get("THEME_RESEARCH_CATALOG_ROOT")
        selected: Path | None = Path(explicit).resolve() if explicit else None
        error = ""
        if selected is None:
            try:
                selected = read_theme_catalog_root(self.application_settings.runtime_state_root)
            except (OSError, ValueError) as exc:
                error = f"題材目錄偏好無法讀取；請重新明選目錄：{exc}"
        if selected is None:
            selected = _default_theme_catalog_root(Path(self.config.output_root)).resolve()
        view.configure_catalog_root(selected.resolve() if selected is not None else None)
        view.catalogRootSelected.connect(self._save_product_theme_catalog)
        if error:
            view.status_label.setText(error)

    def _save_product_theme_catalog(self, value: object) -> None:
        from app_module.product_preferences import save_theme_catalog_root

        if not isinstance(value, Path):
            return
        try:
            save_theme_catalog_root(self.application_settings.runtime_state_root, value)
        except (OSError, ValueError) as exc:
            self.statusBar().showMessage(f"本次仍可讀取題材；版本目錄偏好未保存：{exc}", 10000)

    def _open_theme_note_snapshot(self, identity_sha256: str) -> None:
        """回訪筆記須明選原manifest並核保存身份，不接受同名新版本。"""
        from PySide6.QtWidgets import QFileDialog
        view = getattr(self, "industry_theme_map_view", None)
        if view is None or view.is_busy() or getattr(self, "_shutdown_close_requested", False):
            return
        path, _ = QFileDialog.getOpenFileName(self, "核對筆記的原題材版本", "", "題材版本 (*.json)")
        if path:
            view.load_snapshot(Path(path), expected_identity_sha256=identity_sha256)
            self._select_main_workspace("market_explore")
            self.market_tabs.setCurrentWidget(view)

    def _open_theme_research_stock(self, stock_code: str) -> None:
        """題材下鑽沿既有研究context；保持原頁，不混合兩份行情。"""
        view = getattr(self, "industry_theme_map_view", None)
        snapshot = getattr(view, "snapshot", None)
        if snapshot is None or view.is_busy() or getattr(self, "_shutdown_close_requested", False):
            return
        mapped = [row for row in snapshot.mapping if row.stock_id == stock_code]
        if not mapped:
            return
        navigation = view.capture_selected_member_navigation(expected_stock_code=stock_code)
        if navigation is None or navigation.snapshot_ref is not snapshot:
            self.statusBar().showMessage("請先明選目前題材的成員；未沿用其他題材或版本。")
            return
        context = ResearchStockContextDTO(
            stock_code=stock_code, stock_name=dict(navigation.member_names).get(stock_code, ""),
            data_date=snapshot.report.data_date.isoformat(),
            source_snapshot_id=snapshot.identity_sha256, source_snapshot_hash=snapshot.identity_sha256,
            source_id="local.theme_research_snapshot", source_version=snapshot.identity_sha256,
            mapping_version=snapshot.report.mapping_snapshot_date,
            source_kind="industry_theme_snapshot", source_workspace="market_explore",
            source_label="產業與題材／自選本機研究版本",
            ml_scope_mode="current_stock_research",
        )
        self._industry_theme_navigation = navigation
        self._industry_theme_origin = context
        save_scroll = getattr(view, "save_selected_member_scroll_position", None)
        if callable(save_scroll):
            save_scroll()
        self._open_stock_research_context(context)
        self.statusBar().showMessage("已開個股研究；題材版本與一般行情各標日期，不合併資料。")

    def _open_report_source_broker(self, context: object) -> None:
        """依個股研究報告目前來源脈絡開啟對應分點研究，並保留精確返回上下文。"""
        from datetime import date

        workspace = getattr(self, "stock_research_workspace", None)
        if (
            not isinstance(context, ResearchStockContextDTO)
            or workspace is None
            or self.workspace_stack.currentWidget() is not workspace
            or workspace.content_stack.currentWidget() is not workspace.general_report_page
            or workspace.report_tabs.currentWidget() is not workspace.report_view
            or workspace.report_view.context != context
        ):
            self.statusBar().showMessage("個股研究來源已改變，未開啟分點。", 6000)
            return
        if context.source_kind == "industry_theme_snapshot":
            self._open_theme_stock_broker(context)
            return
        allowed_kinds = {
            "explicit_latest_stock_research",
            "portfolio",
            "manual",
            "paper_portfolio_snapshot",
            "watchlist",
            "watchlist_current_stock_research",
            "watchlist_latest_request",
            "daily_market_research_snapshot",
        }
        eligible = context.source_kind in allowed_kinds or (
            context.source_kind == "recommendation_result"
            and context.source_workspace == "portfolio"
        )
        if not eligible:
            self.statusBar().showMessage("此研究來源未授權直接切換至分點研究。", 6000)
            return
        raw_date = str(context.data_date or "").strip()
        if not raw_date and context.result_id:
            self.statusBar().showMessage("已鎖定歷史版本未提供有效資料日，不以最新分點替代。", 6000)
            return
        if raw_date:
            try:
                if date.fromisoformat(raw_date).isoformat() != raw_date:
                    raise ValueError("invalid date")
            except ValueError:
                self.statusBar().showMessage("研究來源資料日格式無效，未開啟分點。", 6000)
                return
        self.open_branch_research(context.stock_code, raw_date or None)

    def _open_theme_stock_broker(self, context: object) -> None:
        """保留題材快照身分及資料日，避免用現況分點代替歷史來源。"""
        workspace = self.stock_research_workspace
        if (not isinstance(context, ResearchStockContextDTO)
                or self.workspace_stack.currentWidget() is not workspace
                or workspace.content_stack.currentWidget() is not workspace.general_report_page
                or workspace.report_tabs.currentWidget() is not workspace.report_view
                or workspace.report_view.context != context):
            self.statusBar().showMessage("個股研究來源已改變，未開啟分點。", 6000)
            return
        state = self._current_theme_member_navigation(context)
        if (state is None or context.stock_code not in state[0].member_stock_codes
                or context.data_date != state[0].source_data_date):
            self.statusBar().showMessage("原題材版本、日期或選取無法核驗，未改用最新資料。", 6000)
            return
        self.open_branch_research(context.stock_code, context.data_date)

    def _current_theme_member_navigation(
        self, context: ResearchStockContextDTO,
    ) -> tuple[ThemeMemberNavigation, ThemeMemberNavigation] | None:
        """只接受原題材版本、篩選與原選列仍未變的成員集合。"""
        view = getattr(self, "industry_theme_map_view", None)
        navigation = getattr(self, "_industry_theme_navigation", None)
        if (getattr(self, "_shutdown_close_requested", False)
                or context != getattr(self, "_industry_theme_origin", None)
                or not isinstance(navigation, ThemeMemberNavigation)
                or view is None or view.is_busy()):
            return None
        current = view.capture_selected_member_navigation()
        if current is None or not navigation.matches(current):
            return None
        return navigation, current

    def _resolve_theme_member_stock(
        self, context: ResearchStockContextDTO, stock_code: str,
    ) -> ResearchStockContextDTO | None:
        """同題材換股只替換代碼／名稱，來源頁保留最初選列。"""
        workspace = getattr(self, "stock_research_workspace", None)
        if (workspace is None or workspace.report_view.context != context
                or self.workspace_stack.currentWidget() is not self.workspace_widgets["stock_research"]
                or workspace.content_stack.currentWidget() is not workspace.general_report_page):
            return None
        state = self._current_theme_member_navigation(context)
        if state is None:
            return None
        navigation, current = state
        resolved = navigation.resolve_context(context, stock_code, current)
        if resolved is None:
            return None
        self._industry_theme_origin = resolved
        return resolved

    def _refresh_stock_lookup_watchlist(self, *, force: bool = True) -> None:
        landing = getattr(self, "stock_lookup_landing", None)
        if landing is None or not hasattr(landing, "set_watchlist_entries"):
            return
        if not force and not getattr(self, "_stock_lookup_watchlist_dirty", True):
            return
        sync_rail = getattr(self, "_sync_stock_research_quick_switch", None)
        service = getattr(self, "watchlist_service", None)
        if service is None or not callable(getattr(service, "get_stocks", None)):
            landing.set_watchlist_entries(())
            if callable(sync_rail):
                sync_rail()
            self._stock_lookup_watchlist_dirty = False
            return
        try:
            entries = service.get_stocks()
        except Exception as exc:
            landing.set_watchlist_entries(
                (),
                error_message=str(exc).splitlines()[0] if str(exc) else type(exc).__name__,
            )
            self._stock_lookup_watchlist_dirty = True
            if callable(sync_rail):
                sync_rail()
            return
        directory = getattr(getattr(self, "product_shell", None), "_stock_directory_entries", ())
        known_names: dict[str, set[str]] = {}
        for entry in directory:
            code = str(getattr(entry, "code", "") or "").strip()
            name = str(getattr(entry, "name", "") or "").strip()
            if code and name and name != code:
                known_names.setdefault(code, set()).add(name)
        for code, name, _date in getattr(landing, "_recent_entries", ()):
            if code and name and name != code:
                known_names.setdefault(code, set()).add(name)
        projected = []
        for entry in entries or ():
            if not isinstance(entry, dict):
                projected.append(entry)
                continue
            code = str(entry.get("stock_code") or entry.get("code") or "").strip()
            name = str(entry.get("stock_name") or entry.get("name") or "").strip()
            candidates = known_names.get(code, set())
            if (not name or name == code or name.casefold() in {"none", "nan"}) and len(candidates) == 1:
                entry = {**entry, "stock_name": next(iter(candidates))}
            projected.append(entry)
        landing.set_watchlist_entries(projected)
        self._stock_lookup_watchlist_dirty = False
        if callable(sync_rail):
            sync_rail()

    def _sync_stock_research_quick_switch(self) -> None:
        workspace = getattr(self, "stock_research_workspace", None)
        landing = getattr(self, "stock_lookup_landing", None)
        if workspace is None or landing is None or not hasattr(workspace, "set_quick_switch_entries"):
            return
        workspace.set_quick_switch_entries(
            getattr(landing, "_recent_entries", ()),
            getattr(landing, "_watchlist_entries", ()),
        )

    def _on_realtime_watchlist_changed(self, group_id: str) -> None:
        watchlist_view = getattr(self, "watchlist_view", None)
        if watchlist_view is not None and hasattr(watchlist_view, "refresh_from_external"):
            watchlist_view.refresh_from_external(group_id)
        self._stock_lookup_watchlist_dirty = True
        self._refresh_stock_lookup_watchlist(force=True)

    def _cancel_pending_realtime_stock_sync(self) -> None:
        timer = getattr(self, "_realtime_stock_sync_timer", None)
        if timer is not None and timer.isActive():
            timer.stop()
        self._pending_realtime_stock_code = ""

    def _flush_pending_realtime_stock_sync(self) -> None:
        code = str(getattr(self, "_pending_realtime_stock_code", "") or "").strip()
        self._pending_realtime_stock_code = ""
        if not code or getattr(self, "_shutdown_close_requested", False):
            return
        view = getattr(self, "realtime_market_view", None)
        stack = getattr(self, "workspace_stack", None)
        workspace = getattr(self, "stock_research_workspace", None)
        if view is None or stack is None or workspace is None or stack.currentWidget() is not workspace:
            return
        context = workspace.report_view.context
        if (
            workspace.content_stack.currentWidget() is workspace.general_report_page
            and workspace.report_tabs.currentWidget() is workspace.report_view
            and context is not None
            and context.source_kind in {"explicit_latest_stock_research", "watchlist_current_stock_research"}
            and context.stock_code == code
        ):
            view.show_stock(code)

    def _sync_realtime_market(self, *_args: object) -> None:
        """目前頁面共用一個行情服務，離頁時停止訂閱；實機切進個股頁採 80ms 延遲掛載避免切頁卡頓。"""
        view = getattr(self, "realtime_market_view", None)
        stack = getattr(self, "workspace_stack", None)
        workspaces = getattr(self, "workspace_widgets", {})
        if view is None or stack is None:
            return
        cancel_fn = getattr(self, "_cancel_pending_realtime_stock_sync", None)
        if getattr(self, "_shutdown_close_requested", False):
            if callable(cancel_fn):
                cancel_fn()
            view.pause()
            return
        current = stack.currentWidget()
        if current is workspaces.get("realtime_market"):
            if callable(cancel_fn):
                cancel_fn()
            view.show_watchlist()
            return
        workspace = getattr(self, "stock_research_workspace", None)
        if workspace is not None and current is workspace:
            context = workspace.report_view.context
            if (workspace.content_stack.currentWidget() is workspace.general_report_page
                    and workspace.report_tabs.currentWidget() is workspace.report_view
                    and context is not None
                    and context.source_kind in {"explicit_latest_stock_research", "watchlist_current_stock_research"}
                    and context.stock_code):
                if isinstance(self, QMainWindow):
                    view.prepare_stock(context.stock_code)
                    self._pending_realtime_stock_code = context.stock_code
                    timer = getattr(self, "_realtime_stock_sync_timer", None)
                    if timer is None:
                        timer = QTimer(self)
                        timer.setSingleShot(True)
                        timer.timeout.connect(self._flush_pending_realtime_stock_sync)
                        self._realtime_stock_sync_timer = timer
                    timer.start(80)
                else:
                    view.show_stock(context.stock_code)
                return
        if callable(cancel_fn):
            cancel_fn()
        view.pause()

    def _offer_personal_h20_product(self, report: object) -> None:
        """一般報告不自動複製大型保存來源；明選 H20 保存來源仍依原契約核驗。"""
        workspace = getattr(self, "stock_research_workspace", None)
        view = getattr(workspace, "report_view", None)
        context = getattr(view, "_loaded_request_context", None)
        if getattr(context, "source_kind", None) in {
            "personal_h20_research_bookmark", "personal_h20_saved_cohort",
        }:
            self._load_personal_h20_product(report)
        elif view is not None and getattr(view, "_loaded_report", None) is report:
            view.personal_h20_label.setText("個人 H20 模型：尚未核驗；可按下方按鈕讀取保存預測。")

    def _record_stock_lookup_recent_report(self, report: object) -> None:
        code = str(getattr(report, "stock_code", "") or "").strip()
        if not code:
            return
        name = str(getattr(report, "stock_name", "") or "").strip()
        points = getattr(report, "price_points", ()) or ()
        data_date = (
            str(getattr(points[-1], "data_date", "") or "").strip()
            if points
            else ""
        )
        store = getattr(self, "research_session_store", None)
        if store is not None:
            getter = getattr(store, "get_snapshot", None)
            snap = getter() if callable(getter) else getattr(store, "_snapshot", None)
            current_context = getattr(snap, "stock_context", None)
            if snap is None or snap.active_symbol != code or current_context is None:
                store.set_stock_context(
                    ResearchStockContextDTO(
                        stock_code=code,
                        stock_name=name,
                        data_date=data_date or str(getattr(report, "as_of", "") or ""),
                    ),
                    source="stock_workspace",
                )
            elif not current_context.stock_name and name:
                store.set_stock_context(dataclass_replace(current_context, stock_name=name), source="stock_workspace")
        landing = getattr(self, "stock_lookup_landing", None)
        if landing is None or not hasattr(landing, "record_recent_query"):
            return
        context = self.stock_research_workspace.report_view.loaded_request_context
        if context is None or context.source_kind != "explicit_latest_stock_research":
            return
        landing.record_recent_query(code, name, data_date=data_date)
        sync_qs = getattr(self, "_sync_stock_research_quick_switch", None)
        if callable(sync_qs):
            sync_qs()

    def _open_stock_research_context(self, value: object) -> None:
        self._historical_research_return = None
        self._timeline_pending_price_entry = None
        self._timeline_detail_entry = None
        """接收保存結果／觀察清單的下鑽 context 並開啟單股研究頁。"""

        context = self._coerce_stock_research_context(value)
        if context is None or not context.stock_code:
            return
        self._daily_market_cohort_origin = (
            context
            if context.source_kind == "daily_market_research_snapshot"
            and context.source_workspace == "market_explore"
            else None
        )
        if context.source_kind == "paper_portfolio_snapshot" and context.source_workspace == "portfolio":
            portfolio_view = getattr(self, "portfolio_view", None)
            capture_state = getattr(portfolio_view, "capture_origin_state", None)
            self._paper_stock_research_origin = (
                context,
                capture_state() if callable(capture_state) else None,
            )
        else:
            self._paper_stock_research_origin = None
        store = getattr(self, "research_session_store", None)
        if store is not None:
            setter = getattr(store, "set_stock_context", None)
            if callable(setter):
                setter(context, source="stock_drilldown")
            else:
                # 與測試替身／舊 host 相容；正式 store 會走 set_stock_context。
                from app_module.research_session import StockResearchContextChanged

                dispatch = getattr(store, "dispatch", None)
                if callable(dispatch):
                    dispatch(
                        StockResearchContextChanged(
                            context=context,
                            stock_code=context.stock_code,
                            stock_name=context.stock_name,
                            decision_date=context.decision_date,
                            data_date=context.data_date,
                            result_id=context.result_id,
                            identity_status=context.identity_status,
                            source_snapshot_id=context.source_snapshot_id,
                            source_snapshot_hash=context.source_snapshot_hash,
                            profile_id=context.profile_id,
                            profile_version=context.profile_version,
                            source_id=context.source_id,
                            source_version=context.source_version,
                            mapping_source_id=context.mapping_source_id,
                            mapping_version=context.mapping_version,
                            mapping_observed_date=context.mapping_observed_date,
                            source_kind=context.source_kind,
                            source_label=context.source_label,
                            source_workspace=context.source_workspace,
                            ml_scope_mode=context.ml_scope_mode,
                            rank_context=context.rank_context,
                            source="stock_drilldown",
                        )
                    )
        report_service = getattr(self, "stock_research_report_service", None)
        if report_service is None:
            # 與舊 host／最小測試替身相容；正式 MainWindow 會走共用報告入口。
            legacy_route = getattr(self, "show_smart_money_flow_for_stock", None)
            if callable(legacy_route):
                legacy_route(context.stock_code)
            return

        workspace = getattr(self, "stock_research_workspace", None)
        if workspace is None:
            return
        workspace.set_context(
            context,
            stock_codes=self._stock_codes_for_research_context(context),
        )
        self._select_main_workspace("stock_research")

    def _mount_technical_official_research(self, recommendation) -> None:
        """官方對照使用獨立來源分頁，未指定來源不自動讀取或建立。"""
        from ui_qt.views.daily_market_technical_official_disposition_view import (
            DailyMarketTechnicalOfficialDispositionView,
        )
        view = DailyMarketTechnicalOfficialDispositionView(
            getattr(self.config, "technical_official_disposition_read_root", None),
            parent=recommendation,
        )
        self.technical_official_research_view = view
        recommendation.result_source_tabs.addTab(view, "官方市場／處置研究")
        view.bookmark_button.setText("收藏原研究")
        view.bookmarkPrepared.connect(self._save_technical_official_bookmark)
        view.comparisonReady.connect(self._show_technical_official_comparison)
        from ui_qt.views.daily_market_technical_official_disposition_ma_view import (
            DailyMarketTechnicalOfficialDispositionMaView,
        )
        ma_view = DailyMarketTechnicalOfficialDispositionMaView(
            getattr(self.config, "technical_official_disposition_read_root", None),
            parent=recommendation,
        )
        self.technical_official_ma_research_view = ma_view
        recommendation.result_source_tabs.addTab(ma_view, "四均線／官方對照研究")
        ma_view.bookmarkPrepared.connect(self._save_technical_official_bookmark)
        from ui_qt.views.daily_market_technical_official_disposition_revenue_view import (
            DailyMarketTechnicalOfficialDispositionRevenueView,
            DailyRevenueSourceConfigV2,
        )
        from data_module.recommendation_current_fundamental_provider import RecommendationCurrentFundamentalProvider
        from data_module.official_trading_calendar import OfficialTradingCalendar
        calendar_db = Path(self.config.db_file)
        calendar_cache_path = self.config.official_calendar_cache_path

        def owner_calendar_factory() -> OfficialTradingCalendar:
            return OfficialTradingCalendar(db_path=calendar_db, calendar_cache_path=calendar_cache_path)

        provider = getattr(getattr(getattr(self, "recommendation_service", None), "recommendation_input_preparer", None), "current_fundamental_provider", None)
        daily_reader = getattr(self, "daily_monthly_revenue_research_reader", None)
        daily_factory = getattr(self, "daily_monthly_revenue_research_reader_factory", None)
        daily_config = None
        if type(provider) is RecommendationCurrentFundamentalProvider and (daily_reader is not None or daily_factory is not None):
            from app_module.daily_market_technical_official_disposition_revenue_archived_storage_v3 import read_archived_revenue_binding_source_roots_v3
            frozen_binding_environment = dict(self.application_settings.environment)
            def source_roots_for_archived_research() -> tuple[Path, ...]:
                for path_key, hash_key in (
                    ("MONTHLY_REVENUE_COHORT_BINDING_PATH", "MONTHLY_REVENUE_COHORT_BINDING_SHA256"),
                    ("MONTHLY_REVENUE_SERIES_BINDING_PATH", "MONTHLY_REVENUE_SERIES_BINDING_SHA256"),
                ):
                    if path_key in frozen_binding_environment or hash_key in frozen_binding_environment:
                        if path_key not in frozen_binding_environment or hash_key not in frozen_binding_environment:
                            raise ValueError("月營收來源目錄需要完整固定 binding 與外部 SHA")
                        return read_archived_revenue_binding_source_roots_v3(
                            Path(frozen_binding_environment[path_key]),
                            expected_binding_sha256=frozen_binding_environment[hash_key],
                        )
                raise ValueError("月營收來源目錄沒有明示固定 binding")
            daily_config = DailyRevenueSourceConfigV2(
                provider=provider, protected_roots=(Path(self.config.data_root), Path(self.config.output_root)), reader=daily_reader,
                reader_factory=daily_factory, exact_reader_factory=getattr(self, "daily_monthly_revenue_research_exact_reader_factory", None),
                use_archived_sources=True, source_roots_provider=source_roots_for_archived_research,
                formal_monthly_quality_database=Path(self.config.db_file),
                owner_calendar_factory=owner_calendar_factory,
            )
        revenue_view = DailyMarketTechnicalOfficialDispositionRevenueView(
            getattr(self.config, "technical_official_disposition_read_root", None),
            parent=recommendation, daily_source_config_v2=daily_config,
            formal_monthly_quality_database=Path(self.config.db_file),
            owner_calendar_factory=owner_calendar_factory,
        )
        self.technical_official_revenue_research_view = revenue_view
        recommendation.result_source_tabs.addTab(revenue_view, "均線／月營收／官方對照研究")
        revenue_view.bookmarkPrepared.connect(self._save_technical_official_bookmark)
        revenue_view.stockResearchRequested.connect(self._open_revenue_stock_research)
        from ui_qt.views.daily_market_technical_official_disposition_composite_view import (
            DailyMarketTechnicalOfficialDispositionCompositeView,
        )
        composite_view = DailyMarketTechnicalOfficialDispositionCompositeView(
            getattr(self.config, "technical_official_disposition_read_root", None),
            parent=recommendation,
        )
        self.technical_official_composite_research_view = composite_view
        recommendation.result_source_tabs.addTab(composite_view, "官方市場與技術條件研究")
        composite_view.bookmarkPrepared.connect(self._save_composite_research_bookmark)
        from ui_qt.views.daily_market_technical_official_disposition_composite_view_v2 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewV2,
        )
        composite_price_view = DailyMarketTechnicalOfficialDispositionCompositeViewV2(
            getattr(self.config, "technical_official_disposition_read_root", None),
            parent=recommendation,
        )
        self.technical_official_composite_price_research_view = composite_price_view
        recommendation.result_source_tabs.addTab(composite_price_view, "官方條件與價格研究")
        composite_price_view.bookmarkPrepared.connect(self._save_composite_research_bookmark)
        composite_price_view.stockResearchRequested.connect(self._open_composite_price_stock_research)

    def _open_composite_price_stock_research(self, value: object) -> None:
        """由同一已核選股列開一般個股研究；行情與來源事實保持分離。"""
        from app_module.daily_market_technical_official_disposition_composite_bookmark_v2 import (
            DailyMarketTechnicalOfficialDispositionCompositeSelectionV2,
        )

        view = getattr(self, "technical_official_composite_price_research_view", None)
        if (getattr(self, "_shutdown_close_requested", False)
                or type(value) is not DailyMarketTechnicalOfficialDispositionCompositeSelectionV2
                or view is None or view.create_stock_research_origin() != value):
            return
        version = view.screener_workflow_snapshot().result_version
        date_label = (version.decision_date if version is not None else None) or "未知"
        context = ResearchStockContextDTO(
            stock_code=value.stock_code,
            result_id=value.selection_identity_sha256,
            source_snapshot_id=value.query_identity_sha256,
            source_snapshot_hash=value.selection_identity_sha256,
            source_id="official_price.saved_selection",
            source_kind="official_price_saved_selection",
            source_label=f"股價條件選股決策日 {date_label}；個股行情另讀，來源可得時間未知",
            source_workspace="recommendation",
            ml_scope_mode="current_stock_research",
        )
        self._official_price_research_origin = (context, value)
        self._open_stock_research_context(context)

    def _return_to_composite_price_stock_research(self, context: ResearchStockContextDTO) -> bool:
        origin = getattr(self, "_official_price_research_origin", None)
        view = getattr(self, "technical_official_composite_price_research_view", None)
        if (origin is None or origin[0] != context or view is None
                or not view.restore_stock_research_origin(origin[1])):
            self.statusBar().showMessage("原股價條件來源、查詢或選取已改變；未以同股其他結果替代。")
            return False
        self._select_main_workspace("recommendation")
        tabs = self.recommendation_view.result_source_tabs
        with QSignalBlocker(tabs):
            tabs.setCurrentWidget(view)
        return True

    def _open_revenue_stock_research(self, value: object) -> None:
        """由明選的月營收原結果開一般個股報告；不搬入財務值或行情。"""
        from ui_qt.views.revenue_stock_research_origin import RevenueStockResearchOrigin

        view = getattr(self, "technical_official_revenue_research_view", None)
        if (getattr(self, "_shutdown_close_requested", False)
                or type(value) is not RevenueStockResearchOrigin or view is None
                or view.create_stock_research_origin() != value):
            return
        decision_date = view.stock_research_origin_decision_date(value) or "未知"
        context = ResearchStockContextDTO(
            stock_code=value.stock_code,
            result_id=value.origin_sha256,
            source_snapshot_id=value.query_identity_sha256,
            source_snapshot_hash=value.origin_sha256,
            source_id="official_monthly_revenue.saved_selection",
            source_kind="official_revenue_saved_selection",
            source_label=f"月營收選股決策日 {decision_date}；個股行情另讀，來源可得時間未知",
            source_workspace="recommendation",
            ml_scope_mode="current_stock_research",
        )
        self._official_revenue_research_origin = (context, value)
        self._open_stock_research_context(context)

    def _return_to_revenue_stock_research(self, context: ResearchStockContextDTO) -> bool:
        """只返回仍保持同一已核查詢、頁面及列的營收檢視。"""
        origin = getattr(self, "_official_revenue_research_origin", None)
        view = getattr(self, "technical_official_revenue_research_view", None)
        if (origin is None or origin[0] != context or view is None
                or not view.restore_stock_research_origin(origin[1])):
            self.statusBar().showMessage("原月營收來源、查詢或選取已改變；未以同股其他結果替代。")
            return False
        self._select_main_workspace("recommendation")
        tabs = self.recommendation_view.result_source_tabs
        with QSignalBlocker(tabs):
            tabs.setCurrentWidget(view)
        return True

    def _show_technical_official_comparison(self, value: object) -> None:
        """並列同來源已核事實，保留原結果頁與各股獨立捲動。"""
        from PySide6.QtWidgets import QDialog, QGroupBox, QScrollArea, QTextEdit
        from ui_qt.views.daily_market_technical_official_disposition_view import (
            DailyMarketTechnicalOfficialDispositionComparisonV1,
            format_technical_official_research_row_v1,
        )
        if type(value) is not DailyMarketTechnicalOfficialDispositionComparisonV1:
            return
        view = getattr(self, "technical_official_research_view", None)
        result = getattr(view, "current_result", None)
        if result is None or result.query.query_identity_sha256 != value.query_identity_sha256:
            return
        if getattr(self, "_shutdown_close_requested", False):
            return
        previous = getattr(self, "_technical_official_comparison_dialog", None)
        if previous is not None:
            previous.close()
        dialog = QDialog(self)
        dialog.setWindowTitle("原研究股票比較")
        layout = QVBoxLayout(dialog)
        hint = QLabel("比較沿用同一份已核來源與條件；未知資料保持未知，不產生推薦或買賣指令。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        columns = QWidget()
        column_layout = QHBoxLayout(columns)
        for selection in value.items:
            group = QGroupBox(selection.stock_code)
            group.setMinimumWidth(220)
            content = QVBoxLayout(group)
            facts = QTextEdit()
            facts.setReadOnly(True)
            facts.setPlainText(format_technical_official_research_row_v1(selection.row))
            content.addWidget(facts)
            column_layout.addWidget(group)
        scroll.setWidget(columns)
        layout.addWidget(scroll, 1)
        close = QPushButton("關閉比較，返回原研究")
        close.clicked.connect(dialog.close)
        layout.addWidget(close)
        dialog.resize(1100, 700)
        self._technical_official_comparison_dialog = dialog
        dialog.show()

    def _save_technical_official_bookmark(self, value: object) -> None:
        """保存原查詢收藏；成功後刷新觀察清單，不產生最新研究。"""
        from app_module.daily_market_technical_official_disposition_bookmark_v1 import (
            DailyMarketTechnicalOfficialDispositionBookmarkV1,
        )
        from ui_qt.workers.task_worker import TaskWorker
        from app_module.daily_market_technical_official_disposition_ma_bookmark_v1 import (
            DailyMarketTechnicalOfficialDispositionMaBookmarkV1,
        )
        from app_module.daily_market_technical_official_disposition_revenue_bookmark_v1 import (
            DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
        )
        from app_module.daily_market_technical_official_disposition_revenue_bookmark_v2 import DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2
        from app_module.daily_market_technical_official_disposition_revenue_archived_bookmark_v3 import DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3
        if type(value) not in (
            DailyMarketTechnicalOfficialDispositionBookmarkV1,
            DailyMarketTechnicalOfficialDispositionMaBookmarkV1,
            DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
            DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
            DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
        ):
            return
        service = getattr(self, "watchlist_service", None)
        if service is None or getattr(self, "_shutdown_close_requested", False):
            return
        view = (
            self.technical_official_revenue_research_view
            if type(value) in (DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2, DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3)
            else
            self.technical_official_ma_research_view
            if type(value) is DailyMarketTechnicalOfficialDispositionMaBookmarkV1
            else self.technical_official_research_view
        )
        worker = TaskWorker(service.add_research_bookmark, value)
        workers = getattr(self, "_technical_official_bookmark_workers", None)
        if workers is None:
            workers = set()
            self._technical_official_bookmark_workers = workers
        workers.add(worker)
        view.bookmark_button.setEnabled(False)
        def completed(result: object) -> None:
            if getattr(self, "_shutdown_close_requested", False):
                return
            view.bookmark_button.setEnabled(True)
            message = f"股票 {value.stock_code} 的原研究收藏：{getattr(result, 'message', '收藏結果未提供')}"
            view.status_label.setText(message)
            self.statusBar().showMessage(message)
            watchlist = getattr(self, "watchlist_view", None)
            refresh = getattr(watchlist, "_load_watchlist", None)
            if callable(refresh):
                refresh()
        worker.finished.connect(completed)
        def failed(message: str) -> None:
            if getattr(self, "_shutdown_close_requested", False):
                return
            view.status_label.setText(f"收藏失敗：{message}")
            self.statusBar().showMessage(f"收藏失敗：{message}")
        def native_finished() -> None:
            if not getattr(self, "_shutdown_close_requested", False):
                view.bookmark_button.setEnabled(True)
        worker.error.connect(failed)
        worker.native_thread_finished.connect(native_finished)
        worker.native_thread_finished.connect(lambda: workers.discard(worker))
        worker.native_thread_finished.connect(worker.deleteLater)
        # 本視窗強引用保留到原生終態；全域registry供Main關閉gate核對。
        worker.start()

    def _connect_daily_market_cohort_view(self, recommendation, market_tabs) -> None:
        """盤勢讀名單的同一 verified snapshot，不另啟日期不同的計算。"""

        daily = recommendation.daily_market_research_view

        def open_list() -> None:
            daily.research_sections.setCurrentWidget(daily.snapshot_page)
            self._select_main_workspace("recommendation")
            recommendation.result_source_tabs.setCurrentWidget(daily)
            workspace = getattr(self, "unified_screener_workspace", None)
            if workspace is not None:
                workspace.select_widget(daily.snapshot_page)

        # 原大盤／強弱頁保留自己的全市場來源；研究模式只接同一個
        # verified source view，不在切頁時呼叫 producer 或另建母體。
        shared_consumers = []
        for index in range(market_tabs.count()):
            consumer = market_tabs.widget(index)
            bind_source = getattr(consumer, "set_shared_research_source", None)
            if callable(bind_source):
                bind_source(daily)
                shared_consumers.append(consumer)
        self.shared_market_consumers = tuple(shared_consumers)

        cohort_view = DailyMarketCohortView(daily, open_list, parent=self)
        cohort_view.stockResearchRequested.connect(self._open_stock_research_context)
        self.daily_market_cohort_view = cohort_view
        market_tabs.addTab(cohort_view, COHORT_PAGE_LABEL)
        market_tabs.currentChanged.connect(
            lambda index: cohort_view.on_first_open()
            if market_tabs.widget(index) is cohort_view else None
        )

    def _connect_research_bookmark_routes(self, recommendation, watchlist) -> None:
        """收藏通知只刷新觀察清單；最新研究必須由使用者另行要求。"""

        daily = recommendation.daily_market_research_view
        daily.bookmarkSaved.connect(lambda *_args: watchlist._load_watchlist())
        watchlist.latestResearchRequested.connect(self._open_latest_bookmark_research)
        watchlist.technicalBookmarkStateReady.connect(self._open_technical_bookmark_state)
        watchlist.technicalPriceBookmarkStateReady.connect(self._open_price_bookmark_state)
        watchlist.technicalOfficialBookmarkReady.connect(self._open_technical_official_bookmark)
        watchlist.technicalOfficialMaBookmarkReady.connect(self._open_technical_official_ma_bookmark)
        watchlist.technicalOfficialRevenueBookmarkReady.connect(self._open_technical_official_revenue_bookmark)
        # 僅在 Watchlist 完成專屬 typed decode 後接收；不使用舊 decoder。
        composite_ready = getattr(watchlist, "technicalCompositeBookmarkReady", None)
        if callable(getattr(composite_ready, "connect", None)):
            composite_ready.connect(self._open_composite_research_bookmark)

    def _save_composite_research_bookmark(self, value: object) -> None:
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
        )
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
        )
        from ui_qt.workers.task_worker import TaskWorker
        if type(value) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
            writer_name = "add_composite_research_bookmark_v2"
            reader_name = "read_composite_research_bookmark_v2"
            view_name = "technical_official_composite_price_research_view"
        elif type(value) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1:
            writer_name = "add_composite_research_bookmark"
            reader_name = "read_composite_research_bookmark"
            view_name = "technical_official_composite_research_view"
        else:
            return
        service = getattr(self, "watchlist_service", None)
        watchlist = getattr(self, "watchlist_view", None)
        writer = getattr(service, writer_name, None)
        reader = getattr(service, reader_name, None)
        signal = getattr(watchlist, "technicalCompositeBookmarkReady", None)
        view = getattr(self, view_name, None)
        if (not callable(writer) or not callable(reader)
                or not callable(getattr(signal, "connect", None))
                or view is None or getattr(self, "_shutdown_close_requested", False)):
            if view is not None:
                view.status_label.setText("複合收藏未保存：Watchlist typed storage／decode 路由未就緒。")
            return
        worker = TaskWorker(writer, value)
        workers = getattr(self, "_technical_official_bookmark_workers", None)
        if workers is None:
            workers = set()
            self._technical_official_bookmark_workers = workers
        workers.add(worker)
        view.bookmark_button.setEnabled(False)
        def completed(result: object) -> None:
            if getattr(self, "_shutdown_close_requested", False):
                return
            view.bookmark_button.setEnabled(True)
            message = getattr(result, "message", "複合收藏結果未提供")
            view.status_label.setText(f"複合研究收藏：{message}")
            refresh = getattr(watchlist, "_load_watchlist", None)
            if callable(refresh):
                refresh()
        def failed(message: str) -> None:
            if not getattr(self, "_shutdown_close_requested", False):
                view.status_label.setText(f"複合收藏失敗：{message}")
        def native_finished() -> None:
            if not getattr(self, "_shutdown_close_requested", False):
                view.bookmark_button.setEnabled(True)
        worker.finished.connect(completed)
        worker.error.connect(failed)
        worker.native_thread_finished.connect(native_finished)
        worker.native_thread_finished.connect(lambda: workers.discard(worker))
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _open_composite_research_bookmark(self, value: object) -> None:
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
        )
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
        )
        if type(value) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
            view_name = "technical_official_composite_price_research_view"
        elif type(value) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1:
            view_name = "technical_official_composite_research_view"
        else:
            return
        view = getattr(self, view_name, None)
        if view is None or getattr(self, "_shutdown_close_requested", False):
            return
        if not view.restore_bookmark(value):
            return
        recommendation = getattr(self, "workspace_widgets", {}).get("recommendation")
        tabs = getattr(recommendation, "result_source_tabs", None)
        if tabs is not None:
            tabs.setCurrentWidget(view)
        self._select_main_workspace("recommendation")

    def _open_technical_official_revenue_bookmark(self, value: object) -> None:
        """沿原月營收收藏核驗，保留來源、篩選與原結果頁。"""
        from app_module.daily_market_technical_official_disposition_revenue_bookmark_v1 import (
            DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
        )
        from app_module.daily_market_technical_official_disposition_revenue_bookmark_v2 import DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2
        from app_module.daily_market_technical_official_disposition_revenue_archived_bookmark_v3 import DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3
        if (type(value) not in (DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2, DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3)
                or getattr(self, "_shutdown_close_requested", False)):
            return
        view = getattr(self, "technical_official_revenue_research_view", None)
        if view is None:
            return
        if isinstance(value, (DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2, DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3)):
            service = getattr(self, "watchlist_service", None)
            if service is None:
                return
            try:
                saved = service.get_research_bookmark(value.bookmark_id)
                if not isinstance(saved, (DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2, DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3)) or type(saved) is not type(value) or saved.to_dict() != value.to_dict():
                    raise ValueError("每日月營收收藏與實際保存內容不符")
            except (TypeError, ValueError) as exc:
                self.statusBar().showMessage(f"每日月營收收藏無法核驗：{exc}")
                return
        if not view.restore_bookmark(value):
            self.statusBar().showMessage("月營收研究頁尚忙；原研究保留，請稍後重開收藏。")
            return
        self._select_main_workspace("recommendation")
        self.recommendation_view.result_source_tabs.setCurrentWidget(view)

    def _open_technical_official_ma_bookmark(self, value: object) -> None:
        """專用 MA 頁一次核驗原收藏，保留同源查詢與跨頁比較。"""
        from app_module.daily_market_technical_official_disposition_ma_bookmark_v1 import (
            DailyMarketTechnicalOfficialDispositionMaBookmarkV1,
        )
        if (type(value) is not DailyMarketTechnicalOfficialDispositionMaBookmarkV1
                or getattr(self, "_shutdown_close_requested", False)):
            return
        view = getattr(self, "technical_official_ma_research_view", None)
        if view is None:
            return
        if not view.restore_bookmark(value):
            self.statusBar().showMessage("四均線研究頁尚忙；原研究保留，請稍後重開收藏。")
            return
        self._select_main_workspace("recommendation")
        self.recommendation_view.result_source_tabs.setCurrentWidget(view)

    def _open_price_bookmark_state(self, value: object) -> None:
        """交接同次收藏核驗的價格頁，不再重開第二遍來源。"""
        from app_module.daily_market_technical_universe_price_bookmark_v1 import (
            DailyMarketTechnicalUniversePriceBookmarkStateV1,
        )
        if (type(value) is not DailyMarketTechnicalUniversePriceBookmarkStateV1
                or getattr(self, "_shutdown_close_requested", False)):
            return
        recommendation = getattr(self, "recommendation_view", None)
        daily = getattr(recommendation, "daily_market_research_view", None)
        view = getattr(daily, "technical_price_view", None)
        if view is None or getattr(daily, "_shutting_down", True):
            return
        if not view.restore_bookmark_state(value):
            self.statusBar().showMessage("價格研究頁尚忙或來源不符；原表格保留，請稍後重新核驗收藏。")
            return
        self._select_main_workspace("recommendation")
        recommendation.result_source_tabs.setCurrentWidget(daily)
        if not view.open_selected_stock():
            self.statusBar().showMessage("已還原原價格研究；請選取原股票再開同源個股，未改讀一般價庫。")

    def _open_technical_official_bookmark(self, value: object) -> None:
        """原query fresh重開，不轉成一般報告或最新來源。"""
        from app_module.daily_market_technical_official_disposition_bookmark_v1 import (
            DailyMarketTechnicalOfficialDispositionBookmarkV1,
        )
        if type(value) is not DailyMarketTechnicalOfficialDispositionBookmarkV1:
            return
        if getattr(self, "_shutdown_close_requested", False):
            return
        view = getattr(self, "technical_official_research_view", None)
        if view is None:
            return
        view.restore_bookmark(value)
        self._select_main_workspace("recommendation")
        self.recommendation_view.result_source_tabs.setCurrentWidget(view)

    def _open_technical_bookmark_state(self, value: object) -> None:
        """還原觀察清單嚴格讀回的原技術研究收藏。"""
        from app_module.daily_market_technical_universe_v4_bookmark import (
            DailyMarketTechnicalUniverseV4BookmarkState,
        )
        if not isinstance(value, DailyMarketTechnicalUniverseV4BookmarkState):
            return
        recommendation = getattr(self, "recommendation_view", None)
        daily = getattr(recommendation, "daily_market_research_view", None)
        view = getattr(daily, "technical_universe_view", None)
        if view is None or getattr(daily, "_shutting_down", True):
            return
        view.restore_bookmark_state(value)
        self._select_main_workspace("recommendation")
        recommendation.result_source_tabs.setCurrentWidget(daily)

    def _save_original_ranking_bookmark(self, value: object) -> None:
        """經使用者確認後，收藏報告目前 context 指向的原排名版本。"""

        context = self._coerce_stock_research_context(value)
        if context is None or context.rank_context is None:
            self.statusBar().showMessage("原排名收藏 context 不完整；未保存。")
            return
        rank = context.rank_context
        if rank.selected_stock_code != context.stock_code:
            self.statusBar().showMessage("原排名收藏股票身份不一致；已拒絕保存。")
            return
        service = getattr(self, "watchlist_service", None)
        add_bookmark = getattr(service, "add_rank_research_bookmark", None)
        if not callable(add_bookmark):
            self.statusBar().showMessage("觀察清單服務不支援版本化原排名收藏；未保存。")
            return
        config = getattr(self, "config", None)
        db_path = getattr(config, "db_file", None) or getattr(
            config, "sqlite_db_file", None
        )
        if not db_path:
            self.statusBar().showMessage("未配置原排名核驗資料庫；未保存。")
            return
        try:
            from app_module.daily_market_research_bookmark import (
                create_original_stock_ranking_bookmark_from_context,
            )

            bookmark = create_original_stock_ranking_bookmark_from_context(
                context,
                db_path=db_path,
                sort_key=rank.sort_key,
                descending=rank.descending,
                filter_state=rank.filter_state,
            )
        except Exception as exc:
            code = str(getattr(exc, "code", "") or "").strip()
            reason = f"{code}: {exc}" if code else f"{type(exc).__name__}: {exc}"
            self.statusBar().showMessage(
                f"原排名來源已拒絕或版本不符；未收藏。原因：{reason}"
            )
            return
        detail = self._original_ranking_bookmark_confirmation_text(context)
        if (
            QMessageBox.question(
                self,
                "確認收藏此原排名研究",
                f"將目前報告所指向的原始排名版本加入觀察清單？\n\n{detail}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            self.statusBar().showMessage("已取消原排名收藏；觀察清單未變更。")
            return
        try:
            result = add_bookmark(bookmark)
        except Exception as exc:
            self.statusBar().showMessage(
                f"原排名收藏保存失敗：{type(exc).__name__}: {exc}。"
            )
            return
        status = str(getattr(result, "status", "") or "")
        if status == "conflict":
            message = str(getattr(result, "message", "") or "收藏身份衝突")
            self.statusBar().showMessage(f"{message}；未覆寫既有收藏。")
            return
        if status not in {"added", "already_present"}:
            self.statusBar().showMessage(
                str(getattr(result, "message", "原排名收藏未能保存。"))
            )
            return
        watchlist_view = getattr(self, "watchlist_view", None)
        refresh = getattr(watchlist_view, "_load_watchlist", None)
        if callable(refresh):
            refresh()
        bookmark_id = str(
            getattr(result, "source_id", "")
            or getattr(result, "bookmark_id", "")
            or getattr(bookmark, "bookmark_id", "")
        )
        self.statusBar().showMessage(
            f"{'已收藏' if status == 'added' else '此原排名已收藏'} {context.stock_code}；"
            f"來源 ID：{bookmark_id or '已核驗'}。"
        )

    def _original_ranking_bookmark_confirmation_text(
        self, context: ResearchStockContextDTO
    ) -> str:
        rank = context.rank_context
        report_view = getattr(
            getattr(self, "stock_research_workspace", None), "report_view", None
        )
        report = getattr(report_view, "_loaded_report", None)
        ranking = getattr(report, "original_ranking", None)
        label = str(getattr(ranking, "native_score_label", "") or "")
        rank_number = getattr(ranking, "rank", None)
        window = "、".join(rank.comparison_window_dates)
        return (
            f"股票：{context.stock_code}｜模式：{'週' if rank.period == 'week' else '日'}／"
            f"{'強勢 Top' if rank.direction == 'strong' else '弱勢 Bottom'}｜"
            f"原名次：{rank_number if rank_number is not None else rank.selected_rank}｜"
            f"publisher 標籤：{label or '原標籤待報告核對'}\n"
            f"決策日：{rank.decision_date}｜實際比較日：{rank.comparison_date} → {rank.latest_date}\n"
            f"比較窗口：{window}｜規則：{rank.comparison_window_rule}\n"
            f"研究母體 SHA-256：{rank.research_universe_sha256}\n"
            f"方法／版本：{rank.method_name} {rank.method_version}｜"
            f"契約 SHA-256：{rank.method_contract_sha256}\n"
            f"排名 manifest identity／SHA-256：{rank.rank_snapshot_id}／{rank.source_hash}\n"
            f"父快照 identity／SHA-256：{rank.parent_snapshot_id}／{rank.parent_snapshot_hash}"
        )

    def _open_current_stock_quote(self, value: object) -> None:
        context = self._coerce_stock_research_context(value)
        if context is not None:
            self._open_latest_bookmark_research(dataclass_replace(
                context, source_kind="explicit_latest_stock_research",
            ))

    def _open_latest_bookmark_research(self, value: object) -> None:
        context = self._coerce_stock_research_context(value)
        if context is not None and context.source_kind in {
            "personal_h20_saved_cohort", "personal_h20_research_bookmark",
        }:
            self._open_personal_h20_current_research(context)
            return
        workspace = getattr(self, "stock_research_workspace", None)
        capture = getattr(workspace, "capture_historical_view", None)
        token = capture() if callable(capture) else None
        if context is not None and token is not None:
            original = token.saved_snapshot or token.price_selection
            if (original is None or original.stock_code != context.stock_code
                    or self.workspace_stack.currentWidget() is not self.workspace_widgets["stock_research"]):
                return
            shell = self.product_shell
            origin = shell._detail_origin or shell.route_id
            entry = getattr(self, "_timeline_detail_entry", None)
            latest = ResearchStockContextDTO(
                stock_code=context.stock_code, stock_name=context.stock_name,
                source_kind="explicit_latest_stock_research",
                source_label="使用者明確要求另開最新可用資料；可返回歷史原件",
                source_workspace="stock_research",
            )
            self._open_stock_research_context(latest)
            self._historical_research_return = _HistoricalResearchReturn(token, origin, entry, latest)
            shell.set_detail_origin(origin)
            shell.return_button.setText("← 返回歷史原件")
            return
        if context is not None and (
            context.rank_context is not None
            or context.source_kind == "explicit_latest_stock_research"
        ):
            latest_context = ResearchStockContextDTO(
                stock_code=context.stock_code,
                stock_name=context.stock_name,
                source_kind="explicit_latest_stock_research",
                source_label="使用者明確要求另開最新個股研究",
                source_workspace="stock_research",
            )
            self._open_stock_research_context(latest_context)
            self._select_main_workspace("stock_research")
            return
        recommendation = getattr(self, "recommendation_view", None)
        daily = getattr(recommendation, "daily_market_research_view", None)
        opener = getattr(daily, "open_latest_research", None)
        if context is None or not callable(opener):
            return
        opener(context)
        self._select_main_workspace("recommendation")
        recommendation.result_source_tabs.setCurrentWidget(daily)

    def _return_from_latest_historical_research(self) -> bool:
        """返回明確保存的歷史頁，重核原來源；晚到回傳不得覆蓋新查詢。"""
        frame = getattr(self, "_historical_research_return", None)
        if not isinstance(frame, _HistoricalResearchReturn):
            return False
        workspace = self.stock_research_workspace

        def current() -> bool:
            return (not getattr(self, "_shutdown_close_requested", False)
                    and getattr(self, "_historical_research_return", None) is frame
                    and self.workspace_stack.currentWidget() is self.workspace_widgets["stock_research"]
                    and workspace.content_stack.currentWidget() is workspace.general_report_page
                    and workspace.report_tabs.currentWidget() is workspace.report_view
                    and workspace.report_view.context == frame.latest_context
                    and self.product_shell._detail_origin == frame.origin_route)

        if not current():
            self._historical_research_return = None
            return False

        def apply(_result: object) -> None:
            if current() and workspace.restore_historical_view(frame.token):
                self._historical_research_return = None
                self._timeline_detail_entry = frame.timeline_entry
                self.product_shell.set_detail_origin(frame.origin_route)

        if frame.timeline_entry is not None:
            self._verify_timeline_entry(frame.timeline_entry, apply)
        else:
            def read_origin(cancel_callback=None) -> object:
                snapshot = getattr(frame.token, "saved_snapshot", None)
                if snapshot is not None:
                    from app_module.stock_research_report_snapshot_codec import read_stock_research_report_projection_snapshot
                    return read_stock_research_report_projection_snapshot(
                        snapshot.canonical_json, expected_identity_sha256=snapshot.identity_sha256
                    )
                selection = getattr(frame.token, "price_selection", None)
                if selection is None:
                    raise ValueError("歷史回訪缺少精確來源")
                from app_module.daily_market_technical_universe_price_comparison_v1 import read_daily_market_technical_universe_price_selections_v1
                return read_daily_market_technical_universe_price_selections_v1(
                    (selection,), cancel_callback=cancel_callback
                )

            self._start_original_verification(read_origin, (), apply)
        return True

    def _open_personal_h20_current_research(
        self, context: ResearchStockContextDTO
    ) -> None:
        """為已核驗的 H20 摘要另開一般現況報告，不改寫原研究工作區。"""

        if getattr(self, "_shutdown_close_requested", False):
            return
        workspace = getattr(self, "stock_research_workspace", None)
        service = getattr(self, "stock_research_report_service", None)
        if workspace is None or service is None:
            self.statusBar().showMessage("目前個股研究視窗尚未就緒；原 H20 報告保持不變。")
            return
        report_view = workspace.report_view
        report = report_view._loaded_report
        if (
            report_view._closing
            or report_view.context != context
            or report_view._loaded_request_context != context
            or report is None
            or report.stock_code != context.stock_code
            or report.research_context.get("source_kind") != context.source_kind
        ):
            self.statusBar().showMessage(
                "原 H20 報告已變更或尚未完成核驗；未開啟另一份行情報告。"
            )
            return

        if context.source_kind == "personal_h20_saved_cohort":
            origin = self._personal_h20_saved_origin_for_context(context)
            evidence = getattr(self, "_personal_h20_saved_evidence", None)
            from app_module.recommendation.personal_h20_verified_cohort_view import (
                PersonalH20VerifiedCohortView,
                assert_personal_h20_verified_cohort_view,
                project_personal_h20_verified_cohort_selection,
            )

            cohort_view = getattr(self, "_personal_h20_origin_view", None)
            if (
                origin is None
                or getattr(self, "_personal_h20_saved_context", None) != context
                or getattr(self, "_personal_h20_saved_reference", None) != origin[1]
                or type(cohort_view) is not PersonalH20VerifiedCohortView
                or cohort_view is not getattr(self, "_personal_h20_cohort_view", None)
                or cohort_view.reference != origin[1]
            ):
                self.statusBar().showMessage(
                    "原 H20 名單或來源設定已變更；請重新核驗名單後再開目前資料。"
                )
                return
            try:
                assert_personal_h20_verified_cohort_view(cohort_view)
                projected = project_personal_h20_verified_cohort_selection(
                    cohort_view, origin[0]
                )
                if projected != evidence:
                    raise ValueError("saved_h20_view_evidence_mismatch")
                market_root, config_path = self._personal_h20_configuration()
                sqlite_read_root = self._personal_h20_sqlite_read_root()
                if sqlite_read_root is None:
                    raise ValueError("saved_h20_sqlite_read_root_unavailable")
                from scripts.scheduled.personal_h20_daily_hook import (
                    project_personal_h20_verified_cohort_selection_with_reference,
                )

                reference_checked = project_personal_h20_verified_cohort_selection_with_reference(
                    cohort_view,
                    origin[0],
                    config_path=config_path,
                    market_root=market_root,
                    sqlite_read_root=sqlite_read_root,
                )
                if reference_checked != evidence:
                    raise ValueError("saved_h20_reference_recheck_evidence_mismatch")
            except (OSError, TypeError, ValueError) as exc:
                self.statusBar().showMessage(
                    "原 H20 來源或設定已變更；未開啟目前行情報告。"
                )
                return
        elif context.source_kind == "personal_h20_research_bookmark":
            origin = self._personal_h20_bookmark_origin_for_context(context)
            evidence = getattr(self, "_personal_h20_bookmark_evidence", None)
            if origin is None:
                self.statusBar().showMessage(
                    "原 H20 收藏或來源設定已變更；未開啟目前行情報告。"
                )
                return
        else:
            return

        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductEvidence,
        )

        if (
            not isinstance(evidence, PersonalH20ProductEvidence)
            or evidence.stock_code != context.stock_code
            or evidence.status != "available"
            or evidence.gross_return_bp is None
            or report_view._personal_h20_evidence != evidence
        ):
            self.statusBar().showMessage(
                "這筆 H20 預測尚未核驗為可用；目前行情入口保持停用。"
            )
            return

        key = (
            context.source_kind,
            context.stock_code,
            context.source_id,
            context.source_snapshot_id,
            context.source_snapshot_hash,
        )
        existing = self._personal_h20_current_research_dialogs.get(key)
        if existing is not None:
            try:
                existing.show()
                existing.raise_()
                existing.activateWindow()
                return
            except RuntimeError:
                self._personal_h20_current_research_dialogs.pop(key, None)

        # 重新建構乾淨 context；不複製 H20 預測、capture、來源 pin 或原日期。
        current_context = ResearchStockContextDTO(
            stock_code=context.stock_code,
            stock_name=context.stock_name,
            source_kind="explicit_latest_stock_research",
            source_label="目前個股行情與資料（與保存 H20 分開）",
            source_workspace="stock_research",
            ml_scope_mode="current_stock_research",
        )
        dialog = StockResearchReportDialog(
            service,
            current_context,
            stock_codes=(context.stock_code,),
            current_research_notice=(
                "此視窗讀取目前一般個股研究來源。原保存 H20 沒有綁定同版本價格／技術圖表；"
                "本視窗不補寫或改變 H20 預測，關閉後返回原 H20 報告。"
            ),
            parent=self,
        )
        self._personal_h20_current_research_dialogs[key] = dialog

        def forget_dialog(_destroyed: object = None) -> None:
            if self._personal_h20_current_research_dialogs.get(key) is dialog:
                self._personal_h20_current_research_dialogs.pop(key, None)

        dialog.destroyed.connect(forget_dialog)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self.statusBar().showMessage(
            f"已另開 {context.stock_code} 目前行情；原保存 H20 報告保持不變。"
        )

    def _resolve_research_bookmark_stock(
        self, context: ResearchStockContextDTO, stock_code: str,
    ) -> ResearchStockContextDTO | None:
        view = getattr(self, "watchlist_view", None)
        resolver = getattr(view, "research_bookmark_context_for_stock", None)
        return resolver(context, stock_code) if callable(resolver) else None

    def _stock_codes_for_research_context(
        self,
        context: ResearchStockContextDTO,
    ) -> tuple[str, ...]:
        """只從來源頁現有 model 取代碼，供研究頁上一檔／下一檔。"""

        if context.source_kind == "industry_theme_snapshot":
            state = self._current_theme_member_navigation(context)
            return state[0].member_stock_codes if state is not None else ()

        if (
            context.source_workspace == "recommendation"
            and context.source_kind == "original_stock_ranking"
            and context.rank_context is not None
        ):
            return context.rank_context.eligible_stock_codes
        if (
            context.source_workspace == "recommendation"
            and context.source_kind == "daily_market_research_snapshot"
        ):
            view = getattr(self, "recommendation_view", None)
            getter = getattr(view, "research_snapshot_stock_codes", None)
            return tuple(getter()) if callable(getter) else ()
        if (
            context.source_workspace == "watchlist"
            and context.source_kind
            in {
                "daily_market_research_snapshot",
                "original_stock_ranking_bookmark",
            }
        ):
            view = getattr(self, "watchlist_view", None)
            getter = getattr(view, "research_bookmark_stock_codes", None)
            return tuple(getter(context)) if callable(getter) else ()
        if context.source_workspace == "watchlist":
            view = getattr(self, "watchlist_view", None)
            model = getattr(view, "stocks_model", None)
        elif context.source_workspace == "portfolio":
            view = getattr(self, "portfolio_view", None)
            model = getattr(view, "positions_model", None)
        else:
            model = None
        getter = getattr(model, "getDataFrame", None)
        if not callable(getter):
            return ()
        try:
            frame = getter()
            values = frame.get("證券代號", ())
            return tuple(
                dict.fromkeys(
                    str(value).strip()
                    for value in values
                    if str(value).strip() and str(value).strip() != "-"
                )
            )
        except Exception:
            return ()

    def _return_from_stock_research_report(self) -> None:
        if MainWindow._return_from_latest_historical_research(self):
            return
        if MainWindow._return_from_timeline_detail(self):
            return
        workspace = getattr(self, "stock_research_workspace", None)
        context = getattr(getattr(workspace, "report_view", None), "context", None)
        if context is not None:
            self._return_to_research_source(context)
            return
        store = getattr(self, "research_session_store", None)
        snapshot = getattr(store, "get_snapshot", lambda: None)()
        if snapshot is not None:
            self._return_to_research_source(snapshot)

    def _return_to_verified_personal_h20_view(self, context: ResearchStockContextDTO) -> bool:
        """同次檢視返回只重核小型 reference；不重建資料副本。"""
        from app_module.recommendation.personal_h20_verified_cohort_view import PersonalH20VerifiedCohortView
        from scripts.scheduled.personal_h20_daily_hook import project_personal_h20_verified_cohort_selection_with_reference
        from ui_qt.workers.task_worker import TaskWorker

        cohort_view = getattr(self, "_personal_h20_origin_view", None)
        origin = getattr(self, "_personal_h20_research_origin", None)
        widget = getattr(self, "personal_h20_research_widget", None)
        sqlite_root = self._personal_h20_sqlite_read_root()
        if (type(cohort_view) is not PersonalH20VerifiedCohortView
                or cohort_view is not getattr(self, "_personal_h20_cohort_view", None)
                or not isinstance(origin, tuple) or len(origin) != 3 or origin[0] != context
                or origin[2] != cohort_view.reference or widget is None or sqlite_root is None):
            return False
        market_root, config_path = self._personal_h20_configuration()
        generation = self._personal_h20_cohort_generation
        product_generation = getattr(self, "_personal_h20_generation", 0)
        report_view = getattr(getattr(self, "stock_research_workspace", None), "report_view", None)
        previous = getattr(self, "_personal_h20_return_worker", None)
        if previous is not None and previous.isRunning():
            previous.cancel(wait=False)
        worker = TaskWorker(
            project_personal_h20_verified_cohort_selection_with_reference,
            cohort_view, origin[1], config_path=config_path,
            market_root=market_root, sqlite_read_root=sqlite_root,
        )
        self._personal_h20_return_worker = worker
        widget.setEnabled(False)
        self.statusBar().showMessage("正在核對原保存名單身份；沿用同次完整核驗結果。")
        def current() -> bool:
            return (not widget._closing and not getattr(self, "_shutdown_close_requested", False)
                and getattr(self, "_personal_h20_return_worker", None) is worker
                and generation == self._personal_h20_cohort_generation
                and product_generation == getattr(self, "_personal_h20_generation", 0)
                and getattr(report_view, "context", None) == context
                and getattr(self, "_personal_h20_research_origin", None) == origin
                and getattr(self, "_personal_h20_origin_view", None) is cohort_view
                and getattr(self, "_personal_h20_cohort_view", None) is cohort_view
                and self._personal_h20_configuration() == (market_root, config_path)
                and self._personal_h20_sqlite_read_root() == sqlite_root)
        def apply(_evidence: object) -> None:
            if not current():
                return
            widget.setEnabled(True)
            if widget.restore_selection(origin[1]):
                self.statusBar().showMessage("已返回原保存名單與股票；沿用同次核驗，未重新複製來源。")
            else:
                self.statusBar().showMessage("原選取無法定位；未以同股其他版本替代。")
        def failed(message: str) -> None:
            if current():
                widget.setEnabled(True)
                widget.summary_label.setText("原名單身份重核失敗；上次結果未更新：" + str(message)[:300])
        def cleanup() -> None:
            if getattr(self, "_personal_h20_return_worker", None) is worker:
                self._personal_h20_return_worker = None
                if generation == self._personal_h20_cohort_generation and not widget._closing:
                    widget.setEnabled(True)
        worker.finished.connect(apply)
        worker.error.connect(failed)
        worker.native_thread_finished.connect(cleanup)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()
        return True

    def _return_to_research_source(self, value: object) -> None:
        """由 status strip 返回建立目前上下文的頁面並定位原股票。"""

        context: ResearchStockContextDTO | None = None
        if isinstance(value, ResearchSessionSnapshotDTO):
            context = value.stock_context
        else:
            context = self._coerce_stock_research_context(value)
        if context is not None and context.source_kind == "broker_flow_dashboard":
            frame = getattr(self, "_broker_report_return", None)
            flow = self.smart_money_flow
            if (not isinstance(frame, _BrokerReportReturn)
                    or context.stock_code != frame.stock_code
                    or context.data_date != frame.data_date
                    or flow._requested_stock_code != frame.stock_code
                    or flow._dashboard_as_of_date is None
                    or flow._dashboard_as_of_date.isoformat() != frame.data_date
                    or flow._dashboard_period != frame.period
                    or flow._dashboard_scope != frame.scope
                    or flow._requested_as_of_date != frame.requested_date
                    or flow._dashboard_snapshot is not frame.snapshot
                    or flow.scanner_table.currentIndex().row() != frame.selection):
                self.statusBar().showMessage("原分點資料或選取已改變，未改用其他來源。", 6000)
                return
            self.product_shell.activate_route("market", preserve_view_state=True)
            self.workspace_widgets["market_explore"].select_view("flow")
            flow.page_scroll_area.verticalScrollBar().setValue(frame.scroll_position)
            def restore_flow_scroll() -> None:
                if (self.workspace_stack.currentWidget() is self.workspace_widgets.get("market_explore")
                        and self.market_tabs.currentWidget() is flow
                        and flow._dashboard_snapshot is frame.snapshot):
                    flow.page_scroll_area.verticalScrollBar().setValue(frame.scroll_position)
            QTimer.singleShot(0, self, restore_flow_scroll)
            self._broker_report_return = None
            return
        if context is None or not context.source_workspace:
            return
        if context.source_kind == "official_revenue_saved_selection":
            self._return_to_revenue_stock_research(context)
            return
        if context.source_kind == "official_price_saved_selection":
            self._return_to_composite_price_stock_research(context)
            return
        if context.source_kind == "scheduled_recommendation" and context.source_workspace == "workbench":
            workbench = getattr(self, "workbench_view", None)
            daily = getattr(workbench, "_daily_investment_evidence", None)
            selector = getattr(workbench, "daily_candidate_selector", None)
            openable = getattr(workbench, "_daily_candidate_selection_is_openable", None)
            if (
                daily is None
                or not callable(openable)
                or not openable()
                or selector is None
                or selector.currentData() != context.stock_code
                or daily.candidate_result_id != context.result_id
                or (daily.candidate_source_id or daily.candidate_result_id or "") != context.source_id
                or (daily.candidate_source_snapshot_id or "") != context.source_snapshot_id
                or daily.decision_date != context.decision_date
                or not (daily.candidate_data_date or "").strip()
                or (daily.candidate_data_date or "") != context.data_date
            ):
                self.statusBar().showMessage("首頁原候選已改變或不可讀；未改選其他結果，請回首頁重新明選。", 10000)
                return
            self._select_main_workspace("workbench")
            return
        if context.source_kind == "industry_theme_snapshot":
            view = getattr(self, "industry_theme_map_view", None)
            if self._current_theme_member_navigation(context) is None:
                self.statusBar().showMessage("原題材版本已變動或不可用；未以新版本替代原研究。")
                return
            self._select_main_workspace("market_explore")
            self.market_tabs.setCurrentWidget(view)
            restore_scroll = getattr(view, "restore_saved_scroll_position", None)
            if callable(restore_scroll):
                restore_scroll()
            return
        if (
            context.source_kind == "daily_market_research_snapshot"
            and context.source_workspace == "market_explore"
        ):
            view = getattr(self, "daily_market_cohort_view", None)
            tabs = getattr(self, "market_tabs", None)
            restore = getattr(view, "restore_member_selection", None)
            original = getattr(self, "_daily_market_cohort_origin", None)
            restore_context = context
            # 報告讀取會先清除資料日，再由同一 pinned artifact 回填；
            # 空白時只可用開啟當下的原 context 重核盤勢列，不猜新日期。
            if (
                not context.data_date
                and type(original) is ResearchStockContextDTO
                and dataclass_replace(context, data_date=original.data_date) == original
            ):
                restore_context = original
            if (
                view is None
                or tabs is None
                or tabs.indexOf(view) < 0
                or not callable(restore)
                or not restore(restore_context)
            ):
                self.statusBar().showMessage(
                    "原研究母體快照、股票或日期已變動；未切換到其他清單或同股結果。"
                )
                return
            self._select_main_workspace("market_explore")
            tabs.setCurrentWidget(view)
            return
        if context.source_kind == "technical_price_saved_source":
            workspace = getattr(self, "stock_research_workspace", None)
            detail = getattr(workspace, "price_research_view", None)
            if (detail is not None and workspace.price_research_context == context
                    and detail._origin_selection is not None):
                self._return_from_price_stock_research(detail._origin_selection)
            else:
                self.statusBar().showMessage("原價格來源身份不可用；請重新核驗原收藏，未改用其他股票來源。")
            return
        if context.source_kind == "personal_h20_research_bookmark":
            origin = self._personal_h20_bookmark_origin_for_context(context)
            controls = getattr(getattr(self, "watchlist_view", None), "personal_h20_bookmark_controls", None)
            if origin is None or controls is None:
                self.statusBar().showMessage("原 H20 收藏身份無法定位；未選取同股其他收藏。")
                return
            self._select_main_workspace("watchlist")
            if controls._worker is None:
                controls.refresh_bookmarks()
            restored = controls.restore_selection(origin[1].bookmark.bookmark_id)
            if restored == "queued":
                self.statusBar().showMessage("正在重新整理收藏，完成後核對原 H20 收藏選取。")
            elif restored != "selected":
                self.statusBar().showMessage("原 H20 收藏已缺漏或衝突；未用同股其他來源替代。")
            return
        if context.source_kind == "personal_h20_saved_cohort":
            origin = getattr(self, "_personal_h20_research_origin", None)
            if origin is None or origin[0] != context:
                self.statusBar().showMessage("原模型選取身份不可用；不以股票字串返回其他名單。")
                return
            # 返回已帶精確選取，避免 tab 自動刷新先排另一個完整來源重讀。
            shell = getattr(self, "product_shell", None)
            if shell is not None:
                shell.activate_route("ml", preserve_view_state=True)
            else:
                self._select_main_workspace("recommendation")
            tabs = self.recommendation_view.result_source_tabs
            with QSignalBlocker(tabs):
                tabs.setCurrentWidget(self.personal_h20_research_panel)
                adapter = getattr(self, "unified_screener_workspace", None)
                if adapter is not None:
                    adapter.set_ml_mode(True)
            if not self._return_to_verified_personal_h20_view(context):
                self._refresh_personal_h20_cohort(origin[1])
            return
        self._select_main_workspace(context.source_workspace)
        if context.source_workspace == "recommendation":
            view = getattr(self, "recommendation_view", None)
        elif context.source_workspace == "watchlist":
            view = getattr(self, "watchlist_view", None)
        elif context.source_workspace == "portfolio":
            view = getattr(self, "portfolio_view", None)
        elif context.source_workspace == "market_explore":
            self._open_workbench_market_explore()
            view = None
        else:
            view = None
        if (
            context.rank_context is not None
            and context.source_workspace == "watchlist"
        ):
            restore = getattr(view, "restore_research_bookmark_stock", None)
            selected = bool(restore(context)) if callable(restore) else False
            if not selected:
                self.statusBar().showMessage(
                    "原排名收藏來源 ID 或 hash 無法精確返回；未用同股其他收藏替代。"
                )
            return
        if (
            context.rank_context is not None
            and context.source_workspace == "recommendation"
        ):
            restore = getattr(view, "restore_research_snapshot_stock", None)
            selected = (
                bool(
                    restore(
                        context.stock_code,
                        manifest_sha256=context.rank_context.parent_snapshot_hash,
                    )
                )
                if callable(restore)
                else False
            )
            if not selected:
                self.statusBar().showMessage(
                    "原排名父快照已變動或目前來源無法定位；未切換到其他模式或最新結果。"
                )
            return
        if context.source_kind == "daily_market_research_snapshot":
            if context.source_workspace == "watchlist":
                restore = getattr(view, "restore_research_bookmark_stock", None)
                selected = bool(restore(context)) if callable(restore) else False
            else:
                restore = getattr(view, "restore_research_snapshot_stock", None)
                selected = (
                    bool(restore(context.stock_code, manifest_sha256=context.source_snapshot_hash))
                    if callable(restore) else False
                )
            if not selected:
                self.statusBar().showMessage(
                    "原每日研究快照已變動或股票不在目前清單；請核對來源，不能用同股替代原結果。"
                )
            return
        if context.source_kind == "paper_portfolio_snapshot" and context.source_workspace == "portfolio":
            paper_origin = getattr(self, "_paper_stock_research_origin", None)
            restore_state = getattr(getattr(self, "portfolio_view", None), "restore_origin_state", None)
            if (
                not isinstance(paper_origin, tuple)
                or len(paper_origin) != 2
                or paper_origin[0] != context
                or not isinstance(paper_origin[1], Mapping)
                or not callable(restore_state)
                or not restore_state(dict(paper_origin[1]))
            ):
                self.statusBar().showMessage("原 Paper 模擬帳選取或快照已改變，未改選真實帳本或他列。", 6000)
                return
            self._paper_stock_research_origin = None
            self.product_shell.activate_route("paper", preserve_view_state=True)
            return
        if context.source_kind == "portfolio_research_scenario":
            panel = getattr(view, "portfolio_research_scenario_widget", None)
            restore = getattr(panel, "restore_artifact", None)
            if not callable(restore) or not restore(context.source_snapshot_id, context.stock_code):
                self.statusBar().showMessage("原配置研究封存已更換或無法定位；未以其他帳本同股替代。")
            return
        selector = getattr(view, "select_stock", None)
        if callable(selector):
            selected = bool(selector(context.stock_code, context.result_id or None))
            if (
                not selected
                and context.source_workspace == "portfolio"
                and context.result_id
            ):
                self._show_research_return_failure(context)

    def _show_research_return_failure(self, context: ResearchStockContextDTO) -> None:
        """呈現 Portfolio exact identity 失配，避免使用者誤以為已返回。"""

        message = (
            f"持倉研究返回未精確定位：{context.stock_code} 的目前持倉來源不是 "
            f"{context.result_id}。為避免同股替代選取，這次未變更持倉列；"
            "請回推薦分析重新開啟正確結果。"
        )
        try:
            self.statusBar().showMessage(message)
        except (AttributeError, RuntimeError):
            # 關閉流程或最小測試 host 可能沒有可用 status bar；不讓提示
            # 失敗反過來破壞原本的 fail-closed return guard。
            return

    def _request_shutdown_dependencies(
        self,
        *,
        send_cancel: bool,
    ) -> tuple[tuple[Any, ...], bool]:
        """送出冪等取消並回報仍未完成的背景依賴。"""

        update_view = getattr(self, "update_view", None)
        theme_view = getattr(self, "industry_theme_map_view", None)
        if send_cancel and theme_view is not None:
            try:
                theme_view.shutdown()
            except Exception as exc:  # pragma: no cover - defensive UI path
                self._record_shutdown_message(f"IndustryThemeMapView 關閉協調失敗：{exc}")
        theme_notes = getattr(self, "theme_research_notes_widget", None)
        if send_cancel and theme_notes is not None:
            theme_notes.shutdown()
        price_notes = getattr(getattr(self, "stock_research_workspace", None), "price_notes_widget", None)
        if send_cancel and price_notes is not None:
            price_notes.shutdown()
        if send_cancel:
            update_shutdown = getattr(update_view, "begin_shutdown", None)
            if not callable(update_shutdown):
                update_shutdown = getattr(
                    update_view, "request_cooperative_shutdown", None
                )
            if callable(update_shutdown):
                try:
                    # UpdateView 會建立本次 TPEX cancel marker，並阻止 queued
                    # callback 在收尾期間重新啟動 worker。
                    update_shutdown()
                except Exception as exc:  # pragma: no cover - defensive UI path
                    self._record_shutdown_message(f"UpdateView 關閉協調失敗：{exc}")

        if send_cancel:
            try:
                remaining_workers = request_cooperative_task_worker_shutdown()
            except Exception as exc:  # pragma: no cover - defensive UI path
                self._record_shutdown_message(f"背景 worker 關閉協調失敗：{exc}")
                remaining_workers = (exc,)
        else:
            try:
                remaining_workers = running_task_workers()
            except Exception as exc:  # pragma: no cover - defensive UI path
                self._record_shutdown_message(f"背景 worker 狀態查詢失敗：{exc}")
                remaining_workers = (exc,)

        try:
            background_process_running = bool(
                update_view is not None
                and getattr(
                    update_view,
                    "has_running_background_process",
                    lambda: False,
                )()
            )
        except Exception as exc:  # pragma: no cover - defensive UI path
            self._record_shutdown_message(f"TPEX 背景程序狀態未知：{exc}")
            background_process_running = True
        return tuple(remaining_workers), background_process_running

    def _record_shutdown_message(self, message: str) -> None:
        """把關閉生命週期寫入既有 logger，避免只靠使用者重按 X。"""

        import logging

        logging.getLogger(__name__).info(message)

    def _record_shutdown_diagnostic(
        self,
        event: str,
        *,
        elapsed_seconds: float | None = None,
        worker_count: int | None = None,
        background_process_running: bool | None = None,
    ) -> None:
        """保存不含路徑或工作參數的關閉階段摘要。"""

        record_diagnostic(
            f"ui_shutdown_{event}",
            elapsed_seconds=elapsed_seconds,
            worker_count=worker_count,
            background_process_running=background_process_running,
        )

    def _ensure_lazy_workspace(self, key: str) -> QWidget | None:
        """在 GUI thread 按需建構延遲工作區，確保每個工作區只建構並接線一次。"""
        factories = getattr(self, "_lazy_workspace_factories", None)
        built = getattr(self, "_lazy_workspace_built", None)
        if not isinstance(factories, dict) or not isinstance(built, set):
            return getattr(self, "workspace_widgets", {}).get(key)
        if key in built or key not in factories:
            return getattr(self, "workspace_widgets", {}).get(key)
        was_active = self.isActiveWindow()
        factory = factories.pop(key)
        widget = factory()
        widget.hide()
        built.add(key)
        workspace_stack = getattr(self, "workspace_stack", None)
        workspace_widgets = getattr(self, "workspace_widgets", None)
        if workspace_stack is not None and isinstance(workspace_widgets, dict):
            old_placeholder = workspace_widgets.get(key)
            if old_placeholder is not None and old_placeholder is not widget:
                idx = workspace_stack.indexOf(old_placeholder)
                prev_current = workspace_stack.currentWidget()
                prev_focus = QApplication.focusWidget()
                with QSignalBlocker(workspace_stack):
                    if idx >= 0:
                        was_current = workspace_stack.currentIndex() == idx
                        workspace_stack.insertWidget(idx, widget)
                        workspace_stack.removeWidget(old_placeholder)
                        if was_current:
                            workspace_stack.setCurrentWidget(widget)
                        elif prev_current is not None and workspace_stack.indexOf(prev_current) >= 0:
                            workspace_stack.setCurrentWidget(prev_current)
                    else:
                        workspace_stack.addWidget(widget)
                old_placeholder.hide()
                old_placeholder.deleteLater()
                if was_active and not self.isActiveWindow():
                    self.activateWindow()
                if prev_focus is not None and prev_focus.isVisible():
                    prev_focus.setFocus()
            elif workspace_stack.indexOf(widget) < 0:
                workspace_stack.addWidget(widget)
            workspace_widgets[key] = widget
        return widget

    def _get_existing_view_attr(self, attribute: str) -> Any:
        """取得已建構的子頁參照；尚未按需建構的延遲工作區回傳 None，避免關閉時觸發建構。"""
        backing_map = {
            "backtest_view": "_backtest_view_instance",
            "backtest_product_layout": "_backtest_product_layout_instance",
            "portfolio_view": "_portfolio_view_instance",
            "strategy_library_view": "_strategy_library_view_instance",
            "storage_overview_view": "_storage_overview_view_instance",
        }
        backing = backing_map.get(attribute)
        if backing is not None:
            return getattr(self, backing, None)
        return getattr(self, attribute, None)

    @property
    def backtest_view(self) -> Any:
        if getattr(self, "_backtest_view_instance", None) is None:
            self._ensure_lazy_workspace("backtest")
        return getattr(self, "_backtest_view_instance", None)

    @backtest_view.setter
    def backtest_view(self, value: Any) -> None:
        self._backtest_view_instance = value

    @property
    def backtest_product_layout(self) -> Any:
        if getattr(self, "_backtest_product_layout_instance", None) is None:
            self._ensure_lazy_workspace("backtest")
        return getattr(self, "_backtest_product_layout_instance", None)

    @backtest_product_layout.setter
    def backtest_product_layout(self, value: Any) -> None:
        self._backtest_product_layout_instance = value

    @property
    def portfolio_view(self) -> Any:
        if getattr(self, "_portfolio_view_instance", None) is None:
            self._ensure_lazy_workspace("portfolio")
        return getattr(self, "_portfolio_view_instance", None)

    @portfolio_view.setter
    def portfolio_view(self, value: Any) -> None:
        self._portfolio_view_instance = value

    @property
    def strategy_library_view(self) -> Any:
        if getattr(self, "_strategy_library_view_instance", None) is None:
            self._ensure_lazy_workspace("strategy_library")
        return getattr(self, "_strategy_library_view_instance", None)

    @strategy_library_view.setter
    def strategy_library_view(self, value: Any) -> None:
        self._strategy_library_view_instance = value

    @property
    def storage_overview_view(self) -> Any:
        if getattr(self, "_storage_overview_view_instance", None) is None:
            self._ensure_lazy_workspace("storage")
        return getattr(self, "_storage_overview_view_instance", None)

    @storage_overview_view.setter
    def storage_overview_view(self, value: Any) -> None:
        self._storage_overview_view_instance = value

    def _freeze_child_refresh_sources(self) -> None:
        """凍結有 pending generation 的子頁，避免取消後又補起新 worker。"""

        for attribute in ("research_timeline_view", "storage_overview_view"):
            view = self._get_existing_view_attr(attribute)
            close = getattr(view, "request_close", None)
            if callable(close):
                close()

        for attribute in ("workbench_view", "decision_desk_view", "portfolio_view", "backtest_view", "recommendation_view", "watchlist_view", "industry_theme_map_view", "technical_official_research_view", "technical_official_ma_research_view", "technical_official_revenue_research_view", "technical_official_composite_research_view", "technical_official_composite_price_research_view"):
            view = self._get_existing_view_attr(attribute)
            begin_shutdown = getattr(view, "begin_shutdown", None)
            if not callable(begin_shutdown):
                continue
            try:
                begin_shutdown()
            except Exception as exc:  # pragma: no cover - defensive UI path
                self._record_shutdown_message(f"{attribute} 關閉 gate 設定失敗：{exc}")

        for view in getattr(self, "shared_market_consumers", ()):
            begin_shutdown = getattr(view, "begin_shutdown", None)
            if callable(begin_shutdown):
                try:
                    begin_shutdown()
                except Exception as exc:  # pragma: no cover - defensive UI path
                    self._record_shutdown_message(f"研究盤勢 consumer 關閉 gate 設定失敗：{exc}")

    def _set_shutdown_ui(self) -> None:
        """鎖住內容操作但保留事件迴圈與狀態列可更新。"""

        central_widget = getattr(self, "centralWidget", None)
        central = central_widget() if callable(central_widget) else None
        if central is not None:
            central.setEnabled(False)

    def _poll_shutdown_close(self) -> None:
        """在 worker／外部 process 安全完成後自動完成原本的 close。"""

        if not self._shutdown_close_requested or self._shutdown_close_finalizing:
            return
        remaining_workers, background_process_running = (
            MainWindow._request_shutdown_dependencies(self, send_cancel=False)
        )
        blockers: list[str] = []
        if remaining_workers:
            blockers.append(f"{len(remaining_workers)} 個合作式取消中的背景工作")
        if background_process_running:
            blockers.append("TPEX 背景更新程序（等待 cancel-completed）")
        blocker_tuple = tuple(blockers)
        if blocker_tuple:
            now = time.monotonic()
            if blocker_tuple != self._shutdown_close_last_blockers:
                self._shutdown_close_last_blockers = blocker_tuple
                self._shutdown_close_last_diagnostic_monotonic = now
                started = self._shutdown_close_started_monotonic
                elapsed = now - started if started is not None else 0.0
                MainWindow._record_shutdown_diagnostic(
                    self,
                    "waiting",
                    elapsed_seconds=elapsed,
                    worker_count=len(remaining_workers),
                    background_process_running=background_process_running,
                )
                MainWindow._record_shutdown_message(
                    self, "主視窗關閉仍在等待：" + "、".join(blocker_tuple)
                )
                self.statusBar().showMessage(
                    "已暫停關閉：" + "、".join(blocker_tuple)
                    + "；目前仍在安全收尾，完成後會自動關閉。"
                )
            elif (
                self._shutdown_close_last_diagnostic_monotonic is None
                or now - self._shutdown_close_last_diagnostic_monotonic >= 5.0
            ):
                self._shutdown_close_last_diagnostic_monotonic = now
                started = self._shutdown_close_started_monotonic
                elapsed = now - started if started is not None else 0.0
                MainWindow._record_shutdown_diagnostic(
                    self,
                    "still_waiting",
                    elapsed_seconds=elapsed,
                    worker_count=len(remaining_workers),
                    background_process_running=background_process_running,
                )
                MainWindow._record_shutdown_message(
                    self,
                    "主視窗關閉仍在等待（UI event loop 持續運作）："
                    f"elapsed={elapsed:.1f}s，原因=" + "、".join(blocker_tuple),
                )
                self.statusBar().showMessage(
                    f"已暫停關閉 {elapsed:.0f} 秒：" + "、".join(blocker_tuple)
                    + "；介面仍在等待安全收尾，完成後會自動關閉。"
                )
            return

        timer = getattr(self, "_shutdown_close_timer", None)
        if timer is not None:
            timer.stop()
        self._shutdown_close_finalizing = True
        started = self._shutdown_close_started_monotonic
        elapsed = time.monotonic() - started if started is not None else 0.0
        MainWindow._record_shutdown_message(
            self,
            f"主視窗背景工作已安全收尾，關閉耗時 {elapsed:.3f} 秒；自動完成 close。",
        )
        MainWindow._record_shutdown_diagnostic(
            self,
            "workers_finished",
            elapsed_seconds=elapsed,
            worker_count=0,
            background_process_running=False,
        )
        self.statusBar().showMessage("背景工作已安全收尾，正在關閉…", 3_000)
        QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        """一次 X 請求合作式取消，完成後自動關閉，不要求再次按 X。"""

        if getattr(self, "_shutdown_close_finalizing", False):
            timer = getattr(self, "_shutdown_close_timer", None)
            if timer is not None:
                timer.stop()
            event.accept()
            return

        first_request = not getattr(self, "_shutdown_close_requested", False)
        if first_request:
            self._shutdown_close_requested = True
            if hasattr(self, "research_data"):
                self.research_data.close()
            realtime_view = getattr(self, "realtime_market_view", None)
            if realtime_view is not None:
                realtime_view.shutdown()
            self._shutdown_close_started_monotonic = time.monotonic()
            self._shutdown_close_last_blockers = ()
            self._shutdown_close_last_diagnostic_monotonic = None
            MainWindow._record_shutdown_diagnostic(self, "requested")
            MainWindow._freeze_child_refresh_sources(self)

            paper_prerequisite = getattr(self, "_research_paper_prerequisite_dialog", None)
            if paper_prerequisite is not None:
                paper_prerequisite.close()

            research_workspace = getattr(self, "stock_research_workspace", None)
            request_report_close = getattr(research_workspace, "request_close", None)
            if callable(request_report_close):
                request_report_close()
            for dialog in tuple(
                getattr(self, "_personal_h20_current_research_dialogs", {}).values()
            ):
                try:
                    dialog.close()
                except RuntimeError:
                    # 對話框可能已在 Qt 延後刪除佇列中；全域 worker 清理仍會等待。
                    continue
            # MainWindow 的 closeEvent 不會可靠地逐一傳遞到子 QWidget；
            # _freeze_child_refresh_sources 已撤銷 Portfolio／每日決策頁的
            # pending generation，避免全域取消目前一輪後又補起下一輪。

        remaining_workers, background_process_running = (
            MainWindow._request_shutdown_dependencies(self, send_cancel=first_request)
        )
        if first_request:
            MainWindow._record_shutdown_diagnostic(
                self,
                "cancel_requested",
                elapsed_seconds=0.0,
                worker_count=len(remaining_workers),
                background_process_running=background_process_running,
            )
        if remaining_workers or background_process_running:
            MainWindow._set_shutdown_ui(self)
            parts: list[str] = []
            if remaining_workers:
                parts.append(f"{len(remaining_workers)} 個合作式取消中的背景工作")
            if background_process_running:
                parts.append("TPEX 背景更新程序（等待安全收尾）")
            blocker_tuple = tuple(parts)
            self._shutdown_close_last_blockers = blocker_tuple
            self.statusBar().showMessage(
                "已暫停關閉：" + "、".join(parts) + "；完成後將自動關閉。",
                10_000,
            )
            MainWindow._record_shutdown_message(
                self, "主視窗收到 close request，已進入合作式收尾：" + "、".join(parts)
            )
            timer = getattr(self, "_shutdown_close_timer", None)
            if timer is not None:
                timer.start()
            event.ignore()
            return

        self._shutdown_close_finalizing = True
        timer = getattr(self, "_shutdown_close_timer", None)
        if timer is not None:
            timer.stop()
        started = self._shutdown_close_started_monotonic
        elapsed = time.monotonic() - started if started is not None else 0.0
        MainWindow._record_shutdown_message(
            self, f"主視窗閒置關閉耗時 {elapsed:.3f} 秒；沒有背景依賴。"
        )
        MainWindow._record_shutdown_diagnostic(
            self,
            "accepted_idle_close",
            elapsed_seconds=elapsed,
            worker_count=0,
            background_process_running=False,
        )
        event.accept()


_startup_controller = None


def _startup_step(label: str) -> None:
    if _startup_controller is not None:
        _startup_controller.step(label)


def _cleanup_startup(app, controller) -> None:
    """不顯示半成品視窗，沿既有合作式關閉流程等待 worker 結束。"""
    window = controller.window
    controller.dismiss()
    if window is None:
        return
    try:
        window.hide()
        window.close()
    except RuntimeError:
        # Qt may have deleted the wrapper while dismissing the startup view.
        # Cleanup is best effort once its native window no longer exists.
        record_diagnostic("startup_cleanup_skipped_deleted_window")
        return
    try:
        close_finalizing = getattr(window, "_shutdown_close_finalizing", True)
    except RuntimeError:
        record_diagnostic("startup_cleanup_skipped_deleted_window")
        return
    if not close_finalizing:
        timer = QTimer()
        timer.setInterval(50)

        def quit_after_close_finalizes() -> None:
            try:
                finalizing = window._shutdown_close_finalizing
            except RuntimeError:
                finalizing = True
            if finalizing:
                app.quit()

        timer.timeout.connect(quit_after_close_finalizes)
        timer.start()
        app.exec()
        timer.stop()
    try:
        _drain_qt_deferred_deletes(app, (window,))
    except RuntimeError:
        # Startup failure is already being unwound; a late Qt deletion callback
        # must not replace the original exception.
        record_diagnostic("startup_cleanup_drain_stopped_invalid_object")


def main(*, application_settings: ApplicationSettings | None = None,
         build_identity: BuildIdentity | None = None, startup_controller=None):
    """由共同 launcher 注入設定、來源身分與啟動進度。"""
    import traceback
    global _startup_controller, _crash_diagnostics_log_path
    if application_settings is None:
        from baldr_launcher import initialize_application
        application_settings = initialize_application()
    if build_identity is None:
        build_identity = detect_build_identity(repository_root=application_settings.resource_root)
    previous_startup = _startup_controller
    _startup_controller = startup_controller
    _crash_diagnostics_log_path = install_crash_diagnostics()

    _configure_console_streams()
    print("[Main] 開始啟動應用程序...")
    if _crash_diagnostics_log_path is not None:
        print(f"[Main] Crash diagnostics: {_crash_diagnostics_log_path}")

    try:
        print("[Main] 正在創建 QApplication...")
        app = QApplication.instance() or QApplication(sys.argv)
        app.setOrganizationName("TechnicalAnalysis")
        app.setApplicationName("TechnicalAnalysis")
        print("[Main] QApplication 創建成功")

        # 設置應用程序 icon（必須在創建窗口之前設置）
        icon_path = application_settings.resource_root / "ui_qt" / "app_icon.png"
        if icon_path.exists():
            icon_path_abs = icon_path.resolve()  # 使用絕對路徑
            app.setWindowIcon(QIcon(str(icon_path_abs)))
            print(f"[Main] 應用程序 icon 設置完成: {icon_path_abs}")
        else:
            print(f"[Main] 警告: Icon 檔案不存在: {icon_path}")

        # 設置應用程序樣式（可選）
        apply_app_theme(app)
        print("[Main] Midnight Analyst 樣式設置完成")

        # 創建主窗口
        try:
            print("[Main] 正在創建主窗口...")
            window = MainWindow(application_settings=application_settings, build_identity=build_identity)
            if application_settings.configured and os.environ.get("BALDR_CLASSIC_UI") != "1":
                try:
                    from ui_qt.widgets.research_digest import install
                    install(window)
                except Exception:
                    import logging
                    logging.getLogger(__name__).exception("Current market data unavailable")
            if not application_settings.configured:
                from PySide6.QtCore import QTimer
                def show_first_setup() -> None:
                    box = QMessageBox(window)
                    box.setWindowTitle("baldr 首次資料設定")
                    box.setText(
                        f"目前使用空資料根：{application_settings.environment['DATA_ROOT']}\n"
                        f"請在 {application_settings.config_path} 明示 DATA_ROOT 與 OUTPUT_ROOT 後重開。\n"
                        "私人資料與模型請沿原設定成對選定；未設定不會自動啟用。"
                    )
                    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
                    box.show()
                QTimer.singleShot(250, show_first_setup)
            print("[Main] 主窗口創建成功")

            print("[Main] 正在顯示主窗口...")
            if _startup_controller is not None:
                _startup_controller.ready(window)
            else:
                window.show()
            print("[Main] 主窗口顯示成功")

            print("[Main] 應用程序準備就緒，進入事件循環...")
        except Exception as e:
            from ui_qt.startup_view import StartupCancelled
            if _startup_controller is not None:
                _cleanup_startup(app, _startup_controller)
            if isinstance(e, StartupCancelled):
                return 0
            record_exception("main_window_initialization", e)
            print(f"[Main] 錯誤：創建主窗口失敗")
            print(f"[Main] 錯誤類型: {type(e).__name__}")
            print(f"[Main] 錯誤訊息: {str(e)}")
            print(f"[Main] 詳細堆疊追蹤:\n{traceback.format_exc()}")
            return 1

        # 運行應用程序
        record_diagnostic("qapplication_exec_started")
        print("[Main] 開始運行應用程序事件循環...")
        exit_code = app.exec()
        record_diagnostic("qapplication_exec_returned", exit_code=exit_code)
        print(f"[Main] 應用程序退出，退出碼: {exit_code}")
        # closeEvent 只會隱藏／接受主視窗；若把 QObject 留到 Python
        # interpreter shutdown，PySide6／Qt6 可能在 native teardown 卡住。
        _drain_qt_deferred_deletes(app, (window,))
        return int(exit_code)
    except Exception as e:
        record_exception("application_startup", e)
        if _startup_controller is not None:
            _cleanup_startup(app, _startup_controller)
        print(f"[Main] 錯誤：應用程序啟動失敗")
        print(f"[Main] 錯誤類型: {type(e).__name__}")
        print(f"[Main] 錯誤訊息: {str(e)}")
        print(f"[Main] 詳細堆疊追蹤:\n{traceback.format_exc()}")
        return 1
    finally:
        _startup_controller = previous_startup


if __name__ == "__main__":
    raise SystemExit(main())
