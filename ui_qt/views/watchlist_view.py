"""
觀察清單視圖
管理跨 Tab 共用的股票觀察清單
"""

from collections.abc import Mapping
import math
from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
    DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
)
from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
    DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
)
from app_module.daily_market_technical_official_disposition_revenue_bookmark_v2 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V2,
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2,
    DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
)
from app_module.daily_market_technical_official_disposition_revenue_archived_bookmark_v3 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SCHEMA_V3,
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SOURCE_V3,
    DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
)
from app_module.daily_market_technical_official_disposition_revenue_bookmark_v1 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V1,
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE,
    DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
)
import json
from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QBoxLayout, QLabel,
    QPushButton, QTableView, QMessageBox, QDialog,
    QDialogButtonBox, QLineEdit, QTextEdit, QListWidget,
    QListWidgetItem, QHeaderView, QMenu, QAbstractItemView,
    QGroupBox, QFrame, QSplitter, QSizePolicy, QInputDialog, QProgressBar, QToolButton
)
from PySide6.QtCore import QSignalBlocker, Qt, Signal, Slot
from PySide6.QtGui import QFont, QAction
import pandas as pd
import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)
from typing import Any, Callable, List, Dict, Optional, Protocol, cast

from ui_qt.models.pandas_table_model import PandasTableModel
from app_module.watchlist_service import WatchlistService, WatchlistStorageStatus
from app_module.watchlist_service import TECHNICAL_UNIVERSE_PRICE_BOOKMARK_SOURCE
from app_module.daily_market_technical_universe_price_bookmark_v1 import (
    DAILY_MARKET_TECHNICAL_UNIVERSE_PRICE_BOOKMARK_V1_SCHEMA,
    DailyMarketTechnicalUniversePriceBookmarkV1,
)
from ui_qt.widgets.daily_market_technical_price_bookmark_controls_v1 import DailyMarketTechnicalPriceBookmarkControlsV1
from app_module.daily_market_technical_official_disposition_bookmark_v1 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_RESEARCH_BOOKMARK_SOURCE,
    DailyMarketTechnicalOfficialDispositionBookmarkV1,
)
from app_module.daily_market_technical_official_disposition_ma_bookmark_v1 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE,
    DailyMarketTechnicalOfficialDispositionMaBookmarkV1,
)
from app_module.watchlist_review_state import (
    WatchlistReviewSnapshot,
    WatchlistReviewSnapshotRow,
    WatchlistReviewSourceIdentity,
    WatchlistReviewState,
)
from app_module.dtos.decision_continuity_dtos import (
    DecisionIdentity,
    IDENTITY_STATUS_CONFLICT,
    IDENTITY_STATUS_UNKNOWN,
)
from app_module.universe_service import UniverseService
from app_module.watchlist_analysis_service import WatchlistAnalysisService
from app_module.decision_presentation import (
    DecisionPresentationService,
    format_decision_presentation,
)
from app_module.research_session import (
    ResearchStockContextDTO,
    format_research_workflow_path,
)
from app_module.daily_market_research_bookmark import (
    DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE,
    ORIGINAL_STOCK_RANKING_BOOKMARK_SCHEMA,
    decode_daily_market_research_bookmark,
)
from app_module.daily_market_technical_universe_v4_bookmark import (
    DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SCHEMA,
    DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE,
    DailyMarketTechnicalUniverseV4Bookmark,
)
from ui_qt.workers.task_worker import TaskWorker
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.layout_helpers import (
    create_more_actions_button,
    create_scroll_area,
    ensure_visible_rows,
)
from ui_qt.widgets.table_style import apply_financial_table_style, clamp_table_column_widths
from ui_qt.widgets.technical_universe_bookmark_controls import (
    DailyMarketTechnicalUniverseV4BookmarkControls,
)
from ui_qt.widgets.personal_h20_bookmark_controls import PersonalH20BookmarkControls
from ui_qt.widgets.v5_research_summary import V5ResearchSummary


class _WatchlistRowWithGet(Protocol):
    """描述 DataFrame 列與 mapping row 共用的唯讀 get 介面。"""

    def get(self, key: str, default: object = ...) -> object: ...


def _decode_composite_envelope(
    value: object,
) -> DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1 | DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
    """依保存schema精確解碼，不開啟來源或改用最新研究。"""
    if not isinstance(value, Mapping):
        raise ValueError("composite_bookmark_mapping_required")
    schema = value.get("schema_version")
    if schema == "daily-market-technical-official-disposition-composite-view-state.v1":
        return DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1.from_dict(value)
    if schema == "daily-market-technical-official-disposition-composite-view-state.v2":
        return DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2.from_dict(value)
    raise ValueError("composite_bookmark_schema_unsupported")


def _composite_envelope_identity(
    value: DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1 | DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
) -> str:
    if isinstance(value, DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1):
        return value.envelope_identity_sha256
    return value.view_bookmark_identity_sha256


def _watchlist_row_with_get(value: object) -> _WatchlistRowWithGet | None:
    """確認列物件提供 get 後才縮窄型別，不改變來源 discriminator。"""

    getter = getattr(value, "get", None)
    if not callable(getter):
        return None
    return cast(_WatchlistRowWithGet, value)


