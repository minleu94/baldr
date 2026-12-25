"""MainWindow 服務組裝與路徑解析（沿用 application_bootstrap 與既有 service factory，無 ui_qt.main 反向依賴）。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QStandardPaths

from app_module.application_bootstrap import (
    ApplicationSettings,
    configured_daily_monthly_revenue_cohort_reader,
    configured_daily_monthly_revenue_exact_pin_reader_factory,
    configured_daily_monthly_revenue_series_reader_factory,
    configured_portfolio_calendar_acceptance_binding,
)
from app_module.backtest_service import BacktestService
from app_module.broker_flow_service import BrokerFlowService
from app_module.daily_market_research_screener import DailyMarketResearchScreenerService
from app_module.decision_continuity_controller import DecisionContinuityController
from app_module.decision_outcome_journey import DecisionOutcomeJourneyService
from app_module.decision_service_composition import build_decision_service_composition
from app_module.journal_service import JournalService
from app_module.paper_checkpoint_ui_composition import PaperCheckpointAccountInputs
from app_module.paper_portfolio_readiness_service import (
    DEFAULT_BENCHMARK_ID,
    DEFAULT_PORTFOLIO_ID,
    PaperPortfolioReadinessService,
)
from app_module.paper_portfolio_weekly_evidence_service import PaperPortfolioWeeklyEvidenceService
from app_module.personal_journal_paths import resolve_journal_storage_selection
from app_module.personal_paper_store_paths import PersonalPaperStorePaths
from app_module.personal_store_routes import PersonalStoreDomain, PersonalStoreMode, StoreIdentity
from app_module.personal_store_selection import resolve_personal_store_selection
from app_module.personal_watchlist_service import build_watchlist_service
from app_module.portfolio_condition_monitor import PortfolioConditionMonitor
from app_module.portfolio_research_initial_source import PortfolioResearchInitialSourceProvider
from app_module.portfolio_research_scenario_repository import PortfolioResearchScenarioRepository
from app_module.portfolio_research_scenario_workspace import PortfolioResearchScenarioWorkspace
from app_module.portfolio_service import PortfolioService
from app_module.position_health_exact_paper_scope import PositionHealthExactPaperScopeFactory
from app_module.position_health_saved_selection import SavedHealthSelectionStore
from app_module.position_health_transition_read_service import PositionHealthTransitionReadService
from app_module.research_session import ResearchSessionStore
from app_module.stock_research_report_service import StockResearchReportReadService
from app_module.strategy_version_service import StrategyVersionService
from app_module.universe_service import UniverseService
from app_module.update_service import UpdateService
from app_module.user_declared_holding_research import UserDeclaredHoldingResearchStore
from data_module.config import TWStockConfig
from data_module.phase3c_backfill_runner import configured_candidate_db_path
from app_module.stock_research_report_provider_adapters import (
    CurrentRestatedMLRegistryError,
    CurrentRestatedMLRunRegistry,
)
from data_module.ml_research_output_boundary import MLResearchOutputBoundaryError


def resolve_personal_policy_config_path(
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


@dataclass
class PersonalPortfolioServicesBundle:
    """私人持倉、Paper checkpoint 與配置研究服務的組裝結果。"""

    personal_store_selection: Any
    strategy_version_service: StrategyVersionService
    paper_checkpoint_account_inputs: Any
    paper_checkpoint_disabled_reason: str
    paper_checkpoint_account_service: Any
    portfolio_service: PortfolioService
    portfolio_view_kwargs: dict[str, Any]


def build_personal_portfolio_services(
    config: TWStockConfig,
    application_settings: ApplicationSettings,
) -> PersonalPortfolioServicesBundle:
    """沿既有單帳與私人路由契約建立持倉／Paper／配置研究服務；不建表或猜測身分。"""

    selection = resolve_personal_store_selection(config)
    settings_paper_error = getattr(
        application_settings, "paper_contract_artifacts_root_error", None
    )
    config_paper_error = getattr(config, "paper_contract_artifacts_root_error", None)
    if (
        settings_paper_error
        and settings_paper_error.startswith("未提供 PAPER_CONTRACT_ARTIFACTS_ROOT")
    ):
        settings_paper_error = config_paper_error or settings_paper_error

    # Main、回測版本服務與 Paper exact reader 共用同一個版本根。
    strategy_version_service = StrategyVersionService(config)
    (
        paper_checkpoint_account_inputs,
        paper_checkpoint_disabled_reason,
    ) = PaperCheckpointAccountInputs.from_selection(
        selection,
        contract_artifacts_root=getattr(config, "paper_contract_artifacts_root", None),
        disabled_reason=settings_paper_error or config_paper_error,
    )
    paper_checkpoint_account_service = (
        paper_checkpoint_account_inputs.build_account_service(strategy_version_service)
        if paper_checkpoint_account_inputs is not None
        else None
    )
    paper = selection.route(PersonalStoreDomain.PAPER, StoreIdentity(DEFAULT_PORTFOLIO_ID))
    paper_paths = PersonalPaperStorePaths.from_route(
        paper, portfolio_id=DEFAULT_PORTFOLIO_ID
    )
    output_root = Path(config.output_root).expanduser().absolute()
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
    portfolio_view_kwargs: dict[str, Any] = {
        "position_health_read_service": health_reader,
        "position_health_exact_scope_factory": exact_scope_factory,
        "saved_health_selection_store": selection_store,
    }
    scenario_workspace = None
    scenario_disabled = (
        "配置研究需明示 PERSONAL 或 LEGACY_READ_ONLY 私人 store；未自動建立或搬移來源。"
    )
    if selection.mode in (PersonalStoreMode.PERSONAL, PersonalStoreMode.LEGACY_READ_ONLY):
        scenario_workspace = PortfolioResearchScenarioWorkspace(
            PortfolioResearchScenarioRepository(
                route=selection.route(
                    PersonalStoreDomain.PORTFOLIO_RESEARCH,
                    StoreIdentity("portfolio-research"),
                ),
                personal_paths=selection.paths,
            ),
            initial_source_provider=(
                PortfolioResearchInitialSourceProvider(
                    paper_checkpoint_account_service, health_reader
                )
                if paper_checkpoint_account_service is not None
                else None
            ),
        )
        scenario_disabled = ""
    portfolio_view_kwargs.update(
        portfolio_research_workspace=scenario_workspace,
        portfolio_research_disabled_reason=scenario_disabled,
    )
    if selection.mode is PersonalStoreMode.LEGACY_COMPAT:
        portfolio_service = PortfolioService(config)
    else:
        actual = selection.route(PersonalStoreDomain.TRADES, StoreIdentity("default"))
        declared = selection.route(
            PersonalStoreDomain.DECLARED_HOLDINGS, StoreIdentity("default")
        )
        portfolio_service = PortfolioService(
            config, route=actual, personal_paths=selection.paths
        )
        shared = dict(
            output_root=config.output_root,
            route=paper,
            personal_paths=selection.paths,
            config=config,
            portfolio_id=paper.identity.key,
            benchmark_id=DEFAULT_BENCHMARK_ID,
        )
        portfolio_view_kwargs.update(
            {
                "user_declared_store": UserDeclaredHoldingResearchStore.from_route(
                    declared, personal_paths=selection.paths
                ),
                "user_declared_portfolio_id": declared.identity.key,
                "paper_readiness_service": PaperPortfolioReadinessService(**shared),
                "paper_weekly_evidence_service": PaperPortfolioWeeklyEvidenceService(
                    **shared
                ),
            }
        )
    return PersonalPortfolioServicesBundle(
        personal_store_selection=selection,
        strategy_version_service=strategy_version_service,
        paper_checkpoint_account_inputs=paper_checkpoint_account_inputs,
        paper_checkpoint_disabled_reason=paper_checkpoint_disabled_reason,
        paper_checkpoint_account_service=paper_checkpoint_account_service,
        portfolio_service=portfolio_service,
        portfolio_view_kwargs=portfolio_view_kwargs,
    )


@dataclass
class MainWindowServicesBundle:
    """MainWindow 啟動階段組裝完成的服務集合。"""

    config: TWStockConfig
    personal_policy_config_path: Path | None
    calendar_daily_acceptances: Any
    calendar_daily_acceptance_error: str
    daily_monthly_revenue_research_reader: Any
    daily_monthly_revenue_research_reader_factory: Any
    daily_monthly_revenue_research_exact_reader_factory: Any
    screening_service: Any
    industry_strength_service: Any
    regime_service: Any
    recommendation_service: Any
    update_service: UpdateService
    backtest_service: BacktestService
    broker_flow_service: BrokerFlowService
    research_session_store: ResearchSessionStore
    personal_portfolio: PersonalPortfolioServicesBundle
    journal_storage_selection: Any
    journal_service: JournalService
    decision_continuity_controller: DecisionContinuityController
    watchlist_service: Any
    watchlist_storage_status: Any
    universe_service: UniverseService | None
    stock_research_ml_registry: CurrentRestatedMLRunRegistry | None
    stock_research_ml_registry_warning: str | None
    daily_market_snapshot_root: Path | None
    daily_market_snapshot_cohort_id: str | None
    original_stock_ranking_root: Path | None
    daily_market_research_screener_service: DailyMarketResearchScreenerService
    stock_research_report_service: StockResearchReportReadService
    decision_outcome_journey_service: DecisionOutcomeJourneyService


def assemble_main_window_services(
    *,
    application_settings: ApplicationSettings,
    policy_config_path: str | Path | None = None,
    daily_market_snapshot_root: str | Path | None = None,
    daily_market_snapshot_cohort_id: str | None = None,
    original_stock_ranking_root: str | Path | None = None,
    monthly_revenue_availability_candidate_path: Callable[[], Path | None] | None = None,
    data_freshness_status_path: Callable[[TWStockConfig], Path | None] | None = None,
    on_startup_step: Callable[[str], None] | None = None,
    config_factory: Callable[[], TWStockConfig] = TWStockConfig,
    logger: logging.Logger | None = None,
) -> MainWindowServicesBundle:
    """依原本啟動順序組裝 MainWindow 核心服務並保留所有 fallback 語義。"""

    log = logger or logging.getLogger(__name__)
    step = on_startup_step or (lambda _label: None)

    step("正在讀取資料設定")
    config = config_factory()
    resolved_policy_path = resolve_personal_policy_config_path(
        policy_config_path,
        configured_path=getattr(config, "personal_model_policy_path", None),
    )

    calendar_daily_acceptances = None
    calendar_daily_acceptance_error = ""
    try:
        calendar_roots = tuple(
            Path(value)
            for name in (
                "data_root",
                "output_root",
                "personal_data_root",
                "personal_store_root",
                "personal_journal_root",
            )
            if (value := getattr(config, name, None)) is not None
        )
        calendar_binding = configured_portfolio_calendar_acceptance_binding(
            application_settings,
            protected_roots=calendar_roots,
        )
        if calendar_binding is not None:
            calendar_daily_acceptances = calendar_binding.trusted_acceptances
    except (OSError, TypeError, ValueError) as exc:
        calendar_daily_acceptance_error = (
            str(exc).splitlines()[0][:512] or type(exc).__name__
        )
        log.warning("日曆用途接受設定未載入：%s", calendar_daily_acceptance_error)

    step("正在建立分析服務")
    monthly_cohort_reader = configured_daily_monthly_revenue_cohort_reader(
        application_settings
    )
    monthly_series_factory = configured_daily_monthly_revenue_series_reader_factory(
        application_settings
    )
    daily_monthly_revenue_research_reader = (
        monthly_cohort_reader if monthly_series_factory is None else None
    )
    daily_monthly_revenue_research_exact_reader_factory = (
        configured_daily_monthly_revenue_exact_pin_reader_factory(application_settings)
    )
    if monthly_series_factory is not None:
        decision_services = build_decision_service_composition(
            config=config,
            daily_monthly_cohort_reader_factory=monthly_series_factory,
        )
    elif monthly_cohort_reader is None:
        decision_services = build_decision_service_composition(config=config)
    else:
        decision_services = build_decision_service_composition(
            config=config,
            daily_monthly_cohort_reader=monthly_cohort_reader,
        )

    candidate_path = (
        monthly_revenue_availability_candidate_path()
        if monthly_revenue_availability_candidate_path is not None
        else None
    )
    update_service = UpdateService(
        config,
        monthly_revenue_availability_candidate_path=candidate_path,
    )
    backtest_service = BacktestService(config)
    broker_flow_service = BrokerFlowService(config)
    research_session_store = ResearchSessionStore()

    personal_portfolio = build_personal_portfolio_services(config, application_settings)
    journal_storage_selection = resolve_journal_storage_selection(config)
    journal_service = JournalService(
        config,
        journal_paths=journal_storage_selection.paths,
        legacy_read_only=journal_storage_selection.legacy_read_only,
    )
    decision_continuity_controller = DecisionContinuityController(journal_service)

    watchlist_service = None
    watchlist_storage_status = None
    try:
        watchlist_service = build_watchlist_service(config)
        watchlist_storage_status = watchlist_service.get_storage_status()
    except Exception as exc:  # noqa: BLE001
        log.error(f"初始化觀察清單服務失敗: {exc}")
        watchlist_service = None
        print(f"警告：觀察清單服務初始化失敗，將使用空服務: {exc}")

    universe_service: UniverseService | None = None
    try:
        universe_service = UniverseService(config)
    except Exception as exc:  # noqa: BLE001
        log.error(f"初始化選股清單服務失敗: {exc}")
        universe_service = None
        print(f"警告：選股清單服務初始化失敗: {exc}")

    step("正在連接研究資料")
    stock_research_ml_registry: CurrentRestatedMLRunRegistry | None = None
    stock_research_ml_registry_warning: str | None = None
    try:
        stock_research_ml_registry = CurrentRestatedMLRunRegistry(
            repository_root=application_settings.ml_registry_repository_root,
        )
    except (CurrentRestatedMLRegistryError, MLResearchOutputBoundaryError) as exc:
        stock_research_ml_registry_warning = (
            "ML 模型登錄暫不可讀；個股規則研究仍可使用，ML 預測暫停。"
        )
        log.warning(
            "ML 研究登錄不可讀，將以規則研究模式啟動（%s）",
            type(exc).__name__,
        )

    resolved_snapshot_root = (
        Path(daily_market_snapshot_root).expanduser().resolve()
        if daily_market_snapshot_root is not None
        else None
    )
    resolved_cohort_id = (
        str(daily_market_snapshot_cohort_id).strip()
        if daily_market_snapshot_cohort_id is not None
        else None
    )
    resolved_ranking_root = (
        Path(original_stock_ranking_root).expanduser().resolve()
        if original_stock_ranking_root is not None
        else None
    )
    daily_market_research_screener_service = DailyMarketResearchScreenerService(
        config,
        snapshot_root=resolved_snapshot_root,
        original_ranking_root=resolved_ranking_root,
    )
    freshness_path = (
        data_freshness_status_path(config)
        if data_freshness_status_path is not None
        else None
    )
    stock_research_report_service = StockResearchReportReadService(
        config,
        portfolio_service=personal_portfolio.portfolio_service,
        portfolio_research_workspace=personal_portfolio.portfolio_view_kwargs.get(
            "portfolio_research_workspace"
        ),
        condition_monitor=PortfolioConditionMonitor(),
        ml_provider=stock_research_ml_registry,
        freshness_status_path=freshness_path,
        candidate_db_file=configured_candidate_db_path() if config.profile != "test" else None,
        daily_market_snapshot_root=resolved_snapshot_root,
        daily_market_snapshot_cohort_id=resolved_cohort_id,
    )
    decision_outcome_journey_service = DecisionOutcomeJourneyService.from_config(
        config,
        journal_path=(
            journal_service.store.journal_file
            if journal_storage_selection.paths is None
            else None
        ),
        journal_paths=journal_storage_selection.paths,
        legacy_journal_read_only=journal_storage_selection.legacy_read_only,
        portfolio_trades_path=personal_portfolio.portfolio_service.store.trades_file,
    )

    return MainWindowServicesBundle(
        config=config,
        personal_policy_config_path=resolved_policy_path,
        calendar_daily_acceptances=calendar_daily_acceptances,
        calendar_daily_acceptance_error=calendar_daily_acceptance_error,
        daily_monthly_revenue_research_reader=daily_monthly_revenue_research_reader,
        daily_monthly_revenue_research_reader_factory=monthly_series_factory,
        daily_monthly_revenue_research_exact_reader_factory=daily_monthly_revenue_research_exact_reader_factory,
        screening_service=decision_services.screening_service,
        industry_strength_service=decision_services.industry_strength_service,
        regime_service=decision_services.regime_service,
        recommendation_service=decision_services.recommendation_service,
        update_service=update_service,
        backtest_service=backtest_service,
        broker_flow_service=broker_flow_service,
        research_session_store=research_session_store,
        personal_portfolio=personal_portfolio,
        journal_storage_selection=journal_storage_selection,
        journal_service=journal_service,
        decision_continuity_controller=decision_continuity_controller,
        watchlist_service=watchlist_service,
        watchlist_storage_status=watchlist_storage_status,
        universe_service=universe_service,
        stock_research_ml_registry=stock_research_ml_registry,
        stock_research_ml_registry_warning=stock_research_ml_registry_warning,
        daily_market_snapshot_root=resolved_snapshot_root,
        daily_market_snapshot_cohort_id=resolved_cohort_id,
        original_stock_ranking_root=resolved_ranking_root,
        daily_market_research_screener_service=daily_market_research_screener_service,
        stock_research_report_service=stock_research_report_service,
        decision_outcome_journey_service=decision_outcome_journey_service,
    )
