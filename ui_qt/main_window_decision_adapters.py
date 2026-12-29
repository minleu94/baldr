"""MainWindow 決策工作台建構與快照更新適配器（明確依賴注入，不引用 MainWindow）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app_module.broker_flow_service import BrokerFlowService
from app_module.decision_desk_composition import build_decision_desk_composition
from app_module.decision_desk_service import (
    DecisionDeskSnapshotBuilder,
    SavedRecommendationDeskProvider,
)
from app_module.decision_desk_snapshot_repository import DecisionDeskSnapshotRepository
from app_module.decision_market_frame import DecisionMarketFrameLoader
from app_module.industry_strength_service import IndustryStrengthService
from app_module.market_breadth_service import (
    MarketBreadthService,
    SQLiteDailyPriceMarketBreadthProvider,
)
from app_module.market_data_visibility_service import MarketDataVisibilityService
from app_module.portfolio_alert_service import PortfolioAlertService
from app_module.portfolio_chip_service import PortfolioChipService
from app_module.portfolio_condition_monitor import PortfolioConditionMonitor
from app_module.relative_strength_liquidity_service import (
    RelativeStrengthLiquidityService,
    SQLiteDailyPriceRelativeStrengthLiquidityProvider,
)
from app_module.sector_rotation_service import (
    SectorRotationService,
    SQLiteIndustryIndexSectorRotationProvider,
)
from app_module.smart_money_semantic_service import SmartMoneySemanticService
from app_module.watchlist_trigger_service import (
    SQLiteRankingProvider,
    WatchlistServiceWatchlistProvider,
    WatchlistTriggerService,
)


def create_decision_desk_builder(
    *,
    config: Any,
    regime_service: Any,
    portfolio_service: Any,
    watchlist_service: Any,
    broker_flow_service: BrokerFlowService | None,
    smart_money_service: SmartMoneySemanticService | None,
    market_frame_loader: DecisionMarketFrameLoader | None,
    industry_strength_service: IndustryStrengthService | None,
) -> tuple[DecisionDeskSnapshotBuilder, DecisionMarketFrameLoader]:
    """組裝 DecisionDeskSnapshotBuilder 並回傳共用的 market_frame_loader。"""
    composition = build_decision_desk_composition(
        config=config,
        regime_service=regime_service,
        portfolio_service=portfolio_service,
        watchlist_service=watchlist_service,
        broker_flow_service=broker_flow_service,
        smart_money_service=smart_money_service,
        market_frame_loader=market_frame_loader,
        industry_strength_service=industry_strength_service,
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
    if getattr(config, "output_root", None) is not None:
        composition.builder.recommendation_provider = SavedRecommendationDeskProvider(config)
    return composition.builder, composition.market_frame_loader


def capture_latest_decision_desk_snapshot(
    *,
    builder: DecisionDeskSnapshotBuilder,
    config: Any,
    target_date: Any,
) -> Any:
    """依最新本機行情建立並保存今日共用決策快照（於背景執行緒呼叫）。"""
    from app_module.decision_desk_snapshot_storage_dtos import (
        build_stored_decision_desk_snapshot,
    )

    snapshot = builder.build_snapshot(target_date)
    stored = build_stored_decision_desk_snapshot(
        snapshot,
        decision_date=target_date.isoformat(),
    )
    writer = DecisionDeskSnapshotRepository(config, read_only=False)
    return writer.save_snapshot(stored)


def build_latest_theme_research_snapshot(*, config: Any, catalog_root: Path) -> Any:
    """依最新本機行情建立題材研究快照（於背景執行緒呼叫）。"""
    from app_module.theme_research_snapshot_builder import build_theme_research_snapshot

    return build_theme_research_snapshot(
        db_path=Path(config.db_file),
        mapping_csv=Path(config.meta_data_dir) / "industry_theme_stock_map.csv",
        catalog_root=catalog_root,
        overwrite=True,
    )


def bind_selected_journey_readers(
    *,
    portfolio_service: Any,
    journal_storage_selection: Any,
    journal_service: Any,
    journey_service: Any,
) -> None:
    """綁定已選定的持倉與日誌讀回介面至 DecisionOutcomeJourneyService。"""
    from app_module.stock_research_chart_marker_composition import (
        ChartMarkerSource,
        SelectedJournalReadAdapter,
        SelectedPortfolioTradeReadAdapter,
    )
    from app_module.stock_research_chart_marker_reader import StockChartMarkerRecordSource

    store = portfolio_service.store
    route = getattr(store, "route", None)
    if route is not None:
        journey_service.portfolio_trade_reader = SelectedPortfolioTradeReadAdapter(
            ChartMarkerSource(
                store.trades_file,
                StockChartMarkerRecordSource.ACTUAL_TRADES,
                store._io_custody.guard,
            ),
            account_id=route.identity.key,
        )
    paths = journal_storage_selection.paths
    if paths is not None:
        legacy = journal_storage_selection.legacy_read_only

        def guard(path: Path) -> Path:
            paths.assert_selected(path, legacy_read_only=legacy)
            return path

        journey_service.journal_reader = SelectedJournalReadAdapter(
            ChartMarkerSource(
                journal_service.store.journal_file,
                StockChartMarkerRecordSource.RECOMMENDATION_CONFIRMATIONS,
                guard,
            ),
            journal_paths=paths,
            legacy_read_only=legacy,
        )


def clear_stock_chart_markers(
    *,
    current_generation: int,
    worker: Any,
    workspace: Any,
) -> int:
    """取消舊圖表標記 worker 並清除報告視圖的標記 reader。"""
    next_generation = current_generation + 1
    if worker is not None:
        try:
            if worker.isRunning():
                worker.cancel(wait=False)
        except RuntimeError:
            pass
    if workspace is not None:
        workspace.report_view.set_chart_marker_reader(None, None)
    return next_generation