class WatchlistView(QWidget):
    """觀察清單視圖"""
    
    # 信號：當觀察清單更新時發出
    watchlistUpdated = Signal()
    watchlistGroupChanged = Signal(str)
    # 表格模型完成載入或降級替換後發出，供唯讀 UI adapter 重新接線。
    watchlistLoaded = Signal()
    sendToBacktestRequested = Signal(dict)
    stockAnalysisRequested = Signal(str)
    stockResearchRequested = Signal(object)
    latestResearchRequested = Signal(object)
    technicalBookmarkStateReady = Signal(object)
    technicalPriceBookmarkStateReady = Signal(object)
    personalH20BookmarkStateReady = Signal(object)
    technicalOfficialBookmarkReady = Signal(object)
    technicalOfficialMaBookmarkReady = Signal(object)
    technicalOfficialRevenueBookmarkReady = Signal(object)
    technicalCompositeBookmarkReady = Signal(object)
    
    def __init__(
        self,
        watchlist_service: WatchlistService,
        config=None,
        parent=None,
        presentation_service: DecisionPresentationService | None = None,
        async_initial_load: bool = False,
    ):
        """初始化觀察清單視圖
        
        Args:
            watchlist_service: 觀察清單服務實例
            config: TWStockConfig 實例（用於初始化 UniverseService）
            parent: 父窗口
        """
        logger.info("[WatchlistView] 開始初始化...")
        super().__init__(parent)
        logger.info("[WatchlistView] 父類初始化完成")
        
        self.watchlist_service = watchlist_service
        self.config = config
        self.presentation_service = presentation_service or DecisionPresentationService()
        self.analysis_service = WatchlistAnalysisService(config) if config and hasattr(config, "output_root") else None
        self._analysis_request_id = 0
        self._analysis_worker: TaskWorker | None = None
        self._watchlist_load_generation = 0
        self._watchlist_load_worker: TaskWorker | None = None
        self._watchlist_load_workers: set[TaskWorker] = set()
        self._universe_load_generation = 0
        self._universe_load_worker: TaskWorker | None = None
        self._universe_load_workers: set[TaskWorker] = set()
        self._loaded_watchlist_group_id: str | None = None
        self._last_loaded_fingerprint: tuple[object, ...] | None = None
        self._review_source_cache: tuple[str, bytes, WatchlistReviewSnapshot] | None = None
        self._columns_fitted_for_schema: tuple[str, ...] | None = None
        self._last_applied_search_sig: tuple[object, ...] | None = None
        self._candidate_row_index: list[tuple[str, str, str, str, str, object, bool, bool]] = []
        self._candidate_row_index_key: tuple[int, int] | None = None
        self._row_hidden_cache: list[bool] = []
        self._row_hidden_cache_key: tuple[int, int] | None = None
        self._last_section_row_stats: tuple[object, ...] | None = None
        self._shutdown_started = False
        self._observation_dialog: QDialog | None = None
        self.personal_h20_bookmark_controls: PersonalH20BookmarkControls | None = None
        self._research_bookmark_restore_tokens: list[object] = []
        self._observation_review: WatchlistReviewState | None = None
        logger.info("[WatchlistView] watchlist_service 設置完成")
        
        # 初始化選股清單服務（用於回測）
        if config:
            try:
                self.universe_service = UniverseService(config)
                logger.info("[WatchlistView] universe_service 初始化成功")
            except Exception as e:
                logger.warning(f"[WatchlistView] 警告：universe_service 初始化失敗: {e}")
                self.universe_service = None
        else:
            self.universe_service = None
        
        # 數據模型
        self.stocks_model: Optional[PandasTableModel] = None
        self._watchlist_load_succeeded = False
        self._review_snapshot: WatchlistReviewSnapshot | None = None
        self._candidate_review_filter = "all"
        self._candidate_section_filter: Callable[[Any], bool] | None = None
        self._product_list_section: str | None = None
        self._active_watchlist_id: str = "default"
        self._known_watchlist_ids = {"default"}
        self._watchlist_groups_readable = True
        
        logger.info("[WatchlistView] 開始設置 UI...")
        self._setup_ui()
        logger.info("[WatchlistView] UI 設置完成")
        
        # 初始化觀察清單；MainWindow 使用背景讀取，直接建構的舊呼叫維持同步。
        logger.info("[WatchlistView] 開始載入觀察清單...")
        if async_initial_load:
            self._start_watchlist_async_load()
        else:
            try:
                self._load_watchlist()
                logger.info("[WatchlistView] 觀察清單載入成功")
            except Exception as e:
                self._watchlist_load_succeeded = False
                import traceback
                logger.error("[WatchlistView] 錯誤：初始化時載入觀察清單失敗")
                logger.error(f"[WatchlistView] 錯誤類型: {type(e).__name__}")
                logger.error(f"[WatchlistView] 錯誤訊息: {str(e)}")
                logger.error(f"[WatchlistView] 詳細堆疊追蹤:\n{traceback.format_exc()}")
                # 顯示空表格，不阻止程式啟動
                try:
                    self.stocks_model = PandasTableModel(self._empty_frame())
                    self.stocks_table.setModel(self.stocks_model)
                    if hasattr(self, "watchlist_visual_strip"):
                        self.watchlist_visual_strip.update_from_stocks([])
                    self.stats_label.setText("候選列／不同代號數未知（載入失敗）")
                    self._set_status_label("載入失敗，請檢查數據文件", level="error")
                    self._apply_candidate_search()
                    logger.error("[WatchlistView] 已顯示錯誤提示")
                except Exception as e2:
                    logger.error(f"[WatchlistView] 顯示錯誤提示時也失敗: {e2}")
        
        logger.info("[WatchlistView] 初始化完成")
    
    def _setup_ui(self):
        """設置 UI"""
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        content = QWidget()
        content.setObjectName("watchlistPageContent")
        main_layout = QVBoxLayout(content)
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(10, 10, 10, 10)
        self.page_scroll = create_scroll_area(content, object_name="watchlistPageScroll")
        outer_layout.addWidget(self.page_scroll)
        
        # 標題列與說明抽屜
        title_layout = QHBoxLayout()
        title_layout.setSpacing(8)
        title = QLabel("自選與名單")
        self.page_title = title
        title.setProperty("role", "page-title")
        title_font = QFont()
        title_font.setPointSize(19)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; padding-bottom: 4px; "
            f"border-bottom: 2px solid {MIDNIGHT_ANALYST.accent};"
        )
        title_layout.addWidget(title)
        title_layout.addStretch()
        self.page_details_toggle_btn = QToolButton()
        self.page_details_toggle_btn.setObjectName("watchlistPageDetailsToggle")
        self.page_details_toggle_btn.setText("使用說明與路徑")
        self.page_details_toggle_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.page_details_toggle_btn.setArrowType(Qt.RightArrow)
        self.page_details_toggle_btn.setProperty("variant", "ghost")
        self.page_details_toggle_btn.setCheckable(True)
        self.page_details_toggle_btn.setChecked(False)
        self.page_details_toggle_btn.toggled.connect(self._toggle_page_details_drawer)
        self.page_details_toggle_btn.hide()
        title_layout.addWidget(self.page_details_toggle_btn)
        info_btn = InfoButton("watchlist", self)
        title_layout.addWidget(info_btn)
        main_layout.addLayout(title_layout)

        self.page_details_drawer = QFrame()
        self.page_details_drawer.setObjectName("watchlistPageDetailsDrawer")
        self.page_details_drawer.setStyleSheet(
            f"QFrame#watchlistPageDetailsDrawer {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; }}"
        )
        drawer_layout = QVBoxLayout(self.page_details_drawer)
        drawer_layout.setContentsMargins(10, 8, 10, 8)
        drawer_layout.setSpacing(4)
        page_hint = QLabel(
            "研究路徑：" + format_research_workflow_path() +
            "\n左側整理候選股票；中央檢視單股快速預覽；右側保存可重用的選股清單。"
        )
        page_hint.setProperty("role", "muted")
        page_hint.setObjectName("watchlistPageHint")
        page_hint.setWordWrap(True)
        page_hint.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        drawer_layout.addWidget(page_hint)
        self.page_details_drawer.setVisible(False)
        main_layout.addWidget(self.page_details_drawer)

        storage_row = self._storage_status_layout = QHBoxLayout()
        storage_row.setSpacing(8)
        self.storage_status_label = QLabel("觀察清單儲存狀態：讀取中…")
        self.storage_status_label.setObjectName("watchlistStorageStatus")
        self.storage_status_label.setProperty("role", "status")
        self.storage_status_label.setWordWrap(True)
        storage_row.addWidget(self.storage_status_label, 1)
        self.upgrade_storage_btn = QPushButton("升級觀察清單儲存")
        self.upgrade_storage_btn.setObjectName("watchlistUpgradeStorage")
        self.upgrade_storage_btn.setProperty("variant", "secondary")
        self.upgrade_storage_btn.setAccessibleName("升級觀察清單儲存")
        self.upgrade_storage_btn.setToolTip(
            "只在你明確按下後，將原 JSON 複製並核對到獨立 SQLite，成功後切換儲存；原 JSON 保留。"
        )
        self.upgrade_storage_btn.clicked.connect(self._upgrade_watchlist_storage)
        storage_row.addWidget(self.upgrade_storage_btn)
        main_layout.addLayout(storage_row)
        self._refresh_storage_status()
        self._latest_observation_state_short = "尚未選取"
        self._preview_current_row = None
        self._preview_current_summary_result = None
        self._preview_current_error = None

        # 桌面版為「候選表 + 個股預覽 + 已保存清單」三欄分區；
        # 窄版回到上下排列，維持同一套閱讀順序。
        main_splitter = QSplitter(Qt.Horizontal)
        main_splitter.setObjectName("watchlistMainSplitter")
        main_splitter.setChildrenCollapsible(False)
        main_splitter.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.main_splitter = main_splitter
        self._watchlist_layout_mode: bool | None = None

        # ========== 左側：候選池主工作區 ==========
        candidate_panel = QGroupBox("觀察候選池")
        self.candidate_panel = candidate_panel
        candidate_panel.setObjectName("watchlistCandidatePanel")
        candidate_layout = QVBoxLayout(candidate_panel)
        candidate_layout.setSpacing(8)
        candidate_layout.setContentsMargins(12, 14, 12, 12)

        # 保留可被搜尋與輔助工具辨識的頁內標題；視覺上由外層面板標題統一呈現。
        work_title = QLabel("觀察候選池")
        work_title_font = QFont()
        work_title_font.setPointSize(11)
        work_title_font.setBold(True)
        work_title.setFont(work_title_font)
        self.work_title = work_title
        candidate_layout.addWidget(work_title)

        candidate_hint = QLabel("選取一檔股票查看摘要；雙擊或按鈕可開啟完整研究報告。")
        candidate_hint.setProperty("role", "muted")
        candidate_hint.setObjectName("watchlistCandidateHint")
        self.candidate_hint = candidate_hint
        drawer_layout.addWidget(candidate_hint)

        self.source_link_hint = QLabel(
            "「推薦來源」用來找回當時的推薦理由與後續結果，不是評分或買賣訊號。"
            "未連結時可選取股票後按「選擇原推薦來源」；來源不一致時請先核對原推薦。"
        )
        self.source_link_hint.setWordWrap(True)
        self.source_link_hint.setProperty("role", "muted")
        drawer_layout.addWidget(self.source_link_hint)

        self.watchlist_focus_summary = V5ResearchSummary("目前候選池重點")
        self.watchlist_focus_summary.setAccessibleName("候選池日常摘要")
        self.watchlist_focus_summary.setToolTip(
            "先看候選池狀態、來源可追溯性與下一步；完整研究內容由進階入口開啟。"
        )
        drawer_layout.addWidget(self.watchlist_focus_summary)

        # 操作區留在候選池內，讓使用者不必在三個區塊間來回尋找。
        watchlist_ops_group = QGroupBox("候選池操作")
        watchlist_ops_group.setObjectName("watchlistOpsGroup")
        watchlist_ops_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.watchlist_ops_group = watchlist_ops_group
        watchlist_ops_layout = QHBoxLayout(watchlist_ops_group)
        self.watchlist_ops_layout = watchlist_ops_layout
        watchlist_ops_layout.setSpacing(8)
        watchlist_ops_layout.setContentsMargins(8, 8, 8, 8)

        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setProperty("variant", "secondary")
        self.refresh_btn.setMinimumHeight(30)
        self.refresh_btn.clicked.connect(self._load_watchlist)
        watchlist_ops_layout.addWidget(self.refresh_btn)

        self.add_btn = QPushButton("新增股票")
        self.add_btn.setProperty("variant", "secondary")
        self.add_btn.setMinimumHeight(30)
        self.add_btn.clicked.connect(self._show_add_dialog)
        watchlist_ops_layout.addWidget(self.add_btn)

        self.remove_btn = QPushButton("移除選中")
        self.remove_btn.setProperty("variant", "secondary")
        self.remove_btn.setMinimumHeight(30)
        self.remove_btn.clicked.connect(self._remove_selected)
        watchlist_ops_layout.addWidget(self.remove_btn)

        self.clear_btn = QPushButton("清空整份觀察清單")
        self.clear_btn.setProperty("variant", "danger")
        self.clear_btn.setMinimumHeight(30)
        self.clear_btn.clicked.connect(self._clear_watchlist)
        watchlist_ops_layout.addWidget(self.clear_btn)
        watchlist_ops_layout.addStretch()
        candidate_layout.addWidget(watchlist_ops_group)

        candidate_search_layout = self._candidate_search_layout = QHBoxLayout()
        candidate_search_label = self._candidate_search_label = QLabel("搜尋候選池：")
        candidate_search_label.setProperty("role", "muted")
        candidate_search_layout.addWidget(candidate_search_label)
        self.candidate_search_input = QLineEdit()
        self.candidate_search_input.setObjectName("watchlistCandidateSearch")
        self.candidate_search_input.setAccessibleName("候選池目前清單搜尋")
        self.candidate_search_input.setAccessibleDescription(
            "只搜尋目前已載入候選列的股票代號與名稱；不重讀或擴大來源。"
        )
        self.candidate_search_input.setPlaceholderText("股票代號或名稱")
        self.candidate_search_input.setClearButtonEnabled(True)
        self.candidate_search_input.textChanged.connect(
            self._apply_candidate_search
        )
        candidate_search_layout.addWidget(self.candidate_search_input, stretch=1)
        candidate_layout.addLayout(candidate_search_layout)
        self.candidate_search_summary = QLabel("尚未載入；符合筆數未知。")
        self.candidate_search_summary.setObjectName("watchlistCandidateSearchSummary")
        self.candidate_search_summary.setProperty("role", "caption")
        self.candidate_search_summary.setAccessibleName("候選池搜尋結果")
        self.candidate_search_summary.setWordWrap(True)
        self.candidate_counts_label = QLabel("", candidate_panel)
        self.candidate_counts_label.setObjectName("watchlistCandidateCounts")
        self.candidate_counts_label.setProperty("role", "caption")
        self.candidate_counts_label.setWordWrap(False)
        self.candidate_counts_label.hide()
        self._candidate_counts: tuple[int, int] | None = None
        candidate_meta_row = QHBoxLayout()
        candidate_meta_row.setContentsMargins(2, 0, 2, 0)
        candidate_meta_row.setSpacing(10)
        candidate_meta_row.addWidget(self.candidate_search_summary, stretch=1)
        candidate_meta_row.addWidget(self.candidate_counts_label, stretch=0)
        candidate_layout.addLayout(candidate_meta_row)

        from ui_qt.widgets.portfolio_visual_strip import WatchlistVisualStrip
        self.watchlist_visual_strip = WatchlistVisualStrip(
            candidate_panel, db_path=getattr(self.config, "db_file", None),
        )
        candidate_layout.addWidget(self.watchlist_visual_strip)

        # 表格是候選池的主內容，讓它取得左側大部分可用高度。
        self.stocks_table = QTableView()
        apply_financial_table_style(self.stocks_table)
        self.stocks_table.setSelectionBehavior(QTableView.SelectRows)
        self.stocks_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.stocks_table.setSortingEnabled(True)
        self.stocks_table.setMinimumHeight(90)
        self.stocks_table.horizontalHeader().setStretchLastSection(True)
        self.stocks_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.stocks_table.setFocusPolicy(Qt.StrongFocus)
        self.stocks_table.setTabKeyNavigation(True)
        self.stocks_table.setAlternatingRowColors(True)
        self.stocks_table.setAccessibleName("觀察候選池股票表")
        self.stocks_table.setAccessibleDescription(
            "唯讀候選池；可用方向鍵選列，選取後查看研究／等待狀態與來源詳情。"
        )
        self.stocks_table.verticalHeader().setDefaultSectionSize(28)
        self.stocks_table.verticalHeader().setMinimumSectionSize(28)
        ensure_visible_rows(self.stocks_table, 5)

        # 右鍵選單
        self.stocks_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.stocks_table.customContextMenuRequested.connect(self._show_context_menu)

        review_distribution_group = QGroupBox("個人查看狀態分布（非研究評分）")
        review_distribution_group.setObjectName("watchlistReviewDistribution")
        self.review_distribution_group = review_distribution_group
        review_distribution_group.setToolTip(
            "依候選列統計私人查看狀態；不代表研究評分或買賣訊號。"
        )
        review_distribution_layout = QVBoxLayout(review_distribution_group)
        review_distribution_layout.setContentsMargins(8, 6, 8, 6)
        review_distribution_layout.setSpacing(3)
        self.review_distribution_status = QLabel("尚未載入查看狀態。")
        self.review_distribution_status.setObjectName("watchlistReviewDistributionStatus")
        self.review_distribution_status.setProperty("role", "status")
        self.review_distribution_status.setWordWrap(True)
        review_distribution_layout.addWidget(self.review_distribution_status)
        review_filter_hint_row = QHBoxLayout()
        review_filter_hint_row.setContentsMargins(0, 0, 0, 0)
        review_filter_hint_row.setSpacing(6)
        self.review_distribution_filter_hint = QLabel("點選狀態篩選：目前顯示全部")
        self.review_distribution_filter_hint.setObjectName("watchlistReviewFilterHint")
        self.review_distribution_filter_hint.setProperty("role", "muted")
        self.review_distribution_filter_hint.setWordWrap(True)
        review_filter_hint_row.addWidget(self.review_distribution_filter_hint, 1)
        self.clear_review_filter_btn = QPushButton("清除篩選")
        self.clear_review_filter_btn.setObjectName("watchlistClearReviewFilterBtn")
        self.clear_review_filter_btn.setProperty("variant", "ghost")
        self.clear_review_filter_btn.setAccessibleName("清除查看狀態篩選")
        self.clear_review_filter_btn.setEnabled(False)
        self.clear_review_filter_btn.setVisible(False)
        self.clear_review_filter_btn.clicked.connect(
            lambda: self._set_candidate_review_filter("all")
        )
        review_filter_hint_row.addWidget(self.clear_review_filter_btn)
        review_distribution_layout.addLayout(review_filter_hint_row)
        self.review_distribution_rows_layout = QGridLayout()
        self.review_distribution_rows_layout.setSpacing(2)
        self.review_distribution_counts: dict[str, QLabel] = {}
        self.review_distribution_bars: dict[str, QProgressBar] = {}
        self.review_filter_buttons: dict[str, QToolButton] = {}
        review_states = (
            ("pending", "待查看"),
            ("confirmed", "已確認查看"),
            ("deferred", "稍後查看"),
            ("unknown", "未知／不可核對"),
        )
        for index, (state, label_text) in enumerate(review_states):
            row_layout = QHBoxLayout()
            label = QToolButton()
            label.setText(label_text)
            label.setObjectName(f"watchlistReviewDistributionLabel_{state}")
            label.setCheckable(True)
            label.setEnabled(False)
            label.setCursor(Qt.PointingHandCursor)
            label.setToolTip(f"點選以篩選「{label_text}」的候選列；再點一次恢復全部。")
            state_color = {
                "pending": MIDNIGHT_ANALYST.accent,
                "confirmed": MIDNIGHT_ANALYST.status_success,
                "deferred": MIDNIGHT_ANALYST.status_info,
                "unknown": MIDNIGHT_ANALYST.status_warning,
            }.get(state, MIDNIGHT_ANALYST.accent)
            label.setStyleSheet(
                f"QToolButton {{ border-radius: 4px; padding: 2px 6px; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; }} "
                f"QToolButton:hover {{ border-color: {state_color}; }} "
                f"QToolButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; "
                f"color: {state_color}; border: 1px solid {state_color}; font-weight: 700; }}"
            )
            label.clicked.connect(
                lambda checked, key=state: self._set_candidate_review_filter(key if checked else "all")
            )
            self.review_filter_buttons[state] = label
            row_layout.addWidget(label)
            count_label = QLabel("—")
            count_label.setObjectName(f"watchlistReviewDistributionCount_{state}")
            count_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            row_layout.addWidget(count_label)
            bar = QProgressBar()
            bar.setObjectName(f"watchlistReviewDistributionBar_{state}")
            bar.setAccessibleName(f"{label_text}候選列數")
            bar.setTextVisible(False)
            bar.setRange(0, 1)
            bar.setValue(0)
            bar.setMaximumHeight(12)
            bar.setVisible(False)
            bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; "
                f"border-radius: 3px; background: {MIDNIGHT_ANALYST.surface_2}; }} "
                f"QProgressBar::chunk {{ background: {state_color}; border-radius: 2px; }}"
            )
            row_layout.addWidget(bar, 1)
            self.review_distribution_rows_layout.addLayout(
                row_layout, index // 2, index % 2
            )
            self.review_distribution_counts[state] = count_label
            self.review_distribution_bars[state] = bar
        review_distribution_layout.addLayout(self.review_distribution_rows_layout)
        self.stocks_table.setMinimumHeight(210)
        self.stocks_table.setStyleSheet(
            f"QTableView {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"alternate-background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; "
            f"gridline-color: {MIDNIGHT_ANALYST.border_subtle}; "
            f"selection-background-color: rgba(56, 189, 248, 0.22); "
            f"selection-color: {MIDNIGHT_ANALYST.text_primary}; }} "
            f"QHeaderView::section {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 600; "
            f"border: none; border-bottom: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"padding: 5px 8px; }}"
        )
        candidate_layout.addWidget(self.stocks_table, stretch=1)
        candidate_layout.addWidget(review_distribution_group)
        self.stocks_table.doubleClicked.connect(self._open_stock_analysis)

        # 研究摘要明確標示，不再讓 QTextEdit 看起來像不明原因的第三個區塊。
        analysis_group = QGroupBox("個股研究摘要")
        analysis_group.setObjectName("watchlistResearchSummary")
        analysis_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.analysis_group = analysis_group
        self.analysis_group.setVisible(False)
        analysis_layout = QVBoxLayout(analysis_group)
        analysis_layout.setSpacing(6)
        analysis_layout.setContentsMargins(8, 10, 8, 8)
        analysis_header_layout = QHBoxLayout()
        analysis_hint = QLabel("只讀取已保存的推薦證據，不重新計算。")
        analysis_hint.setProperty("role", "muted")
        self.analysis_hint = analysis_hint
        analysis_header_layout.addWidget(analysis_hint)
        analysis_header_layout.addStretch()

        self.stock_analysis_btn = QPushButton("查看選中個股研究報告")
        self.stock_analysis_btn.setProperty("variant", "primary")
        self.stock_analysis_btn.setAccessibleName("查看選中個股研究報告")
        self.stock_analysis_btn.setToolTip(
            "選取一檔股票後開啟同一份個股研究報告；也可雙擊或從右鍵選單開啟。"
        )
        # 舊的 stockAnalysisRequested signal 保留給獨立嵌入頁與既有測試；
        # MainWindow 以 stockResearchRequested 作為唯一正式報告入口。
        self.stock_research_btn = self.stock_analysis_btn
        self.stock_analysis_btn.setEnabled(False)
        self.stock_analysis_btn.clicked.connect(self._open_stock_analysis)
        self.latest_research_btn = QPushButton("以最新來源另開研究")
        self.latest_research_btn.setProperty("variant", "secondary")
        self.latest_research_btn.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.latest_research_btn.setAccessibleName("以最新來源另開唯讀研究")
        self.latest_research_btn.setToolTip(
            "明確要求以目前最新來源另開唯讀研究；不更改已保存書籤的來源。"
        )
        self.latest_research_btn.setEnabled(False)
        self.latest_research_btn.clicked.connect(self._open_latest_source_research)
        self.choose_source_btn = QPushButton("選擇原推薦來源")
        self.choose_source_btn.setProperty("variant", "secondary")
        self.choose_source_btn.setAccessibleName("選擇原推薦來源")
        self.choose_source_btn.setToolTip(
            "legacy 候選沒有 exact result_id 時，明確選取保存結果；不會自動套用最新結果。"
        )
        self.choose_source_btn.setVisible(False)
        self.choose_source_btn.clicked.connect(self._choose_recommendation_source)
        self.restore_research_bookmark_btn = QPushButton("還原剛移除的研究書籤")
        self.restore_research_bookmark_btn.setProperty("variant", "ghost")
        self.restore_research_bookmark_btn.setEnabled(False)
        self.restore_research_bookmark_btn.setVisible(False)
        self.restore_research_bookmark_btn.clicked.connect(
            self._restore_last_research_bookmark
        )
        analysis_layout.addLayout(analysis_header_layout)

        self.analysis_context_label = QLabel(
            "狀態：尚未選取｜決策日：未知｜資料日：未知｜來源：未知"
        )
        self.analysis_context_label.setProperty("role", "status")
        self.analysis_context_label.setWordWrap(True)
        self.analysis_context_label.setAccessibleName("觀察清單研究狀態")
        analysis_layout.addWidget(self.analysis_context_label)

        self.analysis_text = QTextEdit()
        self.analysis_text.setObjectName("watchlistAnalysisText")
        self.analysis_text.setReadOnly(True)
        self.analysis_text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.analysis_text.setMinimumHeight(96)
        self.analysis_text.setPlaceholderText("選取一檔股票，查看共用呈現契約與已保存的推薦理由。")
        analysis_layout.addWidget(self.analysis_text)
        candidate_layout.addWidget(analysis_group)

        # 主要下一步與保存動作集中在候選池底部，並與資料區保持明確界線。
        next_actions_group = QGroupBox("下一步")
        next_actions_group.setObjectName("watchlistNextActions")
        next_actions_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.next_actions_group = next_actions_group
        next_actions_layout = QVBoxLayout(next_actions_group)
        next_actions_layout.setSpacing(4)
        next_actions_layout.setContentsMargins(8, 8, 8, 8)
        research_actions_layout = QHBoxLayout()
        self.research_actions_layout = research_actions_layout
        research_actions_layout.setSpacing(8)
        research_actions_layout.addWidget(self.stock_analysis_btn)
        research_actions_layout.addWidget(self.latest_research_btn)
        research_actions_layout.addWidget(self.choose_source_btn)
        research_actions_layout.addWidget(self.restore_research_bookmark_btn)
        research_actions_layout.addStretch()
        batch_actions_layout = QHBoxLayout()
        self.batch_actions_layout = batch_actions_layout
        batch_actions_layout.setSpacing(8)

        self.send_to_research_lab_btn = QPushButton("整份觀察清單送批次回測")
        self.send_to_research_lab_btn.setProperty("variant", "secondary")
        self.send_to_research_lab_btn.setEnabled(False)
        self.send_to_research_lab_btn.setToolTip("候選池目前沒有股票，加入股票後即可送 Research Lab 批次回測。")
        self.send_to_research_lab_btn.clicked.connect(self._send_to_research_lab)
        batch_actions_layout.addWidget(self.send_to_research_lab_btn)

        self.save_to_universe_btn = QPushButton("整份觀察清單保存為選股清單")
        self.save_to_universe_btn.setProperty("variant", "secondary")
        self.save_to_universe_btn.setToolTip("保存整份觀察清單的股票代碼，包括其他分頁及篩選隱藏的列；不保存研究來源。")
        self.save_to_universe_btn.clicked.connect(self._save_watchlist_to_universe)
        batch_actions_layout.addWidget(self.save_to_universe_btn)
        batch_actions_layout.addStretch()
        self.batch_scope_label = QLabel("處理範圍：尚未載入觀察清單。")
        self.batch_scope_label.setObjectName("watchlistBatchScopeLabel")
        self.batch_scope_label.setProperty("role", "muted")
        self.batch_scope_label.setWordWrap(True)
        secondary_actions_layout = QHBoxLayout()
        self.secondary_actions_layout = secondary_actions_layout
        secondary_actions_layout.setSpacing(8)
        self.toggle_advanced_research_btn = QPushButton("顯示進階研究")
        self.toggle_advanced_research_btn.setProperty("variant", "ghost")
        self.toggle_advanced_research_btn.setAccessibleName("顯示候選池進階研究")
        self.toggle_advanced_research_btn.setToolTip(
            "展開已保存分析、完整共用證據與原推薦來源選擇；不會重新評分。"
        )
        self.toggle_advanced_research_btn.setCheckable(True)
        self.toggle_advanced_research_btn.toggled.connect(
            self._toggle_advanced_research
        )
        secondary_actions_layout.addWidget(self.toggle_advanced_research_btn)
        secondary_actions_layout.addStretch()
        next_actions_layout.addLayout(research_actions_layout)
        next_actions_layout.addLayout(batch_actions_layout)
        next_actions_layout.addWidget(self.batch_scope_label)
        next_actions_layout.addLayout(secondary_actions_layout)

        technical_bookmark_group = QGroupBox("完整母體技術研究收藏")
        technical_bookmark_group.setObjectName("watchlistTechnicalUniverseBookmarks")
        technical_bookmark_layout = QVBoxLayout(technical_bookmark_group)
        technical_bookmark_layout.setContentsMargins(8, 6, 8, 8)
        self.technical_bookmark_controls = DailyMarketTechnicalUniverseV4BookmarkControls(
            self.watchlist_service,
            parent=technical_bookmark_group,
        )
        self.technical_bookmark_controls.stateReady.connect(
            self.technicalBookmarkStateReady.emit
        )
        technical_bookmark_layout.addWidget(self.technical_bookmark_controls)
        next_actions_layout.addWidget(technical_bookmark_group)
        price_bookmark_group = QGroupBox("原價格條件研究收藏")
        price_bookmark_group.setObjectName("watchlistTechnicalPriceBookmarks")
        price_bookmark_layout = QVBoxLayout(price_bookmark_group)
        self.price_bookmark_controls = DailyMarketTechnicalPriceBookmarkControlsV1(
            self.watchlist_service, parent=price_bookmark_group,
        )
        self.price_bookmark_controls.stateReady.connect(self.technicalPriceBookmarkStateReady.emit)
        price_bookmark_layout.addWidget(self.price_bookmark_controls)
        next_actions_layout.addWidget(price_bookmark_group)
        self.personal_h20_bookmark_group = QGroupBox("個人 H20 原保存研究收藏")
        self.personal_h20_bookmark_group.setObjectName("watchlistPersonalH20Bookmarks")
        self._personal_h20_bookmark_layout = QVBoxLayout(self.personal_h20_bookmark_group)
        self._personal_h20_bookmark_hint = QLabel("尚未指定個人研究設定。")
        self._personal_h20_bookmark_hint.setWordWrap(True)
        self._personal_h20_bookmark_layout.addWidget(self._personal_h20_bookmark_hint)
        next_actions_layout.addWidget(self.personal_h20_bookmark_group)
        self.bookmarks_more_button = create_more_actions_button(
            targets=[
                technical_bookmark_group,
                price_bookmark_group,
                self.personal_h20_bookmark_group,
            ],
            expanded=False,
            tooltip_collapsed="展開技術、價格與個人 H20 研究收藏",
            tooltip_expanded="收合技術、價格與個人 H20 研究收藏",
            accessible_name="研究收藏更多區塊",
        )
        self.bookmarks_more_button.setObjectName("watchlistBookmarksMore")
        secondary_actions_layout.insertWidget(
            secondary_actions_layout.count() - 1,
            self.bookmarks_more_button,
        )
        candidate_layout.addWidget(next_actions_group)

        observation_group = QGroupBox("收藏理由與查看狀態")
        observation_layout = QVBoxLayout(observation_group)
        self.observation_reason_label = QLabel("收藏理由：尚未選取")
        self.observation_reason_label.setTextFormat(Qt.PlainText)
        self.observation_reason_label.setWordWrap(True)
        self.observation_change_label = QLabel("較前變化：未知；沒有同源比較資料。")
        self.observation_change_label.setTextFormat(Qt.PlainText)
        self.observation_change_label.setWordWrap(True)
        self.observation_state_label = QLabel("查看狀態：尚未選取；私人理由與狀態不改研究證據。")
        self.observation_state_label.setWordWrap(True)
        observation_layout.addWidget(self.observation_reason_label)
        observation_layout.addWidget(self.observation_change_label)
        observation_layout.addWidget(self.observation_state_label)
        observation_actions = QGridLayout()
        self.pending_observation_button = QPushButton("待查看")
        self.pending_observation_button.setObjectName("watchlistPendingObservationButton")
        self.confirm_observation_button = QPushButton("已確認查看")
        self.later_observation_button = QPushButton("稍後查看")
        self.edit_observation_reason_button = QPushButton("編輯收藏理由")
        state_btn_colors = {
            self.pending_observation_button: MIDNIGHT_ANALYST.accent,
            self.confirm_observation_button: MIDNIGHT_ANALYST.status_success,
            self.later_observation_button: MIDNIGHT_ANALYST.status_info,
        }
        for state_btn, btn_color in state_btn_colors.items():
            state_btn.setCheckable(True)
            state_btn.setStyleSheet(
                f"QPushButton {{ border-radius: 5px; padding: 4px 10px; }} "
                f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; "
                f"color: {btn_color}; border: 1px solid {btn_color}; font-weight: 700; }}"
            )
        self.edit_observation_reason_button.clicked.connect(self._edit_observation_reason)
        self.pending_observation_button.clicked.connect(lambda: self._set_observation_state("pending"))
        self.confirm_observation_button.clicked.connect(lambda: self._set_observation_state("confirmed"))
        self.later_observation_button.clicked.connect(lambda: self._set_observation_state("deferred"))
        self._observation_buttons = (
            self.pending_observation_button,
            self.confirm_observation_button,
            self.later_observation_button,
            self.edit_observation_reason_button,
        )
        for index, button in enumerate(self._observation_buttons):
            button.setEnabled(False)
            observation_actions.addWidget(button, index // 2, index % 2)
        observation_layout.addLayout(observation_actions)
        self.observation_group = observation_group
        candidate_layout.addWidget(observation_group)

        # 候選列與不同代號數量和更新狀態分開呈現。
        candidate_status_layout = QHBoxLayout()
        self.candidate_status_layout = candidate_status_layout
        self.stats_label = QLabel("候選列／不同代號數尚未讀取")
        self.stats_label.setObjectName("watchlistStats")
        self.stats_label.setProperty("role", "summary")
        candidate_status_layout.addWidget(self.stats_label)

        self.status_label = QLabel("尚未載入")
        self.status_label.setObjectName("watchlistStatus")
        self.status_label.setProperty("role", "status")
        self.status_label.setWordWrap(True)
        candidate_status_layout.addWidget(self.status_label, stretch=1)
        self._set_status_label("尚未載入", level="info")
        candidate_layout.insertLayout(
            candidate_layout.indexOf(self.stocks_table),
            candidate_status_layout,
        )

        main_splitter.addWidget(candidate_panel)

        # ========== 中央：選中個股快速預覽（Mockup 6） ==========
        self.selected_stock_preview_card = self._build_selected_stock_preview_card()
        main_splitter.addWidget(self.selected_stock_preview_card)

        # ========== 右側：已保存選股清單 ==========
        # 右側只處理保存後的清單，不再混入候選池的新增／移除操作。
        universe_group = QGroupBox("已保存選股清單")
        self.saved_codes_panel = universe_group
        universe_group.setObjectName("watchlistUniversePanel")
        universe_layout = QVBoxLayout(universe_group)
        universe_layout.setSpacing(8)
        universe_layout.setContentsMargins(12, 14, 12, 12)

        universe_hint = QLabel("選取清單查看股票；可載入回候選池或管理清單內容。")
        universe_hint.setProperty("role", "muted")
        universe_hint.setObjectName("watchlistUniverseHint")
        self.universe_hint = universe_hint
        universe_layout.addWidget(universe_hint)

        list_header_layout = QHBoxLayout()
        list_header = QLabel("已保存清單")
        list_header.setFont(work_title_font)
        list_header_layout.addWidget(list_header)
        list_header_layout.addStretch()
        self.refresh_universe_btn = QPushButton("刷新")
        self.refresh_universe_btn.setProperty("variant", "ghost")
        self.refresh_universe_btn.setMinimumHeight(30)
        self.refresh_universe_btn.setMaximumWidth(72)
        self.refresh_universe_btn.clicked.connect(self._refresh_universe_list)
        list_header_layout.addWidget(self.refresh_universe_btn)
        universe_layout.addLayout(list_header_layout)

        self.universe_state_label = QLabel("尚未載入保存清單。")
        self.universe_state_label.setProperty("role", "status")
        self.universe_state_label.setProperty("statusTone", "info")
        self.universe_state_label.setWordWrap(True)
        universe_layout.addWidget(self.universe_state_label)

        # 右側內部只分割「清單」與「預覽」，而不是再切一個候選池操作欄。
        management_splitter = QSplitter(Qt.Vertical)
        management_splitter.setObjectName("watchlistManagementSplitter")
        management_splitter.setChildrenCollapsible(False)
        self.management_splitter = management_splitter
        self.universe_splitter = management_splitter

        universe_list_section = QWidget()
        universe_list_section.setObjectName("watchlistUniverseListSection")
        universe_list_section_layout = QVBoxLayout(universe_list_section)
        universe_list_section_layout.setSpacing(6)
        universe_list_section_layout.setContentsMargins(0, 0, 0, 0)
        self.universe_list = QListWidget()
        self.universe_list.setObjectName("watchlistUniverseList")
        self.universe_list.setUniformItemSizes(True)
        self.universe_list.setFocusPolicy(Qt.StrongFocus)
        self.universe_list.setAccessibleName("已保存選股清單")
        self.universe_list.setAccessibleDescription(
            "可用方向鍵選取保存清單；下方預覽只讀取既有清單內容。"
        )
        self.universe_list.setMinimumHeight(100)
        self.universe_list.setWordWrap(True)
        self.universe_list.setUniformItemSizes(False)
        ensure_visible_rows(self.universe_list, 5)
        universe_list_section_layout.addWidget(self.universe_list)
        management_splitter.addWidget(universe_list_section)

        universe_preview_section = QWidget()
        universe_preview_section.setObjectName("watchlistUniversePreviewSection")
        universe_preview_section_layout = QVBoxLayout(universe_preview_section)
        universe_preview_section_layout.setSpacing(6)
        universe_preview_section_layout.setContentsMargins(0, 0, 0, 0)
        preview_label = QLabel("清單個股　單擊看行情摘要 · 雙擊開啟個股研究")
        preview_label.setProperty("role", "muted")
        preview_label.setWordWrap(True)
        universe_preview_section_layout.addWidget(preview_label)
        self.universe_preview_status = QLabel("請先選取已保存的代碼清單，以預覽其中個股。")
        self.universe_preview_status.setWordWrap(True)
        universe_preview_section_layout.addWidget(self.universe_preview_status)
        self.universe_stock_list = QListWidget()
        self.universe_stock_list.setObjectName("watchlistUniverseStockList")
        self.universe_stock_list.setUniformItemSizes(True)
        self.universe_stock_list.setFocusPolicy(Qt.StrongFocus)
        self.universe_stock_list.setAccessibleName("已保存清單個股預覽")
        self.universe_stock_list.setAccessibleDescription(
            "按一下或用方向鍵選取，在清單上方查看行情摘要；雙擊開啟個股研究。"
        )
        self.universe_stock_list.setMinimumHeight(100)
        self.universe_stock_list.setWordWrap(True)
        self.universe_stock_list.setUniformItemSizes(False)
        ensure_visible_rows(self.universe_stock_list, 5)
        universe_preview_section_layout.addWidget(self.universe_stock_list)
        management_splitter.addWidget(universe_preview_section)
        management_splitter.setStretchFactor(0, 2)
        management_splitter.setStretchFactor(1, 3)
        management_splitter.setSizes([220, 300])
        universe_layout.addWidget(management_splitter, stretch=1)

        self.universe_list.itemSelectionChanged.connect(self._preview_universe_stocks)
        self.universe_stock_list.currentItemChanged.connect(self._select_universe_stock)
        self.universe_stock_list.itemDoubleClicked.connect(self._open_universe_stock_analysis)

        # 右側底部是同一組清單動作，採兩列緊湊排列以避免在 1280x720 裁切按鈕。
        universe_action_vbox = QVBoxLayout()
        universe_action_vbox.setSpacing(6)
        self.load_to_watchlist_btn = QPushButton("載入到候選池")
        self.load_to_watchlist_btn.setProperty("variant", "secondary")
        self.load_to_watchlist_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.load_to_watchlist_btn.clicked.connect(self._load_universe_to_watchlist)
        universe_action_vbox.addWidget(self.load_to_watchlist_btn)

        universe_crud_layout = QHBoxLayout()
        universe_crud_layout.setSpacing(6)
        self.create_universe_btn = QPushButton("新增")
        self.create_universe_btn.setProperty("variant", "secondary")
        self.create_universe_btn.clicked.connect(self._create_universe)
        universe_crud_layout.addWidget(self.create_universe_btn)

        self.edit_universe_btn = QPushButton("編輯")
        self.edit_universe_btn.setProperty("variant", "secondary")
        self.edit_universe_btn.clicked.connect(self._edit_universe)
        universe_crud_layout.addWidget(self.edit_universe_btn)

        self.delete_universe_btn = QPushButton("刪除")
        self.delete_universe_btn.setProperty("variant", "danger")
        self.delete_universe_btn.clicked.connect(self._delete_universe)
        universe_crud_layout.addWidget(self.delete_universe_btn)
        universe_action_vbox.addLayout(universe_crud_layout)
        universe_layout.addLayout(universe_action_vbox)

        if self.universe_service:
            self._refresh_universe_list()
        else:
            unavailable_hint = QLabel("選股清單服務未初始化。")
            unavailable_hint.setProperty("role", "hint")
            universe_layout.addWidget(unavailable_hint)
            for control in (
                self.refresh_universe_btn,
                self.universe_list,
                self.universe_stock_list,
                self.load_to_watchlist_btn,
                self.create_universe_btn,
                self.edit_universe_btn,
                self.delete_universe_btn,
            ):
                control.setEnabled(False)

        main_splitter.addWidget(universe_group)

        # 左側是候選池主工作區，中央是個股快速預覽，右側是已保存選股清單。
        main_splitter.setStretchFactor(0, 5)
        main_splitter.setStretchFactor(1, 3)
        main_splitter.setStretchFactor(2, 2)
        main_splitter.setSizes([640, 340, 260])

        self.group_sidebar = QFrame()
        self.group_sidebar.setObjectName("watchlistGroupSidebar")
        self.group_sidebar.setFixedWidth(176)
        self.group_sidebar.setStyleSheet(
            f"QFrame#watchlistGroupSidebar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        group_sidebar_layout = QVBoxLayout(self.group_sidebar)
        group_sidebar_layout.setContentsMargins(8, 8, 8, 8)
        group_sidebar_layout.setSpacing(6)
        group_sidebar_title = QLabel("自選清單組別", self.group_sidebar)
        group_sidebar_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; font-size: 9.5pt;"
        )
        group_sidebar_layout.addWidget(group_sidebar_title)
        group_sidebar_hint = QLabel("最多 5 組・純自選每組 50 檔", self.group_sidebar)
        group_sidebar_hint.setWordWrap(True)
        group_sidebar_hint.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;"
        )
        group_sidebar_layout.addWidget(group_sidebar_hint)
        self.group_list_widget = QListWidget(self.group_sidebar)
        self.group_list_widget.setObjectName("watchlistGroupList")
        self.group_list_widget.setAccessibleName("自選清單組別列表")
        self.group_list_widget.setStyleSheet(
            f"QListWidget#watchlistGroupList::item:selected {{"
            f" color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.table_selected}; }}"
        )
        self.group_list_widget.setMaximumHeight(180)
        self.group_list_widget.currentRowChanged.connect(self._on_group_sidebar_changed)
        group_sidebar_layout.addWidget(self.group_list_widget)
        group_btn_row = QHBoxLayout()
        group_btn_row.setSpacing(4)
        self.sidebar_add_group_btn = QPushButton("+ 新建", self.group_sidebar)
        self.sidebar_add_group_btn.setStyleSheet("padding: 3px 6px; min-height: 24px; font-size: 8.5pt;")
        self.sidebar_add_group_btn.clicked.connect(self._create_watchlist_group)
        group_btn_row.addWidget(self.sidebar_add_group_btn, 1)
        self.sidebar_delete_group_btn = QPushButton("刪除", self.group_sidebar)
        self.sidebar_delete_group_btn.setStyleSheet("padding: 3px 6px; min-height: 24px; font-size: 8.5pt;")
        self.sidebar_delete_group_btn.clicked.connect(self._delete_watchlist_group)
        group_btn_row.addWidget(self.sidebar_delete_group_btn, 1)
        group_sidebar_layout.addLayout(group_btn_row)
        group_sidebar_layout.addStretch(1)
        self.group_sidebar.hide()

        self._body_container = QWidget()
        self._body_container.setObjectName("watchlistBodyContainer")
        body_row = QHBoxLayout(self._body_container)
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(8)
        body_row.addWidget(self.group_sidebar)
        body_row.addWidget(main_splitter, 1)
        main_layout.addWidget(self._body_container)
        self._apply_responsive_layout()

    def _toggle_page_details_drawer(self, expanded: bool) -> None:
        """切換使用說明與研究路徑折疊抽屜。"""
        is_open = bool(expanded)
        self.page_details_drawer.setVisible(is_open)
        self.page_details_toggle_btn.setArrowType(Qt.DownArrow if is_open else Qt.RightArrow)

    @staticmethod
    def _three_pane_sizes(total: int, *, vertical: bool) -> list[int]:
        """計算候選池／個股預覽／保存清單三欄分配尺寸。"""
        if vertical:
            h = max(total, 720)
            h1 = max(210, int(h * 0.28))
            h2 = max(220, int(h * 0.28))
            h0 = max(320, h - h1 - h2)
            return [h0, h1, h2]
        w = max(total, 1140)
        w1 = max(280, min(350, int(w * 0.28)))
        w2 = max(220, min(290, int(w * 0.22)))
        w0 = max(460, w - w1 - w2)
        return [w0, w1, w2]

    def _build_selected_stock_preview_card(self) -> QFrame:
        """建立 Mockup 6 右側個股快速預覽卡片（全誠實狀態，不虛構即時走勢或指標）。"""
        card = QFrame()
        card.setObjectName("watchlistSelectedStockPreviewCard")
        card.setMinimumWidth(260)
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        card.setStyleSheet(
            f"QFrame#watchlistSelectedStockPreviewCard {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # Header: eyebrow + source badge + title + meta
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        eyebrow = QLabel("個股快速預覽")
        eyebrow.setObjectName("watchlistPreviewEyebrow")
        eyebrow.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.accent}; font-size: 11px; font-weight: 700;"
        )
        top_row.addWidget(eyebrow)
        top_row.addStretch()
        self.preview_source_badge = QLabel("未選取")
        self.preview_source_badge.setObjectName("watchlistPreviewSourceBadge")
        self.preview_source_badge.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 4px; "
            f"padding: 2px 8px; font-size: 11px; font-weight: 600;"
        )
        top_row.addWidget(self.preview_source_badge)
        layout.addLayout(top_row)

        self.preview_stock_title = QLabel("尚未選取個股")
        self.preview_stock_title.setObjectName("watchlistPreviewStockTitle")
        self.preview_stock_title.setWordWrap(True)
        self.preview_stock_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 17px; font-weight: 700;"
        )
        layout.addWidget(self.preview_stock_title)

        self.preview_stock_meta = QLabel("點選左側候選列，即可預覽保存來源、查看狀態與研究入口。")
        self.preview_stock_meta.setObjectName("watchlistPreviewStockMeta")
        self.preview_stock_meta.setWordWrap(True)
        self.preview_stock_meta.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
        )
        layout.addWidget(self.preview_stock_meta)

        # 當前行情和原研究保存快照分開顯示，避免把最新價格當成當時依據。
        self.current_stock_preview = None
        self._current_stock_preview_code = ""
        if self.config is not None and getattr(self.config, "db_file", None):
            from ui_qt.widgets.research_digest import StockPreview

            self.current_stock_preview = StockPreview(self.config, card)
            self.current_stock_preview.setObjectName("watchlistCurrentStockPreview")
            layout.addWidget(self.current_stock_preview)

        # 原研究保存的價格與日期保留在自己的區塊。
        quote_frame = QFrame()
        quote_frame.setObjectName("watchlistPreviewQuoteFrame")
        quote_frame.setStyleSheet(
            f"QFrame#watchlistPreviewQuoteFrame {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 8px; }}"
        )
        quote_layout = QVBoxLayout(quote_frame)
        quote_layout.setContentsMargins(12, 10, 12, 10)
        quote_layout.setSpacing(6)

        self.preview_price_label = QLabel("保存時收盤：尚未選取")
        self.preview_price_label.setObjectName("watchlistPreviewPrice")
        self.preview_price_label.setWordWrap(True)
        self.preview_price_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 18px; font-weight: 700;"
        )
        quote_layout.addWidget(self.preview_price_label)

        self.preview_change_label = QLabel("漲跌幅：未知（候選池不預載日線報價，非 0）")
        self.preview_change_label.setObjectName("watchlistPreviewChange")
        self.preview_change_label.setWordWrap(True)
        self.preview_change_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
        )
        quote_layout.addWidget(self.preview_change_label)

        self.preview_date_label = QLabel("行情資料日：未知｜決策日：未知")
        self.preview_date_label.setObjectName("watchlistPreviewDate")
        self.preview_date_label.setWordWrap(True)
        self.preview_date_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 11px;"
        )
        quote_layout.addWidget(self.preview_date_label)

        self.preview_chart_notice = QLabel(
            "本區顯示研究保存時的行情與日期。缺值標為未知，不虛構價格或走勢。"
            + ("上方目前行情依各自資料日顯示。" if self.current_stock_preview is not None else "")
        )
        self.preview_chart_notice.setObjectName("watchlistPreviewChartNotice")
        self.preview_chart_notice.setWordWrap(True)
        self.preview_chart_notice.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_3}; color: {MIDNIGHT_ANALYST.text_muted}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; "
            f"padding: 8px 10px; font-size: 11px;"
        )
        quote_layout.addWidget(self.preview_chart_notice)
        layout.addWidget(quote_frame)

        # Metadata Facts Grid (2 columns)
        facts_frame = QFrame()
        facts_frame.setObjectName("watchlistPreviewFactsFrame")
        facts_frame.setStyleSheet(
            f"QFrame#watchlistPreviewFactsFrame {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 8px; }}"
        )
        facts_grid = QGridLayout(facts_frame)
        facts_grid.setContentsMargins(12, 10, 12, 10)
        facts_grid.setHorizontalSpacing(10)
        facts_grid.setVerticalSpacing(6)

        def _make_fact(row_idx: int, col_idx: int, label_txt: str) -> QLabel:
            box = QVBoxLayout()
            box.setSpacing(1)
            k_lbl = QLabel(label_txt)
            k_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 11px;")
            v_lbl = QLabel("—")
            v_lbl.setWordWrap(True)
            v_lbl.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 12px; font-weight: 600;"
            )
            box.addWidget(k_lbl)
            box.addWidget(v_lbl)
            facts_grid.addLayout(box, row_idx, col_idx)
            return v_lbl

        self.preview_fact_source = _make_fact(0, 0, "名單來源")
        self.preview_fact_added = _make_fact(0, 1, "加入時間")
        self.preview_fact_review = _make_fact(1, 0, "查看狀態")
        self.preview_fact_result_id = _make_fact(1, 1, "保存來源鍵")
        self.preview_fact_notes = _make_fact(2, 0, "研究備註")
        self.preview_fact_saved_price = _make_fact(2, 1, "保存快照價")
        self.preview_fact_review.setText("尚未選取")
        self.preview_fact_source.setText("尚未選取")
        self.preview_fact_saved_price.setText("尚未載入（非 0）")
        layout.addWidget(facts_frame)

        self.preview_excerpt_label = QLabel(
            "選取任一候選股票後，下方按鈕可直接開啟完整個股研究報告。"
        )
        self.preview_excerpt_label.setObjectName("watchlistPreviewExcerpt")
        self.preview_excerpt_label.setWordWrap(True)
        self.preview_excerpt_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
        )
        layout.addWidget(self.preview_excerpt_label)
        layout.addStretch(1)

        self.preview_open_research_btn = QPushButton("開啟個股研究 →")
        self.preview_open_research_btn.setObjectName("watchlistPreviewOpenResearchButton")
        self.preview_open_research_btn.setProperty("variant", "primary")
        self.preview_open_research_btn.setAccessibleName("從快速預覽開啟個股研究")
        self.preview_open_research_btn.setMinimumHeight(38)
        self.preview_open_research_btn.setEnabled(False)
        self.preview_open_research_btn.clicked.connect(self._open_stock_analysis)
        layout.addWidget(self.preview_open_research_btn)
        return card

    @staticmethod
    def _clean_preview_cell(value: object) -> str:
        if value is None:
            return ""
        if isinstance(value, float) and pd.isna(value):
            return ""
        return str(value).strip()

    def _update_selected_stock_preview(
        self,
        row: object | None,
        *,
        summary_result: object | None = None,
        error_message: str | None = None,
    ) -> None:
        """依目前選取列與唯讀保存摘要同步右側個股預覽卡（不補零、不虛構行情）。"""
        self._preview_current_row = row
        preview = getattr(self, "current_stock_preview", None)
        code = (
            self._clean_preview_cell(row.get("證券代號", ""))
            if row is not None and hasattr(row, "get") else ""
        )
        if preview is not None and code != self._current_stock_preview_code:
            self._current_stock_preview_code = code
            preview.set_stock(code)
        if self._candidate_section_filter is not None:
            section = getattr(self, "_product_list_section", "")
            self.selected_stock_preview_card.setVisible(
                row is not None and section in {"all", "pure_self", "candidates", "research_bookmarks"}
            )
        if summary_result is not None:
            self._preview_current_summary_result = summary_result
        if error_message is not None:
            self._preview_current_error = error_message
        if row is None or not hasattr(row, "get"):
            self.preview_source_badge.setText("未選取")
            self.preview_stock_title.setText("尚未選取個股")
            section = getattr(self, "_product_list_section", "candidates")
            target = {"pure_self": "純自選股票", "candidates": "來源候選", "research_bookmarks": "研究收藏"}.get(section, "目前清單")
            self.preview_stock_meta.setText(f"點選左側{target}，即可預覽來源、查看狀態與研究入口。")
            self.preview_price_label.setText("最新收盤：尚未選取")
            self.preview_change_label.setText("漲跌幅：未知（清單不預載日線報價，非 0）")
            self.preview_date_label.setText("行情資料日：未知｜決策日：未知")
            self.preview_fact_source.setText("尚未選取")
            self.preview_fact_added.setText("—")
            self.preview_fact_review.setText("尚未選取")
            self.preview_fact_result_id.setText("—")
            self.preview_fact_notes.setText("—")
            self.preview_fact_saved_price.setText("尚未載入（非 0）")
            self.preview_excerpt_label.setText(f"選取{target}後，下方按鈕可開啟對應研究。")
            self.preview_open_research_btn.setText("開啟個股研究 →")
            self.preview_open_research_btn.setEnabled(False)
            return

        code = self._clean_preview_cell(row.get("證券代號", ""))
        name = self._clean_preview_cell(row.get("證券名稱", ""))
        raw_source = self._clean_preview_cell(row.get("source", row.get("來源", "")))
        added_at = self._clean_preview_cell(row.get("加入時間", row.get("added_at", ""))) or "未知"
        notes_raw = self._clean_preview_cell(row.get("備註", row.get("notes", "")))
        notes_short = (notes_raw[:36] + "…") if len(notes_raw) > 36 else (notes_raw or "未提供")
        identity = self._row_decision_identity(row, code)
        decision_date = self._clean_preview_cell(getattr(identity, "decision_date", "") or row.get("decision_date", ""))

        if self._row_is_technical_universe_bookmark(row):
            source_tag = "完整母體收藏"
        elif self._row_is_composite_bookmark(row):
            source_tag = "複合研究收藏"
        elif self._row_declares_research_bookmark(row):
            source_tag = "研究書籤"
        else:
            source_tag = self._source_link_label(row)

        origin_detail = {"manual": "手動加入"}.get(raw_source, raw_source or "未知")
        self.preview_source_badge.setText(source_tag)
        self.preview_stock_title.setText(f"{code} {name}".strip() or "未命名標的")
        self.preview_stock_meta.setText(f"寫入來源：{origin_detail}｜原推薦：{self._source_link_label(row)}")
        self.preview_fact_source.setText(f"{source_tag}（{origin_detail}）" if origin_detail != source_tag else source_tag)
        self.preview_fact_added.setText(added_at)
        self.preview_fact_review.setText(self._latest_observation_state_short or "待核對")
        exact_bookmark_id = self._exact_research_bookmark_id_for_row(row)
        saved_key = (
            identity.result_id
            if identity.is_linked
            else (exact_bookmark_id or self._clean_preview_cell(row.get("source_id", "")) or "未綁定")
        )
        self.preview_fact_result_id.setText((saved_key[:24] + "…") if len(saved_key) > 24 else saved_key)
        self.preview_fact_notes.setText(notes_short)

        res = self._preview_current_summary_result
        if res is not None and str(getattr(res, "stock_code", "")).strip() == code:
            res_status = str(getattr(res, "status", "") or "")
            res_decision = (
                str(getattr(res, "decision_date", "") or getattr(res, "analysis_date", "") or decision_date or "未知").strip()
            )
            res_data_date = str(getattr(res, "data_date", "") or "未知").strip()
            close_price = getattr(res, "close_price", None)
            self.preview_date_label.setText(f"行情資料日：{res_data_date}｜保存決策日：{res_decision}")
            if res_status == "saved" and close_price not in (None, ""):
                self.preview_price_label.setText(f"保存當時收盤：{close_price}")
                self.preview_change_label.setText("即時漲跌幅：未知（上列為原推薦保存收盤，非最新行情）")
                self.preview_fact_saved_price.setText(f"{close_price}（{res_decision}）")
            else:
                self.preview_price_label.setText("最新收盤：未知")
                self.preview_change_label.setText("漲跌幅：未知（無已保存收盤參考，未載入本機日線）")
                self.preview_fact_saved_price.setText("未知（非 0）")
            msg_line = str(getattr(res, "message", "") or "").strip().splitlines()
            self.preview_excerpt_label.setText(msg_line[0] if msg_line else "已讀取保存摘要。")
        elif self._preview_current_error:
            self.preview_price_label.setText("最新收盤：未知")
            self.preview_change_label.setText("漲跌幅：未知（候選池不預載日線報價，非 0）")
            self.preview_date_label.setText(f"行情資料日：未知｜決策日：{decision_date or '未知'}")
            self.preview_fact_saved_price.setText("讀取失敗（未知）")
            self.preview_excerpt_label.setText(f"保存分析讀取失敗：{self._preview_current_error}")
        else:
            self.preview_price_label.setText("最新收盤：未知")
            self.preview_change_label.setText("漲跌幅：未知（候選池不預載日線報價，非 0）")
            self.preview_date_label.setText(f"行情資料日：未知｜決策日：{decision_date or '未知'}")
            self.preview_fact_saved_price.setText("尚未載入（非 0）")
            if self._row_is_technical_universe_bookmark(row):
                self.preview_excerpt_label.setText("完整母體五規則結果須使用左下收藏控制項沿原 query 重開。")
            elif self._row_declares_research_bookmark(row):
                self.preview_excerpt_label.setText("已保存研究書籤與固定查詢來源；可沿原條件重開。")
            else:
                self.preview_excerpt_label.setText("可開啟完整個股研究報告，載入最新本機 K 線、基本面與風險說明。")

        can_open = self.stock_analysis_btn.isEnabled()
        self.preview_open_research_btn.setEnabled(can_open)
        if self._row_is_technical_universe_bookmark(row):
            self.preview_open_research_btn.setText("請由左側母體收藏重開")
        elif self._row_is_composite_bookmark(row):
            self.preview_open_research_btn.setText(
                "依原來源重開研究 →" if can_open else "複合身份無法核驗"
            )
        else:
            self.preview_open_research_btn.setText("開啟個股研究 →")

    def _apply_responsive_layout(self) -> None:
        """依可用寬度切換三個主面板，保持候選池、個股預覽與清單可讀。"""

        if not hasattr(self, "main_splitter"):
            return

        product = self._candidate_section_filter is not None
        main_is_narrow = self.width() < (850 if product else 980)
        layout_mode = main_is_narrow
        self._watchlist_layout_mode = layout_mode

        if main_is_narrow:
            self.main_splitter.setOrientation(Qt.Vertical)
            self.main_splitter.setSizes(
                self._three_pane_sizes(self.height(), vertical=True)
            )
            self.work_title.setVisible(False)
            self.candidate_hint.setVisible(False)
            self.universe_hint.setVisible(False)
            self.analysis_hint.setVisible(False)
        else:
            self.main_splitter.setOrientation(Qt.Horizontal)
            self.main_splitter.setSizes(
                self._three_pane_sizes(self.width(), vertical=False)
            )
            # 外層 QGroupBox 已提供唯一主標題，避免桌面版重複顯示「觀察候選池」。
            self.work_title.setVisible(False)
            self.candidate_hint.setVisible(not product)
            self.universe_hint.setVisible(True)
            self.analysis_hint.setVisible(True)

        action_direction = (
            QBoxLayout.Direction.TopToBottom
            if main_is_narrow
            else QBoxLayout.Direction.LeftToRight
        )
        self.watchlist_ops_layout.setDirection(
            QBoxLayout.Direction.LeftToRight
            if product and self.width() >= 570
            else action_direction
        )
        detail_actions_direction = QBoxLayout.TopToBottom if product and self.width() < 1150 else action_direction
        self.research_actions_layout.setDirection(detail_actions_direction)
        self.batch_actions_layout.setDirection(detail_actions_direction)
        if hasattr(self, "secondary_actions_layout"):
            self.secondary_actions_layout.setDirection(action_direction)

        # 子元件的窄版尺寸先完成，再重設主分割比例，避免 Qt 依舊的 sizeHint
        # 把面板強制擠壓而造成內部內容重疊。
        if main_is_narrow:
            self.main_splitter.setSizes(
                self._three_pane_sizes(self.main_splitter.height(), vertical=True)
            )
        else:
            self.main_splitter.setSizes(
                self._three_pane_sizes(self.main_splitter.width(), vertical=False)
            )

        if hasattr(self, "management_splitter"):
            # 右側固定採上下分割：上方選清單，下方看股票預覽。
            self.management_splitter.setOrientation(Qt.Vertical)
            height = max(self.height(), 520)
            self.management_splitter.setSizes(
                [max(160, int(height * 0.38)), max(180, int(height * 0.62))]
            )

    def _toggle_advanced_research(self, expanded: bool) -> None:
        """顯示／隱藏已保存研究明細，不改變目前選取與來源 binding。"""

        self.analysis_group.setVisible(expanded)
        self.toggle_advanced_research_btn.setText(
            "隱藏進階研究" if expanded else "顯示進階研究"
        )

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._apply_responsive_layout()

    @staticmethod
    def _empty_frame() -> pd.DataFrame:
        return pd.DataFrame(
            columns=[
                "證券代號",
                "證券名稱",
                "加入時間",
                "來源",
                "推薦來源",
                "每日研究收藏",
                "備註",
                "source",
                "research_bookmark",
            ]
        )

    def _set_status_label(self, text: str, *, level: str) -> None:
        tone = level if level in {"info", "success", "warning", "error"} else "info"
        self.status_label.setProperty("statusTone", tone)
        style = self.status_label.style()
        if style is not None:
            style.unpolish(self.status_label)
            style.polish(self.status_label)
        self.status_label.setText(text)

    def _get_lightweight_row_index(
        self, model: PandasTableModel
    ) -> list[tuple[str, str, str, str, str, object, bool, bool]]:
        """依 model 列快取一次建置不可變搜尋/分區索引，避免在 GUI 執行緒呼叫 DataFrame.copy() / to_dict()。"""
        model_key = (id(model), int(getattr(model, "_mutation_epoch", 0)))
        if self._candidate_row_index_key == model_key:
            return self._candidate_row_index

        from ui_qt.views.watchlist_product_layout import WatchlistProductLayout

        row_count = model.rowCount()
        if row_count <= 0:
            self._candidate_row_index = []
            self._candidate_row_index_key = model_key
            return self._candidate_row_index

        col_reader = getattr(model, "column_values", None)
        if callable(col_reader):
            codes = col_reader("證券代號")
            names = col_reader("證券名稱")
            sources = col_reader("source")
            source_labels = col_reader("來源")
            identities = col_reader("review_source_identity")
            source_ids = col_reader("source_id")
            bookmarks = col_reader("research_bookmark")
        else:
            df = model.getDataFrame()
            codes = df["證券代號"].tolist() if "證券代號" in df.columns else []
            names = df["證券名稱"].tolist() if "證券名稱" in df.columns else []
            sources = df["source"].tolist() if "source" in df.columns else []
            source_labels = df["來源"].tolist() if "來源" in df.columns else []
            identities = df["review_source_identity"].tolist() if "review_source_identity" in df.columns else []
            source_ids = df["source_id"].tolist() if "source_id" in df.columns else []
            bookmarks = df["research_bookmark"].tolist() if "research_bookmark" in df.columns else []

        verify_fn = WatchlistProductLayout.verify_bookmark_fields
        declared_sources = {
            DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_RESEARCH_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SOURCE_V3,
            "technical_official_disposition_composite_research_bookmark",
            "technical_official_disposition_composite_research_bookmark_v2",
        }
        has_bookmarks_col = len(bookmarks) == row_count
        has_source_ids_col = len(source_ids) == row_count
        has_identities_col = len(identities) == row_count
        has_sources_col = len(sources) == row_count
        has_source_labels_col = len(source_labels) == row_count
        has_names_col = len(names) == row_count
        has_codes_col = len(codes) == row_count

        entries: list[tuple[str, str, str, str, str, object, bool, bool]] = []
        for idx in range(row_count):
            raw_code = codes[idx] if has_codes_col else ""
            code = "" if raw_code is None or (isinstance(raw_code, float) and math.isnan(raw_code)) else str(raw_code).strip()
            code_cf = code.casefold()
            raw_name = names[idx] if has_names_col else ""
            name_cf = "" if raw_name is None or (isinstance(raw_name, float) and math.isnan(raw_name)) else str(raw_name).strip().casefold()
            raw_source = sources[idx] if has_sources_col else ""
            source_str = "" if raw_source is None or (isinstance(raw_source, float) and math.isnan(raw_source)) else str(raw_source).strip()
            raw_source_label = source_labels[idx] if has_source_labels_col else ""
            source_label = "" if raw_source_label is None or (isinstance(raw_source_label, float) and math.isnan(raw_source_label)) else str(raw_source_label).strip()
            raw_identity = identities[idx] if has_identities_col else None
            identity = raw_identity if isinstance(raw_identity, WatchlistReviewSourceIdentity) else None
            raw_sid = source_ids[idx] if has_source_ids_col else ""
            source_id = "" if raw_sid is None or (isinstance(raw_sid, float) and math.isnan(raw_sid)) else str(raw_sid).strip()
            payload = bookmarks[idx] if has_bookmarks_col else None
            bm_verified = verify_fn(code, source_str, source_id, payload) if payload is not None else False
            bm_declared = bool(
                (payload is not None and self._has_research_bookmark(payload))
                or (source_str or source_label) in declared_sources
            )
            entries.append(
                (code, code_cf, name_cf, source_str, source_label, identity, bm_verified, bm_declared)
            )
        self._candidate_row_index = entries
        self._candidate_row_index_key = model_key
        return entries

    def _apply_candidate_search(self, *_args) -> None:
        """只隱藏不符合搜尋的表格列，保留來源模型及列身份。"""
        from ui_qt import perf_trace
        perf_trace.count("candidate_search_calls")
        model = self.stocks_model
        pure_list = getattr(self, "_product_list_section", "") == "pure_self"
        list_name = (
            "全部股票" if getattr(self, "_product_list_section", "") == "all"
            else "自選清單" if pure_list else "候選池"
        )
        if self._candidate_section_filter is not None:
            self.status_label.setVisible(
                not self._watchlist_load_succeeded or not self.status_label.text().startswith("已更新")
            )
        if model is None or not self._watchlist_load_succeeded:
            self._candidate_counts = None
            self._last_section_row_stats = None
            self._sync_candidate_counts()
            status = self.status_label.text() if hasattr(self, "status_label") else ""
            if "載入中" in status:
                message = f"{list_name}載入中；符合筆數未知，載入完成後顯示。"
            elif "尚未載入" in status:
                message = f"尚未載入{list_name}；符合筆數未知。"
            else:
                message = f"{list_name}不可用；符合筆數未知。"
            self.candidate_search_summary.setText(message)
            if self._candidate_section_filter is not None:
                self.stocks_table.hide()
            return

        entries = self._get_lightweight_row_index(model)
        query = self.candidate_search_input.text().strip().casefold()
        matching_count = 0
        eligible_count = 0
        eligible_codes: set[str] = set()
        review_filter = self._candidate_review_filter
        counts = dict.fromkeys(self.review_filter_buttons, 0)
        states_by_identity = {
            row.source_identity: row.review_status
            for row in self._review_snapshot.rows if row.source_identity is not None
        } if self._review_snapshot is not None else {}
        section_filter = self._candidate_section_filter
        active_section = getattr(self, "_product_list_section", None)
        use_fast_section_filter = False
        if section_filter is not None:
            from ui_qt.views.watchlist_product_layout import WatchlistProductLayout
            if getattr(section_filter, "__func__", None) is WatchlistProductLayout._candidate_row_visible:
                use_fast_section_filter = True
                layout_owner = getattr(section_filter, "__self__", None)
                if layout_owner is not None:
                    active_section = getattr(layout_owner, "_active_section", active_section)

        table = self.stocks_table
        row_count = len(entries)
        cache_key = (id(model), int(getattr(model, "_mutation_epoch", 0)))
        if self._row_hidden_cache_key != cache_key or len(self._row_hidden_cache) != row_count:
            hidden_cache = [table.isRowHidden(idx) for idx in range(row_count)]
            self._row_hidden_cache = hidden_cache
            self._row_hidden_cache_key = cache_key
        else:
            hidden_cache = self._row_hidden_cache

        typed_count = 0
        unknown_count = 0
        pure_self_count = 0
        manual_cnt = 0
        other_cnt = 0
        unmarked_cnt = 0

        updates_were_enabled = table.updatesEnabled()
        table.setUpdatesEnabled(False)
        try:
            for row_index, entry in enumerate(entries):
                code, code_cf, name_cf, source_str, source_label, identity, bm_verified, bm_declared = entry
                if bm_verified:
                    typed_count += 1
                elif bm_declared:
                    unknown_count += 1
                if not bm_verified and source_str == "manual":
                    pure_self_count += 1

                if section_filter is not None:
                    if use_fast_section_filter:
                        if active_section == "research_bookmarks":
                            in_section = bm_verified
                        elif active_section == "pure_self":
                            in_section = (not bm_verified) and (source_str == "manual")
                        elif active_section == "candidates":
                            in_section = not bm_verified
                        else:
                            in_section = True
                    else:
                        in_section = bool(
                            section_filter(
                                {
                                    "證券代號": code,
                                    "source": source_str,
                                    "來源": source_label,
                                    "research_bookmark": {"schema_version": "cached"} if bm_verified else None,
                                }
                            )
                        )
                    if not in_section:
                        if not hidden_cache[row_index]:
                            table.setRowHidden(row_index, True)
                            hidden_cache[row_index] = True
                        continue

                if source_str == "manual":
                    manual_cnt += 1
                elif source_str or source_label:
                    other_cnt += 1
                else:
                    unmarked_cnt += 1

                eligible_count += 1
                if code:
                    eligible_codes.add(code)
                state = states_by_identity.get(identity, "unknown") if identity is not None else "unknown"
                counts[state] += 1
                if query:
                    text_ok = (query in code_cf) or (query in name_cf)
                else:
                    text_ok = True
                matches = text_ok and (review_filter == "all" or state == review_filter)
                hide = not matches
                if hidden_cache[row_index] != hide:
                    table.setRowHidden(row_index, hide)
                    hidden_cache[row_index] = hide
                if matches:
                    matching_count += 1
        finally:
            table.setUpdatesEnabled(updates_were_enabled)

        self._last_section_row_stats = (
            active_section,
            typed_count,
            unknown_count,
            pure_self_count,
            manual_cnt,
            other_cnt,
            unmarked_cnt,
            eligible_count,
        )

        self._last_applied_search_sig = (
            id(model),
            getattr(model, "_mutation_epoch", 0),
            getattr(self, "_product_list_section", None),
            query,
            review_filter,
            bool(self._watchlist_load_succeeded),
        )

        selection = self.stocks_table.selectionModel()
        selected_rows = selection.selectedRows() if selection else []
        if any(hidden_cache[index.row()] if 0 <= index.row() < row_count else self.stocks_table.isRowHidden(index.row()) for index in selected_rows):
            self.stocks_table.clearSelection()
            self.stocks_table.setCurrentIndex(self.stocks_table.rootIndex())

        total_count = eligible_count
        self._candidate_counts = (total_count, matching_count)
        self._sync_candidate_counts()
        distinct_note = ""
        if self._candidate_section_filter is not None:
            self.stats_label.setText(f"{total_count} 筆名單列／{len(eligible_codes)} 檔不同代號")
            distinct_note = f"｜{len(eligible_codes)} 檔不同代號"
            self.stocks_table.setVisible(matching_count > 0)
            for column, name in enumerate(model._visible_columns):
                self.stocks_table.setColumnHidden(
                    column, pure_list and name in {"來源", "推薦來源", "每日研究收藏"}
                )
            if self._review_snapshot is not None and self.review_distribution_group.isVisibleTo(self):
                self._render_review_filter_counts(counts, total_count)
        if pure_list:
            if not total_count:
                message = "尚未加入自選股票。"
            elif not matching_count:
                message = f"沒有符合搜尋的自選股票（共 {total_count} 筆）。"
            elif query:
                message = f"找到 {matching_count}／{total_count} 筆自選股票。"
            else:
                message = f"{total_count} 筆自選股票｜已更新"
            self.candidate_search_summary.setText(message)
            return
        if query or review_filter != "all":
            empty_note = "（已載入空清單）" if total_count == 0 else ""
            filter_part = (
                f"｜狀態：{self.review_filter_buttons[review_filter].text()}"
                if review_filter != "all" else ""
            )
            self.candidate_search_summary.setText(
                f"目前搜尋「{self.candidate_search_input.text().strip() or '全部'}」{filter_part}｜"
                f"符合 {matching_count}／{total_count} 筆目前分頁列{empty_note}{distinct_note}"
            )
        else:
            empty_note = "（已載入空清單）" if total_count == 0 else ""
            self.candidate_search_summary.setText(
                f"未套用搜尋｜顯示目前分頁全部 {total_count} 筆列{empty_note}{distinct_note}"
            )

    def _sync_candidate_counts(self, *_args: object) -> None:
        counts = self._candidate_counts
        self.candidate_counts_label.setVisible(counts is not None)
        if counts is None:
            return
        selection = self.stocks_table.selectionModel()
        selected = sum(
            not self.stocks_table.isRowHidden(index.row()) for index in selection.selectedRows()
        ) if selection is not None else 0
        total, visible = counts
        self.candidate_counts_label.setText(f"本頁總數 {total}／目前可見 {visible}／已選 {selected}")
        self._update_batch_scope_label()

    def _update_batch_scope_label(self) -> None:
        """在批次按鈕旁即時顯示篩選數量與整份觀察清單處理範圍。"""
        if not hasattr(self, "batch_scope_label"):
            return
        if not self._watchlist_load_succeeded:
            self.batch_scope_label.setText("處理範圍：尚未載入觀察清單。")
            return
        whole_count = self._distinct_watchlist_code_count()
        if whole_count is None or whole_count == 0:
            self.batch_scope_label.setText("處理範圍：觀察清單目前沒有股票。")
            return
        matching_count = self._candidate_counts[1] if self._candidate_counts is not None else whole_count
        self.batch_scope_label.setText(
            f"符合篩選 {matching_count} 筆／整份 {whole_count} 檔；以上批次動作皆處理整份清單（含其他分頁與隱藏列）。"
        )

    def _sync_review_filter_hint(self) -> None:
        """同步狀態分布區塊的篩選提示與清除篩選按鈕。"""
        if not hasattr(self, "review_distribution_filter_hint"):
            return
        state = getattr(self, "_candidate_review_filter", "all")
        if state != "all" and state in self.review_filter_buttons:
            label_text = self.review_filter_buttons[state].text()
            self.review_distribution_filter_hint.setText(f"目前篩選：{label_text}（點選可切換）")
            self.clear_review_filter_btn.setEnabled(True)
            self.clear_review_filter_btn.setVisible(True)
        else:
            self.review_distribution_filter_hint.setText("點選狀態篩選：目前顯示全部")
            self.clear_review_filter_btn.setEnabled(False)
            self.clear_review_filter_btn.setVisible(False)

    def _set_candidate_review_filter(self, state: str) -> None:
        self._candidate_review_filter = state
        for key, button in self.review_filter_buttons.items():
            button.setChecked(key == state)
        self._sync_review_filter_hint()
        self._apply_candidate_search()

    def configure_product_sections(self, row_filter: Callable[[Any], bool]) -> None:
        self._candidate_section_filter = row_filter
        candidate_layout = self.stocks_table.parentWidget().layout()
        assert isinstance(candidate_layout, QVBoxLayout)
        candidate_layout.removeItem(self._candidate_search_layout)
        self._candidate_search_label.hide()
        self.watchlist_ops_group.setTitle("")
        self.watchlist_ops_layout.setContentsMargins(2, 2, 2, 2)
        self.watchlist_ops_layout.takeAt(self.watchlist_ops_layout.count() - 1)
        self.watchlist_ops_layout.insertWidget(0, self.candidate_search_input, 1)
        self.stats_label.hide()
        page_layout = self.page_scroll.widget().layout()
        drawer_layout = self.page_details_drawer.layout()
        if page_layout is not None and isinstance(drawer_layout, QVBoxLayout):
            page_layout.removeItem(self._storage_status_layout)
            drawer_layout.addLayout(self._storage_status_layout)
        candidate_layout.removeWidget(self.watchlist_visual_strip)
        candidate_layout.addWidget(self.watchlist_visual_strip)
        self.stocks_table.setMinimumHeight(260)
        preview_layout = self.selected_stock_preview_card.layout()
        assert isinstance(preview_layout, QVBoxLayout)
        preview_layout.setContentsMargins(10, 10, 10, 10)
        preview_layout.setSpacing(6)
        preview_layout.removeWidget(self.preview_open_research_btn)
        preview_layout.insertWidget(3, self.preview_open_research_btn)
        details_dialog = QDialog(self)
        self._observation_dialog = details_dialog
        details_dialog.setObjectName("watchlistObservationDialog")
        details_dialog.setWindowTitle(self.observation_group.title())
        details_dialog.resize(520, 340)
        details_layout = QVBoxLayout(details_dialog)
        self.observation_group.setTitle("")
        details_layout.addWidget(create_scroll_area(
            self.observation_group, object_name="watchlistObservationScroll"
        ), 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=details_dialog)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("關閉")
        buttons.rejected.connect(details_dialog.reject)
        details_layout.addWidget(buttons)
        details_button = QPushButton(details_dialog.windowTitle())
        details_button.setObjectName("watchlistOpenObservationButton")
        details_button.setProperty("variant", "secondary")
        details_button.clicked.connect(self._open_observation_dialog)
        preview_layout.insertWidget(4, details_button)
        self.stock_analysis_btn.hide()
        self.candidate_ops_button = QToolButton(self.watchlist_ops_group)
        self.candidate_ops_button.setText("清單操作")
        self.candidate_ops_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.candidate_ops_button.setObjectName("watchlistCandidateOperations")
        self.candidate_ops_button.setAccessibleName("清單操作")
        self.candidate_ops_button.setStyleSheet(
            f"QToolButton {{ background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 7px 11px; }} "
            f"QToolButton:focus {{ border-color: {MIDNIGHT_ANALYST.accent}; }}"
        )
        menu = QMenu(self.candidate_ops_button)
        actions = {}
        for button in (
            self.refresh_btn, self.remove_btn, self.save_to_universe_btn,
            self.send_to_research_lab_btn, self.clear_btn,
        ):
            action = menu.addAction(button.text())
            action.triggered.connect(button.click)
            actions[button] = action
            button.hide()

        def sync_actions() -> None:
            for button, action in actions.items():
                action.setEnabled(button.isEnabled())
                action.setVisible(
                    self._product_list_section != "pure_self"
                    or button in (self.refresh_btn, self.remove_btn)
                )

        menu.aboutToShow.connect(sync_actions)
        self.candidate_ops_button.setMenu(menu)
        self.watchlist_ops_layout.insertWidget(3, self.candidate_ops_button)
        self._apply_responsive_layout()

    def show_product_section(self, section: str) -> None:
        self._product_list_section = section
        section_label = {"all": "全部股票", "pure_self": "純自選", "candidates": "來源候選", "saved_codes": "代碼清單", "research_bookmarks": "研究收藏"}.get(section, "來源內比較")
        self.candidate_panel.setTitle(section_label)
        self.work_title.setText(section_label)
        self.candidate_search_input.setAccessibleName(f"搜尋{section_label}")
        self.candidate_search_summary.setAccessibleName(f"{section_label}搜尋結果")
        self.selected_stock_preview_card.setVisible(
            self._preview_current_row is not None
            and section in ("all", "pure_self", "candidates", "research_bookmarks")
        )
        self.review_distribution_group.setVisible(section == "candidates")
        self.group_sidebar.setVisible(section in ("all", "pure_self", "candidates", "research_bookmarks"))
        if section in ("all", "pure_self", "candidates", "research_bookmarks"):
            self._refresh_group_sidebar()
        self.watchlist_ops_group.setVisible(section in ("all", "candidates", "pure_self", "research_bookmarks"))
        self.add_btn.setVisible(section in ("all", "candidates", "pure_self"))
        self.candidate_ops_button.setVisible(section in ("all", "candidates", "pure_self"))
        self.observation_group.setVisible(section in ("all", "candidates", "pure_self", "research_bookmarks"))
        self._set_candidate_review_filter("all")

    def refresh_from_external(self, group_id: str | None = None) -> None:
        """從即時看盤同步組別與名單內容。"""
        if group_id:
            self._active_watchlist_id = group_id
        self._refresh_group_sidebar()
        self._load_watchlist()

    def _refresh_group_sidebar(self) -> None:
        lister = getattr(self.watchlist_service, "list_watchlists", None)
        groups: list[tuple[str, str, int]] = []
        if callable(lister):
            try:
                for row in lister() or ():
                    if not isinstance(row, dict):
                        continue
                    gid = str(row.get("watchlist_id") or "").strip()
                    name = str(row.get("name") or gid).strip()
                    count = int(row.get("item_count") or 0)
                    if gid:
                        groups.append((gid, name, count))
            except Exception:
                self._watchlist_groups_readable = False
                self.sidebar_add_group_btn.setEnabled(False)
                self.sidebar_delete_group_btn.setEnabled(False)
                self._set_status_label("無法讀取自選組別；保留目前選擇。", level="warning")
                return
        if not groups:
            groups = [("default", "預設觀察清單", 0)]
        if not any(group[0] == "default" for group in groups):
            groups.insert(0, ("default", "預設觀察清單", 0))
        self._watchlist_groups_readable = True
        self._known_watchlist_ids = {group[0] for group in groups}
        if self._active_watchlist_id not in {g[0] for g in groups}:
            groups.append((self._active_watchlist_id, "目前組別不可讀取", 0))
        with QSignalBlocker(self.group_list_widget):
            self.group_list_widget.clear()
            selected_row = 0
            for idx, (gid, name, count) in enumerate(groups):
                item = QListWidgetItem(f"{name} ({count} 筆)")
                item.setData(Qt.UserRole, gid)
                self.group_list_widget.addItem(item)
                if gid == self._active_watchlist_id:
                    selected_row = idx
            self.group_list_widget.setCurrentRow(selected_row)
        has_creator = callable(getattr(self.watchlist_service, "create_watchlist", None))
        has_deleter = callable(getattr(self.watchlist_service, "delete_watchlist", None))
        self.sidebar_add_group_btn.setEnabled(has_creator and len(groups) < 5)
        self.sidebar_delete_group_btn.setEnabled(
            has_deleter and self._active_watchlist_id != "default" and self._group_is_available()
        )

    def _group_is_available(self) -> bool:
        return self._watchlist_groups_readable and self._active_watchlist_id in self._known_watchlist_ids

    def _on_group_sidebar_changed(self, row: int) -> None:
        if row < 0:
            return
        item = self.group_list_widget.item(row)
        if item is None:
            return
        gid = str(item.data(Qt.UserRole) or "default")
        if gid == self._active_watchlist_id:
            return
        self._active_watchlist_id = gid
        self._refresh_group_sidebar()
        self._load_watchlist()
        self.watchlistGroupChanged.emit(gid)

    def _create_watchlist_group(self) -> None:
        creator = getattr(self.watchlist_service, "create_watchlist", None)
        if not callable(creator) or not self._watchlist_groups_readable or len(self._known_watchlist_ids) >= 5:
            return
        name, ok = QInputDialog.getText(self, "新建自選組別", "請輸入自選清單名稱（最多 5 組）：")
        name = name.strip()
        if not ok or not name:
            return
        try:
            new_id = str(creator(name))
        except Exception as exc:
            QMessageBox.warning(self, "新建組別失敗", str(exc))
            return
        self._active_watchlist_id = new_id
        self._refresh_group_sidebar()
        self._load_watchlist()
        self.watchlistUpdated.emit()

    def _delete_watchlist_group(self) -> None:
        deleter = getattr(self.watchlist_service, "delete_watchlist", None)
        group_id = self._active_watchlist_id
        if not callable(deleter) or group_id == "default" or not self._group_is_available():
            return
        reply = QMessageBox.question(
            self,
            "刪除自選組別",
            "確定刪除此自選清單組別？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        if group_id != self._active_watchlist_id:
            self._set_status_label("組別已變更；未刪除組別。", level="warning")
            return
        try:
            if not deleter(group_id):
                self._set_status_label("組別未刪除，請重新整理後確認。", level="warning")
                return
        except Exception as exc:
            QMessageBox.warning(self, "刪除組別失敗", str(exc))
            return
        self._active_watchlist_id = "default"
        self._refresh_group_sidebar()
        self._load_watchlist()
        self.watchlistUpdated.emit()

    def _render_review_filter_counts(self, counts: dict[str, int], total: int) -> None:
        for state, count in counts.items():
            self.review_distribution_counts[state].setText(f"{count} / {total} 筆")
            self.review_filter_buttons[state].setEnabled(total > 0)
            bar = self.review_distribution_bars[state]
            bar.setRange(0, max(1, total))
            bar.setValue(count)
            bar.setVisible(total > 0)

    def _set_review_distribution_message(self, message: str) -> None:
        """清空舊分布，只留下本次載入狀態。"""
        self.review_distribution_status.setText(message)
        self._candidate_review_filter = "all"
        for button in self.review_filter_buttons.values():
            button.setChecked(False)
            button.setEnabled(False)
        for count_label in self.review_distribution_counts.values():
            count_label.setText("—")
        for bar in self.review_distribution_bars.values():
            bar.setValue(0)
            bar.setRange(0, 1)
            bar.setVisible(False)
        self._sync_review_filter_hint()

    def _render_review_distribution(self, snapshot: WatchlistReviewSnapshot) -> bool:
        """只以同一 typed snapshot 的逐列狀態更新摘要。"""
        valid_states = {"pending", "confirmed", "deferred", "unknown"}
        if (
            type(snapshot) is not WatchlistReviewSnapshot
            or snapshot.status != "loaded"
            or type(snapshot.rows) is not tuple
            or (
                snapshot.revision is not None
                and (type(snapshot.revision) is not int or snapshot.revision < 0)
            )
        ):
            self._review_snapshot = None
            self._set_review_distribution_message(
                "查看狀態快照不可用；沒有沿用先前分布。"
            )
            return False
        counts = {state: 0 for state in valid_states}
        for row in snapshot.rows:
            if (
                type(row) is not WatchlistReviewSnapshotRow
                or row.review_status not in valid_states
            ):
                self._review_snapshot = None
                self._set_review_distribution_message(
                    "查看狀態列無法核對；沒有沿用先前分布。"
                )
                return False
            counts[row.review_status] += 1

        self._review_snapshot = snapshot
        total = len(snapshot.rows)
        if snapshot.revision is None:
            self.review_distribution_status.setText(
                f"單次讀取，共 {total} 筆候選列；revision 未提供（legacy），"
                "另行讀取的單列狀態可能較新。"
            )
        else:
            self.review_distribution_status.setText(
                f"同一讀取 revision {snapshot.revision}；依 {total} 筆候選列統計。"
            )
        self._render_review_filter_counts(counts, total)
        return True

    def _review_snapshot_row_for_identity(
        self, source_identity: WatchlistReviewSourceIdentity,
    ) -> WatchlistReviewSnapshotRow | None:
        snapshot = self._review_snapshot
        if snapshot is None:
            return None
        matches = [
            row for row in snapshot.rows
            if row.source_identity == source_identity
        ]
        return matches[0] if len(matches) == 1 else None

    def _distinct_watchlist_code_count(self) -> int | None:
        """Count non-empty security codes while keeping source rows distinct."""

        model = self.stocks_model
        if model is None:
            return None
        frame = model.getDataFrame()
        if frame is None or "證券代號" not in frame.columns:
            return None
        codes = set()
        for value in frame["證券代號"]:
            if pd.isna(value):
                continue
            code = str(value).strip()
            if code:
                codes.add(code)
        return len(codes)

    def _set_watchlist_focus_summary(
        self,
        *,
        count: int | None = None,
        row: object | None = None,
        status: str = "",
        message: str = "",
    ) -> None:
        """更新候選池日常摘要；完整分析仍留在進階研究區。"""

        if row is None or not hasattr(row, "get"):
            distinct_count = (
                0 if count == 0 else self._distinct_watchlist_code_count()
            )
            total_text = (
                "未知"
                if count is None
                else f"{count} 筆候選列／"
                f"{distinct_count if distinct_count is not None else '未知'} 檔不同代號"
            )
            reasons = [
                "候選池只保存股票與來源脈絡，不代表已完成推薦判定。",
                "沒有選取列時，沒有單股證據可引用。",
            ]
            if message:
                reasons[0] = message
            self.watchlist_focus_summary.set_summary(
                conclusion=(
                    f"候選池目前 {total_text}；尚未選取個股。"
                    if count is not None
                    else "候選池狀態尚未完成讀取。"
                ),
                reasons=reasons,
                next_step="選取一檔股票查看重點；需要完整理由時開啟進階研究。",
            )
            return

        code = str(row.get("證券代號", "") or "").strip()
        name = str(row.get("證券名稱", "") or "").strip()
        identity = self._row_decision_identity(row, code)
        source_status = self._source_link_label(row)
        result_status = status or "尚未讀取保存分析"
        message_text = str(message or "").strip()
        clean_message = message_text.splitlines()[0].strip() if message_text else ""
        result_reason = f"保存分析：{result_status}"
        if clean_message:
            result_reason += f"；{clean_message}"
        reasons = [f"推薦來源：{source_status}", result_reason]
        failed = result_status in {"讀取失敗", "不可用", "資料缺漏"} or "失敗" in result_status
        self.watchlist_focus_summary.set_summary(
            conclusion=f"已選取 {code} {name}；目前只做研究整理。",
            reasons=reasons,
            next_step=(
                "先核對原推薦來源，再開啟完整個股研究報告。"
                if not identity.is_linked and not failed
                else (
                    "先再試一次；仍失敗時開啟進階研究查看詳細原因。"
                    if failed
                    else "開啟完整個股研究報告，確認資料日與主要風險。"
                )
            ),
        )

    def _refresh_storage_status(self) -> None:
        """呈現目前 writer；不在 UI 啟動時建立或遷移資料庫。"""

        getter = getattr(self.watchlist_service, "get_storage_status", None)
        if not callable(getter):
            self.storage_status_label.setText("觀察清單儲存狀態：沿用既有服務。")
            self.upgrade_storage_btn.setVisible(False)
            return
        try:
            status = getter()
        except Exception as exc:
            self.storage_status_label.setText(
                "觀察清單儲存狀態：目前無法確認儲存庫狀態（仍可瀏覽目前清單）。"
            )
            detail = (str(exc).splitlines() or [type(exc).__name__])[0]
            self.storage_status_label.setToolTip(f"詳細狀態：{type(exc).__name__}: {detail}"
            )
            self.upgrade_storage_btn.setVisible(False)
            return
        if not isinstance(status, WatchlistStorageStatus):
            # 與舊版測試替身／host 相容，不把未知物件誤判成已升級。
            self.storage_status_label.setText("觀察清單儲存狀態：沿用既有服務。")
            self.upgrade_storage_btn.setVisible(False)
            return
        self.storage_status_label.setText(
            f"觀察清單儲存狀態：{status.message}"
        )
        self.upgrade_storage_btn.setVisible(
            status.upgrade_available and not status.is_repository
        )
        if callable(getattr(self.watchlist_service, "personal_storage_preview", None)):
            self.upgrade_storage_btn.setText("建立並啟用個人副本")
        self.upgrade_storage_btn.setEnabled(
            status.upgrade_available and not status.is_repository
        )

    def _refresh_technical_bookmark_controls(
        self, snapshot_rows: list[dict[str, Any]] | None = None,
    ) -> None:
        """只在服務明確提供 typed reopen API 時刷新完整母體收藏。"""

        service_type = type(self.watchlist_service)
        controls = (self.technical_bookmark_controls, self.price_bookmark_controls,
                    self.personal_h20_bookmark_controls)
        if not self._group_is_available():
            for control in controls:
                if control is not None:
                    control.cancel()
                    control.bookmarks.clear()
                    control.setEnabled(False)
            return
        for control in controls:
            if control is not None:
                control.setEnabled(True)
        supports_typed_reopen = callable(
            getattr(service_type, "get_technical_universe_research_bookmark_state", None)
        )
        self.technical_bookmark_controls.set_watchlist_id(self._active_watchlist_id)
        self.price_bookmark_controls.set_watchlist_id(self._active_watchlist_id)
        options = {"snapshot_rows": snapshot_rows} if snapshot_rows is not None else {}
        if supports_typed_reopen:
            self.technical_bookmark_controls.refresh_bookmarks(**options)
        if callable(getattr(service_type, "get_research_bookmark", None)):
            self.price_bookmark_controls.refresh_bookmarks(**options)
        h20_controls = self.personal_h20_bookmark_controls
        if h20_controls is not None:
            h20_controls.set_watchlist_id(self._active_watchlist_id)
            h20_controls.refresh_bookmarks()

    def configure_personal_h20_bookmarks(
        self, *, config_path: Path, market_root: Path, bookmark_state_reader,
        sqlite_read_root: Path | None = None, require_sqlite_copy: bool = False,
    ) -> None:
        """以明示個人設定及原版本 session reader 掛入 H20 收藏。"""
        from ui_qt.widgets.personal_h20_bookmark_controls import PersonalH20BookmarkControls

        if self.personal_h20_bookmark_controls is not None:
            raise ValueError("personal_h20_bookmark_controls_already_configured")
        controls = PersonalH20BookmarkControls(
            self.watchlist_service, config_path=config_path, market_root=market_root,
            bookmark_state_reader=bookmark_state_reader,
            sqlite_read_root=sqlite_read_root,
            require_sqlite_copy=require_sqlite_copy,
            parent=self.personal_h20_bookmark_group,
        )
        controls.stateReady.connect(self.personalH20BookmarkStateReady.emit)
        self.personal_h20_bookmark_controls = controls
        self._personal_h20_bookmark_hint.hide()
        self._personal_h20_bookmark_layout.addWidget(controls)
        controls.refresh_bookmarks()

    def _upgrade_watchlist_storage(self) -> None:
        """明示升級；個人模式先預覽路徑且失敗時禁止來源寫入。"""

        upgrade = getattr(self.watchlist_service, "upgrade_to_repository", None)
        if not callable(upgrade):
            self._set_status_label("目前服務不支援儲存升級。", level="warning")
            return
        self.upgrade_storage_btn.setEnabled(False)
        try:
            preview = getattr(self.watchlist_service, "personal_storage_preview", None)
            if callable(preview):
                paths = preview()
                labels = (
                    ("source", "唯讀來源"), ("target", "個人資料庫"),
                    ("marker", "啟用標記"), ("receipt", "轉換收據"),
                    ("backup", "來源備份"), ("rollback_audit_root", "回滾紀錄"),
                )
                details = "\n".join(f"{label}：{paths.get(key, '未提供')}" for key, label in labels)
                answer = QMessageBox.question(
                    self, "啟用個人觀察清單", details +
                    "\n\n保留原來源，之後只寫入個人副本。回滾會停止寫入並保留個人歷史。",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    self._refresh_storage_status()
                    return
            status = upgrade()
        except Exception as exc:
            self._refresh_storage_status()
            self._set_status_label(
                ("個人儲存啟用失敗，未切回原來源寫入："
                 if callable(getattr(self.watchlist_service, "personal_storage_preview", None))
                 else "儲存升級失敗，仍使用原 JSON：") + str(exc).splitlines()[0],
                level="error",
            )
            return
        self._refresh_storage_status()
        if isinstance(status, WatchlistStorageStatus) and status.is_repository:
            self._set_status_label(
                "個人儲存已啟用，後續保存使用個人 SQLite；原來源唯讀保留。"
                if callable(getattr(self.watchlist_service, "personal_storage_preview", None))
                else "儲存升級成功，後續保存使用 SQLite 觀察清單；原 JSON 保留。",
                level="success",
            )
            QMessageBox.information(self, "觀察清單儲存升級", status.message)
            self._load_watchlist()
            return
        message = (
            status.message
            if isinstance(status, WatchlistStorageStatus)
            else (
                "個人儲存未啟用；來源寫入已封鎖。"
                if callable(getattr(self.watchlist_service, "personal_storage_preview", None))
                else "升級未完成；目前仍使用原 JSON。"
            )
        )
        self._set_status_label(message, level="warning")
        QMessageBox.warning(self, "觀察清單儲存升級未完成", message)

    def _prepare_watchlist_load(self) -> None:
        self._review_snapshot = None
        self._set_review_distribution_message("查看狀態載入中…")
        self._render_observation(None)
        self._watchlist_load_succeeded = False
        self._analysis_request_id += 1
        self.stock_analysis_btn.setEnabled(False)
        self._set_source_choice_state(None)
        self._set_watchlist_focus_summary(message="載入中")
        self.analysis_text.clear()
        self.analysis_context_label.setText(
            "狀態：載入中｜決策日：未知｜資料日：未知｜來源：讀取候選池"
        )
        logger.info("[WatchlistView._load_watchlist] 開始載入...")
        self._set_status_label("載入中…", level="info")
        self._apply_candidate_search()

    @staticmethod
    def _watchlist_group_kwargs(group_id: str) -> dict[str, str]:
        """非預設組必須明示身份，不能在舊介面失敗時退回預設組。"""
        return {} if group_id == "default" else {"watchlist_id": group_id}

    def _read_watchlist_source(
        self, group_id: str | None = None,
        previous: tuple[str, bytes, WatchlistReviewSnapshot] | None = None,
    ) -> dict[str, object]:
        """只讀候選快照及顯示名稱；可由背景執行緒呼叫，不碰 Qt widget。"""

        group_id = group_id if group_id is not None else self._active_watchlist_id
        if not self._watchlist_groups_readable or group_id not in self._known_watchlist_ids:
            return {
                "snapshot_method_available": True,
                "review_snapshot": WatchlistReviewSnapshot(
                    status="unavailable", revision=None, error_code="watchlist_group_unavailable"
                ),
                "stocks": [], "display_names": {}, "watchlist_id": group_id,
            }
        group_kwargs = self._watchlist_group_kwargs(group_id)

        snapshot_method_available = any(
            "get_review_snapshot" in base.__dict__
            for base in type(self.watchlist_service).__mro__
        )
        service_attributes = getattr(self.watchlist_service, "__dict__", {})
        snapshot_method_available = snapshot_method_available or (
            isinstance(service_attributes, dict)
            and "get_review_snapshot" in service_attributes
        )
        snapshot_reader = (
            getattr(self.watchlist_service, "get_review_snapshot", None)
            if snapshot_method_available else None
        )
        display_names: Mapping[str, str] = {}
        stocks: list[dict[str, object]] = []
        review_bytes = None
        if snapshot_method_available:
            review_snapshot = None
            if callable(snapshot_reader):
                try:
                    from app_module.personal_watchlist_service import PersonalWatchlistService
                    if (type(self.watchlist_service) in (WatchlistService, PersonalWatchlistService)
                            and "_load_watchlist" not in service_attributes
                            and "get_review_snapshot" not in service_attributes):
                        candidate_snapshot, review_bytes = self.watchlist_service.read_review_for_view(
                            group_id, previous
                        )
                    else:
                        candidate_snapshot = snapshot_reader(**group_kwargs)
                    if type(candidate_snapshot) is WatchlistReviewSnapshot:
                        review_snapshot = candidate_snapshot
                except Exception as exc:
                    logger.warning(
                        "查看狀態快照不可用：%s",
                        type(exc).__name__,
                    )
            if review_snapshot is None:
                return {
                    "snapshot_method_available": True,
                    "review_snapshot": None,
                    "stocks": [],
                    "display_names": display_names,
                    "watchlist_id": group_id,
                }
            stock_codes = [
                row.stock_code
                for row in review_snapshot.rows
                if type(row) is WatchlistReviewSnapshotRow
            ] if review_snapshot.status == "loaded" and type(review_snapshot.rows) is tuple else []
        else:
            logger.info(
                "[WatchlistView._load_watchlist] 使用相容 get_stocks() 載入；"
                "查看狀態分布不可用。"
            )
            review_snapshot = None
            stocks = self.watchlist_service.get_stocks(**group_kwargs)
            stock_codes = [
                str(row.get("stock_code", "")).strip()
                for row in (stocks or [])
                if isinstance(row, Mapping)
            ]

        name_reader = getattr(self.watchlist_service, "query_stock_names", None)
        try:
            display_names = (
                name_reader(stock_codes) if callable(name_reader) else {}
            )
        except Exception as exc:
            logger.warning("顯示名稱暫不可讀；原收藏仍可核驗：%s", exc)
            display_names = {}
        if not isinstance(display_names, Mapping):
            display_names = {}
        return {
            "snapshot_method_available": snapshot_method_available,
            "review_snapshot": review_snapshot,
            "_review_bytes": review_bytes,
            "stocks": stocks,
            "display_names": display_names,
            "watchlist_id": group_id,
        }

    def _build_watchlist_dataframe(
        self,
        stocks: list[dict[str, Any]],
        display_names: Mapping[str, str],
    ) -> pd.DataFrame:
        """將原始候選列轉為表格 DataFrame；不觸碰 Qt widget，可於背景執行緒呼叫。"""
        if not stocks:
            return self._empty_frame()
        df = pd.DataFrame(stocks)
        df = df.rename(columns={
            'stock_code': '證券代號',
            'stock_name': '證券名稱',
            'added_at': '加入時間',
            'notes': '備註',
        })
        df["證券名稱"] = [
            display_names.get(
                str(code).strip(),
                str(name).strip() if str(name).strip() != str(code).strip() else "名稱未提供",
            )
            for code, name in zip(df["證券代號"], df["證券名稱"])
        ]
        if "source" not in df.columns:
            df["source"] = ""
        df["來源"] = [
            (
                "均線／月營收／官方對照研究收藏"
                if str(value or "").strip()
                in (
                    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE,
                    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2,
                )
                else "完整母體技術研究收藏"
                if str(value or "").strip() == DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE
                else (
                    "每日研究收藏"
                    if str(value or "").strip() == DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE
                    else str(value or "未標示")
                )
            )
            for value in df["source"]
        ]
        if "research_bookmark" not in df.columns:
            df["research_bookmark"] = None
        if "加入時間" in df.columns:
            df["加入時間"] = pd.to_datetime(df["加入時間"], errors="coerce").dt.strftime("%Y-%m-%d %H:%M")
        records = df.to_dict("records")
        df["每日研究收藏"] = [self._research_bookmark_row_label(row) for row in records]
        df["推薦來源"] = [self._source_link_label(row) for row in records]
        return df

    @staticmethod
    def _watchlist_content_fingerprint(
        group_id: str,
        snapshot_status: str,
        review_snapshot: WatchlistReviewSnapshot | None,
        stocks: list[dict[str, Any]],
        display_names: Mapping[str, str],
    ) -> tuple[object, ...]:
        """計算目前組別資料指紋，用於暖切換資料未變時免重建整個模型。"""
        revision = getattr(review_snapshot, "revision", None) if review_snapshot is not None else None
        if snapshot_status == "loaded" and type(review_snapshot) is WatchlistReviewSnapshot:
            # 原快照含逐列狀態、來源身分及順序，不能只比較版本或股票代號。
            return (group_id, snapshot_status, review_snapshot, dict(display_names))
        # 固定欄數的扁平序列保留逐欄比對，避免暖切時常駐數千個巢狀 tuple。
        fields: list[object] = []
        for item in stocks:
            code = str(item.get("stock_code", ""))
            fields.extend((
                code,
                display_names.get(code.strip()),
                str(item.get("source_id", "")),
                str(item.get("research_bookmark", "")),
                str(item.get("decision_identity", "")),
                str(item.get("review_source_identity", "")),
                str(item.get("stock_name", "")),
                str(item.get("source", "")),
                str(item.get("added_at", "")),
                str(item.get("notes", "")),
                str(item.get("review_status", "")),
                str(item.get("reason", "")),
                str(item.get("tags", "")),
            ))
        return (group_id, snapshot_status, revision, len(display_names), tuple(fields))

    def _start_watchlist_async_load(self, *, warm_refresh: bool = False) -> None:
        previous = self._watchlist_load_worker
        if previous is not None and previous.isRunning():
            previous.cancel(cooperative=True, wait=False)
        self._watchlist_load_generation += 1
        generation = self._watchlist_load_generation
        group_id = self._active_watchlist_id
        can_keep_existing = (
            warm_refresh
            and self._watchlist_load_succeeded
            and self._loaded_watchlist_group_id == group_id
            and self.stocks_model is not None
        )
        previous_fingerprint = self._last_loaded_fingerprint if can_keep_existing else None
        previous_source = self._review_source_cache if can_keep_existing else None
        if not can_keep_existing:
            self._prepare_watchlist_load()

        def read_source() -> tuple[int, bool, object, bool]:
            try:
                read_result = self._read_watchlist_source(group_id, previous_source)
                snapshot_method_available = bool(read_result.get("snapshot_method_available", False))
                review_snapshot = read_result.get("review_snapshot")
                display_names = read_result.get("display_names", {})
                if not isinstance(display_names, Mapping):
                    display_names = {}
                if snapshot_method_available:
                    if (
                        type(review_snapshot) is WatchlistReviewSnapshot
                        and review_snapshot.status == "loaded"
                        and type(review_snapshot.rows) is tuple
                        and (review_snapshot.revision is None or (
                            type(review_snapshot.revision) is int and review_snapshot.revision >= 0
                        ))
                        and all(type(row) is WatchlistReviewSnapshotRow for row in review_snapshot.rows)
                    ):
                        snapshot_status = "loaded"
                        if previous_fingerprint is not None and previous_fingerprint == (
                            group_id, snapshot_status, review_snapshot, display_names
                        ):
                            read_result["_unchanged"] = True
                            read_result["_fingerprint"] = previous_fingerprint
                            return generation, True, read_result, True
                        prebuilt_stocks = [
                            row.to_stock_mapping()
                            for row in review_snapshot.rows
                        ]
                        read_result["_projected_rows"] = prebuilt_stocks
                    else:
                        snapshot_status = (
                            review_snapshot.status
                            if type(review_snapshot) is WatchlistReviewSnapshot and review_snapshot.status != "loaded"
                            else "unavailable"
                        )
                        prebuilt_stocks = []
                else:
                    snapshot_status = "fallback"
                    raw_stocks = read_result.get("stocks", [])
                    prebuilt_stocks = raw_stocks if isinstance(raw_stocks, list) else []

                # 將資料指紋比較提前至 DataFrame 建置前：未變資料完全跳過 pandas 建表，避免背景 GIL 競爭與多餘配置。
                fingerprint = self._watchlist_content_fingerprint(
                    group_id,
                    snapshot_status,
                    review_snapshot if type(review_snapshot) is WatchlistReviewSnapshot else None,
                    prebuilt_stocks,
                    display_names,
                )
                read_result["_fingerprint"] = fingerprint
                if (
                    previous_fingerprint is not None
                    and snapshot_status in {"loaded", "fallback"}
                    and fingerprint == previous_fingerprint
                ):
                    read_result["_fingerprint"] = previous_fingerprint
                    read_result["_unchanged"] = True
                    return generation, True, read_result, can_keep_existing

                if snapshot_status in {"loaded", "fallback"}:
                    read_result["_prebuilt_df"] = self._build_watchlist_dataframe(
                        prebuilt_stocks, display_names
                    )
                return generation, True, read_result, can_keep_existing
            except Exception as exc:
                return generation, False, exc, can_keep_existing

        worker = TaskWorker(read_source)
        self._watchlist_load_worker = worker
        self._watchlist_load_workers.add(worker)
        worker.finished.connect(self._on_watchlist_async_load_finished)
        worker.native_thread_finished.connect(
            self._on_watchlist_async_load_worker_finished
        )
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    @Slot(object)
    def _on_watchlist_async_load_finished(self, result: object) -> None:
        if (
            not isinstance(result, tuple)
            or len(result) not in (3, 4)
            or type(result[0]) is not int
        ):
            return
        if len(result) == 4:
            generation, succeeded, value, preserve_existing = result
        else:
            generation, succeeded, value = result
            preserve_existing = False
        if self._shutdown_started or generation != self._watchlist_load_generation:
            return
        if (succeeded and preserve_existing and isinstance(value, dict)
                and value.get("_unchanged") is True and self._watchlist_load_succeeded
                and self._active_watchlist_id == self._loaded_watchlist_group_id == value.get("watchlist_id")
                and self.stocks_model is not None
                and self._last_loaded_fingerprint is not None
                and value.get("_fingerprint") is self._last_loaded_fingerprint):
            # A formatting-only rewrite should not force a parse on every later visit.
            raw = value.get("_review_bytes")
            snapshot = value.get("review_snapshot")
            if isinstance(raw, bytes) and type(snapshot) is WatchlistReviewSnapshot:
                self._review_source_cache = (self._active_watchlist_id, raw, snapshot)
            self.watchlistLoaded.emit()
            return
        self._load_watchlist(
            _read_result=value if succeeded else RuntimeError(str(value)),
            _request_generation=generation,
            _preserve_existing_on_warm=bool(preserve_existing),
        )

    @Slot()
    def _on_watchlist_async_load_worker_finished(self) -> None:
        worker = self.sender()
        if worker in self._watchlist_load_workers:
            self._watchlist_load_workers.discard(worker)
        if self._watchlist_load_worker is worker:
            self._watchlist_load_worker = None

    def _load_watchlist(
        self,
        *,
        _read_result: object | None = None,
        _request_generation: int | None = None,
        _preserve_existing_on_warm: bool = False,
    ) -> None:
        """載入觀察清單；同步相容入口供寫後讀回，背景完成回呼則沿用預建結果。"""

        if _request_generation is None:
            self._watchlist_load_generation += 1
            previous = self._watchlist_load_worker
            if previous is not None and previous.isRunning():
                previous.cancel(cooperative=True, wait=False)
        elif (
            self._shutdown_started
            or _request_generation != self._watchlist_load_generation
        ):
            return

        # 擷取目前畫面狀態（選取列、排序、捲動位置），以便重建模型後還原。
        saved_v_scroll = self.stocks_table.verticalScrollBar().value()
        saved_h_scroll = self.stocks_table.horizontalScrollBar().value()
        header = self.stocks_table.horizontalHeader()
        saved_sort_col = (
            header.sortIndicatorSection()
            if self.stocks_table.isSortingEnabled() and header is not None
            else -1
        )
        saved_sort_order = (
            header.sortIndicatorOrder()
            if self.stocks_table.isSortingEnabled() and header is not None
            else Qt.AscendingOrder
        )
        saved_selected_code: str | None = None
        saved_source: str | None = None
        if (
            self.stocks_model is not None
            and self._loaded_watchlist_group_id == self._active_watchlist_id
        ):
            sel_model = self.stocks_table.selectionModel()
            sel_rows = sel_model.selectedRows() if sel_model is not None else []
            if len(sel_rows) == 1:
                try:
                    row_idx = sel_rows[0].row()
                    codes_col = self.stocks_model.column_values("證券代號")
                    if 0 <= row_idx < len(codes_col):
                        saved_selected_code = str(codes_col[row_idx] or "").strip()
                        saved_source = self._observation_identity(
                            self.stocks_model.getDataFrame().iloc[row_idx]
                        )
                except Exception:
                    saved_selected_code = None

        if not _preserve_existing_on_warm:
            self._prepare_watchlist_load()
        self._review_source_cache = None
        try:
            if isinstance(_read_result, BaseException):
                raise _read_result
            read_result = (
                _read_result
                if isinstance(_read_result, dict)
                else self._read_watchlist_source()
            )
            if not isinstance(_read_result, dict):
                from ui_qt import perf_trace
                perf_trace.count("watchlist_sync_read")
            source_group = read_result.get("watchlist_id")
            if source_group is not None and source_group != self._active_watchlist_id:
                return
            snapshot_method_available = bool(
                read_result.get("snapshot_method_available", False)
            )
            review_snapshot = read_result.get("review_snapshot")
            display_names = read_result.get("display_names", {})
            stocks = read_result.get("stocks", [])
            if not isinstance(display_names, Mapping):
                display_names = {}
            if snapshot_method_available:
                if type(review_snapshot) is not WatchlistReviewSnapshot:
                    self._review_snapshot = None
                    self._set_review_distribution_message(
                        "查看狀態快照不可用；沒有沿用先前分布。"
                    )
                    stocks = []
                    snapshot_status = "unavailable"
                elif review_snapshot.status == "loaded":
                    if self._render_review_distribution(review_snapshot):
                        raw = read_result.get("_review_bytes")
                        if isinstance(raw, bytes):
                            self._review_source_cache = (self._active_watchlist_id, raw, review_snapshot)
                        # 同一快照同時供表格與逐列狀態統計，不再重讀 Watchlist。
                        projected = read_result.get("_projected_rows")
                        stocks = (projected if isinstance(projected, list)
                                  else [row.to_stock_mapping() for row in review_snapshot.rows])
                        snapshot_status = "loaded"
                    else:
                        stocks = []
                        snapshot_status = "unavailable"
                elif review_snapshot.status == "missing":
                    self._review_snapshot = None
                    self._set_review_distribution_message(
                        "尚無已保存清單；候選列與查看狀態未知。"
                    )
                    stocks = []
                    snapshot_status = "missing"
                else:
                    self._review_snapshot = None
                    self._set_review_distribution_message(
                        "查看狀態快照不可用；沒有沿用先前分布。"
                    )
                    stocks = []
                    snapshot_status = "unavailable"
            else:
                self._set_review_distribution_message(
                    "此服務未提供同版查看狀態快照；分布未知。"
                )
                snapshot_status = "fallback"

            logger.info(f"[WatchlistView._load_watchlist] 獲取到 {len(stocks) if stocks else 0} 筆候選列")
            
            # 暖切資料指紋未變時，保留現有 model、選列、排序與捲動位置，免去重設表格與全表掃描。
            precomputed_fp = read_result.get("_fingerprint")
            fingerprint = (
                precomputed_fp
                if isinstance(precomputed_fp, tuple)
                else self._watchlist_content_fingerprint(
                    self._active_watchlist_id,
                    snapshot_status,
                    self._review_snapshot,
                    stocks if isinstance(stocks, list) else [],
                    display_names,
                )
            )
            if (
                _preserve_existing_on_warm
                and snapshot_status in {"loaded", "fallback"}
                and self._watchlist_load_succeeded
                and self._loaded_watchlist_group_id == self._active_watchlist_id
                and self.stocks_model is not None
                and self._last_loaded_fingerprint == fingerprint
            ):
                self.watchlistLoaded.emit()
                return

            if not stocks:
                # 顯示空表格
                logger.info("[WatchlistView._load_watchlist] 候選池為空，顯示空表格")
                df = self._empty_frame()
            else:
                prebuilt_df = read_result.get("_prebuilt_df")
                if isinstance(prebuilt_df, pd.DataFrame):
                    df = prebuilt_df
                else:
                    logger.info("[WatchlistView._load_watchlist] 轉換為 DataFrame...")
                    df = self._build_watchlist_dataframe(stocks, display_names)
                    logger.info("[WatchlistView._load_watchlist] DataFrame 轉換完成")
            
            # 更新模型
            logger.info("[WatchlistView._load_watchlist] 創建 PandasTableModel...")
            logger.info(f"[WatchlistView._load_watchlist] DataFrame 形狀: {df.shape}")
            logger.info(f"[WatchlistView._load_watchlist] DataFrame 欄位: {list(df.columns)}")
            
            try:
                self.stocks_model = PandasTableModel(df)
                # 保留完整來源資料供下鑽；候選表只顯示可讀欄位，避免洩出原始識別字典。
                self.stocks_model.setVisibleColumns(
                    [
                        column
                        for column in self._empty_frame().columns
                        if column not in {"source", "research_bookmark"}
                    ]
                )
                logger.info("[WatchlistView._load_watchlist] PandasTableModel 創建成功")
            except Exception as e:
                logger.error(f"[WatchlistView._load_watchlist] 創建 PandasTableModel 失敗: {e}")
                import traceback
                logger.error(traceback.format_exc())
                raise
            
            logger.info("[WatchlistView._load_watchlist] 設置表格模型...")
            try:
                self._candidate_row_index = []
                self._candidate_row_index_key = None
                self._row_hidden_cache = []
                self._row_hidden_cache_key = None
                self.stocks_table.setModel(self.stocks_model)
                if hasattr(self, "watchlist_visual_strip"):
                    codes = (
                        [str(x) for x in df["證券代號"].tolist()]
                        if "證券代號" in df.columns and len(df) > 0
                        else []
                    )
                    self.watchlist_visual_strip.update_from_stocks(codes)
                self.stocks_model.layoutChanged.connect(self._apply_candidate_search)
                self.stocks_model.modelReset.connect(self._apply_candidate_search)
                self._analysis_request_id += 1
                self.analysis_text.clear()
                self.stocks_table.selectionModel().selectionChanged.connect(self._load_selected_analysis)
                self.stocks_table.selectionModel().selectionChanged.connect(self._sync_candidate_counts)
                logger.info("[WatchlistView._load_watchlist] 表格模型設置成功")
            except Exception as e:
                logger.error(f"[WatchlistView._load_watchlist] 設置表格模型失敗: {e}")
                import traceback
                logger.error(traceback.format_exc())
                raise
            
            # 還原排序狀態（暫時阻斷 model 訊號，避免觸發重複搜尋，隨後統一執行一次 _apply_candidate_search）
            if (
                self.stocks_table.isSortingEnabled()
                and saved_sort_col >= 0
                and saved_sort_col < self.stocks_model.columnCount()
            ):
                from PySide6.QtCore import QSignalBlocker
                with QSignalBlocker(self.stocks_model):
                    self.stocks_model.sort(saved_sort_col, saved_sort_order)

            # 調整列寬：僅在可見欄位架構變更時依表頭與前 50 列採樣計算欄寬並夾緊，避免 O(N) resizeColumnsToContents()。
            visible_schema = tuple(self.stocks_model._visible_columns)
            if self._columns_fitted_for_schema != visible_schema:
                logger.info("[WatchlistView._load_watchlist] 調整列寬...")
                try:
                    tbl_header = self.stocks_table.horizontalHeader()
                    if tbl_header is not None:
                        cell_fm = self.stocks_table.fontMetrics()
                        hdr_fm = tbl_header.fontMetrics()
                        sample_limit = min(50, self.stocks_model.rowCount())
                        for col_idx, col_name in enumerate(visible_schema):
                            max_w = hdr_fm.horizontalAdvance(str(col_name)) + 28
                            col_vals = self.stocks_model.column_values(col_name)
                            for sample_val in col_vals[:sample_limit]:
                                if sample_val is None or (isinstance(sample_val, float) and math.isnan(sample_val)):
                                    continue
                                text = str(sample_val)
                                if len(text) > 40:
                                    text = text[:40]
                                w = cell_fm.horizontalAdvance(text) + 24
                                if w > max_w:
                                    max_w = w
                            tbl_header.resizeSection(col_idx, max_w)
                    clamp_table_column_widths(self.stocks_table)
                    if tbl_header is not None:
                        min_widths = {
                            "證券代號": 80,
                            "證券名稱": 108,
                            "加入時間": 138,
                            "來源": 132,
                            "推薦來源": 140,
                            "每日研究收藏": 116,
                        }
                        for col_idx, col_name in enumerate(visible_schema):
                            min_w = min_widths.get(str(col_name))
                            if min_w is not None and tbl_header.sectionSize(col_idx) < min_w:
                                tbl_header.resizeSection(col_idx, min_w)
                    self._columns_fitted_for_schema = visible_schema
                    logger.info("[WatchlistView._load_watchlist] 列寬調整完成")
                except Exception as e:
                    logger.error(f"[WatchlistView._load_watchlist] 調整列寬失敗: {e}")
            
            # 更新統計
            if snapshot_status == "unavailable":
                self._watchlist_load_succeeded = False
                self.stats_label.setText("候選列／不同代號數未知（載入失敗）")
                self._set_status_label(
                    "目前組別不可讀取；未改讀其他組別。"
                    if not self._group_is_available()
                    else "查看狀態快照不可用；沒有沿用舊候選內容。",
                    level="error",
                )
                self._set_watchlist_focus_summary(
                    count=None, message="候選清單快照不可用，請重新整理。"
                )
                self._update_research_lab_button_state(0)
                self._set_candidate_data_actions_enabled(False)
            elif snapshot_status == "missing":
                self._watchlist_load_succeeded = False
                self.stats_label.setText("候選列／不同代號數未知（清單不存在）")
                self._set_status_label(
                    "尚無已保存觀察清單；候選數未知。", level="warning"
                )
                self._set_watchlist_focus_summary(
                    count=None, message="尚無已保存的觀察清單；候選數未知。"
                )
                self._update_research_lab_button_state(0)
                self._set_candidate_data_actions_enabled(False)
            else:
                self._watchlist_load_succeeded = True
                if stocks:
                    distinct_count = self._distinct_watchlist_code_count()
                    distinct_text = str(distinct_count) if distinct_count is not None else "未知"
                    self.stats_label.setText(
                        f"{len(stocks)} 筆候選列／{distinct_text} 檔不同代號"
                    )
                    self._set_status_label(f"已更新：{len(stocks)} 筆", level="success")
                else:
                    self.stats_label.setText("0 筆候選列／0 檔不同代號（目前沒有候選）")
                    self._set_status_label("已更新：0 筆；目前沒有候選", level="warning")
                self._set_watchlist_focus_summary(count=len(stocks) if stocks else 0)
                self._update_research_lab_button_state(len(stocks))
                self._set_candidate_data_actions_enabled(bool(stocks))
            self._loaded_watchlist_group_id = self._active_watchlist_id
            self._last_loaded_fingerprint = (
                fingerprint if self._watchlist_load_succeeded else None
            )
            self._apply_candidate_search()
            # 還原選取列與捲動位置（僅於相同組別且標的仍可見時）
            restored = False
            if saved_selected_code and saved_source and self._watchlist_load_succeeded:
                try:
                    codes_col = self.stocks_model.column_values("證券代號")
                    frame = self.stocks_model.getDataFrame()
                    matches = [
                        idx for idx, raw_code in enumerate(codes_col)
                        if str(raw_code or "").strip() == saved_selected_code
                        and self._observation_identity(frame.iloc[idx]) == saved_source
                    ]
                    if len(matches) == 1 and not self.stocks_table.isRowHidden(matches[0]):
                        self.stocks_table.selectRow(matches[0])
                        restored = True
                except Exception:
                    pass
            self.stocks_table.verticalScrollBar().setValue(saved_v_scroll)
            self.stocks_table.horizontalScrollBar().setValue(saved_h_scroll)
            self._refresh_storage_status()
            # Only share a verified snapshot projection. Explicit reopen still reads
            # the saved identity through the typed service, never through this list.
            if (
                self._review_source_cache is not None
                and self._review_source_cache[0] == self._active_watchlist_id
                and self._watchlist_load_succeeded
                and getattr(self.watchlist_service.get_stocks, "__func__", None) is WatchlistService.get_stocks
                and stocks is read_result.get("_projected_rows")
            ):
                self._refresh_technical_bookmark_controls(stocks)
            else:
                self._refresh_technical_bookmark_controls()
            if not restored:
                self._update_selected_stock_preview(None)
            logger.info("[WatchlistView._load_watchlist] 載入完成")
            self.watchlistLoaded.emit()
            
        except Exception as e:
            self._review_snapshot = None
            self._set_review_distribution_message(
                "查看狀態分布不可用；沒有沿用先前分布。"
            )
            self._watchlist_load_succeeded = False
            import traceback
            logger.error(f"[WatchlistView._load_watchlist] 錯誤：載入觀察清單失敗")
            logger.error(f"[WatchlistView._load_watchlist] 錯誤類型: {type(e).__name__}")
            logger.error(f"[WatchlistView._load_watchlist] 錯誤訊息: {str(e)}")
            logger.error(f"[WatchlistView._load_watchlist] 詳細堆疊追蹤:\n{traceback.format_exc()}")
            
            if _request_generation is None:
                try:
                    QMessageBox.critical(self, "錯誤", f"載入觀察清單失敗：{e}\n\n（詳細錯誤請查看日誌）")
                except Exception:
                    logger.error("[WatchlistView._load_watchlist] 無法顯示錯誤對話框")
            
            # 顯示空表格，避免界面崩潰
            try:
                self.stocks_model = PandasTableModel(self._empty_frame())
                self.stocks_table.setModel(self.stocks_model)
                if hasattr(self, "watchlist_visual_strip"):
                    self.watchlist_visual_strip.update_from_stocks([])
                self.stats_label.setText("候選列／不同代號數未知（載入失敗）")
                self._set_status_label(
                    f"載入失敗：{str(e).splitlines()[0] or type(e).__name__}",
                    level="error",
                )
                self._apply_candidate_search()
                self._set_watchlist_focus_summary(
                    count=None,
                    message=f"載入失敗：{str(e).splitlines()[0] or type(e).__name__}",
                )
                self._update_research_lab_button_state(0)
                self._set_candidate_data_actions_enabled(False)
                self._refresh_storage_status()
                self._refresh_technical_bookmark_controls()
                self._update_selected_stock_preview(None)
                logger.error("[WatchlistView._load_watchlist] 已顯示錯誤提示")
            except Exception as e2:
                logger.error(f"[WatchlistView._load_watchlist] 顯示錯誤提示時也失敗: {e2}")
            self.watchlistLoaded.emit()

    def _update_research_lab_button_state(self, stock_count: int) -> None:
        """依候選池內容啟用或停用 Research Lab 批次回測入口。"""
        enabled = stock_count > 0
        self.send_to_research_lab_btn.setEnabled(enabled)
        if enabled:
            self.send_to_research_lab_btn.setToolTip("送出整份觀察清單的股票代碼，包含其他分頁及篩選隱藏的列。")
        else:
            self.send_to_research_lab_btn.setToolTip("候選池目前沒有股票，加入股票後即可送 Research Lab 批次回測。")
        self._update_batch_scope_label()

    def _set_candidate_data_actions_enabled(self, enabled: bool) -> None:
        """只在候選資料可用且有列時啟用依賴列資料的操作。"""
        self.remove_btn.setEnabled(enabled)
        self.clear_btn.setEnabled(enabled)
        self.save_to_universe_btn.setEnabled(enabled)

    def _send_to_research_lab(self) -> None:
        """將目前觀察清單送到策略回測的批次模式。"""
        try:
            stock_codes = [str(code).strip() for code in self.get_stock_codes() if str(code).strip()]
        except Exception as error:
            self._set_status_label(f"無法讀取目前組別；未送出批次：{error}", level="warning")
            return
        if not stock_codes:
            QMessageBox.warning(self, "提示", "候選池目前沒有股票，無法送 Research Lab 批次回測。")
            self._update_research_lab_button_state(0)
            return

        # 執行前確認實際處理範圍與數量，避免誤以為僅送出目前篩選結果
        matching_note = ""
        if self._candidate_counts is not None:
            _total, matching_count = self._candidate_counts
            matching_note = f"\n目前畫面上符合篩選：{matching_count} 筆列。"
        confirm = QMessageBox.question(
            self,
            "確認送批次回測",
            f"即將送出整份觀察清單的 {len(stock_codes)} 筆股票代碼到 Research Lab 批次回測"
            f"（包含其他分頁及篩選隱藏的列）。{matching_note}\n\n確定要繼續嗎？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if confirm != QMessageBox.Yes:
            return

        config = {
            "stock_list": stock_codes,
            "profile_id": "watchlist",
            "profile_name": "觀察清單",
            "strategy_config": {},
            "regime": None,
            "regime_snapshot": None,
            "source": "watchlist",
        }
        self.sendToBacktestRequested.emit(config)
        QMessageBox.information(
            self,
            "已送出",
            f"已將整份觀察清單的 {len(stock_codes)} 筆股票代碼送到 Research Lab 批次回測，包含其他分頁及篩選隱藏的列。\n\n"
            "請切換到「策略回測 / Research Lab」確認期間、策略與資金設定後執行。",
        )
    
    def _show_add_dialog(self):
        """顯示新增股票對話框"""
        if not self._group_is_available():
            self._set_status_label("目前組別無法核對；未新增股票。", level="warning")
            return
        group_id = self._active_watchlist_id
        dialog = QDialog(self)
        dialog.setWindowTitle("新增股票到候選池")
        dialog.setMinimumWidth(400)
        
        layout = QVBoxLayout(dialog)
        
        # 股票代號輸入
        code_layout = QHBoxLayout()
        code_layout.addWidget(QLabel("股票代號:"))
        code_input = QLineEdit()
        code_input.setPlaceholderText("例如：2330")
        code_layout.addWidget(code_input)
        layout.addLayout(code_layout)
        
        # 股票名稱輸入（可選）
        name_layout = QHBoxLayout()
        name_layout.addWidget(QLabel("股票名稱:"))
        name_input = QLineEdit()
        name_input.setPlaceholderText("可選，留空將自動查詢")
        name_layout.addWidget(name_input)
        layout.addLayout(name_layout)
        
        # 備註
        notes_layout = QVBoxLayout()
        notes_layout.addWidget(QLabel("備註:"))
        notes_input = QTextEdit()
        notes_input.setMaximumHeight(80)
        notes_layout.addWidget(notes_input)
        layout.addLayout(notes_layout)
        
        # 按鈕
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        
        if dialog.exec() == QDialog.Accepted:
            if group_id != self._active_watchlist_id:
                self._set_status_label("組別已變更；未新增股票。", level="warning")
                return
            stock_code = code_input.text().strip()
            stock_name = name_input.text().strip()
            
            if not stock_code:
                QMessageBox.warning(self, "錯誤", "請輸入股票代號")
                return

            resolved = self._resolve_manual_stock(stock_code, stock_name)
            if resolved is None:
                QMessageBox.warning(
                    self,
                    "股票代號不存在",
                    f"找不到股票代號 {stock_code} 的正式資料，請確認代號是否正確。\n\n"
                    "目前手動新增只允許加入資料源中存在的股票，避免自訂代號混入正式候選池。",
                )
                return
            stock_code, stock_name = resolved
            
            # 新增股票
            try:
                group_kwargs = self._watchlist_group_kwargs(group_id)
                rows = self.watchlist_service.get_stocks(**group_kwargs)
                manual_codes = {
                    str(row.get("stock_code") or "").strip().upper()
                    for row in rows if isinstance(row, Mapping)
                    and row.get("source") == "manual" and not row.get("research_bookmark")
                }
                if len(manual_codes) >= 50 and stock_code.upper() not in manual_codes:
                    QMessageBox.warning(self, "自選已滿", "此組純自選已達 50 檔，請切換或新建組別。")
                    return
                add_kwargs: dict[str, object] = {
                    "stocks": [{
                        "stock_code": stock_code,
                        "stock_name": stock_name,
                        "notes": notes_input.toPlainText().strip(),
                    }],
                    "source": "manual",
                }
                add_kwargs.update(group_kwargs)
                added_count = self.watchlist_service.add_stocks(**add_kwargs)
                
                if added_count > 0:
                    QMessageBox.information(self, "成功", f"已新增 {added_count} 檔股票到候選池")
                    self._refresh_group_sidebar()
                    self._load_watchlist()
                    self.watchlistUpdated.emit()
                else:
                    QMessageBox.warning(self, "提示", "該股票已在候選池中")
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"新增股票失敗：\n{str(e)}")

    def _resolve_manual_stock(self, stock_code: str, stock_name: str) -> Optional[tuple[str, str]]:
        """驗證手動輸入股票代號，並在名稱空白時自動補正式名稱。"""
        code = str(stock_code).strip()
        name = str(stock_name).strip()
        if not code:
            return None

        name_map = self._query_stock_names([code])
        resolved_name = name_map.get(code)
        if not resolved_name:
            return None
        return code, name or resolved_name
    
    def _remove_selected(self):
        """移除選中的股票"""
        if not self._group_is_available():
            self._set_status_label("目前組別無法核對；未移除任何列。", level="warning")
            return
        group_id = self._active_watchlist_id
        selection = self.stocks_table.selectionModel().selectedRows()
        if not selection or not self.stocks_model:
            QMessageBox.warning(self, "提示", "請先選擇要移除的股票")
            return

        frame = self.stocks_model.getDataFrame()
        bookmark_ids: list[str] = []
        legacy_rows: list[tuple[str, str, str]] = []
        bookmarked_codes = {
            str(row.get("證券代號", "") or "").strip()
            for _, row in frame.iterrows()
            if self._row_declares_research_bookmark(row)
        }
        row_counts: dict[str, int] = {}
        for _, candidate in frame.iterrows():
            candidate_code = str(candidate.get("證券代號", "") or "").strip()
            if candidate_code:
                row_counts[candidate_code] = row_counts.get(candidate_code, 0) + 1
        for index in selection:
            if index.row() < 0 or index.row() >= len(frame):
                continue
            row = frame.iloc[index.row()]
            raw_bookmark = row.get("research_bookmark")
            if self._row_declares_research_bookmark(row):
                if not isinstance(raw_bookmark, Mapping):
                    self._set_status_label(
                        "選取列含無法解析的每日研究書籤；拒絕以股票代碼移除整列。",
                        level="error",
                    )
                    return
                bookmark_id = self._exact_research_bookmark_id_for_row(row)
                if not bookmark_id:
                    self._set_status_label(
                        "選取列的研究書籤身份或來源列不一致；拒絕以股票代碼移除整列。",
                        level="error",
                    )
                    return
                bookmark_ids.append(bookmark_id)
            else:
                stock_code = str(row.get("證券代號", "") or "").strip()
                if stock_code:
                    source_id_value = row.get("source_id", "")
                    source_id = (
                        source_id_value.strip()
                        if isinstance(source_id_value, str)
                        else ""
                    )
                    source_value = row.get("source", row.get("來源", ""))
                    expected_source = (
                        source_value.strip()
                        if isinstance(source_value, str)
                        else ""
                    )
                    legacy_rows.append((stock_code, source_id, expected_source))

        if bookmark_ids and not callable(
            getattr(self.watchlist_service, "remove_research_bookmark", None)
        ):
            self._set_status_label(
                "觀察清單服務不支援精確移除研究書籤；未移除任何列。",
                level="error",
            )
            return
        precise_item_remover = getattr(
            self.watchlist_service, "remove_watchlist_item", None
        )
        if any(code in bookmarked_codes or row_counts.get(code, 0) > 1
               for code, _, _ in legacy_rows) and not callable(
            precise_item_remover
        ):
            self._set_status_label(
                "同股另有每日研究書籤，且服務無法精確定位一般觀察列；未刪除任何項目。",
                level="error",
            )
            return

        reply = QMessageBox.question(
            self,
            "確認移除",
            f"確定要移除選取的 {len(bookmark_ids)} 個精確研究書籤與 "
            f"{len(legacy_rows)} 筆一般觀察列嗎？\n"
            "研究書籤會按 bookmark ID 精確移除，不會按股票代碼刪除同股其他來源。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if group_id != self._active_watchlist_id:
            self._set_status_label("組別已變更；未移除任何列。", level="warning")
            return

        try:
            group_kwargs = self._watchlist_group_kwargs(group_id)
            removed_items = 0
            remove_bookmark = getattr(
                self.watchlist_service, "remove_research_bookmark", None
            )
            for bookmark_id in bookmark_ids:
                result = remove_bookmark(bookmark_id, **group_kwargs)
                status = str(getattr(result, "status", "") or "")
                if status in {"removed", "deleted", "success", "ok"} or bool(
                    getattr(result, "removed", False)
                ):
                    removed_items += 1
                    restore_token = getattr(result, "restore_token", None)
                    if restore_token is not None:
                        self._research_bookmark_restore_tokens.append(restore_token)
            generic_codes: list[str] = []
            for stock_code, source_id, expected_source in legacy_rows:
                if stock_code not in bookmarked_codes and row_counts.get(stock_code, 0) <= 1:
                    generic_codes.append(stock_code)
                    continue
                result = precise_item_remover(
                    stock_code,
                    source_id,
                    expected_source,
                    **group_kwargs,
                )
                if str(getattr(result, "status", "") or "") == "removed":
                    removed_items += 1
            if generic_codes:
                removed_items += int(self.watchlist_service.remove_stocks(generic_codes, **group_kwargs))
            self.restore_research_bookmark_btn.setEnabled(
                bool(self._research_bookmark_restore_tokens)
            )
            self.restore_research_bookmark_btn.setVisible(
                bool(self._research_bookmark_restore_tokens)
            )
            if removed_items > 0:
                QMessageBox.information(self, "成功", f"已精確移除 {removed_items} 個項目")
                self._refresh_group_sidebar()
                self._load_watchlist()
                self.watchlistUpdated.emit()
            else:
                self._set_status_label("沒有項目符合精確移除條件。", level="warning")
        except Exception as e:
            QMessageBox.critical(self, "錯誤", f"移除股票失敗：\n{str(e)}")

    def _restore_last_research_bookmark(self) -> bool:
        if not self._group_is_available():
            self._set_status_label("目前組別無法核對；未還原收藏。", level="warning")
            return False
        if not self._research_bookmark_restore_tokens:
            return False
        restore = getattr(self.watchlist_service, "restore_research_bookmark", None)
        if not callable(restore):
            self._set_status_label("觀察清單服務不支援還原研究書籤。", level="error")
            return False
        token = self._research_bookmark_restore_tokens[-1]
        token_group = getattr(token, "watchlist_id", self._active_watchlist_id)
        if token_group != self._active_watchlist_id:
            self._set_status_label("請先切回原組別，再還原研究書籤。", level="warning")
            return False
        try:
            result = restore(token, **self._watchlist_group_kwargs(self._active_watchlist_id))
        except Exception as error:
            self._set_status_label(f"研究書籤還原失敗：{error}", level="error")
            return False
        status = str(getattr(result, "status", "") or "")
        if not (
            status in {"restored", "already_present", "added", "success", "ok"}
            or bool(getattr(result, "restored", False))
        ):
            self._set_status_label(
                str(getattr(result, "message", "研究書籤未能還原。")),
                level="warning",
            )
            return False
        self._research_bookmark_restore_tokens.pop()
        available = bool(self._research_bookmark_restore_tokens)
        self.restore_research_bookmark_btn.setEnabled(available)
        self.restore_research_bookmark_btn.setVisible(available)
        self._load_watchlist()
        self.watchlistUpdated.emit()
        self._set_status_label("已還原剛移除的精確研究書籤。", level="success")
        return True
    
    def _clear_watchlist(self):
        """清空觀察清單"""
        if not self._group_is_available():
            self._set_status_label("目前組別無法核對；未清空清單。", level="warning")
            return
        group_id = self._active_watchlist_id
        group_kwargs = self._watchlist_group_kwargs(group_id)
        rows: list[Mapping[str, object]] | None = None
        get_stocks = getattr(self.watchlist_service, "get_stocks", None)
        if callable(get_stocks):
            try:
                raw_rows = list(get_stocks(**group_kwargs))
                if any(not isinstance(row, Mapping) for row in raw_rows):
                    raise TypeError("觀察清單列格式無效")
                rows = [row for row in raw_rows if isinstance(row, Mapping)]
            except Exception as error:
                QMessageBox.critical(self, "錯誤", f"清空清單前無法核對來源列：\n{error}")
                return

        has_full_n_bookmark = bool(
            rows is not None
            and any(self._row_is_technical_universe_bookmark(row) for row in rows)
        )
        bookmark_ids: list[str] = []
        ordinary_rows: list[tuple[str, str, str]] = []
        if has_full_n_bookmark and rows is not None:
            for row in rows:
                if self._row_declares_research_bookmark(row):
                    bookmark_id = self._exact_research_bookmark_id_for_row(row)
                    if not bookmark_id:
                        self._set_status_label(
                            "候選池含無法核對的研究書籤；拒絕清空，避免按股票代碼刪除完整母體收藏。",
                            level="error",
                        )
                        return
                    if bookmark_id not in bookmark_ids:
                        bookmark_ids.append(bookmark_id)
                    continue
                stock_code = str(
                    row.get("stock_code", row.get("證券代號", "")) or ""
                ).strip()
                if not stock_code:
                    self._set_status_label(
                        "候選池含缺少股票代碼的一般列；拒絕清空完整母體收藏。",
                        level="error",
                    )
                    return
                source_value = row.get("source", row.get("來源", ""))
                source = source_value.strip() if isinstance(source_value, str) else ""
                source_id_value = row.get("source_id", "")
                source_id = (
                    source_id_value.strip()
                    if isinstance(source_id_value, str)
                    else ""
                )
                ordinary_rows.append((stock_code, source_id, source))

            if bookmark_ids and not callable(
                getattr(self.watchlist_service, "remove_research_bookmark", None)
            ):
                self._set_status_label(
                    "觀察清單服務不支援依精確身份移除研究收藏；未清空候選池。",
                    level="error",
                )
                return
            if ordinary_rows and not callable(
                getattr(self.watchlist_service, "remove_watchlist_item", None)
            ):
                self._set_status_label(
                    "觀察清單服務無法精確定位一般列；未清空完整母體收藏。",
                    level="error",
                )
                return

        reply = QMessageBox.question(
            self, "確認", 
            (
                "確定要清空整份觀察清單嗎？包含其他分頁及篩選隱藏的列。完整母體收藏會按 payload identity 精確移除，"
                "一般列也會逐列核對，不會按股票代碼刪除完整母體收藏。"
                if has_full_n_bookmark
                else "確定要清空整份觀察清單嗎？包含其他分頁及篩選隱藏的列，每日研究書籤也會一併移除；此操作無法復原。"
            ),
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply != QMessageBox.Yes:
            return
        if group_id != self._active_watchlist_id:
            self._set_status_label("組別已變更；未清空任何清單。", level="warning")
            return

        if has_full_n_bookmark:
            try:
                remove_bookmark = getattr(
                    self.watchlist_service, "remove_research_bookmark"
                )
                remove_item = getattr(self.watchlist_service, "remove_watchlist_item")
                removed_items = 0
                for bookmark_id in bookmark_ids:
                    result = remove_bookmark(bookmark_id, **group_kwargs)
                    status = str(getattr(result, "status", "") or "")
                    if status not in {"removed", "deleted", "success", "ok"} and not bool(
                        getattr(result, "removed", False)
                    ):
                        raise RuntimeError(
                            f"精確移除研究收藏失敗：{bookmark_id}（{status or 'unknown'}）"
                        )
                    removed_items += 1
                for stock_code, source_id, source in ordinary_rows:
                    result = remove_item(stock_code, source_id, source, **group_kwargs)
                    if str(getattr(result, "status", "") or "") != "removed":
                        raise RuntimeError(
                            f"一般列身份已變動或無法精確移除：{stock_code}"
                        )
                    removed_items += 1
                restore_available = bool(self._research_bookmark_restore_tokens)
                self.restore_research_bookmark_btn.setEnabled(restore_available)
                self.restore_research_bookmark_btn.setVisible(restore_available)
                QMessageBox.information(self, "成功", f"已清空候選池，共精確移除 {removed_items} 個項目")
                self._load_watchlist()
                self.watchlistUpdated.emit()
            except Exception as error:
                self._load_watchlist()
                QMessageBox.critical(self, "錯誤", f"清空清單未能完整完成：\n{error}")
            return
        
        try:
            # 取得所有股票代號
            stock_codes = self.watchlist_service.get_stock_codes(**group_kwargs)
            if stock_codes:
                self.watchlist_service.remove_stocks(stock_codes, **group_kwargs)
                QMessageBox.information(self, "成功", "已清空候選池")
                self._load_watchlist()
                self.watchlistUpdated.emit()
        except Exception as e:
            QMessageBox.critical(self, "錯誤", f"清空清單失敗：\n{str(e)}")
    
    def _load_selected_analysis(self, *_args):
        self._analysis_request_id += 1
        request_id = self._analysis_request_id
        selection = self.stocks_table.selectionModel()
        rows = selection.selectedRows() if selection else []
        if self.stocks_model is None or len(rows) != 1:
            self._preview_current_summary_result = None
            self._preview_current_error = None
            self._render_observation(None)
            self.stock_analysis_btn.setEnabled(False)
            self.latest_research_btn.setEnabled(False)
            self._set_source_choice_state(None)
            self._set_watchlist_focus_summary(
                count=(
                    self.stocks_model.rowCount()
                    if self._watchlist_load_succeeded and self.stocks_model is not None
                    else None
                ),
            )
            self.analysis_context_label.setText(
                "狀態：尚未選取｜決策日：未知｜資料日：未知｜來源：未知"
            )
            self.analysis_text.setPlainText("請選取一檔股票查看分析摘要。")
            self._update_selected_stock_preview(None)
            return
        self._preview_current_summary_result = None
        self._preview_current_error = None
        row = self.stocks_model.getDataFrame().iloc[rows[0].row()]
        self._render_observation(
            row,
            read_details=self._observation_dialog is None or self._observation_dialog.isVisible(),
        )
        code = str(row["證券代號"]).strip()
        if self._row_is_technical_universe_bookmark(row):
            self.stock_analysis_btn.setEnabled(False)
            self.latest_research_btn.setEnabled(False)
            self._set_source_choice_state(row)
            self.analysis_context_label.setText(
                "狀態：完整母體收藏｜決策日：未知｜資料日：未知｜來源：固定保存 pins"
            )
            self.analysis_text.setPlainText(
                "完整母體五規則結果由下方收藏控制項沿原 query 與 receipt typed reopen；"
                "不讀取 legacy 個股分析或最新來源。"
            )
            self._set_watchlist_focus_summary(
                row=row,
                status="完整母體收藏",
                message="請使用下方收藏控制項重開固定來源。",
            )
            self._update_selected_stock_preview(row)
            return
        source = row.get("source_id", "")
        legacy_source_id = source.strip() if isinstance(source, str) else ""
        identity = self._row_decision_identity(row, code)
        # typed candidate 的 exact result_id 才是保存結果讀取鍵；source_id
        # 可能只是 provider lineage，不能讓同股不同 result 共用同一個摘要。
        source_id = identity.result_id if identity.is_linked else legacy_source_id
        self.stock_analysis_btn.setEnabled(True)
        self.latest_research_btn.setEnabled(True)
        self._set_source_choice_state(row)
        self._set_watchlist_focus_summary(row=row)
        research_bookmark = row.get("research_bookmark")
        if self._row_is_composite_bookmark(row):
            exact_identity = self._exact_research_bookmark_id_for_row(row)
            self.stock_analysis_btn.setEnabled(bool(exact_identity))
            self.latest_research_btn.setEnabled(False)
            self._set_source_choice_state(row)
            self.analysis_context_label.setText("狀態：官方市場條件研究收藏｜來源：原查詢與全部固定來源身份")
            self.analysis_text.setPlainText(
                "此收藏須經專用研究重開功能核驗；不會轉成一般個股研究，也不會改讀最新來源。"
            )
            self._set_watchlist_focus_summary(
                row=row, status="官方市場條件研究收藏", message="請沿原查詢與保存來源精確重開。"
            )
            self._update_selected_stock_preview(row)
            return
        if self._row_declares_research_bookmark(row):
            context = self._context_from_row_bookmark(row, code)
            self.analysis_context_label.setText(
                self._bookmark_context_summary(research_bookmark, context)
            )
            self.analysis_text.setPlainText(
                self._research_bookmark_detail(research_bookmark, context)
            )
            self._update_selected_stock_preview(row)
            return
        self._update_selected_stock_preview(row)
        self._request_stock_summary(code, source_id, request_id)

    @staticmethod
    def _observation_identity(row) -> str:
        """本次視窗狀態固定於完整來源列；同股不同版本不得共用。"""
        fields = (
            "證券代號", "加入時間", "source", "source_id", "result_id",
            "decision_date", "source_snapshot_id", "source_snapshot_hash",
            "decision_identity", "research_bookmark", "備註",
        )
        return json.dumps({key: row.get(key, None) for key in fields}, sort_keys=True, ensure_ascii=False, default=str)

    def _sync_observation_buttons(self, *, enabled: bool, active_state: str | None = None) -> None:
        state_map = {
            "pending": self.pending_observation_button,
            "confirmed": self.confirm_observation_button,
            "deferred": self.later_observation_button,
        }
        for button in getattr(self, "_observation_buttons", ()):
            button.setEnabled(enabled)
        for state_key, state_btn in state_map.items():
            prev = state_btn.blockSignals(True)
            try:
                state_btn.setChecked(enabled and active_state == state_key)
            finally:
                state_btn.blockSignals(prev)

    def _open_observation_dialog(self) -> None:
        selected = self._selected_watchlist_row()
        if selected is not None and self._observation_dialog is not None:
            self._render_observation(selected[0])
            self._observation_dialog.open()

    def _render_observation(self, row, *, read_details: bool = True) -> None:
        self._observation_review = None
        self._sync_observation_buttons(enabled=False)
        self.observation_change_label.setText("較前變化：未知；沒有同源比較資料，不借最新行情。")
        if row is None:
            self.observation_reason_label.setText("收藏理由：尚未選取")
            state = "尚未選取"
        else:
            notes = row.get("備註", "")
            reason = notes.strip() if isinstance(notes, str) else ""
            if not reason:
                reason = "未提供；可查看原保存推薦理由或研究條件，不代作個人收藏理由。"
            self.observation_reason_label.setText(f"收藏理由：{reason}")
            state = "待核對；目前不可保存"
            pins = row.get("review_source_identity")
            getter = getattr(self.watchlist_service, "get_review_state", None)
            if not read_details:
                # 快覽沿已載入的同組快照，開啟詳情時再核對私人狀態及 revision。
                snapshot_row = self._review_snapshot_row_for_identity(pins) if type(pins) is WatchlistReviewSourceIdentity else None
                if snapshot_row is not None:
                    state = {
                        "pending": "待查看",
                        "confirmed": "已確認查看",
                        "deferred": "稍後查看",
                    }.get(snapshot_row.review_status, state)
            elif type(pins) is WatchlistReviewSourceIdentity and callable(getter):
                try:
                    review = getter(str(row.get("證券代號", "")), pins,
                                    **self._watchlist_group_kwargs(self._active_watchlist_id))
                    if type(review) is not WatchlistReviewState or review.source_identity != pins:
                        raise ValueError("私人查看狀態來源身份不一致")
                    self.observation_reason_label.setText(
                        f"收藏理由：{review.reason or '未提供'}"
                    )
                    snapshot = self._review_snapshot
                    if snapshot is not None and snapshot.revision is not None:
                        snapshot_row = self._review_snapshot_row_for_identity(pins)
                        if (
                            review.revision != snapshot.revision
                            or snapshot_row is None
                            or snapshot_row.review_status != review.state
                        ):
                            state = (
                                f"單列狀態 revision {review.revision} 與候選摘要 "
                                f"revision {snapshot.revision} 不一致；請刷新後再核對"
                            )
                        else:
                            self._observation_review = review
                            state = {
                                "pending": "待查看",
                                "confirmed": "已確認查看",
                                "deferred": "稍後查看",
                            }[review.state]
                            state += (
                                "（已啟用私人保存）"
                                if review.writable
                                else "（唯讀；未啟用私人保存）"
                            )
                            self._sync_observation_buttons(
                                enabled=bool(review.writable and review.revision is not None),
                                active_state=review.state,
                            )
                            comparer = getattr(
                                self.watchlist_service, "get_same_source_change", None
                            )
                            if (
                                review.revision is not None
                                and review.revision > 1
                                and callable(comparer)
                            ):
                                change = comparer(
                                    pins.stock_code,
                                    pins,
                                    before_revision=review.revision - 1,
                                    after_revision=review.revision,
                                    **self._watchlist_group_kwargs(self._active_watchlist_id),
                                )
                                self.observation_change_label.setText(
                                    f"較前保存變化：{change.message}"
                                )
                    else:
                        self._observation_review = review
                        state = {
                            "pending": "待查看",
                            "confirmed": "已確認查看",
                            "deferred": "稍後查看",
                        }[review.state]
                        state += (
                            "（已啟用私人保存）"
                            if review.writable
                            else "（唯讀；未啟用私人保存）"
                        )
                        if snapshot is not None and snapshot.revision is None:
                            state += "；單列另行讀取，可能較新（列表 revision 未提供）"
                        elif snapshot is None:
                            state += "；單列另行讀取，與候選表未做同版核對"
                        self._sync_observation_buttons(
                            enabled=bool(review.writable and review.revision is not None),
                            active_state=review.state,
                        )
                except Exception as exc:
                    self._observation_review = None
                    self._sync_observation_buttons(enabled=False)
                    state = f"來源／查看狀態不可核對：{str(exc).splitlines()[0]}"
        self._latest_observation_state_short = state.split("；", 1)[0] if row is not None else "尚未選取"
        self.observation_state_label.setText(f"查看狀態：{state}；不排程提醒、不改研究證據。")
        if hasattr(self, "preview_fact_review") and row is not None:
            short_state = self._latest_observation_state_short
            self.preview_fact_review.setText(short_state)
            if "待查看" in short_state:
                review_fg = MIDNIGHT_ANALYST.accent
            elif "已確認" in short_state:
                review_fg = MIDNIGHT_ANALYST.status_success
            elif "不可核對" in short_state or "不一致" in short_state or "待核對" in short_state:
                review_fg = MIDNIGHT_ANALYST.status_warning
            else:
                review_fg = MIDNIGHT_ANALYST.text_primary
            self.preview_fact_review.setStyleSheet(
                f"color: {review_fg}; font-size: 12px; font-weight: 700;"
            )

    def _edit_observation_reason(self) -> None:
        review = self._observation_review
        if review is None or not review.writable:
            return
        generation = self._analysis_request_id
        reason, accepted = QInputDialog.getText(self, "編輯收藏理由", "只保存私人收藏理由，不改原研究證據：", text=review.reason)
        if not accepted:
            self._set_status_label("已取消理由編輯；未保存。", level="info")
            return
        if generation != self._analysis_request_id or self._observation_review != review:
            self._set_status_label("選取來源已變動；未保存，請重新選取。", level="warning")
            return
        self._save_observation_review(reason, review.state, review)

    def _set_observation_state(self, state: str) -> None:
        if state not in {"pending", "confirmed", "deferred"}:
            return
        review = self._observation_review
        if review is None or not review.writable:
            self._sync_observation_buttons(enabled=False)
            return
        # 以最後一次核對的狀態呈現，保存並讀回成功後才更新選取。
        self._sync_observation_buttons(
            enabled=review.revision is not None, active_state=review.state
        )
        if state == review.state:
            return
        self._save_observation_review(review.reason, state, review)

    def _save_observation_review(self, reason, state, review: WatchlistReviewState) -> None:
        if not self._group_is_available():
            self._set_status_label("目前組別無法核對；未保存查看狀態。", level="warning")
            return
        selected = self._selected_watchlist_row()
        if selected is None:
            self._sync_observation_buttons(enabled=False)
            return
        row, code = selected
        if row.get("review_source_identity") != review.source_identity or review.revision is None:
            self._observation_review = None
            self._sync_observation_buttons(enabled=False)
            self._set_status_label("來源身份已變動；未保存。", level="warning")
            return
        snapshot = self._review_snapshot
        if snapshot is not None and snapshot.revision is not None:
            snapshot_row = self._review_snapshot_row_for_identity(
                review.source_identity
            )
            if (
                review.revision != snapshot.revision
                or snapshot_row is None
                or snapshot_row.review_status != review.state
            ):
                self._observation_review = None
                self._sync_observation_buttons(enabled=False)
                self.observation_state_label.setText(
                    "查看狀態：單列與候選摘要版本不一致；請刷新後再核對，未保存。"
                )
                self._set_status_label(
                    "候選摘要與單列狀態 revision 不一致；未保存，請刷新。",
                    level="warning",
                )
                return
        try:
            saved = self.watchlist_service.save_review_state(
                code, reason=reason, state=state, expected_revision=review.revision,
                sourcepins=review.source_identity,
                **self._watchlist_group_kwargs(self._active_watchlist_id),
            )
            if type(saved) is not WatchlistReviewState or saved.source_identity != review.source_identity:
                raise ValueError("保存回應身份不一致")
            # 原來源／bookmark 不變；同步重讀後精確定位本列，不選同股其他版本。
            self._load_watchlist()
            frame = self.stocks_model.getDataFrame() if self.stocks_model is not None else None
            verified = False
            if frame is not None:
                for index, candidate in frame.iterrows():
                    if candidate.get("review_source_identity") == review.source_identity:
                        row_index = int(index)
                        if self.stocks_table.isRowHidden(row_index):
                            snapshot_row = self._review_snapshot_row_for_identity(review.source_identity)
                            verified = (
                                self._review_snapshot is not None
                                and self._review_snapshot.revision == saved.revision
                                and snapshot_row is not None
                                and snapshot_row.review_status == saved.state
                                and self.watchlist_service.get_review_state(
                                    code, review.source_identity,
                                    **self._watchlist_group_kwargs(self._active_watchlist_id),
                                ) == saved
                            )
                        else:
                            self.stocks_table.selectRow(row_index)
                            verified = self._observation_review == saved
                        break
            if not verified:
                raise ValueError("已保存，但目前讀回未能核對同一 revision／理由／狀態")
            self._set_status_label("已保存並重讀私人理由／查看狀態；原研究證據未變更。", level="success")
        except Exception as exc:
            self._set_status_label(f"私人查看狀態保存／核對失敗：{str(exc).splitlines()[0]}；請重讀來源。", level="warning")

    @staticmethod
    def _row_decision_identity(row: object, stock_code: str) -> DecisionIdentity:
        """從 model row 讀 typed identity；legacy row 明確維持 unknown。"""

        raw = row.get("decision_identity", {}) if hasattr(row, "get") else {}
        if isinstance(raw, DecisionIdentity):
            try:
                return DecisionIdentity.from_mapping(raw, default_stock_code=stock_code)
            except (TypeError, ValueError):
                return DecisionIdentity(
                    stock_code=stock_code,
                    identity_status=IDENTITY_STATUS_CONFLICT,
                )
        if isinstance(raw, Mapping):
            try:
                return DecisionIdentity.from_mapping(raw, default_stock_code=stock_code)
            except (TypeError, ValueError):
                return DecisionIdentity(
                    stock_code=stock_code,
                    identity_status=IDENTITY_STATUS_CONFLICT,
                )
        return DecisionIdentity(stock_code=stock_code, identity_status=IDENTITY_STATUS_UNKNOWN)

    def _source_link_label(self, row: object) -> str:
        """來源連結只代表可追溯，不表示該股已入選或結果已通過驗證。"""
        code = str(row.get("證券代號", "") or "") if hasattr(row, "get") else ""
        identity = self._row_decision_identity(row, code)
        if identity.identity_status == IDENTITY_STATUS_CONFLICT:
            return "來源不一致，需核對"
        if identity.is_linked:
            return "已連結原推薦"
        return "未連結原推薦"

    @staticmethod
    def _has_research_bookmark(value: object) -> bool:
        if value is None:
            return False
        if isinstance(value, str):
            return bool(value.strip())
        if isinstance(value, Mapping):
            return True
        if isinstance(value, float):
            return not pd.isna(value)
        return True

    @staticmethod
    def _is_technical_universe_bookmark_payload(value: object) -> bool:
        return (
            isinstance(value, Mapping)
            and value.get("schema_version")
            == DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SCHEMA
        )

    @classmethod
    def _row_is_technical_universe_bookmark(cls, row: object) -> bool:
        if not hasattr(row, "get"):
            return False
        source = str(row.get("source", row.get("來源", "")) or "").strip()
        return (
            source == DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE
            or cls._is_technical_universe_bookmark_payload(
                row.get("research_bookmark")
            )
        )

    @classmethod
    def _exact_research_bookmark_id_for_row(cls, row: object) -> str:
        if cls._row_is_composite_bookmark(row):
            row_values = _watchlist_row_with_get(row)
            if row_values is None:
                return ""
            try:
                envelope = _decode_composite_envelope(
                    row_values.get("research_bookmark")
                )
                code = str(
                    row_values.get("證券代號", row_values.get("stock_code", "")) or ""
                ).strip()
                if (envelope.stock_code == code
                        and row_values.get("source") == envelope.source
                        and row_values.get("source_id") == _composite_envelope_identity(envelope)):
                    return _composite_envelope_identity(envelope)
            except (TypeError, ValueError):
                pass
            return ""
        if cls._row_is_technical_official_revenue_bookmark(row):
            try:
                return cls._decode_revenue_bookmark_row(row).bookmark_id
            except (TypeError, ValueError):
                return ""
        if cls._row_is_technical_official_ma_bookmark(row):
            try:
                from app_module.watchlist_service import decode_daily_market_research_bookmark as decode_saved
                ma_bookmark = decode_saved(row.get("research_bookmark"))
                if (
                    isinstance(ma_bookmark, DailyMarketTechnicalOfficialDispositionMaBookmarkV1)
                    and ma_bookmark.stock_code == str(row.get("證券代號", row.get("stock_code", ""))).strip()
                    and row.get("source") == ma_bookmark.source
                    and row.get("source_id") == ma_bookmark.bookmark_id
                ):
                    return ma_bookmark.bookmark_id
            except (TypeError, ValueError):
                pass
            return ""
        if cls._row_is_technical_official_bookmark(row):
            try:
                from app_module.watchlist_service import decode_daily_market_research_bookmark as decode_saved
                bookmark = decode_saved(row.get("research_bookmark"))
                if (
                    isinstance(bookmark, DailyMarketTechnicalOfficialDispositionBookmarkV1)
                    and bookmark.stock_code == str(row.get("證券代號", row.get("stock_code", ""))).strip()
                    and row.get("source") == bookmark.source
                    and row.get("source_id") == bookmark.bookmark_id
                ):
                    return bookmark.bookmark_id
            except (TypeError, ValueError):
                pass
            return ""
        """讀取列內既有的精確身份，不替 full-N payload 補舊欄位別名。"""

        if not hasattr(row, "get"):
            return ""
        payload = row.get("research_bookmark")
        if not isinstance(payload, Mapping):
            return ""
        if cls._is_technical_universe_bookmark_payload(payload):
            try:
                bookmark = DailyMarketTechnicalUniverseV4Bookmark.from_dict(payload)
            except Exception:
                return ""
            code = str(row.get("證券代號", row.get("stock_code", "")) or "").strip()
            source = str(row.get("source", row.get("來源", "")) or "").strip()
            source_id = str(row.get("source_id", "") or "").strip()
            if (
                bookmark.stock_code != code
                or source != DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE
                or source_id != bookmark.bookmark_identity_sha256
            ):
                return ""
            return bookmark.bookmark_identity_sha256
        if (
            str(row.get("source", row.get("來源", "")) or "").strip()
            == DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE
        ):
            return ""
        return str(payload.get("bookmark_id", "") or "").strip()

    @classmethod
    def _row_declares_research_bookmark(cls, row: object) -> bool:
        if not hasattr(row, "get"):
            return False
        if cls._has_research_bookmark(row.get("research_bookmark")):
            return True
        source = str(row.get("source", row.get("來源", "")) or "").strip()
        return source in {
            DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_RESEARCH_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2,
            DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SOURCE_V3,
            "technical_official_disposition_composite_research_bookmark",
            "technical_official_disposition_composite_research_bookmark_v2",
        }

    @staticmethod
    def _row_is_composite_bookmark(row: object) -> bool:
        row_values = _watchlist_row_with_get(row)
        if row_values is None:
            return False
        raw = row_values.get("research_bookmark")
        schema = raw.get("schema_version") if isinstance(raw, Mapping) else None
        return (
            row_values.get("source") in {
                "technical_official_disposition_composite_research_bookmark",
                "technical_official_disposition_composite_research_bookmark_v2",
            }
            or schema in {
                "daily-market-technical-official-disposition-composite-view-state.v1",
                "daily-market-technical-official-disposition-composite-view-state.v2",
            }
        )

    @staticmethod
    def _row_is_technical_official_revenue_bookmark(row: object) -> bool:
        if not hasattr(row, "get"):
            return False
        raw = row.get("research_bookmark")
        return (
            row.get("source") in (
                DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE,
                DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2,
                DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SOURCE_V3,
            )
            or isinstance(raw, Mapping)
            and isinstance(raw.get("schema_version"), str)
            and (
                raw.get("schema_version").startswith("daily-market-technical-official-disposition-revenue-bookmark.")
                or raw.get("schema_version").startswith("daily-market-technical-official-disposition-revenue-archived-bookmark.")
            )
        )

    @staticmethod
    def _decode_revenue_bookmark_row(row) -> DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1 | DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2 | DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3:
        from app_module.watchlist_service import decode_daily_market_research_bookmark as decode_saved
        bookmark = decode_saved(row.get("research_bookmark"))
        if (
            type(bookmark) not in (
                DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
                DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
                DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
            )
            or bookmark.stock_code != str(row.get("證券代號", row.get("stock_code", ""))).strip()
            or row.get("source") != bookmark.source
            or row.get("source_id") != bookmark.bookmark_id
        ):
            raise ValueError("月營收收藏與選取股票或來源不符")
        return bookmark

    @staticmethod
    def _row_is_technical_official_ma_bookmark(row: object) -> bool:
        if not hasattr(row, "get"):
            return False
        raw = row.get("research_bookmark")
        schema = raw.get("schema_version") if isinstance(raw, Mapping) else None
        return (
            row.get("source") == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE
            or isinstance(schema, str) and schema.startswith("daily-market-technical-official-disposition-ma-bookmark.")
        )

    @staticmethod
    def _row_is_technical_official_bookmark(row: object) -> bool:
        if not hasattr(row, "get"):
            return False
        raw = row.get("research_bookmark")
        return (
            row.get("source") == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_RESEARCH_BOOKMARK_SOURCE
            or isinstance(raw, dict) and raw.get("schema_version") == "daily-market-technical-official-disposition-bookmark.v1"
        )

    @staticmethod
    def _row_is_price_bookmark(row: object) -> bool:
        if not hasattr(row, "get"):
            return False
        raw = row.get("research_bookmark")
        return (
            row.get("source") == TECHNICAL_UNIVERSE_PRICE_BOOKMARK_SOURCE
            or isinstance(raw, dict) and raw.get("schema_version") == DAILY_MARKET_TECHNICAL_UNIVERSE_PRICE_BOOKMARK_V1_SCHEMA
        )

    @classmethod
    def _research_bookmark_row_label(cls, row: object) -> str:
        if not hasattr(row, "get"):
            return "書籤列格式錯誤；來源不可核驗"
        value = row.get("research_bookmark")
        if (WatchlistView._row_is_composite_bookmark(row)
                and not WatchlistView._has_research_bookmark(value)):
            return "官方市場條件研究收藏內容缺失；原來源不可核驗"
        if cls._row_is_composite_bookmark(row) and not cls._exact_research_bookmark_id_for_row(row):
            return "官方條件研究收藏與股票或來源身份不符；不可核驗"
        if (
            cls._row_is_technical_official_revenue_bookmark(row)
            and isinstance(value, Mapping)
            and isinstance(value.get("schema_version"), str)
            and value.get("schema_version").startswith(
                "daily-market-technical-official-disposition-revenue-archived-bookmark."
            )
            and not cls._exact_research_bookmark_id_for_row(row)
        ):
            return "封存月營收收藏與觀察清單股票或來源身份不符；不可核驗"
        if not cls._has_research_bookmark(value) and cls._row_declares_research_bookmark(row):
            if cls._row_is_technical_universe_bookmark(row):
                return "完整母體書籤內容缺失；來源不可核驗"
            return "書籤內容缺失；來源不可核驗"
        return cls._research_bookmark_label(value)

    @classmethod
    def _research_bookmark_label(cls, value: object) -> str:
        if not cls._has_research_bookmark(value):
            return "—"
        if not isinstance(value, Mapping):
            return "書籤格式錯誤；來源不可核驗"
        schema = str(value.get("schema_version", "") or "").strip()
        if schema in {
            "daily-market-technical-official-disposition-composite-view-state.v1",
            "daily-market-technical-official-disposition-composite-view-state.v2",
        }:
            try:
                envelope = _decode_composite_envelope(value)
                if isinstance(envelope, DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2):
                    return f"已收藏官方條件與價格研究｜股票 {envelope.stock_code}｜固定原來源"
                return f"已收藏官方市場條件研究｜股票 {envelope.stock_code}｜固定原來源"
            except (TypeError, ValueError):
                return "官方市場條件研究收藏無效；來源不可核驗"
        if schema == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SCHEMA_V3:
            try:
                bookmark = DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3.from_dict(value)
                return (
                    f"已保存封存月營收收藏｜股票 {bookmark.stock_code}｜"
                    f"範圍 {bookmark.source_scope}｜整體 {bookmark.availability_status}｜"
                    f"月營收 {bookmark.monthly_availability_status}｜"
                    f"歷史 PIT {'是' if bookmark.historical_pit_eligible else '否'}"
                )
            except (TypeError, ValueError):
                return "封存月營收研究收藏無效；來源不可核驗"
        if schema.startswith("daily-market-technical-official-disposition-revenue-archived-bookmark."):
            return f"封存月營收研究收藏版本不支援：{schema}；來源不可核驗"
        if schema in (DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V1, DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V2):
            try:
                bookmark = (DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2.from_dict(value) if schema == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V2 else DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1.from_dict(value))
                return f"已收藏均線／月營收／官方對照研究｜股票 {bookmark.stock_code}｜固定原來源"
            except (TypeError, ValueError):
                return "月營收研究收藏無效；來源不可核驗"
        if schema.startswith("daily-market-technical-official-disposition-ma-bookmark."):
            try:
                from app_module.watchlist_service import decode_daily_market_research_bookmark as decode_saved
                ma_bookmark = decode_saved(value)
                if not isinstance(ma_bookmark, DailyMarketTechnicalOfficialDispositionMaBookmarkV1):
                    raise ValueError("四均線官方對照收藏類型不符")
                return f"已收藏四均線／官方對照研究｜股票 {ma_bookmark.stock_code}｜固定原來源"
            except (TypeError, ValueError):
                return "四均線官方對照收藏無效；來源不可核驗"
        if schema == "daily-market-technical-official-disposition-bookmark.v1":
            try:
                from app_module.watchlist_service import decode_daily_market_research_bookmark as decode_saved
                bookmark = decode_saved(value)
                if not isinstance(bookmark, DailyMarketTechnicalOfficialDispositionBookmarkV1):
                    raise ValueError("官方對照收藏類型不符")
                return f"已收藏官方市場／處置研究｜股票 {bookmark.stock_code}｜固定原來源"
            except (TypeError, ValueError):
                return "官方對照收藏無效；來源不可核驗"
        if schema == ORIGINAL_STOCK_RANKING_BOOKMARK_SCHEMA:
            try:
                decoded = decode_daily_market_research_bookmark(value)
                rank_context = decoded.rank_context
            except Exception as exc:
                code = str(getattr(exc, "code", "") or "").strip()
                return f"原排名書籤無效；來源不可核驗：{code or type(exc).__name__}"
            period = "週" if rank_context.period == "week" else "日"
            direction = "強勢 Top" if rank_context.direction == "strong" else "弱勢 Bottom"
            return (
                f"已收藏原排名｜{period}／{direction}｜第 {rank_context.selected_rank} 名｜"
                f"決策日 {rank_context.decision_date}"
            )
        if schema == DAILY_MARKET_TECHNICAL_UNIVERSE_PRICE_BOOKMARK_V1_SCHEMA:
            try:
                price_bookmark = DailyMarketTechnicalUniversePriceBookmarkV1.from_dict(value)
            except (TypeError, ValueError):
                return "價格研究收藏無效；原來源不可核驗"
            return (
                f"已收藏原價格條件研究｜股票 {price_bookmark.stock_code}｜"
                f"價格日 {price_bookmark.selected.observation_date or '未知'}｜"
                f"ID {price_bookmark.bookmark_id[:12]}"
            )
        if schema == DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SCHEMA:
            try:
                bookmark = DailyMarketTechnicalUniverseV4Bookmark.from_dict(value)
                decision_date = bookmark.origin_query.decision_date.isoformat()
            except Exception as exc:
                code = str(getattr(exc, "code", "") or "").strip()
                return f"完整母體書籤無效；來源不可核驗：{code or type(exc).__name__}"
            return (
                f"已收藏完整母體技術研究｜決策日 {decision_date}｜"
                f"股票 {bookmark.stock_code}｜ID {bookmark.bookmark_identity_sha256[:12]}"
            )
        if schema != "daily-market-research-bookmark.v1":
            return f"書籤版本不支援：{schema or '未提供'}"
        required = (
            "bookmark_id",
            "payload_sha256",
            "query_sha256",
            "filter_state",
            "stock_code",
            "source_snapshot_id",
            "source_snapshot_hash",
            "decision_date",
            "snapshot_root",
            "cohort_id",
            "condition_keys",
            "combine_mode",
            "method_contracts_sha256",
            "context",
        )
        missing = [key for key in required if key not in value or value[key] in (None, "")]
        if missing:
            return "書籤資料不完整；來源不可核驗"
        decision_date = str(value.get("decision_date", "未知"))
        cohort_id = str(value.get("cohort_id", "未提供"))
        return f"已收藏｜日期 {decision_date}｜cohort {cohort_id}"

    def _context_from_row_bookmark(
        self,
        row: object,
        expected_stock_code: str,
        *,
        report_error: bool = True,
    ) -> ResearchStockContextDTO | None:
        def fail(message: str, *, level: str = "error") -> None:
            if report_error:
                self._set_status_label(message, level=level)

        bookmark = row.get("research_bookmark") if hasattr(row, "get") else None
        if self._row_is_technical_universe_bookmark(row):
            fail(
                "完整母體技術收藏需由下方收藏控制項 typed reopen；不會轉入舊每日研究或最新來源路徑。",
                level="warning",
            )
            return None
        if not isinstance(bookmark, Mapping):
            fail(
                "每日研究書籤內容缺失或格式錯誤；已拒絕下鑽，請勿改用手動來源。",
            )
            return None
        schema = bookmark.get("schema_version")
        if (
            schema == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SCHEMA_V3
            or isinstance(schema, str)
            and schema.startswith(
                "daily-market-technical-official-disposition-revenue-archived-bookmark."
            )
        ):
            fail(
                "封存月營收收藏須沿專用封存 recipe／固定來源重開；不轉入一般研究或最新來源路徑。",
                level="warning",
            )
            return None
        bookmark_id = str(bookmark.get("bookmark_id", "") or "").strip()
        if not bookmark_id:
            fail(
                "每日研究書籤缺少精確身份；已拒絕下鑽，請勿改用手動來源。",
            )
            return None
        if bookmark.get("schema_version") == ORIGINAL_STOCK_RANKING_BOOKMARK_SCHEMA:
            getter = getattr(
                self.watchlist_service,
                "get_rank_research_bookmark_context",
                None,
            )
            if not callable(getter):
                fail("觀察清單服務無法讀回原排名收藏；已拒絕下鑽。")
                return None
            db_path = self._rank_bookmark_db_path()
            if not db_path:
                fail("沒有可核驗原排名收藏來源的資料庫路徑；已拒絕下鑽。")
                return None
            try:
                read_result = getter(bookmark_id, db_path=db_path,
                                     **self._watchlist_group_kwargs(self._active_watchlist_id))
            except Exception as error:
                fail(f"原排名收藏讀回失敗；已拒絕下鑽：{error}")
                return None
            status = str(getattr(read_result, "status", "") or "")
            if status != "loaded":
                code = str(getattr(read_result, "code", "") or status or "source_refused")
                message = str(
                    getattr(read_result, "message", "")
                    or self._rank_bookmark_status_text(status, code)
                )
                fail(f"原排名收藏 {self._rank_bookmark_status_text(status, code)}；{message}")
                return None
            context = getattr(read_result, "context", None)
            exact_source_id = str(getattr(read_result, "source_id", "") or "")
            if (
                exact_source_id != bookmark_id
                or not self._bookmark_context_matches_record(
                    context, bookmark, expected_stock_code
                )
            ):
                fail("原排名收藏回傳的精確 source_id／股票／版本與此列不一致；已拒絕下鑽。")
                return None
            returned_bookmark = getattr(read_result, "bookmark", None)
            to_dict = getattr(returned_bookmark, "to_dict", None)
            if callable(to_dict):
                try:
                    if dict(to_dict()) != dict(bookmark):
                        fail("原排名收藏 payload 與服務讀回身份不一致；已拒絕下鑽。")
                        return None
                except Exception as error:
                    fail(f"原排名收藏 payload 無法精確比較；已拒絕下鑽：{error}")
                    return None
            return context
        getter = getattr(self.watchlist_service, "get_research_bookmark_context", None)
        if not callable(getter):
            fail("觀察清單服務無法讀回每日研究書籤；已拒絕下鑽。")
            return None
        try:
            context = getter(bookmark_id, **self._watchlist_group_kwargs(self._active_watchlist_id))
        except Exception as error:
            fail(f"每日研究書籤無效或不支援，已拒絕下鑽：{error}")
            return None
        if context is None:
            fail("每日研究書籤不存在或來源已撤回；已拒絕下鑽。")
            return None
        if not self._bookmark_context_matches_record(
            context, bookmark, expected_stock_code
        ):
            fail("讀回的每日研究書籤與此列來源身份不一致；已拒絕下鑽。")
            return None
        return context

    @staticmethod
    def _bookmark_context_matches_record(
        context: object,
        bookmark: Mapping[str, object],
        expected_stock_code: str,
    ) -> bool:
        if bookmark.get("schema_version") == DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SCHEMA:
            return False
        if not isinstance(context, ResearchStockContextDTO):
            return False
        if bookmark.get("schema_version") == ORIGINAL_STOCK_RANKING_BOOKMARK_SCHEMA:
            try:
                decoded = decode_daily_market_research_bookmark(bookmark)
                decoded_payload = decoded.to_dict()
                expected_context = decoded.context
            except Exception:
                return False
            return (
                decoded_payload == dict(bookmark)
                and context == expected_context
                and context.stock_code == expected_stock_code
                and context.source_kind == "original_stock_ranking_bookmark"
                and context.source_workspace == "watchlist"
                and context.source_id == str(bookmark.get("bookmark_id", "") or "")
                and context.rank_context is not None
                and context.rank_context.selected_stock_code == expected_stock_code
                and context.result_id == ""
            )
        context_values = {
            "stock_code": context.stock_code,
            "source_kind": context.source_kind,
            "source_workspace": context.source_workspace,
            "source_id": context.source_id,
            "result_id": context.result_id,
            "decision_date": context.decision_date,
            "data_date": context.data_date,
            "source_snapshot_id": context.source_snapshot_id,
            "source_snapshot_hash": context.source_snapshot_hash,
            "daily_snapshot_root": context.daily_snapshot_root,
            "daily_snapshot_cohort_id": context.daily_snapshot_cohort_id,
            "daily_snapshot_condition_keys": context.daily_snapshot_condition_keys,
            "daily_snapshot_combine_mode": context.daily_snapshot_combine_mode,
        }
        condition_keys = bookmark.get("condition_keys", ())
        if isinstance(condition_keys, str):
            expected_conditions = ",".join(
                part.strip() for part in condition_keys.split(",") if part.strip()
            )
        else:
            expected_conditions = ",".join(
                str(part).strip() for part in (condition_keys or ()) if str(part).strip()
            )
        expected = {
            "stock_code": expected_stock_code,
            "source_kind": "daily_market_research_snapshot",
            "source_workspace": "watchlist",
            "source_id": str(bookmark.get("bookmark_id", "") or ""),
            "result_id": "",
            "decision_date": str(bookmark.get("decision_date", "") or ""),
            "data_date": str(bookmark.get("data_date", "") or ""),
            "source_snapshot_id": str(bookmark.get("source_snapshot_id", "") or ""),
            "source_snapshot_hash": str(bookmark.get("source_snapshot_hash", "") or ""),
            "daily_snapshot_root": str(bookmark.get("snapshot_root", "") or ""),
            "daily_snapshot_cohort_id": str(bookmark.get("cohort_id", "") or ""),
            "daily_snapshot_condition_keys": expected_conditions,
            "daily_snapshot_combine_mode": str(
                bookmark.get("combine_mode", "") or ""
            ).upper(),
        }
        for field_name, expected_value in expected.items():
            actual_value = str(context_values[field_name] or "").strip()
            expected_text = str(expected_value or "").strip()
            if field_name == "data_date" and not actual_value:
                # StockResearchReport may clear the first-read data date while
                # retaining its exact bookmark source identity.
                continue
            if actual_value != expected_text:
                return False
        return True

    @classmethod
    def _bookmark_context_summary(
        cls, bookmark: object, context: ResearchStockContextDTO | None
    ) -> str:
        if context is None:
            return "狀態：書籤無法核驗｜決策日：未知｜資料日：未知｜來源：拒絕比較"
        return (
            "狀態：每日研究收藏｜"
            f"決策日：{context.decision_date or '未知'}｜"
            f"資料日：{context.data_date or '未知'}｜"
            "來源：固定於原始快照"
        )

    @staticmethod
    def _research_bookmark_detail(
        bookmark: object, context: ResearchStockContextDTO | None
    ) -> str:
        if (
            isinstance(bookmark, Mapping)
            and bookmark.get("schema_version")
            == DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SCHEMA
        ):
            return "完整母體技術收藏需由下方 typed reopen 控制項重開；不轉入舊每日研究 context。"
        if context is None or not isinstance(bookmark, Mapping):
            return "書籤格式無效、不支援或已無法讀回；不會改用手動或最新來源。"
        if bookmark.get("schema_version") == ORIGINAL_STOCK_RANKING_BOOKMARK_SCHEMA:
            rank = context.rank_context
            if rank is None:
                return "原排名收藏缺少 typed rank context；來源不可核驗，不會自動改用最新來源。"
            return "\n".join(
                (
                    f"{context.stock_code}｜原始排名唯讀收藏",
                    f"模式：{'週' if rank.period == 'week' else '日'}／"
                    f"{'強勢 Top' if rank.direction == 'strong' else '弱勢 Bottom'}｜"
                    f"原名次：{rank.selected_rank}",
                    f"決策日：{rank.decision_date}｜比較日：{rank.comparison_date} → {rank.latest_date}",
                    f"實際比較窗口：{'、'.join(rank.comparison_window_dates)}｜規則：{rank.comparison_window_rule}",
                    f"排名來源 ID：{rank.rank_snapshot_id}｜排名來源 SHA-256：{rank.source_hash}",
                    f"父快照 ID：{rank.parent_snapshot_id}｜父快照 SHA-256：{rank.parent_snapshot_hash}",
                    f"研究母體 SHA-256：{rank.research_universe_sha256}",
                    f"方法／版本：{rank.method_name} {rank.method_version}｜方法契約 SHA-256：{rank.method_contract_sha256}",
                    f"引擎 SHA-256：{rank.engine_file_sha256}｜來源 schema SHA-256：{rank.source_schema_sha256}",
                    f"收藏完整性 SHA-256：{bookmark.get('payload_sha256', '未提供')}｜查詢 SHA-256：{bookmark.get('query_sha256', '未提供')}",
                    "開啟時只重驗此收藏固定的 rank manifest；publisher numeric score 未公開。",
                )
            )
        methods = bookmark.get("method_contracts", {})
        try:
            methods_text = json.dumps(
                methods, ensure_ascii=False, sort_keys=True, default=str
            )
        except (TypeError, ValueError):
            methods_text = str(methods)
        return "\n".join(
            (
                f"{context.stock_code}｜每日研究唯讀書籤",
                f"決策日：{context.decision_date}｜資料日：{context.data_date or '未提供'}",
                f"來源 manifest：{context.source_snapshot_id}",
                f"來源 hash：{context.source_snapshot_hash}",
                f"書籤完整性 hash：{bookmark.get('payload_sha256', '未提供')}",
                f"快照身份 hash：{bookmark.get('snapshot_identity_sha256', '未提供')}",
                f"輸入指紋 hash：{bookmark.get('input_fingerprint_sha256', '未提供')}",
                f"cohort：{context.daily_snapshot_cohort_id}",
                f"條件：{context.daily_snapshot_condition_keys}｜組合：{context.daily_snapshot_combine_mode}",
                f"結果篩選：{bookmark.get('filter_state', '未提供')}",
                f"排序偏好：{bookmark.get('sort_key', '未提供')}｜"
                f"降冪：{'是' if bookmark.get('descending') is True else '否'}",
                f"方法契約：{methods_text}",
                f"方法契約 hash：{bookmark.get('method_contracts_sha256', '未提供')}",
                f"query hash：{bookmark.get('query_sha256', '未提供')}",
                "開啟時只使用此書籤固定來源。",
            )
        )

    def _set_source_choice_state(self, row: object | None) -> None:
        """顯示 legacy row 的 explicit source selection path。"""

        button = getattr(self, "choose_source_btn", None)
        if button is None:
            return
        if row is None or not hasattr(row, "get"):
            button.setVisible(False)
            button.setEnabled(False)
            return
        code = str(row.get("證券代號", "") or "").strip()
        if self._row_is_technical_universe_bookmark(row):
            button.setVisible(False)
            button.setEnabled(False)
            return
        identity = self._row_decision_identity(row, code)
        needs_choice = bool(code) and not identity.is_linked
        button.setVisible(needs_choice)
        button.setEnabled(needs_choice and callable(getattr(self.analysis_service, "list_saved_sources", None)))

    def _selected_watchlist_row(self) -> tuple[object, str] | None:
        model = self.stocks_model
        selection = self.stocks_table.selectionModel()
        rows = selection.selectedRows() if selection else []
        if model is None or len(rows) != 1:
            return None
        frame = model.getDataFrame()
        row_number = rows[0].row()
        if row_number < 0 or row_number >= len(frame):
            return None
        row = frame.iloc[row_number]
        return row, str(row.get("證券代號", "") or "").strip()

    def _saved_source_options(self, stock_code: str) -> list[dict[str, str]]:
        service = self.analysis_service
        list_sources = getattr(service, "list_saved_sources", None)
        code = str(stock_code or "").strip()
        if not callable(list_sources) or not code:
            return []
        try:
            cutoff = datetime.now(ZoneInfo("Asia/Taipei")).date()
            values = list_sources(code, as_of_date=cutoff)
        except Exception as error:
            logger.warning("[WatchlistView] 讀取保存結果選項失敗：%s", error)
            return []
        return [item for item in values if isinstance(item, dict) and item.get("result_id")]

    def _choose_recommendation_source(self) -> None:
        if not self._group_is_available():
            self._set_status_label("目前組別無法核對；未連結推薦來源。", level="warning")
            return
        selected = self._selected_watchlist_row()
        if selected is None:
            self._set_status_label("請先選取一檔 legacy 候選。", level="info")
            return
        row, code = selected
        if not code:
            return
        options = self._saved_source_options(code)
        if not options:
            self._set_status_label(
                "目前沒有可選的保存推薦結果；請先到推薦分析保存原始結果。",
                level="warning",
            )
            return
        labels = []
        for item in options:
            membership = item.get("membership_status")
            pinned_dates = (
                f"決策日 {item.get('decision_date') or '未提供'}｜"
                f"資料日 {item.get('data_date') or '未提供'}"
            )
            if membership == "not_in_result":
                detail = (
                    f"同股明列未入選：{item.get('screening_reason') or '未提供原因'}｜"
                    f"{pinned_dates}"
                )
            elif membership == "saved":
                detail = f"此股已入選｜{pinned_dates}"
            else:
                detail = "來源待驗證"
            labels.append(
                f"{item['result_id']}｜{item.get('result_name') or '未命名結果'}｜{detail}"
            )
        selected_label, accepted = QInputDialog.getItem(
            self,
            "選擇同股保存來源",
            f"為 {code} 明確選取同股保存結果；未入選紀錄只作排除證據，不代表推薦：",
            labels,
            0,
            False,
        )
        if not accepted or selected_label not in labels:
            return
        source = options[labels.index(selected_label)]
        result_id = str(source["result_id"]).strip()
        if self.analysis_service is None:
            self._set_status_label("保存分析服務尚未配置；未寫入來源。", level="error")
            return
        cutoff = datetime.now(ZoneInfo("Asia/Taipei")).date()
        try:
            analysis = self.analysis_service.fetch(code, result_id, cutoff)
        except Exception as error:
            self._set_status_label(f"無法驗證來源內容；未寫入來源：{error}", level="error")
            return
        analysis_date = str(
            getattr(analysis, "decision_date", "")
            or getattr(analysis, "analysis_date", "")
        ).strip()
        try:
            parsed_date = date.fromisoformat(analysis_date)
        except ValueError:
            parsed_date = None
        status = str(getattr(analysis, "status", "") or "")
        current_identity = (
            status,
            analysis_date,
            str(getattr(analysis, "data_date", "") or "").strip(),
            str(getattr(analysis, "source_id", "") or "").strip(),
            str(getattr(analysis, "source_snapshot_id", "") or "").strip(),
            str(getattr(analysis, "source_snapshot_hash", "") or "").strip(),
        )
        selected_identity = tuple(
            str(source.get(field_name, "") or "").strip()
            for field_name in (
                "membership_status",
                "decision_date",
                "data_date",
                "source_id",
                "source_snapshot_id",
                "source_snapshot_hash",
            )
        )
        exact_membership = status == "saved" or (
            status == "not_in_result"
            and bool(str(getattr(analysis, "reasons", "") or "").strip())
        )
        if (
            str(getattr(analysis, "stock_code", "") or "").strip() != code
            or str(getattr(analysis, "result_id", "") or "").strip() != result_id
            or current_identity != selected_identity
            or not exact_membership
            or parsed_date is None
            or parsed_date.isoformat() != analysis_date
            or parsed_date > cutoff
        ):
            self._set_status_label(
                "來源與目前股票、決策日或保存內容不一致；未寫入來源，請重新載入清單。",
                level="warning",
            )
            return
        source_snapshot_id = str(getattr(analysis, "source_snapshot_id", "") or "").strip()
        source_snapshot_hash = str(getattr(analysis, "source_snapshot_hash", "") or "").strip()
        if source_snapshot_id == result_id:
            source_snapshot_id = ""
        if source_snapshot_hash == result_id:
            source_snapshot_hash = ""
        identity = DecisionIdentity(
            result_id=result_id,
            stock_code=code,
            source_snapshot_id=source_snapshot_id,
            source_snapshot_hash=source_snapshot_hash,
            decision_date=analysis_date,
        )
        source_value = row.get("source_id", "")
        expected_source_id = source_value.strip() if isinstance(source_value, str) else ""
        binder = getattr(self.watchlist_service, "bind_stock_decision_identity", None)
        if not callable(binder):
            self._set_status_label("目前候選池服務不支援來源綁定。", level="error")
            return
        try:
            bound = binder(
                code,
                identity,
                expected_source_id=expected_source_id,
                **self._watchlist_group_kwargs(self._active_watchlist_id),
            )
        except Exception as error:
            self._set_status_label(f"原推薦來源綁定失敗：{error}", level="error")
            return
        if not bound:
            self._set_status_label(
                "無法唯一定位此候選；未寫入來源，請先處理同股多列的既有 identity。",
                level="warning",
            )
            return
        self._load_watchlist()
        if status == "not_in_result":
            message = (
                f"已連結 {code} → {result_id} 的同股篩選紀錄；此股明列未入選，"
                "只保留排除證據，不會當成推薦。"
            )
        else:
            message = f"已驗證並連結 {code} → {result_id}；後續研究沿用此同股來源。"
        self._set_status_label(message, level="success")
        # 重載後依 exact result_id 定位該列，避免同股不同結果回到第一列。
        self.select_stock(code, result_id)

    def _request_stock_summary(self, code, source_id, request_id):
        if self.analysis_service is None:
            self.analysis_context_label.setText(
                f"狀態：研究中｜決策日：未知｜資料日：未知｜來源：未配置"
            )
            self.analysis_text.setPlainText(f"{code}｜分析來源尚未配置；可使用個股主力流向入口。")
            return
        self.analysis_context_label.setText(
            f"狀態：讀取中｜決策日：未知｜資料日：未知｜來源：{source_id or '未標示'}"
        )
        self.analysis_text.setPlainText(f"{code}｜正在讀取已保存分析…")
        service = self.analysis_service
        cutoff = datetime.now(ZoneInfo("Asia/Taipei")).date()
        worker = TaskWorker(lambda: service.fetch(code, source_id, cutoff))
        self._analysis_worker = worker
        worker.finished.connect(lambda result: self._show_selected_analysis(request_id, result))
        worker.error.connect(lambda error: self._show_analysis_error(request_id, error))
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _preview_universe_stocks(self):
        self._analysis_request_id += 1
        self.analysis_text.clear()
        self.universe_stock_list.clear()
        self.universe_preview_status.setText("請先選取已保存的代碼清單，以預覽其中個股。")
        selected = self.universe_list.currentItem()
        if selected is None or self.universe_service is None:
            return
        try:
            universe = self.universe_service.load_watchlist(selected.data(Qt.UserRole))
            if universe is None:
                self.universe_preview_status.setText("無法讀取所選代碼清單；請重新整理。")
                return
            codes = [str(code).strip() for code in universe.codes]
            self.universe_preview_status.setText(f"已選代碼清單：{len(codes)} 筆股票代碼。" if codes else "所選代碼清單沒有股票。")
            names = self._query_stock_names(codes)
            for code in codes:
                item = QListWidgetItem(f"{code} {names.get(code, '')}")
                item.setData(Qt.UserRole, code)
                item.setData(Qt.UserRole + 1, names.get(code, ""))
                self.universe_stock_list.addItem(item)
        except Exception as error:
            self.universe_preview_status.setText("代碼清單預覽讀取失敗；請重新整理。")
            self.analysis_text.setPlainText(f"清單預覽讀取失敗：{error}")

    def _select_universe_stock(self, current, _previous):
        self._analysis_request_id += 1
        self._universe_summary_id = self._analysis_request_id
        if current is not None:
            self.universe_preview_status.setToolTip("")
            code = str(current.data(Qt.UserRole))
            data = getattr(self.window(), "research_data", None)
            row = data.stocks.get(code) if data is not None else None
            if row:
                from ui_qt.widgets.research_digest import fmt, pct
                day = str(data.market.get("day") or "日期未知")
                if len(day) == 8 and day.isdigit():
                    day = f"{day[:4]}-{day[4:6]}-{day[6:]}"
                self.universe_preview_status.setText(
                    f"{current.text().strip()}　{day} 收盤 {fmt(row.get('p'))}　"
                    f"漲跌 {pct(row.get('ch'))}　近五日 {pct(row.get('w'))}　成交 {fmt(row.get('v'), 0)} 張"
                )
                self.universe_preview_status.setToolTip("本機最新日線，與保存清單時的行情可能不同。")
                return
            self.universe_preview_status.setText(
                f"{current.text().strip()}　" + ("正在讀取保存摘要…" if self.analysis_service is not None
                                             else "尚未設定摘要來源，雙擊可開啟個股研究。")
            )
            self._request_stock_summary(str(current.data(Qt.UserRole)), "", self._analysis_request_id)

    def _show_selected_analysis(self, request_id, result):
        if request_id != self._analysis_request_id:
            return
        status = str(getattr(result, "status", "unavailable") or "unavailable")
        status_label = {
            "saved": "研究／等待",
            "not_in_result": "研究／未入選",
            "missing": "資料缺漏",
            "unavailable": "不可用",
        }.get(status, "研究中")
        if request_id == getattr(self, "_universe_summary_id", None):
            item = self.universe_stock_list.currentItem()
            if item and item.data(Qt.UserRole) == result.stock_code:
                day = getattr(result, "decision_date", "") or result.analysis_date
                message = " ".join(str(result.message or "").split())
                title = f"{item.text().strip()}　{status_label}" + (f" · {day}" if day else "")
                if status in ("missing", "unavailable"):
                    self.universe_preview_status.setText(f"{item.text().strip()}　暫無可用行情摘要，雙擊開啟個股研究。")
                else:
                    self.universe_preview_status.setText(title + ("　" + message[:70] + ("…" if len(message)>70 else "") if message else ""))
                self.universe_preview_status.setToolTip(message)
        self.analysis_context_label.setText(
            f"狀態：{status_label}｜決策日：{getattr(result, 'decision_date', '') or getattr(result, 'analysis_date', '') or '未知'}"
            f"｜資料日：{getattr(result, 'data_date', '') or '未知'}"
            f"｜來源：{getattr(result, 'result_id', '') or getattr(result, 'source_id', '') or '未標示'}"
        )
        selected = self._selected_watchlist_row()
        if selected is not None and str(getattr(result, "stock_code", "")).strip() == selected[1]:
            self._set_watchlist_focus_summary(
                row=selected[0],
                status=status_label,
                message=str(getattr(result, "message", "") or "").strip(),
            )
            self._update_selected_stock_preview(selected[0], summary_result=result)
        lines = [result.stock_code, result.message]
        if result.analysis_date:
            lines.append(f"分析日期：{result.analysis_date}｜來源：{result.result_id}")
        if getattr(result, "data_date", "") and result.data_date != result.analysis_date:
            lines.append(f"資料日期：{result.data_date}")
        if getattr(result, "profile_id", ""):
            profile = result.profile_id
            if getattr(result, "profile_version", ""):
                profile += f"（{result.profile_version}）"
            lines.append(f"Profile：{profile}")
        if result.status == "saved":
            lines.extend([f"當時收盤價：{result.close_price}｜推薦總分：{result.score}", f"推薦理由：{result.reasons}"])
        presentation = self.presentation_service.from_watchlist_analysis(result)
        lines.extend(["", "共用呈現契約（唯讀）：", format_decision_presentation(presentation)])
        self.analysis_text.setPlainText("\n".join(lines))

    def _show_analysis_error(self, request_id, error):
        if request_id == self._analysis_request_id:
            if request_id == getattr(self, "_universe_summary_id", None):
                self.universe_preview_status.setText("摘要讀取失敗，雙擊仍可開啟個股研究。")
            self.analysis_context_label.setText(
                "狀態：讀取失敗｜決策日：未知｜資料日：未知｜來源：未知"
            )
            self.analysis_text.setPlainText(f"分析讀取失敗：{str(error).splitlines()[0]}")
            selected = self._selected_watchlist_row()
            if selected is not None:
                err_line = str(error).splitlines()[0]
                self._set_watchlist_focus_summary(
                    row=selected[0],
                    status="讀取失敗",
                    message=err_line,
                )
                self._update_selected_stock_preview(selected[0], error_message=err_line)

    def closeEvent(self, event):
        self.begin_shutdown()
        super().closeEvent(event)

    def begin_shutdown(self) -> bool:
        """使載入／分析結果失效，並合作取消背景工作及收藏控制項。"""

        if not self._shutdown_started:
            self._shutdown_started = True
            self._analysis_request_id += 1
            self._watchlist_load_generation += 1
            self._universe_load_generation += 1
            for worker in tuple(self._watchlist_load_workers):
                if worker.isRunning():
                    worker.cancel(cooperative=True, wait=False)
            for worker in tuple(self._universe_load_workers):
                if worker.isRunning():
                    worker.cancel(cooperative=True, wait=False)
            preview = getattr(self, "current_stock_preview", None)
            if preview is not None:
                preview.begin_shutdown()
        strip_finished = True
        if hasattr(self, "watchlist_visual_strip") and hasattr(self.watchlist_visual_strip, "begin_shutdown"):
            strip_result = self.watchlist_visual_strip.begin_shutdown()
            strip_finished = True if strip_result is None else bool(strip_result)
        watchlist_finished = not any(w.isRunning() for w in tuple(self._watchlist_load_workers))
        universe_finished = not any(w.isRunning() for w in tuple(self._universe_load_workers))
        technical_finished = self.technical_bookmark_controls.begin_shutdown()
        price_finished = self.price_bookmark_controls.begin_shutdown()
        controls = self.personal_h20_bookmark_controls
        h20_finished = controls.begin_shutdown() if controls is not None else True
        return (
            technical_finished
            and h20_finished
            and price_finished
            and strip_finished
            and watchlist_finished
            and universe_finished
        )

    def _open_stock_analysis(self, _checked=False):
        """以畫面排序後的選取列傳送股票代號與來源脈絡。"""
        selection = self.stocks_table.selectionModel()
        rows = selection.selectedRows() if selection else []
        if self.stocks_model is None or len(rows) != 1:
            self._set_status_label("請選取一檔股票查看個股研究報告", level="info")
            return
        frame = self.stocks_model.getDataFrame()
        row = frame.iloc[rows[0].row()]
        code = str(row["證券代號"]).strip()
        if self._row_is_composite_bookmark(row):
            row_values = _watchlist_row_with_get(row)
            if row_values is None:
                self._set_status_label("官方市場條件研究收藏列格式無法核驗。", level="warning")
                return
            try:
                envelope = _decode_composite_envelope(
                    row_values.get("research_bookmark")
                )
                if (envelope.stock_code != code
                        or row_values.get("source") != envelope.source
                        or row_values.get("source_id") != _composite_envelope_identity(envelope)):
                    raise ValueError("複合收藏 envelope 與 Watchlist 列身份不符")
            except (TypeError, ValueError) as exc:
                self._set_status_label(f"官方市場條件研究收藏無法核驗：{exc}", level="warning")
                return
            self.technicalCompositeBookmarkReady.emit(envelope)
            self._set_status_label("正在沿固定來源重開官方市場條件研究；完成前保留目前頁面。", level="info")
            return
        if self._row_is_technical_official_revenue_bookmark(row):
            try:
                revenue_bookmark = self._decode_revenue_bookmark_row(row)
            except (TypeError, ValueError) as exc:
                self._set_status_label(f"月營收收藏無法核驗：{exc}", level="warning")
                return
            self.technicalOfficialRevenueBookmarkReady.emit(revenue_bookmark)
            self._set_status_label("正在核驗原月營收收藏；完成前保留原研究。", level="info")
            return
        if self._row_is_technical_official_ma_bookmark(row):
            try:
                from app_module.watchlist_service import decode_daily_market_research_bookmark as decode_saved
                ma_bookmark = decode_saved(row.get("research_bookmark"))
                if (not isinstance(ma_bookmark, DailyMarketTechnicalOfficialDispositionMaBookmarkV1)
                        or ma_bookmark.stock_code != code
                        or row.get("source") != ma_bookmark.source
                        or row.get("source_id") != ma_bookmark.bookmark_id):
                    raise ValueError("四均線官方對照收藏與選取股票不符")
            except (TypeError, ValueError) as exc:
                self._set_status_label(f"四均線官方對照收藏無法核驗：{exc}", level="warning")
                return
            self.technicalOfficialMaBookmarkReady.emit(ma_bookmark)
            self._set_status_label("已要求核驗原四均線官方對照收藏；完成前不替換原研究。", level="info")
            return
        if self._row_is_price_bookmark(row):
            identity = str(row.get("source_id", "")).strip()
            selected_status = self.price_bookmark_controls.open_bookmark(identity)
            if selected_status == "started":
                self._set_status_label("正在核驗原價格條件收藏；完成後開啟原查詢。", level="info")
            elif selected_status == "queued":
                self._set_status_label("正在等待原價格收藏讀取；完成後會自動核驗並開啟指定收藏。", level="info")
            else:
                self._set_status_label("原價格收藏尚不可重開，請查看下方收藏診斷。", level="warning")
            return
        if self._row_is_technical_official_bookmark(row):
            try:
                from app_module.watchlist_service import decode_daily_market_research_bookmark as decode_saved
                bookmark = decode_saved(row.get("research_bookmark"))
                if (not isinstance(bookmark, DailyMarketTechnicalOfficialDispositionBookmarkV1)
                        or bookmark.stock_code != code
                        or row.get("source") != bookmark.source
                        or row.get("source_id") != bookmark.bookmark_id):
                    raise ValueError("官方對照收藏與選取股票不符")
            except (TypeError, ValueError) as exc:
                self._set_status_label(f"官方對照收藏無法核驗：{exc}", level="warning")
                return
            self.technicalOfficialBookmarkReady.emit(bookmark)
            self._set_status_label("已要求核驗原官方對照收藏；完成前不替換原研究。", level="info")
            return
        if self._row_is_technical_universe_bookmark(row):
            self._set_status_label(
                "完整母體技術收藏請使用下方收藏控制項重開；已拒絕舊個股研究路徑。",
                level="warning",
            )
            return
        if self._row_declares_research_bookmark(row):
            context = self._context_from_row_bookmark(row, code)
            if context is None:
                return
            self.stockAnalysisRequested.emit(code)
            self.stockResearchRequested.emit(context)
            self._set_status_label(
                f"已開啟 {code} 的唯讀每日研究書籤；來源固定於原 manifest。",
                level="success",
            )
            return
        if not code:
            return
        source_value = row.get("source_id", "")
        source_id = source_value.strip() if isinstance(source_value, str) else ""
        decision_identity = self._row_decision_identity(row, code)
        self.stockAnalysisRequested.emit(code)
        self.stockResearchRequested.emit(
            self._build_stock_research_context(
                code,
                str(row.get("證券名稱", "") or "").strip(),
                source_id,
                decision_identity=decision_identity,
                allow_current_stock_research=row.get("source") == "manual",
            )
        )

    def _open_latest_source_research(self, _checked=False) -> bool:
        """由使用者明確要求另一個以最新來源為準的唯讀研究。"""

        selected = self._selected_watchlist_row()
        if selected is None:
            self._set_status_label("請先選取一檔股票，再明確要求以最新來源另開研究。", level="info")
            return False
        row, code = selected
        if not code:
            return False
        if self._row_is_composite_bookmark(row):
            self._set_status_label(
                "此收藏固定於原查詢與保存來源，請使用專用路由精確重開；不提供改讀最新來源的替代路徑。",
                level="warning",
            )
            return False
        if self._row_is_technical_universe_bookmark(row):
            self._set_status_label(
                "完整母體技術收藏固定於原保存來源；不提供改用最新來源的路徑。",
                level="warning",
            )
            return False
        if self._row_declares_research_bookmark(row):
            context = self._context_from_row_bookmark(row, code)
            if context is None:
                # 明確的「另開最新」操作可以建立全新、無排名來源的 context；
                # 原收藏仍保留且不會因最新研究而變更。
                context = ResearchStockContextDTO(
                    stock_code=code,
                    stock_name=str(row.get("證券名稱", "") or "").strip(),
                    source_kind="explicit_latest_stock_research",
                    source_label="原收藏無法核驗；使用者明確另開最新個股研究",
                    source_workspace="stock_research",
                )
        else:
            context = ResearchStockContextDTO(
                stock_code=code,
                stock_name=str(row.get("證券名稱", "") or "").strip(),
                source_kind="watchlist_latest_request",
                source_label="使用者明確要求以最新來源另開唯讀研究",
                source_workspace="watchlist",
            )
        self.latestResearchRequested.emit(context)
        self._set_status_label(
            f"已送出 {code} 的最新來源唯讀研究請求；已保存研究書籤未變更。",
            level="info",
        )
        return True

    @staticmethod
    def _bookmark_group_matches_context(
        bookmark: Mapping[str, object], context: ResearchStockContextDTO
    ) -> bool:
        if bookmark.get("schema_version") == DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SCHEMA:
            return False
        if bookmark.get("schema_version") == ORIGINAL_STOCK_RANKING_BOOKMARK_SCHEMA:
            try:
                decoded = decode_daily_market_research_bookmark(bookmark)
                bookmark_context = decoded.context
                other_rank = decoded.rank_context
                base_rank = context.rank_context
            except Exception:
                return False
            if base_rank is None:
                return False
            # 每筆收藏綁定不同選取列；群組比較只忽略選取股票／名次，仍精確比較
            # 同一 pinned manifest、模式、查詢偏好及外層 Daily 查詢身份。
            rank_fields = (
                "rank_kind",
                "period",
                "direction",
                "rank_snapshot_id",
                "source_hash",
                "ranking_root",
                "snapshot_root",
                "decision_date",
                "parent_snapshot_id",
                "parent_snapshot_hash",
                "parent_cohort_id",
                "comparison_date",
                "latest_date",
                "comparison_window_dates",
                "comparison_window_rule",
                "volume_reference_point_count",
                "declared_stock_codes",
                "eligible_stock_codes",
                "missing_rank_stock_codes",
                "research_universe_json",
                "research_universe_sha256",
                "method_name",
                "method_version",
                "method_contract_sha256",
                "engine_file_sha256",
                "engine_parameters_json",
                "engine_parameters_sha256",
                "source_schema_sha256",
                "filter_state",
                "sort_key",
                "descending",
            )
            return (
                all(getattr(other_rank, field) == getattr(base_rank, field) for field in rank_fields)
                and bookmark_context.source_workspace == "watchlist"
                and bookmark_context.daily_snapshot_root == context.daily_snapshot_root
                and bookmark_context.daily_snapshot_cohort_id == context.daily_snapshot_cohort_id
                and bookmark_context.daily_snapshot_condition_keys
                == context.daily_snapshot_condition_keys
                and bookmark_context.daily_snapshot_combine_mode
                == context.daily_snapshot_combine_mode
            )
        if WatchlistView._research_bookmark_label(bookmark).startswith(
            ("書籤版本不支援", "書籤資料不完整")
        ):
            return False
        keys = bookmark.get("condition_keys", ())
        if isinstance(keys, str):
            conditions = ",".join(
                part.strip() for part in keys.split(",") if part.strip()
            )
        elif isinstance(keys, (list, tuple)):
            conditions = ",".join(str(part).strip() for part in keys if str(part).strip())
        else:
            return False
        return (
            str(bookmark.get("source_snapshot_id", "") or "")
            == context.source_snapshot_id
            and str(bookmark.get("source_snapshot_hash", "") or "")
            == context.source_snapshot_hash
            and str(bookmark.get("decision_date", "") or "")
            == context.decision_date
            and str(bookmark.get("snapshot_root", "") or "")
            == context.daily_snapshot_root
            and str(bookmark.get("cohort_id", "") or "")
            == context.daily_snapshot_cohort_id
            and conditions == context.daily_snapshot_condition_keys
            and str(bookmark.get("combine_mode", "") or "").upper()
            == context.daily_snapshot_combine_mode
        )

    def _rank_bookmark_db_path(self) -> str | None:
        config = self.config or getattr(self.watchlist_service, "config", None)
        value = getattr(config, "db_file", None) or getattr(
            config, "sqlite_db_file", None
        )
        return str(value) if value else None

    @staticmethod
    def _rank_bookmark_status_text(status: str, code: str = "") -> str:
        labels = {
            "missing": "不存在或已被移除",
            "unsupported_version": "版本不支援",
            "wrong_hash": "完整性 hash 不符",
            "date_mismatch": "來源日期不符",
            "stock_mismatch": "股票身份不符",
            "source_refused": "原始排名來源已拒絕",
        }
        label = labels.get(status, "來源無法核驗")
        return f"{label}（{code}）" if code else label

    def _find_bookmark_record_for_context(
        self, context: ResearchStockContextDTO
    ) -> tuple[object, Mapping[str, object]] | None:
        if self.stocks_model is None or not context.source_id:
            return None
        frame = self.stocks_model.getDataFrame()
        matches: list[tuple[object, Mapping[str, object]]] = []
        for _, row in frame.iterrows():
            record = row.get("research_bookmark")
            if (
                isinstance(record, Mapping)
                and str(record.get("bookmark_id", "") or "") == context.source_id
                and self._bookmark_context_matches_record(
                    context,
                    record,
                    str(row.get("證券代號", "") or "").strip(),
                )
            ):
                matches.append((row, record))
        if len(matches) != 1:
            return None
        row, record = matches[0]
        code = str(row.get("證券代號", "") or "").strip()
        verified = self._context_from_row_bookmark(
            row, code, report_error=False
        )
        if verified is None or not self._bookmark_context_matches_record(
            verified, record, code
        ):
            return None
        return row, record

    def research_bookmark_stock_codes(
        self, context: ResearchStockContextDTO
    ) -> tuple[str, ...]:
        """列出相同 manifest、日期、篩選與 AND/OR 群組的有效書籤股票。"""

        if not isinstance(context, ResearchStockContextDTO):
            return ()
        base = self._find_bookmark_record_for_context(context)
        if base is None:
            return ()
        is_rank_bookmark = (
            base[1].get("schema_version") == ORIGINAL_STOCK_RANKING_BOOKMARK_SCHEMA
        )
        query_hash = str(base[1].get("query_sha256", "") or "")
        if not is_rank_bookmark and not query_hash:
            return ()
        frame = self.stocks_model.getDataFrame() if self.stocks_model is not None else None
        if frame is None:
            return ()
        codes: list[str] = []
        for _, row in frame.iterrows():
            record = row.get("research_bookmark")
            if not isinstance(record, Mapping):
                continue
            if not self._bookmark_group_matches_context(record, context):
                continue
            if not is_rank_bookmark and str(record.get("query_sha256", "") or "") != query_hash:
                continue
            if self._research_bookmark_label(record).startswith(
                ("書籤版本不支援", "書籤資料不完整")
            ):
                continue
            code = str(row.get("證券代號", "") or "").strip()
            resolved = self._context_from_row_bookmark(
                row, code, report_error=False
            )
            if resolved is None or not self._bookmark_context_matches_record(
                resolved, record, code
            ):
                continue
            if code and code not in codes:
                codes.append(code)
        return tuple(codes)

    def research_bookmark_context_for_stock(
        self, context: ResearchStockContextDTO, stock_code: str
    ) -> ResearchStockContextDTO | None:
        """在完全相同的來源與條件群組中讀回指定股票的書籤 context。"""

        requested = str(stock_code or "").strip()
        if not requested or not isinstance(context, ResearchStockContextDTO):
            return None
        base = self._find_bookmark_record_for_context(context)
        if base is None or self.stocks_model is None:
            return None
        base_record = base[1]
        is_rank_bookmark = (
            base_record.get("schema_version") == ORIGINAL_STOCK_RANKING_BOOKMARK_SCHEMA
        )
        query_hash = str(base_record.get("query_sha256", "") or "")
        if not is_rank_bookmark and not query_hash:
            return None
        frame = self.stocks_model.getDataFrame()
        candidates: list[tuple[object, Mapping[str, object], ResearchStockContextDTO]] = []
        for _, row in frame.iterrows():
            if str(row.get("證券代號", "") or "").strip() != requested:
                continue
            record = row.get("research_bookmark")
            if not isinstance(record, Mapping):
                continue
            if (
                self._bookmark_group_matches_context(record, context)
                and (
                    is_rank_bookmark
                    or str(record.get("query_sha256", "") or "") == query_hash
                )
                and self._research_bookmark_label(record).startswith("已收藏")
            ):
                resolved = self._context_from_row_bookmark(
                    row, requested, report_error=False
                )
                if resolved is None or not self._bookmark_context_matches_record(
                    resolved, record, requested
                ):
                    continue
                candidates.append((row, record, resolved))
        if len(candidates) != 1:
            if candidates:
                self._set_status_label(
                    "此股票在相同研究條件下有多個不同書籤；無法唯一還原，已拒絕切換。",
                    level="warning",
                )
            return None
        return candidates[0][2]

    def restore_research_bookmark_stock(
        self, context: ResearchStockContextDTO
    ) -> bool:
        """只選取與傳入 bookmark ID 及來源身份完全一致的列。"""

        if not isinstance(context, ResearchStockContextDTO) or self.stocks_model is None:
            self._set_status_label("每日研究書籤 context 無效；無法還原原列。", level="warning")
            return False
        frame = self.stocks_model.getDataFrame()
        matches: list[int] = []
        for row_number, (_, row) in enumerate(frame.iterrows()):
            record = row.get("research_bookmark")
            code = str(row.get("證券代號", "") or "").strip()
            if isinstance(record, Mapping) and self._bookmark_context_matches_record(
                context, record, code
            ):
                resolved = self._context_from_row_bookmark(
                    row, code, report_error=False
                )
                if resolved is not None and self._bookmark_context_matches_record(
                    resolved, record, code
                ):
                    matches.append(row_number)
        if len(matches) != 1:
            self._set_status_label(
                "找不到唯一且來源完全相同的研究書籤；未選取同股其他書籤。",
                level="warning",
            )
            return False
        self.stocks_table.selectRow(matches[0])
        return True

    def _open_universe_stock_analysis(self, item: QListWidgetItem) -> None:
        """由保存的選股清單下鑽；沒有 result id 時仍保留股票識別。"""

        code = str(item.data(Qt.UserRole) or "").strip()
        if not code:
            return
        name = str(item.data(Qt.UserRole + 1) or "").strip()
        self.stockAnalysisRequested.emit(code)
        self.stockResearchRequested.emit(
            self._build_stock_research_context(code, name, "")
        )

    def _build_stock_research_context(
        self,
        stock_code: str,
        stock_name: str = "",
        source_id: str = "",
        *,
        decision_identity: DecisionIdentity | Mapping[str, object] | None = None,
        allow_current_stock_research: bool = False,
    ) -> ResearchStockContextDTO:
        """從觀察清單的保存來源建立唯讀上下文，不重新計算。"""

        code = str(stock_code).strip()
        source = str(source_id or "").strip()
        identity = self._row_decision_identity(
            {"decision_identity": decision_identity} if decision_identity is not None else {},
            code,
        )
        # 手動觀察股票尚未連結研究來源；以目前既有行情研究，不冒充保存推薦。
        # 任何保存身份、日期或衝突都沿原路由處理，不能因讀取失敗而退回最新行情。
        if (
            allow_current_stock_research
            and not source
            and identity.identity_status == "unknown"
            and not any((identity.result_id, identity.decision_date,
                         identity.source_snapshot_id, identity.source_snapshot_hash))
        ):
            return ResearchStockContextDTO(
                stock_code=code,
                stock_name=stock_name,
                identity_status=identity.identity_status,
                source_kind="watchlist_current_stock_research",
                source_label="手動觀察股票；目前既有行情研究（未連結保存來源）",
                source_workspace="watchlist",
                ml_scope_mode="current_stock_research",
            )
        result = None
        explicit_result_id = identity.result_id if identity.is_linked else ""
        lookup_source = explicit_result_id or source
        if self.analysis_service is not None and lookup_source:
            try:
                cutoff = datetime.now(ZoneInfo("Asia/Taipei")).date()
                result = self.analysis_service.fetch(code, lookup_source, cutoff)
            except Exception as error:
                logger.warning("[WatchlistView] 讀取保存來源 metadata 失敗：%s", error)

        # result_id 只接受 row 的 typed identity，或已由 exact source lookup
        # 驗證成功的保存結果；不能把 legacy source_id 直接升格成結果身份。
        result_id = explicit_result_id
        if not result_id and result is not None and getattr(result, "status", "") in {
            "saved",
            "not_in_result",
        }:
            result_id = str(getattr(result, "result_id", "") or "").strip()
        decision_date = str(
            getattr(result, "decision_date", "")
            or getattr(result, "analysis_date", "")
            or identity.decision_date
            or ""
        )
        data_date = str(getattr(result, "data_date", "") or "")
        profile_id = str(getattr(result, "profile_id", "") or "")
        profile_version = str(getattr(result, "profile_version", "") or "")
        lineage_id = str(getattr(result, "source_id", "") or "")
        source_snapshot_id = str(
            getattr(result, "source_snapshot_id", "")
            or identity.source_snapshot_id
            or ""
        )
        source_snapshot_hash = str(
            getattr(result, "source_snapshot_hash", "")
            or identity.source_snapshot_hash
            or ""
        )
        identity_status = identity.identity_status
        for field_name in ("decision_date", "source_snapshot_id", "source_snapshot_hash"):
            context_value = getattr(identity, field_name)
            result_value = str(getattr(result, field_name, "") or "").strip()
            if context_value and result_value and context_value != result_value:
                identity_status = IDENTITY_STATUS_CONFLICT
        if result_id and not identity.is_linked:
            if identity_status != IDENTITY_STATUS_CONFLICT:
                identity_status = "linked"
        if result_id and getattr(result, "status", "") == "not_in_result":
            has_explicit_exclusion = bool(str(getattr(result, "reasons", "") or "").strip())
            source_label = (
                "保存篩選列（明列未入選；不代表看空）"
                if has_explicit_exclusion
                else "保存結果未包含此股"
            )
        else:
            source_label = "已保存推薦結果" if result_id else "觀察清單（尚未選定原始來源）"
        return ResearchStockContextDTO(
            stock_code=code,
            stock_name=stock_name,
            decision_date=decision_date,
            data_date=data_date,
            result_id=result_id,
            identity_status=identity_status,
            source_snapshot_id=source_snapshot_id,
            source_snapshot_hash=source_snapshot_hash,
            profile_id=profile_id,
            profile_version=profile_version,
            source_id=source or lineage_id,
            source_kind=str(getattr(result, "source_kind", "") or "recommendation"),
            source_label=source_label,
            source_workspace="watchlist",
        )

    def select_stock(self, stock_code: str, result_id: str | None = None) -> bool:
        """返回觀察清單時定位既有列，不載入或重算推薦。"""

        if self.stocks_model is None:
            return False
        code = str(stock_code).strip()
        frame = self.stocks_model.getDataFrame()
        for row_number, value in enumerate(frame.get("證券代號", ())):
            if str(value).strip() == code:
                if result_id:
                    row = frame.iloc[row_number]
                    row_identity = self._row_decision_identity(row, code)
                    source = str(row.get("source_id", "") or "").strip()
                    requested = str(result_id).strip()
                    exact_row_result = (
                        row_identity.result_id
                        if row_identity.is_linked
                        else ""
                    )
                    if exact_row_result and exact_row_result != requested:
                        continue
                    if not exact_row_result and source and source != requested:
                        continue
                    if not exact_row_result and not source:
                        continue
                self.stocks_table.selectRow(row_number)
                return True
        return False

    def _show_context_menu(self, position):
        """顯示右鍵選單"""
        if not self.stocks_model:
            return
        
        menu = QMenu(self)
        analysis_action = QAction("查看個股研究報告", self)
        analysis_action.triggered.connect(self._open_stock_analysis)
        menu.addAction(analysis_action)
        
        # 移除選項
        remove_action = QAction("移除選中", self)
        remove_action.triggered.connect(self._remove_selected)
        menu.addAction(remove_action)
        
        menu.exec(self.stocks_table.viewport().mapToGlobal(position))
    
    def add_stocks_from_dataframe(self, df: pd.DataFrame, source: str = "unknown"):
        """
        從 DataFrame 新增股票到觀察清單
        
        Args:
            df: 包含股票資料的 DataFrame（必須有 '證券代號' 或 'stock_code' 欄位）
            source: 來源標籤
        """
        if df is None or len(df) == 0:
            return
        
        # 轉換 DataFrame 為字典列表
        group_checker = getattr(self, "_group_is_available", None)
        if callable(group_checker) and not group_checker():
            self._set_status_label("目前組別無法核對；未新增候選。", level="warning")
            return 0
        stocks = []
        for _, row in df.iterrows():
            stock_code = row.get('證券代號') or row.get('stock_code')
            stock_name = row.get('證券名稱') or row.get('stock_name', stock_code)
            source_id = row.get('source_id')
            if not isinstance(source_id, str) or not source_id.strip():
                source_id = row.get('result_id')
            source_id = source_id.strip() if isinstance(source_id, str) else ''

            raw_identity = row.get("decision_identity", {})
            if isinstance(raw_identity, Mapping):
                decision_identity = dict(raw_identity)
            else:
                def _clean(value: object) -> str:
                    if value is None:
                        return ""
                    try:
                        if bool(pd.isna(value)):
                            return ""
                    except (TypeError, ValueError):
                        pass
                    return str(value).strip()

                decision_identity = {
                    "result_id": _clean(row.get("result_id", "")),
                    "stock_code": _clean(stock_code),
                    "source_snapshot_id": _clean(row.get("source_snapshot_id", "")),
                    "source_snapshot_hash": _clean(row.get("source_snapshot_hash", "")),
                    "decision_date": _clean(row.get("decision_date", "")),
                }
            
            if stock_code:
                stocks.append({
                    'stock_code': str(stock_code),
                    'stock_name': str(stock_name),
                    'notes': '',
                    'source_id': source_id,
                    'decision_identity': decision_identity,
                })
        
        if stocks:
            try:
                group_id = getattr(self, "_active_watchlist_id", "default")
                added_count = self.watchlist_service.add_stocks(
                    stocks, source=source, **WatchlistView._watchlist_group_kwargs(group_id)
                )
                if added_count > 0:
                    self._load_watchlist()
                    self.watchlistUpdated.emit()
                    return added_count
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"新增股票到候選池失敗：\n{str(e)}")
        
        return 0
    
    def get_stock_codes(self) -> List[str]:
        """取得觀察清單中的股票代號列表"""
        if not self._group_is_available():
            raise RuntimeError("目前組別無法核對；不讀取其他組別")
        return self.watchlist_service.get_stock_codes(**self._watchlist_group_kwargs(self._active_watchlist_id))
    
    # ========== 選股清單管理相關方法 ==========
    
    def _apply_universe_list_result(
        self,
        watchlists: list[dict[str, Any]],
        read_errors: tuple[object, ...] | list[object],
    ) -> None:
        """於主執行緒套用已讀取的選股清單列表。"""
        self.universe_list.clear()
        for watchlist in watchlists:
            name = watchlist.get('name', '')
            count = watchlist.get('count', 0)
            watchlist_id = watchlist.get('watchlist_id', '')
            display_text = f"{name} ({count}檔)"
            item = QListWidgetItem(display_text)
            item.setData(Qt.UserRole, watchlist_id)
            self.universe_list.addItem(item)

        if read_errors:
            if watchlists:
                self.universe_state_label.setText(
                    f"部分清單已載入，但另有 {len(read_errors)} 份清單讀取失敗；"
                    "目前內容不完整，請檢查保存清單檔案。"
                )
                self.universe_state_label.setProperty("statusTone", "warning")
            else:
                self.universe_state_label.setText(
                    f"保存清單讀取失敗（{len(read_errors)} 份）；目前無法判定清單是否為空。"
                )
                self.universe_state_label.setProperty("statusTone", "error")
        elif not watchlists:
            self.universe_state_label.setText("尚無已保存清單；這是私人資料尚未建立的狀態。")
            self.universe_state_label.setProperty("statusTone", "info")
        else:
            self.universe_state_label.setText(f"已載入 {len(watchlists)} 份已保存清單。")
            self.universe_state_label.setProperty("statusTone", "success")
        self.universe_state_label.style().unpolish(self.universe_state_label)
        self.universe_state_label.style().polish(self.universe_state_label)

    def _start_universe_async_load(self) -> None:
        """背景讀取選股清單目錄，避免切換至自選頁時同步掃描磁碟 JSON。"""
        if not self.universe_service or not hasattr(self, "universe_list"):
            return
        previous = self._universe_load_worker
        if previous is not None and previous.isRunning():
            previous.cancel(cooperative=True, wait=False)
        self._universe_load_generation += 1
        generation = self._universe_load_generation
        service = self.universe_service

        def read_universes() -> tuple[int, bool, object]:
            try:
                watchlists = service.list_watchlists()
                read_errors = tuple(getattr(service, "last_list_errors", ()))
                return generation, True, (watchlists, read_errors)
            except Exception as exc:
                return generation, False, exc

        worker = TaskWorker(read_universes)
        self._universe_load_worker = worker
        self._universe_load_workers.add(worker)
        worker.finished.connect(self._on_universe_async_load_finished)
        worker.native_thread_finished.connect(self._on_universe_async_load_worker_finished)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    @Slot(object)
    def _on_universe_async_load_finished(self, result: object) -> None:
        if not isinstance(result, tuple) or len(result) != 3 or type(result[0]) is not int:
            return
        generation, succeeded, payload = result
        if self._shutdown_started or generation != self._universe_load_generation:
            return
        if not succeeded:
            self.universe_state_label.setText(
                "保存清單讀取失敗；目前空白不代表尚未建立。請重試或查看診斷。"
            )
            self.universe_state_label.setProperty("statusTone", "error")
            self.universe_state_label.style().unpolish(self.universe_state_label)
            self.universe_state_label.style().polish(self.universe_state_label)
            return
        watchlists, read_errors = payload
        self._apply_universe_list_result(watchlists, read_errors)

    @Slot()
    def _on_universe_async_load_worker_finished(self) -> None:
        worker = self.sender()
        if worker in self._universe_load_workers:
            self._universe_load_workers.discard(worker)
        if self._universe_load_worker is worker:
            self._universe_load_worker = None

    def _refresh_universe_list(self):
        """同步刷新選股清單列表（供寫後讀回與相容入口使用）。"""
        if not self.universe_service or not hasattr(self, 'universe_list'):
            return
        self._universe_load_generation += 1
        previous = self._universe_load_worker
        if previous is not None and previous.isRunning():
            previous.cancel(cooperative=True, wait=False)
        self.universe_list.clear()
        self.universe_state_label.setText("正在讀取已保存清單…")
        try:
            watchlists = self.universe_service.list_watchlists()
            read_errors = getattr(self.universe_service, "last_list_errors", ())
            self._apply_universe_list_result(watchlists, read_errors)
        except Exception as e:
            self.universe_state_label.setText(
                "保存清單讀取失敗；目前空白不代表尚未建立。請重試或查看診斷。"
            )
            self.universe_state_label.setProperty("statusTone", "error")
            self.universe_state_label.style().unpolish(self.universe_state_label)
            self.universe_state_label.style().polish(self.universe_state_label)
            QMessageBox.warning(self, "錯誤", f"載入選股清單列表失敗：\n{str(e)}")

    def refresh_all_async(self) -> None:
        """路由切頁專用非同步刷新：背景讀取候選清單與選股清單，不阻塞 GUI。"""
        self._start_watchlist_async_load(warm_refresh=True)
        self._start_universe_async_load()

    def refresh_all(self):
        """同步刷新所有數據（保留給寫後讀回與回退開關使用）。"""
        self._load_watchlist()
        self._refresh_universe_list()
    
    def _save_watchlist_to_universe(self):
        """將當前觀察清單保存為選股清單"""
        if not self.universe_service:
            QMessageBox.warning(self, "錯誤", "選股清單服務未初始化")
            return
        
        # 獲取當前觀察清單的股票代號
        try:
            stock_codes = self.get_stock_codes()
        except Exception as error:
            self._set_status_label(f"無法讀取目前組別；未保存清單：{error}", level="warning")
            return
        if not stock_codes:
            QMessageBox.warning(self, "提示", "候選池為空，無法保存")
            return
        
        # 輸入清單名稱
        dialog = QDialog(self)
        dialog.setWindowTitle("保存為選股清單")
        dialog.setMinimumWidth(400)
        layout = QVBoxLayout(dialog)
        
        layout.addWidget(QLabel("清單名稱:"))
        name_input = QLineEdit()
        name_input.setPlaceholderText("例如：我的候選池")
        layout.addWidget(name_input)
        
        layout.addWidget(QLabel(f"將保存整份觀察清單的 {len(stock_codes)} 筆股票代碼，包含其他分頁及篩選隱藏的列；不保存研究來源。"))
        
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        
        if dialog.exec() == QDialog.Accepted:
            name = name_input.text().strip()
            if not name:
                QMessageBox.warning(self, "錯誤", "請輸入清單名稱")
                return
            
            try:
                watchlist_id = self.universe_service.save_watchlist(
                    name=name,
                    codes=stock_codes,
                    source="watchlist"
                )
                QMessageBox.information(self, "成功", f"已保存為選股清單：{name}")
                self._refresh_universe_list()
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"保存失敗：\n{str(e)}")
    
    def _query_stock_names(self, stock_codes: List[str]) -> Dict[str, str]:
        """名稱解析只經候選池應用服務。"""
        return self.watchlist_service.query_stock_names(stock_codes)

    def _load_universe_to_watchlist(self):
        """從選股清單載入到目前組別的候選池。"""
        if not self._group_is_available():
            self._set_status_label("目前組別無法核對；未匯入候選。", level="warning")
            return
        group_id = self._active_watchlist_id
        if not self.universe_service:
            QMessageBox.warning(self, "錯誤", "選股清單服務未初始化")
            return
        
        selected_items = self.universe_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "提示", "請選擇要載入的選股清單")
            return
        
        watchlist_id = selected_items[0].data(Qt.UserRole)
        watchlist = self.universe_service.load_watchlist(watchlist_id)
        
        if not watchlist:
            QMessageBox.warning(self, "錯誤", "載入選股清單失敗")
            return
        
        if not watchlist.codes:
            QMessageBox.warning(self, "提示", "選股清單為空")
            return
        
        # 確認對話框
        reply = QMessageBox.question(
            self, "確認",
            f"確定要將「{watchlist.name}」({len(watchlist.codes)}檔) 加入到候選池嗎？\n"
            f"（已存在的股票不會重複加入）",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply != QMessageBox.Yes:
            return
        if group_id != self._active_watchlist_id:
            self._set_status_label("組別已變更；未匯入候選。", level="warning")
            return
        
        # 轉換為觀察清單格式，並查詢股票名稱
        stocks = []
        stock_name_map = self._query_stock_names(watchlist.codes)
        
        for code in watchlist.codes:
            code_str = str(code).strip()
            stock_name = stock_name_map.get(code_str, code_str)
            stocks.append({
                'stock_code': code_str,
                'stock_name': stock_name,
                'notes': f'來自選股清單：{watchlist.name}'
            })
        
        try:
            added_count = self.watchlist_service.add_stocks(
                stocks, source='universe', **self._watchlist_group_kwargs(group_id)
            )
            if added_count > 0:
                QMessageBox.information(self, "成功", f"已加入 {added_count} 檔股票到候選池")
                self._load_watchlist()
                self.watchlistUpdated.emit()
            else:
                QMessageBox.information(self, "提示", "所有股票都已存在於候選池中")
        except Exception as e:
            QMessageBox.critical(self, "錯誤", f"載入失敗：\n{str(e)}")
    
    def _create_universe(self):
        """創建新選股清單"""
        if not self.universe_service:
            QMessageBox.warning(self, "錯誤", "選股清單服務未初始化")
            return
        
        dialog = QDialog(self)
        dialog.setWindowTitle("新增選股清單")
        dialog.setMinimumSize(500, 400)
        dialog_layout = QVBoxLayout(dialog)
        
        dialog_layout.addWidget(QLabel("清單名稱:"))
        name_input = QLineEdit()
        dialog_layout.addWidget(name_input)
        
        dialog_layout.addWidget(QLabel("股票代號（每行一個或逗號分隔）:"))
        codes_input = QTextEdit()
        codes_input.setMinimumHeight(200)
        dialog_layout.addWidget(codes_input)
        
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)
        
        if dialog.exec() == QDialog.Accepted:
            name = name_input.text().strip()
            if not name:
                QMessageBox.warning(self, "錯誤", "請輸入清單名稱")
                return
            
            # 解析股票代號
            codes_text = codes_input.toPlainText().strip()
            codes = self.universe_service.parse_codes_from_text(codes_text)
            
            if not codes:
                QMessageBox.warning(self, "錯誤", "請輸入至少一個股票代號")
                return
            
            try:
                self.universe_service.save_watchlist(name=name, codes=codes)
                QMessageBox.information(self, "成功", f"清單已創建: {name}")
                self._refresh_universe_list()
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"創建失敗: {str(e)}")
    
    def _edit_universe(self):
        """編輯選股清單"""
        if not self.universe_service:
            QMessageBox.warning(self, "錯誤", "選股清單服務未初始化")
            return
        
        selected_items = self.universe_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "錯誤", "請選擇要編輯的清單")
            return
        
        watchlist_id = selected_items[0].data(Qt.UserRole)
        watchlist = self.universe_service.load_watchlist(watchlist_id)
        if not watchlist:
            QMessageBox.warning(self, "錯誤", "載入清單失敗")
            return
        
        dialog = QDialog(self)
        dialog.setWindowTitle("編輯選股清單")
        dialog.setMinimumSize(500, 400)
        dialog_layout = QVBoxLayout(dialog)
        
        dialog_layout.addWidget(QLabel("清單名稱:"))
        name_input = QLineEdit(watchlist.name)
        dialog_layout.addWidget(name_input)
        
        dialog_layout.addWidget(QLabel("股票代號（每行一個或逗號分隔）:"))
        codes_input = QTextEdit('\n'.join(watchlist.codes))
        codes_input.setMinimumHeight(200)
        dialog_layout.addWidget(codes_input)
        
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)
        
        if dialog.exec() == QDialog.Accepted:
            name = name_input.text().strip()
            if not name:
                QMessageBox.warning(self, "錯誤", "請輸入清單名稱")
                return
            
            # 解析股票代號
            codes_text = codes_input.toPlainText().strip()
            codes = self.universe_service.parse_codes_from_text(codes_text)
            
            if not codes:
                QMessageBox.warning(self, "錯誤", "請輸入至少一個股票代號")
                return
            
            try:
                self.universe_service.save_watchlist(
                    name=name,
                    codes=codes,
                    watchlist_id=watchlist_id  # 更新現有清單
                )
                QMessageBox.information(self, "成功", f"清單已更新: {name}")
                self._refresh_universe_list()
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"更新失敗: {str(e)}")
    
    def _delete_universe(self):
        """刪除選股清單"""
        if not self.universe_service:
            QMessageBox.warning(self, "錯誤", "選股清單服務未初始化")
            return
        
        selected_items = self.universe_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "錯誤", "請選擇要刪除的清單")
            return
        
        watchlist_id = selected_items[0].data(Qt.UserRole)
        item_text = selected_items[0].text()
        
        reply = QMessageBox.question(
            self, "確認刪除",
            f"確定要刪除清單「{item_text}」嗎？",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            try:
                if self.universe_service.delete_watchlist(watchlist_id):
                    QMessageBox.information(self, "成功", "清單已刪除")
                    self._refresh_universe_list()
                else:
                    QMessageBox.warning(self, "錯誤", "刪除失敗")
            except Exception as e:
                QMessageBox.critical(self, "錯誤", f"刪除失敗: {str(e)}")

