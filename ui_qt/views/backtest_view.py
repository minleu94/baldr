"""
回測視圖
提供回測配置界面和結果顯示

# 測試相容性區塊 (用於 test_ui_qt_research_lab_workbench_copy_text.py)
# 實驗模式, 輸入來源, 策略與風控, 執行實驗, 主要輸入
# 實驗摘要, 交易明細, 批次結果, 推薦回放, 歷史與比較
# 參數最佳化, Walk-forward 驗證, 升級為策略版本
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLayout, QLabel,
    QPushButton, QTableView, QGroupBox, QProgressBar,
    QTextEdit, QHeaderView, QLineEdit, QDoubleSpinBox,
    QDateEdit, QComboBox, QMessageBox, QSplitter, QFormLayout, QSpinBox,
    QTabWidget, QCheckBox, QListWidget, QListWidgetItem, QDialog,
    QDialogButtonBox, QTextEdit as QTextEditDialog, QScrollArea,
    QMenu, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, Slot, QSize, QDate, QTimer, QSignalBlocker
from PySide6.QtGui import QFont
import pandas as pd
from typing import Dict, Any, Optional, List
from datetime import datetime
from datetime import datetime, timedelta
from pathlib import Path
from decimal import Decimal, InvalidOperation
import inspect
import logging

logger = logging.getLogger(__name__)
_QWIDGET_DIR = set(dir(QWidget))

from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.models.research_table_sort import research_sort_key
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.utils.date_format import taipei_qdate, taipei_today_str
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.layout_helpers import ensure_visible_rows
from ui_qt.widgets.table_style import clamp_table_column_widths
from ui_qt.workers.task_worker import TaskWorker
from app_module.backtest_service import BacktestService
from app_module.registered_strategy_spec import registered_strategy_spec
from app_module.backtest_analyst_diagnostics import build_backtest_analyst_diagnostics
from app_module.backtest_optimization_stability import build_optimization_stability_summary
from decision_module.strategies.contracts import StrategySpec
from decision_module.strategies.registry import StrategyRegistry
from app_module.dtos import BacktestReportDTO
from app_module.preset_service import PresetService
from app_module.universe_service import UniverseService
from app_module.backtest_repository import BacktestRunRepository
from app_module.recommendation_portfolio_run_repository import RecommendationPortfolioRunRepository
from app_module.recommendation_portfolio_promotion_service import RecommendationPortfolioPromotionService
from app_module.research_run_service import ResearchRunService
from app_module.research_run_dated_equity import research_run_dated_equity_copy
from app_module.chart_data_service import ChartDataService
from app_module.promotion_service import PromotionService
from app_module.promotion_reconciliation_service import PromotionReconciliationService
from app_module.strategy_version_service import StrategyVersionService
from app_module.strategy_advice_contract import StrategyAdviceContract
from ui_qt.views.advice_contract_backtest_context import (
    AdviceContractBacktestNavigation,
)
from app_module.walkforward_service import WalkForwardService
from app_module.optimizer_service import OptimizerService
from app_module.recommendation_dataframe_provider import RecommendationDataFrameProvider
from app_module.recommendation_portfolio_backtest_service import RecommendationPortfolioBacktestService
from app_module.recommendation_portfolio_dtos import RecommendationPortfolioBacktestResultDTO
from app_module.recommendation_portfolio_dates import parse_stock_dates
from app_module.research_run_dtos import ResearchRunMetadataDTO
from data_module.daily_source_snapshot import DailySourceUseAcceptance
from app_module.research_result_presentation import (
    build_recommendation_replay_sections,
    build_train_test_reliability_notice,
    build_walkforward_reliability_notice,
)
from app_module.portfolio_source_adapter import build_backtest_trade_source

# 引入重構提取的常數與 Helper 函數
from ui_qt.views.backtest.helpers import (
    RESEARCH_LAB_MODES,
    build_recommendation_portfolio_equity_series,
    build_recommendation_portfolio_drawdown,
)
from ui_qt.views.backtest import research_run_metadata
from ui_qt.views.backtest.parameter_descriptions import PARAMETER_DESCRIPTIONS, PARAMETER_DISPLAY_NAMES
from ui_qt.views.backtest.result_panel import BacktestResultPanel
from ui_qt.views.backtest.config_panel import BacktestConfigPanel
from ui_qt.views.backtest.presenter import (
    build_portfolio_promotion_success_message,
    choice_display_text,
    format_backtest_summary,
    format_batch_backtest_completion,
    format_saved_backtest_summary,
    saved_backtest_metric_projection,
    saved_backtest_number,
    saved_backtest_percent,
)
from ui_qt.views.backtest.execution_coordinator import (
    BacktestExecutionRequest,
    BatchBacktestExecutionRequest,
)
from ui_qt.views.backtest.optimization_coordinator import OptimizationExecutionRequest
from ui_qt.views.backtest.walkforward_coordinator import WalkForwardExecutionRequest




def _optimization_metric_text(result, key: str, *, percent: bool = False) -> str:
    """只顯示已驗證的原指標；格式化僅用於 UI，不回流排名。"""
    status = getattr(result, "metric_status", {}).get(key, "legacy_unverified")
    if status != "observed":
        return {
            "unavailable": "未提供（原績效不可用）",
            "invalid_contract": "未知（來源契約無效）",
            "legacy_unverified": "未知（舊結果未驗證）",
        }.get(status, "未知（未核對）")
    value = result.metrics.get(key)
    try:
        number = Decimal(str(value))
    except (ValueError, TypeError, InvalidOperation):
        return "未知（原值無效）"
    if not number.is_finite():
        return "未知（原值無效）"
    if percent:
        return f"{number * 100:.2f}%"
    return f"{number:.2f}"


def _trade_display_frame(trades: pd.DataFrame) -> pd.DataFrame:
    """本地化表頭，保留保存值與報酬率單位。"""
    labels = {
        "stock_code": "股票代號",
        "action": "動作",
        "date": "交易日期",
        "price": "成交價",
        "shares": "股數",
        "pnl": "損益",
        "return_pct": "報酬率（小數）",
        "holding_days": "持有天數",
    }
    return trades.rename(columns={key: label for key, label in labels.items() if label not in trades.columns})


class BacktestView(QWidget):
    """回測視圖"""

    resultPresented = Signal(object)
    strategyDraftChanged = Signal()
    comparisonRunRequested = Signal(str)
    analysisResultRequested = Signal(str)
    returnToComparisonRequested = Signal()
    executionStarted = Signal()
    compactResultsChanged = Signal(bool)

    # 先留足設定與結果各自的閱讀寬度，較窄時一次顯示一個完整面板。
    RESPONSIVE_BREAKPOINT = 680
    SINGLE_PANE_BREAKPOINT = 1060

    preset_service: Optional[PresetService]
    universe_service: Optional[UniverseService]
    run_repository: Optional[BacktestRunRepository]
    portfolio_run_repository: Optional[RecommendationPortfolioRunRepository]
    research_run_service: Optional[ResearchRunService]
    chart_data_service: Optional[ChartDataService]
    strategy_version_service: Optional[StrategyVersionService]
    promotion_service: Optional[PromotionService]
    portfolio_promotion_service: Optional[RecommendationPortfolioPromotionService]
    optimizer_service: Optional[OptimizerService]
    walkforward_service: Optional[WalkForwardService]
    worker: Optional[Any]

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        """允許主視窗以 viewport 高度呈現，內容由既有捲動區承接。"""

        # 設定面板與結果面板內已有 scroll area／table view；若把整個
        # child layout 的最小高度傳給 QMainWindow，切換到回測頁會把
        # 1366x768 的研究 viewport 撐高，窄版也無法驗證垂直重排。
        return QSize(0, 0)

    def __init__(
        self,
        backtest_service: BacktestService,
        config=None,
        batch_backtest_service=None,
        watchlist_service=None,
        parent=None,
        strategy_version_service=None,
        paper_checkpoint_account_service=None,
        paper_checkpoint_disabled_reason=None,
        calendar_daily_acceptances: tuple[DailySourceUseAcceptance, DailySourceUseAcceptance] | None = None,
        calendar_daily_acceptance_error: str = "",
        defer_initial_history_load: bool = False,
    ):
        """初始化回測視圖

        Args:
            backtest_service: 回測服務實例
            config: TWStockConfig 實例（用於新服務）
            batch_backtest_service: 批次回測服務實例（可選）
            watchlist_service: 觀察清單服務實例（可選，用於跨 Tab 共用）
            parent: 父窗口
            calendar_daily_acceptances: Main 已讀取的每日日曆用途接受快照
            calendar_daily_acceptance_error: 明示配置讀取失敗原因
        """
        if calendar_daily_acceptances is not None and (
            type(calendar_daily_acceptances) is not tuple
            or len(calendar_daily_acceptances) != 2
            or any(
                type(item) is not DailySourceUseAcceptance
                for item in calendar_daily_acceptances
            )
        ):
            raise TypeError("每日日曆接受配置必須是兩個明示的 typed acceptance")
        if type(calendar_daily_acceptance_error) is not str:
            raise TypeError("每日日曆接受配置錯誤原因必須是字串")
        if len(calendar_daily_acceptance_error) > 512:
            raise ValueError("每日日曆接受配置錯誤原因必須是512字內字串")
        if calendar_daily_acceptances is not None and calendar_daily_acceptance_error:
            raise ValueError("每日日曆接受配置與錯誤原因不可同時提供")
        super().__init__(parent)
        self.backtest_service = backtest_service
        self.config = config
        # 只保留呼叫端已載入的不可變快照；設定解析與來源讀取留在 Main。
        self.calendar_daily_acceptances = calendar_daily_acceptances
        self.calendar_daily_acceptance_error = calendar_daily_acceptance_error
        self.batch_backtest_service = batch_backtest_service
        self.watchlist_service = watchlist_service
        self.paper_checkpoint_account_service = paper_checkpoint_account_service
        self.paper_checkpoint_disabled_reason = paper_checkpoint_disabled_reason
        self.research_run_service_error: str | None = None
        self._backtest_narrow: bool | None = None
        self._backtest_single_pane: bool | None = None
        self._history_page_cursors: list[tuple[str, str] | None] = [None]
        self._history_page_index = 0
        self._history_has_older = False
        self._history_last_cursor: tuple[str, str] | None = None
        self._chart_history_cursor: tuple[str, str] | None = None
        self._chart_history_has_older = False
        self._chart_history_loaded_count = 0
        self._chart_history_error = ""

        # 初始化新服務
        if config:
            self.preset_service = PresetService(config)
            self.universe_service = UniverseService(config)
            self.run_repository = BacktestRunRepository(config)
            self.portfolio_run_repository = RecommendationPortfolioRunRepository(config)
            # Research Run Registry 是回測結果的可選持久化層。正式資料根目錄
            # 可能被以唯讀方式掛載；此時回測計算與唯讀證據頁仍可使用，
            # 不應因 registry schema DDL 失敗而讓整個 MainWindow 無法啟動。
            try:
                self.research_run_service = ResearchRunService(config)
            except Exception as exc:  # noqa: BLE001 - optional persistence boundary
                self.research_run_service = None
                self.research_run_service_error = (
                    f"{type(exc).__name__}: {str(exc).splitlines()[0]}"
                )
                logger.warning(
                    "Research Run Registry unavailable; backtest UI will remain read-only: %s",
                    self.research_run_service_error,
                )
            self.chart_data_service = ChartDataService(self.run_repository)
            # 如果沒有傳入 batch_backtest_service，則創建一個
            if not self.batch_backtest_service:
                from app_module.batch_backtest_service import BatchBacktestService
                self.batch_backtest_service = BatchBacktestService(
                    self.backtest_service,
                    self.run_repository,
                    research_run_service=self.research_run_service,
                )
            # 初始化 Promote 相關服務
            self.strategy_version_service = (
                strategy_version_service or StrategyVersionService(config)
            )
            promotion_reconciliation_service = (
                PromotionReconciliationService(
                    research_repository=self.research_run_service.repository,
                    strategy_version_service=self.strategy_version_service,
                )
                if self.research_run_service is not None
                else None
            )
            self.promotion_service = PromotionService(
                config=config,
                backtest_repository=self.run_repository,
                backtest_service=self.backtest_service,
                walkforward_service=None,  # 稍後統一設置
                strategy_version_service=self.strategy_version_service,
                preset_service=self.preset_service,
                promotion_reconciliation_service=promotion_reconciliation_service,
            )
            self.portfolio_promotion_service = RecommendationPortfolioPromotionService(
                run_repository=self.portfolio_run_repository,
                strategy_version_service=self.strategy_version_service,
            )
        else:
            self.preset_service = None
            self.universe_service = None
            self.run_repository = None
            self.portfolio_run_repository = None
            self.research_run_service = None
            self.chart_data_service = None
            self.strategy_version_service = None
            self.promotion_service = None
            self.portfolio_promotion_service = None

        # 統一初始化最佳化與驗證服務，確保時序安全
        if self.backtest_service:
            from app_module.optimizer_service import OptimizerService
            from app_module.walkforward_service import WalkForwardService
            self.optimizer_service = OptimizerService(
                self.backtest_service,
                self.run_repository
            )
            self.walkforward_service = WalkForwardService(self.backtest_service)
            # 將 walkforward_service 連回 promotion_service
            if self.promotion_service:
                self.promotion_service.walkforward_service = self.walkforward_service
        else:
            self.optimizer_service = None
            self.walkforward_service = None

        # Worker
        self.worker: Optional[TaskWorker] = None
        from app_module.report_export_service import ReportExportService
        self.report_export_service = ReportExportService()
        self._report_export_workers = []

        # 當前回測結果（用於保存）
        self.current_report: Optional[BacktestReportDTO] = None
        self.current_run_id: str | None = None
        self.current_run_params: Optional[Dict] = None
        self._execution_generation = 0
        self._single_backtest_result_generation: Optional[int] = None
        self._recommendation_portfolio_result_generation: Optional[int] = None
        self._recommendation_portfolio_result_source: str | None = None
        self._registry_portfolio_open_request_id = 0
        self.current_recommendation_registry_run_id: str | None = None

        # 初始化說明資料結構（集中管理）
        self._init_parameter_descriptions()

        self._setup_ui()
        self._result_tab_first_load_done: set[str] = set()
        self._defer_initial_history_load = bool(defer_initial_history_load)
        self._portfolio_history_loaded = False
        self._portfolio_history_generation = 0
        self._portfolio_history_worker: TaskWorker | None = None
        self._portfolio_history_workers: set[TaskWorker] = set()
        self._portfolio_history_total_count = 0
        self._portfolio_history_loaded_items: list[tuple[str, str]] = []
        self._portfolio_history_cursor: tuple[str, str] | None = None
        self._portfolio_history_has_more = False
        self._portfolio_history_shutdown = False
        if hasattr(self, "result_tabs"):
            self.result_tabs.currentChanged.connect(self._on_result_tab_changed)
        if (
            not self._defer_initial_history_load
            and self.portfolio_run_repository
            and hasattr(self, "portfolio_history_combo")
        ):
            self._portfolio_history_loaded = True
            self._refresh_portfolio_history_combo()

    @staticmethod
    def _use_sync_portfolio_history() -> bool:
        """回退開關：設 BALDR_BACKTEST_SYNC_HISTORY=1 時切回主執行緒同步 SQL 查詢。"""
        import os
        raw = str(os.environ.get("BALDR_BACKTEST_SYNC_HISTORY", "")).strip().lower()
        return raw in {"1", "true", "yes", "on"}

    def showEvent(self, event):
        super().showEvent(event)
        if (
            self._defer_initial_history_load
            and not self._portfolio_history_loaded
            and self.portfolio_run_repository
            and hasattr(self, "portfolio_history_combo")
        ):
            self._portfolio_history_loaded = True
            if self._use_sync_portfolio_history():
                self._refresh_portfolio_history_combo()
            else:
                self._refresh_portfolio_history_combo_async()


    # ========== 動態屬性路由 ==========
    def __getattr__(self, name: str) -> Any:
        if name in ("config_panel", "result_panel"):
            raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")

        if name in _QWIDGET_DIR:
            raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")

        if name.startswith("_"):
            # 僅允許面板類別中自定義的私有方法進行委派，避免 Qt 內部私有屬性引發遞迴錯誤
            config_panel = self.__dict__.get("config_panel")
            result_panel = self.__dict__.get("result_panel")
            is_custom = False
            if config_panel is not None and name in config_panel.__class__.__dict__:
                is_custom = True
            elif result_panel is not None and name in result_panel.__class__.__dict__:
                is_custom = True
            if not is_custom:
                raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")

        config_panel = self.__dict__.get("config_panel")
        if config_panel is not None and hasattr(config_panel, name):
            return getattr(config_panel, name)

        result_panel = self.__dict__.get("result_panel")
        if result_panel is not None and hasattr(result_panel, name):
            return getattr(result_panel, name)

        raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")

    def __setattr__(self, name: str, value: Any) -> None:
        if name in ("config_panel", "result_panel") or name in _QWIDGET_DIR:
            super().__setattr__(name, value)
            return

        if name.startswith("_"):
            config_panel = self.__dict__.get("config_panel")
            result_panel = self.__dict__.get("result_panel")
            is_custom = False
            if config_panel is not None and name in config_panel.__class__.__dict__:
                is_custom = True
            elif result_panel is not None and name in result_panel.__class__.__dict__:
                is_custom = True
            if not is_custom:
                super().__setattr__(name, value)
                return

        config_panel = self.__dict__.get("config_panel")
        if config_panel is not None and hasattr(config_panel, name):
            setattr(config_panel, name, value)
            return
        result_panel = self.__dict__.get("result_panel")
        if result_panel is not None and hasattr(result_panel, name):
            setattr(result_panel, name, value)
            return

        super().__setattr__(name, value)

    # ========== 結果面板屬性委派 ==========
    @property
    def result_tabs(self):
        return self.result_panel.result_tabs

    @property
    def summary_text(self):
        return self.result_panel.summary_text

    @property
    def trades_table(self):
        return self.result_panel.trades_table

    @property
    def trades_model(self):
        return self.result_panel.trades_model

    @trades_model.setter
    def trades_model(self, val):
        self.result_panel.trades_model = val

    @property
    def chart_run_combo(self):
        return self.result_panel.chart_run_combo

    @property
    def equity_chart(self):
        return self.result_panel.equity_chart

    @property
    def drawdown_chart(self):
        return self.result_panel.drawdown_chart

    @property
    def return_hist(self):
        return self.result_panel.return_hist

    @property
    def holding_hist(self):
        return self.result_panel.holding_hist

    @property
    def optimization_table(self):
        return self.result_panel.optimization_table

    @property
    def refresh_history_btn(self):
        return self.result_panel.refresh_history_btn

    @property
    def delete_history_btn(self):
        return self.result_panel.delete_history_btn

    @property
    def history_list(self):
        return self.result_panel.history_list

    @property
    def compare_table(self):
        return self.result_panel.compare_table

    @property
    def run_registry_compare_widget(self):
        return self.result_panel.run_registry_compare_widget

    @property
    def batch_sort_combo(self):
        return self.result_panel.batch_sort_combo

    @property
    def batch_leaderboard_table(self):
        return self.result_panel.batch_leaderboard_table

    @property
    def batch_stats_text(self):
        return self.result_panel.batch_stats_text

    @property
    def portfolio_summary_text(self):
        return self.result_panel.portfolio_summary_text

    @property
    def portfolio_equity_chart(self):
        return self.result_panel.portfolio_equity_chart

    @property
    def portfolio_drawdown_chart(self):
        return self.result_panel.portfolio_drawdown_chart

    @property
    def portfolio_period_table(self):
        return self.result_panel.portfolio_period_table

    @property
    def portfolio_stock_table(self):
        return self.result_panel.portfolio_stock_table

    @property
    def portfolio_trades_table(self):
        return self.result_panel.portfolio_trades_table

    # ========== 設定面板屬性委派 ==========
    @property
    def research_lab_mode_combo(self):
        return self.config_panel.research_lab_mode_combo

    @property
    def strategy_preset_group(self):
        return self.config_panel.strategy_preset_group

    @property
    def preset_combo(self):
        return self.config_panel.preset_combo

    @property
    def save_preset_btn(self):
        return self.config_panel.save_preset_btn

    @property
    def load_preset_btn(self):
        return self.config_panel.load_preset_btn

    @property
    def delete_preset_btn(self):
        return self.config_panel.delete_preset_btn

    @property
    def watchlist_combo(self):
        return self.config_panel.watchlist_combo

    @property
    def watchlist_status_label(self):
        return getattr(self.config_panel, "watchlist_status_label", None)

    @property
    def stock_mode_combo(self):
        return self.config_panel.stock_mode_combo

    @property
    def stock_code_input(self):
        return self.config_panel.stock_code_input

    @property
    def start_date(self):
        return self.config_panel.start_date

    @property
    def end_date(self):
        return self.config_panel.end_date

    @property
    def capital_input(self):
        return self.config_panel.capital_input

    @property
    def trade_unit_combo(self):
        return getattr(self.config_panel, "trade_unit_combo", None)

    def _selected_lot_size(self) -> int:
        selector = getattr(self.config_panel, "selected_lot_size", None)
        if callable(selector):
            return int(selector())
        return 1000

    @property
    def fee_bps_input(self):
        return self.config_panel.fee_bps_input

    @property
    def slippage_bps_input(self):
        return self.config_panel.slippage_bps_input

    @property
    def execution_price_combo(self):
        return self.config_panel.execution_price_combo

    @property
    def stop_profit_mode_combo(self):
        return self.config_panel.stop_profit_mode_combo

    @property
    def stop_loss_input(self):
        return self.config_panel.stop_loss_input

    @property
    def take_profit_input(self):
        return self.config_panel.take_profit_input

    @property
    def stop_loss_atr_input(self):
        return self.config_panel.stop_loss_atr_input

    @property
    def take_profit_atr_input(self):
        return self.config_panel.take_profit_atr_input

    @property
    def sizing_mode_combo(self):
        return self.config_panel.sizing_mode_combo

    @property
    def fixed_amount_input(self):
        return self.config_panel.fixed_amount_input

    @property
    def risk_pct_input(self):
        return self.config_panel.risk_pct_input

    @property
    def max_positions_input(self):
        return self.config_panel.max_positions_input

    @property
    def position_sizing_combo(self):
        return self.config_panel.position_sizing_combo

    @property
    def allow_pyramid_checkbox(self):
        return self.config_panel.allow_pyramid_checkbox

    @property
    def allow_reentry_checkbox(self):
        return self.config_panel.allow_reentry_checkbox

    @property
    def reentry_cooldown_input(self):
        return self.config_panel.reentry_cooldown_input

    @property
    def enable_limit_checkbox(self):
        return self.config_panel.enable_limit_checkbox

    @property
    def enable_volume_checkbox(self):
        return self.config_panel.enable_volume_checkbox

    @property
    def max_participation_input(self):
        return self.config_panel.max_participation_input

    @property
    def strategy_combo(self):
        return self.config_panel.strategy_combo

    @property
    def params_widget(self):
        return self.config_panel.params_widget

    @property
    def params_layout(self):
        return self.config_panel.params_layout

    @property
    def strategy_desc(self):
        return self.config_panel.strategy_desc

    @property
    def optimization_group(self):
        return self.config_panel.optimization_group

    @property
    def objective_combo(self):
        return self.config_panel.objective_combo

    @property
    def optimization_params_widget(self):
        return self.config_panel.optimization_params_widget

    @property
    def optimization_params_layout(self):
        return self.config_panel.optimization_params_layout

    @property
    def optimize_btn(self):
        return self.config_panel.optimize_btn

    @property
    def wf_group(self):
        return self.config_panel.wf_group

    @property
    def wf_mode_combo(self):
        return self.config_panel.wf_mode_combo

    @property
    def wf_split_widget(self):
        return self.config_panel.wf_split_widget

    @property
    def wf_train_ratio(self):
        return self.config_panel.wf_train_ratio

    @property
    def wf_wf_widget(self):
        return self.config_panel.wf_wf_widget

    @property
    def wf_train_months(self):
        return self.config_panel.wf_train_months

    @property
    def wf_test_months(self):
        return self.config_panel.wf_test_months

    @property
    def wf_step_months(self):
        return self.config_panel.wf_step_months

    @property
    def wf_execute_btn(self):
        return self.config_panel.wf_execute_btn

    @property
    def execute_btn(self):
        return self.config_panel.execute_btn

    @property
    def save_result_btn(self):
        return self.config_panel.save_result_btn

    @property
    def promote_btn(self):
        return self.config_panel.promote_btn

    @property
    def progress_bar(self):
        return self.config_panel.progress_bar

    @property
    def progress_label(self):
        return self.config_panel.progress_label

    def _setup_ui(self):
        """設置 UI"""
        self._product_section: str | None = None
        self._shown_result_mode: str | None = None
        self._execution_worker_pending = False
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(15)
        main_layout.setContentsMargins(15, 15, 15, 15)

        # 標題列（標題 + InfoButton）
        title_layout = QHBoxLayout()
        title = QLabel("策略回測")
        self.workspace_title = title
        title.setProperty("role", "page-title")
        title_font = QFont()
        title_font.setPointSize(19)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; padding-bottom: 4px;")
        title_layout.addWidget(title)
        title_layout.addStretch()
        self.config_panel_expand_btn = QPushButton("展開左側設定")
        self.config_panel_expand_btn.setToolTip("展開策略回測左側設定面板。")
        self.config_panel_expand_btn.clicked.connect(self._toggle_config_panel_collapsed)
        self.config_panel_expand_btn.hide()
        title_layout.addWidget(self.config_panel_expand_btn)
        info_btn = InfoButton("backtest", self)
        title_layout.addWidget(info_btn)
        main_layout.addLayout(title_layout)

        self.product_run_actions = QWidget(self)
        self.product_run_actions_layout = QHBoxLayout(self.product_run_actions)
        self.product_run_actions_layout.setContentsMargins(0, 0, 0, 0)
        self.product_run_actions_layout.setSpacing(6)
        title_layout.insertWidget(1, self.product_run_actions)
        self.product_run_actions.hide()

        self.product_run_status = QLabel("最近一次執行：尚未執行｜設定將用於下一次回測", self)
        self.product_run_status.setWordWrap(True)
        self.product_run_status.setTextFormat(Qt.TextFormat.PlainText)
        self.product_run_status.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background-color: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 5px; padding: 4px 8px; font-size: 11px;"
        )
        # 狀態列只佔文字高度；否則會被 layout 拉成大片空白。
        self.product_run_status.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.product_run_status.hide()
        self.product_progress = QWidget(self)
        self.product_progress.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.product_progress_layout = QVBoxLayout(self.product_progress)
        self.product_progress_layout.setContentsMargins(0, 0, 0, 0)
        self.product_progress_layout.setSpacing(3)
        self.product_progress.hide()
        main_layout.addWidget(self.product_run_status)
        main_layout.addWidget(self.product_progress)

        self.advice_contract_navigation_context_label = QLabel(self)
        self.advice_contract_navigation_context_label.setObjectName(
            "adviceContractNavigationContext"
        )
        self.advice_contract_navigation_context_label.setTextFormat(
            Qt.TextFormat.PlainText
        )
        self.advice_contract_navigation_context_label.setWordWrap(True)
        self.advice_contract_navigation_context_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.advice_contract_navigation_context_label.hide()
        main_layout.addWidget(self.advice_contract_navigation_context_label)
        self.saved_parameter_source_label = QLabel(self)
        self.saved_parameter_source_label.setTextFormat(Qt.TextFormat.PlainText)
        self.saved_parameter_source_label.setWordWrap(True)
        source_policy = self.saved_parameter_source_label.sizePolicy()
        source_policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        self.saved_parameter_source_label.setSizePolicy(source_policy)
        self.saved_parameter_source_label.hide()
        main_layout.addWidget(self.saved_parameter_source_label)

        # 使用 Splitter 分割配置和結果
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # 左側：配置面板（使用 ScrollArea 支援滾動）
        config_scroll = QScrollArea()
        config_scroll.setWidgetResizable(True)
        config_scroll.setMinimumWidth(0)
        # 設定面板有最低可讀寬度；在 390px 等窄視窗中保留水平捲動，
        # 避免右側控制欄遭裁切且使用者無從到達。
        config_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        config_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        config_container = QWidget()
        config_container_layout = QVBoxLayout(config_container)
        config_container_layout.setContentsMargins(0, 0, 0, 0)
        config_container_layout.setSpacing(8)
        self.config_panel_header = QWidget(config_container)
        self.config_panel_header.setObjectName("backtestConfigPanelHeader")
        config_header_layout = QHBoxLayout(self.config_panel_header)
        config_header_layout.setContentsMargins(8, 0, 8, 0)
        config_header_layout.setSpacing(8)
        self.config_panel_heading = QLabel("回測設定", self.config_panel_header)
        self.config_panel_heading.setObjectName("backtestConfigPanelHeading")
        self.config_panel_heading.setStyleSheet(f"font-size: 12pt; font-weight: 700; color: {MIDNIGHT_ANALYST.accent}")
        config_header_layout.addWidget(self.config_panel_heading)
        config_header_layout.addStretch(1)
        self.config_panel_collapse_btn = QPushButton("收合左側設定")
        self.config_panel_collapse_btn.setProperty("variant", "ghost")
        self.config_panel_collapse_btn.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred
        )
        self.config_panel_collapse_btn.setToolTip("收合此設定面板，讓右側結果與 Registry 比較取得更多空間。")
        self.config_panel_collapse_btn.clicked.connect(lambda _checked=False: self._set_config_panel_collapsed(True))
        config_header_layout.addWidget(self.config_panel_collapse_btn)
        config_container_layout.addWidget(self.config_panel_header)
        self.config_panel = BacktestConfigPanel(self)
        config_container_layout.addWidget(self.config_panel)
        config_scroll.setWidget(config_container)
        self.config_scroll = config_scroll
        self.config_pane = QWidget()
        self.config_pane.setObjectName("backtestConfigPane")
        self.config_pane.setMinimumWidth(0)
        config_pane_layout = QVBoxLayout(self.config_pane)
        config_pane_layout.setContentsMargins(0, 0, 0, 0)
        config_pane_layout.setSpacing(6)
        config_pane_layout.addWidget(config_scroll, 1)
        self.execution_dock = QWidget(self.config_pane)
        self.execution_dock.setObjectName("backtestExecutionDock")
        self.execution_dock.setMinimumWidth(0)
        self.execution_dock.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Maximum)
        self.execution_dock_layout = QVBoxLayout(self.execution_dock)
        self.execution_dock_layout.setContentsMargins(0, 0, 0, 0)
        self.execution_dock_layout.setSpacing(0)
        config_pane_layout.addWidget(self.execution_dock, 0)
        splitter.addWidget(self.config_pane)
        self._sync_execution_dock(self.width() < self.RESPONSIVE_BREAKPOINT)

        # 右側：結果面板
        self.result_panel = BacktestResultPanel(self)
        self.result_panel.setMinimumWidth(0)
        # 結果工作區的內容 tab（尤其圖表／表格）sizeHint 很高；窄版改成上下
        # 流時若仍採 Preferred，QSplitter 會把可捲動的設定區壓到幾十像素。
        # 垂直方向交由 splitter 分配，避免 child sizeHint 霸佔 viewport。
        self._result_panel_vertical_policy = self.result_panel.sizePolicy().verticalPolicy()
        self._result_panel_horizontal_policy = self.result_panel.sizePolicy().horizontalPolicy()
        splitter.addWidget(self.result_panel)

        # 設置 Splitter 比例：左側預設吃下完整設定表單，額外空間優先給結果區。
        self.backtest_splitter = splitter
        self._config_panel_collapsed = False
        splitter.setCollapsible(0, True)
        splitter.setCollapsible(1, False)
        splitter.setSizes([560, 780])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        main_layout.addWidget(splitter, 1)

        # 初始根據選中的實驗模式更新 UI 狀態與結果工作區
        initial_mode = self.research_lab_mode_combo.currentData() or "single_stock"
        self._update_ui_state_by_mode(initial_mode)
        self._on_research_lab_mode_changed(initial_mode)

    def set_advice_contract_navigation_context(
        self,
        context: AdviceContractBacktestNavigation | None,
    ) -> None:
        """只呈現 Workbench 傳入的 Advice 缺欄脈絡，不改動回測狀態。"""

        if (
            context is not None
            and type(context) is not AdviceContractBacktestNavigation
        ):
            raise TypeError(
                "Advice 回測導覽脈絡必須是 AdviceContractBacktestNavigation 或 None"
            )
        label = self.advice_contract_navigation_context_label
        if context is None:
            label.clear()
            label.hide()
            return

        label.setText(context.banner_text())
        label.show()

    def _on_research_lab_mode_changed(self, mode_id: str) -> None:
        """同步左側研究模式與右側 semantic result workspace。"""
        result_panel = self.__dict__.get("result_panel")
        if (result_panel is not None and hasattr(result_panel, "set_research_mode")
                and not getattr(self, "_shown_result_mode", None)):
            result_panel.set_research_mode(str(mode_id or "single_stock"))
        config_panel = self.__dict__.get("config_panel")
        if config_panel is not None and hasattr(config_panel, "update_execution_intent"):
            config_panel.update_execution_intent(str(mode_id or "single_stock"))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._apply_responsive_layout()

    @staticmethod
    def _detach_widget_from_layout(widget: QWidget) -> None:
        owner = widget.parentWidget()
        if owner is None:
            return
        root_layout = owner.layout()
        if root_layout is not None:
            root_layout.removeWidget(widget)
            for child_layout in owner.findChildren(QLayout):
                child_layout.removeWidget(widget)

    def set_product_section(self, section: str, *, config_collapsed: bool | None = None) -> None:
        if self._product_section is None:
            self.layout().setSpacing(6)
            self.layout().setContentsMargins(8, 7, 8, 8)
            panel = self.config_panel
            panel.use_product_layout()
            if panel.promote_btn is not None:
                self._detach_widget_from_layout(panel.promote_btn)
                panel.promote_btn.setParent(self.result_panel)
                self.result_panel.save_actions_layout.insertWidget(1, panel.promote_btn)
            for action_widget in (panel.execute_btn, panel.cancel_btn):
                self._detach_widget_from_layout(action_widget)
                action_widget.setParent(self.product_run_actions)
                self.product_run_actions_layout.addWidget(action_widget)
            compare_button = self.result_panel.add_to_comparison_button
            self._detach_widget_from_layout(compare_button)
            compare_button.setParent(self.product_run_actions)
            self.product_run_actions_layout.addWidget(compare_button)
            compare_button.setVisible(compare_button.isEnabled())
            panel.execute_btn.show()
            panel.cancel_btn.setVisible(self._execution_worker_pending)
            for progress_widget in (panel.progress_label, panel.progress_bar):
                self._detach_widget_from_layout(progress_widget)
                progress_widget.setParent(self.product_progress)
                self.product_progress_layout.addWidget(progress_widget)
            panel.progress_label.setWordWrap(True)
            panel.progress_label.setVisible(self._execution_worker_pending)
            panel.progress_bar.setVisible(self._execution_worker_pending)
        self._product_section = section
        self._sync_product_result_actions()
        analysis = section == "backtests"
        self.workspace_title.setText("回測分析" if analysis else "績效比較")
        self.product_run_actions.setVisible(analysis)
        self.product_run_status.setVisible(analysis)
        self.product_progress.setVisible(analysis and self._execution_worker_pending)
        self.advice_contract_navigation_context_label.setVisible(
            analysis and bool(self.advice_contract_navigation_context_label.text())
        )
        # The forced layout below already applies visibility and splitter sizes.
        self._config_panel_collapsed = not analysis or (
            self._config_panel_collapsed if config_collapsed is None else config_collapsed
        )
        self._apply_responsive_layout(force=True)

    def _uses_single_pane(self) -> bool:
        if self._product_section is not None:
            return self.width() < self.SINGLE_PANE_BREAKPOINT or self.height() < 520
        return self.RESPONSIVE_BREAKPOINT <= self.width() < self.SINGLE_PANE_BREAKPOINT

    def _update_config_switch(self, single_pane: bool) -> None:
        product = self._product_section is not None
        self.config_panel_expand_btn.setProperty("variant", "secondary")
        self.config_panel_expand_btn.setVisible(
            self._product_section != "performance" and (self._config_panel_collapsed or product)
        )
        if product and not self._config_panel_collapsed:
            self.config_panel_expand_btn.setText("查看實驗結果" if single_pane else "收合左側設定")
        else:
            self.config_panel_expand_btn.setText("編輯回測設定" if single_pane else "展開左側設定")
        footer_results_btn = getattr(self.config_panel, "single_pane_results_btn", None)
        if footer_results_btn is not None:
            footer_results_btn.setVisible(
                self._product_section == "backtests"
                and single_pane
                and not self._config_panel_collapsed
            )
        self.config_panel_collapse_btn.setVisible(not product)
        self.config_panel_collapse_btn.setText("查看實驗結果" if single_pane else "收合左側設定")
        self.saved_parameter_source_label.setVisible(
            self._product_section != "performance" and not self._config_panel_collapsed
            and bool(self.saved_parameter_source_label.text())
        )

    def _apply_responsive_layout(self, *, force: bool = False) -> None:
        """中等視窗切換完整設定／結果，極窄與寬版沿既有布局。"""
        if not hasattr(self, "backtest_splitter"):
            return
        if self._product_section is not None:
            self.compactResultsChanged.emit(self.width() < 860 or self.height() < 550)
        narrow = self.width() < self.RESPONSIVE_BREAKPOINT
        single_pane = self._uses_single_pane()
        if not force and (narrow, single_pane) == (self._backtest_narrow, self._backtest_single_pane):
            # 同一寬度下父視窗仍可能改變高度（例如 QMainWindow fixed-size
            # 或 docking resize）；窄版要重新按當前可用高度分配，不能只靠
            # 第一次 resize 的 splitter sizes。
            if narrow and not single_pane and not self._config_panel_collapsed:
                self._set_narrow_splitter_sizes()
            return
        self._backtest_narrow = narrow
        self._backtest_single_pane = single_pane
        self.backtest_splitter.setOrientation(
            Qt.Orientation.Vertical if narrow else Qt.Orientation.Horizontal
        )
        self.config_scroll.setMinimumWidth(0)
        self.config_scroll.setMaximumWidth(16777215 if narrow or single_pane else 560)
        self.config_pane.setMinimumWidth(0)
        self.config_pane.setMaximumWidth(16777215 if narrow or single_pane else 560)
        self.config_pane.setVisible(not self._config_panel_collapsed)
        self.config_scroll.setVisible(not self._config_panel_collapsed)
        self._sync_execution_dock(narrow)
        self.result_panel.setVisible(not single_pane or self._config_panel_collapsed)
        self._update_config_switch(single_pane)
        self.result_panel.setMinimumWidth(0)
        result_policy = self.result_panel.sizePolicy()
        result_policy.setHorizontalPolicy(
            QSizePolicy.Policy.Ignored
            if not narrow and self.width() < 1150
            else self._result_panel_horizontal_policy
        )
        result_policy.setVerticalPolicy(
            QSizePolicy.Policy.Ignored if narrow else self._result_panel_vertical_policy
        )
        self.result_panel.setSizePolicy(result_policy)
        if single_pane:
            self._set_single_pane_sizes()
        elif self._config_panel_collapsed:
            self.backtest_splitter.setSizes([0, max(self.backtest_splitter.width(), 1)])
        elif narrow:
            self._set_narrow_splitter_sizes()
        else:
            self._set_horizontal_splitter_sizes()

    def _set_horizontal_splitter_sizes(self) -> None:
        """中等寬度先保住結果；設定欄可水平捲動或由使用者收合。"""
        available = max(self.backtest_splitter.width() - self.backtest_splitter.handleWidth(), 1)
        # 1366px shell 扣除導覽、邊界及 handle 後仍可容納原520／600px兩欄。
        if available < 1120:
            config_width = min(400, max(260, int(available * 0.39)))
        else:
            config_width = min(560, max(520, int(available * 0.46)))
        self.backtest_splitter.setSizes([config_width, max(available - config_width, 1)])

    def _set_narrow_splitter_sizes(self) -> None:
        """依目前 viewport 高度分配窄版上下區，保留兩邊可操作的最低空間。"""
        if not hasattr(self, "backtest_splitter") or self._config_panel_collapsed:
            return
        available = max(self.backtest_splitter.height(), 1)
        handle = max(self.backtest_splitter.handleWidth(), 1)
        usable = max(available - handle, 1)
        config_floor = 220
        result_floor = 350
        if usable >= config_floor + result_floor:
            # 設定區可滾動，結果區略多留空間；兩個 floor 讓 fixed
            # 1024x768 仍同時能操作設定與閱讀結果。
            config_size = max(config_floor, int(usable * 0.42))
            config_size = min(config_size, usable - result_floor)
            result_size = usable - config_size
        else:
            # 更矮的視窗無法同時滿足兩個 floor，仍保持設定區不被壓成零。
            config_size = max(1, min(int(usable * 0.42), usable - 1))
            result_size = max(1, usable - config_size)
        self.backtest_splitter.setSizes([config_size, result_size])

    def _sync_execution_dock(self, narrow: bool) -> None:
        """桌面並排時將執行與下一步固定在左側滾動設定區下方，絕不遮蓋設定欄位。"""
        panel = getattr(self, "config_panel", None)
        execution_group = getattr(panel, "execution_group", None)
        config_layout = getattr(panel, "_config_layout", None)
        if execution_group is None or config_layout is None:
            return
        if self._product_section is not None:
            self.execution_dock.hide()
            execution_group.hide()
            return
        if narrow:
            self.execution_dock.hide()
            if execution_group.parentWidget() is not panel:
                self.execution_dock_layout.removeWidget(execution_group)
                execution_group.setParent(panel)
                insert_index = max(0, config_layout.count() - 1)
                config_layout.insertWidget(insert_index, execution_group)
                execution_group.show()
        else:
            if execution_group.parentWidget() is not self.execution_dock:
                config_layout.removeWidget(execution_group)
                execution_group.setParent(self.execution_dock)
                self.execution_dock_layout.addWidget(execution_group)
                execution_group.show()
            self.execution_dock.setVisible(not self._config_panel_collapsed)

    def _toggle_config_panel_collapsed(self) -> None:
        self._set_config_panel_collapsed(not self._config_panel_collapsed)

    def _set_single_pane_sizes(self) -> None:
        splitter = self.backtest_splitter
        span = splitter.height() if splitter.orientation() == Qt.Orientation.Vertical else splitter.width()
        sizes = [0, max(span, 1)] if self._config_panel_collapsed else [max(span, 1), 0]
        splitter.setSizes(sizes)

    def _set_config_panel_collapsed(self, collapsed: bool) -> None:
        self._config_panel_collapsed = bool(collapsed) or self._product_section == "performance"
        single_pane = self._uses_single_pane()
        self.config_pane.setVisible(not self._config_panel_collapsed)
        self.config_scroll.setVisible(not self._config_panel_collapsed)
        if hasattr(self, "execution_dock"):
            self._sync_execution_dock(self.width() < self.RESPONSIVE_BREAKPOINT)
        self.result_panel.setVisible(not single_pane or self._config_panel_collapsed)
        self._update_config_switch(single_pane)
        if single_pane:
            self._set_single_pane_sizes()
        elif self._config_panel_collapsed:
            self.backtest_splitter.setSizes([0, max(self.backtest_splitter.width(), 1)])
        elif self.width() < self.RESPONSIVE_BREAKPOINT:
            result_policy = self.result_panel.sizePolicy()
            result_policy.setVerticalPolicy(QSizePolicy.Policy.Ignored)
            self.result_panel.setSizePolicy(result_policy)
            self._set_narrow_splitter_sizes()
        else:
            self._set_horizontal_splitter_sizes()

    def _show_finished_result_in_windowed_mode(self) -> None:
        """新結果完成後，在中等視窗直接呈現摘要；設定仍可一鍵返回。"""
        if self._uses_single_pane():
            self._set_config_panel_collapsed(True)

    def _set_single_backtest_save_state(
        self, *, enabled: bool, status: str, tooltip: str
    ) -> None:
        """讓設定與結果兩個保存入口顯示同一筆 run 的狀態。"""
        result_panel = self.__dict__.get("result_panel")
        result_button = getattr(result_panel, "save_current_result_button", None)
        for button in (self.save_result_btn, result_button):
            if button is not None:
                button.setEnabled(enabled)
                button.setToolTip(tooltip)
        status_label = getattr(result_panel, "save_current_result_status", None)
        if status_label is not None:
            status_label.setText(status)
        compare_button = getattr(result_panel, "add_to_comparison_button", None)
        if compare_button is not None:
            compare_button.setEnabled(enabled or bool(
                self.current_run_id and self._single_backtest_result_generation == self._execution_generation
            ))
            if self._product_section is not None:
                compare_button.setVisible(compare_button.isEnabled())
        self._sync_product_result_actions()

    def _sync_product_result_actions(self) -> None:
        if self._product_section is None:
            return
        result_panel = self.result_panel
        has_current_result = self._single_backtest_result_generation == self._execution_generation
        result_panel.save_current_result_button.setVisible(has_current_result)
        if self.promote_btn is not None:
            self.promote_btn.setVisible(has_current_result)

    def _set_execution_status(self, text: str, detail: str = "") -> None:
        label = getattr(self, "product_run_status", None)
        if label is not None:
            label.setText(text)
            label.setToolTip(detail or text)

    def _start_research_worker(self) -> None:
        worker = self.worker
        self._execution_worker_pending = True
        worker.native_thread_finished.connect(self._on_research_worker_exited)
        if self._product_section is not None:
            self.config_panel.execute_btn.hide()
            self.config_panel.cancel_btn.setText("取消回測")
            self.config_panel.cancel_btn.setEnabled(True)
            self.config_panel.cancel_btn.show()
            self.product_progress.setVisible(self._product_section == "backtests")
        worker.start()

    def _on_research_worker_exited(self) -> None:
        if self.sender() is not self.worker:
            return
        self._execution_worker_pending = False
        if self._product_section is not None:
            self.config_panel.cancel_btn.hide()
            self.config_panel.execute_btn.show()
            self.config_panel.execute_btn.setEnabled(True)
            self.product_progress.hide()

    def _mark_research_execution_started(self) -> None:
        """標記新一輪研究執行已開始，用於阻擋舊結果保存。"""
        self._execution_generation += 1
        self._registry_portfolio_open_request_id += 1
        self.current_report = None
        self.current_run_id = None
        self.current_recommendation_portfolio_result = None
        self.current_portfolio_run_id = None
        self.current_recommendation_registry_run_id = None
        self._recommendation_portfolio_result_source = None
        self._single_backtest_result_generation = None
        self._recommendation_portfolio_result_generation = None
        self._set_single_backtest_save_state(
            enabled=False,
            status="正在執行新研究；完成後才能保存當次結果。",
            tooltip="執行中或尚無當次單股結果。",
        )
        result_panel = self.__dict__.get("result_panel")
        if getattr(self, "_product_section", None) is not None and result_panel is not None:
            self._shown_result_mode = str(self.research_lab_mode_combo.currentData() or "single_stock")
            result_panel.set_research_mode(self._shown_result_mode)
        self._set_execution_status("執行中｜正在產生本次結果")
        if isinstance(self, BacktestView):
            self.executionStarted.emit()
        if result_panel is not None and hasattr(result_panel, "clear_analyst_diagnostics"):
            result_panel.clear_analyst_diagnostics()
        if result_panel is not None and hasattr(result_panel, "invalidate_current_chart_result"):
            result_panel.invalidate_current_chart_result("本輪尚無此圖表；不沿用上一筆結果。")
        history = getattr(result_panel, "research_history_lookup", None)
        if history is not None and hasattr(history, "invalidate_and_clear"):
            history.invalidate_and_clear()
        saved_versions = getattr(result_panel, "saved_strategy_version_lookup", None)
        if saved_versions is not None:
            saved_versions.invalidate_and_clear()
        pair_controller = getattr(result_panel, "period_pair_controller", None)
        if pair_controller is not None:
            pair_controller.invalidate_execution()

    def _reject_squeeze_other_mode(self, mode: str) -> bool:
        """尚未具保存契約的研究模式，在讀行情或建立worker前明確停止。"""
        combo = getattr(self, "strategy_combo", None)
        if combo is None or combo.currentData() not in ("baldr_bollinger_squeeze_v1", "baldr_vcp_three_contractions_v1") or mode == "single_stock":
            return False
        if combo.currentData() == "baldr_vcp_three_contractions_v1":
            QMessageBox.warning(self, "研究模式尚未開放", "三段轉折收縮目前僅支持正常單股研究；請選單股模式。批次、參數掃描與Walk-forward尚未驗收。")
            return True
        QMessageBox.warning(self, "研究模式尚未開放", "布林帶寬低點突破目前僅支持正常單股研究；請選單股模式。批次、參數掃描與Walk-forward尚未驗收。")
        return True

    def _execute_backtest(self):
        """執行回測（支援單檔和批次模式）"""
        if getattr(self, "_execution_worker_pending", False):
            return
        research_mode = str(self.research_lab_mode_combo.currentData() or "single_stock")
        if research_mode == "recommendation_replay":
            # 推薦回放不需要股票代號；由其已載入的 profile／history 決定輸入母體。
            self._execute_recommendation_portfolio_backtest()
            return

        if BacktestView._reject_squeeze_other_mode(self, research_mode):
            return

        # 委派參數最佳化與 Walk-forward 驗證
        if hasattr(self, 'optimization_group') and self.optimization_group.isChecked():
            self._execute_optimization()
            return
        if hasattr(self, 'wf_group') and self.wf_group.isChecked():
            self._execute_walkforward()
            return

        # 獲取股票代號列表
        stock_codes = self._get_stock_codes()
        if not stock_codes:
            QMessageBox.warning(self, "錯誤", "請輸入股票代號或選擇選股清單")
            return

        # 判斷是單檔還是批次模式
        is_batch_mode = len(stock_codes) > 1
        if is_batch_mode and BacktestView._reject_squeeze_other_mode(self, "batch_stock"):
            return

        if is_batch_mode and not self.batch_backtest_service:
            QMessageBox.warning(self, "錯誤", "批次回測服務未初始化")
            return

        start_date = self.start_date.date().toString("yyyy-MM-dd")
        end_date = self.end_date.date().toString("yyyy-MM-dd")

        if QDate.fromString(start_date, "yyyy-MM-dd") > QDate.fromString(end_date, "yyyy-MM-dd"):
            QMessageBox.warning(self, "錯誤", "開始日期不能晚於結束日期")
            return

        capital = self.capital_input.value()
        fee_bps = self.fee_bps_input.value()
        slippage_bps = self.slippage_bps_input.value()

        # 執行價格
        execution_price_text = self.execution_price_combo.currentText()
        execution_price = "next_open" if "next_open" in execution_price_text else "close"

        # 停損停利模式
        stop_profit_mode = self.stop_profit_mode_combo.currentText()
        if stop_profit_mode == "百分比模式":
            stop_loss_pct = self.stop_loss_input.value() / 100.0 if self.stop_loss_input.value() > 0 else None
            take_profit_pct = self.take_profit_input.value() / 100.0 if self.take_profit_input.value() > 0 else None
            stop_loss_atr_mult = None
            take_profit_atr_mult = None
        else:  # ATR 倍數模式
            stop_loss_pct = None
            take_profit_pct = None
            stop_loss_atr_mult = self.stop_loss_atr_input.value() if self.stop_loss_atr_input.value() > 0 else None
            take_profit_atr_mult = self.take_profit_atr_input.value() if self.take_profit_atr_input.value() > 0 else None

        # 獲取選中的策略 ID
        selected_strategy_id = self.strategy_combo.currentData()
        if not selected_strategy_id:
            QMessageBox.warning(self, "錯誤", "請選擇策略")
            return

        # 獲取策略參數
        params = self._get_strategy_params()

        # 創建策略規格
        try:
            strategy_spec = BacktestView._selected_strategy_spec(self, params)
        except ValueError as exc:
            QMessageBox.warning(self, "策略版本不可用", str(exc))
            return

        # 獲取 sizing 和市場限制設定
        sizing_mode_map = {
            "全倉": "all_in",
            "固定金額": "fixed_amount",
            "風險百分比": "risk_based"
        }
        sizing_mode = sizing_mode_map.get(self.sizing_mode_combo.currentText(), "all_in")
        fixed_amount = self.fixed_amount_input.value() if sizing_mode == "fixed_amount" else None
        risk_pct = self.risk_pct_input.value() / 100.0 if sizing_mode == "risk_based" else None

        enable_limit = self.enable_limit_checkbox.isChecked()
        enable_volume = self.enable_volume_checkbox.isChecked()
        max_participation = self.max_participation_input.value() / 100.0

        # 部位管理參數
        max_positions = self.max_positions_input.value() if self.max_positions_input.value() > 0 else None
        position_sizing_map = {
            "等權重": "equal_weight",
            "分數加權": "score_weight",
            "波動調整": "volatility_adjusted"
        }
        position_sizing = position_sizing_map.get(self.position_sizing_combo.currentText(), "equal_weight")
        allow_pyramid = self.allow_pyramid_checkbox.isChecked()
        allow_reentry = self.allow_reentry_checkbox.isChecked()
        reentry_cooldown_days = self.reentry_cooldown_input.value() if allow_reentry else 0

        # 禁用按鈕
        self.execute_btn.setEnabled(False)
        if hasattr(self, 'export_report_btn'):
            self.export_report_btn.setEnabled(False)
        if hasattr(self, 'export_batch_report_btn'):
            self.export_batch_report_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        if is_batch_mode:
            self.progress_bar.setRange(0, len(stock_codes))
            self.progress_bar.setValue(0)
            self.progress_label.setVisible(True)
            self.progress_label.setText(f"準備開始批次回測 ({len(stock_codes)} 檔)...")
        else:
            self.progress_bar.setRange(0, 0)  # 不確定進度
            self.progress_label.setVisible(True)
            self.progress_label.setText("正在執行回測...")

        # 清空結果
        self._mark_research_execution_started()
        self.summary_text.clear()
        self.result_panel.set_trades_table_model(None)

        if is_batch_mode:
            # 批次模式
            research_mode = str(self.research_lab_mode_combo.currentData() or "batch_stock")
            self._execute_batch_backtest(
                stock_codes=stock_codes,
                start_date=start_date,
                end_date=end_date,
                strategy_spec=strategy_spec,
                capital=capital,
                fee_bps=fee_bps,
                slippage_bps=slippage_bps,
                execution_price=execution_price,
                stop_loss_pct=stop_loss_pct,
                take_profit_pct=take_profit_pct,
                stop_loss_atr_mult=stop_loss_atr_mult,
                take_profit_atr_mult=take_profit_atr_mult,
                sizing_mode=sizing_mode,
                fixed_amount=fixed_amount,
                risk_pct=risk_pct,
                max_positions=max_positions,
                position_sizing=position_sizing,
                allow_pyramid=allow_pyramid,
                allow_reentry=allow_reentry,
                reentry_cooldown_days=reentry_cooldown_days,
                enable_limit=enable_limit,
                enable_volume=enable_volume,
                max_participation=max_participation,
                research_mode=research_mode,
                lot_size=self._selected_lot_size(),
            )
        else:
            # 單檔模式
            stock_code = stock_codes[0]
            request = BacktestExecutionRequest(
                stock_code=stock_code,
                start_date=start_date,
                end_date=end_date,
                strategy_id=str(selected_strategy_id),
                strategy_spec=strategy_spec,
                strategy_params=params,
                capital=capital,
                fee_bps=fee_bps,
                slippage_bps=slippage_bps,
                execution_price=execution_price,
                stop_loss_pct=stop_loss_pct,
                take_profit_pct=take_profit_pct,
                stop_loss_atr_mult=stop_loss_atr_mult,
                take_profit_atr_mult=take_profit_atr_mult,
                sizing_mode=sizing_mode,
                fixed_amount=fixed_amount,
                risk_pct=risk_pct,
                max_positions=max_positions,
                position_sizing=position_sizing,
                allow_pyramid=allow_pyramid,
                allow_reentry=allow_reentry,
                reentry_cooldown_days=reentry_cooldown_days,
                enable_limit=enable_limit,
                enable_volume=enable_volume,
                max_participation=max_participation,
                lot_size=self._selected_lot_size(),
            )
            self.current_run_params = request.run_params()

            def backtest_task(cancel_callback=None):
                return research_run_metadata.execute_single_backtest_with_rule_source(
                    request, self.backtest_service, check_cancel=cancel_callback)

            self.worker = TaskWorker(backtest_task)
            self.worker.finished.connect(self._on_backtest_finished)
            self.worker.error.connect(self._on_backtest_error)
            self.worker.cancelled.connect(lambda: self._on_backtest_error("回測已取消", cancelled=True))
            self._start_research_worker()

    def _set_backtest_result_interpretation(
        self, text: str, *, level: str
    ) -> None:
        panel = self.__dict__.get("result_panel")
        setter = getattr(panel, "set_result_interpretation", None)
        if callable(setter):
            setter(text, level=level)
            return
        label = getattr(panel, "result_interpretation_label", None)
        if label is not None:
            label.setText(text)

    def _on_backtest_finished(self, report: BacktestReportDTO):
        """回測完成"""
        # ✅ 檢查日期是否被調整
        details = report.details
        result_panel = self.__dict__.get("result_panel")
        if details.get('date_adjusted'):
            date_msg = details.get('date_adjusted', '')
            QMessageBox.information(
                self,
                "日期範圍調整",
                f"{date_msg}\n\n回測將使用調整後的日期範圍進行。"
            )

        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        # 保存當前結果（用於後續保存）
        self.current_report = report
        self._single_backtest_result_generation = self._execution_generation
        if details.get("error"):
            self._set_execution_status("回測失敗｜結果不可用", str(details["error"]))
            self._single_backtest_result_generation = None
            self._set_backtest_result_interpretation(
                "本次回測未完成：先看停止原因與錯誤訊息；"
                "沒有可判讀或可保存的績效，空明細也不代表零交易。",
                level="error",
            )
            self.summary_text.setPlainText(self._format_summary(report))
            self.result_panel.set_trades_table_model(None)
            self._set_single_backtest_save_state(enabled=False, status="回測未完成，不能保存空報告。", tooltip=str(details["error"]))
            if self.promote_btn is not None:
                self.promote_btn.setEnabled(False)
            if result_panel is not None:
                result_panel.clear_analyst_diagnostics()
                result_panel.invalidate_current_chart_result("回測未完成；沒有當次圖表，不沿用上一筆結果。")
            if hasattr(self, "export_report_btn"):
                self.export_report_btn.setEnabled(False)
            self._show_finished_result_in_windowed_mode()
            self.resultPresented.emit(report)
            return
        self._set_backtest_result_interpretation(
            "閱讀順序：淨報酬 → 最大回撤 → 交易筆數 → 成本與資料限制；"
            "歷史結果只供比較，請搭配診斷與證據複核。",
            level="info",
        )
        if result_panel is not None and hasattr(result_panel, "update_analyst_diagnostics"):
            result_panel.update_analyst_diagnostics(build_backtest_analyst_diagnostics(report))

        # 更新圖表 run 列表（如果有）
        if hasattr(self, 'chart_run_combo'):
            self._update_chart_run_combo()
            # 自動選中當前結果（如果已保存）
            if hasattr(self, 'current_run_id') and self.current_run_id:
                index = self.chart_run_combo.findData(self.current_run_id)
                if index >= 0:
                    self.chart_run_combo.setCurrentIndex(index)

        # 顯示績效摘要
        summary = self._format_summary(report)

        # 診斷指引與建議
        guides = []

        # 完成配對、實際成交與期末持股各讀原觀測；未知不能補成零。
        execution = report.details.get('execution_summary')
        fill_count = execution.get('trade_count') if isinstance(execution, dict) else None
        if type(fill_count) is not int or fill_count < 0:
            fill_count = None
        terminal_position = report.details.get('terminal_position')
        if type(terminal_position) is not int or terminal_position < 0:
            terminal_position = None
        if fill_count == 0:
            exec_diags = report.details.get('execution_diagnostics') or []
            lot_blocked = [
                d for d in exec_diags
                if isinstance(d, dict) and d.get("reason") in ("insufficient_cash_for_lot", "lot_size_limited", "zero_requested_shares")
            ]
            if lot_blocked:
                self._set_execution_status(
                    "回測完成｜實際成交 0 筆（買進訊號曾觸發，但本金不足以買進 1 交易單位；建議改用「零股（1 股）」或調高初始資金）"
                )
            else:
                self._set_execution_status(
                    "回測完成｜實際成交 0 筆（不是程式錯誤：這段期間策略沒有觸發買進訊號，原因見「實驗摘要」診斷）"
                )
        elif fill_count is None:
            self._set_execution_status("回測完成｜原結果部分欄位未提供（含成交筆數）")
        else:
            self._set_execution_status("回測完成｜顯示原始結果")
        trade_list_for_observation = report.details.get('trade_list')
        detail_rows = len(trade_list_for_observation) if isinstance(trade_list_for_observation, pd.DataFrame) else None
        observations = (
            f"當次執行觀測｜實際成交筆數：{fill_count if fill_count is not None else '未提供'}；"
            f"交易明細列數：{detail_rows if detail_rows is not None else '未提供'}；"
            f"期末持股：{str(terminal_position) + ' 股' if terminal_position is not None else '未提供'}。\n"
        )
        summary = observations + "\n" + summary
        if detail_rows is not None and detail_rows != report.total_trades:
            summary = (
                "⚠ 當次完成配對數與交易明細列數不一致；請核對同一份 run，暫勿依明細判讀。\n"
                + summary
            )
        score_diagnostics = report.details.get('score_diagnostics')
        try:
            score_known = isinstance(score_diagnostics, dict) and Decimal(str(score_diagnostics.get('max_score'))).is_finite()
            if score_known:
                threshold_mode = score_diagnostics.get('threshold_mode')
                if threshold_mode == 'fixed':
                    score_known = Decimal(str(score_diagnostics.get('buy_score'))).is_finite()
                elif threshold_mode == 'quantile':
                    # 診斷使用的分位數與觀測數也必須由本次報告明示。
                    fields = ('buy_quantile_bp', 'sell_quantile_bp', 'warmup_ready_days',
                              'total_days', 'buy_hit_days', 'sell_hit_days', 'quantile_warmup_observations')
                    score_known = all(type(score_diagnostics.get(key)) is int and score_diagnostics[key] >= 0 for key in fields)
                    if score_known:
                        score_known = all(score_diagnostics[key] <= 10000 for key in ('buy_quantile_bp', 'sell_quantile_bp'))
                else:
                    score_known = False
        except (ValueError, ArithmeticError):
            score_known = False
        # 1. 尚無完成配對，不代表沒有買入；缺成交／分數觀測時不推論門檻原因。
        exec_diags = report.details.get('execution_diagnostics') or []
        lot_blocked = [
            d for d in exec_diags
            if isinstance(d, dict) and d.get("reason") in ("insufficient_cash_for_lot", "lot_size_limited", "zero_requested_shares")
        ]
        if report.total_trades == 0 and lot_blocked:
            sample = lot_blocked[0]
            lot_sz = sample.get("lot_size") or report.details.get("lot_size") or 1000
            min_cost = sample.get("min_lot_cost")
            avail = sample.get("available_budget")
            cost_detail = (
                f"最低 1 單位需約 ${Decimal(str(min_cost)):,.0f}，當時可用資金 ${Decimal(str(avail)):,.0f}。"
                if min_cost is not None and avail is not None
                else f"目前交易單位為 {lot_sz} 股，可用資金不足 1 單位。"
            )
            guides.append(
                "\n=== 診斷建議：資金不足以買進 1 交易單位（非策略未觸發） ===\n"
                f"本輪共有 {len(lot_blocked)} 次買進訊號因資金不足以買進 1 單位（{lot_sz} 股）而未成交。{cost_detail}\n"
                "建議操作：\n"
                "  1. 在左側「修改資金與風控設定」將「交易單位」改為「零股（1 股，支援高價股）」。\n"
                "  2. 或使用初始資金快捷鈕調高本金（例如 300 萬／500 萬／1,000 萬）。"
            )
        elif report.total_trades == 0 and (fill_count != 0 or terminal_position != 0 or not score_known):
            guides.append(
                "\n=== 診斷：尚無已完成交易 ===\n"
                "已完成進出場配對數為 0，不能據此判定沒有成交。\n"
                "若仍有持股，期末權益包含未平倉估值，不是已實現損益。\n"
                "請核對分數可用性與成交明細；配對樣本不足不能作為完整績效或升級依據。"
            )
        elif report.total_trades == 0:
            score_diag = report.details.get('score_diagnostics', {})
            max_score = Decimal(str(score_diag['max_score']))
            buy_score = Decimal(str(score_diag['buy_score'])) if score_diag['threshold_mode'] == 'fixed' else None
            threshold_mode = score_diag['threshold_mode']

            no_trade_msg = (
                "\n=== 診斷建議：尚無已完成交易 ===\n"
                "已完成進出場配對數為 0；本輪明示未有實際成交。\n"
            )

            if threshold_mode == 'quantile':
                buy_quantile_bp = score_diag.get('buy_quantile_bp', 8000)
                sell_quantile_bp = score_diag.get('sell_quantile_bp', 4000)
                warmup_ready_days = score_diag.get('warmup_ready_days', 0)
                total_days = score_diag.get('total_days', 0)
                buy_hit_days = score_diag.get('buy_hit_days', 0)
                sell_hit_days = score_diag.get('sell_hit_days', 0)
                warmup_obs = score_diag.get('quantile_warmup_observations', 60)

                no_trade_msg += (
                    f"具體原因：目前採用分位數門檻模式（買進分位數：{buy_quantile_bp/100:.1f}%, 賣出分位數：{sell_quantile_bp/100:.1f}%）。\n"
                    f"暖機狀態：回測共 {total_days} 個交易日，其中 {warmup_ready_days} 個交易日已完成暖機（至少需滿 {warmup_obs} 個觀測日）。\n"
                    f"命中次數：在已暖機交易日中，動態買進門檻命中 {buy_hit_days} 天，動態賣出門檻命中 {sell_hit_days} 天。\n"
                )
                no_trade_msg += (
                    "建議操作（僅作研究假設，不代表績效改善；任何門檻調整都必須用未參與調整的 OOS / Walk-forward 再驗證）：\n"
                    "  1. 降低「buy_quantile_bp」買入分位數基點，讓更多高分日能觸發進場（例如從 8000 降至 7000）。\n"
                    "  2. 確保回測時間夠長（如超過 60 個交易日暖機期），否則暖機不足將不會產生任何交易。\n"
                    "  3. 縮短「buy_confirm_days」連續確認天數。\n"
                    "  4. 擴大回測日期範圍，以涵蓋更多市場週期與價格波動。"
                )
            else:
                if max_score < buy_score:
                    no_trade_msg += f"具體原因：本標的最高分未達買進門檻 (最高分 {max_score:.1f} < 買進門檻 {buy_score:.1f})，因此未觸發買入信號。\n"
                else:
                    no_trade_msg += f"具體原因：雖然最高分 ({max_score:.1f}) 有達到門檻 ({buy_score:.1f})，但因連續確認天數不足或處於交易冷卻期 (Cooldown)，或在回測結束前尚未形成完整進出場交易對。\n"
                no_trade_msg += (
                    "建議操作（僅作研究假設，不代表績效改善；任何門檻調整都必須用未參與調整的 OOS / Walk-forward 再驗證）：\n"
                    "  1. 降低「buy_score」買入門檻，讓指標能順利觸發進場。\n"
                    "  2. 縮短「buy_confirm_days」連續確認天數。\n"
                    "  3. 擴大回測日期範圍，以涵蓋更多市場週期與價格波動。"
                )
            guides.append(no_trade_msg)

        # 2. SOP FAIL / 交易量不足 (1-9次交易)
        elif 0 < report.total_trades < 10:
            insufficient_msg = (
                f"\n=== 診斷建議：SOP 驗證不通過 (樣本數不足) ===\n"
                f"原因：目前交易次數為 {report.total_trades} 次，低於 SOP 最低要求的 10 次交易樣本。\n"
                f"提示：\n"
                f"  - 您仍可透過右鍵點擊下方交易明細，將個別交易「記錄到持倉管理」中。\n"
                f"  - 但因為交易樣本不足，此版本無法進行正式版晉升 (Promote 按鈕已禁用)。\n"
                f"建議操作（僅作研究假設，不代表績效改善；任何門檻調整都必須用未參與調整的 OOS / Walk-forward 再驗證）：\n"
                f"  1. 擴大回測時間範圍 (例如拉長至 2~3 年以上) 以增加交易次數。\n"
                f"  2. 適度放寬進場門檻以獲得更多交易樣本。"
            )
            guides.append(insufficient_msg)

        # 3. Walk-forward 未執行 (當前報告非 WF 且未提供 WF 結果)
        if not report.details.get('walkforward_results'):
            wf_not_run_msg = (
                "\n=== 診斷建議：Walk-forward 驗證未執行 ===\n"
                "提示：此策略版本目前尚未通過 Walk-forward 滾動驗證，可能存在過擬合風險。\n"
                "建議操作：\n"
                "  - 勾選左側「進階驗證：Walk-forward 驗證」並執行，以確認策略在測試集(Out-of-Sample)的真實表現與魯棒性。"
            )
            guides.append(wf_not_run_msg)

        if guides:
            summary += "\n" + "\n".join(guides)

        self.summary_text.setPlainText(summary)

        # 顯示交易明細
        if 'trade_list' in report.details and isinstance(report.details['trade_list'], pd.DataFrame):
            trade_list = report.details['trade_list']
            if len(trade_list) > 0:
                self.trades_model = PandasTableModel(_trade_display_frame(trade_list), sort_key=research_sort_key)
                self.result_panel.set_trades_table_model(self.trades_model)
                self.trades_table.resizeColumnsToContents()
            else:
                self.result_panel.set_trades_table_model(None)
        else:
            self.result_panel.set_trades_table_model(None)

        # 直接從當前結果繪製圖表（不需要保存）
        self._plot_charts_from_report(report)

        # 一般視窗會隱藏設定欄；摘要旁仍須能保存這次結果。
        if self.research_run_service and self.current_report and self.current_run_params:
            self._set_single_backtest_save_state(
                enabled=True,
                status="本次結果尚未保存；按「保存這次回測」後再到歷史查找。",
                tooltip="保存此回測結果為 Registry run，供歷史讀回與比較使用。",
            )
        else:
            registry_error = getattr(self, "research_run_service_error", None)
            reason = (
                f"Research Run Registry 不可用：{registry_error}"
                if registry_error else "目前沒有可保存的當次單股結果。"
            )
            self._set_single_backtest_save_state(
                enabled=False, status=reason, tooltip=reason
            )

        # ========== Phase 3.5 SOP 護欄：啟用 Promote 按鈕 ==========
        promote_btn = getattr(self, 'promote_btn', None)
        if promote_btn is not None:
            # 檢查是否可以 Promote（需要已保存的回測結果 + 驗證狀態不是 FAIL）
            can_promote_basic = (
                self.promotion_service and
                hasattr(self, 'current_run_id') and
                self.current_run_id
            )

            # Phase 3.5 SOP 護欄：檢查 validation_status
            from app_module.dtos import ValidationStatus
            can_promote_sop = (report.validation_status != ValidationStatus.FAIL and details.get("can_promote") is not False)

            if can_promote_basic and can_promote_sop:
                promote_btn.setEnabled(True)
                promote_btn.setToolTip("目前回測結果已保存且驗證狀態允許，可進入升級條件檢查。")
            else:
                promote_btn.setEnabled(False)
                promote_btn.setToolTip(details.get("promotion_blocker") or "先保存回測結果，且驗證狀態不得為 FAIL，才能升級為策略版本。")
                # 如果因為 SOP 護欄無法 Promote，顯示提示
                if can_promote_basic and not can_promote_sop:
                    logger.warning("[BacktestView] SOP 護欄：驗證狀態為 {report.validation_status.value}，無法 Promote")

        if hasattr(self, 'export_report_btn'):
            self.export_report_btn.setEnabled(True)
        self._show_finished_result_in_windowed_mode()
        self.resultPresented.emit(report)

    def _show_recommendation_portfolio_result(
        self,
        result,
        *,
        result_source: str = "execution",
    ):
        """顯示推薦組合回測結果。"""
        if self._product_section is not None:
            self._shown_result_mode = "recommendation_replay"
            self.result_panel.set_research_mode("recommendation_replay")
            if result_source != "execution":
                self._set_execution_status("已讀取保存推薦回放｜顯示原始結果")
        self._set_single_backtest_save_state(
            enabled=False,
            status="目前顯示推薦回放；單股結果須重新執行後保存。",
            tooltip="此入口只保存當次單股回測。",
        )
        self.current_recommendation_portfolio_result = result
        self._recommendation_portfolio_result_source = result_source
        if hasattr(self, "portfolio_period_table"):
            self.portfolio_period_model = PandasTableModel(
                result.period_holdings_dataframe(), sort_key=research_sort_key
            )
            self.portfolio_period_table.setModel(self.portfolio_period_model)
            self.portfolio_period_table.resizeColumnsToContents()
        if hasattr(self, "portfolio_stock_table"):
            self.portfolio_stock_model = PandasTableModel(
                result.stock_contribution_dataframe(), sort_key=research_sort_key
            )
            self.portfolio_stock_table.setModel(self.portfolio_stock_model)
            self.portfolio_stock_table.resizeColumnsToContents()
        if hasattr(self, "portfolio_trades_table"):
            self.portfolio_trades_model = PandasTableModel(result.trades, sort_key=research_sort_key)
            self.portfolio_trades_table.setModel(self.portfolio_trades_model)
            self.portfolio_trades_table.resizeColumnsToContents()
        if hasattr(self, "portfolio_summary_text"):
            self.portfolio_summary_text.setPlainText(
                "\n".join(build_recommendation_replay_sections(result))
            )

        self._plot_recommendation_portfolio_charts(
            result,
            allow_current_benchmark=result_source != "registry",
        )
        if result_source == "registry" and hasattr(self, "portfolio_summary_text"):
            snapshots = tuple(getattr(result, "snapshots", ()) or ())
            if not snapshots:
                child_status = (
                    "本次沒有 recommendation snapshots；canonical child 不可用。"
                )
            elif all(
                getattr(snapshot, "canonical_execution", None) is not None
                for snapshot in snapshots
            ):
                child_status = "已讀回並驗證所有 canonical child。"
            else:
                child_status = "推薦列仍保留，但 canonical child 不可用。"
            self.portfolio_summary_text.append(
                "\n【Registry 讀回】\n"
                f"Registry run ID：{self.current_recommendation_registry_run_id or 'unknown'}\n"
                f"Replay parent ID：{getattr(result, 'replay_parent_id', None) or 'unknown'}\n"
                f"{child_status}\n"
                "Benchmark 圖層不可用；讀回未重新抓取目前基準資料。"
            )
        if hasattr(self, "result_panel"):
            self.result_panel.focus_result_tab("recommendation")
        self._show_finished_result_in_windowed_mode()

    def _plot_recommendation_portfolio_charts(
        self,
        result,
        *,
        allow_current_benchmark: bool = True,
    ):
        """Plot recommendation portfolio value and drawdown charts."""
        result_panel = self.__dict__.get("result_panel")
        if result_panel is None:
            return

        equity_series = build_recommendation_portfolio_equity_series(result.equity_curve)
        if equity_series.empty:
            return

        benchmark_series = None
        if allow_current_benchmark and self.chart_data_service:
            try:
                benchmark_series = self.chart_data_service.get_benchmark_series(
                    equity_series.index.min().strftime("%Y-%m-%d"),
                    equity_series.index.max().strftime("%Y-%m-%d"),
                )
            except Exception as exc:
                logger.info("[BacktestView] Recommendation benchmark load failed: {exc}")

        result_panel.queue_portfolio_chart_plot(
            "portfolio_equity_chart",
            equity_series,
            benchmark_series,
            None,
            result.trades,
        )

        drawdown_series, max_dd_info = build_recommendation_portfolio_drawdown(equity_series)
        result_panel.queue_portfolio_chart_plot(
            "portfolio_drawdown_chart", drawdown_series, max_dd_info
        )

    def _on_backtest_error(self, error_msg: str, *, cancelled: bool = False):
        """回測錯誤同時留在結果摘要，避免關閉提示後只剩空白結果區。"""
        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        # 執行開始時已清除上一筆結果；失敗原因應留在同一結果工作區，
        # 並明確關閉保存／升級入口，避免把失敗誤看成可用結果。
        message = str(error_msg).strip() or "未提供錯誤原因。"
        self._set_execution_status("回測已取消" if cancelled else "回測失敗｜結果不可用", message)
        self.summary_text.setPlainText(
            ("回測已取消\n" if cancelled else "回測未完成\n") +
            "本次沒有可判讀或可保存的回測結果。\n\n"
            f"原因：{message}"
        )
        self._set_single_backtest_save_state(
            enabled=False,
            status="回測未完成；沒有可保存的當次結果。",
            tooltip=message,
        )
        if hasattr(self, "promote_btn") and self.promote_btn is not None:
            self.promote_btn.setEnabled(False)
        if hasattr(self, "export_report_btn"):
            self.export_report_btn.setEnabled(False)
        result_panel = self.__dict__.get("result_panel")
        if result_panel is not None:
            self._set_backtest_result_interpretation(
                "本次回測未完成：先看停止原因與錯誤訊息；"
                "沒有可判讀或可保存的績效，空明細也不代表零交易。",
                level="error",
            )
            focus_summary = getattr(result_panel, "focus_result_tab", None)
            if callable(focus_summary):
                focus_summary("summary")
        self._show_finished_result_in_windowed_mode()

        if not cancelled:
            QMessageBox.critical(self, "回測錯誤", f"執行回測時發生錯誤：\n\n{error_msg}")

    def _execute_recommendation_portfolio_backtest(self):
        """執行推薦組合回測。"""
        config = getattr(self, "current_recommendation_portfolio_config", None)
        if not config:
            QMessageBox.warning(self, "錯誤", "請先從推薦頁按「送推薦組合回測」載入設定")
            return

        start_date = self.start_date.date().toString("yyyy-MM-dd")
        end_date = self.end_date.date().toString("yyyy-MM-dd")
        if QDate.fromString(start_date, "yyyy-MM-dd") > QDate.fromString(end_date, "yyyy-MM-dd"):
            QMessageBox.warning(self, "錯誤", "開始日期不能晚於結束日期")
            return
        if not self.config:
            QMessageBox.warning(self, "錯誤", "資料設定尚未初始化，無法載入歷史資料")
            return

        self.execute_btn.setEnabled(False)
        if hasattr(self, 'export_portfolio_report_btn'):
            self.export_portfolio_report_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.progress_label.setText("推薦組合回測執行中...")
        self.progress_label.setVisible(True)
        self._mark_research_execution_started()

        run_params_snapshot = {
            "initial_capital": self.capital_input.value(),
            "lot_size": self._selected_lot_size(),
            "execution_contract": "next-session-open.v2",
            "fee_bps": str(self.fee_bps_input.value()),
            "slippage_bps": str(self.slippage_bps_input.value()),
            "tax_bps": "30",
            "top_n": self.recommendation_portfolio_top_n.value(),
            "max_stocks": self.recommendation_portfolio_max_stocks.value(),
            "rebalance_frequency": self._recommendation_portfolio_rebalance_value(),
            "allocation_method": self._recommendation_portfolio_allocation_value(),
            "holding_days": self.recommendation_portfolio_holding_days.value(),
            "stop_loss_pct": (
                str(Decimal(str(self.stop_loss_input.value())) / 100)
                if self.stop_loss_input.value() > 0
                else None
            ),
            "take_profit_pct": (
                str(Decimal(str(self.take_profit_input.value())) / 100)
                if self.take_profit_input.value() > 0
                else None
            ),
            "start_date": start_date,
            "end_date": end_date,
        }
        self.current_recommendation_portfolio_run_params = dict(run_params_snapshot)

        def backtest_task(cancel_callback=None):
            history = self._load_recommendation_portfolio_history(start_date, end_date)
            provider = RecommendationDataFrameProvider()
            service = RecommendationPortfolioBacktestService(provider=provider)
            recommendation_config = dict(config.get("strategy_config", {}))
            recommendation_config.setdefault("_portfolio_lookback_days", 80)
            recommendation_config["_portfolio_max_stocks"] = run_params_snapshot["max_stocks"]
            return service.run_portfolio_backtest(
                start_date=start_date,
                end_date=end_date,
                profile_id=config.get("profile_id") or "advanced",
                recommendation_config=recommendation_config,
                history=history,
                initial_capital=run_params_snapshot["initial_capital"],
                rebalance_frequency=run_params_snapshot["rebalance_frequency"],
                top_n=run_params_snapshot["top_n"],
                allocation_method=run_params_snapshot["allocation_method"],
                holding_days=run_params_snapshot["holding_days"],
                stop_loss_pct=run_params_snapshot["stop_loss_pct"],
                take_profit_pct=run_params_snapshot["take_profit_pct"],
                execution_contract="next-session-open.v2",
                check_cancel=cancel_callback,
                fee_bps=run_params_snapshot["fee_bps"],
                slippage_bps=run_params_snapshot["slippage_bps"],
                tax_bps=run_params_snapshot["tax_bps"],
                lot_size=run_params_snapshot["lot_size"],
            )

        self.worker = TaskWorker(backtest_task)
        self.worker.finished.connect(self._on_recommendation_portfolio_finished)
        self.worker.error.connect(self._on_recommendation_portfolio_error)
        self.worker.cancelled.connect(lambda: self._on_recommendation_portfolio_error("推薦回放已取消", cancelled=True))
        self._start_research_worker()

    def _load_recommendation_portfolio_history(self, start_date=None, end_date=None):
        return self.backtest_service.load_recommendation_portfolio_history(start_date, end_date)

    def _recommendation_portfolio_rebalance_value(self) -> str:
        return "weekly" if self.recommendation_portfolio_rebalance.currentText() == "每週重播" else "once"

    def _recommendation_portfolio_allocation_value(self) -> str:
        return "score_weight" if self.recommendation_portfolio_allocation.currentText() == "分數加權" else "equal_weight"

    def _on_recommendation_portfolio_finished(self, result):
        self._set_execution_status("推薦回放完成｜顯示原始結果")
        self.execute_btn.setEnabled(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self._recommendation_portfolio_result_generation = self._execution_generation
        self._show_recommendation_portfolio_result(result, result_source="execution")

        if hasattr(self, "save_portfolio_result_btn"):
            self.save_portfolio_result_btn.setEnabled(True)
            self.save_portfolio_result_btn.setToolTip("推薦回放已完成，可保存到 Research Run Registry。")
        if hasattr(self, "delete_portfolio_result_btn"):
            self.delete_portfolio_result_btn.setEnabled(False)
        if hasattr(self, "promote_portfolio_result_btn"):
            self.promote_portfolio_result_btn.setEnabled(False)
            self.promote_portfolio_result_btn.setToolTip("先保存推薦回放結果後，再載入歷史 run 進行 legacy 升級流程。")
        if hasattr(self, "export_portfolio_report_btn"):
            self.export_portfolio_report_btn.setEnabled(True)
        self.current_portfolio_run_id = None
        self.current_recommendation_registry_run_id = None
        self._recommendation_portfolio_result_source = "execution"

        QMessageBox.information(self, "完成", "推薦組合回測完成，請查看「推薦組合」結果頁。")

    def _on_recommendation_portfolio_error(self, error_msg: str, *, cancelled: bool = False):
        self._set_execution_status("推薦回放已取消" if cancelled else "推薦回放失敗", error_msg)
        self.execute_btn.setEnabled(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        if not cancelled:
            QMessageBox.critical(self, "推薦組合回測錯誤", f"執行推薦組合回測時發生錯誤：\n\n{error_msg}")

    _PORTFOLIO_HISTORY_PAGE_SIZE = 100
    _PORTFOLIO_HISTORY_LOAD_MORE_SENTINEL = "__load_more_portfolio_history__"
    _PORTFOLIO_HISTORY_RETRY_SENTINEL = "__retry_portfolio_history__"

    @staticmethod
    def _format_portfolio_history_entry(run: dict[str, Any]) -> tuple[str, str]:
        """格式化單筆推薦組合回測摘要；純函式不碰 Qt，可於背景執行緒呼叫。"""
        run_id = str(run.get('run_id') or '')
        run_name = run.get('run_name')
        total_return = run.get('total_return', 0.0)
        created_at = run.get('created_at', '') or ''
        try:
            dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
            date_str = dt.strftime('%m-%d %H:%M')
        except Exception:
            date_str = created_at[:16] if len(created_at) > 16 else created_at
        display_text = f"{run_name} ({total_return*100:+.1f}%) | {date_str}"
        if run.get("promoted_version_id"):
            display_text = f"{display_text} | 已升級"
        return display_text, run_id

    def _current_preserved_portfolio_run_id(self) -> str | None:
        combo = getattr(self, "portfolio_history_combo", None)
        if combo is not None:
            data = combo.currentData()
            if isinstance(data, str) and data not in {
                self._PORTFOLIO_HISTORY_LOAD_MORE_SENTINEL,
                self._PORTFOLIO_HISTORY_RETRY_SENTINEL,
            }:
                return data
        current_id = getattr(self, "current_portfolio_run_id", None)
        return str(current_id) if current_id else None

    def _set_portfolio_history_retry_visible(self, visible: bool) -> None:
        retry_btn = getattr(self, "retry_portfolio_history_btn", None)
        if retry_btn is not None:
            retry_btn.setVisible(bool(visible))

    def _retry_portfolio_history_load(self) -> None:
        """獨立重試控制項或 activated 觸發之歷史重新載入。"""
        self._set_portfolio_history_retry_visible(False)
        self._portfolio_history_loaded = True
        if self._use_sync_portfolio_history():
            self._refresh_portfolio_history_combo()
        else:
            self._refresh_portfolio_history_combo_async(append=False)

    def _on_portfolio_history_activated(self, index: int) -> None:
        """處理使用者於下拉選單主動選取（含 index 0 重試哨兵項目）。"""
        combo = getattr(self, "portfolio_history_combo", None)
        if combo is None or index < 0:
            return
        run_id = combo.itemData(index)
        if run_id == self._PORTFOLIO_HISTORY_RETRY_SENTINEL:
            with QSignalBlocker(combo):
                combo.setCurrentIndex(0)
            self._retry_portfolio_history_load()
            return
        if run_id == self._PORTFOLIO_HISTORY_LOAD_MORE_SENTINEL:
            preserved = getattr(self, "current_portfolio_run_id", None)
            with QSignalBlocker(combo):
                target_idx = combo.findData(preserved) if preserved else 0
                combo.setCurrentIndex(target_idx if target_idx >= 0 else 0)
            self._refresh_portfolio_history_combo_async(append=True)

    def _refresh_portfolio_history_combo_async(self, *, append: bool = False) -> None:
        """背景分頁查詢推薦組合回測歷史，避免切頁主執行緒 SQL 與大量 ComboBox 建置卡頓。"""
        if not self.portfolio_run_repository or not hasattr(self, "portfolio_history_combo"):
            return
        previous = self._portfolio_history_worker
        if previous is not None and previous.isRunning():
            previous.cancel(cooperative=True, wait=False)
        self._portfolio_history_generation += 1
        generation = self._portfolio_history_generation
        preserved_run_id = self._current_preserved_portfolio_run_id()
        preserved_fallback_entry = next(
            (item for item in self._portfolio_history_loaded_items if item[1] == preserved_run_id),
            None,
        )
        cursor = self._portfolio_history_cursor if append else None
        offset = len(self._portfolio_history_loaded_items) if append else 0
        page_size = self._PORTFOLIO_HISTORY_PAGE_SIZE
        repo = self.portfolio_run_repository

        if not append and not self._portfolio_history_loaded_items:
            with QSignalBlocker(self.portfolio_history_combo):
                self.portfolio_history_combo.clear()
                self.portfolio_history_combo.addItem("-- 載入歷史推薦回測中… --", None)

        def fetch_page() -> tuple[int, bool, object, bool, str | None]:
            try:
                has_more_page: bool | None = None
                if hasattr(repo, "list_runs_page"):
                    list_fn = repo.list_runs_page
                    supports_cursor = False
                    try:
                        params = inspect.signature(list_fn).parameters
                        supports_cursor = "cursor" in params or any(
                            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
                        )
                    except (TypeError, ValueError):
                        supports_cursor = False

                    if supports_cursor:
                        raw_runs, total_count = list_fn(
                            limit=page_size + 1,
                            offset=offset if cursor is None else 0,
                            cursor=cursor,
                        )
                        has_more_page = len(raw_runs) > page_size
                        runs = raw_runs[:page_size]
                    else:
                        raw_runs, total_count = list_fn(limit=page_size + 1, offset=offset)
                        has_more_page = len(raw_runs) > page_size
                        runs = raw_runs[:page_size]
                else:
                    all_runs = repo.list_runs()
                    total_count = len(all_runs)
                    runs = all_runs[offset : offset + page_size]
                    has_more_page = (offset + len(runs)) < total_count

                formatted = [self._format_portfolio_history_entry(run) for run in runs]
                next_cursor: tuple[str, str] | None = (
                    (str(runs[-1].get("created_at") or ""), str(runs[-1].get("run_id") or ""))
                    if runs
                    else None
                )
                pinned_entry: tuple[str, str] | None = None
                if not append and preserved_run_id and all(rid != preserved_run_id for _, rid in formatted):
                    if hasattr(repo, "get_run_summary"):
                        summary = repo.get_run_summary(preserved_run_id)
                        if summary is not None:
                            pinned_entry = self._format_portfolio_history_entry(summary)
                    else:
                        pinned_entry = preserved_fallback_entry
                return (
                    generation,
                    True,
                    (formatted, total_count, pinned_entry, next_cursor, has_more_page),
                    append,
                    preserved_run_id,
                )
            except Exception as exc:
                return generation, False, exc, append, preserved_run_id

        worker = TaskWorker(fetch_page)
        self._portfolio_history_worker = worker
        self._portfolio_history_workers.add(worker)
        worker.finished.connect(self._on_portfolio_history_async_finished)
        worker.native_thread_finished.connect(self._on_portfolio_history_worker_finished)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    @Slot(object)
    def _on_portfolio_history_async_finished(self, result: object) -> None:
        if not isinstance(result, tuple) or len(result) != 5 or type(result[0]) is not int:
            return
        generation, succeeded, payload, append, preserved_run_id = result
        if self._portfolio_history_shutdown or generation != self._portfolio_history_generation:
            return
        combo = getattr(self, "portfolio_history_combo", None)
        if combo is None:
            return

        if not succeeded:
            self._portfolio_history_loaded = False
            self._set_portfolio_history_retry_visible(True)
            with QSignalBlocker(combo):
                if not append:
                    combo.clear()
                    combo.addItem(
                        "-- 載入歷史推薦回測失敗（點此重試）--",
                        self._PORTFOLIO_HISTORY_RETRY_SENTINEL,
                    )
            return

        self._set_portfolio_history_retry_visible(False)
        next_cursor: tuple[str, str] | None = None
        has_more_page: bool | None = None
        if len(payload) == 5:
            formatted_items, total_count, pinned_entry, next_cursor, has_more_page = payload
        elif len(payload) == 3:
            formatted_items, total_count, pinned_entry = payload
        else:
            formatted_items, total_count = payload
            pinned_entry = None
        self._portfolio_history_total_count = int(total_count)
        if append:
            existing_ids = {rid for _, rid in self._portfolio_history_loaded_items}
            new_items = [item for item in formatted_items if item[1] not in existing_ids]
            self._portfolio_history_loaded_items.extend(new_items)
            if next_cursor is not None:
                self._portfolio_history_cursor = next_cursor
        else:
            new_items = list(formatted_items)
            self._portfolio_history_loaded_items = list(formatted_items)
            self._portfolio_history_cursor = next_cursor
        if has_more_page is not None:
            self._portfolio_history_has_more = bool(has_more_page)
        else:
            self._portfolio_history_has_more = (
                len(self._portfolio_history_loaded_items) < self._portfolio_history_total_count
            )

        with QSignalBlocker(combo):
            if not append:
                combo.clear()
                placeholder = (
                    "-- 尚無歷史推薦回測 --"
                    if self._portfolio_history_total_count == 0
                    else "-- 選擇歷史推薦回測 --"
                )
                combo.addItem(placeholder, None)
                if pinned_entry is not None and all(
                    rid != pinned_entry[1] for _, rid in self._portfolio_history_loaded_items
                ):
                    combo.addItem(f"{pinned_entry[0]}｜目前選取", pinned_entry[1])
                for display_text, run_id in self._portfolio_history_loaded_items:
                    combo.addItem(display_text, run_id)
            else:
                last_idx = combo.count() - 1
                if (
                    last_idx >= 0
                    and combo.itemData(last_idx) == self._PORTFOLIO_HISTORY_LOAD_MORE_SENTINEL
                ):
                    combo.removeItem(last_idx)
                for display_text, run_id in new_items:
                    if combo.findData(run_id) < 0:
                        combo.addItem(display_text, run_id)

            if self._portfolio_history_has_more:
                combo.addItem(
                    f"-- 載入更多歷史紀錄（已顯示 {len(self._portfolio_history_loaded_items)} / 共 {self._portfolio_history_total_count} 筆）--",
                    self._PORTFOLIO_HISTORY_LOAD_MORE_SENTINEL,
                )

            # 保留使用者原先選取的歷史紀錄（含第二頁以後之 run_id，不觸發 currentIndexChanged）；
            # 若原選取紀錄已被刪除，重設為索引 0 並清理目前選取狀態。
            if preserved_run_id:
                idx = combo.findData(preserved_run_id)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
                elif not append:
                    combo.setCurrentIndex(0)
                    if getattr(self, "current_portfolio_run_id", None) == preserved_run_id:
                        self.current_portfolio_run_id = None
                        if hasattr(self, "delete_portfolio_result_btn"):
                            self.delete_portfolio_result_btn.setEnabled(False)
                        if hasattr(self, "promote_portfolio_result_btn"):
                            self.promote_portfolio_result_btn.setEnabled(False)

    @Slot()
    def _on_portfolio_history_worker_finished(self) -> None:
        worker = self.sender()
        if worker in self._portfolio_history_workers:
            self._portfolio_history_workers.discard(worker)
        if self._portfolio_history_worker is worker:
            self._portfolio_history_worker = None

    def _refresh_portfolio_history_combo(self):
        """同步重新整理推薦組合歷史下拉選單（供寫後讀回與回退開關使用）。"""
        if not self.portfolio_run_repository:
            return
        self._portfolio_history_generation += 1
        previous = self._portfolio_history_worker
        if previous is not None and previous.isRunning():
            previous.cancel(cooperative=True, wait=False)
        preserved_run_id = self._current_preserved_portfolio_run_id()
        self._set_portfolio_history_retry_visible(False)

        with QSignalBlocker(self.portfolio_history_combo):
            self.portfolio_history_combo.clear()
            self.portfolio_history_combo.addItem("-- 選擇歷史推薦回測 --", None)

            from ui_qt import perf_trace
            perf_trace.count("backtest_sync_history_sql")
            runs = self.portfolio_run_repository.list_runs()
            formatted = [self._format_portfolio_history_entry(run) for run in runs]
            self._portfolio_history_loaded_items = formatted
            self._portfolio_history_total_count = len(formatted)
            self._portfolio_history_has_more = False
            for display_text, run_id in formatted:
                self.portfolio_history_combo.addItem(display_text, run_id)
            if preserved_run_id:
                idx = self.portfolio_history_combo.findData(preserved_run_id)
                if idx >= 0:
                    self.portfolio_history_combo.setCurrentIndex(idx)

    def _save_recommendation_portfolio_result(self):
        """保存當前的推薦組合回測結果"""
        result = getattr(self, "current_recommendation_portfolio_result", None)
        config = getattr(self, "current_recommendation_portfolio_config", None)
        if not result or not config or not self.research_run_service:
            QMessageBox.warning(self, "錯誤", "沒有可保存的推薦回測結果")
            return
        if type(result) is not RecommendationPortfolioBacktestResultDTO:
            QMessageBox.warning(
                self,
                "無法保存",
                "Registry 推薦回放保存需要完整的 RecommendationPortfolioBacktestResultDTO。",
            )
            return

        profile_id = config.get("profile_id") or "advanced"
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        default_name = f"Port_{profile_id}_{timestamp}"

        dialog = QDialog(self)
        dialog.setWindowTitle("保存推薦回測結果")
        dialog.setMinimumWidth(520)
        dialog_layout = QVBoxLayout(dialog)

        dialog_layout.addWidget(QLabel("執行名稱:"))
        name_input = QLineEdit(default_name)
        dialog_layout.addWidget(name_input)

        dialog_layout.addWidget(QLabel("備註（可選）:"))
        notes_input = QTextEditDialog()
        notes_input.setMaximumHeight(100)
        dialog_layout.addWidget(notes_input)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            run_name = name_input.text().strip() or default_name
            notes = notes_input.toPlainText().strip()

            start_date = self.start_date.date().toString("yyyy-MM-dd")
            end_date = self.end_date.date().toString("yyyy-MM-dd")

            try:
                run_params = dict(getattr(self, "current_recommendation_portfolio_run_params", {}) or {})
                run_params.setdefault("start_date", start_date)
                run_params.setdefault("end_date", end_date)
                run_params.setdefault("initial_capital", self.capital_input.value())
                run_params.setdefault("rebalance_frequency", self._recommendation_portfolio_rebalance_value())
                run_params.setdefault("top_n", self.recommendation_portfolio_top_n.value())
                run_params.setdefault("allocation_method", self._recommendation_portfolio_allocation_value())
                run_params.setdefault("holding_days", self.recommendation_portfolio_holding_days.value())
                self.current_recommendation_portfolio_run_params = run_params
                run_id = self._save_recommendation_portfolio_to_research_registry(run_name, notes)
                QMessageBox.information(
                    self,
                    "成功",
                    "推薦組合回測結果已保存到 Research Run Registry。\n\n"
                    f"Run ID: {run_id}\n"
                    f"Run 名稱: {run_name}\n"
                    f"Profile: {config.get('profile_name') or config.get('profile_id') or '進階模式'}\n"
                    f"股票檔數: {len(getattr(result, 'stock_results', []) or [])}\n\n"
                    "可於 Research Run Registry 查看這筆紀錄；「歷史推薦回測」下拉選單目前僅顯示舊格式紀錄。"
                )

                self._on_research_run_saved(run_id)

                # Registry ID 不屬於 legacy portfolio repository 的歷史清單。
                self.delete_portfolio_result_btn.setEnabled(False)
                self.promote_portfolio_result_btn.setEnabled(False)
                self.promote_portfolio_result_btn.setToolTip("Research Run Registry 紀錄目前不支援此處的 legacy 策略升級流程。")
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"保存失敗: {str(e)}")

    def _delete_recommendation_portfolio_result(self):
        """刪除選中的歷史推薦回測紀錄"""
        run_id = getattr(self, "current_portfolio_run_id", None)
        if not run_id or not self.portfolio_run_repository:
            QMessageBox.warning(self, "錯誤", "沒有選中可刪除的歷史紀錄")
            return

        reply = QMessageBox.question(
            self,
            "確認刪除",
            "確定要永久刪除此筆推薦組合回測紀錄嗎？這項操作無法復原。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            try:
                success = self.portfolio_run_repository.delete_run(run_id)
                if success:
                    QMessageBox.information(self, "成功", "該筆推薦回測紀錄已刪除。")
                    self.current_portfolio_run_id = None
                    self.current_recommendation_portfolio_result = None
                    self._portfolio_history_loaded_items = [
                        item for item in self._portfolio_history_loaded_items if item[1] != run_id
                    ]
                    combo = getattr(self, "portfolio_history_combo", None)
                    if combo is not None:
                        with QSignalBlocker(combo):
                            remove_idx = combo.findData(run_id)
                            if remove_idx >= 0:
                                combo.removeItem(remove_idx)
                            combo.setCurrentIndex(0)

                    self._on_research_run_deleted(run_id)

                    # 清除 UI 上的結果顯示
                    self.portfolio_summary_text.clear()
                    self.portfolio_period_table.setModel(None)
                    self.portfolio_stock_table.setModel(None)
                    self.portfolio_trades_table.setModel(None)

                    # 禁用保存/刪除按鈕
                    self.save_portfolio_result_btn.setEnabled(False)
                    self.delete_portfolio_result_btn.setEnabled(False)
                    self.promote_portfolio_result_btn.setEnabled(False)
                else:
                    QMessageBox.warning(self, "錯誤", "刪除失敗，紀錄可能已被手動移除。")
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"刪除失敗: {str(e)}")

    def _on_portfolio_history_changed(self, index):
        """當選取不同的歷史推薦回測時"""
        if index < 0 or not self.portfolio_run_repository:
            return

        run_id = self.portfolio_history_combo.itemData(index)
        if run_id == self._PORTFOLIO_HISTORY_LOAD_MORE_SENTINEL:
            preserved = getattr(self, "current_portfolio_run_id", None)
            with QSignalBlocker(self.portfolio_history_combo):
                target_idx = self.portfolio_history_combo.findData(preserved) if preserved else 0
                self.portfolio_history_combo.setCurrentIndex(target_idx if target_idx >= 0 else 0)
            self._refresh_portfolio_history_combo_async(append=True)
            return
        if run_id == self._PORTFOLIO_HISTORY_RETRY_SENTINEL:
            with QSignalBlocker(self.portfolio_history_combo):
                self.portfolio_history_combo.setCurrentIndex(0)
            self._retry_portfolio_history_load()
            return
        if not run_id:
            # 選擇了引導項目 "-- 選擇歷史推薦回測 --"
            self.delete_portfolio_result_btn.setEnabled(False)
            self.promote_portfolio_result_btn.setEnabled(False)
            return

        try:
            loaded_data = self.portfolio_run_repository.load_run(run_id)
            if not loaded_data:
                QMessageBox.warning(self, "錯誤", "無法載入該筆推薦回測。")
                return

            self.current_portfolio_run_id = run_id
            self.current_recommendation_registry_run_id = None
            self._recommendation_portfolio_result_source = "legacy_history"
            self._recommendation_portfolio_result_generation = None
            result_dto = loaded_data["result_dto"]

            # 渲染歷史結果
            self._show_recommendation_portfolio_result(
                result_dto,
                result_source="legacy_history",
            )

            # 追加顯示 Metadata / 備註
            notes = loaded_data.get("notes", "")
            if notes and hasattr(self, "portfolio_summary_text"):
                self.portfolio_summary_text.append(f"\n歷史備註：\n{notes}")

            # 載入歷史回測後，禁用保存（因為已經存過了），啟用刪除
            self.save_portfolio_result_btn.setEnabled(False)
            self.delete_portfolio_result_btn.setEnabled(True)
            self.promote_portfolio_result_btn.setEnabled(not bool(loaded_data.get("promoted_version_id")))
        except Exception as e:
            QMessageBox.critical(self, "錯誤", f"載入歷史回測失敗: {str(e)}")

    def _promote_recommendation_portfolio_result(self):
        """將已保存的推薦組合回測升級成策略版本。"""
        run_id = getattr(self, "current_portfolio_run_id", None)
        if not run_id or not self.portfolio_promotion_service:
            QMessageBox.warning(self, "錯誤", "請先保存或載入一筆推薦組合回測紀錄。")
            return

        reply = QMessageBox.question(
            self,
            "確認升級",
            "確定要將此推薦組合回測升級為策略版本嗎？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        version_id = self.portfolio_promotion_service.promote_to_strategy_version(run_id)
        if not version_id:
            QMessageBox.warning(self, "無法升級", "此推薦組合回測未達最低升級條件，或紀錄已不存在。")
            return

        QMessageBox.information(
            self,
            "升級完成",
            self._build_portfolio_promotion_success_message(version_id, run_id),
        )
        self.promote_portfolio_result_btn.setEnabled(False)
        self._on_strategy_version_promoted(version_id)
        index = self.portfolio_history_combo.findData(run_id)
        if index >= 0:
            with QSignalBlocker(self.portfolio_history_combo):
                self.portfolio_history_combo.setCurrentIndex(index)

    def _build_portfolio_promotion_success_message(self, version_id: str, run_id: str) -> str:
        """建立推薦回放升級完成後的下一步提示。"""
        return build_portfolio_promotion_success_message(version_id, run_id)

    def _init_parameter_descriptions(self):
        """初始化參數說明資料結構（集中管理）"""
        self.parameter_descriptions = PARAMETER_DESCRIPTIONS
        self.parameter_display_names = PARAMETER_DISPLAY_NAMES

    def _format_summary(self, report: BacktestReportDTO) -> str:
        """格式化詳細回測摘要，卡面已列的首要數值不重複顯示。"""
        return format_backtest_summary(report, prominent_metrics_displayed=True)



    def _get_default_strategy_config(self) -> Dict[str, Any]:
        """獲取預設策略配置"""
        return {
            'technical': {
                'momentum': {
                    'enabled': True,
                    'rsi': {'enabled': True, 'period': 14},
                    'macd': {'enabled': True, 'fast': 12, 'slow': 26, 'signal': 9},
                    'kd': {'enabled': False}
                },
                'volatility': {
                    'enabled': False,
                    'bollinger': {'enabled': False, 'window': 20, 'std': 2},
                    'atr': {'enabled': True, 'period': 14}
                },
                'trend': {
                    'enabled': True,
                    'adx': {'enabled': True, 'period': 14},
                    'ma': {'enabled': True, 'windows': [5, 10, 20, 60]}
                }
            },
            'patterns': {
                'selected': []
            },
            'signals': {
                'technical_indicators': ['momentum', 'trend'],
                'volume_conditions': ['increasing'],
                'weights': {'pattern': 0.30, 'technical': 0.50, 'volume': 0.20}
            },
            'filters': {},
            'regime': None,
            'use_deviation_weighted': True
        }

    def _populate_strategy_combo(self):
        """填充策略下拉選單"""
        try:
            # 確保策略模組已導入（觸發註冊）
            import decision_module.strategies

            strategies = StrategyRegistry.list_strategies()
            logger.info(f"[BacktestView] 已註冊的策略: {list(strategies.keys())}")

            if not strategies:
                # 如果沒有策略，顯示提示
                self.strategy_combo.addItem("無可用策略", None)
                return

            for strategy_id, info in strategies.items():
                # 處理 StrategyMeta 對象或字典
                if isinstance(info, dict):
                    name = info.get('name', strategy_id)
                else:
                    # 如果是 StrategyMeta 對象，使用屬性訪問
                    name = getattr(info, 'name', strategy_id)
                self.strategy_combo.addItem(name, strategy_id)
                logger.info(f"[BacktestView] 添加策略: {name} ({strategy_id})")
        except Exception as e:
            import traceback
            logger.error(f"[BacktestView] 載入策略列表失敗: {e}")
            logger.error(traceback.format_exc())
            self.strategy_combo.addItem("載入策略失敗", None)

    def _selected_strategy_spec(self, params: dict[str, Any] | None = None) -> StrategySpec:
        """本次回測／規則卡／Walk-forward 共用同一登記版本與原參數。"""
        strategy_id = self.strategy_combo.currentData()
        if not isinstance(strategy_id, str) or not strategy_id:
            raise ValueError("請先選擇已登記的策略")
        spec = registered_strategy_spec(
            strategy_id, name=self.strategy_combo.currentText(),
            description=self.strategy_desc.text(),
            config={**self._get_default_strategy_config(),
                    "params": self._get_strategy_params() if params is None else params},
        )
        pin = getattr(self, "_library_strategy_pin", None)
        if pin is not None and pin != (spec.strategy_id, spec.strategy_version):
            raise ValueError("策略庫選取的版本已不再是目前可執行版本；請重新選取")
        return spec

    @staticmethod
    def can_select_registered_strategy(strategy_id: str, version: str) -> bool:
        """目前執行面板只支援登記中的版本；歷史保存版本保持唯讀。"""
        try:
            spec = registered_strategy_spec(strategy_id, config={})
        except (TypeError, ValueError):
            return False
        return (spec.strategy_id, spec.strategy_version) == (strategy_id, version)

    def select_registered_strategy(self, strategy_id: str, version: str) -> bool:
        """精確選取可執行版本並顯示設定；不開始運算或保存。"""
        if not self.can_select_registered_strategy(strategy_id, version):
            return False
        index = self.strategy_combo.findData(strategy_id)
        if index < 0:
            return False
        self.strategy_combo.setCurrentIndex(index)
        self._on_strategy_changed()
        self._library_strategy_pin = (strategy_id, version)
        source = getattr(self, "saved_parameter_source_label", None)
        if source is not None:
            source.setText(
                f"策略庫草稿｜{self.strategy_combo.currentText()} · 登記版 {version}｜"
                "請核對標的與區間，再執行回測。"
            )
        self._set_config_panel_collapsed(False)
        return True

    def prepare_saved_strategy_draft(
        self, strategy_id: str, saved_version: str, saved_id: str, params: object,
    ) -> None:
        """以同策略目前登記版本建立可編輯草稿，保存原件保持唯讀。"""
        if (not isinstance(saved_id, str) or not saved_id.strip()
                or not isinstance(saved_version, str) or not saved_version.strip()
                or not isinstance(params, dict)):
            raise ValueError("保存版本或參數不可用。")
        if self._execution_worker_pending or (self.worker is not None and self.worker.isRunning()):
            raise ValueError("回測尚在執行或收尾。")
        spec = registered_strategy_spec(strategy_id, config={})
        _, definitions = self._strategy_form_metadata(strategy_id)
        if set(params) != set(definitions):
            raise ValueError("保存參數欄位與目前登記版本不同，無法完整複製。")
        for key, descriptor in definitions.items():
            field, _ = self._make_strategy_param_widget(key, descriptor)
            try:
                if not self._set_saved_param_value(field, params[key]):
                    raise ValueError(f"保存參數 {key} 無法以目前欄位精確表示。")
            finally:
                field.deleteLater()
        if self.strategy_combo.findData(strategy_id) < 0:
            raise ValueError("此策略目前未列在回測執行選單。")
        mode = self.research_lab_mode_combo.findData("single_stock")
        if mode >= 0:
            self.research_lab_mode_combo.setCurrentIndex(mode)
        for group in (getattr(self, "optimization_group", None), getattr(self, "wf_group", None)):
            if group is not None:
                group.setChecked(False)
        if not self.select_registered_strategy(strategy_id, spec.strategy_version):
            raise ValueError("目前登記版本已變更，請重新選取。")
        for key, value in params.items():
            self._set_saved_param_value(self.param_widgets[key], value)
        self.saved_parameter_source_label.setText(
            f"參數複製自 {saved_id}（保存版 {saved_version}）｜草稿執行版 {spec.strategy_version}"
        )
        self.saved_parameter_source_label.show()
        config_panel = self.config_panel
        if hasattr(config_panel, "guided_readability_toggle"):
            config_panel.guided_readability_toggle.setChecked(True)

    def _set_saved_param_value(self, field: QComboBox | QSpinBox | QDoubleSpinBox, value: Any) -> bool:
        if isinstance(field, QComboBox):
            if type(value) not in {str, int, float, Decimal, bool}:
                return False
            index = field.findData(str(value))
            if index < 0:
                return False
            field.setCurrentIndex(index)
            return True
        if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
            return False
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return False
        if not number.is_finite() or not field.minimum() <= number <= field.maximum():
            return False
        if isinstance(field, QSpinBox):
            if number != number.to_integral_value():
                return False
            field.setValue(int(number))
        else:
            # Qt 顯示欄位以 double 接收；往返須保有保存值的精度。
            field.setValue(float(number))
        return Decimal(str(field.value())) == number

    def prepare_stock_research(self, context) -> bool:
        """只預填一般查股代號，不保存清單、帶入舊價格或啟動回測。"""
        from app_module.research_session import ResearchStockContextDTO

        if (type(context) is not ResearchStockContextDTO
                or context.source_kind != "explicit_latest_stock_research"
                or not context.stock_code or context.stock_code != context.stock_code.strip()
                or getattr(self, "_shutting_down", False)):
            return False
        worker = getattr(self, "worker", None)
        if worker is not None and worker.isRunning():
            return False
        mode_index = self.research_lab_mode_combo.findData("single_stock")
        if mode_index < 0:
            return False
        self.research_lab_mode_combo.setCurrentIndex(mode_index)
        self.stock_mode_combo.setCurrentText("單一股票")
        self.stock_code_input.setText(context.stock_code)
        self._prepared_stock_research_context = context
        if not hasattr(self, "stock_research_reference_label"):
            self.stock_research_reference_label = QLabel(self.config_panel)
            self.stock_research_reference_label.setWordWrap(True)
            self.config_panel.layout().insertWidget(0, self.stock_research_reference_label)
        self.stock_research_reference_label.setText(
            f"由一般個股研究預填：{context.stock_code}。只帶代號；回測將使用其自身配置的資料、期間與成本，"
            "原報告不是回測價格或可用資格證明。請檢查設定後另行執行。"
        )
        self._set_config_panel_collapsed(False)
        return True

    def _show_strategy_rule_card(self):
        """只投影此次回測設定；不替既有 run 補來源身份。"""
        from app_module.strategy_rule_card_readmodel import read_strategy_rule_card
        from ui_qt.widgets.strategy_rule_card_dialog import StrategyRuleCardDialog
        strategy_id = self.strategy_combo.currentData()
        if not strategy_id:
            QMessageBox.warning(self, "規則說明", "請先選擇策略。")
            return
        try:
            spec = BacktestView._selected_strategy_spec(self)
        except ValueError as exc:
            QMessageBox.warning(self, "策略版本不可用", str(exc))
            return
        card = read_strategy_rule_card(spec, result_kind="historical_backtest")
        StrategyRuleCardDialog(card, self).exec()

    def _on_strategy_changed(self):
        """策略選擇改變"""
        self._library_strategy_pin = None
        self.saved_parameter_source_label.clear()
        self.saved_parameter_source_label.hide()
        self.strategyDraftChanged.emit()
        strategy_id = self.strategy_combo.currentData()
        if not strategy_id:
            self.strategy_desc.setText("請選擇策略")
            self._update_params_form({})
            return

        try:
            desc, params = self._strategy_form_metadata(strategy_id)
            self.strategy_desc.setText(desc)

            # 檢查參數最佳化區塊是否勾選
            # 如果勾選，參數顯示在參數最佳化區塊；如果沒有勾選，參數顯示在策略配置區塊
            optimization = getattr(self, "optimization_group", None)
            if optimization is not None and optimization.isChecked():
                # 勾選時：更新參數最佳化表單，隱藏策略配置區塊的參數
                self.params_widget.setVisible(False)
                self._update_optimization_params_form()
            else:
                # 沒有勾選時：更新策略配置表單，顯示策略配置區塊的參數
                self.params_widget.setVisible(True)
            self._update_params_form(params or {})
        except Exception as e:
            import traceback
            logger.info("[BacktestView] 更新策略資訊失敗: {e}")
            logger.error(traceback.format_exc())
            self.strategy_desc.setText(f"載入策略資訊失敗: {str(e)}")
            self._update_params_form({})

    @staticmethod
    def _strategy_form_metadata(strategy_id: str) -> tuple[str, dict[str, Any]]:
        info = StrategyRegistry.list_strategies().get(strategy_id)
        if not info:
            raise ValueError(f"找不到策略 {strategy_id} 的資訊")
        if isinstance(info, dict):
            description = info.get("description", "")
            params = info.get("params") or info.get("default_params")
        else:
            description = getattr(info, "description", "")
            params = getattr(info, "default_params", None)
        if not params:
            meta = StrategyRegistry.get_strategy_meta(strategy_id)
            params = (
                meta.get("params", meta.get("default_params")) if isinstance(meta, dict)
                else getattr(meta, "default_params", None)
            )
        return description, params or {}

    @staticmethod
    def _choice_display_text(param_name: str, value: Any) -> str:
        return choice_display_text(param_name, value)

    def _add_choice_items(self, combo: QComboBox, param_name: str, choices: list[Any]) -> None:
        for choice in choices:
            combo.addItem(self._choice_display_text(param_name, choice), str(choice))

    @staticmethod
    def _combo_raw_value(combo: QComboBox) -> str:
        data = combo.currentData()
        if data is not None:
            return str(data)
        return combo.currentText()

    @staticmethod
    def _set_combo_raw_value(combo: QComboBox, value: Any) -> bool:
        idx = combo.findData(str(value))
        if idx < 0:
            idx = combo.findText(str(value))
        if idx >= 0:
            combo.setCurrentIndex(idx)
            return True
        return False

    def _update_params_form(self, params: Dict):
        """更新參數表單"""
        # 清除舊的參數控件
        while self.params_layout.count():
            child = self.params_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        self.param_widgets = {}
        self.param_labels = {}

        for param_name, param_info in params.items():
            widget, description = self._make_strategy_param_widget(param_name, param_info)
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(lambda _index: self.strategyDraftChanged.emit())
                if param_name == "threshold_mode":
                    widget.currentIndexChanged.connect(self._on_threshold_mode_changed)
            else:
                widget.valueChanged.connect(lambda _value: self.strategyDraftChanged.emit())
            label = QLabel(description)
            self.params_layout.addRow(label, widget)
            self.param_widgets[param_name] = widget
            self.param_labels[param_name] = label

            # 為策略參數添加 tooltip
            if param_name in self.parameter_descriptions:
                desc = self.parameter_descriptions[param_name]
                tooltip_lines = desc.get('tooltip_lines', [])
                if tooltip_lines:
                    tooltip_text = '\n'.join(tooltip_lines)
                    widget.setToolTip(tooltip_text)
                    label.setToolTip(tooltip_text)

        # 觸發一次隱藏/顯示切換
        self._on_threshold_mode_changed()

    def _make_strategy_param_widget(
        self, name: str, info: Any,
    ) -> tuple[QComboBox | QSpinBox | QDoubleSpinBox, str]:
        choices = []
        if isinstance(info, dict):
            kind = info.get("type", "float")
            value = info.get("default", 0)
            description = info.get("description") or name
            choices = info.get("choices", [])
        else:
            value = info
            description = name.replace("_", " ").title()
            if name == "threshold_mode":
                kind, choices = "choice", ["fixed", "quantile"]
            elif name == "quantile_method":
                kind, choices = "choice", ["nearest_rank"]
            else:
                kind = "int" if isinstance(value, int) else "float"
                if kind == "float":
                    try:
                        value = float(value)
                    except (ValueError, TypeError):
                        value = 0
        description = getattr(self, "parameter_display_names", {}).get(name, description)
        if kind == "choice":
            combo = QComboBox()
            self._add_choice_items(combo, name, choices)
            self._set_combo_raw_value(combo, value)
            return combo, description
        if kind == "int":
            integer = QSpinBox()
            if name in {"buy_quantile_bp", "sell_quantile_bp"}:
                integer.setRange(0, 10000)
            elif name == "quantile_warmup_observations":
                integer.setRange(60, 60)
            else:
                integer.setRange(0, 1000)
            integer.setValue(int(value))
            return integer, description
        decimal = QDoubleSpinBox()
        decimal.setRange(0, 1000)
        decimal.setDecimals(2)
        decimal.setValue(float(value))
        return decimal, description

    def _on_threshold_mode_changed(self):
        """當門檻模式改變時，動態隱藏/顯示對應參數"""
        threshold_mode_widget = self.param_widgets.get('threshold_mode')
        if not threshold_mode_widget or not isinstance(threshold_mode_widget, QComboBox):
            return

        mode = self._combo_raw_value(threshold_mode_widget)
        is_fixed = (mode == 'fixed')

        # 固定分數參數
        fixed_params = ['buy_score', 'sell_score']
        # 分位數參數
        quantile_params_list = ['buy_quantile_bp', 'sell_quantile_bp', 'quantile_warmup_observations', 'quantile_method']

        for param_name in fixed_params:
            if param_name in self.param_widgets:
                self.param_widgets[param_name].setVisible(is_fixed)
                self.param_labels[param_name].setVisible(is_fixed)

        for param_name in quantile_params_list:
            if param_name in self.param_widgets:
                self.param_widgets[param_name].setVisible(not is_fixed)
                self.param_labels[param_name].setVisible(not is_fixed)

    def _get_strategy_params(self) -> Dict:
        """獲取策略參數"""
        params = {}
        for param_name, widget in getattr(self, 'param_widgets', {}).items():
            if isinstance(widget, QSpinBox):
                params[param_name] = widget.value()
            elif isinstance(widget, QDoubleSpinBox):
                params[param_name] = widget.value()
            elif isinstance(widget, QComboBox):
                params[param_name] = self._combo_raw_value(widget)
        if getattr(self, 'optimization_group', None) is not None and self.optimization_group.isChecked():
            for param_name, widgets in getattr(self, 'optimization_param_widgets', {}).items():
                fixed_widget = widgets.get('fixed') if isinstance(widgets, dict) else None
                if isinstance(fixed_widget, (QSpinBox, QDoubleSpinBox)):
                    params[param_name] = fixed_widget.value()
                elif isinstance(fixed_widget, QComboBox):
                    params[param_name] = self._combo_raw_value(fixed_widget)
        return params

    # ========== 策略預設相關方法 ==========

    def _populate_preset_combo(self):
        """填充預設下拉選單"""
        if not self.preset_service:
            logger.info("[BacktestView] PresetService 未初始化，無法載入預設")
            return

        self.preset_combo.clear()
        self.preset_combo.addItem("-- 選擇預設 --", None)

        try:
            presets = self.preset_service.list_presets()
            logger.info("[BacktestView] 找到 {len(presets)} 個預設")

            if not presets:
                # 如果沒有預設，顯示提示
                self.preset_combo.addItem("（尚無預設，請先儲存）", None)
            else:
                for preset in presets:
                    name = preset.get('name', '')
                    preset_id = preset.get('preset_id', '')
                    if name and preset_id:
                        self.preset_combo.addItem(name, preset_id)
                        logger.info("[BacktestView] 添加預設: {name} ({preset_id})")
        except Exception as e:
            import traceback
            logger.info("[BacktestView] 載入預設列表失敗: {e}")
            logger.error(traceback.format_exc())
            self.preset_combo.addItem("（載入失敗）", None)

    def _save_preset(self):
        """儲存策略預設"""
        if not self.preset_service:
            QMessageBox.warning(self, "錯誤", "預設服務未初始化")
            return

        # 獲取當前策略設定
        strategy_id = self.strategy_combo.currentData()
        if not strategy_id:
            QMessageBox.warning(self, "錯誤", "請先選擇策略")
            return

        params = self._get_strategy_params()

        # 彈出對話框輸入名稱
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "儲存預設", "請輸入預設名稱:")
        if not ok or not name.strip():
            return

        try:
            preset_id = self.preset_service.save_preset(
                name=name.strip(),
                strategy_id=strategy_id,
                params=params
            )
            QMessageBox.information(self, "成功", f"預設已儲存: {name}")
            self._populate_preset_combo()
            # 選中剛儲存的預設
            index = self.preset_combo.findData(preset_id)
            if index >= 0:
                self.preset_combo.setCurrentIndex(index)
        except Exception as e:
            QMessageBox.critical(self, "錯誤", f"儲存失敗: {str(e)}")

    def _load_preset(self):
        """載入策略預設"""
        if not self.preset_service:
            QMessageBox.warning(self, "錯誤", "預設服務未初始化")
            return

        preset_id = self.preset_combo.currentData()
        if not preset_id:
            QMessageBox.warning(self, "提示", "請先選擇要載入的預設")
            return

        preset = self.preset_service.load_preset(preset_id)
        if preset is None:
            QMessageBox.warning(self, "錯誤", "載入預設失敗")
            return

        # 載入策略
        index = self.strategy_combo.findData(preset.strategy_id)
        if index >= 0:
            self.strategy_combo.setCurrentIndex(index)

        # 載入參數
        for param_name, value in preset.params.items():
            if param_name in getattr(self, 'param_widgets', {}):
                widget = self.param_widgets[param_name]
                if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                    widget.setValue(value)
                elif isinstance(widget, QComboBox):
                    self._set_combo_raw_value(widget, value)

        QMessageBox.information(
            self,
            "預設已載入",
            f"已載入預設：{preset.name}\n策略：{preset.strategy_id}\n參數數量：{len(preset.params)}",
        )

    def _delete_preset(self):
        """刪除策略預設"""
        if not self.preset_service:
            return

        preset_id = self.preset_combo.currentData()
        if not preset_id:
            QMessageBox.warning(self, "錯誤", "請選擇要刪除的預設")
            return

        reply = QMessageBox.question(
            self, "確認刪除", "確定要刪除此預設嗎？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            if self.preset_service.delete_preset(preset_id):
                QMessageBox.information(self, "成功", "預設已刪除")
                self._populate_preset_combo()
            else:
                QMessageBox.warning(self, "錯誤", "刪除失敗")

    # ========== 選股清單相關方法 ==========

    def _populate_watchlist_combo(self):
        """填充選股清單下拉選單，讀取失敗時顯示頁內警告避免誤判為空清單。"""
        self.watchlist_combo.clear()
        self.watchlist_combo.addItem("-- 選擇清單 --", None)
        load_errors: List[str] = []

        # 先加入跨 Tab 共用的觀察清單（如果可用）
        if self.watchlist_service:
            try:
                default_watchlist = self.watchlist_service.get_default_watchlist()
                if default_watchlist and len(default_watchlist.items) > 0:
                    display_name = f"{default_watchlist.name} ({len(default_watchlist.items)}檔)"
                    self.watchlist_combo.addItem(display_name, "watchlist_default")
            except Exception as exc:
                logger.warning("回測載入預設觀察清單失敗：%s", exc)
                load_errors.append("預設觀察清單讀取失敗")

        # 再加入 Backtest 專用的選股清單（UniverseService）
        if self.universe_service:
            try:
                watchlists = self.universe_service.list_watchlists()
                for watchlist in watchlists:
                    name = watchlist.get('name', '')
                    count = watchlist.get('count', 0)
                    watchlist_id = watchlist.get('watchlist_id', '')
                    display_name = f"{name} ({count}檔)"
                    self.watchlist_combo.addItem(display_name, watchlist_id)
            except Exception as exc:
                logger.warning("回測載入選股清單失敗：%s", exc)
                load_errors.append("回測選股清單讀取失敗")

        status_label = self.watchlist_status_label
        if status_label is not None:
            if load_errors:
                status_label.setText(f"⚠ {'、'.join(load_errors)}（與空清單不同，請稍後重試或檢查資料來源）。")
                status_label.setToolTip("、".join(load_errors))
                status_label.show()
            else:
                status_label.clear()
                status_label.setToolTip("")
                status_label.hide()

    def _on_stock_mode_changed(self, mode: str):
        """股票模式切換"""
        self.config_panel._on_stock_mode_changed(mode)

    def _manage_watchlists(self):
        """管理選股清單"""
        if not self.universe_service:
            QMessageBox.warning(self, "錯誤", "選股清單服務未初始化")
            return

        # 創建管理對話框
        dialog = QDialog(self)
        dialog.setWindowTitle("管理選股清單")
        dialog.setMinimumSize(520, 460)
        dialog_layout = QVBoxLayout(dialog)

        # 清單列表
        list_group = QGroupBox("選股清單")
        list_layout = QVBoxLayout()

        self.watchlist_manage_list = QListWidget()
        ensure_visible_rows(self.watchlist_manage_list, rows=5)
        self._refresh_watchlist_manage_list()
        list_layout.addWidget(self.watchlist_manage_list)

        # 按鈕行
        btn_row = QHBoxLayout()

        create_btn = QPushButton("新增")
        create_btn.clicked.connect(lambda: self._create_watchlist(dialog))
        btn_row.addWidget(create_btn)

        edit_btn = QPushButton("編輯")
        edit_btn.clicked.connect(lambda: self._edit_watchlist(dialog))
        btn_row.addWidget(edit_btn)

        delete_btn = QPushButton("刪除")
        delete_btn.clicked.connect(lambda: self._delete_watchlist(dialog))
        btn_row.addWidget(delete_btn)

        btn_row.addStretch()
        list_layout.addLayout(btn_row)

        list_group.setLayout(list_layout)
        dialog_layout.addWidget(list_group)

        # 關閉按鈕
        close_btn = QPushButton("關閉")
        close_btn.clicked.connect(dialog.accept)
        dialog_layout.addWidget(close_btn)

        dialog.exec()

        # 刷新下拉選單
        self._populate_watchlist_combo()

    def _refresh_watchlist_manage_list(self):
        """刷新清單管理列表"""
        if not hasattr(self, 'watchlist_manage_list'):
            return

        self.watchlist_manage_list.clear()
        watchlists = self.universe_service.list_watchlists()
        for watchlist in watchlists:
            name = watchlist.get('name', '')
            count = watchlist.get('count', 0)
            watchlist_id = watchlist.get('watchlist_id', '')
            display_text = f"{name} ({count}檔)"
            item = QListWidgetItem(display_text)
            item.setData(Qt.ItemDataRole.UserRole, watchlist_id)
            self.watchlist_manage_list.addItem(item)

    def _create_watchlist(self, parent_dialog):
        """創建新清單"""
        dialog = QDialog(parent_dialog)
        dialog.setWindowTitle("新增選股清單")
        dialog.setMinimumSize(520, 440)
        dialog_layout = QVBoxLayout(dialog)

        dialog_layout.addWidget(QLabel("清單名稱:"))
        name_input = QLineEdit()
        dialog_layout.addWidget(name_input)

        dialog_layout.addWidget(QLabel("股票代號（每行一個或逗號分隔）:"))
        codes_input = QTextEdit()
        codes_input.setMinimumHeight(200)
        dialog_layout.addWidget(codes_input)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            name = name_input.text().strip()
            if not name:
                QMessageBox.warning(parent_dialog, "錯誤", "請輸入清單名稱")
                return

            # 解析股票代號
            codes_text = codes_input.toPlainText().strip()
            codes = []
            for line in codes_text.split('\n'):
                line = line.strip()
                if ',' in line:
                    codes.extend([c.strip() for c in line.split(',') if c.strip()])
                elif line:
                    codes.append(line)

            if not codes:
                QMessageBox.warning(parent_dialog, "錯誤", "請輸入至少一個股票代號")
                return

            try:
                self.universe_service.save_watchlist(
                    name=name,
                    codes=codes
                )
                QMessageBox.information(parent_dialog, "成功", f"清單已創建: {name}")
                self._refresh_watchlist_manage_list()
            except Exception as e:
                QMessageBox.critical(parent_dialog, "錯誤", f"創建失敗: {str(e)}")

    def _edit_watchlist(self, parent_dialog):
        """編輯清單"""
        selected_items = self.watchlist_manage_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(parent_dialog, "錯誤", "請選擇要編輯的清單")
            return

        watchlist_id = selected_items[0].data(Qt.ItemDataRole.UserRole)
        watchlist = self.universe_service.load_watchlist(watchlist_id)
        if not watchlist:
            QMessageBox.warning(parent_dialog, "錯誤", "載入清單失敗")
            return

        dialog = QDialog(parent_dialog)
        dialog.setWindowTitle("編輯選股清單")
        dialog.setMinimumSize(520, 440)
        dialog_layout = QVBoxLayout(dialog)

        dialog_layout.addWidget(QLabel("清單名稱:"))
        name_input = QLineEdit(watchlist.name)
        dialog_layout.addWidget(name_input)

        dialog_layout.addWidget(QLabel("股票代號（每行一個或逗號分隔）:"))
        codes_input = QTextEdit('\n'.join(watchlist.codes))
        codes_input.setMinimumHeight(200)
        dialog_layout.addWidget(codes_input)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            name = name_input.text().strip()
            if not name:
                QMessageBox.warning(parent_dialog, "錯誤", "請輸入清單名稱")
                return

            # 解析股票代號
            codes_text = codes_input.toPlainText().strip()
            codes = []
            for line in codes_text.split('\n'):
                line = line.strip()
                if ',' in line:
                    codes.extend([c.strip() for c in line.split(',') if c.strip()])
                elif line:
                    codes.append(line)

            if not codes:
                QMessageBox.warning(parent_dialog, "錯誤", "請輸入至少一個股票代號")
                return

            try:
                self.universe_service.save_watchlist(
                    name=name,
                    codes=codes,
                    watchlist_id=watchlist_id  # 更新現有清單
                )
                QMessageBox.information(parent_dialog, "成功", f"清單已更新: {name}")
                self._refresh_watchlist_manage_list()
            except Exception as e:
                QMessageBox.critical(parent_dialog, "錯誤", f"更新失敗: {str(e)}")

    def _delete_watchlist(self, parent_dialog):
        """刪除清單"""
        selected_items = self.watchlist_manage_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(parent_dialog, "錯誤", "請選擇要刪除的清單")
            return

        watchlist_id = selected_items[0].data(Qt.ItemDataRole.UserRole)
        item_text = selected_items[0].text()

        reply = QMessageBox.question(
            parent_dialog, "確認刪除", f"確定要刪除清單「{item_text}」嗎？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            try:
                if self.universe_service.delete_watchlist(watchlist_id):
                    QMessageBox.information(parent_dialog, "成功", "清單已刪除")
                    self._refresh_watchlist_manage_list()
                else:
                    QMessageBox.warning(parent_dialog, "錯誤", "刪除失敗")
            except Exception as e:
                QMessageBox.critical(parent_dialog, "錯誤", f"刪除失敗: {str(e)}")

    def load_from_recommendation(self, config: Dict[str, Any]):
        """從推薦結果載入回測配置（Phase 3.3：一鍵送回測）

        Args:
            config: 回測配置（包含 stock_list, profile_id, strategy_config, regime 等）
        """
        try:
            if config.get("mode") == "recommendation_portfolio":
                self._load_recommendation_portfolio_config(config)
                return

            stock_list = config.get('stock_list', [])
            if not stock_list:
                QMessageBox.warning(self, "錯誤", "股票清單為空")
                return

            # 切換到選股清單模式
            # 切換到批次股票回測模式
            index = self.research_lab_mode_combo.findData("batch_stock")
            if index >= 0:
                self.research_lab_mode_combo.setCurrentIndex(index)

            self.stock_mode_combo.setCurrentText("選股清單")

            # 創建臨時選股清單（如果 universe_service 可用）
            if self.universe_service:
                profile_name = config.get('profile_name') or config.get('profile_id') or '推薦結果'
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                watchlist_name = f"{profile_name}_{timestamp}"
                source = config.get("source") or "recommendation"
                watchlist_id = self.universe_service.save_watchlist(
                    name=watchlist_name,
                    codes=stock_list,
                    source=source,
                    description=f"來自{profile_name}：Profile={config.get('profile_id', 'N/A')}, Regime={config.get('regime', 'N/A')}"
                )

                # 選擇剛創建的清單
                self._populate_watchlist_combo()
                index = self.watchlist_combo.findData(watchlist_id)
                if index >= 0:
                    self.watchlist_combo.setCurrentIndex(index)

            # 設置執行價格（根據 Profile 風險等級）
            profile_id = config.get('profile_id', '')
            if profile_id == 'momentum':
                # 暴衝策略：使用 next_open（更激進）
                self.execution_price_combo.setCurrentIndex(0)
            else:
                # 穩健/長期策略：使用 close（更保守）
                self.execution_price_combo.setCurrentIndex(1)

            # 設置日期範圍（預設最近 6 個月）
            end_date = taipei_qdate()
            start_date = end_date.addMonths(-6)
            self.start_date.setDate(start_date)
            self.end_date.setDate(end_date)

            QMessageBox.information(
                self,
                "載入成功",
                f"已載入 {len(stock_list)} 檔股票到回測配置\n\n"
                f"請檢查並調整回測參數後執行回測。"
            )
        except Exception as e:
            import traceback
            logger.error(f"[BacktestView] 載入推薦結果失敗: {e}\n{traceback.format_exc()}")
            QMessageBox.critical(self, "錯誤", f"載入推薦結果失敗：{e}\n\n（詳細錯誤請查看日誌）")

    def _load_recommendation_portfolio_config(self, config):
        self.current_recommendation_portfolio_config = config
        # 切換到推薦系統回放模式
        if hasattr(self, "research_lab_mode_combo"):
            index = self.research_lab_mode_combo.findData("recommendation_replay")
            if index >= 0:
                self.research_lab_mode_combo.setCurrentIndex(index)
        if hasattr(self, "recommendation_portfolio_group"):
            self.recommendation_portfolio_group.setChecked(True)
        if hasattr(self, "recommendation_portfolio_profile_label"):
            self.recommendation_portfolio_profile_label.setText(
                str(config.get("profile_name") or config.get("profile_id") or "進階模式")
            )
        if hasattr(self, "recommendation_portfolio_top_n"):
            self.recommendation_portfolio_top_n.setValue(int(config.get("top_n") or 5))
        if hasattr(self, "recommendation_portfolio_holding_days"):
            self.recommendation_portfolio_holding_days.setValue(int(config.get("holding_days") or 5))
        if hasattr(self, "recommendation_portfolio_allocation"):
            allocation_text = "分數加權" if config.get("allocation_method") == "score_weight" else "等權配置"
            index = self.recommendation_portfolio_allocation.findText(allocation_text)
            if index >= 0:
                self.recommendation_portfolio_allocation.setCurrentIndex(index)
        QMessageBox.information(
            self,
            "已載入推薦組合回測",
            f"Profile: {config.get('profile_name') or config.get('profile_id')}\n"
            f"Top N: {config.get('top_n')}\n"
            f"資金分配: {config.get('allocation_method')}\n\n"
            "請在推薦組合回測區確認期間與資金後執行。",
        )

    def _get_stock_codes(self) -> List[str]:
        """獲取要回測的股票代號列表"""
        mode = self.stock_mode_combo.currentText()

        if mode == "單一股票":
            code = self.stock_code_input.text().strip()
            return [code] if code else []
        else:  # 選股清單
            watchlist_id = self.watchlist_combo.currentData()
            if not watchlist_id:
                return []

            # 檢查是否為跨 Tab 共用的觀察清單
            if watchlist_id == "watchlist_default" and self.watchlist_service:
                return self.watchlist_service.get_stock_codes()

            # 否則使用 Backtest 專用的選股清單
            if not self.universe_service:
                return []

            watchlist = self.universe_service.load_watchlist(watchlist_id)
            if watchlist:
                return watchlist.codes
            return []

    # ========== 回測結果保存相關方法 ==========

    def _ensure_current_single_backtest_is_saveable(self) -> None:
        if not self.research_run_service or not self.current_report or not self.current_run_params:
            raise ValueError("沒有可保存的結果")
        if (getattr(self.current_report, "details", {}) or {}).get("error"):
            raise ValueError("回測未完成，不能把空報告保存成零交易結果")
        if self._single_backtest_result_generation != self._execution_generation:
            raise ValueError("stale backtest result cannot be saved")

    def _ensure_current_recommendation_portfolio_is_saveable(self) -> None:
        if (
            not self.research_run_service
            or not getattr(self, "current_recommendation_portfolio_result", None)
            or not getattr(self, "current_recommendation_portfolio_run_params", None)
        ):
            raise ValueError("沒有可保存的推薦回測結果")
        if getattr(self, "_recommendation_portfolio_result_source", "execution") != "execution":
            raise ValueError("Registry 或歷史讀回結果不可重新保存；請執行新的推薦回放")
        if self._recommendation_portfolio_result_generation != self._execution_generation:
            raise ValueError("stale recommendation portfolio result cannot be saved")

    def _save_single_backtest_to_research_registry(self, run_name: str, notes: str) -> str:
        self._ensure_current_single_backtest_is_saveable()
        report = self.current_report
        params = dict(self.current_run_params or {})
        details = dict(report.details or {})
        equity = details.get("equity_curve")
        trades = details.get("trade_list")
        if not isinstance(equity, pd.DataFrame):
            equity = pd.DataFrame()
        if not isinstance(trades, pd.DataFrame):
            trades = pd.DataFrame()

        metadata = research_run_metadata.build_single_backtest_metadata(
            run_id=self._next_research_run_id("single_backtest"),
            run_name=run_name,
            notes=notes,
            params=params,
            details=details,
            report=report,
            created_at=datetime.now().isoformat(),
        )
        save_kwargs = self._factor_save_kwargs(details)
        self.research_run_service.save_run(
            metadata,
            research_run_dated_equity_copy(equity),
            trades,
            **save_kwargs,
        )
        self.current_run_id = metadata.run_id
        return metadata.run_id

    def _save_recommendation_portfolio_to_research_registry(self, run_name: str, notes: str) -> str:
        self._ensure_current_recommendation_portfolio_is_saveable()
        result = self.current_recommendation_portfolio_result
        if type(result) is not RecommendationPortfolioBacktestResultDTO:
            raise TypeError(
                "Registry 推薦回放保存需要 RecommendationPortfolioBacktestResultDTO"
            )
        config = dict(getattr(self, "current_recommendation_portfolio_config", {}) or {})
        run_params = dict(getattr(self, "current_recommendation_portfolio_run_params", {}) or {})
        details = dict(getattr(result, "details", {}) or {})
        metrics = dict(getattr(result, "summary", {}) or {})
        parent_result_id = result.replay_parent_id
        if (
            type(parent_result_id) is not str
            or not parent_result_id.strip()
            or parent_result_id != parent_result_id.strip()
        ):
            raise ValueError("推薦回放 Registry 保存需要明確 replay parent ID")
        replay_lineage_sidecar = None
        if result.snapshots:
            from app_module.recommendation.composition import (
                build_recommendation_composition,
            )
            from app_module.recommendation.replay_lineage_service import (
                persist_replay_lineage_children,
            )

            composition = build_recommendation_composition(self.config)
            replay_lineage_sidecar = persist_replay_lineage_children(
                result, composition.persistence
            )
        manifest = dict(details.get("data_manifest", {}) or {})
        if replay_lineage_sidecar is None:
            manifest["replay_lineage_status"] = {
                "schema_version": 1,
                "status": "unavailable",
                "parent_result_id": parent_result_id,
                "reason": "canonical_child_unavailable",
            }
        else:
            manifest.pop("replay_lineage_status", None)
        details["data_manifest"] = manifest
        metadata = research_run_metadata.build_recommendation_portfolio_metadata(
            run_id=self._next_research_run_id("recommendation_portfolio"),
            run_name=run_name,
            notes=notes,
            config=config,
            run_params=run_params,
            details=details,
            metrics=metrics,
            created_at=datetime.now().isoformat(),
        )
        equity = result.equity_curve if isinstance(result.equity_curve, pd.DataFrame) else pd.DataFrame()
        trades = result.trades if isinstance(result.trades, pd.DataFrame) else pd.DataFrame()
        save_kwargs: dict[str, Any] = (
            {"replay_lineage_sidecar": replay_lineage_sidecar}
            if replay_lineage_sidecar is not None
            else {}
        )
        save_kwargs["portfolio_result"] = result
        if result.execution_input_capture is not None:
            save_kwargs["portfolio_execution_inputs"] = result.execution_input_capture
        self.research_run_service.save_run(metadata, equity, trades, **save_kwargs)
        self.current_portfolio_run_id = None
        self.current_recommendation_registry_run_id = metadata.run_id
        return metadata.run_id

    def _open_recommendation_registry_run(
        self,
        metadata: ResearchRunMetadataDTO,
    ) -> None:
        """透過 strict reader 開啟已保存 portfolio DTO，不重新執行回放。"""

        if not self.research_run_service:
            QMessageBox.warning(self, "無法開啟", "Research Run Registry 尚未設定。")
            return
        if metadata.run_type != "recommendation_portfolio":
            QMessageBox.warning(self, "無法開啟", "只支援開啟 Registry 推薦回放。")
            return
        run_id = metadata.run_id
        self._registry_portfolio_open_request_id += 1
        request_id = self._registry_portfolio_open_request_id
        execution_generation = self._execution_generation
        from app_module.recommendation.portfolio_result_reader import (
            PortfolioResultReadbackUnavailable,
            RecommendationPortfolioResultReadbackError,
            RecommendationPortfolioResultReader,
        )

        try:
            if self.config is None:
                raise RuntimeError("缺少讀取 R012 child 所需的應用程式設定")
            from app_module.recommendation.composition import build_recommendation_composition

            composition = build_recommendation_composition(self.config)
            reader = RecommendationPortfolioResultReader(
                self.research_run_service,
                composition.persistence,
            )
            from app_module.saved_strategy_rule_card import metadata_sha256
            before = self.research_run_service.repository.get_metadata(run_id)
            if before is None or metadata_sha256(before) != metadata_sha256(metadata):
                raise ValueError("選取的 Registry 推薦回放來源已修訂")
            result = reader.read(run_id)
            after = self.research_run_service.repository.get_metadata(run_id)
            if after is None or metadata_sha256(after) != metadata_sha256(metadata):
                raise ValueError("Registry 推薦回放讀取期間來源已修訂")
        except Exception as exc:
            if (
                request_id == self._registry_portfolio_open_request_id
                and execution_generation == self._execution_generation
            ):
                message = (
                    str(exc)
                    if isinstance(exc, RecommendationPortfolioResultReadbackError)
                    else "Registry portfolio 完整性讀取失敗；沒有套用部分結果。"
                )
                QMessageBox.critical(self, "推薦回放讀回失敗", message)
            return

        if (
            request_id != self._registry_portfolio_open_request_id
            or execution_generation != self._execution_generation
        ):
            return
        if isinstance(result, PortfolioResultReadbackUnavailable):
            QMessageBox.information(
                self,
                "完整結果不可用",
                "此舊 Registry run 沒有完整推薦回放 DTO。既有 metadata／equity／trades 比較仍可使用；"
                "不會從摘要重建推薦列或重新執行回測。原畫面結果保持不變。",
            )
            return
        if type(result) is not RecommendationPortfolioBacktestResultDTO:
            QMessageBox.critical(
                self,
                "推薦回放讀回失敗",
                "Strict reader 回傳未支援的 portfolio DTO 型別；沒有套用部分結果。",
            )
            return

        self.current_portfolio_run_id = None
        self.current_recommendation_registry_run_id = run_id
        self._recommendation_portfolio_result_generation = None
        self.current_recommendation_portfolio_run_params = dict(
            metadata.normalized_params
        )
        config_snapshot = metadata.original_input.get("config", {})
        self.current_recommendation_portfolio_config = (
            dict(config_snapshot) if isinstance(config_snapshot, dict) else {}
        )
        self._show_recommendation_portfolio_result(result, result_source="registry")
        self.save_portfolio_result_btn.setEnabled(False)
        self.delete_portfolio_result_btn.setEnabled(False)
        self.promote_portfolio_result_btn.setEnabled(False)
        self.promote_portfolio_result_btn.setToolTip(
            "Registry 讀回結果為唯讀；legacy 刪除與升級操作不可用。"
        )
        self.export_portfolio_report_btn.setEnabled(True)
        if hasattr(self, "result_panel"):
            self.result_panel.focus_result_tab("recommendation")
            self.analysisResultRequested.emit("recommendation")

    def _refresh_research_registry(self) -> None:
        """刷新 Research Run 相關列表、圖表選單與比較面板。"""
        if getattr(self, "run_repository", None):
            self._refresh_history()
        if hasattr(self, "chart_run_combo"):
            self._update_chart_run_combo()
        if hasattr(self, "portfolio_history_combo") and self.portfolio_history_combo is not None:
            if self._use_sync_portfolio_history():
                self._refresh_portfolio_history_combo()
            else:
                self._refresh_portfolio_history_combo_async(append=False)
        compare_widget = getattr(self, "run_registry_compare_widget", None)
        if compare_widget is not None and hasattr(compare_widget, "refresh_runs_async"):
            compare_widget.refresh_runs_async()

    def _on_result_tab_changed(self, index: int) -> None:
        """首次進入結果子頁時自動載入可用的歷史資料與圖表來源。"""
        if index < 0 or not hasattr(self, "result_tabs"):
            return

        result_panel = self.__dict__.get("result_panel")
        tab_key = result_panel.result_tab_key(index) if result_panel is not None else None
        if tab_key == "evidence":
            self._set_config_panel_collapsed(True)
        elif tab_key == "legacy":
            if "history" not in self._result_tab_first_load_done:
                self._result_tab_first_load_done.add("history")
                if getattr(self, "run_repository", None):
                    self._refresh_history()
        elif tab_key == "charts":
            result_panel.ensure_chart_widgets()
            if "charts" not in self._result_tab_first_load_done:
                self._result_tab_first_load_done.add("charts")
                if hasattr(self, "chart_run_combo") and getattr(self, "chart_data_service", None):
                    self._update_chart_run_combo()
        elif tab_key == "recommendation":
            result_panel.ensure_portfolio_chart_widgets()
        elif tab_key == "registry":
            if "registry_compare" not in self._result_tab_first_load_done:
                self._result_tab_first_load_done.add("registry_compare")
                compare_widget = getattr(self, "run_registry_compare_widget", None)
                if compare_widget is not None and hasattr(compare_widget, "refresh_runs_async"):
                    compare_widget.refresh_runs_async()

    def _show_research_registry_progress(self, message: str) -> None:
        if hasattr(self, "progress_label"):
            self.progress_label.setVisible(True)
            self.progress_label.setText(message)

    def _on_research_run_saved(self, run_id: str) -> None:
        self._refresh_research_registry()
        self._show_research_registry_progress(
            f"Research Run 已保存：{run_id}。歷史與圖表選單已更新，Registry 比較清單正在背景刷新。"
        )

    def _on_research_run_deleted(self, run_id: str) -> None:
        self._refresh_research_registry()
        self._show_research_registry_progress(
            f"Research Run 已刪除：{run_id}。歷史與圖表選單已更新，Registry 比較清單正在背景刷新。"
        )

    def _on_strategy_version_promoted(self, version_id: str) -> None:
        self._refresh_research_registry()
        self._show_research_registry_progress(
            f"策略版本已升級：{version_id}。已刷新 Research Registry 狀態。"
        )

    def _factor_save_kwargs(self, details: dict[str, Any]) -> dict[str, Any]:
        return research_run_metadata.factor_save_kwargs(details)

    def _single_backtest_metrics(self, report: BacktestReportDTO) -> dict[str, Any]:
        return research_run_metadata.single_backtest_metrics(report)

    def _next_research_run_id(self, prefix: str) -> str:
        return research_run_metadata.next_research_run_id(prefix)

    def _research_payload_hash(self, payload: dict[str, Any]) -> str:
        return research_run_metadata.research_payload_hash(payload)

    def _json_safe(self, value: Any) -> Any:
        return research_run_metadata.json_safe(value)

    def _money_to_cents(self, value: Any) -> int:
        return research_run_metadata.money_to_cents(value)

    def _bps_to_bp_x100(self, value: Any) -> int:
        return research_run_metadata.bps_to_bp_x100(value)

    def _pct_to_bp(self, value: Any) -> int | None:
        return research_run_metadata.pct_to_bp(value)

    def _add_current_run_to_comparison(self) -> None:
        try:
            self._ensure_current_single_backtest_is_saveable()
        except ValueError as exc:
            QMessageBox.warning(self, "無法加入比較籃", str(exc))
            return
        if self.current_run_id:
            self.comparisonRunRequested.emit(self.current_run_id)
        else:
            self._save_backtest_result(compare_after=True)

    def _save_backtest_result(self, _checked: bool = False, *, compare_after: bool = False):
        """保存回測結果"""
        if not self.research_run_service or not self.current_report or not self.current_run_params:
            QMessageBox.warning(self, "錯誤", "沒有可保存的結果")
            return
        try:
            self._ensure_current_single_backtest_is_saveable()
        except ValueError as error:
            QMessageBox.warning(self, "不能保存", str(error))
            return

        # 生成預設名稱
        stock_code = self.current_run_params.get('stock_code', 'UNKNOWN')
        strategy_id = self.current_run_params.get('strategy_id', 'UNKNOWN')
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        default_name = f"{stock_code}_{strategy_id}_{timestamp}"

        # 彈出對話框輸入名稱和備註
        dialog = QDialog(self)
        dialog.setWindowTitle("保存回測並加入比較籃" if compare_after else "保存回測結果")
        dialog.setMinimumWidth(min(520, max(280, self.width() - 24)))
        dialog_layout = QVBoxLayout(dialog)

        dialog_layout.addWidget(QLabel("執行名稱:"))
        name_input = QLineEdit(default_name)
        dialog_layout.addWidget(name_input)

        dialog_layout.addWidget(QLabel("備註（可選）:"))
        notes_input = QTextEditDialog()
        notes_input.setMaximumHeight(100)
        dialog_layout.addWidget(notes_input)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            run_name = name_input.text().strip() or default_name
            notes = notes_input.toPlainText().strip()

            try:
                run_id = self._save_single_backtest_to_research_registry(run_name, notes)
            except Exception as e:
                self._set_single_backtest_save_state(
                    enabled=True,
                    status="保存失敗；本次結果仍在畫面上，可核對錯誤後重試。",
                    tooltip="上次保存失敗；重試會再次核對同一當次結果。",
                )
                run_params = self.current_run_params or {}
                logger.exception(
                    "[BacktestView] Research Run 保存失敗 stock_code=%s strategy_id=%s",
                    run_params.get("stock_code"),
                    run_params.get("strategy_id"),
                )
                QMessageBox.critical(self, "錯誤", f"保存失敗: {str(e)}")
                return

            self._set_single_backtest_save_state(
                enabled=False,
                status=f"已保存 Registry run：{run_id}。可到「找已保存結果」重開。",
                tooltip="本次結果已保存；要建立新 run，請重新執行回測。",
            )
            try:
                self._on_research_run_saved(run_id)
                # 自動選中剛保存的結果
                index = self.chart_run_combo.findData(run_id)
                if index >= 0:
                    self.chart_run_combo.setCurrentIndex(index)
                # ========== Phase 3.5 SOP 護欄：啟用 Promote 按鈕（需檢查驗證狀態） ==========
                if hasattr(self, 'promote_btn'):
                    self.current_run_id = run_id
                    validation_status = getattr(getattr(self.current_report, "validation_status", None), "value", None)
                    if validation_status is None:
                        validation_status = str(getattr(self.current_report, "validation_status", ""))
                    details = getattr(self.current_report, "details", {}) or {}
                    can_promote = validation_status != "FAIL" and details.get("can_promote") is not False and not details.get("error")
                    self.promote_btn.setEnabled(can_promote)
                    if can_promote:
                        self.promote_btn.setToolTip(
                            f"已保存為 Registry run：{run_id}\n可進入升級條件檢查。"
                        )
                    else:
                        self.promote_btn.setToolTip(details.get("promotion_blocker") or "驗證狀態為 FAIL，需先修正樣本或資料問題後才能升級。")
                    logger.info("[BacktestView] Registry run 已保存: %s, promote_enabled=%s", run_id, can_promote)
            except Exception:
                logger.exception(
                    "[BacktestView] Research Run %s 已保存，但畫面刷新失敗", run_id
                )
                QMessageBox.warning(
                    self, "結果已保存，畫面未刷新",
                    f"Registry run：{run_id}\n請從「找已保存結果」重新查找；不要重複保存。",
                )
            else:
                if compare_after:
                    self.comparisonRunRequested.emit(run_id)
                    return
                QMessageBox.information(
                    self, "成功",
                    f"結果已保存: {run_name}\nRegistry run：{run_id}\n\n"
                    "若驗證狀態允許，現在可按「升級為策略版本」進入升級條件檢查。",
                )
            if compare_after:
                self.comparisonRunRequested.emit(run_id)

    def _promote_backtest_result(self):
        """將回測結果升級為策略版本"""
        if not self.promotion_service or not hasattr(self, 'current_run_id') or not self.current_run_id:
            QMessageBox.warning(self, "錯誤", "沒有可升級的回測結果")
            return

        # ========== Phase 3.5 SOP 護欄：檢查驗證狀態 ==========
        if self.current_report:
            from app_module.dtos import ValidationStatus
            if self.current_report.validation_status == ValidationStatus.FAIL:
                fail_messages = "\n".join(self.current_report.validation_messages)
                QMessageBox.critical(
                    self,
                    "無法 Promote",
                    f"驗證狀態為 FAIL，無法升級為策略版本\n\n{fail_messages}\n\n請先解決樣本不足問題。"
                )
                return

        run_id = self.current_run_id

        # 1. 檢查升級條件
        criteria = self.promotion_service.check_promotion_criteria(run_id)

        # 顯示檢查結果對話框
        dialog = QDialog(self)
        dialog.setWindowTitle("升級條件檢查")
        dialog.setMinimumSize(620, 460)
        dialog_layout = QVBoxLayout(dialog)

        dialog_layout.addWidget(QLabel("升級條件檢查結果:"))
        result_text = QTextEditDialog()
        result_text.setReadOnly(True)
        result_text.setMinimumHeight(200)
        result_text.setMaximumHeight(320)

        if criteria.passed:
            result_text.setPlainText("✓ 通過升級條件\n\n" + "\n".join(criteria.reasons))
        else:
            result_text.setPlainText("✗ 未通過升級條件\n\n" + "\n".join(criteria.reasons))

        dialog_layout.addWidget(result_text)

        if not criteria.passed:
            # 如果未通過，只顯示確定按鈕
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
            from ui_qt.utils.date_format import localize_button_box
            localize_button_box(buttons)
            buttons.accepted.connect(dialog.accept)
            dialog_layout.addWidget(buttons)
            dialog.exec()
            return

        # 2. 如果通過，顯示升級對話框
        dialog_layout.addWidget(QLabel("\n版本名稱（可選）:"))
        name_input = QLineEdit()
        name_input.setPlaceholderText("留空則自動生成")
        dialog_layout.addWidget(name_input)

        dialog_layout.addWidget(QLabel("備註（可選）:"))
        notes_input = QTextEditDialog()
        notes_input.setMaximumHeight(100)
        dialog_layout.addWidget(notes_input)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            version_name = name_input.text().strip() or None
            notes = notes_input.toPlainText().strip() or None

            should_promote, advice_contract = self._collect_strategy_advice_contract()
            if not should_promote:
                return

            try:
                version_id = self.promotion_service.promote_to_strategy_version(
                    run_id=run_id,
                    version_name=version_name,
                    notes=notes,
                    advice_contract=advice_contract,
                )

                if version_id:
                    advice_contract_status = (
                        f"已保存並讀回核對（{advice_contract.contract_sha256}）"
                        if advice_contract is not None
                        else "未提供；此版本不會輸出 Guided 新增候選"
                    )
                    QMessageBox.information(
                        self,
                        "策略版本已建立並核對",
                        f"版本 ID：{version_id}\n"
                        f"顯示名稱：{version_name or '自動生成'}\n"
                        f"Research Run：{run_id}\n"
                        "Registry 關聯與版本來源已讀回核對。\n"
                        f"Advice 作者契約：{advice_contract_status}\n\n"
                        "此升版不代表正式 Gate 接受；正式 Advice 仍依版本資格與來源證據判定。"
                    )
                    self._on_strategy_version_promoted(version_id)
                else:
                    QMessageBox.warning(
                        self,
                        "失敗",
                        "升級失敗，請檢查升級條件"
                    )
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"升級失敗: {str(e)}")

    def _collect_strategy_advice_contract(self) -> tuple[bool, Optional[StrategyAdviceContract]]:
        """收集策略作者明確輸入；略過時回傳 None，不從回測內容推論。"""
        dialog = QDialog(self)
        dialog.setWindowTitle("策略作者建議契約")
        dialog.setMinimumWidth(620)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(
            "請由策略作者填寫版本化建議依據；內容不會由回測績效或推薦理由自動產生。"
            "略過會建立沒有 Advice 契約的版本；策略版本的契約欄位只能建立時保存，不能事後補綁，該版本也不會輸出 Guided 新增候選。"
            "若要使用 Guided，請在新的合格回測升版時填妥契約。"
        ))

        form = QFormLayout()
        thesis_input = QTextEditDialog()
        thesis_input.setPlaceholderText("說明此策略在什麼條件下提出目前的建議，以及主要依據。")
        thesis_input.setMinimumHeight(90)
        form.addRow("進場論點（必填）", thesis_input)

        invalidation_input = QTextEditDialog()
        invalidation_input.setPlaceholderText("每行一項失效條件；例如策略假設不再成立的可觀測條件。")
        invalidation_input.setMinimumHeight(90)
        form.addRow("失效條件（每行一項）", invalidation_input)

        holding_horizon_input = QLineEdit()
        holding_horizon_input.setPlaceholderText("由策略作者聲明，例如 5–10 個交易日")
        form.addRow("策略作者持有期間", holding_horizon_input)

        review_cadence_input = QLineEdit()
        review_cadence_input.setPlaceholderText("由策略作者聲明，例如每個交易日收盤後")
        form.addRow("檢視頻率", review_cadence_input)
        layout.addLayout(form)

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(button_box)
        skip_button = button_box.addButton(
            "略過（此版本無 Guided 新增候選）",
            QDialogButtonBox.ButtonRole.ActionRole,
        )
        layout.addWidget(button_box)

        contract_holder: list[StrategyAdviceContract] = []

        def save_contract() -> None:
            conditions = tuple(
                line.strip()
                for line in invalidation_input.toPlainText().splitlines()
                if line.strip()
            )
            try:
                contract = StrategyAdviceContract(
                    thesis=thesis_input.toPlainText().strip(),
                    invalidation_conditions=conditions,
                    holding_horizon=holding_horizon_input.text().strip(),
                    review_cadence=review_cadence_input.text().strip(),
                )
            except (TypeError, ValueError) as exc:
                QMessageBox.warning(dialog, "契約欄位未完成", str(exc))
                return
            contract_holder.append(contract)
            dialog.accept()

        button_box.accepted.connect(save_contract)
        button_box.rejected.connect(dialog.reject)
        skip_button.clicked.connect(lambda: dialog.done(2))

        result = dialog.exec()
        if result == QDialog.DialogCode.Accepted:
            return True, contract_holder[0]
        if result == 2:
            return True, None
        return False, None

    def _refresh_history(self):
        """重新整理歷史列表"""
        if not self.run_repository:
            return

        self._history_page_cursors = [None]
        self._history_page_index = 0
        self._show_history_page()

    @staticmethod
    def _history_cursor_for_run(run: dict[str, Any]) -> tuple[str, str]:
        return (str(run.get("created_at") or ""), str(run.get("run_id") or ""))

    def _show_history_page(self):
        """依 legacy repository 游標顯示單頁，不推估總筆數。"""
        if not self.run_repository:
            return

        self.history_list.clearSelection()
        self.history_list.clear()
        cursor = self._history_page_cursors[self._history_page_index]
        self._history_has_older = False
        self._history_last_cursor = None
        try:
            fetched = self.run_repository.list_runs(limit=101, cursor=cursor)
        except Exception as exc:  # noqa: BLE001 - 歷史頁保留可見錯誤狀態
            logger.warning("[BacktestView] 載入 legacy 回測歷史失敗: %s", exc)
            self.history_scope_label.setText(f"歷史頁讀取失敗：{type(exc).__name__}: {exc}")
            self.history_previous_btn.setEnabled(self._history_page_index > 0)
            self.history_next_btn.setEnabled(False)
            return

        runs = fetched[:100]
        self._history_has_older = len(fetched) > 100
        self._history_last_cursor = self._history_cursor_for_run(runs[-1]) if runs else None
        for run in runs:
            run_name = run.get('run_name', '')
            stock_code = run.get('stock_code', '')
            strategy_id = run.get('strategy_id', '')
            created_at = str(run.get('created_at') or '')

            # 格式化日期
            try:
                dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                date_str = dt.strftime('%Y-%m-%d %H:%M')
            except (ValueError, TypeError):
                date_str = created_at[:16] if created_at else "保存時間未提供"

            display_text = f"{run_name} | {stock_code} | {strategy_id} | {date_str}"
            item = QListWidgetItem(display_text)
            item.setData(Qt.ItemDataRole.UserRole, run.get('run_id'))
            self.history_list.addItem(item)

        page_number = self._history_page_index + 1
        older_text = "尚有較舊結果" if self._history_has_older else "已到最舊結果"
        if not runs and page_number == 1:
            scope = "目前沒有保存的 legacy 回測結果"
        elif not runs:
            scope = "此頁沒有結果；請返回前一頁"
        else:
            scope = f"第 {page_number} 頁｜本頁 {len(runs)} 筆｜{older_text}"
        self.history_scope_label.setText(scope)
        self.history_previous_btn.setEnabled(self._history_page_index > 0)
        self.history_next_btn.setEnabled(self._history_has_older)

    def _history_next_page(self):
        if not self._history_has_older or self._history_last_cursor is None:
            return
        self.history_list.clearSelection()
        self._history_page_cursors = self._history_page_cursors[:self._history_page_index + 1]
        self._history_page_cursors.append(self._history_last_cursor)
        self._history_page_index += 1
        self._show_history_page()

    def _history_previous_page(self):
        if self._history_page_index <= 0:
            return
        self.history_list.clearSelection()
        self._history_page_index -= 1
        self._show_history_page()

    def _load_history_run(self, item: QListWidgetItem, *, run_data: dict[str, Any] | None = None):
        """載入歷史回測結果"""
        if not self.run_repository and run_data is None:
            return

        run_id = item.data(Qt.ItemDataRole.UserRole)
        if not run_id:
            return

        if run_data is None:
            run_data = self.run_repository.load_run_data(run_id)
        if not run_data:
            QMessageBox.warning(self, "錯誤", "載入失敗")
            return

        self.current_run_id = run_id
        self.current_run_params = {
            "stock_code": run_data.get("stock_code", ""),
            "start_date": run_data.get("start_date", ""),
            "end_date": run_data.get("end_date", ""),
            "strategy_id": run_data.get("strategy_id", ""),
            "strategy_params": run_data.get("strategy_params", {}),
            "capital": run_data.get("capital"),
            "fee_bps": run_data.get("fee_bps"),
            "slippage_bps": run_data.get("slippage_bps"),
            "stop_loss_pct": run_data.get("stop_loss_pct"),
            "take_profit_pct": run_data.get("take_profit_pct"),
            "run_name": run_data.get("run_name", ""),
        }
        self.current_report = None
        self._set_single_backtest_save_state(
            enabled=False,
            status=f"已開啟歷史 run：{run_id}；此頁只讀。",
            tooltip="歷史結果不可再次保存；請執行新的回測。",
        )
        result_panel = self.__dict__.get("result_panel")
        if result_panel is not None and hasattr(result_panel, "update_analyst_diagnostics"):
            # Legacy payload 只讀；缺欄位由 builder 顯示 unknown，不回抓或重算。
            result_panel.update_analyst_diagnostics(build_backtest_analyst_diagnostics(run_data=run_data))

        # 顯示摘要
        contract_declared, contract_metrics = saved_backtest_metric_projection(run_data)
        metric_source = contract_metrics if contract_declared else run_data
        if metric_source is None:
            metric_source = {}

        def saved_number(key: str, *, percent: bool = False) -> str:
            value = metric_source.get(key)
            if value is None:
                return "未知"
            try:
                number = Decimal(str(value))
                if not number.is_finite():
                    return "未知"
                return f"{number * Decimal('100'):.2f}%" if percent else f"{number:.2f}"
            except (ValueError, ArithmeticError):
                return "未知"

        pair_count = metric_source.get("total_trades")
        if type(pair_count) is not int or pair_count < 0:
            pair_count = None
        summary_lines = [
            f"執行名稱: {run_data.get('run_name', '')}",
            f"Registry run：{run_id}",
            f"股票代號: {run_data.get('stock_code', '')}",
            f"日期範圍: {run_data.get('start_date', '')} ~ {run_data.get('end_date', '')}",
            f"策略: {run_data.get('strategy_id', '')}",
            "",
            "=== 績效摘要 ===",
            f"總報酬率: {saved_number('total_return', percent=True)}",
            f"年化報酬率: {saved_number('annual_return', percent=True)}",
            f"夏普比率: {saved_number('sharpe_ratio')}",
            f"最大回撤: {saved_number('max_drawdown', percent=True)}",
            f"勝率: {saved_number('win_rate', percent=True)}",
            f"總交易次數: {pair_count if pair_count is not None else '未知'}（已完成進出場配對）",
        ]
        saved_trades = run_data.get('trade_list')
        saved_detail_rows = len(saved_trades) if isinstance(saved_trades, pd.DataFrame) else None
        summary_lines.append(
            "同一保存 run｜完成進出場配對數："
            f"{pair_count if pair_count is not None else '未提供'}；"
            "實際成交筆數：此歷史紀錄未提供；"
            f"交易明細列數：{saved_detail_rows if saved_detail_rows is not None else '未提供'}；"
            "期末持股：此歷史紀錄未提供。"
        )
        if saved_detail_rows is not None and pair_count is not None and saved_detail_rows != pair_count:
            summary_lines.append("⚠ 保存的完成配對數與交易明細列數不一致；暫勿依明細判讀。")
        if pair_count == 0:
            summary_lines.append("尚無已完成交易；配對數為 0 不代表沒有成交或期末沒有持股。")

        self.summary_text.setPlainText("\n".join(summary_lines))

        # 顯示交易明細
        if 'trade_list' in run_data and isinstance(run_data['trade_list'], pd.DataFrame):
            trade_list = run_data['trade_list']
            if len(trade_list) > 0:
                self.trades_model = PandasTableModel(_trade_display_frame(trade_list), sort_key=research_sort_key)
                self.result_panel.set_trades_table_model(self.trades_model)
                self.trades_table.resizeColumnsToContents()
            else:
                self.result_panel.set_trades_table_model(None)
        else:
            self.result_panel.set_trades_table_model(None)

        if result_panel is not None and hasattr(result_panel, "set_research_mode"):
            if self._product_section is not None:
                self._shown_result_mode = "single_stock"
            result_panel.set_research_mode("single_stock", reveal_single_detail=True)
            result_panel.focus_result_tab("summary")
        self._set_execution_status("已讀取保存回測｜顯示原始結果")
        self._show_finished_result_in_windowed_mode()
        self.resultPresented.emit({"details": run_data})

    def _open_research_history_result(self, selected: Any) -> None:
        """lookup 已核對 exact 來源；回到既有結果呈現，不重跑或借另一份結果。"""
        from app_module.research_history_lookup import REGISTRY_BACKTEST_TYPES
        entry, loaded = selected.entry, selected.result
        if entry.source_kind == "registry" and entry.run_type == "recommendation_portfolio":
            self._open_recommendation_registry_run(loaded.metadata)
            return
        if entry.source_kind == "legacy_recommendation_portfolio":
            self.current_portfolio_run_id = entry.run_id
            self.current_recommendation_registry_run_id = None
            self._recommendation_portfolio_result_generation = None
            self.current_recommendation_portfolio_run_params = dict(loaded.get("config") or {})
            self.current_recommendation_portfolio_config = dict(loaded.get("config") or {})
            self._show_recommendation_portfolio_result(loaded["result_dto"], result_source="legacy_history")
            self.portfolio_summary_text.append("\n舊推薦回放來源；未知規則、成本與資格不補成 Registry typed 結果。")
            self.save_portfolio_result_btn.setEnabled(False)
            self.delete_portfolio_result_btn.setEnabled(False)
            self.promote_portfolio_result_btn.setEnabled(False)
            self.result_panel.focus_result_tab("recommendation")
            self.analysisResultRequested.emit("recommendation")
            return
        if entry.source_kind == "legacy_backtest":
            payload = loaded
        elif entry.source_kind == "registry" and entry.run_type in REGISTRY_BACKTEST_TYPES:
            metadata = loaded.metadata
            payload = {**metadata.metrics, "run_id": metadata.run_id, "run_name": metadata.run_name,
                "stock_code": entry.stock_code, "start_date": metadata.start_date, "end_date": metadata.end_date,
                "run_type": entry.run_type,
                "strategy_id": metadata.strategy_id, "strategy_params": metadata.normalized_params,
                "capital": Decimal(metadata.capital_cents) / Decimal("100"),
                "fee_bps": Decimal(metadata.fee_bp_x100) / Decimal("100"),
                "slippage_bps": Decimal(metadata.slippage_bp_x100) / Decimal("100"),
                "equity_curve": loaded.equity, "trade_list": loaded.trades,
                "data_manifest": metadata.data_manifest, "data_version": metadata.data_fingerprint,
                "strategy_version": metadata.strategy_version, "execution_contract": metadata.execution_contract}
        else:
            raise ValueError("此種類只支援保存 metadata")
        item = QListWidgetItem(entry.run_name)
        item.setData(Qt.ItemDataRole.UserRole, entry.run_id)
        self._load_history_run(item, run_data=payload)
        self._single_backtest_result_generation = None
        for button in (self.save_result_btn, self.promote_btn):
            if button is not None:
                button.setEnabled(False)
        self.summary_text.append(f"\n原來源：{entry.source_kind}／{entry.run_type}；保存績效不代表可評／正式資格。\n"
                                 f"run：{entry.run_id}\nmetadata hash：{entry.metadata_sha256}\ncontext hash：{entry.context_sha256}")
        self.analysisResultRequested.emit("summary")

    def _delete_history_runs(self):
        """刪除選中的回測結果"""
        if not self.run_repository:
            QMessageBox.warning(self, "錯誤", "回測結果儲存庫未初始化")
            return

        selected_items = self.history_list.selectedItems()
        if len(selected_items) == 0:
            QMessageBox.warning(self, "提示", "請選擇要刪除的回測結果")
            return

        # 確認刪除
        if len(selected_items) == 1:
            item_text = selected_items[0].text()
            reply = QMessageBox.question(
                self, "確認刪除",
                f"確定要刪除此回測結果嗎？\n\n{item_text}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
        else:
            reply = QMessageBox.question(
                self, "確認刪除",
                f"確定要刪除選中的 {len(selected_items)} 個回測結果嗎？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )

        if reply != QMessageBox.StandardButton.Yes:
            return

        # 執行刪除
        deleted_count = 0
        deleted_run_ids = []
        failed_count = 0
        failed_names = []

        for item in selected_items:
            run_id = item.data(Qt.ItemDataRole.UserRole)
            if not run_id:
                continue

            # 獲取名稱用於錯誤提示
            run = self.run_repository.load_run(run_id)
            run_name = run.run_name if run else run_id

            try:
                if self.run_repository.delete_run(run_id):
                    deleted_count += 1
                    deleted_run_ids.append(run_id)
                else:
                    failed_count += 1
                    failed_names.append(run_name)
            except Exception as e:
                failed_count += 1
                failed_names.append(run_name)
                logger.info("[BacktestView] 刪除回測結果失敗 {run_id}: {e}")

        # 顯示結果
        if failed_count == 0:
            if deleted_count == 1:
                QMessageBox.information(self, "成功", "回測結果已刪除")
            else:
                QMessageBox.information(self, "成功", f"已刪除 {deleted_count} 個回測結果")
        else:
            msg = f"成功刪除 {deleted_count} 個結果"
            if failed_count > 0:
                msg += f"\n失敗 {failed_count} 個結果"
                if len(failed_names) <= 5:
                    msg += f":\n" + "\n".join(failed_names)
                else:
                    msg += f":\n" + "\n".join(failed_names[:5]) + f"\n... 還有 {len(failed_names) - 5} 個"
            QMessageBox.warning(self, "部分成功", msg)

        if deleted_run_ids:
            self._on_research_run_deleted(", ".join(deleted_run_ids))
            self._refresh_history()
            if hasattr(self, "chart_run_combo"):
                self._update_chart_run_combo()

    def _compare_runs(self):
        """比較選中的回測結果"""
        if not self.run_repository:
            return

        selected_items = self.history_list.selectedItems()
        if len(selected_items) < 2:
            QMessageBox.warning(self, "錯誤", "請至少選擇2個結果進行比較")
            return

        runs_data = []
        for item in selected_items:
            run_id = item.data(Qt.ItemDataRole.UserRole)
            run = self.run_repository.load_run(run_id)
            if run:
                runs_data.append(run)

        if len(runs_data) < 2:
            QMessageBox.warning(self, "錯誤", "無法載入足夠的結果")
            return

        # 建立比較表格（保存 run_id 用於雙擊載入）
        compare_data = []
        self.compare_runs_data = []  # 保存原始 run 數據，用於雙擊時獲取 run_id

        for item in selected_items:
            run_id = item.data(Qt.ItemDataRole.UserRole)
            run = self.run_repository.load_run(run_id)
            if run:
                self.compare_runs_data.append({
                    'run_id': run_id,
                    'run': run
                })
                compare_data.append({
                    '執行名稱': run.run_name,
                    '股票代號': run.stock_code,
                    '策略': run.strategy_id,
                    '總報酬率%': saved_backtest_percent(run.total_return),
                    '年化報酬率%': saved_backtest_percent(run.annual_return),
                    '夏普比率': saved_backtest_number(run.sharpe_ratio),
                    '最大回撤%': saved_backtest_percent(run.max_drawdown),
                    '勝率%': saved_backtest_percent(run.win_rate),
                    '交易次數': Decimal(run.total_trades) if type(run.total_trades) is int and run.total_trades >= 0 else None,
                    '期望值%': saved_backtest_percent(run.expectancy),
                    '獲利因子': None,
                    '獲利因子狀態': '舊保存欄位未附語意版本；未驗證',
                })

        compare_df = pd.DataFrame(compare_data)
        self.compare_model = PandasTableModel(compare_df, sort_key=research_sort_key, decimal_places_by_column={
            '總報酬率%': 2, '年化報酬率%': 2, '夏普比率': 2,
            '最大回撤%': 2, '勝率%': 2, '交易次數': 0, '期望值%': 2,
        })
        self.compare_table.setModel(self.compare_model)
        self.compare_table.resizeColumnsToContents()
        clamp_table_column_widths(self.compare_table)

    def _on_compare_table_double_clicked(self, index):
        """比較表格雙擊事件：載入該回測結果的詳細信息"""
        if not hasattr(self, 'compare_model') or not self.compare_model:
            return

        if not hasattr(self, 'compare_runs_data') or not self.compare_runs_data:
            return

        # 獲取選中的行
        row = index.row()
        if row >= len(self.compare_runs_data):
            return

        # 獲取對應的 run_id
        run_id = self.compare_runs_data[row]['run_id']

        # 載入並切換到結果 Tab
        self._load_run_and_switch_tab(run_id)

    # ========== Sizing 模式相關方法 ==========

    # ========== Sizing 模式與 UI 聯動 ==========
    def _on_stop_profit_mode_changed(self, mode: str):
        self.config_panel._on_stop_profit_mode_changed(mode)

    def _on_allow_reentry_changed(self, checked: bool):
        self.config_panel._on_allow_reentry_changed(checked)

    def _on_sizing_mode_changed(self, mode: str):
        self.config_panel._on_sizing_mode_changed(mode)

    def _update_execute_button_text(self):
        self.config_panel._update_execute_button_text()

    def _on_wf_group_toggled(self, checked: bool):
        self.config_panel._on_wf_group_toggled(checked)

    def _on_optimization_toggled(self, checked: bool):
        self.config_panel._on_optimization_toggled(checked)

    def _update_optimization_params_form(self):
        """更新參數最佳化表單（當策略改變時）"""
        if not hasattr(self, 'optimization_params_layout'):
            return

        # 檢查參數最佳化區塊是否勾選
        # 如果沒有勾選，不更新參數最佳化表單
        if hasattr(self, 'optimization_group') and not self.optimization_group.isChecked():
            # 如果沒有勾選，清空表單但不顯示提示
            while self.optimization_params_layout.count():
                child = self.optimization_params_layout.takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
            self.optimization_param_widgets = {}
            return

        # 清除舊的參數控件
        while self.optimization_params_layout.count():
            child = self.optimization_params_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        self.optimization_param_widgets = {}

        # 獲取當前策略的參數
        strategy_id = self.strategy_combo.currentData()
        if not strategy_id:
            # 如果沒有選擇策略，顯示提示標籤
            hint_label = QLabel("請先選擇策略，參數範圍設定將自動顯示")
            hint_label.setStyleSheet("color: #888; font-style: italic;")
            self.optimization_params_layout.addRow(hint_label)
            return

        try:
            strategies = StrategyRegistry.list_strategies()
            info = strategies.get(strategy_id, {})

            # 處理 StrategyMeta 對象或字典（與 _on_strategy_changed 使用相同的邏輯）
            params = {}
            if isinstance(info, dict):
                # 統一參數讀取邏輯：優先讀取 params（baseline 格式），再讀取 default_params（StrategyMeta 格式）
                params = info.get('params', {})
                if not params:
                    params = info.get('default_params', {})
            else:
                # StrategyMeta 對象
                params = getattr(info, 'default_params', {})

            # 如果 params 為空，嘗試從策略的 get_meta 獲取（直接從執行器類別獲取）
            if not params:
                meta = StrategyRegistry.get_strategy_meta(strategy_id)
                if meta is not None:
                    if isinstance(meta, dict):
                        # baseline 策略格式：params 在 'params' 鍵下
                        params = meta.get('params', {})
                        # 如果還是沒有，嘗試 default_params
                        if not params:
                            params = meta.get('default_params', {})
                    else:
                        # StrategyMeta 對象格式
                        params = getattr(meta, 'default_params', {})

            # 調試：確保參數被正確讀取
            if params:
                logger.info("[BacktestView] 參數最佳化：成功讀取到 {len(params)} 個參數: {list(params.keys())}")

            # 調試：打印參數信息（僅在開發時使用）
            if not params:
                logger.warning("[BacktestView] 警告：策略 {strategy_id} 沒有找到參數定義")
                logger.info("[BacktestView] info 類型: {type(info)}")
                if isinstance(info, dict):
                    logger.info("[BacktestView] info keys: {list(info.keys())}")
                    logger.info("[BacktestView] info['params']: {info.get('params', 'NOT FOUND')}")
                    logger.info("[BacktestView] info['default_params']: {info.get('default_params', 'NOT FOUND')}")
                # 嘗試直接從執行器獲取
                meta = StrategyRegistry.get_strategy_meta(strategy_id)
                if meta is not None:
                    logger.info("[BacktestView] 嘗試直接從執行器獲取...")
                    logger.info("[BacktestView] get_meta() 返回類型: {type(meta)}")
                    if isinstance(meta, dict):
                        logger.info("[BacktestView] meta keys: {list(meta.keys())}")
                        logger.info("[BacktestView] meta['params']: {meta.get('params', 'NOT FOUND')}")
                    elif hasattr(meta, 'default_params'):
                        logger.info("[BacktestView] meta.default_params: {meta.default_params}")

            # 調試：確保參數被正確讀取
            if params:
                logger.info("[BacktestView] 成功讀取到 {len(params)} 個參數: {list(params.keys())}")

            # 為每個參數創建範圍設定控件
            logger.info("[BacktestView] 開始創建參數控件，共 {len(params)} 個參數")
            for param_name, param_info in params.items():
                logger.info("[BacktestView] 處理參數: {param_name}, 類型: {type(param_info)}, 值: {param_info}")
                choices = []
                if isinstance(param_info, dict):
                    param_type = param_info.get('type', 'float')
                    default_value = param_info.get('default', 0)
                    description = param_info.get('description', param_name) or param_name
                    choices = param_info.get('choices', [])
                else:
                    # 簡單值格式，推斷類型
                    default_value = param_info
                    if param_name == 'threshold_mode':
                        param_type = 'choice'
                        choices = ['fixed', 'quantile']
                    elif param_name == 'quantile_method':
                        param_type = 'choice'
                        choices = ['nearest_rank']
                    elif isinstance(default_value, int):
                        param_type = 'int'
                    elif isinstance(default_value, float):
                        param_type = 'float'
                    else:
                        param_type = 'float'  # 預設為 float
                        try:
                            default_value = float(default_value)
                        except (ValueError, TypeError):
                            default_value = 0
                    # 生成描述（使用參數名稱）
                    description = param_name.replace('_', ' ').title()

                # 優先使用對照表中的繁體中文名稱
                display_names = getattr(self, 'parameter_display_names', {})
                if param_name in display_names:
                    description = display_names[param_name]

                # 創建行容器 widget，以便於整行顯示/隱藏
                row_widget = QWidget()
                row_widget.setMinimumWidth(420)
                range_row = QHBoxLayout(row_widget)
                range_row.setContentsMargins(0, 0, 0, 0)
                range_row.setSpacing(6)

                # 參數名稱標籤
                label = QLabel(description + ":")
                label.setFixedWidth(104)
                range_row.addWidget(label)

                # 模式選擇（固定值/範圍）
                mode_combo = QComboBox()
                is_fixed_only = (
                    param_type == 'choice'
                    or param_name == 'quantile_warmup_observations'
                )
                if is_fixed_only:
                    mode_combo.addItems(["固定值"])
                    mode_combo.setEnabled(False)
                else:
                    mode_combo.addItems(["固定值", "範圍"])
                mode_combo.setCurrentText("固定值")
                mode_combo.setMaximumWidth(80)
                range_row.addWidget(mode_combo)

                # 固定值輸入
                if param_type == 'choice':
                    fixed_widget = QComboBox()
                    self._add_choice_items(fixed_widget, param_name, choices)
                    self._set_combo_raw_value(fixed_widget, default_value)
                    if param_name == 'threshold_mode':
                        fixed_widget.currentIndexChanged.connect(
                            lambda _idx=False: self._on_optimization_threshold_mode_changed()
                        )
                elif param_type == 'int':
                    fixed_widget = QSpinBox()
                    if param_name in {'buy_quantile_bp', 'sell_quantile_bp'}:
                        fixed_widget.setRange(0, 10000)
                    elif param_name == 'quantile_warmup_observations':
                        fixed_widget.setRange(60, 60)
                    else:
                        fixed_widget.setRange(0, 1000)
                    fixed_widget.setValue(int(default_value))
                else:
                    fixed_widget = QDoubleSpinBox()
                    fixed_widget.setRange(0, 1000)
                    fixed_widget.setValue(float(default_value))
                    fixed_widget.setDecimals(2)

                # 範圍輸入（初始隱藏）
                range_widget = QWidget()
                range_widget.setMinimumWidth(300)
                range_layout = QHBoxLayout(range_widget)
                range_layout.setContentsMargins(0, 0, 0, 0)

                if param_type == 'choice':
                    min_widget = QDoubleSpinBox()
                    max_widget = QDoubleSpinBox()
                    step_widget = QDoubleSpinBox()
                    min_widget.setValue(0.0)
                    max_widget.setValue(0.0)
                    step_widget.setValue(0.0)
                elif param_type == 'int':
                    min_widget = QSpinBox()
                    max_widget = QSpinBox()
                    step_widget = QSpinBox()
                    if param_name in {'buy_quantile_bp', 'sell_quantile_bp'}:
                        min_widget.setRange(0, 10000)
                        max_widget.setRange(0, 10000)
                        step_widget.setRange(1, 10000)
                        min_widget.setValue(max(0, int(default_value) - 1000))
                        max_widget.setValue(min(10000, int(default_value) + 1000))
                        step_widget.setValue(100)
                    elif param_name == 'quantile_warmup_observations':
                        min_widget.setRange(60, 60)
                        max_widget.setRange(60, 60)
                        step_widget.setRange(1, 1)
                        min_widget.setValue(60)
                        max_widget.setValue(60)
                        step_widget.setValue(1)
                    else:
                        min_widget.setRange(0, 1000)
                        max_widget.setRange(0, 1000)
                        step_widget.setRange(1, 100)
                        min_widget.setValue(max(0, int(default_value) - 10))
                        max_widget.setValue(int(default_value) + 10)
                        step_widget.setValue(1)
                else:
                    min_widget = QDoubleSpinBox()
                    max_widget = QDoubleSpinBox()
                    step_widget = QDoubleSpinBox()
                    min_widget.setRange(0, 1000)
                    max_widget.setRange(0, 1000)
                    step_widget.setRange(0.1, 100)
                    min_widget.setDecimals(2)
                    max_widget.setDecimals(2)
                    step_widget.setDecimals(2)
                    min_widget.setValue(max(0.0, float(default_value) - 10))
                    max_widget.setValue(float(default_value) + 10)
                    step_widget.setValue(1.0)

                range_layout.addWidget(QLabel("最小:"))
                range_layout.addWidget(min_widget)
                range_layout.addWidget(QLabel("最大:"))
                range_layout.addWidget(max_widget)
                range_layout.addWidget(QLabel("步長:"))
                range_layout.addWidget(step_widget)

                # 使用容器 widget 來切換顯示（避免布局問題）
                container_widget = QWidget()
                container_layout = QHBoxLayout(container_widget)
                container_layout.setContentsMargins(0, 0, 0, 0)
                container_layout.setSpacing(5)

                # 將兩個 widget 都添加到容器中
                container_layout.addWidget(fixed_widget)
                container_layout.addWidget(range_widget)

                # 切換顯示（使用 lambda 確保閉包正確綁定）
                def make_mode_changed_handler(fixed, range_w, container):
                    def handler(mode):
                        if mode == "固定值":
                            fixed.show()
                            range_w.hide()
                        else:  # 範圍
                            fixed.hide()
                            range_w.show()
                        # 強制更新布局
                        container.update()
                        container.updateGeometry()
                        # 強制父布局更新
                        if container.parent():
                            container.parent().update()
                    return handler

                on_mode_changed = make_mode_changed_handler(fixed_widget, range_widget, container_widget)
                mode_combo.currentTextChanged.connect(on_mode_changed)
                mode_combo.currentIndexChanged.connect(lambda _index: self.strategyDraftChanged.emit())
                if isinstance(fixed_widget, QComboBox):
                    fixed_widget.currentIndexChanged.connect(lambda _index: self.strategyDraftChanged.emit())
                else:
                    fixed_widget.valueChanged.connect(lambda _value: self.strategyDraftChanged.emit())
                for control in (min_widget, max_widget, step_widget):
                    control.valueChanged.connect(lambda _value: self.strategyDraftChanged.emit())
                # 初始化：顯示固定值，隱藏範圍
                on_mode_changed("固定值")

                range_row.addWidget(container_widget)
                range_row.addStretch()

                self.optimization_params_layout.addRow(row_widget)

                # 保存控件引用
                self.optimization_param_widgets[param_name] = {
                    'mode': mode_combo,
                    'fixed': fixed_widget,
                    'min': min_widget,
                    'max': max_widget,
                    'step': step_widget,
                    'type': param_type,
                    'row_widget': row_widget,
                    'range': range_widget
                }

            # 如果沒有參數，顯示提示
            if not self.optimization_param_widgets:
                logger.warning("[BacktestView] 警告：參數讀取成功但控件未創建，params: {params}")
                hint_label = QLabel("此策略沒有可最佳化的參數")
                hint_label.setStyleSheet("color: #888; font-style: italic;")
                self.optimization_params_layout.addRow(hint_label)
            else:
                logger.info("[BacktestView] 成功創建 {len(self.optimization_param_widgets)} 個參數控件")
                # 觸發一次最佳化面板門檻模式切換
                self._on_optimization_threshold_mode_changed()
        except Exception as e:
            import traceback
            logger.info("[BacktestView] 更新最佳化參數表單失敗: {e}")
            logger.error(traceback.format_exc())

    def _get_optimizer_worker_count(self) -> int:
        """取得 UI 指定的最佳化工作線程數，限制在 1..8。"""
        spinbox = getattr(self.config_panel, "optimizer_worker_count", None)
        if spinbox is None:
            return min(max(1, getattr(self.optimizer_service, "max_workers", 1)), 8)
        return min(max(1, int(spinbox.value())), 8)

    def _build_optimization_preflight_message(self, param_ranges) -> str:
        """建立參數最佳化執行前的組合數與執行邊界說明。"""
        total = self.optimizer_service.estimate_param_grid_size(param_ranges)
        worker_count = self._get_optimizer_worker_count()
        return (
            f"本次參數最佳化預估會掃描 {total:,} 組參數。\n\n"
            f"工作線程數：{worker_count}（ThreadPool，保守上限 8，不是 ProcessPool 多進程）。\n"
            "資料載入：單股資料會在執行前預載一次；SQLite 啟用時優先讀 SQLite，"
            "缺資料或讀取失敗才 fallback CSV。\n\n"
            "大型掃描可能需要較長時間。取消後系統會停止提交新組合，並清理已啟動的子任務；"
            "清理期間 UI 會顯示取消狀態。"
        )

    def _confirm_optimization_preflight(self, param_ranges) -> bool:
        """大型參數掃描前要求使用者確認。"""
        total = self.optimizer_service.estimate_param_grid_size(param_ranges)
        if total < 5000:
            return True

        reply = QMessageBox.question(
            self,
            "確認執行大型參數掃描",
            self._build_optimization_preflight_message(param_ranges),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        return reply == QMessageBox.StandardButton.Yes

    def _on_optimization_threshold_mode_changed(self):
        """當最佳化面板中的門檻模式改變時，動態隱藏/顯示對應的最佳化參數"""
        try:
            widgets_dict = getattr(self, 'optimization_param_widgets', {})
            threshold_mode_info = widgets_dict.get('threshold_mode')
            if not threshold_mode_info:
                return

            threshold_mode_widget = threshold_mode_info.get('fixed')
            if not threshold_mode_widget or not isinstance(threshold_mode_widget, QComboBox):
                return

            mode = self._combo_raw_value(threshold_mode_widget)
            is_fixed = (mode == 'fixed')

            # 固定分數參數
            fixed_params = ['buy_score', 'sell_score']
            # 分位數參數
            quantile_params_list = ['buy_quantile_bp', 'sell_quantile_bp', 'quantile_warmup_observations', 'quantile_method']

            for param_name in fixed_params:
                if param_name in widgets_dict and 'row_widget' in widgets_dict[param_name]:
                    widgets_dict[param_name]['row_widget'].setVisible(is_fixed)

            for param_name in quantile_params_list:
                if param_name in widgets_dict and 'row_widget' in widgets_dict[param_name]:
                    widgets_dict[param_name]['row_widget'].setVisible(not is_fixed)
        except Exception as e:
            import traceback
            logger.info("[BacktestView] 更新最佳化參數表單失敗: {e}")
            logger.error(traceback.format_exc())

    def _execute_optimization(self):
        """執行參數掃描"""
        if BacktestView._reject_squeeze_other_mode(self, "optimization"):
            return
        if not self.optimizer_service:
            QMessageBox.warning(self, "錯誤", "最佳化服務未初始化")
            return

        # 獲取基本參數
        stock_code = self.stock_code_input.text().strip()
        if not stock_code:
            QMessageBox.warning(self, "錯誤", "請輸入股票代號")
            return

        start_date = self.start_date.date().toString("yyyy-MM-dd")
        end_date = self.end_date.date().toString("yyyy-MM-dd")

        selected_strategy_id = self.strategy_combo.currentData()
        if not selected_strategy_id:
            QMessageBox.warning(self, "錯誤", "請選擇策略")
            return

        # 獲取參數範圍設定
        from app_module.optimizer_service import ParamRange

        param_ranges = {}
        base_params = {}

        for param_name, widgets in getattr(self, 'optimization_param_widgets', {}).items():
            mode = widgets['mode'].currentText()

            if mode == "固定值":
                # 固定值，加入基礎參數
                if isinstance(widgets['fixed'], QSpinBox):
                    base_params[param_name] = widgets['fixed'].value()
                elif isinstance(widgets['fixed'], QComboBox):
                    base_params[param_name] = self._combo_raw_value(widgets['fixed'])
                else:
                    base_params[param_name] = widgets['fixed'].value()
            else:
                # 範圍，加入掃描參數
                param_type = widgets['type']
                if param_type == 'int':
                    min_val = widgets['min'].value()
                    max_val = widgets['max'].value()
                    step_val = widgets['step'].value()
                    param_ranges[param_name] = ParamRange(
                        name=param_name,
                        type='int',
                        values=[],
                        min=min_val,
                        max=max_val,
                        step=step_val
                    )
                else:
                    min_val = widgets['min'].value()
                    max_val = widgets['max'].value()
                    step_val = widgets['step'].value()
                    param_ranges[param_name] = ParamRange(
                        name=param_name,
                        type='float',
                        values=[],
                        min=min_val,
                        max=max_val,
                        step=step_val
                    )

        if not param_ranges:
            QMessageBox.warning(
                self,
                "錯誤",
                "請至少設定一個參數的掃描範圍。\n\n"
                "操作步驟：\n"
                "1. 確認已選擇策略\n"
                "2. 展開「參數最佳化」區塊（點擊標題旁的勾選框）\n"
                "3. 為要最佳化的參數選擇「範圍」模式\n"
                "4. 設定最小、最大、步長值\n"
                "5. 再次點擊「執行參數掃描」"
            )
            return

        self.optimizer_service.max_workers = self._get_optimizer_worker_count()
        if not self._confirm_optimization_preflight(param_ranges):
            return

        # 獲取目標指標
        objective_map = {
            "夏普比率": "sharpe_ratio",
            "年化報酬率": "cagr",
            "CAGR-MDD權衡": "cagr_mdd"
        }
        objective = objective_map.get(self.objective_combo.currentText(), "sharpe_ratio")

        # 獲取其他設定
        capital = self.capital_input.value()
        fee_bps = self.fee_bps_input.value()
        slippage_bps = self.slippage_bps_input.value()
        stop_loss_pct = self.stop_loss_input.value() / 100.0 if self.stop_loss_input.value() > 0 else None
        take_profit_pct = self.take_profit_input.value() / 100.0 if self.take_profit_input.value() > 0 else None

        # 禁用按鈕
        self._mark_research_execution_started()
        self.execute_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.progress_label.setVisible(True)
        self.progress_label.setText("正在執行參數掃描...")

        # 顯示取消按鈕
        if hasattr(self.config_panel, 'cancel_btn') and self.config_panel.cancel_btn:
            self.config_panel.cancel_btn.setVisible(True)
            self.config_panel.cancel_btn.setEnabled(True)
            self.config_panel.cancel_btn.setText("取消執行")

        # 清空結果
        if hasattr(self, 'optimization_table'):
            self.optimization_table.setModel(None)
        if hasattr(self, 'optimization_stability_label'):
            self.optimization_stability_label.setText(
                "Top-N 穩定性（探索性）：insufficient（尚未完成本輪最佳化）。"
                " 僅在結果保留後摘要，請另跑 Walk-forward／OOS 驗證。"
            )
            self.optimization_stability_distribution.set_summary(None)

        request = OptimizationExecutionRequest(
            stock_code=stock_code,
            start_date=start_date,
            end_date=end_date,
            strategy_id=str(selected_strategy_id),
            base_params=base_params,
            param_ranges=param_ranges,
            capital=capital,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            objective=objective,
        )

        def optimization_task(progress_callback=None):
            return request.execute(
                self.optimizer_service,
                progress_callback=progress_callback,
                check_cancel=lambda: self.worker._is_cancelled if self.worker else False,
            )

        # 使用 ProgressTaskWorker 以支持進度回調
        from ui_qt.workers.task_worker import ProgressTaskWorker
        self.worker = ProgressTaskWorker(optimization_task)
        self.worker.progress.connect(self._on_optimization_progress)
        self.worker.finished.connect(self._on_optimization_finished)
        self.worker.error.connect(self._on_optimization_error)
        self.worker.cancelled.connect(self._on_optimization_cancelled)
        self._start_research_worker()

    def _on_optimization_progress(self, message: str, percentage: int):
        """參數掃描進度更新"""
        self.progress_label.setText(message)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(percentage)

    def _on_optimization_finished(self, results):
        self._set_execution_status("參數掃描完成｜顯示原始結果")
        """參數掃描完成"""
        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        if hasattr(self.config_panel, 'cancel_btn') and self.config_panel.cancel_btn:
            self.config_panel.cancel_btn.setVisible(False)

        if not results:
            self.current_optimization_results = []
            self.optimization_stability_summary = None
            self.optimization_model = None
            if hasattr(self, "optimization_table"):
                self.optimization_table.setModel(None)
            if hasattr(self, "optimization_stability_label"):
                self.optimization_stability_label.setText(
                    "Top-N 穩定性（探索性）：insufficient（本輪沒有可排名結果）。"
                    " 需另跑 Walk-forward／OOS 驗證。"
                )
            if hasattr(self, "optimization_stability_distribution"):
                self.optimization_stability_distribution.set_summary(None)
            QMessageBox.warning(self, "提示", "沒有找到可排名的結果；請檢查資料期間與目標指標有效性。")
            return

        # 保存結果供後續使用
        self.current_optimization_results = results

        objective_label = self.objective_combo.currentText()
        self.optimization_stability_summary = build_optimization_stability_summary(
            results,
            # OptimizerResult 對外保留的排序值統一在 metrics[score]；
            # 不猜測或重算 report 欄位，UI 另顯示使用者選的 objective 名稱。
            objective_key="score",
            objective_label=objective_label,
        )
        if hasattr(self, "optimization_stability_label"):
            self.optimization_stability_label.setText(
                self.optimization_stability_summary.to_text()
                + "\n表格空白代表原指標不可用或舊結果未驗證；請看各指標狀態欄。"
            )
            self.optimization_stability_distribution.set_summary(
                self.optimization_stability_summary
            )

        # 創建摘要表格
        summary_df = self.optimizer_service.create_optimization_summary(results)

        # 顯示表格
        self.optimization_model = PandasTableModel(summary_df, sort_key=research_sort_key)
        self.optimization_table.setModel(self.optimization_model)
        self.optimization_table.resizeColumnsToContents()
        clamp_table_column_widths(self.optimization_table)

        legacy_notice = (
            "\n含舊結果未驗證的排名；請先核對來源契約。"
            if any("legacy_unverified" in getattr(result, "metric_status", {}).values() for result in results)
            else ""
        )
        QMessageBox.information(
            self,
            "完成",
            f"參數掃描完成！\n共找到 {len(results)} 組可顯示參數組合。"
            f"{legacy_notice}\n雙擊表格行可套用參數。"
        )

    def _on_optimization_error(self, error_msg: str):
        self._set_execution_status("參數掃描失敗", error_msg)
        """參數掃描錯誤"""
        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        if hasattr(self.config_panel, 'cancel_btn') and self.config_panel.cancel_btn:
            self.config_panel.cancel_btn.setVisible(False)

        QMessageBox.critical(self, "錯誤", f"參數掃描失敗：\n\n{error_msg}")

    def _on_optimization_cancelled(self):
        self._set_execution_status("參數掃描已取消")
        """參數最佳化被取消"""
        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        if hasattr(self.config_panel, 'cancel_btn') and self.config_panel.cancel_btn:
            self.config_panel.cancel_btn.setVisible(False)

        QMessageBox.information(self, "已取消", "參數最佳化任務已成功取消。")

    def _apply_optimization_params(self):
        """套用選中的最佳化參數"""
        if not hasattr(self, 'current_optimization_results'):
            QMessageBox.warning(self, "錯誤", "沒有可套用的結果")
            return

        # 獲取選中的行
        selected_indexes = self.optimization_table.selectionModel().selectedRows()
        if not selected_indexes:
            # 如果沒有選中，嘗試獲取雙擊的行
            current_index = self.optimization_table.currentIndex()
            if current_index.isValid():
                selected_indexes = [current_index]
            else:
                QMessageBox.warning(self, "錯誤", "請選擇要套用的參數組合")
                return

        # 獲取第一個選中的結果
        row = selected_indexes[0].row()
        if hasattr(self, 'optimization_model') and self.optimization_model is not None:
            # 表格可按任意欄重排；以畫面同列的原排名找回參數身份。
            displayed = self.optimization_model.getDataFrame()
            if row >= len(displayed):
                return
            displayed_rank = displayed.iloc[row]['排名']
            matches = [item for item in self.current_optimization_results if item.rank == displayed_rank]
            if len(matches) != 1:
                QMessageBox.warning(self, "錯誤", "無法核對所選參數組合的排名，請重新執行掃描。")
                return
            result = matches[0]
        else:
            if row >= len(self.current_optimization_results):
                return
            result = self.current_optimization_results[row]

        applied_count = 0

        # 套用參數到策略配置欄（用於單檔/批次回測）
        for param_name, value in result.params.items():
            if param_name in getattr(self, 'param_widgets', {}):
                widget = self.param_widgets[param_name]
                if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                    widget.setValue(value)
                    applied_count += 1

        # 套用參數到參數最佳化欄（切換為固定值模式並設定值）
        for param_name, value in result.params.items():
            if param_name in getattr(self, 'optimization_param_widgets', {}):
                widgets = self.optimization_param_widgets[param_name]
                # 切換為「固定值」模式
                widgets['mode'].setCurrentText("固定值")
                # 設定固定值
                if isinstance(widgets['fixed'], (QSpinBox, QDoubleSpinBox)):
                    widgets['fixed'].setValue(value)
                    applied_count += 1

        # 顯示成功訊息
        rank_note = (
            "；舊結果來源未驗證"
            if "legacy_unverified" in getattr(result, "metric_status", {}).values()
            else ""
        )
        message = f"已套用參數組合（排名 #{result.rank}{rank_note}）\n"
        message += f"夏普比率: {_optimization_metric_text(result, 'sharpe_ratio')}\n"
        message += f"年化報酬率: {_optimization_metric_text(result, 'annual_return', percent=True)}\n\n"
        message += f"已套用 {applied_count} 個參數：\n"
        message += "- 策略配置欄：可直接用於單檔/批次回測\n"
        message += "- 參數最佳化欄：已切換為「固定值」模式"

        QMessageBox.information(self, "成功", message)

    # ========== Walk-forward 驗證相關方法 ==========

    def _execute_walkforward(self):
        """執行 Walk-forward 驗證"""
        if BacktestView._reject_squeeze_other_mode(self, "walkforward"):
            return
        if not self.walkforward_service:
            QMessageBox.warning(self, "錯誤", "Walk-forward 服務未初始化")
            return

        # 獲取基本參數
        stock_code = self.stock_code_input.text().strip()
        if not stock_code:
            QMessageBox.warning(self, "錯誤", "請輸入股票代號")
            return

        start_date = self.start_date.date().toString("yyyy-MM-dd")
        end_date = self.end_date.date().toString("yyyy-MM-dd")

        selected_strategy_id = self.strategy_combo.currentData()
        if not selected_strategy_id:
            QMessageBox.warning(self, "錯誤", "請選擇策略")
            return

        # 獲取策略參數
        params = self._get_strategy_params()

        # 創建策略規格
        try:
            strategy_spec = BacktestView._selected_strategy_spec(self, params)
        except ValueError as exc:
            QMessageBox.warning(self, "策略版本不可用", str(exc))
            return

        # 獲取其他設定
        capital = self.capital_input.value()
        fee_bps = self.fee_bps_input.value()
        slippage_bps = self.slippage_bps_input.value()
        stop_loss_pct = self.stop_loss_input.value() / 100.0 if self.stop_loss_input.value() > 0 else None
        take_profit_pct = self.take_profit_input.value() / 100.0 if self.take_profit_input.value() > 0 else None

        # 禁用按鈕
        self._mark_research_execution_started()
        self.execute_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.progress_label.setVisible(True)
        self.progress_label.setText("正在執行 Walk-forward 驗證...")

        request = WalkForwardExecutionRequest(
            mode=self.wf_mode_combo.currentText(),
            stock_code=stock_code,
            start_date=start_date,
            end_date=end_date,
            strategy_spec=strategy_spec,
            train_ratio=self.wf_train_ratio.value(),
            train_months=self.wf_train_months.value(),
            test_months=self.wf_test_months.value(),
            step_months=self.wf_step_months.value(),
            capital=capital,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
        )

        def walkforward_task():
            return request.execute(self.walkforward_service)

        self.worker = TaskWorker(walkforward_task)
        self.worker.finished.connect(self._on_walkforward_finished)
        self.worker.error.connect(self._on_walkforward_error)
        self.worker.cancelled.connect(lambda: self._on_walkforward_error("Walk-forward 已取消", cancelled=True))
        self._start_research_worker()

    def _on_walkforward_finished(self, result_data):
        self._set_execution_status("Walk-forward 完成｜顯示原始結果")
        """Walk-forward 驗證完成"""
        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        mode = result_data.get('mode')

        if mode == 'split':
            train_report = result_data.get('train_report')
            test_report = result_data.get('test_report')

            # 顯示結果
            summary_lines = [
                "=== Train-Test Split 驗證結果 ===",
                "",
                "【訓練集】",
                f"總報酬率: {train_report.total_return * 100:.2f}%",
                f"年化報酬率: {train_report.annual_return * 100:.2f}%",
                f"夏普比率: {train_report.sharpe_ratio:.2f}",
                f"最大回撤: {train_report.max_drawdown * 100:.2f}%",
                f"勝率: {train_report.win_rate * 100:.2f}%",
                "",
                "【測試集】",
                f"總報酬率: {test_report.total_return * 100:.2f}%",
                f"年化報酬率: {test_report.annual_return * 100:.2f}%",
                f"夏普比率: {test_report.sharpe_ratio:.2f}",
                f"最大回撤: {test_report.max_drawdown * 100:.2f}%",
                f"勝率: {test_report.win_rate * 100:.2f}%",
                "",
                "【退化分析】",
            ]

            # 計算退化程度
            train_sharpe = train_report.sharpe_ratio if train_report.sharpe_ratio != 0 else 0.01
            test_sharpe = test_report.sharpe_ratio
            degradation = (test_sharpe - train_sharpe) / abs(train_sharpe) * 100 if train_sharpe != 0 else 0

            summary_lines.append(f"夏普比率退化: {degradation:.2f}%")

            if degradation > -20:
                summary_lines.append("✓ 策略穩定性良好（退化 < 20%）")
            elif degradation > -50:
                summary_lines.append("⚠ 策略穩定性一般（退化 20-50%）")
            else:
                summary_lines.append("✗ 策略可能過擬合（退化 > 50%）")

            reliability_notice = build_train_test_reliability_notice(
                train_report,
                test_report,
            )
            summary_lines.extend(["", reliability_notice.message])

            self.summary_text.setPlainText("\n".join(summary_lines))

        else:  # walkforward
            results = result_data.get('results', [])
            summary = result_data.get('summary', {})

            # 建立結果表格
            import pandas as pd
            wf_data = []
            for r in results:
                wf_data.append({
                    'Fold': len(wf_data) + 1,
                    '訓練期': f"{r.train_period[0]} ~ {r.train_period[1]}",
                    '測試期': f"{r.test_period[0]} ~ {r.test_period[1]}",
                    '訓練Sharpe': r.train_metrics.get('sharpe_ratio'),
                    '測試Sharpe': r.test_metrics.get('sharpe_ratio'),
                    '退化%': r.degradation * 100 if r.degradation is not None else None,
                    '測試報酬率%': (
                        r.test_metrics['total_return'] * 100 if r.test_metrics.get('total_return') is not None else None
                    ),
                })

            wf_df = pd.DataFrame(wf_data)
            self.trades_model = PandasTableModel(
                wf_df, sort_key=research_sort_key,
                decimal_places_by_column={"訓練Sharpe": 2, "測試Sharpe": 2, "退化%": 1, "測試報酬率%": 2},
            )
            self.result_panel.set_trades_table_model(self.trades_model)
            self.trades_table.resizeColumnsToContents()

            # 顯示摘要
            summary_lines = [
                "=== Walk-forward 驗證結果 ===",
                f"總 Fold 數: {summary.get('total_folds', 0)}",
                f"平均訓練 Sharpe: {summary.get('avg_train_sharpe', 0):.2f}",
                f"平均測試 Sharpe: {summary.get('avg_test_sharpe', 0):.2f}",
                f"平均退化: {summary.get('avg_degradation', 0) * 100:.1f}%",
                f"一致性: {summary.get('consistency', 0) * 100:.1f}%",
                "",
                "詳細結果請查看交易明細表格"
            ]

            reliability_notice = build_walkforward_reliability_notice(
                results,
                summary,
            )
            summary_lines.extend(["", reliability_notice.message])

            self.summary_text.setPlainText("\n".join(summary_lines))

        QMessageBox.information(self, "完成", "Walk-forward 驗證完成！")

    def _on_walkforward_error(self, error_msg: str, *, cancelled: bool = False):
        """Walk-forward 驗證錯誤"""
        self._set_execution_status("Walk-forward 已取消" if cancelled else "Walk-forward 失敗", error_msg)
        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

        if not cancelled:
            QMessageBox.critical(self, "錯誤", f"Walk-forward 驗證失敗：\n\n{error_msg}")

    # ========== 圖表相關方法 ==========

    def _update_chart_run_combo(self):
        """更新圖表 run 下拉選單"""
        if not hasattr(self, 'chart_run_combo') or not self.run_repository:
            return

        selected_run_id = self.chart_run_combo.currentData()
        if selected_run_id is not None:
            selected_run_id = str(selected_run_id)
        had_selection = bool(selected_run_id)
        pinned_run = None
        if selected_run_id:
            try:
                pinned_run = self.run_repository.load_run(selected_run_id)
            except Exception as exc:  # noqa: BLE001 - 無法核對來源時清除舊圖
                logger.warning("[BacktestView] 無法核對目前圖表來源 %s: %s", selected_run_id, exc)
        self.chart_run_combo.blockSignals(True)
        self.chart_run_combo.clear()
        self.chart_run_combo.addItem("-- 選擇回測結果 --", None)
        self._chart_history_cursor = None
        self._chart_history_has_older = False
        self._chart_history_loaded_count = 0
        self._chart_history_error = ""
        self._append_older_chart_runs(preserve_selection=False)
        if selected_run_id and pinned_run is not None:
            selected_index = self.chart_run_combo.findData(selected_run_id)
            if selected_index < 0:
                run_name = getattr(pinned_run, "run_name", "") or "回測結果"
                stock_code = getattr(pinned_run, "stock_code", "") or ""
                self.chart_run_combo.addItem(f"{run_name} ({stock_code})", selected_run_id)
                selected_index = self.chart_run_combo.count() - 1
                self.chart_run_combo.setItemData(
                    selected_index,
                    f"run_id: {selected_run_id}（目前圖表來源）",
                    Qt.ItemDataRole.ToolTipRole,
                )
                self._chart_history_loaded_count += 1
            self.chart_run_combo.setCurrentIndex(selected_index)
        else:
            selected_run_id = None
        self.chart_run_combo.blockSignals(False)
        self._update_chart_history_scope()
        if selected_run_id is None:
            self._update_chart_current_source_label()
            if had_selection:
                self._clear_saved_charts("目前圖表來源已不存在或無法核對；請重新選擇保存結果。")
        else:
            self._update_chart_current_source_label(selected_run_id)

    def _append_older_chart_runs(self, *, preserve_selection: bool = True):
        if not self.run_repository or not hasattr(self, "chart_run_combo"):
            return
        combo = self.chart_run_combo
        selected_run_id = combo.currentData() if preserve_selection else None
        previous_signals_blocked = combo.blockSignals(True)
        try:
            fetched = self.run_repository.list_runs(limit=51, cursor=self._chart_history_cursor)
        except Exception as exc:  # noqa: BLE001 - 保留來源失敗的可見狀態
            logger.warning("[BacktestView] 載入較舊圖表回測失敗: %s", exc)
            self._chart_history_has_older = False
            self._chart_history_error = f"{type(exc).__name__}: {exc}"
            self._update_chart_history_scope()
            combo.blockSignals(previous_signals_blocked)
            return

        self._chart_history_error = ""
        runs = fetched[:50]
        self._chart_history_has_older = len(fetched) > 50
        for run in runs:
            run_name = run.get('run_name', '')
            stock_code = run.get('stock_code', '')
            run_id = str(run.get('run_id') or '')
            if combo.findData(run_id) >= 0:
                continue
            display_name = f"{run_name} ({stock_code})"
            combo.addItem(display_name, run_id)
            combo.setItemData(combo.count() - 1, f"run_id: {run_id}", Qt.ItemDataRole.ToolTipRole)
            self._chart_history_loaded_count += 1
        if runs:
            self._chart_history_cursor = self._history_cursor_for_run(runs[-1])
        if selected_run_id:
            selected_index = combo.findData(selected_run_id)
            if selected_index >= 0:
                combo.setCurrentIndex(selected_index)
        combo.blockSignals(previous_signals_blocked)
        self._update_chart_history_scope()

    def _update_chart_history_scope(self):
        if not hasattr(self, "chart_history_scope_label"):
            return
        if self._chart_history_error:
            scope = f"圖表歷史讀取失敗：{self._chart_history_error}"
            self.load_older_chart_runs_btn.setText("重試載入")
            self.load_older_chart_runs_btn.setEnabled(True)
        elif self._chart_history_loaded_count == 0:
            scope = "目前沒有保存的 legacy 回測結果"
            self.load_older_chart_runs_btn.setText("載入較舊結果")
        else:
            older_text = "尚有較舊結果" if self._chart_history_has_older else "已載入全部可用結果"
            scope = f"已載入 {self._chart_history_loaded_count} 筆｜{older_text}"
            self.load_older_chart_runs_btn.setText("載入較舊結果")
        self.chart_history_scope_label.setText(scope)
        if not self._chart_history_error:
            self.load_older_chart_runs_btn.setEnabled(self._chart_history_has_older)

    def _load_older_chart_runs(self):
        if self._chart_history_has_older or self._chart_history_error:
            self._append_older_chart_runs(preserve_selection=True)

    def _update_chart_current_source_label(self, run_id: str | None = None):
        if not hasattr(self, "chart_current_source_label"):
            return
        selected_run_id = run_id
        if selected_run_id is None and hasattr(self, "chart_run_combo"):
            selected_run_id = self.chart_run_combo.currentData()
        if selected_run_id:
            self.chart_current_source_label.setText(f"目前圖表來源 run ID：{selected_run_id}")
        else:
            pending_src = getattr(self.__dict__.get("result_panel"), "_pending_chart_source_text", None)
            self.chart_current_source_label.setText(pending_src or "目前圖表來源：未選擇")

    def _on_chart_run_changed(self):
        """圖表 run 選擇改變"""
        if not hasattr(self, 'chart_run_combo') or not self.chart_data_service:
            return

        run_id = self.chart_run_combo.currentData()
        if not run_id:
            self._update_chart_current_source_label()
            self._clear_saved_charts("未選擇回測來源；此圖表目前沒有資料。")
            return

        if self.__dict__.get("result_panel") is not None:
            setattr(self.__dict__.get("result_panel"), "_pending_chart_source_text", None)
        self._update_chart_current_source_label(str(run_id))
        # 載入並繪製所有圖表
        self._update_all_charts(run_id)

    def _plot_charts_from_report(self, report: BacktestReportDTO):
        """直接從 BacktestReportDTO 繪製圖表（不需要保存）"""
        result_panel = self.__dict__.get("result_panel")
        if result_panel is None or not result_panel.charts_available:
            return

        import numpy as np
        details = report.details

        # 1. 權益曲線
        equity_curve = details.get('equity_curve')
        equity_series = None
        if equity_curve is not None and isinstance(equity_curve, pd.DataFrame) and len(equity_curve) > 0:
            if 'equity' in equity_curve.columns:
                equity_series = equity_curve['equity']
            elif len(equity_curve.columns) > 0:
                equity_series = equity_curve.iloc[:, 0]

            # 確保索引是日期類型（使用共用 parse_stock_dates 避免台股 YYYYMMDD 數字日期被誤判為 1970 epoch）
            if equity_series is not None and len(equity_series) > 0:
                if not isinstance(equity_series.index, pd.DatetimeIndex):
                    try:
                        from app_module.recommendation_portfolio_dates import parse_stock_dates
                        parsed = parse_stock_dates(equity_series.index)
                        if parsed.notna().all():
                            equity_series = equity_series.copy()
                            equity_series.index = pd.DatetimeIndex(parsed)
                    except (ValueError, TypeError) as exc:
                        logger.warning("回測權益曲線日期索引解析失敗：%s", exc)

                # 獲取基準（如果可用）
                benchmark_series = None
                benchmark_error = False
                start_date = details.get('start_date')
                end_date = details.get('end_date')
                if start_date and end_date and self.chart_data_service:
                    try:
                        benchmark_series = self.chart_data_service.get_benchmark_series(
                            start_date, end_date
                        )
                    except Exception as exc:
                        benchmark_error = True
                        logger.warning("回測基準線載入失敗（%s ~ %s）：%s", start_date, end_date, exc)

                # 獲取交易明細（用於顯示買賣點）
                trade_list = details.get('trade_list')

                result_panel.queue_chart_plot(
                    "equity_chart",
                    equity_series,
                    benchmark_series,
                    report.annual_return,
                    trade_list,
                )
                code_txt = getattr(report, "stock_code", "") or "單股"
                src_text = f"目前圖表來源：當次回測結果（{code_txt}）"
                if benchmark_error:
                    src_text += "｜⚠ 基準線載入失敗（非無基準資料）"
                setattr(result_panel, "_pending_chart_source_text", src_text)
                if hasattr(self, "chart_current_source_label"):
                    self.chart_current_source_label.setText(src_text)
        if hasattr(result_panel, "update_summary_equity_preview"):
            result_panel.update_summary_equity_preview(equity_series)
        elif hasattr(result_panel, "summary_equity_preview"):
            result_panel.summary_equity_preview.set_equity_series(equity_series)
        if hasattr(result_panel, "update_monthly_heatmap"):
            result_panel.update_monthly_heatmap(equity_series)
        elif hasattr(result_panel, "monthly_heatmap"):
            result_panel.monthly_heatmap.set_equity_series(equity_series)

        # 2. 回撤曲線
        if equity_series is not None and len(equity_series) > 0:
            try:
                # 計算回撤
                cummax = equity_series.cummax()
                drawdown_series = (equity_series - cummax) / cummax

                # 計算最大回撤資訊
                max_dd_value = drawdown_series.min()
                max_dd_date = drawdown_series.idxmin()

                peak_date = None
                peak_value = None
                if max_dd_date is not None:
                    try:
                        before_dd = equity_series.loc[:max_dd_date]
                        if len(before_dd) > 0:
                            peak_date = before_dd.idxmax()
                            peak_value = equity_series.loc[peak_date] if peak_date else None
                    except:
                        pass

                max_dd_info = {
                    'max_drawdown': max_dd_value,
                    'max_drawdown_date': max_dd_date,
                    'peak_date': peak_date,
                    'peak_value': peak_value
                }

                result_panel.queue_chart_plot(
                    "drawdown_chart", drawdown_series, max_dd_info
                )
            except Exception as e:
                logger.info("[BacktestView] 繪製回撤曲線失敗: {e}")
                import traceback
                traceback.print_exc()

        # 3. 交易報酬分佈
        trade_list = details.get('trade_list')
        if trade_list is not None and isinstance(trade_list, pd.DataFrame) and len(trade_list) > 0:
            try:
                # 提取報酬率
                returns = None
                if '報酬率%' in trade_list.columns:
                    returns = trade_list['報酬率%'].values
                elif 'return_pct' in trade_list.columns:
                    returns = trade_list['return_pct'].values * 100

                if returns is not None and len(returns) > 0:
                    # 移除 NaN 和無效值
                    returns = returns[~np.isnan(returns)]
                    returns = returns[np.isfinite(returns)]

                    if len(returns) > 0:
                        # 圖表邊界統計；少於 20 筆不提供不穩定的 95% VaR。
                        stats = {
                            'mean': float(np.mean(returns)),
                            'median': float(np.median(returns)),
                            'std': float(np.std(returns)) if len(returns) > 1 else 0.0,
                            'var_95': (
                                float(np.percentile(returns, 5))
                                if len(returns) >= 20
                                else None
                            ),
                        }
                        result_panel.queue_chart_plot("return_hist", returns, stats)
            except Exception as e:
                logger.info("[BacktestView] 繪製報酬分佈失敗: {e}")
                import traceback
                traceback.print_exc()

        # 4. 持有天數分佈
        if trade_list is not None and isinstance(trade_list, pd.DataFrame) and len(trade_list) > 0:
            try:
                holding_days = None
                if '持有天數' in trade_list.columns:
                    holding_days = trade_list['持有天數'].values
                elif 'holding_days' in trade_list.columns:
                    holding_days = trade_list['holding_days'].values

                if holding_days is not None and len(holding_days) > 0:
                    # 移除 NaN 和無效值
                    holding_days = holding_days[~np.isnan(holding_days)]
                    holding_days = holding_days[np.isfinite(holding_days)]
                    # 轉換為整數
                    holding_days = holding_days.astype(int)

                    if len(holding_days) > 0:
                        result_panel.queue_chart_plot("holding_hist", holding_days)
            except Exception as e:
                logger.info("[BacktestView] 繪製持有天數分佈失敗: {e}")
                import traceback
                traceback.print_exc()

    def _update_all_charts(self, run_id: str):
        """更新所有圖表（從已保存的 run）"""
        if not self.chart_data_service:
            return

        result_panel = self.__dict__.get("result_panel")
        if result_panel is not None:
            result_panel.ensure_chart_widgets()
            # 切換保存 run 時，舊的延遲繪圖也屬於上一個來源。
            result_panel.invalidate_current_chart_result("正在載入所選保存 run 的圖表。")

        # 每次都繪製四張圖。缺少 B 的資料時傳空容器，讓 widget 清掉 A 的曲線，
        # 再用各自的狀態標籤說明缺件，不把缺值轉成零。
        empty_series = pd.Series(dtype=float)
        chart_messages = {
            "equity_chart": "此保存 run 沒有可用的權益曲線資料。",
            "drawdown_chart": "此保存 run 沒有可用的回撤曲線資料。",
            "return_hist": "此保存 run 沒有可用的交易報酬資料。",
            "holding_hist": "此保存 run 沒有可用的持有天數資料。",
        }

        def render_chart(name: str, data_available: bool, message: str, *args) -> None:
            if result_panel is not None:
                if data_available:
                    result_panel.queue_chart_plot(name, *args)
                else:
                    # 清空隱藏 widget 中的舊 payload，狀態標籤留在前景。
                    getattr(self, name).plot(*args)
                    error_label = result_panel._chart_error_labels.get(name)
                    if error_label is not None:
                        error_label.setText(message)
                        error_label.setVisible(True)
            else:
                getattr(self, name).plot(*args)

        # 1. 權益曲線
        equity_series = self.chart_data_service.get_equity_series(run_id)
        equity_available = equity_series is not None and len(equity_series) > 0
        if equity_available:
            # 計算 CAGR（用於顯示）
            run = self.run_repository.load_run(run_id)
            cagr = run.annual_return if run else None

            # 獲取基準（如果可用）
            benchmark_series = None
            if run:
                benchmark_series = self.chart_data_service.get_benchmark_series(
                    run.start_date, run.end_date
                )

            # 獲取交易明細（用於顯示買賣點）
            trade_list = self.chart_data_service.get_trade_list(run_id)

            equity_args = (equity_series, benchmark_series, cagr, trade_list)
        else:
            equity_args = (empty_series, None, None, None)
        render_chart("equity_chart", equity_available, chart_messages["equity_chart"], *equity_args)

        # 2. 回撤曲線
        drawdown_series = self.chart_data_service.get_drawdown_series(run_id)
        drawdown_available = drawdown_series is not None and len(drawdown_series) > 0
        max_dd_info = (
            self.chart_data_service.get_max_drawdown_info(run_id)
            if drawdown_available else None
        )
        render_chart(
            "drawdown_chart",
            drawdown_available,
            chart_messages["drawdown_chart"],
            drawdown_series if drawdown_available else empty_series,
            max_dd_info,
        )

        # 3. 交易報酬分佈
        returns = self.chart_data_service.get_trade_returns(run_id)
        returns_available = returns is not None and len(returns) > 0
        stats = self.chart_data_service.get_trade_statistics(run_id) if returns_available else None
        render_chart(
            "return_hist",
            returns_available,
            chart_messages["return_hist"],
            returns if returns_available else [],
            stats,
        )

        # 4. 持有天數分佈
        holding_days = self.chart_data_service.get_holding_days(run_id)
        holding_days_available = holding_days is not None and len(holding_days) > 0
        render_chart(
            "holding_hist",
            holding_days_available,
            chart_messages["holding_hist"],
            holding_days if holding_days_available else [],
        )

    def _clear_saved_charts(self, message: str) -> None:
        """清除所有保存圖表並標示目前沒有選取來源。"""
        result_panel = self.__dict__.get("result_panel")
        if result_panel is not None:
            result_panel.ensure_chart_widgets()
            result_panel.invalidate_current_chart_result(message)
        empty_series = pd.Series(dtype=float)
        empty_data = {
            "equity_chart": (empty_series, None, None, None),
            "drawdown_chart": (empty_series, None),
            "return_hist": ([], None),
            "holding_hist": ([],),
        }
        for name, args in empty_data.items():
            getattr(self, name).plot(*args)

    # ========== 批次回測相關方法 ==========

    def _execute_batch_backtest(
        self,
        stock_codes: List[str],
        start_date: str,
        end_date: str,
        strategy_spec: StrategySpec,
        capital: float,
        fee_bps: float,
        slippage_bps: float,
        execution_price: str,
        stop_loss_pct: Optional[float],
        take_profit_pct: Optional[float],
        stop_loss_atr_mult: Optional[float],
        take_profit_atr_mult: Optional[float],
        sizing_mode: str,
        fixed_amount: Optional[float],
        risk_pct: Optional[float],
        max_positions: Optional[int],
        position_sizing: str,
        allow_pyramid: bool,
        allow_reentry: bool,
        reentry_cooldown_days: int,
        enable_limit: bool,
        enable_volume: bool,
        max_participation: float,
        research_mode: str | None = None,
        lot_size: int = 1000,
    ):
        """執行批次回測"""
        if research_mode is None:
            research_mode = str(self.research_lab_mode_combo.currentData() or "batch_stock")
        if not self.batch_backtest_service:
            from app_module.batch_backtest_service import BatchBacktestService
            if self.backtest_service and self.run_repository:
                self.batch_backtest_service = BatchBacktestService(
                    self.backtest_service,
                    self.run_repository,
                    research_run_service=self.research_run_service,
                )
            else:
                QMessageBox.critical(self, "錯誤", "批次回測服務未初始化")
                return

        total = len(stock_codes)

        # 定義進度回調函數（在主線程中更新 UI）
        def progress_callback(current: int, total_count: int, stock_code: str, message: str):
            """進度回調：更新進度條和文字"""
            # 使用 QTimer.singleShot 並指定 self (receiver) 確保在主線程執行
            QTimer.singleShot(0, self, lambda: self._update_batch_progress(current, total_count, stock_code, message))

        # 獲取並行與取消設定
        is_parallel = self.config_panel.parallel_checkbox.isChecked() if hasattr(self.config_panel, 'parallel_checkbox') else False
        parallel_threshold = 2 if is_parallel else None

        if hasattr(self.config_panel, 'cancel_btn') and self.config_panel.cancel_btn:
            self.config_panel.cancel_btn.setVisible(True)
            self.config_panel.cancel_btn.setEnabled(True)
            self.config_panel.cancel_btn.setText("取消執行")

        self.execute_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(0)
        self.progress_label.setVisible(True)
        self.progress_label.setText("正在初始化批次回測...")

        request = BatchBacktestExecutionRequest(
            stock_codes=tuple(stock_codes),
            start_date=start_date,
            end_date=end_date,
            strategy_spec=strategy_spec,
            capital=capital,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            execution_price=execution_price,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            stop_loss_atr_mult=stop_loss_atr_mult,
            take_profit_atr_mult=take_profit_atr_mult,
            sizing_mode=sizing_mode,
            fixed_amount=fixed_amount,
            risk_pct=risk_pct,
            max_positions=max_positions,
            position_sizing=position_sizing,
            allow_pyramid=allow_pyramid,
            allow_reentry=allow_reentry,
            reentry_cooldown_days=reentry_cooldown_days,
            enable_limit=enable_limit,
            enable_volume=enable_volume,
            max_participation=max_participation,
            parallel_threshold=parallel_threshold,
            research_mode=research_mode,
            lot_size=lot_size,
        )

        def batch_backtest_task():
            return request.execute(
                self.batch_backtest_service,
                progress_callback=progress_callback,
                check_cancel=lambda: self.worker._is_cancelled if self.worker else False,
            )

        self.worker = TaskWorker(batch_backtest_task)
        self.worker.finished.connect(self._on_batch_backtest_finished)
        self.worker.error.connect(self._on_batch_backtest_error)
        self.worker.cancelled.connect(self._on_batch_backtest_cancelled)
        self._start_research_worker()

    def _update_batch_progress(self, current: int, total: int, stock_code: str, message: str):
        """更新批次回測進度（在主線程中調用）"""
        if hasattr(self, 'progress_bar') and hasattr(self, 'progress_label'):
            self.progress_bar.setValue(current)
            progress_text = f"正在回測 {stock_code} ({current}/{total})"
            self.progress_label.setText(progress_text)

    def _on_batch_backtest_finished(self, batch_result):
        self._set_execution_status("批次回測完成｜顯示原始結果")
        """批次回測完成"""
        from app_module.batch_backtest_service import BatchBacktestResultDTO

        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        if hasattr(self.config_panel, 'cancel_btn') and self.config_panel.cancel_btn:
            self.config_panel.cancel_btn.setVisible(False)

        # 保存當前批次結果
        self.current_batch_result = batch_result

        # 顯示排行榜
        self._update_batch_leaderboard(batch_result)

        # 顯示整體統計
        self._update_batch_stats(batch_result)

        # 刷新歷史列表和圖表下拉選單（批次回測會自動保存每個結果）
        if self.run_repository:
            self._refresh_history()
        if hasattr(self, 'chart_run_combo'):
            self._update_chart_run_combo()

        # 切換到批次結果 Tab
        result_panel = self.__dict__.get("result_panel")
        if result_panel is not None and hasattr(result_panel, "focus_result_tab"):
            result_panel.focus_result_tab("batch")
        self._show_finished_result_in_windowed_mode()

        if hasattr(self, 'export_batch_report_btn'):
            self.export_batch_report_btn.setEnabled(True)

        QMessageBox.information(self, "完成", format_batch_backtest_completion(batch_result))

    def _on_batch_backtest_error(self, error_msg: str):
        self._set_execution_status("批次回測失敗", error_msg)
        """批次回測錯誤"""
        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        if hasattr(self.config_panel, 'cancel_btn') and self.config_panel.cancel_btn:
            self.config_panel.cancel_btn.setVisible(False)

        QMessageBox.critical(self, "錯誤", f"批次回測失敗：\n\n{error_msg}")

    def _on_batch_backtest_cancelled(self):
        self._set_execution_status("批次回測已取消")
        """批次回測被取消"""
        self.execute_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        if hasattr(self.config_panel, 'cancel_btn') and self.config_panel.cancel_btn:
            self.config_panel.cancel_btn.setVisible(False)

        QMessageBox.information(self, "已取消", "批次回測任務已成功取消。")

    def _on_cancel_clicked(self):
        """點擊取消執行按鈕"""
        worker = self.worker
        if worker is None or not worker.isRunning():
            return

        reply = QMessageBox.question(
            self,
            "確認取消",
            "確定要取消目前正在執行的回測或最佳化任務嗎？\n\n警告：系統將安全等待當前已在執行的子任務完成後才解鎖 UI。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes and worker is self.worker and worker.isRunning():
            if hasattr(self.config_panel, 'cancel_btn') and self.config_panel.cancel_btn:
                self.config_panel.cancel_btn.setEnabled(False)
                self.config_panel.cancel_btn.setText("已送出取消")
            self.progress_label.setText("已送出取消，正在清理已啟動子任務，請稍候...")
            self._set_execution_status("取消收尾中｜等待背景作業結束")
            worker.cancel(cooperative=True, wait=False)

    def _update_batch_leaderboard(self, batch_result):
        """更新排行榜表格"""
        if not hasattr(self, 'batch_leaderboard_table'):
            return
        if not self.batch_backtest_service:
            return

        # 獲取排序方式
        sort_by_map = {
            "CAGR-MDD": "cagr_mdd",
            "CAGR": "cagr",
            "Sharpe": "sharpe",
            "MDD": "mdd",
            "MDD（回撤幅度）": "mdd",
        }
        sort_by = sort_by_map.get(self.batch_sort_combo.currentText(), "cagr_mdd")

        # 創建排行榜 DataFrame
        df = self.batch_backtest_service.create_leaderboard_dataframe(batch_result, sort_by=sort_by)

        self.batch_leaderboard_model = PandasTableModel(
            df, sort_key=research_sort_key,
            decimal_places_by_column={column: 2 for column in ("CAGR%", "MDD%", "WinRate%", "Sharpe", "PF") if column in df.columns},
        )
        self.batch_leaderboard_table.setModel(self.batch_leaderboard_model)
        self.batch_leaderboard_table.resizeColumnsToContents()
        clamp_table_column_widths(self.batch_leaderboard_table)

        # 保存 run_id 映射（用於點擊載入）
        self.batch_run_id_map = {}
        for idx, row in df.iterrows():
            stock_code = row['股票代號']
            run_id = row.get('RunID', '')
            if run_id:
                self.batch_run_id_map[stock_code] = run_id

    def _update_batch_stats(self, batch_result):
        """更新整體統計"""
        if not hasattr(self, 'batch_stats_text'):
            return

        stats = batch_result.overall_stats

        total_stocks = int(stats.get('total_stocks', 0) or 0)
        successful_stocks = int(stats.get('successful_stocks', 0) or 0)
        failed_stocks = int(
            stats.get('failed_stocks', max(total_stocks - successful_stocks, 0)) or 0
        )
        no_trade_stocks = int(stats.get('no_trade_stocks', 0) or 0)
        profitable_stocks = int(stats.get('profitable_stocks', 0) or 0)
        coverage = float(stats.get('coverage_bp', 0) or 0) / 10000.0
        if not coverage and total_stocks:
            coverage = successful_stocks / total_stocks
        profitable_rate = float(stats.get('profitable_rate_bp', 0) or 0) / 10000.0
        if not profitable_rate and successful_stocks:
            profitable_rate = profitable_stocks / successful_stocks
        stock_results = getattr(batch_result, "stock_results", None) or []
        cagr_sample_count = int(
            stats.get(
                'cagr_sample_count',
                sum(1 for result in stock_results if result.success and result.cagr is not None),
            )
            or 0
        )
        mdd_sample_count = int(
            stats.get(
                'mdd_sample_count',
                sum(1 for result in stock_results if result.success and result.mdd is not None),
            )
            or 0
        )
        cagr_median_text = (
            f"{stats.get('cagr_median', 0) * 100:.2f}%"
            if cagr_sample_count > 0 else "未知"
        )
        mdd_median_text = (
            f"{stats.get('mdd_median', 0) * 100:.2f}%"
            if mdd_sample_count > 0 else "未知"
        )
        stats_lines = [
            f"總標的數: {total_stocks} 檔",
            f"有效回測: {successful_stocks} 檔",
            f"Coverage（有效回測 / 總標的）: {coverage * 100:.1f}%",
            f"失敗／無交易: {failed_stocks} 檔（其中無交易 {no_trade_stocks} 檔）",
            f"獲利標的 / 有效回測: {profitable_stocks} / {successful_stocks}（{profitable_rate * 100:.1f}%；不是交易筆勝率）",
            f"CAGR 中位數（有效且有 CAGR，n={cagr_sample_count}）: {cagr_median_text}",
            f"MDD 中位數（有效且有 MDD，n={mdd_sample_count}）: {mdd_median_text}",
        ]

        self.batch_stats_text.setPlainText("\n".join(stats_lines))

    def _on_batch_sort_changed(self, sort_text: str):
        """批次排序方式改變"""
        if hasattr(self, 'current_batch_result') and self.current_batch_result:
            self._update_batch_leaderboard(self.current_batch_result)

    def _on_batch_row_double_clicked(self, index):
        """批次排行榜行雙擊事件"""
        if not hasattr(self, 'batch_leaderboard_model') or not self.batch_leaderboard_model:
            return

        # 獲取選中的行數據
        row = index.row()
        df = self.batch_leaderboard_model.getDataFrame()

        if row >= len(df):
            return

        stock_code = df.iloc[row]['股票代號']

        # 獲取 run_id（從 DataFrame 的 'RunID' 欄位或從 batch_result 中查找）
        run_id = None

        # 方法1：從 DataFrame 的 'RunID' 欄位獲取
        if 'RunID' in df.columns:
            run_id = df.iloc[row]['RunID']
            if pd.isna(run_id) or run_id == '':
                run_id = None

        # 方法2：如果沒有 RunID，從 batch_result 中查找
        if not run_id and hasattr(self, 'current_batch_result'):
            for result in self.current_batch_result.stock_results:
                if result.stock_code == stock_code and result.run_id:
                    run_id = result.run_id
                    break

        if not run_id:
            QMessageBox.warning(self, "提示", f"股票 {stock_code} 沒有可載入的結果（可能未保存）")
            return

        # 載入該 run 的結果
        self._load_run_and_switch_tab(run_id)

    def _load_run_and_switch_tab(self, run_id: str):
        """載入 run 並切換到結果 Tab"""
        if not self.run_repository:
            return

        # 載入 run 數據
        run_data = self.run_repository.load_run_data(run_id)
        if not run_data:
            QMessageBox.warning(self, "錯誤", "載入失敗")
            return

        self.current_run_id = run_id
        self.current_run_params = {
            "stock_code": run_data.get("stock_code", ""),
            "start_date": run_data.get("start_date", ""),
            "end_date": run_data.get("end_date", ""),
            "strategy_id": run_data.get("strategy_id", ""),
            "strategy_params": run_data.get("strategy_params", {}),
            "capital": run_data.get("capital"),
            "fee_bps": run_data.get("fee_bps"),
            "slippage_bps": run_data.get("slippage_bps"),
            "stop_loss_pct": run_data.get("stop_loss_pct"),
            "take_profit_pct": run_data.get("take_profit_pct"),
            "run_name": run_data.get("run_name", ""),
        }
        self.current_report = None
        self._set_single_backtest_save_state(
            enabled=False,
            status=f"已開啟歷史 run：{run_id}；此頁只讀。",
            tooltip="歷史結果不可再次保存；請執行新的回測。",
        )
        result_panel = self.__dict__.get("result_panel")
        if result_panel is not None and hasattr(result_panel, "update_analyst_diagnostics"):
            # Legacy payload 只讀；缺欄位由 builder 顯示 unknown，不回抓或重算。
            result_panel.update_analyst_diagnostics(build_backtest_analyst_diagnostics(run_data=run_data))

        self.summary_text.setPlainText(format_saved_backtest_summary(run_data))

        # 顯示交易明細
        if 'trade_list' in run_data and isinstance(run_data['trade_list'], pd.DataFrame):
            trade_list = run_data['trade_list']
            if len(trade_list) > 0:
                self.trades_model = PandasTableModel(_trade_display_frame(trade_list), sort_key=research_sort_key)
                self.result_panel.set_trades_table_model(self.trades_model)
                self.trades_table.resizeColumnsToContents()
            else:
                self.result_panel.set_trades_table_model(None)
        else:
            self.result_panel.set_trades_table_model(None)

        # 更新圖表並切換到實驗摘要 Tab
        if hasattr(self, 'chart_run_combo') and self.chart_data_service:
            # 選中該 run
            index = self.chart_run_combo.findData(run_id)
            if index >= 0:
                self.chart_run_combo.setCurrentIndex(index)

        if result_panel is not None and hasattr(result_panel, "set_research_mode"):
            mode = str(self.research_lab_mode_combo.currentData() or "single_stock")
            result_panel.set_research_mode(mode, reveal_single_detail=True)
            result_panel.focus_result_tab("summary")
        self._show_finished_result_in_windowed_mode()

    def _show_trades_table_context_menu(self, pos):
        """顯示交易明細表格的右鍵選單"""
        if not hasattr(self, 'trades_model') or not self.trades_model:
            return

        index = self.trades_table.currentIndex()
        if not index.isValid():
            return

        df = self.trades_model.getDataFrame()
        row = index.row()
        row_data = df.iloc[row].to_dict()

        # 欄位提取
        stock_code = ""
        for col in ['stock_code', '證券代號', '代號', '股號']:
            if col in df.columns:
                stock_code = str(df.iloc[row].get(col, ''))
                break
        if not stock_code and getattr(self, "current_run_params", None):
            stock_code = str(self.current_run_params.get("stock_code", "")).strip()
        if not stock_code and hasattr(self, 'stock_code_input'):
            stock_code = self.stock_code_input.text().strip()

        stock_name = ""
        for col in ['stock_name', '證券名稱', '名稱', '股名']:
            if col in df.columns:
                stock_name = str(df.iloc[row].get(col, ''))
                break
        if not stock_name:
            stock_name = stock_code

        side = "buy"
        for col in ['side', '買賣', '交易別']:
            if col in df.columns:
                val = str(df.iloc[row].get(col, '')).lower()
                if 'sell' in val or '賣' in val:
                    side = "sell"
                break

        unparsed_fields: list[str] = []
        price = 0.0
        price_found = False
        for col in ['price', '價格', '單價', '成交價', '進場價格']:
            if col in df.columns:
                raw_price = df.iloc[row].get(col)
                if raw_price not in (None, "") and not pd.isna(raw_price):
                    try:
                        price = float(raw_price)
                        price_found = True
                        break
                    except (TypeError, ValueError):
                        pass
        if not price_found:
            unparsed_fields.append("價格")

        qty = 0.0
        qty_found = False
        for col in ['quantity', 'qty', '數量', '交易股數', '股數']:
            if col in df.columns:
                raw_qty = df.iloc[row].get(col)
                if raw_qty not in (None, "") and not pd.isna(raw_qty):
                    try:
                        qty = float(raw_qty)
                        qty_found = True
                        break
                    except (TypeError, ValueError):
                        pass
        if not qty_found:
            unparsed_fields.append("股數")

        trade_date = taipei_today_str()
        date_found = False
        for col in ['date', '日期', '交易日期', '進場日期']:
            if col in df.columns:
                val = str(df.iloc[row].get(col, '') or '').strip()
                if len(val) >= 10:
                    trade_date = val[:10]
                    date_found = True
                    break
        if not date_found:
            unparsed_fields.append("交易日期")

        for key, value in [
            ("證券代號", stock_code),
            ("證券名稱", stock_name),
            ("買賣", "賣出" if side == "sell" else "買入"),
            ("交易日期", trade_date),
            ("價格", price),
            ("交易股數", qty),
        ]:
            if value not in ("", None) and (key not in row_data or row_data.get(key) in ("", None)):
                row_data[key] = value

        # 檢查是否為強制平倉
        is_forced_liquidation = False
        for val in row_data.values():
            if isinstance(val, str) and "強制平倉" in val:
                is_forced_liquidation = True
                break

        menu = QMenu(self)
        action_add_portfolio = menu.addAction("記錄到持倉管理（保留回測來源）...")
        if is_forced_liquidation:
            action_add_portfolio.setToolTip("注意：此交易為強制平倉結算交易")
            action_add_portfolio.setStatusTip("注意：此交易為強制平倉結算交易")

        action = menu.exec(self.cursor().pos())

        if action == action_add_portfolio:
            if is_forced_liquidation:
                reply = QMessageBox.question(
                    self,
                    "確認記錄強制平倉交易",
                    "此筆交易包含「強制平倉」（回測期末結算或風控平倉）。確定要記錄此交易到持倉中嗎？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return

            main_window = self.window()
            if hasattr(main_window, 'portfolio_service'):
                from ui_qt.views.portfolio_view import AddTradeDialog
                dialog = AddTradeDialog(None, self)
                dialog.code_input.setText(stock_code)
                dialog.name_input.setText(stock_name)
                dialog.price_input.setValue(price)
                dialog.qty_input.setValue(qty)

                qdate = QDate.fromString(trade_date, "yyyy-MM-dd")
                if qdate.isValid():
                    dialog.date_input.setDate(qdate)
                elif "交易日期" not in unparsed_fields:
                    unparsed_fields.append("交易日期")

                note_prefix = "來自回測 (強制平倉)" if is_forced_liquidation else "來自回測"
                if unparsed_fields:
                    note_prefix += f"\n⚠ 以下欄位未能自回測明細自動帶入，請手動核對並補填：{'、'.join(unparsed_fields)}"
                dialog.notes_input.setPlainText(note_prefix)

                if side == "sell":
                    dialog.side_combo.setCurrentIndex(1)
                else:
                    dialog.side_combo.setCurrentIndex(0)

                selected_strategy_id = self.strategy_combo.currentData()
                if selected_strategy_id:
                    for idx in range(dialog.strategy_combo.count()):
                        if dialog.strategy_combo.itemData(idx) == selected_strategy_id:
                            dialog.strategy_combo.setCurrentIndex(idx)
                            break

                if dialog.exec() == QDialog.DialogCode.Accepted:
                    data = dialog.get_trade_data()
                    if stock_code and str(data["stock_code"]) != str(stock_code):
                        QMessageBox.warning(self, "錯誤", "交易股票代號已被修改，無法保留原回測來源追溯資訊")
                        return

                    run_id = getattr(self, "current_run_id", "") or "unsaved_backtest_run"
                    run_name = ""
                    strategy_id = ""
                    if getattr(self, "current_run_params", None):
                        run_stock = self.current_run_params.get("stock_code", "")
                        strategy_id = str(self.current_run_params.get("strategy_id", ""))
                        run_name = str(self.current_run_params.get("run_name", "")).strip()
                        if not run_name:
                            run_name = f"{run_stock} {strategy_id}".strip()
                    validation_status = ""
                    if getattr(self, "current_report", None) and getattr(self.current_report, "validation_status", None):
                        validation_status = str(self.current_report.validation_status.value)

                    promoted_version_id = None
                    if run_id and run_id != "unsaved_backtest_run" and self.run_repository:
                        try:
                            run_obj = self.run_repository.get_run(run_id)
                            if run_obj:
                                promoted_version_id = run_obj.promoted_version_id
                        except Exception as e:
                            logger.warning("查詢回測已升級版本 ID 失敗: %s", e)

                    source = build_backtest_trade_source(
                        run_id=run_id,
                        run_name=run_name,
                        strategy_id=strategy_id or str(selected_strategy_id or ""),
                        validation_status=validation_status,
                        trade_row=row_data,
                        promoted_version_id=promoted_version_id,
                    )
                    source_summary = dict(source.source_summary or {})
                    if is_forced_liquidation:
                        source_summary["exit_reason"] = "強制平倉"

                    try:
                        main_window.portfolio_service.record_trade(
                            stock_code=data["stock_code"],
                            stock_name=data["stock_name"],
                            side=data["side"],
                            quantity=data["quantity"],
                            price=data["price"],
                            trade_date=data["trade_date"],
                            fees=data["fees"],
                            taxes=data["taxes"],
                            source_type=source.source_type,
                            source_id=source.source_id,
                            source_snapshot_hash=source.source_snapshot_hash,
                            source_summary=source_summary,
                            notes=data["notes"]
                        )
                        QMessageBox.information(self, "成功", f"交易已成功記入持倉！")
                        if hasattr(main_window, 'tabs'):
                            for idx in range(main_window.tabs.count()):
                                widget = main_window.tabs.widget(idx)
                                if hasattr(widget, 'refresh_all') and widget.__class__.__name__ == 'PortfolioView':
                                    widget.refresh_all()
                    except Exception as e:
                        QMessageBox.critical(self, "記錄交易失敗", f"無法記入交易，領域規則校驗失敗：\n{e}")
            else:
                QMessageBox.warning(self, "錯誤", "持倉服務未能在主窗口初始化")

    def _build_single_backtest_export_payload(self):
        from app_module.report_export_dtos import ReportMetadata, SingleBacktestExportPayload
        import pandas as pd
        from datetime import datetime

        details = {}
        if self.current_report and hasattr(self.current_report, "details"):
            details = self.current_report.details or {}

        data_version = details.get("data_version", "")
        strategy_version = details.get("strategy_version", "")
        regime = details.get("regime", "")
        benchmark = details.get("benchmark", "")

        execution_assumption = details.get("execution_price", "")
        if not execution_assumption and self.current_run_params:
            execution_assumption = self.current_run_params.get("execution_price", "")

        metadata = ReportMetadata(
            report_type="single_backtest",
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            data_as_of_date=details.get("data_as_of_date", ""),
            data_version=data_version,
            strategy_id=self.current_run_params.get("strategy_id", "") if self.current_run_params else "",
            strategy_version=strategy_version,
            regime=regime,
            benchmark=benchmark,
            execution_assumption=execution_assumption,
        )

        run_params = dict(self.current_run_params or {})
        metrics = {}
        if self.current_report:
            metrics = {
                "總報酬率": getattr(self.current_report, "total_return", 0.0),
                "年化報酬率": getattr(self.current_report, "annual_return", None),
                "最大回撤": getattr(self.current_report, "max_drawdown", 0.0),
                "交易次數": getattr(self.current_report, "total_trades", 0),
                "勝率": getattr(self.current_report, "win_rate", 0.0),
                "Sharpe": getattr(self.current_report, "sharpe_ratio", 0.0),
                "Sortino": getattr(self.current_report, "sortino_ratio", None),
            }

        validation_status = "N/A"
        validation_messages = []
        if self.current_report and getattr(self.current_report, "validation_status", None):
            validation_status = self.current_report.validation_status.value
            validation_messages = getattr(self.current_report, "validation_messages", [])

        validation = {
            "驗證狀態": validation_status,
            "驗證訊息": "\n".join(validation_messages) if validation_messages else "無警報",
        }

        trades = pd.DataFrame()
        if self.current_report and "trade_list" in details and isinstance(details["trade_list"], pd.DataFrame):
            trades = details["trade_list"]

        equity_curve = pd.DataFrame()
        if self.current_report and "equity_curve" in details and isinstance(details["equity_curve"], pd.DataFrame):
            equity_curve = details["equity_curve"]

        return SingleBacktestExportPayload(
            metadata=metadata,
            run_params=run_params,
            metrics=metrics,
            validation=validation,
            trades=trades,
            equity_curve=equity_curve,
        )

    def _build_batch_export_payload(self):
        from app_module.report_export_dtos import ReportMetadata, BatchBacktestExportPayload
        import pandas as pd
        from datetime import datetime

        details = {}
        if self.current_batch_result and hasattr(self.current_batch_result, "details"):
            details = self.current_batch_result.details or {}

        data_version = details.get("data_version", "")
        strategy_version = details.get("strategy_version", "")
        regime = details.get("regime", "")
        benchmark = details.get("benchmark", "")

        execution_assumption = details.get("execution_price", "")
        if not execution_assumption and self.current_run_params:
            execution_assumption = self.current_run_params.get("execution_price", "")

        metadata = ReportMetadata(
            report_type="batch_backtest",
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            data_as_of_date=details.get("data_as_of_date", ""),
            data_version=data_version,
            strategy_id=self.current_run_params.get("strategy_id", "") if self.current_run_params else "",
            strategy_version=strategy_version,
            regime=regime,
            benchmark=benchmark,
            execution_assumption=execution_assumption,
        )

        leaderboard = pd.DataFrame()
        if self.current_batch_result:
            leaderboard = self.batch_backtest_service.create_leaderboard_dataframe(
                self.current_batch_result,
                sort_by="cagr_mdd",
            )

        overall_stats = {}
        if self.current_batch_result:
            if hasattr(self.current_batch_result, "overall_stats"):
                overall_stats = dict(self.current_batch_result.overall_stats or {})

        return BatchBacktestExportPayload(
            metadata=metadata,
            leaderboard=leaderboard,
            overall_stats=overall_stats,
        )

    def _build_recommendation_replay_export_payload(self):
        from app_module.report_export_dtos import ReportMetadata, RecommendationReplayExportPayload
        import pandas as pd
        from datetime import datetime

        result = self.current_recommendation_portfolio_result
        config = getattr(self, "current_recommendation_portfolio_config", {}) or {}

        details = {}
        if result and hasattr(result, "details"):
            details = result.details or {}

        strategy_config = config.get("strategy_config", {})
        data_version = details.get("data_version") or config.get("data_version", "")
        strategy_version = (
            details.get("strategy_version")
            or config.get("strategy_version")
            or strategy_config.get("strategy_version", "")
        )
        regime = details.get("regime") or config.get("regime", "")
        benchmark = details.get("benchmark") or config.get("benchmark", "")
        execution_assumption = (
            details.get("execution_price")
            or config.get("execution_price", "")
        )

        metadata = ReportMetadata(
            report_type="recommendation_replay",
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            data_as_of_date=(
                details.get("data_as_of_date")
                or config.get("data_as_of_date", "")
            ),
            data_version=data_version,
            strategy_id=strategy_config.get("strategy_id", ""),
            strategy_version=strategy_version,
            regime=regime,
            benchmark=benchmark,
            execution_assumption=execution_assumption,
        )

        run_snapshot = dict(
            getattr(self, "current_recommendation_portfolio_run_params", {}) or {}
        )
        run_params = {
            "初始資金": run_snapshot.get("initial_capital"),
            "單股最大持倉上限": run_snapshot.get("max_stocks"),
            "每期選股數": run_snapshot.get("top_n"),
            "調倉頻率": run_snapshot.get("rebalance_frequency"),
            "配置權重模式": run_snapshot.get("allocation_method"),
            "持有天數": run_snapshot.get("holding_days"),
            "開始日期": run_snapshot.get("start_date"),
            "結束日期": run_snapshot.get("end_date"),
        }

        summary = {}
        period_holdings = pd.DataFrame()
        stock_contribution = pd.DataFrame()
        trades = pd.DataFrame()
        equity_curve = pd.DataFrame()
        diagnostics = []
        improvement_hints = []

        if result:
            summary = dict(result.summary or {})
            period_holdings = result.period_holdings_dataframe()
            stock_contribution = result.stock_contribution_dataframe()
            trades = result.trades
            equity_curve = result.equity_curve
            diagnostics = getattr(result, "diagnostics", [])
            improvement_hints = getattr(result, "improvement_hints", [])

        return RecommendationReplayExportPayload(
            metadata=metadata,
            run_params=run_params,
            summary=summary,
            period_holdings=period_holdings,
            stock_contribution=stock_contribution,
            trades=trades,
            equity_curve=equity_curve,
            diagnostics=diagnostics,
            improvement_hints=improvement_hints,
        )

    def _start_excel_export(self, target_path, export_callable, payload, button, default_btn_text):
        button.setEnabled(False)
        button.setText("匯出中...")
        
        from ui_qt.workers.task_worker import TaskWorker
        worker = TaskWorker(export_callable, Path(target_path), payload)
        
        worker.finished.connect(
            lambda path, btn=button, txt=default_btn_text: self._on_excel_export_finished(btn, path, txt)
        )
        worker.error.connect(
            lambda message, btn=button, txt=default_btn_text: self._on_excel_export_error(btn, message, txt)
        )
        worker.cancelled.connect(
            lambda btn=button, txt=default_btn_text: self._on_excel_export_cancelled(btn, txt)
        )
        self._report_export_workers.append(worker)
        worker.finished.connect(
            lambda _path, current_worker=worker: self._release_report_export_worker(
                current_worker
            )
        )
        worker.error.connect(
            lambda _message, current_worker=worker: self._release_report_export_worker(
                current_worker
            )
        )
        worker.cancelled.connect(
            lambda current_worker=worker: self._release_report_export_worker(
                current_worker
            )
        )
        worker.start()

    def _release_report_export_worker(self, worker: TaskWorker) -> None:
        if worker in self._report_export_workers:
            self._report_export_workers.remove(worker)
        delete_later = getattr(worker, "deleteLater", None)
        if callable(delete_later):
            delete_later()

    def _on_excel_export_finished(self, button, path, default_text):
        button.setEnabled(True)
        button.setText(default_text)
        QMessageBox.information(self, "匯出成功", f"報告已成功匯出至：\n{path}")

    def _on_excel_export_error(self, button, message, default_text):
        button.setEnabled(True)
        button.setText(default_text)
        logger.error(f"Excel 匯出失敗：{message}")
        short_msg = message.split("\n")[0]
        QMessageBox.critical(self, "匯出失敗", f"匯出 Excel 報告時發生錯誤：\n{short_msg}")

    def _on_excel_export_cancelled(self, button, default_text):
        button.setEnabled(True)
        button.setText(default_text)
        QMessageBox.information(self, "取消", "匯出已被取消")

    def _export_single_backtest(self):
        if not self.current_report:
            QMessageBox.warning(self, "錯誤", "無可匯出的回測結果")
            return
        
        from PySide6.QtWidgets import QFileDialog
        stock_code = self.current_run_params.get('stock_code', 'report') if self.current_run_params else 'report'
        default_filename = f"single_backtest_{stock_code}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        target_path, _ = QFileDialog.getSaveFileName(
            self,
            "匯出單股回測 Excel 報告",
            default_filename,
            "Excel Files (*.xlsx)"
        )
        if not target_path:
            return
        self._export_single_backtest_to_path(Path(target_path))

    def _export_single_backtest_to_path(self, target_path: Path):
        payload = self._build_single_backtest_export_payload()
        self._start_excel_export(
            target_path,
            self.report_export_service.export_single_backtest,
            payload,
            self.export_report_btn,
            "匯出 Excel 報告"
        )

    def _export_batch_backtest(self):
        if not self.current_batch_result:
            QMessageBox.warning(self, "錯誤", "無可匯出的批次回測結果")
            return
            
        from PySide6.QtWidgets import QFileDialog
        default_filename = f"batch_backtest_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        target_path, _ = QFileDialog.getSaveFileName(
            self,
            "匯出批次回測 Excel 報告",
            default_filename,
            "Excel Files (*.xlsx)"
        )
        if not target_path:
            return
        self._export_batch_backtest_to_path(Path(target_path))

    def _export_batch_backtest_to_path(self, target_path: Path):
        payload = self._build_batch_export_payload()
        self._start_excel_export(
            target_path,
            self.report_export_service.export_batch_backtest,
            payload,
            self.export_batch_report_btn,
            "匯出批次 Excel"
        )

    def _export_recommendation_replay(self):
        if not self.current_recommendation_portfolio_result:
            QMessageBox.warning(self, "錯誤", "無可匯出的推薦回放結果")
            return
            
        from PySide6.QtWidgets import QFileDialog
        default_filename = f"recommendation_replay_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        target_path, _ = QFileDialog.getSaveFileName(
            self,
            "匯出推薦回放 Excel 報告",
            default_filename,
            "Excel Files (*.xlsx)"
        )
        if not target_path:
            return
        self._export_recommendation_replay_to_path(Path(target_path))

    def _export_recommendation_replay_to_path(self, target_path: Path):
        payload = self._build_recommendation_replay_export_payload()
        self._start_excel_export(
            target_path,
            self.report_export_service.export_recommendation_replay,
            payload,
            self.export_portfolio_report_btn,
            "匯出回放 Excel"
        )

    def request_cooperative_shutdown(self) -> bool:
        self._portfolio_history_shutdown = True
        self._portfolio_history_generation += 1
        workers = [
            self.worker,
            self._portfolio_history_worker,
            *self._portfolio_history_workers,
            *self._report_export_workers,
        ]
        result_panel = getattr(self, "result_panel", None)
        if result_panel is not None and hasattr(result_panel, "begin_shutdown"):
            result_panel.begin_shutdown()
        compare_widget = getattr(result_panel, "run_registry_compare_widget", None)
        scenario_registry = getattr(compare_widget, "scenario_registry_widget", None)
        if scenario_registry is not None:
            scenario_registry.begin_shutdown()
        if compare_widget is not None:
            compare_widget.begin_basic_pair_shutdown()
            workers.extend(
                [
                    *getattr(compare_widget, "_run_list_workers", ()),
                    *getattr(compare_widget, "_comparison_workers", ()),
                    compare_widget._basic_pair_worker,
                    compare_widget._rule_worker,
                ]
            )
        pair_controller = getattr(
            getattr(self, "result_panel", None), "period_pair_controller", None
        )
        if pair_controller is not None:
            pair_controller.begin_shutdown()
            workers.append(pair_controller.worker)
        history = getattr(getattr(self, "result_panel", None), "research_history_lookup", None)
        if history is not None:
            history._closed = True
            history.cancel_pending()
            workers.append(history._worker)
        paper_lookup = getattr(
            getattr(self, "result_panel", None), "paper_checkpoint_lookup", None
        )
        if paper_lookup is not None:
            paper_lookup.begin_shutdown()
            workers.append(paper_lookup.worker)
        saved_versions = getattr(getattr(self, "result_panel", None), "saved_strategy_version_lookup", None)
        if saved_versions is not None:
            saved_versions.begin_shutdown()
            workers.append(saved_versions.worker)
        for worker in workers:
            if worker is not None and worker.isRunning():
                worker.cancel(cooperative=True, wait=False)
        return not (scenario_registry is not None and scenario_registry.has_running_worker()) and not any(
            worker is not None and worker.isRunning()
            for worker in workers
        )

    def begin_shutdown(self) -> None:
        """凍結回測子頁，讓 Main 的合作式關閉等待其唯讀 worker。"""

        self.request_cooperative_shutdown()

    def closeEvent(self, event):
        if not self.request_cooperative_shutdown():
            event.ignore()
            return
        super().closeEvent(event)

