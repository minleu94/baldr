"""使用者明選的本機產業鏈／題材研究版本檢視頁。"""

from __future__ import annotations

from decimal import Decimal
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QSignalBlocker, QTimer, Signal, Slot
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app_module.theme_daily_service import ThemeDailyRow
from app_module.theme_research_presentation import (
    ThemeResearchPresentation,
    ThemeReturnVersionObservation,
    ThemeTurnoverTile,
    ThemeReturnTwoVersionPresentation,
    build_theme_return_two_version_presentation,
    build_theme_research_presentation,
)
from app_module.theme_classification_presentation import (
    ThemeClassificationMember,
    ThemeClassificationPresentation,
    build_theme_classification_presentation,
)
from app_module.theme_overlap_presentation import (
    build_theme_overlap_presentation,
)
from app_module.theme_research_snapshot import (
    ThemeResearchSnapshot,
    read_theme_research_snapshot,
)
from app_module.theme_snapshot_catalog import (
    ThemeSnapshotCatalogEntry,
    ThemeSnapshotCatalogResult,
    list_theme_research_snapshots,
    resolve_latest_theme_research_snapshot,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.industry_rotation_chart import IndustryRotationChartWidget
from ui_qt.widgets.page_header import PageHeader
from ui_qt.widgets.table_delegates import NumericTableDelegate
from ui_qt.views.theme_member_navigation import ThemeMemberNavigation
from ui_qt.widgets.layout_helpers import (
    bind_scroll_area_viewport_width,
    create_more_actions_button,
    set_scroll_content_constraints,
)
from ui_qt.widgets.theme_widgets import StatusBadge
from ui_qt.workers.task_worker import TaskWorker
from ui_qt.widgets.observation_bar_delegate import (
    ObservationBarDelegate,
    OBSERVATION_DIRECTIONAL_ROLE,
    OBSERVATION_VALUE_ROLE,
)


def _read_theme_comparison_pair(
    first_path: Path, second_path: Path,
) -> tuple[ThemeResearchSnapshot, ThemeResearchSnapshot]:
    """各自經既有 reader 驗讀使用者明選的兩個 manifest。"""
    first = read_theme_research_snapshot(first_path)
    second = read_theme_research_snapshot(second_path)
    return first, second


class IndustryThemeMapView(QWidget):
    """唯讀呈現使用者選取的本機題材快照，不建立或接受研究版本。"""

    _MAX_TURNOVER_AREA_TILES = 20
    _MEMBER_PAGE_SIZE = 50

    stockSelected = Signal(str)
    brokerResearchRequested = Signal(str, str)
    snapshotChanged = Signal(object)
    catalogRootSelected = Signal(object)
    snapshotBuilt = Signal()

    def __init__(self, parent=None, *, build_latest_snapshot_callback=None):
        super().__init__(parent)
        self._build_latest_snapshot_callback = build_latest_snapshot_callback
        self._build_worker: TaskWorker | None = None
        self._generation = 0
        self._worker_generation: int | None = None
        self._worker: TaskWorker | None = None
        self._load_kind = "manifest"
        self._result: object = None
        self._error = ""
        self._cancelled = False
        self._busy = False
        self._closed = False
        self._snapshot: ThemeResearchSnapshot | None = None
        self._catalog_root: Path | None = None
        self._catalog_entries: tuple[ThemeSnapshotCatalogEntry, ...] = ()
        self._catalog_scan_worker: TaskWorker | None = None
        self._catalog_scan_generation = 0
        self._catalog_scan_worker_generation: int | None = None
        self._catalog_scan_result: object = None
        self._catalog_scan_error = ""
        self._presentation: ThemeResearchPresentation | None = None
        self._ascending_presentation: ThemeResearchPresentation | None = None
        self._theme_options: list[tuple[str, str] | None] = []
        self._rows_by_theme: dict[tuple[str, str], ThemeDailyRow] = {}
        self._mapping_by_theme_stock: dict[tuple[str, str, str], object] = {}
        self._member_stock_ids: tuple[str, ...] = ()
        self._member_row_by_stock_id: dict[str, int] = {}
        self._member_l1_filter_stock_ids: tuple[str, ...] | None = None
        self._member_l1_filter_label: str | None = None
        self._classification_l1_filter_buttons: list[QPushButton] = []
        self._classification_l1_active_filter_button: QPushButton | None = None
        self._classification_l1_reset_button: QPushButton | None = None
        self._classification_members_base_status: str | None = None
        self._member_theme_key: tuple[str, str] | None = None
        self._member_snapshot_identity: str | None = None
        self._member_page_index = 0
        self._chain_directory_cards: list[QGroupBox] = []
        self._chain_directory_buttons: list[QPushButton] = []
        self._chain_directory_identity: str | None = None
        self._return_tile_buttons: dict[tuple[str, str], QPushButton] = {}
        self._return_tile_identity: str | None = None
        self._turnover_treemap_buttons: dict[tuple[str, str], QPushButton] = {}
        self._turnover_zero_buttons: dict[tuple[str, str], QPushButton] = {}
        self._turnover_tiles_by_key: dict[tuple[str, str], ThemeTurnoverTile] = {}
        self._turnover_treemap_identity: str | None = None
        self._comparison_generation = 0
        self._comparison_worker: TaskWorker | None = None
        self._comparison_worker_generation: int | None = None
        self._comparison_result: object = None
        self._comparison_error = ""
        self._comparison_paths: tuple[Path, Path] | None = None
        self._comparison_snapshots: tuple[ThemeResearchSnapshot, ThemeResearchSnapshot] | None = None
        self._comparison_presentation: ThemeReturnTwoVersionPresentation | None = None
        self._navigation_selection_revision = 0

        self._build_ui()
        self._render_empty("請從已驗證版本清單選擇題材研究版本。")
        self.status_label.setText(
            "正在準備本機題材版本清單。"
        )
        self._update_controls()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if (
            self._snapshot is None
            and not self._busy
            and not self._closed
            and self._catalog_scan_worker is None
            and not self._catalog_entries
            and self._catalog_root is not None
            and self._catalog_root.is_dir()
        ):
            self.refresh_catalog_versions()

    @property
    def snapshot(self) -> ThemeResearchSnapshot | None:
        """目前載入的唯讀快照，供主視圖核對 identity 與映射。"""

        return self._snapshot

    def _scroll_to_section(self, target: QWidget) -> None:
        if hasattr(self, "scroll_area") and target.isVisible():
            top = target.mapTo(self.scroll_container, target.rect().topLeft()).y()
            self.scroll_area.verticalScrollBar().setValue(top - 12)

    def save_selected_member_scroll_position(self) -> None:
        self._saved_scroll_position = self.scroll_area.verticalScrollBar().value()

    def restore_saved_scroll_position(self) -> None:
        saved = self._saved_scroll_position
        self._saved_scroll_position = None
        if saved is not None:
            self.scroll_area.verticalScrollBar().setValue(saved)

    def capture_selected_member_navigation(
        self, expected_stock_code: str | None = None
    ) -> ThemeMemberNavigation | None:
        """只擷取目前已載快照、題材列及實際選取成員，不拼接搜尋結果。"""

        snapshot = self._snapshot
        if self._closed or self._busy or snapshot is None:
            return None
        theme_index = self.theme_filter.currentIndex()
        if theme_index <= 0 or theme_index >= len(self._theme_options):
            return None
        theme_key = self._theme_options[theme_index]
        if theme_key is None:
            return None
        row = self._rows_by_theme.get(theme_key)
        if row is None:
            return None
        selected_row = self.member_table.currentRow()
        visible_stock_ids = self._visible_member_stock_ids()
        global_row = self._member_page_index * self._MEMBER_PAGE_SIZE + selected_row
        if selected_row < 0 or global_row >= len(visible_stock_ids):
            return None
        if (
            self._member_theme_key != theme_key
            or self._member_snapshot_identity != snapshot.identity_sha256
        ):
            return None
        item = self.member_table.item(selected_row, 0)
        if item is None:
            return None
        selected_stock_code = item.text().strip()
        if (
            not selected_stock_code
            or selected_stock_code != visible_stock_ids[global_row]
            or selected_stock_code not in row.stock_ids
            or (expected_stock_code is not None
                and selected_stock_code != str(expected_stock_code).strip())
        ):
            return None
        original_row_index = row.stock_ids.index(selected_stock_code)
        member_names: list[tuple[str, str]] = []
        for stock_code in row.stock_ids:
            mapping_row = self._mapping_by_theme_stock.get(
                (*theme_key, stock_code)
            )
            stock_name = self._mapping_text(mapping_row, "stock_name")
            member_names.append(
                (stock_code, stock_name if stock_name != "未提供" else "")
            )
        return ThemeMemberNavigation(
            snapshot_ref=snapshot,
            snapshot_identity=snapshot.identity_sha256,
            theme_key=theme_key,
            member_stock_codes=tuple(row.stock_ids),
            member_names=tuple(member_names),
            origin_stock_code=selected_stock_code,
            origin_row_index=original_row_index,
            source_data_date=snapshot.report.data_date.isoformat(),
            mapping_version=snapshot.report.mapping_snapshot_date,
            selection_revision=self._navigation_selection_revision,
        )

    def select_global_search_member(
        self, chain: str, theme: str, stock_code: str, identity: str,
    ) -> bool:
        """依使用者明選的版本、題材與股票定位，沿既有成員守衛開啟。"""
        snapshot = self._snapshot
        key = (chain, theme)
        row = self._rows_by_theme.get(key)
        if (self._closed or self._busy or snapshot is None
                or snapshot.identity_sha256 != identity or row is None
                or stock_code not in row.stock_ids
                or (chain, theme, stock_code) not in self._mapping_by_theme_stock):
            return False
        chain_index = self.chain_filter.findData(chain)
        if chain_index < 0:
            return False
        self.chain_filter.setCurrentIndex(chain_index)
        try:
            theme_index = self._theme_options.index(key)
        except ValueError:
            return False
        self.theme_filter.setCurrentIndex(theme_index)
        if (self._member_theme_key != key
                or self._member_snapshot_identity != identity):
            return False
        row_index = self._member_row_by_stock_id.get(stock_code)
        return (row_index is not None and self._select_member_global_row(row_index)
                and self.capture_selected_member_navigation(stock_code) is not None)

    def _build_ui(self) -> None:
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(6)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setAccessibleName("產業與題材內容捲動區")
        self.scroll_container = QWidget()
        scroll_container_layout = QVBoxLayout(self.scroll_container)
        scroll_container_layout.setContentsMargins(0, 0, 0, 0)
        scroll_container_layout.setSpacing(6)

        self.page_header = PageHeader("產業與題材", info_topic="industry_theme", parent=self.scroll_container)
        self.page_header.setObjectName("industryThemePageHeader")
        self.title_label = self.page_header.title_label
        self.title_label.setAccessibleName("產業與題材頁標題")
        scroll_container_layout.addWidget(self.page_header)

        self.version_group = QFrame(self.scroll_container)
        self.version_group.setObjectName("industryThemeVersionPicker")
        self.version_group.setStyleSheet(
            f"QFrame#industryThemeVersionPicker {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        version_layout = QVBoxLayout(self.version_group)
        version_layout.setContentsMargins(10, 6, 10, 6)
        version_layout.setSpacing(4)

        version_help_row = QHBoxLayout()
        version_help_row.setContentsMargins(0, 0, 0, 0)
        version_help_row.setSpacing(8)
        self.version_picker_help_label = QLabel(
            "系統將自動載入最新核驗版本；亦可從下方選單切換歷史版本。"
        )
        self.version_picker_help_label.setObjectName("industryThemeVersionPickerHelp")
        self.version_picker_help_label.setWordWrap(True)
        self.version_picker_help_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; border: none;")
        self.version_picker_help_label.hide()
        self.version_loaded_badge = StatusBadge("版本：未載入", "off")
        self.version_loaded_badge.setObjectName("industryThemeVersionLoadedBadge")
        self.version_loaded_badge.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.page_header.actions_layout.addWidget(self.version_loaded_badge)
        version_help_row.addWidget(self.version_picker_help_label, 1)
        version_layout.addLayout(version_help_row)

        version_controls = QHBoxLayout()
        version_controls.setSpacing(6)
        self.catalog_version_combo = QComboBox()
        self.catalog_version_combo.setObjectName("industryThemeSavedVersionCombo")
        self.catalog_version_combo.setAccessibleName("已驗證的題材研究版本")
        self.catalog_version_combo.addItem("正在讀取已保存版本…", None)
        self.catalog_version_combo.currentIndexChanged.connect(self._update_controls)
        self.catalog_version_combo.setMinimumWidth(0)
        self.catalog_version_combo.setMinimumContentsLength(14)
        self.catalog_version_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.catalog_version_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        version_controls.addWidget(self.catalog_version_combo, 1)
        self.open_snapshot_button = QPushButton("載入所選版本")
        self.open_snapshot_button.setObjectName("industryThemeOpenSnapshotButton")
        self.open_snapshot_button.setAccessibleName("載入清單中所選題材版本")
        self.open_snapshot_button.clicked.connect(self._load_selected_catalog_version)
        version_controls.addWidget(self.open_snapshot_button)

        self.build_latest_snapshot_button = QPushButton("更新最新快照")
        self.build_latest_snapshot_button.setObjectName("industryThemeBuildLatestButton")
        self.build_latest_snapshot_button.setAccessibleName("依最新行情產生並載入題材快照")
        self.build_latest_snapshot_button.setProperty("variant", "secondary")
        self.build_latest_snapshot_button.setToolTip(
            "依目前資料庫最新行情重新產生並載入最新題材研究快照。"
        )
        self.build_latest_snapshot_button.clicked.connect(self.build_latest_snapshot)
        self.build_latest_snapshot_button.setVisible(self._build_latest_snapshot_callback is not None)
        version_controls.addWidget(self.build_latest_snapshot_button)

        self.latest_snapshot_button = QPushButton("載入最新可讀版本")
        self.latest_snapshot_button.setObjectName("industryThemeLoadLatestButton")
        self.latest_snapshot_button.setAccessibleName("載入最新可讀價量題材版本")
        self.latest_snapshot_button.setToolTip(
            "依資料日與保存時間載入版本庫中最新且完整通過既有 reader 的 price-v1。"
        )
        self.latest_snapshot_button.clicked.connect(self.load_latest_snapshot)
        self.version_more_button = create_more_actions_button(
            "展開或收合版本庫位置、載入最新可讀、更新清單、清除研究與核驗狀態",
            object_name="industryThemeVersionMoreButton",
            accessible_name="展開或收合題材版本更多操作",
            parent=self.version_group,
        )
        version_controls.addWidget(self.version_more_button)
        version_layout.addLayout(version_controls)

        self.version_more_drawer = QWidget(self.version_group)
        self.version_more_drawer.setObjectName("industryThemeVersionMoreDrawer")
        drawer_layout = QVBoxLayout(self.version_more_drawer)
        drawer_layout.setContentsMargins(0, 4, 0, 0)
        drawer_layout.setSpacing(4)

        version_actions = QHBoxLayout()
        version_actions.setSpacing(6)
        self.latest_snapshot_button.setToolTip(
            "進階捷徑：跳過手動挑選，載入版本庫中資料日最新且通過既有 reader 的 price-v1。"
        )
        version_actions.addWidget(self.latest_snapshot_button)
        self.refresh_catalog_button = QPushButton("更新清單")
        self.refresh_catalog_button.setObjectName("industryThemeRefreshCatalogButton")
        self.refresh_catalog_button.setAccessibleName("重新掃描題材已保存版本")
        self.refresh_catalog_button.clicked.connect(self.refresh_catalog_versions)
        version_actions.addWidget(self.refresh_catalog_button)

        self.choose_catalog_root_button = QPushButton("更換版本庫位置…")
        self.choose_catalog_root_button.setObjectName("industryThemeChooseCatalogRootButton")
        self.choose_catalog_root_button.setAccessibleName("更換本機題材版本庫位置")
        self.choose_catalog_root_button.setToolTip(
            "一般情況使用預設版本庫；只有版本檔存放在其他位置時才需要更換。"
        )
        self.choose_catalog_root_button.clicked.connect(self._choose_catalog_root)
        version_actions.addWidget(self.choose_catalog_root_button)

        self.clear_research_button = QPushButton("清除研究")
        self.clear_research_button.setObjectName("industryThemeClearResearchButton")
        self.clear_research_button.setAccessibleName("清除目前題材研究")
        self.clear_research_button.setToolTip(
            "只清除此頁目前顯示版本並停止讀取；未保存草稿會在確認後清除，"
            "已保存筆記與來源檔案不會刪除。"
        )
        self.clear_research_button.clicked.connect(self.clear_research)
        version_actions.addWidget(self.clear_research_button)
        version_actions.addStretch(1)
        drawer_layout.addLayout(version_actions)

        version_location = QHBoxLayout()
        version_location.setSpacing(6)
        version_location.addWidget(QLabel("版本庫"))
        self.catalog_root_label = QLabel("尚未設定")
        self.catalog_root_label.setObjectName("industryThemeCatalogRootPath")
        self.catalog_root_label.setAccessibleName("題材版本庫位置")
        self.catalog_root_label.setTextFormat(Qt.TextFormat.PlainText)
        self.catalog_root_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.catalog_root_label.setWordWrap(True)
        self.catalog_root_label.setMinimumWidth(0)
        version_location.addWidget(self.catalog_root_label, 1)
        drawer_layout.addLayout(version_location)

        self.catalog_list_status_label = QLabel("版本清單尚未載入。")
        self.catalog_list_status_label.setObjectName("industryThemeCatalogListStatus")
        self.catalog_list_status_label.setAccessibleName("題材版本清單狀態")
        self.catalog_list_status_label.setWordWrap(True)
        self.catalog_list_status_label.setMinimumWidth(0)
        self.catalog_list_status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.catalog_list_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        drawer_layout.addWidget(self.catalog_list_status_label)

        self.status_label = QLabel("尚未載入題材研究版本。")
        self.status_label.setObjectName("industryThemeStatusLabel")
        self.status_label.setAccessibleName("題材研究版本讀取狀態")
        self.status_label.setWordWrap(True)
        self.status_label.setMinimumWidth(0)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        drawer_layout.addWidget(self.status_label)

        self.version_more_drawer.setVisible(False)
        self.version_more_button.toggled.connect(self.version_more_drawer.setVisible)
        version_layout.addWidget(self.version_more_drawer)
        self.empty_version_status = QLabel("尚未載入題材研究版本。")
        self.empty_version_status.setObjectName("industryThemeEmptyVersionStatus")
        self.empty_version_status.setAccessibleName("題材版本選擇狀態")
        self.empty_version_status.setTextFormat(Qt.TextFormat.PlainText)
        self.empty_version_status.setWordWrap(True)
        self.empty_version_status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        empty_catalog_row = QHBoxLayout()
        empty_catalog_row.setSpacing(8)
        empty_catalog_row.addWidget(self.empty_version_status, 1)
        self.empty_catalog_action_button = QPushButton("選擇題材版本庫資料夾…")
        self.empty_catalog_action_button.setObjectName(
            "industryThemeEmptyCatalogChooseRoot"
        )
        self.empty_catalog_action_button.setAccessibleName(
            "選擇題材版本庫資料夾並重新掃描"
        )
        self.empty_catalog_action_button.setToolTip(
            "版本庫不存在或沒有可讀版本時，選擇存放已保存題材版本的資料夾。"
            "選取後仍須明選版本並按「載入所選版本」。"
        )
        self.empty_catalog_action_button.clicked.connect(self._choose_catalog_root)
        empty_catalog_row.addWidget(self.empty_catalog_action_button, 0)
        version_layout.addLayout(empty_catalog_row)
        scroll_container_layout.addWidget(self.version_group)

        self.loading_bar = QProgressBar(self.scroll_container)
        self.loading_bar.setObjectName("industryThemeLoadingBar")
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setFixedHeight(6)
        self.loading_bar.hide()
        scroll_container_layout.addWidget(self.loading_bar)

        self.version_status_label = QLabel("尚未載入題材研究版本。")
        self.version_status_label.setObjectName("industryThemeLoadedVersionStatus")
        self.version_status_label.setAccessibleName("目前題材版本與資料日")
        self.version_status_label.setWordWrap(True)
        self.version_status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.version_status_label.setMinimumWidth(0)
        self.version_status_label.setVisible(False)
        scroll_container_layout.addWidget(self.version_status_label)

        self._focus_mode_enabled = False
        self._focus_mode = "all"
        self._attached_notes_panel: QWidget | None = None
        self._heatmap_metric = "return"

        self.section_quick_nav_bar = QFrame(self.scroll_container)
        self.section_quick_nav_bar.setObjectName("industryThemeSectionQuickNav")
        self.section_quick_nav_bar.setStyleSheet(
            f"QFrame#industryThemeSectionQuickNav {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
        )
        quick_nav_outer = QVBoxLayout(self.section_quick_nav_bar)
        quick_nav_outer.setContentsMargins(10, 6, 10, 6)
        quick_nav_outer.setSpacing(6)

        quick_nav_layout = QHBoxLayout()
        quick_nav_layout.setContentsMargins(0, 0, 0, 0)
        quick_nav_layout.setSpacing(6)
        self.quick_nav_browse_button = QPushButton("盤面熱力", self.section_quick_nav_bar)
        self.quick_nav_browse_button.setObjectName("industryThemeQuickNavBrowse")
        self.quick_nav_browse_button.clicked.connect(
            lambda: self._on_quick_nav_clicked("radar")
        )
        self.quick_nav_members_button = QPushButton("題材深挖", self.section_quick_nav_bar)
        self.quick_nav_members_button.setObjectName("industryThemeQuickNavMembers")
        self.quick_nav_members_button.clicked.connect(
            lambda: self._on_quick_nav_clicked("detail")
        )
        self.quick_nav_ranking_button = QPushButton("輪動與排行", self.section_quick_nav_bar)
        self.quick_nav_ranking_button.setObjectName("industryThemeQuickNavRanking")
        self.quick_nav_ranking_button.clicked.connect(
            lambda: self._on_quick_nav_clicked("rotation")
        )
        self.quick_nav_audit_button = QPushButton("比較與稽核", self.section_quick_nav_bar)
        self.quick_nav_audit_button.setObjectName("industryThemeQuickNavAudit")
        self.quick_nav_audit_button.clicked.connect(
            lambda: self._on_quick_nav_clicked("audit")
        )
        self._quick_nav_group = QButtonGroup(self.section_quick_nav_bar)
        self._quick_nav_group.setExclusive(True)
        self._focus_nav_buttons: dict[str, QPushButton] = {
            "radar": self.quick_nav_browse_button,
            "detail": self.quick_nav_members_button,
            "rotation": self.quick_nav_ranking_button,
            "audit": self.quick_nav_audit_button,
        }
        for btn in (
            self.quick_nav_browse_button,
            self.quick_nav_members_button,
            self.quick_nav_ranking_button,
            self.quick_nav_audit_button,
        ):
            btn.setCheckable(True)
            btn.setStyleSheet(
                f"QPushButton {{ padding: 5px 12px; border-radius: 7px; font-size: 13px; "
                f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
                f"QPushButton:hover {{ color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; }}"
                f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.table_selected}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.accent_hover}; font-weight: 700; }}"
            )
            self._quick_nav_group.addButton(btn)
        self.quick_nav_browse_button.setChecked(True)
        quick_nav_layout.addWidget(self.quick_nav_browse_button)
        quick_nav_layout.addWidget(self.quick_nav_members_button)
        quick_nav_layout.addWidget(self.quick_nav_ranking_button)
        quick_nav_layout.addWidget(self.quick_nav_audit_button)
        quick_nav_layout.addStretch(1)

        # 常駐單一萬用反查框（搜題材關鍵字或 4 碼股票代號反查所屬題材）
        self.unified_search_input = QLineEdit(self.section_quick_nav_bar)
        self.unified_search_input.setObjectName("industryThemeUnifiedSearch")
        self.unified_search_input.setAccessibleName("統一搜尋題材或輸入股票代號反查所屬題材")
        self.unified_search_input.setPlaceholderText("搜題材或 4 碼股號反查…")
        self.unified_search_input.setClearButtonEnabled(True)
        self.unified_search_input.setMinimumWidth(0)
        self.unified_search_input.setMaximumWidth(260)
        self.unified_search_input.setStyleSheet(
            f"QLineEdit {{ padding: 4px 9px; border-radius: 6px; font-size: 11.5px; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"color: {MIDNIGHT_ANALYST.text_primary}; }}"
            f"QLineEdit:focus {{ border-color: {MIDNIGHT_ANALYST.accent}; }}"
        )
        self.unified_search_input.textChanged.connect(self._on_unified_search_changed)
        quick_nav_layout.addWidget(self.unified_search_input)

        # 精簡資料品質與研究邊界徽章（取代散落多處的重複警語）
        self.quality_boundary_badge = QLabel("未載入版本｜非 PIT 研究", self.section_quick_nav_bar)
        self.quality_boundary_badge.setObjectName("industryThemeQualityBoundaryBadge")
        self.quality_boundary_badge.setToolTip(
            "本機目前研究版本；不代表官方來源接受或歷史 PIT。缺值不補零，排行僅納完整覆蓋題材。"
        )
        self.quality_boundary_badge.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 10px; "
            "padding: 3px 9px; font-size: 11px; font-weight: 600;"
        )
        quick_nav_layout.addWidget(self.quality_boundary_badge)
        quick_nav_outer.addLayout(quick_nav_layout)

        # 萬用反查即時匹配結果膠囊列（有輸入時自動展開，點擊直達題材／成員）
        self.unified_search_results_bar = QWidget(self.section_quick_nav_bar)
        self.unified_search_results_bar.setObjectName("industryThemeUnifiedSearchResults")
        self.unified_search_results_layout = QHBoxLayout(self.unified_search_results_bar)
        self.unified_search_results_layout.setContentsMargins(0, 0, 0, 0)
        self.unified_search_results_layout.setSpacing(6)
        self.unified_search_results_bar.hide()
        quick_nav_outer.addWidget(self.unified_search_results_bar)
        self._unified_search_buttons: list[QPushButton] = []

        scroll_container_layout.addWidget(self.section_quick_nav_bar)

        # 「② 題材深挖」專注視角的頂部連貫麵包屑條（可一鍵返回盤面熱力）
        self.detail_focus_breadcrumb_bar = QFrame(self.scroll_container)
        self.detail_focus_breadcrumb_bar.setObjectName("industryThemeDetailBreadcrumb")
        self.detail_focus_breadcrumb_bar.setStyleSheet(
            f"QFrame#industryThemeDetailBreadcrumb {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-left: 3px solid {MIDNIGHT_ANALYST.accent}; "
            "border-radius: 8px; }"
        )
        bc_layout = QHBoxLayout(self.detail_focus_breadcrumb_bar)
        bc_layout.setContentsMargins(10, 6, 10, 6)
        bc_layout.setSpacing(8)
        self.detail_back_to_radar_button = QPushButton("← 回盤面熱力", self.detail_focus_breadcrumb_bar)
        self.detail_back_to_radar_button.setObjectName("industryThemeBackToRadarButton")
        self.detail_back_to_radar_button.setStyleSheet(
            f"QPushButton {{ padding: 3px 9px; border-radius: 6px; font-size: 11.5px; font-weight: 600; "
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
            f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; }}"
        )
        self.detail_back_to_radar_button.clicked.connect(lambda: self.set_focus_mode("radar"))
        self.detail_breadcrumb_title = QLabel("尚未選取題材", self.detail_focus_breadcrumb_bar)
        self.detail_breadcrumb_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13.5px; font-weight: 700; border: none;"
        )
        self.detail_breadcrumb_meta = QLabel("", self.detail_focus_breadcrumb_bar)
        self.detail_breadcrumb_meta.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11.5px; border: none;"
        )
        bc_layout.addWidget(self.detail_back_to_radar_button, 0)
        bc_layout.addWidget(self.detail_breadcrumb_title, 0)
        bc_layout.addWidget(self.detail_breadcrumb_meta, 1)
        self.detail_focus_breadcrumb_bar.hide()
        scroll_container_layout.addWidget(self.detail_focus_breadcrumb_bar)
        self._saved_scroll_position: int | None = None

        self.content = QWidget()
        content_layout = QVBoxLayout(self.content)
        content_layout.setContentsMargins(10, 4, 10, 10)
        content_layout.setSpacing(8)

        self.overview_label = QLabel(
            "尚未載入題材研究版本；請先選取本機已保存版本。"
        )
        self.overview_label.setObjectName("industryThemeShortOverview")
        self.overview_label.setAccessibleName("題材研究短摘要")
        self.overview_label.setWordWrap(True)
        self.overview_label.setTextFormat(Qt.TextFormat.PlainText)
        self.overview_toggle = QPushButton("顯示版本總覽與來源限制（展開）")
        self.overview_toggle.setObjectName("industryThemeOverviewToggle")
        self.overview_toggle.setAccessibleName("展開或收合題材版本總覽")
        self.overview_toggle.setCheckable(True)
        self.overview_toggle.setChecked(False)
        self.overview_toggle.setToolTip(
            "總覽包含版本範圍、映射日期與研究限制；主要流程先選產業鏈與題材。"
        )
        self.overview_toggle.toggled.connect(self._toggle_overview)
        self.overview_label.setVisible(False)

        self.comparison_toggle = QPushButton("雙版本題材原值比較（展開）")
        self.comparison_toggle.setObjectName("industryThemeComparisonToggle")
        self.comparison_toggle.setCheckable(True)
        self.comparison_toggle.setAccessibleName("展開或收合雙版本題材原值比較")
        self.comparison_toggle.toggled.connect(self._toggle_comparison)
        self.comparison_group = QGroupBox("雙版本題材原值並列（非跨期績效）")
        self.comparison_group.setObjectName("industryThemeTwoVersionComparison")
        self.comparison_group.setVisible(False)
        comparison_layout = QVBoxLayout(self.comparison_group)
        comparison_note = QLabel(
            "請各自明選兩個本機 manifest；兩份檔案會分別經既有 reader 驗讀。"
            "讀取後再選鏈與題材，並列原值與各自身份／日期／映射／來源／覆蓋。"
            "缺列、部分覆蓋或缺值顯示「未知」；成員可能不同，不計算差額、排名或績效。"
        )
        comparison_note.setWordWrap(True)
        comparison_note.setTextFormat(Qt.TextFormat.PlainText)
        comparison_layout.addWidget(comparison_note)
        comparison_buttons = QHBoxLayout()
        self.comparison_choose_button = QPushButton("選擇兩個 manifest 並讀取…")
        self.comparison_choose_button.setObjectName("industryThemeChooseTwoVersions")
        self.comparison_choose_button.clicked.connect(self._choose_comparison_snapshots)
        comparison_buttons.addWidget(self.comparison_choose_button)
        self.comparison_load_button = QPushButton("重新讀取所選兩版")
        self.comparison_load_button.setObjectName("industryThemeLoadTwoVersions")
        self.comparison_load_button.clicked.connect(self._load_comparison_snapshots)
        comparison_buttons.addWidget(self.comparison_load_button)
        comparison_buttons.addStretch(1)
        comparison_layout.addLayout(comparison_buttons)
        self.comparison_status = QLabel("尚未明選雙版本。")
        self.comparison_status.setWordWrap(True)
        self.comparison_status.setTextFormat(Qt.TextFormat.PlainText)
        comparison_layout.addWidget(self.comparison_status)
        choice_row = QHBoxLayout()
        self.comparison_chain_filter = QComboBox()
        self.comparison_chain_filter.setAccessibleName("雙版本比較產業鏈")
        self.comparison_theme_filter = QComboBox()
        self.comparison_theme_filter.setAccessibleName("雙版本比較題材")
        self.comparison_chain_filter.currentIndexChanged.connect(self._populate_comparison_theme_filter)
        self.comparison_theme_filter.currentIndexChanged.connect(self._render_comparison)
        choice_row.addWidget(QLabel("鏈"))
        choice_row.addWidget(self.comparison_chain_filter, 1)
        choice_row.addWidget(QLabel("題材"))
        choice_row.addWidget(self.comparison_theme_filter, 1)
        comparison_layout.addLayout(choice_row)
        comparison_columns = QHBoxLayout()
        self.comparison_version_labels: list[QLabel] = []
        self.comparison_coverage_bars: list[QProgressBar] = []
        self.comparison_coverage_status_labels: list[QLabel] = []
        for index in range(2):
            column = QWidget(self.comparison_group)
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(4)
            coverage_bar = QProgressBar(column)
            coverage_bar.setObjectName(f"industryThemeComparisonCoverage{index + 1}")
            coverage_bar.setAccessibleName(f"雙版本第{index + 1}版報酬資料覆蓋")
            coverage_bar.setAccessibleDescription("尚未選擇題材")
            coverage_bar.setTextVisible(True)
            coverage_bar.setFixedHeight(18)
            coverage_bar.setVisible(False)
            coverage_bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; "
                f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary}; "
                "text-align: center; padding: 0px; } "
                f"QProgressBar::chunk {{ background-color: {MIDNIGHT_ANALYST.accent}; }}"
            )
            coverage_status = QLabel("")
            coverage_status.setObjectName(f"industryThemeComparisonCoverageStatus{index + 1}")
            coverage_status.setAccessibleName(f"雙版本第{index + 1}版報酬資料覆蓋狀態")
            coverage_status.setTextFormat(Qt.TextFormat.PlainText)
            coverage_status.setFixedHeight(18)
            coverage_status.setVisible(False)
            self.comparison_coverage_bars.append(coverage_bar)
            self.comparison_coverage_status_labels.append(coverage_status)
            column_layout.addWidget(coverage_bar)
            column_layout.addWidget(coverage_status)
            label = QLabel("尚未讀取版本。")
            label.setObjectName(f"industryThemeComparisonVersion{index + 1}")
            label.setAccessibleName(f"雙版本第{index + 1}版原值與來源脈絡")
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setMinimumHeight(238)
            label.setStyleSheet(
                f"background-color: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 8px;"
            )
            self.comparison_version_labels.append(label)
            column_layout.addWidget(label, 1)
            comparison_columns.addWidget(column, 1)
        comparison_layout.addLayout(comparison_columns)
        content_layout.addWidget(self.comparison_group)

        self.summary_group = QGroupBox("所選版本與限制")
        self.summary_group.setVisible(False)
        summary_layout = QVBoxLayout(self.summary_group)
        self.summary_label = QLabel("尚未載入。")
        self.summary_label.setObjectName("industryThemeSnapshotSummary")
        self.summary_label.setAccessibleName("所選題材研究版本摘要")
        self.summary_label.setWordWrap(True)
        self.summary_label.setTextFormat(Qt.TextFormat.PlainText)
        summary_layout.addWidget(self.summary_label)

        self.observations_group = QGroupBox("步驟 3A｜全市場完整覆蓋觀察重點（跨題材對照）")
        observations_layout = QVBoxLayout(self.observations_group)
        self.observations_guide_label = QLabel(
            "全市場橫向比較（不限上方選定題材）：匯總五個維度的單日領先／落後代表，可對照下方排行挑選感興趣的題材。"
        )
        self.observations_guide_label.setWordWrap(True)
        self.observations_guide_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        observations_layout.addWidget(self.observations_guide_label)
        self.observation_cards_layout = QGridLayout()
        observations_layout.addLayout(self.observation_cards_layout)
        self.observation_missing_label = QLabel("尚未載入題材觀察值。")
        self.observation_missing_label.setWordWrap(True)
        observations_layout.addWidget(self.observation_missing_label)
        self.observation_cards: dict[str, QGroupBox] = {}
        observations_layout.setSpacing(8)
        self.leader_card_topics: dict[str, QLabel] = {}
        self.leader_card_values: dict[str, QLabel] = {}
        self.leader_card_coverages: dict[str, QLabel] = {}
        self.leader_card_breadth_labels: dict[str, QLabel] = {}
        self.leader_card_breadth_bars: dict[str, QWidget] = {}
        self.leader_card_breadth_segments: dict[str, tuple[QFrame, QFrame, QFrame]] = {}
        self.leader_card_institutional_labels: dict[str, QLabel] = {}
        self.leader_card_institutional_bars: dict[str, QWidget] = {}
        self.leader_card_institutional_segments: dict[str, tuple[QFrame, QFrame, QFrame]] = {}
        card_titles = (
            ("return", "領先題材｜平均日漲幅"),
            ("return_laggard", "落後題材｜平均日漲幅"),
            ("turnover", "較高成交金額"),
            ("institutional", "法人淨流向"),
            ("volume", "五日量能"),
        )
        for key, title in card_titles:
            card = QGroupBox(title)
            card_layout = QVBoxLayout(card)
            topic_label = QLabel("尚未載入")
            topic_label.setAccessibleName(f"{title}觀察題材")
            topic_label.setWordWrap(True)
            value_label = QLabel("資料不足")
            value_label.setAccessibleName(f"{title}觀察值")
            value_label.setWordWrap(True)
            value_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 15px; font-weight: 600;"
            )
            coverage_label = QLabel("尚未載入")
            coverage_label.setAccessibleName(f"{title}欄位覆蓋")
            coverage_label.setWordWrap(True)
            card_layout.addWidget(topic_label)
            card_layout.addWidget(value_label)
            if key in {"return", "return_laggard"}:
                breadth_label = QLabel("題材成員漲跌：尚未載入")
                breadth_label.setAccessibleName(f"{title}題材成員漲跌分布")
                breadth_label.setWordWrap(True)
                bar = QWidget(card)
                bar.setAccessibleName(f"{title}題材成員漲跌比例圖")
                bar_layout = QHBoxLayout(bar)
                bar_layout.setContentsMargins(0, 0, 0, 0)
                bar_layout.setSpacing(2)
                segments = []
                for name, color in (
                    ("上漲成員", MIDNIGHT_ANALYST.market_up),
                    ("下跌成員", MIDNIGHT_ANALYST.market_down),
                    ("平盤成員", MIDNIGHT_ANALYST.market_flat),
                ):
                    segment = QFrame(bar)
                    segment.setAccessibleName(name)
                    segment.setMinimumHeight(8)
                    segment.setMaximumHeight(8)
                    segment.setStyleSheet(
                        f"background-color: {color}; border-radius: 4px;"
                    )
                    segment.hide()
                    bar_layout.addWidget(segment, 0)
                    segments.append(segment)
                card_layout.addWidget(breadth_label)
                card_layout.addWidget(bar)
                self.leader_card_breadth_labels[key] = breadth_label
                self.leader_card_breadth_bars[key] = bar
                self.leader_card_breadth_segments[key] = tuple(segments)
                institutional_label = QLabel("題材成員法人淨額：尚未載入")
                institutional_label.setAccessibleName(f"{title}題材成員法人淨額分布")
                institutional_label.setWordWrap(True)
                institutional_bar = QWidget(card)
                institutional_bar.setAccessibleName(f"{title}題材成員法人淨額比例圖")
                institutional_bar_layout = QHBoxLayout(institutional_bar)
                institutional_bar_layout.setContentsMargins(0, 0, 0, 0)
                institutional_bar_layout.setSpacing(2)
                institutional_segments = []
                for name, color in (
                    ("法人淨買超成員", MIDNIGHT_ANALYST.market_up),
                    ("法人淨賣超成員", MIDNIGHT_ANALYST.market_down),
                    ("法人淨額持平成員", MIDNIGHT_ANALYST.market_flat),
                ):
                    segment = QFrame(institutional_bar)
                    segment.setAccessibleName(name)
                    segment.setMinimumHeight(8)
                    segment.setMaximumHeight(8)
                    segment.setStyleSheet(
                        f"background-color: {color}; border-radius: 4px;"
                    )
                    segment.hide()
                    institutional_bar_layout.addWidget(segment, 0)
                    institutional_segments.append(segment)
                card_layout.addWidget(institutional_label)
                card_layout.addWidget(institutional_bar)
                self.leader_card_institutional_labels[key] = institutional_label
                self.leader_card_institutional_bars[key] = institutional_bar
                self.leader_card_institutional_segments[key] = tuple(
                    institutional_segments
                )
            card_layout.addWidget(coverage_label)
            self.observation_cards[key] = card
            self.observation_cards_layout.addWidget(card, 0, len(self.observation_cards) - 1)
            card.hide()
            self.leader_card_topics[key] = topic_label
            self.leader_card_values[key] = value_label
            self.leader_card_coverages[key] = coverage_label
        content_layout.addWidget(self.observations_group)
        # 使用者先看方向、數值和成員分母；版本來源細節仍保留在下方摘要。
        content_layout.removeWidget(self.observations_group)
        content_layout.insertWidget(1, self.observations_group)

        self.return_tiles_toggle = QPushButton("瀏覽完整覆蓋漲跌格（展開）")
        self.return_tiles_toggle.setObjectName("industryThemeReturnTilesToggle")
        self.return_tiles_toggle.setAccessibleName("展開或收合完整覆蓋題材漲跌格")
        self.return_tiles_toggle.setCheckable(True)
        self.return_tiles_toggle.toggled.connect(self._toggle_return_tiles)
        content_layout.addWidget(self.return_tiles_toggle)
        self.return_tiles_group = QGroupBox("完整覆蓋題材漲跌格")
        self.return_tiles_group.setObjectName("industryThemeReturnTilesGroup")
        self.return_tiles_group.setVisible(False)
        return_tiles_layout = QVBoxLayout(self.return_tiles_group)
        self.return_tiles_summary = QLabel("尚未載入題材漲跌格。")
        self.return_tiles_summary.setAccessibleName("題材漲跌格資料日與涵蓋摘要")
        self.return_tiles_summary.setWordWrap(True)
        self.return_tiles_summary.setTextFormat(Qt.TextFormat.PlainText)
        return_tiles_layout.addWidget(self.return_tiles_summary)
        self.return_tiles_note = QLabel(
            "每格等面積，不表示成交金額或題材規模。紅色為正、綠色為負、灰色為零；"
            "只顯示完整漲跌覆蓋的原值。按鈕可用滑鼠或鍵盤選取並定位原題材與成員明細。"
        )
        self.return_tiles_note.setWordWrap(True)
        self.return_tiles_note.setTextFormat(Qt.TextFormat.PlainText)
        self.return_tiles_note.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        return_tiles_layout.addWidget(self.return_tiles_note)
        self.return_tiles_grid_widget = QWidget(self.return_tiles_group)
        self.return_tiles_grid = QGridLayout(self.return_tiles_grid_widget)
        self.return_tiles_grid.setContentsMargins(0, 0, 0, 0)
        self.return_tiles_grid.setHorizontalSpacing(6)
        self.return_tiles_grid.setVerticalSpacing(6)
        return_tiles_layout.addWidget(self.return_tiles_grid_widget)
        content_layout.addWidget(self.return_tiles_group)

        self.turnover_treemap_toggle = QPushButton("瀏覽完整覆蓋成交金額面積圖（展開）")
        self.turnover_treemap_toggle.setObjectName("industryThemeTurnoverTreemapToggle")
        self.turnover_treemap_toggle.setAccessibleName("展開或收合完整覆蓋成交金額面積圖")
        self.turnover_treemap_toggle.setCheckable(True)
        self.turnover_treemap_toggle.toggled.connect(self._toggle_turnover_treemap)
        content_layout.addWidget(self.turnover_treemap_toggle)
        self.turnover_treemap_group = QGroupBox("題材成交金額面積圖（TWD）")
        self.turnover_treemap_group.setObjectName("industryThemeTurnoverTreemapGroup")
        self.turnover_treemap_group.setVisible(False)
        turnover_layout = QVBoxLayout(self.turnover_treemap_group)
        self.turnover_treemap_summary = QLabel("尚未載入成交金額面積圖。")
        self.turnover_treemap_summary.setAccessibleName("成交金額面積圖資料日與完整覆蓋摘要")
        self.turnover_treemap_summary.setWordWrap(True)
        self.turnover_treemap_summary.setTextFormat(Qt.TextFormat.PlainText)
        turnover_layout.addWidget(self.turnover_treemap_summary)
        self.turnover_treemap_note = QLabel(
            "面積只比較圖中最多 20 個完整覆蓋正值題材；其他完整值可沿原產業鏈與題材篩選查閱。"
            "題材成員可能重疊，"
            "各格不可相加作市場占比。零成交金額另列且不占面積；缺值或覆蓋不全不畫格。"
            "這是當前研究版本的每日觀察，不代表歷史 PIT 資格。"
        )
        self.turnover_treemap_note.setWordWrap(True)
        self.turnover_treemap_note.setTextFormat(Qt.TextFormat.PlainText)
        self.turnover_treemap_note.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        turnover_layout.addWidget(self.turnover_treemap_note)
        self.turnover_treemap_canvas = QWidget(self.turnover_treemap_group)
        self.turnover_treemap_canvas.setObjectName("industryThemeTurnoverTreemapCanvas")
        self.turnover_treemap_canvas.installEventFilter(self)
        self.turnover_treemap_canvas.setMinimumHeight(220)
        self.turnover_treemap_canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        turnover_layout.addWidget(self.turnover_treemap_canvas)
        self.turnover_zero_summary = QLabel("零成交金額：無。")
        self.turnover_zero_summary.setAccessibleName("零成交金額題材列")
        self.turnover_zero_summary.setWordWrap(True)
        self.turnover_zero_summary.setTextFormat(Qt.TextFormat.PlainText)
        turnover_layout.addWidget(self.turnover_zero_summary)
        self.turnover_zero_buttons_widget = QWidget(self.turnover_treemap_group)
        self.turnover_zero_buttons_layout = QHBoxLayout(self.turnover_zero_buttons_widget)
        self.turnover_zero_buttons_layout.setContentsMargins(0, 0, 0, 0)
        self.turnover_zero_buttons_layout.setSpacing(6)
        turnover_layout.addWidget(self.turnover_zero_buttons_widget)
        content_layout.addWidget(self.turnover_treemap_group)

        self.ranking_group = QGroupBox("步驟 3B｜強弱排行與多期產業輪動")
        ranking_layout = QVBoxLayout(self.ranking_group)
        self.rotation_chart = IndustryRotationChartWidget(self.ranking_group)
        ranking_layout.addWidget(self.rotation_chart)
        self.ranking_guide_label = QLabel(
            "只列入目標欄位 100% 覆蓋的題材；「兩端對照」會將最強與最弱兩端並列比較。"
            "點擊任一卡片的「查看題材」可立即載入上方步驟 2 明細。"
        )
        self.ranking_guide_label.setWordWrap(True)
        self.ranking_guide_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        ranking_layout.addWidget(self.ranking_guide_label)
        ranking_header = QHBoxLayout()
        ranking_header.addWidget(QLabel("排行類型"))
        self.ranking_type_combo = QComboBox()
        self.ranking_type_combo.setAccessibleName("題材排行類型")
        self.ranking_type_combo.addItem("平均日漲跌幅", "return")
        self.ranking_type_combo.addItem("成交金額", "turnover")
        self.ranking_type_combo.addItem("法人淨股數", "institutional")
        self.ranking_type_combo.addItem("五日成交量倍數", "volume")
        self.ranking_type_combo.currentIndexChanged.connect(self._render_leaderboard)
        ranking_header.addWidget(self.ranking_type_combo)
        ranking_header.addWidget(QLabel("排序方向"))
        self.sorting_direction_combo = QComboBox()
        self.sorting_direction_combo.setAccessibleName("題材排行排序方向")
        self.sorting_direction_combo.addItem("由高到低", False)
        self.sorting_direction_combo.addItem("由低到高", True)
        self.sorting_direction_combo.addItem("兩端對照（各前兩筆）", "both")
        self.sorting_direction_combo.setCurrentIndex(2)
        self.sorting_direction_combo.currentIndexChanged.connect(
            self._render_leaderboard
        )
        ranking_header.addWidget(self.sorting_direction_combo)
        ranking_header.addWidget(QLabel("呈現方式"))
        self.ranking_view_combo = QComboBox()
        self.ranking_view_combo.setAccessibleName("題材排行呈現方式")
        self.ranking_view_combo.addItem("排行卡片", "cards")
        self.ranking_view_combo.addItem("資料表", "table")
        self.ranking_view_combo.currentIndexChanged.connect(
            self._set_ranking_presentation
        )
        ranking_header.addWidget(self.ranking_view_combo)
        ranking_header.addStretch(1)
        ranking_layout.addLayout(ranking_header)

        self.ranking_cards_widget = QWidget(self.ranking_group)
        self.ranking_cards_widget.setObjectName("industryThemeRankingCards")
        self.ranking_cards_layout = QGridLayout(self.ranking_cards_widget)
        self.ranking_cards_layout.setContentsMargins(0, 0, 0, 0)
        self.ranking_cards_layout.setHorizontalSpacing(8)
        self.ranking_cards_layout.setVerticalSpacing(8)
        ranking_layout.addWidget(self.ranking_cards_widget)
        self._ranking_card_buttons: list[QPushButton] = []
        self._ranking_card_columns = 0
        self.ranking_group.installEventFilter(self)

        self.ranking_table = QTableWidget(0, 5)
        self.ranking_table.setObjectName("industryThemeResearchRankingTable")
        self.ranking_table.setAccessibleName("完整覆蓋題材排行表")
        self.ranking_table.setHorizontalHeaderLabels(
            ["位置", "產業鏈", "題材", "觀察值｜中線 0", "覆蓋數"]
        )
        self.ranking_table.setItemDelegateForColumn(3, ObservationBarDelegate(self.ranking_table))
        self.ranking_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ranking_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.ranking_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.ranking_table.setAlternatingRowColors(True)
        self.ranking_table.setWordWrap(True)
        self.ranking_table.verticalHeader().setVisible(False)
        self.ranking_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.ranking_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.ranking_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.ranking_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.ResizeToContents
        )
        self.ranking_table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.ResizeMode.ResizeToContents
        )
        self.ranking_table.cellClicked.connect(self._on_leaderboard_row_clicked)
        ranking_layout.addWidget(self.ranking_table)
        self.ranking_table.hide()
        self.ranking_empty_label = QLabel("尚未載入題材觀察排行。")
        self.ranking_empty_label.setAccessibleName("題材排行缺件說明")
        self.ranking_empty_label.setWordWrap(True)
        self.ranking_empty_label.setTextFormat(Qt.TextFormat.PlainText)
        ranking_layout.addWidget(self.ranking_empty_label)
        self.ranking_note = QLabel(
            "此表只整理欄位覆蓋完整的觀察值，不形成策略結論；低值不自動代表下跌或法人賣超。"
            "長條只對照目前列的共用尺度，中線為零；高低端重疊不重列，單一題材不構成兩端比較。"
            "點選題材可定位原成員。"
        )
        self.ranking_note.setWordWrap(True)
        self.ranking_note.setTextFormat(Qt.TextFormat.PlainText)
        self.ranking_note.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        ranking_layout.addWidget(self.ranking_note)
        content_layout.addWidget(self.ranking_group)

        self.chain_directory_button = QPushButton("瀏覽產業鏈目錄（展開）")
        self.chain_directory_button.setObjectName("industryThemeChainDirectoryButton")
        self.chain_directory_button.setAccessibleName("展開或收合產業鏈卡片目錄")
        self.chain_directory_button.setCheckable(True)
        self.chain_directory_button.setChecked(False)
        self.chain_directory_button.toggled.connect(self._toggle_chain_directory)
        content_layout.addWidget(self.chain_directory_button)

        self.chain_directory_group = QGroupBox("產業鏈卡片目錄")
        self.chain_directory_group.setObjectName("industryThemeChainDirectoryGroup")
        self.chain_directory_group.setVisible(False)
        directory_layout = QVBoxLayout(self.chain_directory_group)
        self.chain_directory_note = QLabel(
            "每條鏈列題材名稱序前三個捷徑；名稱序不是表現排行。"
            "完整題材仍可使用下方產業鏈與題材篩選。"
        )
        self.chain_directory_note.setAccessibleName("產業鏈目錄排序說明")
        self.chain_directory_note.setWordWrap(True)
        self.chain_directory_note.setTextFormat(Qt.TextFormat.PlainText)
        directory_layout.addWidget(self.chain_directory_note)
        self.chain_directory_cards_widget = QWidget(self.chain_directory_group)
        self.chain_directory_cards_layout = QGridLayout(self.chain_directory_cards_widget)
        self.chain_directory_cards_layout.setContentsMargins(0, 0, 0, 0)
        self.chain_directory_cards_layout.setHorizontalSpacing(8)
        self.chain_directory_cards_layout.setVerticalSpacing(8)
        directory_layout.addWidget(self.chain_directory_cards_widget)
        content_layout.addWidget(self.chain_directory_group)

        self.source_details_button = QPushButton("顯示來源與限制")
        self.source_details_button.setObjectName("industryThemeSourceDetailsButton")
        self.source_details_button.setAccessibleName("顯示或收合題材來源與限制")
        self.source_details_button.setCheckable(True)
        self.source_details_button.toggled.connect(self._toggle_source_details)
        content_layout.addWidget(self.source_details_button)
        content_layout.addWidget(self.summary_group)

        self.filter_group = QGroupBox("步驟 1｜先選產業鏈與題材")
        filter_layout = QVBoxLayout(self.filter_group)
        filter_layout.setContentsMargins(8, 2, 8, 4)
        filter_layout.setSpacing(2)
        self.filter_instruction_label = QLabel(
            "版本載入後，先選產業鏈，再明選一個題材；選定後顯示步驟 2 明細。"
        )
        self.filter_group.setToolTip(self.filter_instruction_label.text())
        self.filter_instruction_label.hide()
        self.filter_instruction_label.setObjectName("industryThemeSelectionInstructions")
        self.filter_instruction_label.setAccessibleName("題材研究選擇步驟")
        self.filter_instruction_label.setWordWrap(True)
        self.filter_instruction_label.setTextFormat(Qt.TextFormat.PlainText)
        self.filter_instruction_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        filter_layout.addWidget(self.filter_instruction_label)
        selector_layout = QHBoxLayout()
        selector_layout.setSpacing(6)
        self.chain_filter = QComboBox()
        self.chain_filter.setAccessibleName("產業鏈篩選")
        self.chain_filter.currentIndexChanged.connect(self._on_chain_changed)
        self.theme_filter = QComboBox()
        self.theme_filter.setAccessibleName("題材篩選")
        self.theme_filter.currentIndexChanged.connect(self._on_theme_changed)
        self.chain_filter.setMinimumWidth(0)
        self.theme_filter.setMinimumWidth(0)
        selector_layout.addWidget(QLabel("產業鏈"))
        selector_layout.addWidget(self.chain_filter, 1)
        selector_layout.addWidget(QLabel("題材"))
        selector_layout.addWidget(self.theme_filter, 2)
        self.filter_search_container = QWidget(self.filter_group)
        self.filter_search_container.setObjectName("industryThemeFilterSearchContainer")
        filter_search_layout = QVBoxLayout(self.filter_search_container)
        filter_search_layout.setContentsMargins(0, 0, 0, 0)
        filter_search_layout.setSpacing(4)

        self.filter_more_button = create_more_actions_button(
            "展開或收合題材名稱搜尋與股票反查列",
            object_name="industryThemeFilterMoreButton",
            accessible_name="展開或收合題材搜尋與股票反查",
            targets=[self.filter_search_container],
            expanded=False,
            parent=self.filter_group,
        )
        selector_layout.addWidget(self.filter_more_button)
        filter_layout.addLayout(selector_layout)

        theme_search_layout = QHBoxLayout()
        theme_search_layout.setSpacing(4)
        theme_search_layout.addWidget(QLabel("題材名稱搜尋"))
        self.theme_search_input = QLineEdit()
        self.theme_search_input.setObjectName("industryThemeNameSearchInput")
        self.theme_search_input.setAccessibleName("題材名稱片段搜尋")
        self.theme_search_input.setPlaceholderText("輸入題材名稱片段；跨鏈同名會分列")
        self.theme_search_input.setClearButtonEnabled(True)
        self.theme_search_input.setMinimumWidth(0)
        self.theme_search_input.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.theme_search_input.textChanged.connect(self._search_theme_names)
        theme_search_layout.addWidget(self.theme_search_input, 2)

        self.theme_search_results = QComboBox()
        self.theme_search_results.setObjectName("industryThemeNameSearchResults")
        self.theme_search_results.setAccessibleName("題材名稱搜尋結果，明選鏈與題材")
        self.theme_search_results.setMinimumWidth(0)
        self.theme_search_results.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.theme_search_results.addItem("輸入片段以搜尋題材", None)
        self.theme_search_results.currentIndexChanged.connect(
            self._update_theme_search_controls
        )
        theme_search_layout.addWidget(self.theme_search_results, 3)

        self.theme_search_locate_button = QPushButton("定位題材")
        self.theme_search_locate_button.setObjectName("industryThemeNameSearchLocate")
        self.theme_search_locate_button.setAccessibleName("定位明選的題材搜尋結果")
        self.theme_search_locate_button.clicked.connect(
            self._locate_selected_theme_search_result
        )
        theme_search_layout.addWidget(self.theme_search_locate_button)

        self.theme_search_clear_button = QPushButton("清除")
        self.theme_search_clear_button.setObjectName("industryThemeNameSearchClear")
        self.theme_search_clear_button.setAccessibleName("清除題材名稱搜尋")
        self.theme_search_clear_button.clicked.connect(self.theme_search_input.clear)
        theme_search_layout.addWidget(self.theme_search_clear_button)
        filter_search_layout.addLayout(theme_search_layout)

        self.theme_search_status_label = QLabel("載入版本後可輸入題材名稱片段。")
        self.theme_search_status_label.setObjectName("industryThemeNameSearchStatus")
        self.theme_search_status_label.setAccessibleName("題材名稱搜尋狀態")
        self.theme_search_status_label.setWordWrap(True)
        self.theme_search_status_label.setMinimumWidth(0)
        self.theme_search_status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.theme_search_status_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        self.theme_search_status_label.setVisible(False)
        filter_search_layout.addWidget(self.theme_search_status_label)

        lookup_layout = QHBoxLayout()
        lookup_layout.setSpacing(4)
        lookup_layout.addWidget(QLabel("股票反查"))
        self.stock_lookup_input = QLineEdit()
        self.stock_lookup_input.setObjectName("industryThemeStockLookupInput")
        self.stock_lookup_input.setAccessibleName("股票代號或名稱搜尋")
        self.stock_lookup_input.setPlaceholderText("完整四碼代號或公司名稱片段")
        self.stock_lookup_input.setMinimumWidth(0)
        self.stock_lookup_input.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.stock_lookup_input.textChanged.connect(self._search_stock_lookup)
        lookup_layout.addWidget(self.stock_lookup_input, 2)

        self.stock_lookup_results = QComboBox()
        self.stock_lookup_results.setObjectName("industryThemeStockLookupResults")
        self.stock_lookup_results.setAccessibleName("明選股票反查結果與題材")
        self.stock_lookup_results.setMinimumWidth(0)
        self.stock_lookup_results.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.stock_lookup_results.addItem("請輸入代號或名稱", None)
        self.stock_lookup_results.currentIndexChanged.connect(
            self._on_stock_lookup_result_changed
        )
        lookup_layout.addWidget(self.stock_lookup_results, 3)

        self.stock_lookup_locate_button = QPushButton("定位所選股票")
        self.stock_lookup_locate_button.setObjectName(
            "industryThemeStockLookupLocateButton"
        )
        self.stock_lookup_locate_button.setAccessibleName("定位明選股票題材與成員")
        self.stock_lookup_locate_button.clicked.connect(
            self._locate_selected_stock_lookup_result
        )
        lookup_layout.addWidget(self.stock_lookup_locate_button)
        filter_search_layout.addLayout(lookup_layout)

        self.stock_lookup_status_label = QLabel(
            "尚未載入版本；請先選取本機研究版本。"
        )
        self.stock_lookup_status_label.setObjectName(
            "industryThemeStockLookupStatus"
        )
        self.stock_lookup_status_label.setAccessibleName("股票反查狀態")
        self.stock_lookup_status_label.setWordWrap(True)
        self.stock_lookup_status_label.setMinimumWidth(0)
        self.stock_lookup_status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.stock_lookup_status_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        self.stock_lookup_status_label.setVisible(False)
        filter_search_layout.addWidget(self.stock_lookup_status_label)

        filter_layout.addWidget(self.filter_search_container)
        content_layout.addWidget(self.filter_group)

        self.selected_theme_summary = QLabel(
            "尚未選擇題材。選定後會顯示這個題材的指標與成員；缺值會標為「未提供」。"
        )
        self.selected_theme_summary.setObjectName("industryThemeSelectedSummary")
        self.selected_theme_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.selected_theme_summary.setWordWrap(True)
        self.selected_theme_summary.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-left: 4px solid {MIDNIGHT_ANALYST.text_muted}; "
            "border-radius: 6px; padding: 8px 12px; font-size: 12.5px; font-weight: 600;"
        )
        content_layout.addWidget(self.selected_theme_summary)
        self.theme_overlap_toggle = QPushButton("查看共用成員鄰域（展開）")
        self.theme_overlap_toggle.setObjectName("industryThemeOverlapToggle")
        self.theme_overlap_toggle.setAccessibleName("展開同版本共用成員鄰域")
        self.theme_overlap_toggle.setCheckable(True)
        self.theme_overlap_toggle.setChecked(False)
        self.theme_overlap_toggle.toggled.connect(self._toggle_theme_overlap)
        content_layout.addWidget(self.theme_overlap_toggle)
        self.theme_overlap_group = QGroupBox("共用成員鄰域")
        self.theme_overlap_group.setObjectName("industryThemeOverlapGroup")
        self.theme_overlap_group.setVisible(False)
        overlap_layout = QVBoxLayout(self.theme_overlap_group)
        self.theme_overlap_summary = QLabel("展開後顯示同版本題材的共用成員。")
        self.theme_overlap_summary.setObjectName("industryThemeOverlapSummary")
        self.theme_overlap_summary.setWordWrap(True)
        self.theme_overlap_summary.setTextFormat(Qt.TextFormat.PlainText)
        overlap_layout.addWidget(self.theme_overlap_summary)
        self.theme_overlap_cards_layout = QGridLayout()
        self.theme_overlap_cards_layout.setSpacing(6)
        overlap_layout.addLayout(self.theme_overlap_cards_layout)
        self.theme_overlap_context = QLabel("")
        self.theme_overlap_context.setObjectName("industryThemeOverlapContext")
        self.theme_overlap_context.setWordWrap(True)
        self.theme_overlap_context.setTextFormat(Qt.TextFormat.PlainText)
        overlap_layout.addWidget(self.theme_overlap_context)
        content_layout.addWidget(self.theme_overlap_group)
        self.classification_explorer_toggle = QPushButton(
            "查看所選題材分類成員（展開）"
        )
        self.classification_explorer_toggle.setObjectName(
            "industryThemeClassificationExplorerToggle"
        )
        self.classification_explorer_toggle.setAccessibleName(
            "展開所選產業鏈與題材的靜態分類成員"
        )
        self.classification_explorer_toggle.setCheckable(True)
        self.classification_explorer_toggle.setChecked(False)
        self.classification_explorer_toggle.toggled.connect(
            self._toggle_classification_explorer
        )
        content_layout.addWidget(self.classification_explorer_toggle)
        self.classification_explorer_group = QGroupBox(
            "產業鏈／題材／成員分類"
        )
        self.classification_explorer_group.setObjectName(
            "industryThemeClassificationExplorer"
        )
        self.classification_explorer_group.setAccessibleName(
            "所選題材靜態分類階層與來源"
        )
        self.classification_explorer_group.setVisible(False)
        classification_layout = QVBoxLayout(self.classification_explorer_group)
        self.classification_hierarchy_label = QLabel("尚未選擇題材。")
        self.classification_hierarchy_label.setObjectName(
            "industryThemeClassificationHierarchy"
        )
        self.classification_hierarchy_label.setAccessibleName(
            "產業鏈至題材的分類階層"
        )
        self.classification_hierarchy_label.setWordWrap(True)
        self.classification_hierarchy_label.setTextFormat(Qt.TextFormat.PlainText)
        classification_layout.addWidget(self.classification_hierarchy_label)
        self.classification_members_layout = QVBoxLayout()
        self.classification_members_layout.setSpacing(4)
        classification_layout.addLayout(self.classification_members_layout)
        self.classification_members_status = QLabel("展開後顯示分類成員。")
        self.classification_members_status.setObjectName(
            "industryThemeClassificationMembersStatus"
        )
        self.classification_members_status.setAccessibleName("分類成員顯示範圍")
        self.classification_members_status.setWordWrap(True)
        self.classification_members_status.setTextFormat(Qt.TextFormat.PlainText)
        classification_layout.addWidget(self.classification_members_status)
        content_layout.addWidget(self.classification_explorer_group)
        self._classification_explorer_identity: str | None = None
        self._classification_explorer_key: tuple[str, str] | None = None
        self._classification_explorer_member_limit = 30
        self._theme_overlap_identity: str | None = None
        self._theme_overlap_key: tuple[str, str] | None = None
        self._theme_overlap_buttons: list[QPushButton] = []
        self.theme_detail_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.theme_detail_splitter.setObjectName("industryThemeDetailSplitter")
        self.theme_detail_splitter.setChildrenCollapsible(False)
        content_layout.addWidget(self.theme_detail_splitter)
        self.metrics_group = QGroupBox("步驟 2A｜題材指標與欄位覆蓋")
        self.metrics_group.setMinimumWidth(0)
        metrics_layout = QVBoxLayout(self.metrics_group)
        self.metrics_guide_label = QLabel(
            "有資料的指標依漲跌與規模高亮；無來源資料的欄位淡化顯示「未提供」。"
        )
        self.metrics_guide_label.setWordWrap(True)
        self.metrics_guide_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        metrics_layout.addWidget(self.metrics_guide_label)
        self.metrics_visual_strip = QFrame(self.metrics_group)
        self.metrics_visual_strip.setObjectName("industryThemeMetricsVisualStrip")
        self.metrics_visual_strip.setStyleSheet(
            f"QFrame#industryThemeMetricsVisualStrip {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        self.metrics_visual_strip_layout = QVBoxLayout(self.metrics_visual_strip)
        self.metrics_visual_strip_layout.setContentsMargins(10, 7, 10, 7)
        self.metrics_visual_strip_layout.setSpacing(5)
        self.metrics_visual_strip.hide()
        metrics_layout.addWidget(self.metrics_visual_strip)
        self.metrics_cards_group = QGroupBox("九項指標概觀")
        self.metrics_cards_group.setObjectName("industryThemeMetricCards")
        self.metrics_cards_group.setVisible(False)
        self.metrics_cards_layout = QVBoxLayout(self.metrics_cards_group)
        self.metrics_card_rows: list[QHBoxLayout] = []
        self.metrics_card_labels: list[tuple[QLabel, QLabel, QLabel]] = []
        self._metric_card_widgets: list[QWidget] = []
        self._metric_card_columns = 0
        for _ in range(5):
            card_row = QHBoxLayout()
            card_row.setSpacing(6)
            self.metrics_cards_layout.addLayout(card_row)
            self.metrics_card_rows.append(card_row)
        self.metrics_group.installEventFilter(self)
        metrics_layout.addWidget(self.metrics_cards_group)
        self.metrics_detail_toggle = QPushButton("檢視九項指標原表（展開）")
        self.metrics_detail_toggle.setObjectName("industryThemeMetricsDetailToggle")
        self.metrics_detail_toggle.setAccessibleName("展開或收合九項指標原表")
        self.metrics_detail_toggle.setCheckable(True)
        self.metrics_detail_toggle.toggled.connect(self._toggle_metrics_table)
        metrics_layout.addWidget(self.metrics_detail_toggle)
        self.metrics_table = QTableWidget(0, 3)
        self.metrics_table.setObjectName("industryThemeMetricsTable")
        self.metrics_table.setAccessibleName("題材指標與欄位覆蓋表")
        self.metrics_table.setMinimumHeight(200)
        self.metrics_table.setHorizontalHeaderLabels(["指標", "觀察值", "覆蓋數"])
        self.metrics_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.metrics_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.metrics_table.setAlternatingRowColors(True)
        self.metrics_table.setWordWrap(True)
        self.metrics_table.verticalHeader().setVisible(False)
        self.metrics_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.metrics_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.metrics_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        metrics_layout.addWidget(self.metrics_table)
        self.metrics_table.hide()
        self.theme_detail_splitter.addWidget(self.metrics_group)

        self.members_group = QGroupBox("步驟 2B｜題材成分股與下鑽研究")
        self.members_group.setMinimumWidth(0)
        members_layout = QVBoxLayout(self.members_group)
        members_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        member_actions = QHBoxLayout()
        self.member_selection_label = QLabel("先選取一檔成員股票。")
        self.member_selection_label.setTextFormat(Qt.TextFormat.PlainText)
        self.member_selection_label.setWordWrap(True)
        self.member_selection_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
        )
        member_actions.addWidget(self.member_selection_label, 1)
        member_actions.addWidget(QLabel("呈現方式"))
        self.member_view_combo = QComboBox()
        self.member_view_combo.setAccessibleName("題材成員呈現方式")
        self.member_view_combo.addItem("成員卡片", "cards")
        self.member_view_combo.addItem("資料表", "table")
        self.member_view_combo.currentIndexChanged.connect(
            self._set_member_presentation
        )
        member_actions.addWidget(self.member_view_combo)
        self.open_member_button = QPushButton("研究選取股票")
        self.open_member_button.setObjectName("industryThemeOpenSelectedMember")
        self.open_member_button.setEnabled(False)
        self.open_member_button.clicked.connect(self._open_selected_member)
        member_actions.addWidget(self.open_member_button)
        self.open_member_broker_button = QPushButton("查看分點")
        self.open_member_broker_button.setObjectName("industryThemeOpenSelectedMemberBroker")
        self.open_member_broker_button.setEnabled(False)
        self.open_member_broker_button.setToolTip(
            "使用目前題材版本的資料日查詢所選成員分點；兩者資料涵蓋及品質各自判讀。"
        )
        self.open_member_broker_button.clicked.connect(self._open_selected_member_broker)
        member_actions.addWidget(self.open_member_broker_button)
        members_layout.addLayout(member_actions)
        self.member_tier_bar_host = QFrame(self.members_group)
        self.member_tier_bar_host.setObjectName("industryThemeMemberTierBar")
        self.member_tier_bar_host.setStyleSheet(
            f"QFrame#industryThemeMemberTierBar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; }}"
        )
        self.member_tier_bar_layout = QVBoxLayout(self.member_tier_bar_host)
        self.member_tier_bar_layout.setContentsMargins(10, 6, 10, 6)
        self.member_tier_bar_layout.setSpacing(4)
        self.member_tier_bar_host.hide()
        members_layout.addWidget(self.member_tier_bar_host)
        self.member_table = QTableWidget(0, 4)
        self.member_table.setObjectName("industryThemeMemberTable")
        self.member_table.setAccessibleName("題材成員與分類依據清單")
        self.member_table.setHorizontalHeaderLabels(
            ["股票代號", "股票名稱", "鏈別位置", "分類依據"]
        )
        self.member_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.member_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.member_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.member_table.setAlternatingRowColors(True)
        self.member_table.setWordWrap(True)
        self.member_table.verticalHeader().setVisible(False)
        self.member_table.setItemDelegate(NumericTableDelegate(parent=self.member_table))
        self.member_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.member_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.member_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self.member_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        self.member_table.itemDoubleClicked.connect(self._emit_selected_stock)
        self.member_table.currentCellChanged.connect(self._on_member_cell_changed)
        self.member_cards_widget = QWidget(self.members_group)
        self.member_cards_widget.setObjectName("industryThemeMemberCards")
        self.member_cards_widget.setAccessibleName("題材成員卡片")
        self.member_cards_widget.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        self.member_cards_layout = QGridLayout(self.member_cards_widget)
        self.member_cards_layout.setContentsMargins(0, 0, 0, 0)
        self.member_cards_layout.setSpacing(6)
        self._member_card_buttons: dict[str, QPushButton] = {}
        self._member_card_frames: list[QFrame] = []
        self._member_card_columns = 0
        self.member_cards_widget.installEventFilter(self)
        members_layout.addWidget(self.member_cards_widget)
        member_pagination = QHBoxLayout()
        self.member_page_previous_button = QPushButton("上一頁")
        self.member_page_previous_button.setObjectName("industryThemeMemberPreviousPage")
        self.member_page_previous_button.setAccessibleName("題材成員上一頁")
        self.member_page_previous_button.clicked.connect(
            lambda: self._change_member_page(-1)
        )
        member_pagination.addWidget(self.member_page_previous_button)
        self.member_page_status_label = QLabel("顯示 0 / 0 位成員")
        self.member_page_status_label.setObjectName("industryThemeMemberPageStatus")
        self.member_page_status_label.setAccessibleName("題材成員目前顯示範圍")
        self.member_page_status_label.setTextFormat(Qt.TextFormat.PlainText)
        member_pagination.addWidget(self.member_page_status_label, 1)
        self.member_page_next_button = QPushButton("下一頁")
        self.member_page_next_button.setObjectName("industryThemeMemberNextPage")
        self.member_page_next_button.setAccessibleName("題材成員下一頁")
        self.member_page_next_button.clicked.connect(
            lambda: self._change_member_page(1)
        )
        member_pagination.addWidget(self.member_page_next_button)
        members_layout.addLayout(member_pagination)
        members_layout.addWidget(self.member_table)
        self.member_table.hide()
        self.theme_detail_splitter.addWidget(self.members_group)
        self.theme_detail_splitter.setStretchFactor(0, 4)
        self.theme_detail_splitter.setStretchFactor(1, 6)

        # 方案 1：首屏精簡 4 格盤面焦點 KPI 帶（漲幅領先｜漲幅落後｜高成交焦點｜法人淨流向）
        self.theme_kpi_strip = QFrame(self.content)
        self.theme_kpi_strip.setObjectName("industryThemeKpiStrip")
        self.theme_kpi_strip.setMinimumWidth(0)
        self.theme_kpi_strip.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.theme_kpi_strip_layout = QGridLayout(self.theme_kpi_strip)
        self.theme_kpi_strip_layout.setContentsMargins(0, 0, 0, 0)
        self.theme_kpi_strip_layout.setSpacing(8)
        self._kpi_strip_buttons: list[QPushButton] = []
        self._kpi_strip_columns = 0
        self.theme_kpi_strip.hide()

        # 方案 1：熱力主場（左 65%）× 即時聯動題材抽屜（右 35%）
        self._visual_explorer_mode = "heatmap"
        self._visual_chains_expanded = False
        self._visual_chain_columns = 0
        self._visual_heatmap_columns = 0
        self._visual_chain_cards: list[QFrame] = []
        self._visual_chain_pill_buttons: list[QPushButton] = []
        self._visual_heatmap_buttons: list[QPushButton] = []

        self.theme_exploration_split = QFrame(self.content)
        self.theme_exploration_split.setObjectName("themeExplorationSplitWidget")
        self.theme_exploration_split.setMinimumWidth(0)
        self.theme_exploration_split.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.theme_exploration_split_layout = QBoxLayout(
            QBoxLayout.Direction.LeftToRight, self.theme_exploration_split
        )
        self.theme_exploration_split_layout.setContentsMargins(0, 0, 0, 0)
        self.theme_exploration_split_layout.setSpacing(12)

        self.visual_explorer_card = QFrame(self.theme_exploration_split)
        self.visual_explorer_card.setObjectName("industryThemeVisualExplorer")
        self.visual_explorer_card.setMinimumWidth(0)
        self.visual_explorer_card.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.visual_explorer_card.installEventFilter(self)
        self.visual_explorer_card.setStyleSheet(
            f"QFrame#industryThemeVisualExplorer {{ background-color: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 10px; }}"
        )
        explorer_layout = QVBoxLayout(self.visual_explorer_card)
        explorer_layout.setContentsMargins(14, 12, 14, 12)
        explorer_layout.setSpacing(8)
        self._explorer_header_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._explorer_header_layout.setContentsMargins(0, 0, 0, 0)
        self._explorer_header_layout.setSpacing(6)
        explorer_title_row = QHBoxLayout()
        explorer_title_row.setContentsMargins(0, 0, 0, 0)
        explorer_title_row.setSpacing(8)
        explorer_title = QLabel("盤面題材熱力探索", self.visual_explorer_card)
        explorer_title.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        explorer_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14px; font-weight: 700; border: none;"
        )
        self.visual_explorer_subtitle = QLabel(
            "紅漲、綠跌 ｜ 點選查看成分股",
            self.visual_explorer_card,
        )
        self.visual_explorer_subtitle.setMinimumWidth(0)
        self.visual_explorer_subtitle.setWordWrap(True)
        self.visual_explorer_subtitle.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.visual_explorer_subtitle.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;"
        )
        self._visual_mode_group = QButtonGroup(self.visual_explorer_card)
        self._visual_mode_group.setExclusive(True)
        mode_btn_style = (
            f"QPushButton {{ padding: 3px 9px; font-size: 11px; border-radius: 6px; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
            f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; "
            f"color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
        )
        self.visual_mode_heatmap_button = QPushButton("熱力色塊", self.visual_explorer_card)
        self.visual_mode_heatmap_button.setObjectName("industryThemeVisualModeHeatmap")
        self.visual_mode_heatmap_button.setCheckable(True)
        self.visual_mode_heatmap_button.setChecked(True)
        self.visual_mode_heatmap_button.setStyleSheet(mode_btn_style)
        self.visual_mode_heatmap_button.clicked.connect(lambda: self._set_visual_explorer_mode("heatmap"))
        self.visual_mode_chains_button = QPushButton("產業鏈卡片", self.visual_explorer_card)
        self.visual_mode_chains_button.setObjectName("industryThemeVisualModeChains")
        self.visual_mode_chains_button.setCheckable(True)
        self.visual_mode_chains_button.setStyleSheet(mode_btn_style)
        self.visual_mode_chains_button.clicked.connect(lambda: self._set_visual_explorer_mode("chains"))
        self._visual_mode_group.addButton(self.visual_mode_heatmap_button)
        self._visual_mode_group.addButton(self.visual_mode_chains_button)

        self.visual_chains_expand_button = QPushButton("展開全部產業鏈", self.visual_explorer_card)
        self.visual_chains_expand_button.setObjectName("industryThemeVisualExpandChainsButton")
        self.visual_chains_expand_button.setProperty("variant", "secondary")
        self.visual_chains_expand_button.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.visual_chains_expand_button.clicked.connect(self._toggle_visual_chain_expand)
        self.visual_chains_expand_button.hide()
        explorer_title_row.addWidget(explorer_title)
        explorer_title_row.addWidget(self.visual_explorer_subtitle, 1)
        # 熱力主場 3 維度切換膠囊（依漲幅｜依成交額｜依法人淨流）
        self._heatmap_metric_group = QButtonGroup(self.visual_explorer_card)
        self._heatmap_metric_group.setExclusive(True)
        self._heatmap_metric_buttons: dict[str, QPushButton] = {}
        self.heatmap_metric_bar = QWidget(self.visual_explorer_card)
        self.heatmap_metric_bar.setObjectName("industryThemeHeatmapMetricBar")
        metric_bar_layout = QHBoxLayout(self.heatmap_metric_bar)
        metric_bar_layout.setContentsMargins(0, 0, 0, 0)
        metric_bar_layout.setSpacing(4)
        for m_key, m_label in (("return", "依漲幅"), ("turnover", "依成交額"), ("institutional", "依法人淨流")):
            m_btn = QPushButton(m_label, self.heatmap_metric_bar)
            m_btn.setObjectName(f"industryThemeHeatmapMetric_{m_key}")
            m_btn.setCheckable(True)
            m_btn.setStyleSheet(mode_btn_style)
            m_btn.clicked.connect(lambda _checked=False, k=m_key: self._set_heatmap_metric(k))
            self._heatmap_metric_group.addButton(m_btn)
            self._heatmap_metric_buttons[m_key] = m_btn
            metric_bar_layout.addWidget(m_btn)
        self._heatmap_metric_buttons["return"].setChecked(True)
        self.explorer_controls_host = QWidget(self.visual_explorer_card)
        self.explorer_controls_host.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        controls_row = QHBoxLayout(self.explorer_controls_host)
        controls_row.setContentsMargins(0, 0, 0, 0)
        controls_row.setSpacing(6)
        controls_row.addWidget(self.heatmap_metric_bar, 0)
        controls_row.addWidget(self.visual_mode_heatmap_button, 0)
        controls_row.addWidget(self.visual_mode_chains_button, 0)
        controls_row.addWidget(self.visual_chains_expand_button, 0)
        self._explorer_header_layout.addLayout(explorer_title_row, 1)
        self._explorer_header_layout.addWidget(self.explorer_controls_host, 0)
        explorer_layout.addLayout(self._explorer_header_layout)

        # 產業鏈膠囊快篩列（窄窗自動折行呈現，大量鏈時改以雙列水平捲動）
        self.visual_chain_filter_host = QWidget(self.visual_explorer_card)
        self.visual_chain_filter_host.setObjectName("industryThemeVisualChainFilterBar")
        self.visual_chain_filter_host.setMinimumWidth(0)
        self.visual_chain_filter_layout = QVBoxLayout(self.visual_chain_filter_host)
        self.visual_chain_filter_layout.setContentsMargins(0, 0, 0, 2)
        self.visual_chain_filter_layout.setSpacing(4)
        self._visual_chain_filter_buttons: list[QPushButton] = []
        self._visual_chain_filter_width = 0
        self.chain_scroll = QScrollArea(self.visual_explorer_card)
        self.chain_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chain_scroll.setWidgetResizable(True)
        self.chain_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chain_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chain_scroll.setWidget(self.visual_chain_filter_host)
        self.chain_scroll.setFixedHeight(54)
        if self.chain_scroll.viewport() is not None:
            self.chain_scroll.viewport().installEventFilter(self)
        explorer_layout.addWidget(self.chain_scroll)
        self.heatmap_pager = QWidget()
        pager = QHBoxLayout(self.heatmap_pager)
        pager.setContentsMargins(0, 0, 0, 0)
        self.heatmap_page_label = QLabel()
        pager.addWidget(self.heatmap_page_label, 1)
        self.heatmap_previous = QPushButton("上一頁")
        self.heatmap_next = QPushButton("下一頁")
        self.heatmap_previous.clicked.connect(lambda: self._render_visual_heatmap(self._heatmap_page - 1))
        self.heatmap_next.clicked.connect(lambda: self._render_visual_heatmap(self._heatmap_page + 1))
        pager.addWidget(self.heatmap_previous)
        pager.addWidget(self.heatmap_next)
        self._heatmap_page = 0
        self.heatmap_pager.hide()
        explorer_layout.addWidget(self.heatmap_pager)

        # 熱力色塊主場（預設顯示）
        self.visual_heatmap_host = QWidget(self.visual_explorer_card)
        self.visual_heatmap_host.setObjectName("industryThemeVisualHeatmapGrid")
        self.visual_heatmap_host.setMinimumWidth(0)
        self.visual_heatmap_host.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.visual_heatmap_host.installEventFilter(self)
        self.visual_heatmap_grid = QGridLayout(self.visual_heatmap_host)
        self.visual_heatmap_grid.setContentsMargins(0, 0, 0, 0)
        self.visual_heatmap_grid.setSpacing(8)
        explorer_layout.addWidget(self.visual_heatmap_host)

        # 產業鏈探索卡片（切換至「產業鏈卡片」時顯示）
        self.visual_chain_grid_host = QWidget(self.visual_explorer_card)
        self.visual_chain_grid_host.setMinimumWidth(0)
        self.visual_chain_grid_host.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.visual_chain_grid = QGridLayout(self.visual_chain_grid_host)
        self.visual_chain_grid.setContentsMargins(0, 0, 0, 0)
        self.visual_chain_grid.setSpacing(8)
        self.visual_chain_grid_host.hide()
        explorer_layout.addWidget(self.visual_chain_grid_host)
        self.visual_explorer_empty_label = QLabel(
            "目前快照沒有可用的產業鏈資料。",
            self.visual_explorer_card,
        )
        self.visual_explorer_empty_label.setWordWrap(True)
        self.visual_explorer_empty_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; border: none;"
        )
        explorer_layout.addWidget(self.visual_explorer_empty_label)
        explorer_layout.addStretch(1)

        self.context_guide_card = QFrame(self.theme_exploration_split)
        self.context_guide_card.setObjectName("industryThemeContextGuideCard")
        self.context_guide_card.setMinimumWidth(0)
        self.context_guide_card.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.context_guide_card.setStyleSheet(
            f"QFrame#industryThemeContextGuideCard {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 10px; }}"
        )
        guide_layout = QVBoxLayout(self.context_guide_card)
        guide_layout.setContentsMargins(14, 12, 14, 12)
        guide_layout.setSpacing(8)
        self.context_guide_badge_icon = QLabel("", self.context_guide_card)
        self.context_guide_badge_icon.setObjectName("industryThemeGuideIconBadge")
        self.context_guide_badge_icon.setFixedSize(44, 44)
        self.context_guide_badge_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.context_guide_badge_icon.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.accent}; background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1.5px solid {MIDNIGHT_ANALYST.accent}; border-radius: 10px; font-size: 20px; font-weight: 700;"
        )
        self.context_guide_badge_icon.hide()
        guide_icon_row = QHBoxLayout()
        guide_icon_row.addStretch(1)
        guide_icon_row.addWidget(self.context_guide_badge_icon)
        guide_icon_row.addStretch(1)
        guide_layout.addLayout(guide_icon_row)
        self.context_guide_title = QLabel("題材即時抽屜", self.context_guide_card)
        self.context_guide_title.setObjectName("industryThemeGuideTitle")
        self.context_guide_title.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.context_guide_title.setWordWrap(True)
        self.context_guide_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 15px; font-weight: 700; border: none;"
        )
        self.context_guide_body = QLabel(
            "點選左側任一題材色塊，即時檢視核心指標、資料覆蓋與成分股並直達個股研究。",
            self.context_guide_card,
        )
        self.context_guide_body.setObjectName("industryThemeGuideBody")
        self.context_guide_body.setWordWrap(True)
        self.context_guide_body.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; border: none;"
        )
        # 右側抽屜：2x2 核心指標迷你卡
        self.inspector_metrics_host = QWidget(self.context_guide_card)
        self.inspector_metrics_host.setObjectName("industryThemeInspectorMetrics")
        self.inspector_metrics_grid = QGridLayout(self.inspector_metrics_host)
        self.inspector_metrics_grid.setContentsMargins(0, 0, 0, 0)
        self.inspector_metrics_grid.setSpacing(6)
        self.inspector_metrics_host.hide()

        self.context_guide_visual_host = QWidget(self.context_guide_card)
        self.context_guide_visual_host.setObjectName("industryThemeContextGuideVisuals")
        self.context_guide_visual_layout = QVBoxLayout(self.context_guide_visual_host)
        self.context_guide_visual_layout.setContentsMargins(0, 2, 0, 2)
        self.context_guide_visual_layout.setSpacing(5)
        self.context_guide_visual_host.hide()

        # 右側抽屜：即時成分股快速下鑽清單
        self.inspector_members_host = QWidget(self.context_guide_card)
        self.inspector_members_host.setObjectName("industryThemeInspectorMembers")
        self.inspector_members_layout = QVBoxLayout(self.inspector_members_host)
        self.inspector_members_layout.setContentsMargins(0, 2, 0, 2)
        self.inspector_members_layout.setSpacing(4)
        self.inspector_members_host.hide()

        # 右側抽屜：共用成員鄰域快切膠囊
        self.inspector_overlap_host = QWidget(self.context_guide_card)
        self.inspector_overlap_host.setObjectName("industryThemeInspectorOverlaps")
        self.inspector_overlap_layout = QVBoxLayout(self.inspector_overlap_host)
        self.inspector_overlap_layout.setContentsMargins(0, 2, 0, 0)
        self.inspector_overlap_layout.setSpacing(4)
        self.inspector_overlap_host.hide()

        self.context_guide_steps = QLabel(
            "點選左側題材色塊即可立即在此檢視指標與成分股。",
            self.context_guide_card,
        )
        self.context_guide_steps.setWordWrap(True)
        self.context_guide_steps.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 6px 8px;"
        )
        self.context_guide_jump_button = QPushButton("檢視完整 9 項指標與全部成分股 ↓", self.context_guide_card)
        self.context_guide_jump_button.setObjectName("industryThemeGuideJumpMembersButton")
        self.context_guide_jump_button.setProperty("variant", "primary")
        self.context_guide_jump_button.clicked.connect(self._scroll_to_theme_members)
        self.context_guide_jump_button.hide()

        guide_layout.addWidget(self.context_guide_title)
        guide_layout.addWidget(self.context_guide_body)
        guide_layout.addWidget(self.inspector_metrics_host)
        guide_layout.addWidget(self.context_guide_visual_host)
        guide_layout.addWidget(self.inspector_members_host)
        guide_layout.addWidget(self.inspector_overlap_host)
        guide_layout.addWidget(self.context_guide_steps)
        guide_layout.addWidget(self.context_guide_jump_button)
        guide_layout.addStretch(1)

        self.theme_exploration_split_layout.addWidget(self.visual_explorer_card, 65)
        self.theme_exploration_split_layout.addWidget(self.context_guide_card, 35)
        self.theme_exploration_split.hide()

        self.theme_snapshot_bottom_preview = QFrame(self.content)
        self.theme_snapshot_bottom_preview.setObjectName("themeSnapshotBottomPreviewRow")
        self.theme_snapshot_bottom_preview.setMinimumWidth(0)
        self.theme_snapshot_bottom_preview.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.theme_snapshot_bottom_preview_layout = QBoxLayout(
            QBoxLayout.Direction.LeftToRight, self.theme_snapshot_bottom_preview
        )
        self.theme_snapshot_bottom_preview_layout.setContentsMargins(0, 0, 0, 0)
        self.theme_snapshot_bottom_preview_layout.setSpacing(12)

        self.preview_leaders_card = QFrame(self.theme_snapshot_bottom_preview)
        self.preview_leaders_card.setObjectName("industryThemeBottomLeadersPreview")
        self.preview_leaders_card.setMinimumWidth(0)
        self.preview_leaders_card.setStyleSheet(
            f"QFrame#industryThemeBottomLeadersPreview {{ background-color: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        leaders_card_layout = QVBoxLayout(self.preview_leaders_card)
        leaders_card_layout.setContentsMargins(14, 12, 14, 12)
        leaders_card_layout.setSpacing(6)
        leaders_head = QHBoxLayout()
        leaders_title = QLabel("全市場快篩捷徑｜漲幅領先題材", self.preview_leaders_card)
        leaders_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13px; font-weight: 700; border: none;"
        )
        self.preview_jump_ranking_button = QPushButton("看強弱兩端對照（步驟 3）→", self.preview_leaders_card)
        self.preview_jump_ranking_button.setProperty("variant", "secondary")
        self.preview_jump_ranking_button.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.preview_jump_ranking_button.clicked.connect(self._scroll_to_full_ranking)
        leaders_head.addWidget(leaders_title, 1)
        leaders_head.addWidget(self.preview_jump_ranking_button, 0)
        leaders_card_layout.addLayout(leaders_head)
        leaders_subtitle = QLabel(
            "點擊任一題材直接鎖定並跳轉至下方「步驟 2：指標與成員明細」。",
            self.preview_leaders_card,
        )
        leaders_subtitle.setWordWrap(True)
        leaders_subtitle.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;"
        )
        leaders_card_layout.addWidget(leaders_subtitle)
        self.preview_leaders_grid_host = QWidget(self.preview_leaders_card)
        self.preview_leaders_grid = QGridLayout(self.preview_leaders_grid_host)
        self.preview_leaders_grid.setContentsMargins(0, 0, 0, 0)
        self.preview_leaders_grid.setSpacing(6)
        leaders_card_layout.addWidget(self.preview_leaders_grid_host)
        self.preview_leaders_empty_label = QLabel(
            "目前快照無完整覆蓋之報酬領先題材。",
            self.preview_leaders_card,
        )
        self.preview_leaders_empty_label.setWordWrap(True)
        self.preview_leaders_empty_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; border: none;"
        )
        leaders_card_layout.addWidget(self.preview_leaders_empty_label)
        leaders_card_layout.addStretch(1)

        self.preview_coverage_card = QFrame(self.theme_snapshot_bottom_preview)
        self.preview_coverage_card.setObjectName("industryThemeBottomCoveragePreview")
        self.preview_coverage_card.setMinimumWidth(0)
        self.preview_coverage_card.setStyleSheet(
            f"QFrame#industryThemeBottomCoveragePreview {{ background-color: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        coverage_card_layout = QVBoxLayout(self.preview_coverage_card)
        coverage_card_layout.setContentsMargins(14, 12, 14, 12)
        coverage_card_layout.setSpacing(6)
        coverage_title = QLabel("全市場資料覆蓋率與成交金額焦點", self.preview_coverage_card)
        coverage_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13px; font-weight: 700; border: none;"
        )
        coverage_card_layout.addWidget(coverage_title)
        coverage_subtitle = QLabel(
            "先確認本版快照資料完整度（未覆蓋的指標在步驟 2 會顯示未提供）。",
            self.preview_coverage_card,
        )
        coverage_subtitle.setWordWrap(True)
        coverage_subtitle.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 11px; border: none;"
        )
        coverage_card_layout.addWidget(coverage_subtitle)
        self.preview_coverage_summary_label = QLabel("尚未載入版本覆蓋統計。", self.preview_coverage_card)
        self.preview_coverage_summary_label.setObjectName("industryThemeBottomCoverageSummary")
        self.preview_coverage_summary_label.setWordWrap(True)
        self.preview_coverage_summary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;"
        )
        coverage_card_layout.addWidget(self.preview_coverage_summary_label)
        self.preview_coverage_bars_host = QWidget(self.preview_coverage_card)
        self.preview_coverage_bars_layout = QVBoxLayout(self.preview_coverage_bars_host)
        self.preview_coverage_bars_layout.setContentsMargins(0, 2, 0, 2)
        self.preview_coverage_bars_layout.setSpacing(4)
        coverage_card_layout.addWidget(self.preview_coverage_bars_host)
        self.preview_turnover_list_host = QWidget(self.preview_coverage_card)
        self.preview_turnover_list_layout = QVBoxLayout(self.preview_turnover_list_host)
        self.preview_turnover_list_layout.setContentsMargins(0, 2, 0, 0)
        self.preview_turnover_list_layout.setSpacing(4)
        coverage_card_layout.addWidget(self.preview_turnover_list_host)
        self.preview_turnover_empty_label = QLabel(
            "目前快照無完整覆蓋之成交金額焦點題材。",
            self.preview_coverage_card,
        )
        self.preview_turnover_empty_label.setWordWrap(True)
        self.preview_turnover_empty_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; border: none;"
        )
        coverage_card_layout.addWidget(self.preview_turnover_empty_label)
        coverage_card_layout.addStretch(1)

        self.theme_snapshot_bottom_preview_layout.addWidget(self.preview_leaders_card, 5)
        self.theme_snapshot_bottom_preview_layout.addWidget(self.preview_coverage_card, 5)
        self.theme_snapshot_bottom_preview.hide()

        # 載入版本後先選題材，再顯示方案 1 盤面 KPI 帶、熱力主場×右側抽屜、指標與成員明細。
        exploration_sections = (
            self.filter_group,
            self.selected_theme_summary,
            self.theme_kpi_strip,
            self.theme_exploration_split,
            self.theme_snapshot_bottom_preview,
            self.theme_overlap_toggle,
            self.theme_overlap_group,
            self.classification_explorer_toggle,
            self.classification_explorer_group,
            self.theme_detail_splitter,
        )
        for offset, widget in enumerate(exploration_sections):
            content_layout.removeWidget(widget)
            content_layout.insertWidget(1 + offset, widget)

        quick_nav_layout.addWidget(self.comparison_toggle)
        # 版本總覽保留查閱入口，但不插在使用者第一步之前。
        content_layout.addWidget(self.overview_toggle)
        content_layout.addWidget(self.overview_label)

        for toggle_btn in (
            self.comparison_toggle,
            self.theme_overlap_toggle,
            self.classification_explorer_toggle,
            self.return_tiles_toggle,
            self.turnover_treemap_toggle,
            self.chain_directory_button,
            self.source_details_button,
            self.overview_toggle,
        ):
            self._style_secondary_toggle_button(toggle_btn)

        content_layout.addStretch(1)

        self.content.setMinimumWidth(0)
        scroll_container_layout.addWidget(self.content, 1)
        self.scroll_area.setWidget(self.scroll_container)
        bind_scroll_area_viewport_width(self.scroll_area, self.scroll_container)
        page_layout.addWidget(self.scroll_area, 1)

    @Slot(bool)
    def _toggle_overview(self, expanded: bool) -> None:
        """將版本總覽留在次要區段，不搶先於題材選擇流程。"""
        self.overview_label.setVisible(
            expanded and self._snapshot is not None and not self._closed
        )
        self.overview_toggle.setText(
            "收合版本總覽與來源限制" if expanded
            else "顯示版本總覽與來源限制（展開）"
        )

    @Slot(bool)
    def _toggle_comparison(self, expanded: bool) -> None:
        if self._closed or self._busy or self._snapshot is None:
            expanded = False
            blocker = QSignalBlocker(self.comparison_toggle)
            self.comparison_toggle.setChecked(False)
            del blocker
        self.comparison_group.setVisible(expanded)
        self.comparison_toggle.setText(
            "雙版本題材原值比較（收合）" if expanded else "雙版本題材原值比較（展開）"
        )

    def _invalidate_comparison(self, *, clear_paths: bool = True,
                               collapse: bool = True) -> None:
        """使舊雙版本回呼失效並清除原值；主版本變動時一律呼叫。"""
        self._comparison_generation += 1
        if self._comparison_worker is not None:
            self._comparison_worker.cancel(cooperative=True, wait=False)
        self._comparison_result = None
        self._comparison_error = ""
        self._comparison_snapshots = None
        self._comparison_presentation = None
        if clear_paths:
            self._comparison_paths = None
        self.comparison_status.setText("尚未明選雙版本。")
        self._clear_comparison_coverage()
        for label in self.comparison_version_labels:
            label.setText("尚未讀取版本。")
        blockers = [
            QSignalBlocker(self.comparison_chain_filter),
            QSignalBlocker(self.comparison_theme_filter),
        ]
        self.comparison_chain_filter.clear()
        self.comparison_theme_filter.clear()
        self.comparison_chain_filter.addItem("尚未選擇", None)
        self.comparison_theme_filter.addItem("尚未選擇", None)
        del blockers
        if collapse:
            blocker = QSignalBlocker(self.comparison_toggle)
            self.comparison_toggle.setChecked(False)
            del blocker
            self._toggle_comparison(False)
        self._update_comparison_controls()

    def _choose_comparison_snapshots(self) -> None:
        if (self._closed or self._busy or self._snapshot is None
                or self._comparison_worker is not None):
            return
        original_generation = self._generation
        original_snapshot = self._snapshot
        self._invalidate_comparison(collapse=False)
        self.comparison_status.setText("請依序明選兩份題材 manifest。")
        first_name, _ = QFileDialog.getOpenFileName(
            self, "選取雙版本比較的第一個 manifest", "",
            "題材版本 manifest (*.json);;所有檔案 (*.*)",
        )
        if not first_name:
            self.comparison_status.setText("已取消雙版本明選；比較已清除。")
            return
        second_name, _ = QFileDialog.getOpenFileName(
            self, "選取雙版本比較的第二個 manifest", "",
            "題材版本 manifest (*.json);;所有檔案 (*.*)",
        )
        if not second_name:
            self.comparison_status.setText("已取消雙版本明選；比較已清除。")
            return
        if (self._closed or self._busy or self._generation != original_generation
                or self._snapshot is not original_snapshot
                or self._comparison_worker is not None):
            self._invalidate_comparison()
            return
        self._comparison_paths = (Path(first_name), Path(second_name))
        self._load_comparison_snapshots()

    def _load_comparison_snapshots(self) -> None:
        paths = self._comparison_paths
        if (self._closed or self._busy or self._snapshot is None
                or self._comparison_worker is not None or paths is None):
            return
        self._comparison_generation += 1
        generation = self._comparison_generation
        self._comparison_snapshots = None
        self._comparison_presentation = None
        self._comparison_result = None
        self._comparison_error = ""
        self.comparison_status.setText("正在分別驗讀明選的兩個 manifest…")
        self._clear_comparison_coverage()
        for label in self.comparison_version_labels:
            label.setText("版本讀取中。")
        worker = TaskWorker(_read_theme_comparison_pair, *paths)
        self._comparison_worker = worker
        self._comparison_worker_generation = generation
        worker.finished.connect(self._receive_comparison_result, Qt.ConnectionType.QueuedConnection)
        worker.error.connect(self._receive_comparison_error, Qt.ConnectionType.QueuedConnection)
        worker.cancelled.connect(self._receive_comparison_cancelled, Qt.ConnectionType.QueuedConnection)
        worker.native_thread_finished.connect(self._finish_comparison_load, Qt.ConnectionType.QueuedConnection)
        self._update_comparison_controls()
        try:
            worker.start()
        except Exception as exc:
            self._comparison_worker = None
            self._comparison_worker_generation = None
            self._comparison_result = None
            self._comparison_error = ""
            self._invalidate_comparison(clear_paths=False, collapse=False)
            self.comparison_status.setText(f"雙版本讀取無法啟動：{exc}")
            worker.deleteLater()
            self._update_comparison_controls()

    @Slot(object)
    def _receive_comparison_result(self, result: object) -> None:
        if (self.sender() is self._comparison_worker
                and self._comparison_worker_generation == self._comparison_generation
                and not self._closed):
            self._comparison_result = result

    @Slot(str)
    def _receive_comparison_error(self, error: str) -> None:
        if (self.sender() is self._comparison_worker
                and self._comparison_worker_generation == self._comparison_generation
                and not self._closed):
            self._comparison_error = error

    @Slot()
    def _receive_comparison_cancelled(self) -> None:
        if (self.sender() is self._comparison_worker
                and self._comparison_worker_generation == self._comparison_generation
                and not self._closed):
            self._comparison_error = "雙版本讀取已取消。"

    @Slot()
    def _finish_comparison_load(self) -> None:
        worker = self.sender()
        if worker is not self._comparison_worker:
            return
        generation = self._comparison_worker_generation
        result = self._comparison_result
        error = self._comparison_error
        self._comparison_worker = None
        self._comparison_worker_generation = None
        self._comparison_result = None
        self._comparison_error = ""
        try:
            if self._closed or generation != self._comparison_generation:
                return
            if error:
                self._invalidate_comparison(clear_paths=False, collapse=False)
                self.comparison_status.setText(
                    "雙版本讀取失敗；比較已清除：" + error.splitlines()[0]
                )
                return
            if (type(result) is not tuple or len(result) != 2
                    or any(type(item) is not ThemeResearchSnapshot for item in result)):
                self._invalidate_comparison(clear_paths=False, collapse=False)
                self.comparison_status.setText("雙版本讀取失敗；reader 未回傳兩份有效快照。")
                return
            first, second = result
            if first.identity_sha256 == second.identity_sha256:
                self._invalidate_comparison(clear_paths=False, collapse=False)
                self.comparison_status.setText(
                    "雙版本讀取失敗；兩個 manifest 指向同一快照身份，已清除比較。"
                )
                return
            # 比較結果必須仍依附於目前明確載入的主版本生命週期。
            if self._snapshot is None:
                self._invalidate_comparison()
                return
            keys = {
                (item.chain_name, item.theme_name)
                for snapshot in (first, second)
                for item in (*snapshot.mapping, *snapshot.report.rows)
            }
            chains = sorted({chain for chain, _ in keys})
            blockers = [
                QSignalBlocker(self.comparison_chain_filter),
                QSignalBlocker(self.comparison_theme_filter),
            ]
            self.comparison_chain_filter.clear()
            self.comparison_chain_filter.addItem("選擇鏈", None)
            for chain in chains:
                self.comparison_chain_filter.addItem(chain, chain)
            self.comparison_theme_filter.clear()
            self.comparison_theme_filter.addItem("選擇題材", None)
            del blockers
            self._comparison_snapshots = (first, second)
            self.comparison_status.setText(
                "兩份明選 manifest 已分別驗讀。選擇鏈與題材以查看各自原值；"
                "讀取時間不是官方發布時間，亦不授歷史 PIT 或來源用途資格。"
            )
            self._populate_comparison_theme_filter()
        except Exception as exc:
            self._invalidate_comparison(clear_paths=False, collapse=False)
            self.comparison_status.setText(f"雙版本比較呈現失敗；比較已清除：{exc}")
        finally:
            self._update_comparison_controls()
            worker.deleteLater()

    @Slot(int)
    def _populate_comparison_theme_filter(self, _index: int = -1) -> None:
        snapshots = self._comparison_snapshots
        chain = self.comparison_chain_filter.currentData()
        blockers = [QSignalBlocker(self.comparison_theme_filter)]
        self.comparison_theme_filter.clear()
        self.comparison_theme_filter.addItem("選擇題材", None)
        if snapshots is not None and type(chain) is str:
            themes = sorted({
                theme for snapshot in snapshots
                for item in (*snapshot.mapping, *snapshot.report.rows)
                if item.chain_name == chain
                for theme in (item.theme_name,)
            })
            for theme in themes:
                self.comparison_theme_filter.addItem(theme, theme)
        del blockers
        self._render_comparison()

    @Slot(int)
    def _render_comparison(self, _index: int = -1) -> None:
        snapshots = self._comparison_snapshots
        chain = self.comparison_chain_filter.currentData()
        theme = self.comparison_theme_filter.currentData()
        if snapshots is None or type(chain) is not str or type(theme) is not str:
            self._clear_comparison_coverage()
            for label in self.comparison_version_labels:
                label.setText("讀取完成後請選擇鏈與題材。")
            return
        try:
            presentation = build_theme_return_two_version_presentation(
                snapshots[0], snapshots[1], chain_name=chain, theme_name=theme,
            )
        except Exception as exc:
            self._comparison_presentation = None
            self.comparison_status.setText(f"此題材無法呈現：{exc}")
            self._clear_comparison_coverage()
            for label in self.comparison_version_labels:
                label.setText("未知；此題材無法呈現。")
            return
        self._comparison_presentation = presentation
        for index, observation in enumerate(presentation.observations):
            self._render_comparison_coverage(index, observation)
            value = self._comparison_display_value(observation.mean_return_pct)
            coverage = (f"{observation.returns_coverage} / {observation.member_count} 位成員"
                        if observation.returns_coverage is not None else "未知")
            members = "、".join(observation.stock_ids) if observation.stock_ids else "未知"
            source_ids = "、".join(observation.source_ids) if observation.source_ids else "未知"
            label = self.comparison_version_labels[index]
            label.setText(
                f"明選版本 {index + 1}\n"
                f"鏈／題材：{observation.chain_name}／{observation.theme_name}\n"
                f"平均日漲跌幅（%）：{value}\n"
                f"報酬覆蓋：{coverage}\n"
                f"成員代碼：{members}\n"
                f"報表列：{'有' if observation.row_present else '無（覆蓋未知）'}\n"
                f"資料日：{observation.data_date}\n"
                f"映射版本／可得日：{observation.mapping_snapshot_date}／{observation.mapping_available_date}\n"
                f"讀取時間（known-at，非官方發布）：{observation.known_at}\n"
                f"題材列來源 ID：{source_ids}\n"
                f"manifest SHA-256：{observation.snapshot_identity}"
            )
            label.setToolTip(
                f"平均日漲跌幅完整原值（%）："
                f"{observation.mean_return_pct if observation.mean_return_pct is not None else '未知'}\n"
                f"題材列來源 ID：{source_ids}\n"
                f"manifest SHA-256：{observation.snapshot_identity}"
            )
        self.comparison_status.setText(
            "原值並列完成。兩版本成員集合可不同；未計算差額、變化率、排名或跨期績效。"
        )

    def _clear_comparison_coverage(self) -> None:
        """清除沒有有效題材選取時的覆蓋圖形與狀態。"""
        for bar, status in zip(
            self.comparison_coverage_bars, self.comparison_coverage_status_labels,
        ):
            bar.setVisible(False)
            bar.setRange(0, 1)
            bar.setValue(0)
            bar.setFormat("")
            bar.setAccessibleDescription("尚未選擇題材")
            status.clear()
            status.setAccessibleDescription("")
            status.setVisible(False)

    def _render_comparison_coverage(
        self, index: int, observation: ThemeReturnVersionObservation,
    ) -> None:
        """只用同版報酬覆蓋計數呈現中性比例，不推定缺值為零。"""
        bar = self.comparison_coverage_bars[index]
        status = self.comparison_coverage_status_labels[index]
        bar.setVisible(False)
        bar.setRange(0, 1)
        bar.setValue(0)
        bar.setFormat("")
        bar.setAccessibleDescription("報酬覆蓋未知")
        status.setVisible(False)
        row_present = observation.row_present
        available = observation.returns_coverage
        members = observation.member_count
        if row_present is True and type(available) is int and type(members) is int and members > 0:
            exact = f"報酬覆蓋 {available} / {members} 位成員"
            bar.setRange(0, members)
            bar.setValue(available)
            bar.setFormat(exact)
            bar.setAccessibleDescription(exact)
            bar.setVisible(True)
            return
        if row_present is True and type(members) is int and members == 0:
            message = "報酬覆蓋：不適用（0 位成員；比例未知）"
        else:
            message = "報酬覆蓋：未知（無報表列或覆蓋不可用）"
        status.setText(message)
        status.setAccessibleDescription(message)
        status.setVisible(True)

    @staticmethod
    def _comparison_display_value(value: Decimal | None) -> str:
        """長原值只縮短畫面字串；完整 Decimal 仍保留於 DTO 與提示。"""
        if value is None:
            return "未知"
        original = str(value)
        if value == 0 and ("E" in original or len(original) > 14):
            return "0（完整原值見提示）"
        if len(original) <= 14:
            return original
        shortened = format(value, ".4f")
        if Decimal(shortened) == 0:
            shortened = format(value, ".4E")
        return f"約{shortened}（完整原值見提示）"

    def _update_comparison_controls(self) -> None:
        available = (
            not self._closed and not self._busy and self._snapshot is not None
            and self._comparison_worker is None
        )
        self.comparison_choose_button.setEnabled(available)
        self.comparison_load_button.setEnabled(available and self._comparison_paths is not None)
        self.comparison_toggle.setEnabled(available)
        loaded = self._comparison_snapshots is not None and not self._closed
        self.comparison_chain_filter.setEnabled(loaded)
        self.comparison_theme_filter.setEnabled(loaded)

    def _choose_catalog_root(self) -> None:
        if self._closed or self._busy or self._catalog_scan_worker is not None:
            return
        selected = QFileDialog.getExistingDirectory(
            self,
            "更換本機題材版本庫位置",
            str(self._catalog_root) if self._catalog_root is not None else "",
        )
        if not selected:
            return
        selected_root = Path(selected).resolve()
        self.configure_catalog_root(selected_root)
        self.catalogRootSelected.emit(selected_root)

    def configure_catalog_root(self, root: Path | None) -> None:
        """設定版本庫位置並背景刷新可讀版本清單。"""

        if root is not None and not isinstance(root, Path):
            raise TypeError("root 必須是 pathlib.Path 或 None")
        self._catalog_root = root
        self.catalog_root_label.setText(str(root) if root is not None else "尚未設定")
        if root is None:
            self._clear_catalog_version_list("尚未設定版本庫位置。")
        elif not root.is_dir():
            self._clear_catalog_version_list(
                "這個版本庫路徑目前不存在，沒有可選版本。"
            )
        else:
            self.refresh_catalog_versions()
        self._update_controls()

    def _clear_catalog_version_list(self, message: str) -> None:
        self._catalog_entries = ()
        self.catalog_list_status_label.setToolTip("")
        self.catalog_list_status_label.setAccessibleDescription(message)
        blocker = QSignalBlocker(self.catalog_version_combo)
        self.catalog_version_combo.clear()
        self.catalog_version_combo.addItem("目前沒有可選版本", None)
        del blocker
        self.catalog_list_status_label.setText(message)

    def refresh_catalog_versions(self) -> bool:
        """在背景讀取且完整驗證版本庫中的歷史題材版本。"""

        root = self._catalog_root
        if (
            self._closed or self._busy or self._catalog_scan_worker is not None
            or root is None
        ):
            return False
        if not root.is_dir():
            self._clear_catalog_version_list(
                "這個版本庫路徑目前不存在，沒有可選版本。"
            )
            self._update_controls()
            return False
        self._catalog_scan_generation += 1
        generation = self._catalog_scan_generation
        self._catalog_scan_result = None
        self._catalog_scan_error = ""
        self.catalog_list_status_label.setText("正在驗證版本庫中的已保存版本…")
        worker = TaskWorker(
            list_theme_research_snapshots,
            root,
            known_at=datetime.now(timezone.utc),
        )
        self._catalog_scan_worker = worker
        self._catalog_scan_worker_generation = generation
        worker.finished.connect(
            self._receive_catalog_scan_result, Qt.ConnectionType.QueuedConnection
        )
        worker.error.connect(
            self._receive_catalog_scan_error, Qt.ConnectionType.QueuedConnection
        )
        worker.cancelled.connect(
            self._receive_catalog_scan_cancelled, Qt.ConnectionType.QueuedConnection
        )
        worker.native_thread_finished.connect(
            self._finish_catalog_scan, Qt.ConnectionType.QueuedConnection
        )
        self._update_controls()
        try:
            worker.start()
        except Exception as exc:
            self._catalog_scan_worker = None
            self._catalog_scan_worker_generation = None
            self.catalog_list_status_label.setText(
                f"版本清單無法啟動讀取：{str(exc).splitlines()[0]}"
            )
            worker.deleteLater()
            self._update_controls()
            return False
        return True

    @Slot(object)
    def _receive_catalog_scan_result(self, result: object) -> None:
        if (
            self.sender() is self._catalog_scan_worker
            and self._catalog_scan_worker_generation == self._catalog_scan_generation
            and not self._closed
        ):
            self._catalog_scan_result = result

    @Slot(str)
    def _receive_catalog_scan_error(self, error: str) -> None:
        if (
            self.sender() is self._catalog_scan_worker
            and self._catalog_scan_worker_generation == self._catalog_scan_generation
            and not self._closed
        ):
            self._catalog_scan_error = error

    @Slot()
    def _receive_catalog_scan_cancelled(self) -> None:
        if (
            self.sender() is self._catalog_scan_worker
            and self._catalog_scan_worker_generation == self._catalog_scan_generation
            and not self._closed
        ):
            self._catalog_scan_error = "版本清單讀取已取消。"

    @Slot()
    def _finish_catalog_scan(self) -> None:
        worker = self.sender()
        if worker is not self._catalog_scan_worker:
            return
        result = self._catalog_scan_result
        error = self._catalog_scan_error
        self._catalog_scan_worker = None
        self._catalog_scan_worker_generation = None
        self._catalog_scan_result = None
        self._catalog_scan_error = ""
        try:
            if self._closed:
                return
            if error:
                self._clear_catalog_version_list(
                    "版本清單讀取失敗：" + error.splitlines()[0]
                )
            elif not isinstance(result, ThemeSnapshotCatalogResult):
                self._clear_catalog_version_list("版本清單沒有回傳可核驗的讀取結果。")
            else:
                self._render_catalog_version_list(result)
        finally:
            self._update_controls()
            worker.deleteLater()

    def _render_catalog_version_list(
        self, result: ThemeSnapshotCatalogResult,
    ) -> None:
        self._catalog_entries = result.entries
        blocker = QSignalBlocker(self.catalog_version_combo)
        self.catalog_version_combo.clear()
        if not result.entries:
            self.catalog_version_combo.addItem("目前沒有可讀版本", None)
        else:
            self.catalog_version_combo.addItem(
                f"選擇版本（{len(result.entries)} 個已核驗）", None
            )
            for index, entry in enumerate(result.entries):
                kind = (
                    "價量研究" if entry.schema == "baldr.theme_research_snapshot.v1"
                    else "法人流向（櫃買）"
                )
                mapping = entry.snapshot.mapping
                covered_themes = len({(row.chain_name, row.theme_name) for row in mapping})
                covered_stocks = len({row.stock_id for row in mapping})
                warning_count = len(entry.snapshot.report.warnings)
                quality = "已核驗／無提醒" if warning_count == 0 else f"已核驗／{warning_count} 項提醒"
                label = (
                    f"{entry.data_date.isoformat()}｜{kind}｜"
                    f"{covered_themes} 個題材／{covered_stocks} 檔股票｜{quality}"
                )
                self.catalog_version_combo.addItem(label, index)
                details = (
                    f"資料日：{entry.data_date.isoformat()}\n"
                    f"版本類型：{kind}\n"
                    f"映射涵蓋：{covered_themes} 個產業鏈／題材組合、{covered_stocks} 檔股票\n"
                    f"讀取品質：已通過完整版本 reader；{warning_count} 項資料提醒\n"
                    f"保存時間：{entry.saved_completed_at.isoformat()}\n"
                    f"版本識別：{entry.identity_sha256}"
                )
                self.catalog_version_combo.setItemData(
                    self.catalog_version_combo.count() - 1,
                    details,
                    Qt.ItemDataRole.ToolTipRole,
                )
        del blocker
        if not result.entries:
            if result.limited:
                message = (
                    "版本庫候選超過安全檢查範圍，沒有宣稱清單完整："
                    + (result.limit_reason or "讀取上限已達")
                )
            elif result.candidate_count:
                message = (
                    f"找到 {result.candidate_count} 個版本候選，但都未通過讀取驗證；"
                    "停留查看拒絕原因，或確認版本檔是否完整。"
                )
            else:
                message = "目前版本庫沒有已保存的題材版本。"
        else:
            message = f"已核驗 {result.verified_count} 個可讀版本。"
            rejected = len(result.rejections)
            if rejected:
                message += f"另有 {rejected} 個候選未通過驗證（停留查看原因）。"
            if result.limited:
                message += "已達安全檢查上限，清單可能不完整。"
        rejection_details = "\n".join(
            f"{item.path}：{item.reason}"
            for item in result.rejections[:8]
        )
        if len(result.rejections) > 8:
            rejection_details += f"\n另有 {len(result.rejections) - 8} 個拒絕原因未顯示。"
        self.catalog_list_status_label.setToolTip(rejection_details)
        self.catalog_list_status_label.setAccessibleDescription(
            message + ("\n" + rejection_details if rejection_details else "")
        )
        self.catalog_list_status_label.setText(message)
        if self._snapshot is None and not self._busy and result.entries and self.catalog_version_combo.count() > 1:
            self.catalog_version_combo.setCurrentIndex(1)
            self._load_selected_catalog_version()

    def _load_selected_catalog_version(self) -> None:
        if self._closed or self._busy:
            return
        selected = self.catalog_version_combo.currentData(Qt.ItemDataRole.UserRole)
        if type(selected) is not int or not 0 <= selected < len(self._catalog_entries):
            self.status_label.setText("先從已核驗版本清單選擇一個版本。")
            return
        entry = self._catalog_entries[selected]
        self.load_snapshot(
            entry.manifest_path,
            expected_identity_sha256=entry.identity_sha256,
        )

    def load_latest_snapshot(self) -> bool:
        """在明示的本機目錄尋找最新可讀價量版本；不建立或改寫版本。"""

        if self._closed or self._busy:
            return False
        if self._catalog_root is None:
            self.status_label.setText(
                "尚未設定題材版本庫；請先設定版本庫位置，或從已核驗清單選擇版本。"
            )
            return False
        return self._start_snapshot_load(
            resolve_latest_theme_research_snapshot,
            self._catalog_root,
            kwargs={
                "known_at": datetime.now(timezone.utc),
                "schema": "price-v1",
            },
            load_kind="catalog",
            status="正在已設定的本機目錄尋找最新可讀 price-v1；舊版本已清除。",
        )

    def load_snapshot(
        self,
        path: Path,
        *,
        expected_identity_sha256: str | None = None,
    ) -> None:
        """背景讀取指定 manifest；新讀取開始即清除舊版本可操作狀態。"""

        if not isinstance(path, Path):
            raise TypeError("path 必須是 pathlib.Path")
        if expected_identity_sha256 is not None and not isinstance(
            expected_identity_sha256, str
        ):
            raise TypeError("expected_identity_sha256 必須是字串或 None")

        kwargs = (
            {"expected_identity_sha256": expected_identity_sha256}
            if expected_identity_sha256 is not None
            else {}
        )
        self._start_snapshot_load(
            read_theme_research_snapshot,
            path,
            kwargs=kwargs,
            load_kind="manifest",
            status="正在讀取明選的本機研究版本；舊版本已清除。",
        )

    def _confirm_load_replacement(self) -> tuple[QPlainTextEdit | None, str] | None:
        """確認版本切換不會靜默丟棄忙碌中的筆記或未保存草稿。"""

        notes_widget, notes_editor = self._notes_editor_context()
        notes_is_busy = (
            getattr(notes_widget, "is_busy", None) if notes_widget is not None else None
        )
        if callable(notes_is_busy) and notes_is_busy():
            self.status_label.setText("題材筆記工作進行中；完成後再切換研究版本。")
            return None
        draft = notes_editor.toPlainText() if notes_editor is not None else ""
        original_generation = self._generation
        original_snapshot = self._snapshot
        original_worker = self._worker
        if draft:
            answer = QMessageBox.question(
                self,
                "切換題材版本",
                "切換版本會清除此頁未保存的題材研究草稿；已保存筆記與來源檔案不會更動。要繼續嗎？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.status_label.setText("已取消版本切換；目前版本與未保存草稿仍保留。")
                return None
        if (
            self._closed
            or self._busy
            or self._generation != original_generation
            or self._snapshot is not original_snapshot
            or self._worker is not original_worker
            or (notes_editor is not None and notes_editor.toPlainText() != draft)
            or (callable(notes_is_busy) and notes_is_busy())
        ):
            self.status_label.setText("研究或筆記工作已改變；未執行先前的版本切換。")
            return None
        return notes_editor, draft

    def _start_snapshot_load(
        self,
        task_function: Callable[..., object],
        *args: object,
        kwargs: dict[str, object],
        load_kind: str,
        status: str,
    ) -> bool:
        if self._closed or self._busy:
            return False
        confirmed = self._confirm_load_replacement()
        if confirmed is None:
            return False
        notes_editor, draft = confirmed

        self._invalidate_comparison()
        self._generation += 1
        generation = self._generation
        self._snapshot = None
        self._result = None
        self._error = ""
        self._cancelled = False
        self._clear_snapshot_view()
        self.snapshotChanged.emit(None)
        self._busy = True
        self.status_label.setText(status)
        self._update_controls()
        worker = TaskWorker(task_function, *args, **kwargs)
        self._worker = worker
        self._worker_generation = generation
        self._load_kind = load_kind
        worker.finished.connect(
            self._receive_snapshot, Qt.ConnectionType.QueuedConnection
        )
        worker.error.connect(
            self._receive_error, Qt.ConnectionType.QueuedConnection
        )
        worker.cancelled.connect(
            self._receive_cancelled, Qt.ConnectionType.QueuedConnection
        )
        worker.native_thread_finished.connect(
            self._finish_snapshot_load, Qt.ConnectionType.QueuedConnection
        )
        self._update_controls()
        try:
            worker.start()
        except Exception as exc:
            self._worker = None
            self._worker_generation = None
            self._busy = False
            self._result = None
            self._error = ""
            self._cancelled = False
            self.status_label.setText(f"題材版本讀取無法啟動：{exc}")
            self.snapshotChanged.emit(None)
            worker.deleteLater()
            self._update_controls()
            return False
        if notes_editor is not None and draft and notes_editor.toPlainText() == draft:
            notes_editor.clear()
        return True

    def set_snapshot(self, snapshot: ThemeResearchSnapshot) -> None:
        """設定已讀取的 typed snapshot，並清除前一版本的篩選與選取。"""

        if self._closed:
            return
        if not isinstance(snapshot, ThemeResearchSnapshot):
            raise TypeError("snapshot 必須是 ThemeResearchSnapshot")
        self._invalidate_comparison()
        self._generation += 1
        if self._worker is not None:
            self._worker.cancel(cooperative=True, wait=False)
        self._result = None
        self._error = ""
        self._cancelled = False
        self._clear_classification_explorer(collapse=True)
        self._snapshot = snapshot
        try:
            self._apply_snapshot(snapshot)
        except Exception as exc:
            self._snapshot = None
            self._clear_snapshot_view()
            self.status_label.setText(f"題材版本呈現失敗；沒有沿用舊版本：{exc}")
            self.snapshotChanged.emit(None)
            self._busy = self._worker is not None
            self._update_controls()
            return
        self.snapshotChanged.emit(snapshot)
        self._busy = self._worker is not None
        if self._busy:
            self.status_label.setText("已指定新版本；背景舊讀取正在合作式取消。")
        else:
            self.status_label.setText("已載入所選本機研究版本。")
        self._update_controls()

    def build_latest_snapshot(self) -> bool:
        """在背景依最新資料庫行情建立題材快照，完成後重新掃描並載入最新版本。"""
        if (
            self._closed
            or self._build_latest_snapshot_callback is None
            or self._build_worker is not None
            or self._catalog_root is None
        ):
            return False
        catalog_root = self._catalog_root
        self.build_latest_snapshot_button.setEnabled(False)
        self.build_latest_snapshot_button.setText("建立快照中…")
        self.status_label.setText("正在依最新行情建立產業與題材快照…")
        worker = TaskWorker(self._build_latest_snapshot_callback, catalog_root)
        self._build_worker = worker
        worker.finished.connect(self._on_build_snapshot_finished)
        worker.error.connect(self._on_build_snapshot_error)
        worker.cancelled.connect(self._on_build_snapshot_cancelled)
        worker.native_thread_finished.connect(worker.deleteLater)
        self._update_controls()
        worker.start()
        return True

    def _release_build_worker(self) -> None:
        self._build_worker = None
        self.build_latest_snapshot_button.setText("更新最新快照")
        self._update_controls()

    def _on_build_snapshot_finished(self, _result: object) -> None:
        self._release_build_worker()
        if self._closed:
            return
        self.status_label.setText("最新題材快照已建立，正在載入最新版本…")
        self.refresh_catalog_versions()
        self.load_latest_snapshot()
        self.snapshotBuilt.emit()

    def _on_build_snapshot_error(self, error_message: str) -> None:
        self._release_build_worker()
        if self._closed:
            return
        first_line = str(error_message or "建立題材快照失敗").splitlines()[0]
        self.status_label.setText(f"建立最新題材快照失敗：{first_line}")

    def _on_build_snapshot_cancelled(self) -> None:
        self._release_build_worker()

    def is_busy(self) -> bool:
        return self._busy or self._catalog_scan_worker is not None or self._build_worker is not None

    def _notes_editor_context(self) -> tuple[QWidget | None, QPlainTextEdit | None]:
        editor = self.findChild(QPlainTextEdit, "themeResearchNoteEditor")
        if editor is None:
            return None, None
        candidate: QWidget | None = editor
        while candidate is not None and candidate is not self:
            if callable(getattr(candidate, "is_busy", None)):
                return candidate, editor
            candidate = candidate.parentWidget()
        return None, editor

    def clear_research(self) -> bool:
        """清除目前呈現與未保存草稿；不刪除來源或已保存筆記。"""

        if self._closed:
            return False
        has_current_load = (
            self._worker is not None
            and self._worker_generation == self._generation
        )
        if self._snapshot is None and not has_current_load:
            return False

        notes_widget, notes_editor = self._notes_editor_context()
        notes_is_busy = (
            getattr(notes_widget, "is_busy", None) if notes_widget is not None else None
        )
        if callable(notes_is_busy) and notes_is_busy():
            self.status_label.setText(
                "題材筆記工作進行中；請等待完成後再清除研究。"
            )
            return False

        has_unsaved_draft = (
            notes_editor is not None and bool(notes_editor.toPlainText())
        )
        original_generation = self._generation
        original_snapshot = self._snapshot
        original_worker = self._worker
        if has_unsaved_draft:
            answer = QMessageBox.question(
                self,
                "清除研究",
                "只清除此頁目前顯示的題材研究。尚未保存的研究草稿會一併清除；"
                "已保存筆記與來源檔案不會刪除。要繼續嗎？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.status_label.setText(
                    "已取消清除；目前研究版本與未保存草稿仍保留。"
                )
                return False

        if (self._closed or self._generation != original_generation
            or self._snapshot is not original_snapshot or self._worker is not original_worker
            or callable(notes_is_busy) and notes_is_busy()):
            self.status_label.setText("研究或筆記工作已改變；未執行先前的清除確認。")
            return False

        worker = self._worker
        self._invalidate_comparison()
        self._generation += 1
        self._snapshot = None
        self._result = None
        self._error = ""
        self._cancelled = False
        self._clear_snapshot_view()
        ranking_blockers = [
            QSignalBlocker(self.ranking_type_combo),
            QSignalBlocker(self.sorting_direction_combo),
        ]
        self.ranking_type_combo.setCurrentIndex(0)
        self.sorting_direction_combo.setCurrentIndex(
            self.sorting_direction_combo.findData(False)
        )
        del ranking_blockers
        self.snapshotChanged.emit(None)
        if notes_editor is not None and notes_editor.toPlainText():
            notes_editor.clear()

        if worker is not None:
            worker.cancel(cooperative=True, wait=False)
            self._busy = True
            self.status_label.setText(
                "研究已清除；正在合作式停止背景讀取，完成前不能載入其他版本。"
            )
        else:
            self._busy = False
            self.status_label.setText("研究版本已清除。")
        self._update_controls()
        return True

    def begin_shutdown(self) -> None:
        """對齊主視窗關閉協議，合作式停止背景讀取與輪動圖表查詢。"""
        self.shutdown()

    def shutdown(self) -> None:
        """失效所有回呼並非阻塞地要求背景讀取取消。"""

        if self._closed:
            return
        self._closed = True
        self._generation += 1
        self._catalog_scan_generation += 1
        self._invalidate_comparison()
        self._snapshot = None
        self.snapshotChanged.emit(None)
        for worker in (self._worker, self._catalog_scan_worker, self._build_worker):
            if worker is not None:
                try:
                    worker.cancel(cooperative=True, wait=False)
                except RuntimeError:
                    continue
        if hasattr(self, "rotation_chart") and self.rotation_chart is not None:
            try:
                self.rotation_chart.begin_shutdown()
            except RuntimeError:
                pass
        self._clear_snapshot_view()
        self.status_label.setText("頁面已關閉；背景讀取正在合作式結束。")
        self._update_controls()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        """頁面關閉時同步失效題材比較與其背景回呼。"""
        self.shutdown()
        super().closeEvent(event)

    @Slot(object)
    def _receive_snapshot(self, result: object) -> None:
        if (
            self.sender() is self._worker
            and self._worker_generation == self._generation
            and not self._closed
        ):
            self._result = result

    @Slot(str)
    def _receive_error(self, error: str) -> None:
        if (
            self.sender() is self._worker
            and self._worker_generation == self._generation
            and not self._closed
        ):
            self._error = error

    @Slot()
    def _receive_cancelled(self) -> None:
        if (
            self.sender() is self._worker
            and self._worker_generation == self._generation
            and not self._closed
        ):
            self._cancelled = True

    @Slot()
    def _finish_snapshot_load(self) -> None:
        worker = self.sender()
        if worker is not self._worker:
            return
        generation = self._worker_generation
        result = self._result
        error = self._error
        cancelled = self._cancelled
        load_kind = self._load_kind
        self._worker = None
        self._worker_generation = None
        self._busy = False
        try:
            if self._closed:
                return
            if generation != self._generation:
                if self._snapshot is not None:
                    self.status_label.setText("已載入所選本機研究版本。")
                elif not self._closed:
                    self.status_label.setText("研究版本已清除；背景讀取已停止。")
                return
            if cancelled:
                self._snapshot = None
                self._clear_snapshot_view()
                self.status_label.setText("題材版本讀取已取消；沒有沿用舊版本。")
                self.snapshotChanged.emit(None)
                return
            if error:
                self._snapshot = None
                self._clear_snapshot_view()
                self.status_label.setText(
                    "題材版本讀取失敗；沒有沿用舊版本：" + error.splitlines()[0]
                )
                self.snapshotChanged.emit(None)
                return
            if not isinstance(result, ThemeResearchSnapshot):
                if load_kind == "catalog" and isinstance(
                    result, ThemeSnapshotCatalogResult
                ):
                    entry = result.selected
                    if entry is None:
                        self._snapshot = None
                        self._clear_snapshot_view()
                        if result.limited:
                            reason = result.limit_reason or "搜尋範圍未能完整核實"
                            message = (
                                "未宣稱最新版本：有界搜尋已停止（"
                                + reason
                                + "）。可縮小版本庫，或從已核驗清單選擇其他版本。"
                            )
                        elif result.rejections:
                            rejection = result.rejections[0]
                            message = (
                                "目前目錄沒有可讀的 price-v1 版本；首項拒絕："
                                f"{rejection.path.name}（{rejection.reason}）。"
                                "可檢查來源完整性，或從已核驗清單選擇其他版本。"
                            )
                        else:
                            message = (
                                "目前目錄沒有可讀的 price-v1 版本；"
                                "可檢查版本庫，或從已核驗清單選擇版本。"
                            )
                        self.status_label.setText(message)
                        self.snapshotChanged.emit(None)
                        return
                    snapshot = entry.snapshot
                    if not isinstance(snapshot, ThemeResearchSnapshot):
                        raise TypeError("catalog entry 未回傳 ThemeResearchSnapshot")
                    self._snapshot = snapshot
                    self._apply_snapshot(snapshot)
                    self.snapshotChanged.emit(snapshot)
                    skipped = len(result.rejections)
                    suffix = f"；拒絕候選 {skipped} 項" if skipped else ""
                    self.status_label.setText(
                        f"已載入最新可讀 price-v1（資料日 {entry.data_date.isoformat()}）{suffix}。"
                    )
                else:
                    self._snapshot = None
                    self._clear_snapshot_view()
                    self.status_label.setText(
                        "題材版本讀取失敗；讀者未回傳 ThemeResearchSnapshot。"
                    )
                    self.snapshotChanged.emit(None)
                    return
            else:
                self._snapshot = result
                self._apply_snapshot(result)
                self.snapshotChanged.emit(result)
                self.status_label.setText("已載入明選的本機研究版本。")
        except Exception as exc:
            self._snapshot = None
            self._clear_snapshot_view()
            self.status_label.setText(f"題材版本呈現失敗；沒有沿用舊版本：{exc}")
            self.snapshotChanged.emit(None)
        finally:
            self._result = None
            self._error = ""
            self._cancelled = False
            self._update_controls()
            worker.deleteLater()

    def _apply_snapshot(self, snapshot: ThemeResearchSnapshot) -> None:
        self._clear_snapshot_view()
        self._presentation = build_theme_research_presentation(snapshot)
        self._ascending_presentation = build_theme_research_presentation(
            snapshot,
            ascending=True,
        )
        report = snapshot.report
        self.version_status_label.setText(
            f"目前版本已載入｜資料日 {report.data_date.isoformat()}｜"
            f"映射版本 {report.mapping_snapshot_date}｜版本識別 {snapshot.identity_sha256[:12]}"
        )
        rows = tuple(report.rows)
        self._rows_by_theme = {
            (row.chain_name, row.theme_name): row
            for row in rows
        }
        self._mapping_by_theme_stock = {}
        for mapping_row in snapshot.mapping:
            key = (
                mapping_row.chain_name,
                mapping_row.theme_name,
                mapping_row.stock_id,
            )
            self._mapping_by_theme_stock.setdefault(key, mapping_row)

        chain_names = [directory.chain_name for directory in self._presentation.chains]
        theme_keys = {(row.chain_name, row.theme_name) for row in rows}
        member_ids = {
            stock_id
            for directory in self._presentation.chains
            for stock_id in directory.stock_ids
        }
        if not member_ids:
            member_ids = {stock_id for row in rows for stock_id in row.stock_ids}

        self.summary_label.setText(
            "\n".join((
                f"資料日：{report.data_date.isoformat()}　｜　讀取時間：{report.known_at.isoformat()}",
                f"映射版本日期：{report.mapping_snapshot_date}　｜　映射可得日期：{report.mapping_available_date}",
                f"產業鏈：{len(chain_names)}　｜　題材：{len(theme_keys)}　｜　不重複成員：{len(member_ids)}",
                f"版本 identity SHA-256：{snapshot.identity_sha256}",
                "限制：這是使用者明選的本機目前研究版本；不代表官方來源接受或歷史 PIT。",
                "缺值與欄位覆蓋分開呈現；Decimal 只顯示保存值，不換算、不補零。",
                "本機版本讀取器不提供交易日曆；五日成交量倍數未提供時保留缺件。",
                "研究狀態：" + str(report.status),
                "來源提醒：" + ("；".join(report.warnings) if report.warnings else "沒有額外提醒。"),
            ))
        )
        missing_fields = []
        if any(row.coverage.returns < row.coverage.members for row in rows):
            missing_fields.append("價格漲跌")
        if any(row.coverage.turnover < row.coverage.members for row in rows):
            missing_fields.append("成交金額")
        if any(
            row.coverage.institutional_shares < row.coverage.members
            or row.coverage.institutional_amount < row.coverage.members
            for row in rows
        ):
            missing_fields.append("法人資料")
        if any(row.coverage.volume_history < row.coverage.members for row in rows):
            missing_fields.append("五日量能")

        warning_labels = {
            "mapping_clock_unavailable_or_future": "分類版本可得時間缺件",
            "mapping_not_date_aligned": "分類版本未與資料日對齊",
            "five_session_calendar_unavailable": "五日交易日曆未核",
            "price_clock_or_source_unavailable": "價格來源或可得時間缺件",
            "flow_clock_or_source_unavailable": "法人來源或可得時間缺件",
            "institutional_tpex_diagnostics_only": "僅上櫃三大法人股數診斷",
            "non_tpex_members_excluded": "上市、興櫃與未知市場未納入法人數值",
            "institutional_selected_member_not_found": "部分上櫃成員缺此日法人原列",
            "institutional_date_mismatch": "法人原列日期不符，未借用其他日",
            "no_selected_members": "沒有符合此次來源的上櫃成員",
        }
        known_warnings = list(dict.fromkeys(
            warning_labels[warning]
            for warning in report.warnings
            if warning in warning_labels
        ))
        unknown_warning_count = sum(
            warning not in warning_labels for warning in report.warnings
        )
        overview_parts = [
            f"資料日：{report.data_date.isoformat()}　｜　"
            f"範圍：{len(chain_names)} 條產業鏈／{len(theme_keys)} 個題材",
            f"映射版本：{report.mapping_snapshot_date}　｜　"
            "用途：本機目前研究／題材價量觀察，不代表官方來源接受或歷史 PIT",
        ]
        if missing_fields:
            overview_parts.append("部分欄位缺件：" + "、".join(missing_fields))
        if known_warnings:
            overview_parts.append("來源限制：" + "、".join(known_warnings))
        if unknown_warning_count:
            overview_parts.append(
                f"另有 {unknown_warning_count} 項來源提醒，詳見來源與限制。"
            )
        self.overview_label.setText("　｜　".join(overview_parts))

        blocker = QSignalBlocker(self.chain_filter)
        self.chain_filter.clear()
        self.chain_filter.addItem("全部產業鏈", None)
        for chain_name in chain_names:
            self.chain_filter.addItem(chain_name, chain_name)
        del blocker
        self._populate_theme_filter()
        self._render_presentation()
        if hasattr(self, "rotation_chart"):
            self.rotation_chart.refresh(as_of_date=report.data_date.isoformat())
        if self.theme_filter.currentIndex() <= 0 and len(self._theme_options) > 1:
            preferred_idx = 1
            if self._presentation is not None and self._presentation.return_leaders:
                top_item = self._presentation.return_leaders[0]
                top_key = (top_item.chain_name, top_item.theme_name)
                if top_key in self._theme_options:
                    preferred_idx = self._theme_options.index(top_key)
            self.theme_filter.setCurrentIndex(preferred_idx)
        self.scroll_area.verticalScrollBar().setValue(0)
        self.scroll_area.horizontalScrollBar().setValue(0)

    def _clear_snapshot_view(self) -> None:
        self._clear_classification_explorer(collapse=True)
        self._clear_theme_overlap(collapse=True)
        self.selected_theme_summary.setText(
            "步驟 1：在上方明選已保存版本並載入；接著明選題材，才會顯示指標與成員。"
        )
        self.selected_theme_summary.setToolTip("")
        self._presentation = None
        self._ascending_presentation = None
        self._rows_by_theme = {}
        self._mapping_by_theme_stock = {}
        self._member_stock_ids = ()
        self._member_row_by_stock_id = {}
        self._member_theme_key = None
        self._member_snapshot_identity = None
        self._member_page_index = 0
        self._clear_chain_directory()
        self._clear_return_tiles()
        self._clear_turnover_treemap()
        self._theme_options = [None]
        self.overview_label.setText(
            "尚未載入題材研究版本；請先選取本機已保存版本。"
        )
        self.version_status_label.setText("尚未載入題材研究版本。")
        overview_blocker = QSignalBlocker(self.overview_toggle)
        self.overview_toggle.setChecked(False)
        del overview_blocker
        self.overview_toggle.setText("顯示版本總覽與來源限制（展開）")
        self.overview_label.setVisible(False)
        self.summary_label.setText("尚未載入。")
        self.summary_group.setVisible(False)
        self.source_details_button.setChecked(False)
        self.source_details_button.setText("顯示來源與限制")
        self.metrics_table.setRowCount(0)
        self.metrics_detail_toggle.setChecked(False)
        self._clear_metric_cards()
        self.member_table.setRowCount(0)
        self.member_table.clearSelection()
        self.member_table.setCurrentCell(-1, -1)
        self.member_table.setToolTip("")
        self.member_view_combo.setCurrentIndex(
            self.member_view_combo.findData("cards")
        )
        self._clear_member_cards()
        self.member_page_status_label.setText("顯示 0 / 0 位成員")
        self.member_page_status_label.setAccessibleDescription(
            self.member_page_status_label.text()
        )
        self.member_page_previous_button.setEnabled(False)
        self.member_page_next_button.setEnabled(False)
        self._clear_stock_lookup()
        self._clear_theme_search()
        for key in self.leader_card_topics:
            self.observation_cards[key].hide()
            self.leader_card_topics[key].setText("尚未載入")
            self.leader_card_values[key].setText("資料不足")
            self.leader_card_values[key].setToolTip("")
            self.leader_card_coverages[key].setText("尚未載入題材觀察值。")
            breadth_label = self.leader_card_breadth_labels.get(key)
            breadth_bar = self.leader_card_breadth_bars.get(key)
            institutional_label = self.leader_card_institutional_labels.get(key)
            institutional_bar = self.leader_card_institutional_bars.get(key)
            if breadth_label is not None:
                breadth_label.setText("題材成員漲跌：尚未載入")
            if breadth_bar is not None:
                breadth_bar.setAccessibleDescription("尚未載入題材成員漲跌資料。")
                for segment in self.leader_card_breadth_segments[key]:
                    segment.hide()
            if institutional_label is not None:
                institutional_label.setText("題材成員法人淨額：尚未載入")
            if institutional_bar is not None:
                institutional_bar.setAccessibleDescription(
                    "尚未載入題材成員法人淨額分布資料。"
                )
                for segment in self.leader_card_institutional_segments[key]:
                    segment.hide()
        self.observation_missing_label.setText("尚未載入題材觀察值；不能推定為零。")
        self.observation_missing_label.show()
        self._arrange_observation_cards()
        self.ranking_table.setRowCount(0)
        self._clear_ranking_cards()
        self.ranking_view_combo.setCurrentIndex(
            self.ranking_view_combo.findData("cards")
        )
        self.ranking_empty_label.setText("尚未載入題材觀察排行。")
        self.ranking_empty_label.show()
        blockers = [QSignalBlocker(self.chain_filter), QSignalBlocker(self.theme_filter)]
        self.chain_filter.clear()
        self.chain_filter.addItem("全部產業鏈", None)
        self.theme_filter.clear()
        self.theme_filter.addItem("選擇題材", None)
        del blockers
        self._render_exploration_visuals()
        self.scroll_area.verticalScrollBar().setValue(0)
        self.scroll_area.horizontalScrollBar().setValue(0)

    def _clear_stock_lookup(self) -> None:
        input_blocker = QSignalBlocker(self.stock_lookup_input)
        self.stock_lookup_input.clear()
        del input_blocker
        result_blocker = QSignalBlocker(self.stock_lookup_results)
        self.stock_lookup_results.clear()
        self.stock_lookup_results.addItem("請輸入代號或名稱", None)
        del result_blocker
        if self._closed:
            message = "頁面已關閉；股票反查已停用。"
        elif self._busy:
            message = "版本讀取中；舊搜尋結果已清除。"
        elif self._snapshot is None:
            message = "尚未載入版本；請先選取本機研究版本。"
        else:
            message = "已載入本機版本；代號需完整四碼，名稱可輸入片段。"
        self.stock_lookup_status_label.setText(message)
        self.stock_lookup_status_label.setVisible(
            bool(self.stock_lookup_input.text().strip())
        )

    @staticmethod
    def _stock_lookup_selection(value: object) -> tuple[str, str, str, str] | None:
        if not isinstance(value, (tuple, list)) or len(value) != 4:
            return None
        if any(type(item) is not str for item in value):
            return None
        return (value[0], value[1], value[2], value[3])

    @Slot(str)
    def _search_stock_lookup(self, query: str) -> None:
        blocker = QSignalBlocker(self.stock_lookup_results)
        self.stock_lookup_results.clear()
        self.stock_lookup_results.addItem("請明選一筆搜尋結果", None)
        del blocker

        if self._closed:
            self.stock_lookup_status_label.setText("頁面已關閉；股票反查已停用。")
            self._update_controls()
            return
        if self._busy:
            self.stock_lookup_status_label.setText("版本讀取中；股票反查暫停。")
            self._update_controls()
            return
        snapshot = self._snapshot
        if snapshot is None:
            self.stock_lookup_status_label.setText("請先選取本機研究版本。")
            self._update_controls()
            return

        normalized = query.strip()
        if (
            normalized
            and hasattr(self, "filter_more_button")
            and not self.filter_more_button.isChecked()
        ):
            self.filter_more_button.setChecked(True)
        self.stock_lookup_status_label.setVisible(bool(normalized))
        if not normalized:
            self.stock_lookup_status_label.setText(
                "請輸入完整四碼代號，或輸入公司名稱片段。"
            )
            self._update_controls()
            return

        mapping_items = sorted(
            self._mapping_by_theme_stock.items(),
            key=lambda item: (
                item[0][2],
                item[0][0].casefold(),
                item[0][1].casefold(),
            ),
        )
        if normalized.isnumeric():
            if not normalized.isascii() or not normalized.isdigit() or len(normalized) != 4:
                self.stock_lookup_status_label.setText(
                    "股票代號請輸入完整四碼半形數字；不做代號模糊比對。"
                )
                self._update_controls()
                return
            matches = [
                (key, mapping_row)
                for key, mapping_row in mapping_items
                if key[2] == normalized
            ]
        else:
            needle = normalized.casefold()
            matches = []
            for key, mapping_row in mapping_items:
                name = getattr(mapping_row, "stock_name", None)
                if type(name) is str and name.strip() and needle in name.casefold():
                    matches.append((key, mapping_row))

        if not matches:
            self.stock_lookup_status_label.setText(
                "沒有符合的本機映射；請確認代號完整或改用名稱片段。"
            )
            self._update_controls()
            return

        for key, mapping_row in matches:
            chain_name, theme_name, stock_id = key
            stock_name = self._mapping_text(mapping_row, "stock_name")
            chain_tier = self._mapping_text(mapping_row, "chain_tier")
            label = (
                f"{stock_id}｜{stock_name}｜{chain_name}／{theme_name}｜{chain_tier}"
            )
            self.stock_lookup_results.addItem(
                label,
                (snapshot.identity_sha256, stock_id, chain_name, theme_name),
            )
        self.stock_lookup_status_label.setText(
            f"找到 {len(matches)} 筆本機映射；請明選股票及其產業鏈／題材。"
        )
        self._update_controls()

    @Slot(int)
    def _on_stock_lookup_result_changed(self, _index: int) -> None:
        selected = self._stock_lookup_selection(
            self.stock_lookup_results.currentData(Qt.ItemDataRole.UserRole)
        )
        snapshot = self._snapshot
        if selected is not None and snapshot is not None:
            if selected[0] != snapshot.identity_sha256:
                # 過期結果不可讓預選的同版題材看似搜尋命中。
                self.theme_filter.setCurrentIndex(0)
                self.stock_lookup_status_label.setText(
                    "所選搜尋結果屬於其他版本；請重新搜尋。"
                )
            else:
                self.stock_lookup_status_label.setText(
                    "已明選一筆股票／題材；按「定位所選股票」查看成員。"
                )
        self._update_controls()

    @Slot()
    def _locate_selected_stock_lookup_result(self) -> None:
        snapshot = self._snapshot
        if self._closed or self._busy or snapshot is None:
            return
        selected = self._stock_lookup_selection(
            self.stock_lookup_results.currentData(Qt.ItemDataRole.UserRole)
        )
        if selected is None:
            self.stock_lookup_status_label.setText("請先明確選擇一筆股票反查結果。")
            self._update_controls()
            return
        identity, stock_id, chain_name, theme_name = selected
        if identity != snapshot.identity_sha256:
            self.stock_lookup_status_label.setText(
                "所選搜尋結果屬於其他版本；沒有定位，請重新搜尋。"
            )
            return
        if (chain_name, theme_name, stock_id) not in self._mapping_by_theme_stock:
            self.stock_lookup_status_label.setText(
                "所選結果不在目前版本映射中；沒有定位，請重新搜尋。"
            )
            return

        chain_index = self.chain_filter.findData(chain_name)
        if chain_index < 0:
            self.stock_lookup_status_label.setText(
                "目前版本找不到所選產業鏈；沒有定位。"
            )
            return
        self.chain_filter.setCurrentIndex(chain_index)
        theme_index = self.theme_filter.findText(theme_name)
        if theme_index < 0:
            self.stock_lookup_status_label.setText(
                "目前版本找不到所選題材；沒有定位。"
            )
            return
        self.theme_filter.setCurrentIndex(theme_index)

        if (
            self._member_theme_key != (chain_name, theme_name)
            or self._member_snapshot_identity != snapshot.identity_sha256
        ):
            self.stock_lookup_status_label.setText(
                "所選股票不在該題材成員表；沒有定位。"
            )
            return
        row_index = self._member_row_by_stock_id.get(stock_id)
        if row_index is None or not self._select_member_global_row(row_index):
            self.stock_lookup_status_label.setText(
                "所選股票不在該題材成員表；沒有定位。"
            )
            return
        self.stock_lookup_status_label.setText(
            f"已定位 {stock_id}｜{chain_name}／{theme_name}；雙擊成員列可開啟個股。"
        )

    def _populate_theme_filter(self) -> None:
        chain_name = self.chain_filter.currentData()
        options = [
            key for key in self._all_theme_filter_keys()
            if chain_name is None or key[0] == chain_name
        ]
        self._theme_options = [None, *options]
        blocker = QSignalBlocker(self.theme_filter)
        self.theme_filter.clear()
        self.theme_filter.addItem("選擇題材", None)
        for chain, theme in options:
            label = theme if chain_name is not None else f"{chain}／{theme}"
            self.theme_filter.addItem(label)
        del blocker
        self._render_selected_theme()

    def _all_theme_filter_keys(self) -> tuple[tuple[str, str], ...]:
        presentation = self._presentation
        return tuple(sorted({
            (directory.chain_name, theme)
            for directory in (presentation.chains if presentation is not None else ())
            for theme in directory.themes
        }))

    @Slot(str)
    def _search_theme_names(self, query: str) -> None:
        """只搜尋目前快照的原題材名稱，結果仍保留各自鏈／題材鍵。"""
        normalized = query.strip().casefold()
        if (
            normalized
            and hasattr(self, "filter_more_button")
            and not self.filter_more_button.isChecked()
        ):
            self.filter_more_button.setChecked(True)
        blocker = QSignalBlocker(self.theme_search_results)
        self.theme_search_results.clear()
        self.theme_search_results.addItem(
            "輸入片段以搜尋題材" if not normalized else "沒有符合的題材",
            None,
        )
        del blocker

        snapshot = self._snapshot
        if self._closed or self._busy or snapshot is None:
            self._update_theme_search_controls()
            return
        if not normalized:
            self._update_theme_search_controls()
            return

        matches = tuple(
            key for key in self._all_theme_filter_keys()
            if normalized in key[1].casefold()
        )
        blocker = QSignalBlocker(self.theme_search_results)
        self.theme_search_results.clear()
        self.theme_search_results.addItem(
            "請明選一筆題材搜尋結果" if matches else "沒有符合的題材",
            None,
        )
        for chain_name, theme_name in matches:
            self.theme_search_results.addItem(
                f"{chain_name}／{theme_name}",
                (snapshot.identity_sha256, chain_name, theme_name),
            )
        del blocker
        self._update_theme_search_controls()

    def _clear_theme_search(self) -> None:
        blocker = QSignalBlocker(self.theme_search_input)
        self.theme_search_input.clear()
        del blocker
        blocker = QSignalBlocker(self.theme_search_results)
        self.theme_search_results.clear()
        self.theme_search_results.addItem("輸入片段以搜尋題材", None)
        del blocker
        self._update_theme_search_controls()

    @Slot(int)
    def _update_theme_search_controls(self, _index: int = -1) -> None:
        snapshot = self._snapshot
        available = snapshot is not None and not self._closed
        lookup_available = available and not self._busy
        query = self.theme_search_input.text().strip()
        result_count = max(0, self.theme_search_results.count() - 1)
        selected = self.theme_search_results.currentData(Qt.ItemDataRole.UserRole)
        valid_selection = (
            isinstance(selected, (tuple, list))
            and len(selected) == 3
            and all(type(value) is str for value in selected)
            and snapshot is not None
            and selected[0] == snapshot.identity_sha256
            and (selected[1], selected[2]) in self._all_theme_filter_keys()
        )
        self.theme_search_input.setEnabled(lookup_available)
        self.theme_search_results.setEnabled(lookup_available and result_count > 0)
        self.theme_search_locate_button.setEnabled(
            lookup_available and valid_selection
        )
        self.theme_search_clear_button.setEnabled(bool(query) and not self._closed)

        if self._closed:
            message = "頁面已關閉；題材名稱搜尋已停用。"
        elif self._busy:
            message = "版本讀取中；題材搜尋已清除並暫停。"
        elif snapshot is None:
            message = "尚未載入版本；請先選取本機研究版本。"
        elif not query:
            message = "輸入題材名稱片段；結果按鏈／題材分列。"
        elif result_count == 0:
            message = f"沒有符合「{query}」的題材；目前選取與研究結果不變。"
        elif valid_selection:
            message = (
                f"已明選 {selected[1]}／{selected[2]}；按「定位題材」套用原篩選。"
            )
        else:
            message = (
                f"找到 {result_count} 個題材；同名題材分列，請明選結果後定位。"
            )
        self.theme_search_status_label.setText(message)
        self.theme_search_status_label.setVisible(bool(query))

    @Slot()
    def _locate_selected_theme_search_result(self) -> None:
        snapshot = self._snapshot
        selected = self.theme_search_results.currentData(Qt.ItemDataRole.UserRole)
        if (
            self._closed or self._busy or snapshot is None
            or not isinstance(selected, (tuple, list)) or len(selected) != 3
            or any(type(value) is not str for value in selected)
            or selected[0] != snapshot.identity_sha256
        ):
            self._clear_theme_search()
            self.theme_search_status_label.setText(
                "搜尋結果已失效；請重新輸入題材名稱片段。"
            )
            return
        chain_name, theme_name = selected[1], selected[2]
        key = (chain_name, theme_name)
        if key not in self._all_theme_filter_keys():
            self.theme_search_status_label.setText(
                "所選題材已不在目前版本；沒有套用舊結果。"
            )
            return
        chain_index = self.chain_filter.findData(chain_name)
        if chain_index < 0:
            self.theme_search_status_label.setText(
                "所選產業鏈已不在目前版本；沒有套用舊結果。"
            )
            return
        self.chain_filter.setCurrentIndex(chain_index)
        try:
            theme_index = self._theme_options.index(key)
        except ValueError:
            self.theme_search_status_label.setText(
                "所選題材已不在目前篩選目錄；沒有套用舊結果。"
            )
            return
        self.theme_filter.setCurrentIndex(theme_index)
        self.theme_search_status_label.setText(
            f"已定位 {chain_name}／{theme_name}；原快照與題材身份保持不變。"
        )

    def _sync_version_loaded_badge(self) -> None:
        if not hasattr(self, "version_loaded_badge"):
            return
        snapshot = self._snapshot
        if snapshot is None or self._closed:
            self.version_loaded_badge.setText("版本：未載入")
            self.version_loaded_badge.set_quality("off")
            return
        report = getattr(snapshot, "report", None)
        data_date = getattr(report, "data_date", None)
        taipei_today = datetime.now(timezone(timedelta(hours=8))).date()
        if data_date is None:
            self.version_loaded_badge.setText("版本：已載入（日期未知）")
            self.version_loaded_badge.set_quality("warning")
        elif data_date < taipei_today:
            self.version_loaded_badge.setText(f"版本：{data_date.isoformat()} 已載入（非今日）")
            self.version_loaded_badge.set_quality("warning")
        else:
            self.version_loaded_badge.setText(f"版本：{data_date.isoformat()} 已載入")
            self.version_loaded_badge.set_quality("ready")

    @staticmethod
    def _clear_widget_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item is None:
                continue
            sub_layout = item.layout()
            widget = item.widget()
            del item
            if sub_layout is not None:
                IndustryThemeMapView._clear_widget_layout(sub_layout)
                sub_layout.setParent(None)
                sub_layout.deleteLater()
            elif widget is not None:
                widget.setEnabled(False)
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    @staticmethod
    def _style_secondary_toggle_button(button: QPushButton) -> None:
        """將次要展開按鈕改為緊湊左對齊輕量膠囊，避免滿寬厚重長條切割版面。"""
        button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        button.setStyleSheet(
            f"QPushButton {{ text-align: left; background: transparent; "
            f"color: {MIDNIGHT_ANALYST.text_secondary}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
            "border-radius: 13px; padding: 4px 12px; font-size: 11.5px; font-weight: 600; } "
            f"QPushButton:hover {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; }} "
            f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; "
            f"color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; }}"
        )

    @staticmethod
    def _create_proportional_bar(
        numerator: int,
        denominator: int,
        fill_color: str,
        *,
        height: int = 6,
        parent: QWidget,
    ) -> QFrame:
        bar = QFrame(parent)
        bar.setFixedHeight(height)
        bar.setMinimumWidth(0)
        bar.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_3}; border: none; border-radius: {max(2, height // 2)}px;"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        pct = 0 if denominator <= 0 else min(100, max(0, round((numerator * 100) / denominator)))
        if pct > 0:
            fill = QFrame(bar)
            fill.setStyleSheet(
                f"background-color: {fill_color}; border: none; border-radius: {max(2, height // 2)}px;"
            )
            layout.addWidget(fill, pct)
        if pct < 100:
            spacer = QFrame(bar)
            spacer.setStyleSheet("background: transparent; border: none;")
            layout.addWidget(spacer, 100 - pct)
        return bar

    @staticmethod
    def _create_bidirectional_bar(
        signed_pct: int,
        fill_color: str,
        *,
        height: int = 7,
        parent: QWidget,
    ) -> QFrame:
        """中線為零的雙向長條（正值向右延伸、負值向左延伸）。"""
        bar = QFrame(parent)
        bar.setFixedHeight(height)
        bar.setMinimumWidth(0)
        bar.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_3}; border: none; border-radius: 3px;"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        clamped = max(-100, min(100, int(signed_pct)))
        # Left half (negative zone)
        left_fill = abs(clamped) if clamped < 0 else 0
        if 100 - left_fill > 0:
            left_empty = QFrame(bar)
            left_empty.setStyleSheet("background: transparent; border: none;")
            layout.addWidget(left_empty, 100 - left_fill)
        if left_fill > 0:
            left_bar = QFrame(bar)
            left_bar.setStyleSheet(f"background-color: {fill_color}; border: none; border-radius: 2px;")
            layout.addWidget(left_bar, left_fill)
        # Center zero axis
        axis = QFrame(bar)
        axis.setFixedWidth(2)
        axis.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.border}; border: none;")
        layout.addWidget(axis, 0)
        # Right half (positive zone)
        right_fill = clamped if clamped > 0 else 0
        if right_fill > 0:
            right_bar = QFrame(bar)
            right_bar.setStyleSheet(f"background-color: {fill_color}; border: none; border-radius: 2px;")
            layout.addWidget(right_bar, right_fill)
        if 100 - right_fill > 0:
            right_empty = QFrame(bar)
            right_empty.setStyleSheet("background: transparent; border: none;")
            layout.addWidget(right_empty, 100 - right_fill)
        return bar

    @staticmethod
    def _create_stacked_bar(
        segments: tuple[tuple[int, str], ...],
        *,
        height: int = 7,
        parent: QWidget,
    ) -> QFrame:
        bar = QFrame(parent)
        bar.setFixedHeight(height)
        bar.setMinimumWidth(0)
        bar.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_3}; border: none; border-radius: 3px;"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        total = sum(max(0, c) for c, _ in segments)
        if total <= 0:
            return bar
        for count, color in segments:
            if count <= 0:
                continue
            seg = QFrame(bar)
            seg.setStyleSheet(f"background-color: {color}; border: none; border-radius: 2px;")
            layout.addWidget(seg, count)
        return bar

    @staticmethod
    def _create_chain_mini_breadth_bar(
        up: int, down: int, flat: int, unknown: int, *, parent: QWidget
    ) -> QFrame:
        """產業鏈內各題材漲跌／未知家數比例條（紅漲綠跌，未知單獨灰色顯示）。"""
        bar = QFrame(parent)
        bar.setFixedHeight(7)
        bar.setMinimumWidth(0)
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        bar_layout.setSpacing(1)
        counts = (max(0, up), max(0, down), max(0, flat), max(0, unknown))
        colors = (
            MIDNIGHT_ANALYST.market_up,
            MIDNIGHT_ANALYST.market_down,
            MIDNIGHT_ANALYST.text_muted,
            MIDNIGHT_ANALYST.border,
        )
        if sum(counts) <= 0:
            empty_seg = QFrame(bar)
            empty_seg.setStyleSheet(
                f"background-color: {MIDNIGHT_ANALYST.surface_3}; border: none; border-radius: 3px;"
            )
            bar_layout.addWidget(empty_seg, 1)
            return bar
        for count, color in zip(counts, colors):
            if count <= 0:
                continue
            seg = QFrame(bar)
            seg.setStyleSheet(f"background-color: {color}; border: none; border-radius: 2px;")
            bar_layout.addWidget(seg, count)
        return bar

    def register_notes_panel(self, panel: QWidget) -> None:
        """註冊主視窗掛載的研究筆記折疊面板，讓專注分頁模式只在深挖與稽核頁顯示。"""
        self._attached_notes_panel = panel
        self._apply_focus_mode_visibility()

    def enable_focus_tabs(self, initial_mode: str = "radar") -> None:
        """啟用精進模式 A（盤面熱力／題材深挖／輪動與排行／比較與稽核四視角專注分頁）。"""
        self._focus_mode_enabled = True
        # 警語徽章化：收合重複佔行的說明灰字，保留於標題與徽章 Tooltip
        for guide_lbl in (
            getattr(self, "metrics_guide_label", None),
            getattr(self, "observations_guide_label", None),
            getattr(self, "ranking_guide_label", None),
            getattr(self, "ranking_note", None),
        ):
            if guide_lbl is not None:
                guide_lbl.hide()
        self.set_focus_mode(initial_mode)

    def set_focus_mode(self, mode: str) -> None:
        if mode not in {"radar", "detail", "rotation", "audit", "all"}:
            return
        self._focus_mode = mode
        btn = self._focus_nav_buttons.get(mode)
        if btn is not None:
            blocker = QSignalBlocker(btn)
            btn.setChecked(True)
            del blocker
        self._apply_focus_mode_visibility()
        if hasattr(self, "scroll_area") and self.scroll_area.verticalScrollBar() is not None:
            self.scroll_area.verticalScrollBar().setValue(0)

    def _on_quick_nav_clicked(self, mode: str) -> None:
        if self._focus_mode_enabled:
            self.set_focus_mode(mode)
            return
        if mode == "radar":
            self._scroll_to_section(self.filter_group)
        elif mode == "detail":
            self._scroll_to_section(
                self.members_group if not self.theme_detail_splitter.isHidden() else self.filter_group
            )
        elif mode == "rotation":
            self._scroll_to_section(self.ranking_group)
        elif mode == "audit":
            self._scroll_to_section(self.comparison_toggle)

    def _sync_quality_boundary_badge(self) -> None:
        if not hasattr(self, "quality_boundary_badge"):
            return
        snapshot = self._snapshot
        if snapshot is None or self._closed:
            self.quality_boundary_badge.setText("未載入版本｜非 PIT 研究")
            return
        rows = snapshot.report.rows
        total = len(rows)
        ret_full = sum(1 for r in rows if r.coverage.members > 0 and r.coverage.returns == r.coverage.members)
        turn_full = sum(1 for r in rows if r.coverage.members > 0 and r.coverage.turnover == r.coverage.members)
        inst_full = sum(1 for r in rows if r.coverage.members > 0 and r.coverage.institutional_shares == r.coverage.members)
        self.quality_boundary_badge.setText(
            f"完整覆蓋 {ret_full}/{total}｜非 PIT 研究"
        )
        self.quality_boundary_badge.setToolTip(
            f"資料日：{snapshot.report.data_date.isoformat()}｜總題材 {total} 個\n"
            f"完整覆蓋：報酬 {ret_full}/{total}｜成交 {turn_full}/{total}｜法人 {inst_full}/{total}\n"
            "本機目前研究版本，不代表官方來源接受或歷史 PIT；缺值不補零。"
        )

    def _sync_detail_breadcrumb(self) -> None:
        if not hasattr(self, "detail_breadcrumb_title"):
            return
        selected_key = (
            self._theme_options[self.theme_filter.currentIndex()]
            if 0 < self.theme_filter.currentIndex() < len(self._theme_options)
            else None
        )
        if selected_key is None or selected_key not in self._rows_by_theme:
            self.detail_breadcrumb_title.setText("尚未選取題材")
            self.detail_breadcrumb_meta.setText("請先回「盤面熱力」點選任一題材，或由上方搜尋框輸入題材／股號。")
            return
        row = self._rows_by_theme[selected_key]
        cov = row.coverage
        ret = row.mean_return_pct if (cov.members > 0 and cov.returns == cov.members) else None
        ret_str = (
            (f"+{ret:.2f}%" if ret > 0 else f"{ret:.2f}%")
            if (ret is not None and ret.is_finite())
            else "覆蓋不足"
        )
        self.detail_breadcrumb_title.setText(f"{row.chain_name} ／ {row.theme_name}")
        self.detail_breadcrumb_meta.setText(
            f"平均日漲幅 {ret_str}  ｜  報酬覆蓋 {cov.returns}/{cov.members}  ·  "
            f"成交 {cov.turnover}/{cov.members}  ·  法人 {cov.institutional_shares}/{cov.members}"
        )

    def _apply_focus_mode_visibility(self) -> None:
        if not self._focus_mode_enabled or self._focus_mode == "all":
            if hasattr(self, "detail_focus_breadcrumb_bar"):
                self.detail_focus_breadcrumb_bar.hide()
            return
        available = self._snapshot is not None and not self._closed
        selected_theme = available and self.theme_filter.currentIndex() > 0
        mode = self._focus_mode

        is_radar = available and mode == "radar"
        is_detail = available and mode == "detail"
        is_rotation = available and mode == "rotation"
        is_audit = available and mode == "audit"

        self.detail_focus_breadcrumb_bar.setVisible(is_detail)
        self._sync_detail_breadcrumb()

        # ① 盤面熱力：純淨 KPI 帶 + 熱力主場 × 右側速覽抽屜（隱藏重複的底部預覽、步驟1/2/3 與稽核條）
        self.theme_kpi_strip.setVisible(is_radar)
        self.theme_exploration_split.setVisible(is_radar)
        self.theme_snapshot_bottom_preview.setVisible(False)

        # ② 題材深挖：完整 9 指標 + 完整成分股 + 共用鄰域 + 分類成員
        self.theme_detail_splitter.setVisible(is_detail and selected_theme)
        self.theme_overlap_toggle.setVisible(is_detail and selected_theme)
        self.theme_overlap_group.setVisible(
            is_detail and selected_theme and self.theme_overlap_toggle.isChecked()
        )
        self.classification_explorer_toggle.setVisible(is_detail and selected_theme)
        self.classification_explorer_group.setVisible(
            is_detail and selected_theme and self.classification_explorer_toggle.isChecked()
        )

        # ③ 輪動與排行：多期輪動圖 + 強弱排行 + 5 維度觀察重點 + 完整漲跌格與成交面積圖
        self.ranking_group.setVisible(is_rotation and selected_theme)
        self.observations_group.setVisible(is_rotation and selected_theme)
        self.return_tiles_toggle.setVisible(is_rotation and selected_theme)
        self.return_tiles_group.setVisible(
            is_rotation and selected_theme and self.return_tiles_toggle.isChecked()
        )
        self.turnover_treemap_toggle.setVisible(is_rotation and selected_theme)
        self.turnover_treemap_group.setVisible(
            is_rotation and selected_theme and self.turnover_treemap_toggle.isChecked()
        )

        # ④ 比較與稽核：雙版原值比較 + 產業鏈目錄 + 來源限制 + 版本總覽 + 傳統雙下拉篩選
        self.comparison_toggle.setVisible(is_audit and selected_theme)
        self.comparison_group.setVisible(
            is_audit and selected_theme and self.comparison_toggle.isChecked()
        )
        self.chain_directory_button.setVisible(is_audit)
        self.chain_directory_group.setVisible(
            is_audit and self.chain_directory_button.isChecked()
        )
        self.source_details_button.setVisible(is_audit)
        self.summary_group.setVisible(
            is_audit and self.source_details_button.isChecked()
        )
        self.overview_toggle.setVisible(is_audit)
        self.overview_label.setVisible(is_audit and self.overview_toggle.isChecked())
        self.filter_group.setVisible(is_audit)
        self.selected_theme_summary.setVisible(False)

        if self._attached_notes_panel is not None:
            self._attached_notes_panel.setVisible(is_detail or is_audit)

    def _on_unified_search_changed(self, text: str) -> None:
        """單一萬用反查框：同時搜尋題材名稱與反查 4 碼代號／公司名稱所屬題材。"""
        for old_btn in getattr(self, "_unified_search_buttons", ()):
            self.unified_search_results_layout.removeWidget(old_btn)
            old_btn.hide()
            old_btn.setParent(None)
            old_btn.deleteLater()
        self._unified_search_buttons = []
        while self.unified_search_results_layout.count():
            item = self.unified_search_results_layout.takeAt(0)
            w = item.widget() if item is not None else None
            del item
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        query = str(text or "").strip()
        snapshot = self._snapshot
        if not query or snapshot is None or self._closed or self._busy:
            self.unified_search_results_bar.hide()
            return

        q_lower = query.casefold()
        hits: list[tuple[str, str, str, str | None]] = []  # (label, chain, theme, stock_id_or_None)
        seen: set[tuple[str, str, str | None]] = set()

        # 1. 股票代號／名稱反查所屬題材
        is_code = query.isascii() and query.isdigit()
        for m_row in snapshot.mapping:
            sid = str(getattr(m_row, "stock_id", "") or "").strip()
            sname = str(getattr(m_row, "stock_name", "") or "").strip()
            matched = (sid == query) if (is_code and len(query) == 4) else (
                (is_code and sid.startswith(query))
                or (not is_code and q_lower in sname.casefold())
            )
            if matched:
                key = (m_row.chain_name, m_row.theme_name, sid)
                if key not in seen:
                    seen.add(key)
                    hits.append((f"[個股] {sid} {sname} → {m_row.theme_name}", m_row.chain_name, m_row.theme_name, sid))
                if len(hits) >= 4:
                    break

        # 2. 題材／產業鏈關鍵字匹配
        for row in snapshot.report.rows:
            if q_lower in row.theme_name.casefold() or q_lower in row.chain_name.casefold():
                key = (row.chain_name, row.theme_name, None)
                if key not in seen:
                    seen.add(key)
                    hits.append((f"[題材] {row.chain_name}／{row.theme_name}", row.chain_name, row.theme_name, None))
                if len(hits) >= 7:
                    break

        if not hits:
            empty_lbl = QLabel(f"找不到符合「{query}」的題材或成分股。", self.unified_search_results_bar)
            empty_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 11px; border: none;")
            self.unified_search_results_layout.addWidget(empty_lbl)
            self.unified_search_results_layout.addStretch(1)
            self.unified_search_results_bar.show()
            return

        for label, cname, tname, sid in hits[:6]:
            btn = QPushButton(label, self.unified_search_results_bar)
            btn.setObjectName("industryThemeUnifiedSearchHit")
            btn.setStyleSheet(
                f"QPushButton {{ padding: 3px 9px; border-radius: 10px; font-size: 11px; font-weight: 600; "
                f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
                f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; background: {MIDNIGHT_ANALYST.surface_3}; }}"
            )
            btn.clicked.connect(
                lambda _checked=False, c=cname, t=tname, s=sid: self._select_unified_search_hit(c, t, s)
            )
            self.unified_search_results_layout.addWidget(btn)
            self._unified_search_buttons.append(btn)
        self.unified_search_results_layout.addStretch(1)
        self.unified_search_results_bar.show()

    def _select_unified_search_hit(self, chain_name: str, theme_name: str, stock_id: str | None) -> None:
        self._select_heatmap_theme(chain_name, theme_name)
        if stock_id:
            row_idx = self._member_row_by_stock_id.get(stock_id)
            if row_idx is not None:
                self._select_member_global_row(row_idx)
            if self._focus_mode_enabled:
                self.set_focus_mode("detail")
        elif self._focus_mode_enabled and self._focus_mode not in {"radar", "detail"}:
            self.set_focus_mode("radar")
        self.unified_search_input.clear()

    def _set_heatmap_metric(self, metric: str) -> None:
        if metric not in {"return", "turnover", "institutional"}:
            return
        self._heatmap_metric = metric
        for key, btn in getattr(self, "_heatmap_metric_buttons", {}).items():
            blocker = QSignalBlocker(btn)
            btn.setChecked(key == metric)
            del blocker
        subtitles = {
            "return": "紅漲、綠跌 ｜ 點選查看成分股",
            "turnover": "藍階深淺代表成交金額規模 ｜ 點選查看成分股",
            "institutional": "紅買超、綠賣超（法人淨股數）｜ 點選查看成分股",
        }
        if hasattr(self, "visual_explorer_subtitle"):
            self.visual_explorer_subtitle.setText(subtitles[metric])
        self._render_visual_heatmap(0)

    @Slot()
    def _toggle_visual_chain_expand(self) -> None:
        self._visual_chains_expanded = not self._visual_chains_expanded
        self._render_exploration_visuals()

    @Slot()
    def _scroll_to_theme_members(self) -> None:
        if self._focus_mode_enabled:
            self.set_focus_mode("detail")
            return
        if hasattr(self, "members_group"):
            self.scroll_area.ensureWidgetVisible(self.members_group, 0, 20)

    @Slot()
    def _scroll_to_full_ranking(self) -> None:
        presentation = self._presentation
        snapshot = self._snapshot
        if (
            self.theme_filter.currentIndex() <= 0
            and presentation is not None
            and snapshot is not None
            and presentation.return_leaders
        ):
            top_row = presentation.return_leaders[0]
            self._select_visual_chain_and_theme(top_row.chain_name, top_row.theme_name)
        if self._focus_mode_enabled:
            self.set_focus_mode("rotation")
            return
        if hasattr(self, "ranking_group"):
            self.scroll_area.ensureWidgetVisible(self.ranking_group, 0, 20)

    def _select_visual_chain(self, chain_name: str | None) -> None:
        if self._snapshot is None or self._closed or self._busy:
            return
        if chain_name is None:
            self.chain_filter.setCurrentIndex(0)
            return
        chain_index = self.chain_filter.findData(chain_name)
        if chain_index >= 0:
            self.chain_filter.setCurrentIndex(chain_index)

    def _select_heatmap_theme(self, chain_name: str, theme_name: str) -> None:
        """點擊熱力色塊或 KPI 卡時原地鎖定題材並更新右側抽屜，不強制捲動離開主畫面。"""
        if self._snapshot is None or self._closed or self._busy:
            return
        chain_index = self.chain_filter.findData(chain_name)
        if chain_index < 0:
            return
        # 全市場點磚只換焦點，跨鏈 KPI 才解除原先快篩。
        if self.chain_filter.currentData() not in (None, chain_name):
            self.chain_filter.setCurrentIndex(self.chain_filter.findData(None))
        theme_index = next(
            (
                idx
                for idx, option in enumerate(self._theme_options)
                if option == (chain_name, theme_name)
            ),
            -1,
        )
        if theme_index > 0:
            self.theme_filter.setCurrentIndex(theme_index)

    def _open_inspector_member(
        self, stock_code: str, identity: str, theme: tuple[str, str], *, broker: bool = False,
    ) -> None:
        """快覽與成分表共用選列、版本及返回來源。"""
        if (self._snapshot is None or self._closed or self._busy
                or self._snapshot.identity_sha256 != identity or self._member_theme_key != theme):
            return
        row_index = self._member_row_by_stock_id.get(stock_code)
        if row_index is not None and self._select_member_global_row(row_index, reveal=False):
            if broker:
                self._open_selected_member_broker()
            else:
                self._open_selected_member()

    def _open_overlap_from_inspector(self) -> None:
        """從右側抽屜按需展開同版本共用成員鄰域並切換／捲動至該區。"""
        if self._snapshot is None or self._closed or self._busy:
            return
        if self._focus_mode_enabled:
            self.set_focus_mode("detail")
        if not self.theme_overlap_toggle.isChecked():
            self.theme_overlap_toggle.setChecked(True)
        self.scroll_area.ensureWidgetVisible(self.theme_overlap_group, 0, 20)

    def _set_visual_explorer_mode(self, mode: str) -> None:
        if mode not in {"heatmap", "chains"}:
            return
        self._visual_explorer_mode = mode
        is_heatmap = mode == "heatmap"
        if hasattr(self, "visual_mode_heatmap_button"):
            blocker = QSignalBlocker(self.visual_mode_heatmap_button)
            self.visual_mode_heatmap_button.setChecked(is_heatmap)
            del blocker
        if hasattr(self, "visual_mode_chains_button"):
            blocker = QSignalBlocker(self.visual_mode_chains_button)
            self.visual_mode_chains_button.setChecked(not is_heatmap)
            del blocker
        has_data = self._presentation is not None and bool(self._presentation.chains)
        if hasattr(self, "heatmap_metric_bar"):
            self.heatmap_metric_bar.setVisible(is_heatmap and has_data)
        self.visual_heatmap_host.setVisible(is_heatmap and has_data)
        self.heatmap_pager.setVisible(is_heatmap and has_data and self.heatmap_page_label.text() != "")
        self.visual_chain_grid_host.setVisible((not is_heatmap) and has_data)
        self.visual_chains_expand_button.setVisible(
            (not is_heatmap) and self._presentation is not None and len(self._presentation.chains) > 6
        )
        if is_heatmap and has_data:
            self._relayout_visual_heatmap()
        elif not is_heatmap and has_data:
            self._relayout_visual_chain_cards()

    def _relayout_kpi_strip(self) -> None:
        if not hasattr(self, "theme_kpi_strip_layout") or not self._kpi_strip_buttons:
            return
        avail = max(0, self.width() - 40)
        columns = 4 if avail >= 920 else (2 if avail >= 460 else 1)
        if columns == self._kpi_strip_columns and self.theme_kpi_strip_layout.count() > 0:
            return
        buttons = list(self._kpi_strip_buttons)
        for btn in buttons:
            self.theme_kpi_strip_layout.removeWidget(btn)
        while self.theme_kpi_strip_layout.count():
            item = self.theme_kpi_strip_layout.takeAt(0)
            del item
        for col in range(4):
            self.theme_kpi_strip_layout.setColumnStretch(col, 1 if col < columns else 0)
        for idx, btn in enumerate(buttons):
            self.theme_kpi_strip_layout.addWidget(btn, idx // columns, idx % columns)
        self._kpi_strip_columns = columns

    def _render_kpi_strip(self) -> None:
        if not hasattr(self, "theme_kpi_strip_layout"):
            return
        self._clear_widget_layout(self.theme_kpi_strip_layout)
        self._kpi_strip_buttons = []
        self._kpi_strip_columns = 0
        presentation = self._presentation
        asc_presentation = self._ascending_presentation
        if presentation is None or self._snapshot is None or self._closed:
            return

        lead_ret = presentation.return_leaders[0] if presentation.return_leaders else None
        lag_ret = (
            asc_presentation.return_leaders[0]
            if asc_presentation is not None and asc_presentation.return_leaders
            else None
        )
        lead_turn = presentation.turnover_leaders[0] if presentation.turnover_leaders else None
        lead_inst = (
            presentation.institutional_leaders[0]
            if presentation.institutional_leaders
            else None
        )

        specs = (
            ("漲幅領先", "return", lead_ret, MIDNIGHT_ANALYST.market_up, "rgba(239, 83, 80, 0.14)"),
            ("漲幅落後", "return", lag_ret, MIDNIGHT_ANALYST.market_down, "rgba(38, 166, 154, 0.14)"),
            ("成交焦點", "turnover", lead_turn, MIDNIGHT_ANALYST.accent, MIDNIGHT_ANALYST.surface_2),
            ("法人淨流向", "institutional", lead_inst, MIDNIGHT_ANALYST.text_primary, MIDNIGHT_ANALYST.surface_2),
        )
        for title, metric_key, row, accent_color, bg_color in specs:
            if row is not None:
                val_text, avail, members = self._leader_value_and_coverage(metric_key, row)
                btn_text = f"{title}　{val_text}\n{row.theme_name}\n{row.chain_name} · {avail}/{members}"
                tooltip = f"點擊鎖定 {row.chain_name}／{row.theme_name}（完整覆蓋 {avail}/{members}）"
            else:
                btn_text = f"{title}　資料不足\n無完整覆蓋題材"
                tooltip = "此欄位尚無完整覆蓋題材，不推定或補零。"
            btn = QPushButton(btn_text, self.theme_kpi_strip)
            btn.setObjectName(f"industryThemeKpiCard_{metric_key}_{title}")
            btn.setMinimumWidth(0)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            btn.setToolTip(f"{btn_text}\n{tooltip}")
            border_col = accent_color if row is not None and metric_key == "return" else MIDNIGHT_ANALYST.border
            btn.setStyleSheet(
                f"QPushButton {{ text-align: left; padding: 7px 10px; border-radius: 8px; "
                f"background: {bg_color}; border: 1px solid {border_col}; "
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11.5px; font-weight: 600; }}"
                f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; }}"
            )
            if row is not None:
                btn.clicked.connect(
                    lambda _checked=False, cname=row.chain_name, tn=row.theme_name: (
                        self._select_heatmap_theme(cname, tn)
                    )
                )
            else:
                btn.setEnabled(False)
            self._kpi_strip_buttons.append(btn)
        self._relayout_kpi_strip()

    def _clear_chain_filter_row_layouts(self) -> None:
        """拆離舊列子佈局並清除剩餘項目，確保不殘留失效 QWidgetItem。"""
        layout = getattr(self, "visual_chain_filter_layout", None)
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            if item is None:
                continue
            sub_layout = item.layout()
            widget = item.widget()
            del item
            if sub_layout is not None:
                while sub_layout.count():
                    sub_item = sub_layout.takeAt(0)
                    if sub_item is None:
                        continue
                    sub_widget = sub_item.widget()
                    del sub_item
                    if sub_widget is not None:
                        sub_layout.removeWidget(sub_widget)
                sub_layout.setParent(None)
                sub_layout.deleteLater()
            elif widget is not None:
                layout.removeWidget(widget)

    def _relayout_visual_chain_filter_pills(self, *, force: bool = False) -> None:
        if not hasattr(self, "visual_chain_filter_layout") or not hasattr(self, "chain_scroll"):
            return
        buttons = list(self._visual_chain_filter_buttons)
        if not buttons:
            self._clear_chain_filter_row_layouts()
            self._visual_chain_filter_width = 0
            return
        viewport = self.chain_scroll.viewport()
        avail_w = viewport.width() if viewport is not None else 0
        if avail_w <= 120 and hasattr(self, "visual_explorer_card"):
            avail_w = max(0, self.visual_explorer_card.width() - 28)
        if avail_w <= 120:
            avail = max(0, self.width() - 40)
            avail_w = max(240, (int(avail * 0.65) if self.width() >= 860 else avail) - 28)
        if not force and avail_w == self._visual_chain_filter_width and self.visual_chain_filter_layout.count() > 0:
            return
        self._clear_chain_filter_row_layouts()
        spacing = 5
        if len(buttons) > 40:
            # 大量產業鏈壓力情境：雙列水平捲動，避免垂直高度暴增並保留橫向捲軸可達性
            half = (len(buttons) + 1) // 2
            rows = [r for r in (buttons[:half], buttons[half:]) if r]
            max_row_w = max(
                sum(max(btn.sizeHint().width(), 1) for btn in r) + spacing * max(0, len(r) - 1)
                for r in rows
            )
            self.visual_chain_filter_host.setMinimumWidth(max_row_w)
            self.chain_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.chain_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        else:
            rows = []
            current_row: list[QPushButton] = []
            current_w = 0
            for btn in buttons:
                btn_w = max(btn.sizeHint().width(), 1)
                needed = btn_w if not current_row else (current_w + spacing + btn_w)
                if current_row and needed > avail_w:
                    rows.append(current_row)
                    current_row = [btn]
                    current_w = btn_w
                else:
                    current_row.append(btn)
                    current_w = needed
            if current_row:
                rows.append(current_row)
            self.visual_chain_filter_host.setMinimumWidth(0)
            self.chain_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.chain_scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded
                if len(rows) > 3
                else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
        for row_btns in rows:
            row_layout = QHBoxLayout()
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(spacing)
            for btn in row_btns:
                row_layout.addWidget(btn)
            row_layout.addStretch(1)
            self.visual_chain_filter_layout.addLayout(row_layout)
        btn_h = max((btn.sizeHint().height() for btn in buttons), default=24)
        visible_rows = min(len(rows), 3)
        v_spacing = max(0, self.visual_chain_filter_layout.spacing())
        content_h = visible_rows * btn_h + max(0, visible_rows - 1) * v_spacing + 4
        if len(buttons) > 40:
            hbar_h = self.chain_scroll.horizontalScrollBar().sizeHint().height()
            content_h += max(12, hbar_h)
        self.chain_scroll.setFixedHeight(max(32, content_h))
        self._visual_chain_filter_width = avail_w

    def _render_visual_chain_filter_pills(self) -> None:
        if not hasattr(self, "visual_chain_filter_layout"):
            return
        self._clear_widget_layout(self.visual_chain_filter_layout)
        self._visual_chain_filter_buttons = []
        self._visual_chain_filter_width = 0
        presentation = self._presentation
        if presentation is None or self._snapshot is None or self._closed:
            self.visual_chain_filter_host.hide()
            return
        self.visual_chain_filter_host.show()
        entries: list[tuple[str | None, str]] = [(None, f"全部 ({len(self._rows_by_theme)})")]
        for directory in presentation.chains:
            entries.append((directory.chain_name, f"{directory.chain_name} ({len(set(directory.themes))})"))
        for chain_val, label in entries:
            pill = QPushButton(label, self.visual_chain_filter_host)
            pill.setProperty("filterChain", chain_val)
            pill.setCheckable(True)
            pill.setAutoExclusive(True)
            pill.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            pill.setObjectName("industryThemeChainFilterPill")
            pill.setMinimumWidth(0)
            pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            pill.setStyleSheet(
                f"QPushButton {{ padding: 3px 8px; border-radius: 11px; font-size: 11px; "
                f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
                f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; "
                f"color: {MIDNIGHT_ANALYST.text_primary}; border-color: {MIDNIGHT_ANALYST.accent}; "
                f"font-weight: 700; }}"
                f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.text_primary}; }}"
                f"QPushButton:focus {{ border: 1.5px solid {MIDNIGHT_ANALYST.focus_ring}; outline: none; }}"
            )
            pill.clicked.connect(
                lambda _checked=False, c=chain_val: self._select_visual_chain(c)
            )
            self._visual_chain_filter_buttons.append(pill)
        self._relayout_visual_chain_filter_pills(force=True)
        self._sync_chain_filter_pills()

    def _sync_chain_filter_pills(self) -> None:
        selected = self.chain_filter.currentData()
        for pill in self._visual_chain_filter_buttons:
            if pill.property("filterChain") == selected:
                pill.setChecked(True)
                self.chain_scroll.ensureWidgetVisible(pill, 8, 0)
                break

    @staticmethod
    def _heatmap_tile_colors(val: Decimal | None) -> tuple[str, str, str]:
        """依真實 Decimal 漲跌幅回傳 (背景色, 邊框色, 數值文字色)。"""
        if val is None or not val.is_finite():
            return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
        if val >= Decimal("1.5"):
            return ("rgba(239, 83, 80, 0.24)", "rgba(239, 83, 80, 0.62)", MIDNIGHT_ANALYST.market_up)
        if val > Decimal("0"):
            return ("rgba(239, 83, 80, 0.12)", "rgba(239, 83, 80, 0.36)", MIDNIGHT_ANALYST.market_up)
        if val <= Decimal("-1.5"):
            return ("rgba(38, 166, 154, 0.22)", "rgba(38, 166, 154, 0.58)", MIDNIGHT_ANALYST.market_down)
        if val < Decimal("0"):
            return ("rgba(38, 166, 154, 0.11)", "rgba(38, 166, 154, 0.34)", MIDNIGHT_ANALYST.market_down)
        return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.market_flat)

    def _relayout_visual_heatmap(self, width: int = 0) -> None:
        if not hasattr(self, "visual_heatmap_grid") or not self._visual_heatmap_buttons:
            return
        host_width = width if width > 120 else self.visual_heatmap_host.width()
        if host_width <= 120 and hasattr(self, "visual_explorer_card"):
            host_width = self.visual_explorer_card.width()
        if host_width <= 120:
            avail = max(0, self.width() - 40)
            host_width = int(avail * 0.62) if self.width() >= 860 else avail
        columns = 3 if host_width >= 600 else (2 if host_width >= 360 else 1)
        if columns == self._visual_heatmap_columns and self.visual_heatmap_grid.count() > 0:
            return
        buttons = list(self._visual_heatmap_buttons)
        for btn in buttons:
            self.visual_heatmap_grid.removeWidget(btn)
        while self.visual_heatmap_grid.count():
            item = self.visual_heatmap_grid.takeAt(0)
            del item
        for col in range(3):
            self.visual_heatmap_grid.setColumnStretch(col, 1 if col < columns else 0)
        for idx, btn in enumerate(buttons):
            self.visual_heatmap_grid.addWidget(btn, idx // columns, idx % columns)
        self._visual_heatmap_columns = columns

    def _sync_visual_heatmap_selection(self) -> None:
        selected_key = (
            self._theme_options[self.theme_filter.currentIndex()]
            if 0 < self.theme_filter.currentIndex() < len(self._theme_options)
            else None
        )
        for btn in getattr(self, "_visual_heatmap_buttons", ()):
            key = (btn.property("themeChainName"), btn.property("themeName"))
            bg = str(btn.property("tileBgColor") or MIDNIGHT_ANALYST.surface_2)
            base_border = str(btn.property("tileBorderColor") or MIDNIGHT_ANALYST.border)
            active = selected_key == key
            if btn.property("activeTile") == active:
                continue
            btn.setProperty("activeTile", active)
            border = MIDNIGHT_ANALYST.accent if active else base_border
            border_w = "2px" if active else "1px"
            btn.setStyleSheet(
                f"QPushButton {{ text-align: left; padding: 8px 10px; border-radius: 8px; "
                f"background: {bg}; border: {border_w} solid {border}; "
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11.5px; }}"
                f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; }}"
            )

    @staticmethod
    def _heatmap_turnover_colors(val: Decimal | None, max_val: Decimal) -> tuple[str, str, str]:
        """依成交金額相對當期最高值比例給藍階色溫（使用 Decimal，不假設全市場占比）。"""
        if val is None or not val.is_finite() or max_val <= Decimal(0):
            return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
        ratio = val / max_val
        if ratio >= Decimal("0.6"):
            return ("rgba(56, 189, 248, 0.24)", "rgba(56, 189, 248, 0.62)", MIDNIGHT_ANALYST.accent)
        if ratio >= Decimal("0.25"):
            return ("rgba(56, 189, 248, 0.13)", "rgba(56, 189, 248, 0.36)", MIDNIGHT_ANALYST.text_primary)
        return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_secondary)

    @staticmethod
    def _heatmap_institutional_colors(val: Decimal | None) -> tuple[str, str, str]:
        """依完整覆蓋法人淨股數給紅（買超）／綠（賣超）色溫。"""
        if val is None or not val.is_finite():
            return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
        if val > Decimal(0):
            return ("rgba(239, 83, 80, 0.20)", "rgba(239, 83, 80, 0.52)", MIDNIGHT_ANALYST.market_up)
        if val < Decimal(0):
            return ("rgba(38, 166, 154, 0.18)", "rgba(38, 166, 154, 0.48)", MIDNIGHT_ANALYST.market_down)
        return (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.market_flat)

    def _render_visual_heatmap(self, page: int = 0) -> None:
        if not hasattr(self, "visual_heatmap_grid"):
            return
        self._clear_widget_layout(self.visual_heatmap_grid)
        self._visual_heatmap_buttons = []
        self._visual_heatmap_columns = 0
        self.heatmap_pager.hide()
        self.heatmap_page_label.clear()
        snapshot = self._snapshot
        if snapshot is None or self._closed:
            return
        selected_chain = self.chain_filter.currentData()
        rows = [
            row for row in snapshot.report.rows
            if selected_chain is None or row.chain_name == selected_chain
        ]
        metric = self._heatmap_metric

        def _metric_value(r) -> tuple[bool, Decimal | None]:
            cov = r.coverage
            if cov.members <= 0:
                return False, None
            if metric == "turnover":
                val = r.turnover_twd if cov.turnover == cov.members else None
                return (val is not None and val.is_finite()), val
            if metric == "institutional":
                raw = getattr(r, "institutional_net_shares", None)
                val = Decimal(raw) if (cov.institutional_shares == cov.members and raw is not None) else None
                return (val is not None and val.is_finite()), val
            val = r.mean_return_pct if cov.returns == cov.members else None
            return (val is not None and val.is_finite()), val

        def _sort_key(r) -> tuple[int, Decimal, str, str]:
            full, val = _metric_value(r)
            if full and val is not None:
                return (0, -val, r.chain_name, r.theme_name)
            return (1, Decimal(0), r.chain_name, r.theme_name)

        rows.sort(key=_sort_key)
        complete = sum(_sort_key(row)[0] == 0 for row in rows)
        # 每頁先排列較高的九項，再排列較低的九項；缺值留在最後。
        ordered = []
        low, high = 0, complete
        while low < high:
            top_end = min(low + 9, high)
            bottom_start = max(top_end, high - 9)
            ordered.extend(rows[low:top_end])
            ordered.extend(rows[bottom_start:high])
            low, high = top_end, bottom_start
        ordered.extend(rows[complete:])
        pager_prefix = "每頁高值在前、低值在後"

        max_turn = max(
            (r.turnover_twd for r in rows if r.coverage.members > 0 and r.coverage.turnover == r.coverage.members and r.turnover_twd is not None and r.turnover_twd.is_finite()),
            default=Decimal(0),
        )
        page_size = 18
        pages = max(1, (len(rows) + page_size - 1) // page_size)
        self._heatmap_page = min(max(page, 0), pages - 1)
        start = self._heatmap_page * page_size
        self.heatmap_page_label.setText(
            f"{pager_prefix}  ·  {self._heatmap_page + 1} / {pages} 頁  ·  共 {len(rows)} 項" if pages > 1 else ""
        )
        self.heatmap_pager.setVisible(pages > 1 and self._visual_explorer_mode == "heatmap")
        self.heatmap_previous.setEnabled(self._heatmap_page > 0)
        self.heatmap_next.setEnabled(self._heatmap_page + 1 < pages)
        for row in ordered[start:start + page_size]:
            cov = row.coverage
            full_ret = cov.members > 0 and cov.returns == cov.members
            ret_val = row.mean_return_pct if full_ret else None
            ret_str = (
                (f"+{ret_val:.2f}%" if ret_val > 0 else f"{ret_val:.2f}%")
                if (ret_val is not None and ret_val.is_finite())
                else "覆蓋不足"
            )
            turn_str, _, _ = self._leader_value_and_coverage("turnover", row)
            if cov.members <= 0 or cov.turnover != cov.members:
                turn_str = "成交未齊"
            inst_str, _, _ = self._leader_value_and_coverage("institutional", row)
            if cov.members <= 0 or cov.institutional_shares != cov.members:
                inst_str = "法人未齊"

            full_m, m_val = _metric_value(row)
            if metric == "turnover":
                bg, border_col, _txt_col = self._heatmap_turnover_colors(m_val if full_m else None, max_turn)
                primary_str = turn_str if full_m else "覆蓋不足"
                secondary_line = f"{row.chain_name}  ·  漲跌 {ret_str}  ·  {cov.members} 檔"
            elif metric == "institutional":
                bg, border_col, _txt_col = self._heatmap_institutional_colors(m_val if full_m else None)
                primary_str = inst_str if full_m else "覆蓋不足"
                secondary_line = f"{row.chain_name}  ·  漲跌 {ret_str}  ·  {cov.members} 檔"
            else:
                bg, border_col, _txt_col = self._heatmap_tile_colors(ret_val)
                primary_str = ret_str
                secondary_line = f"{row.chain_name}  ·  {turn_str}  ·  {cov.members} 檔"

            tile_text = f"{row.theme_name}　{primary_str}\n{secondary_line}"
            btn = QPushButton(self.visual_heatmap_host)
            btn.setAccessibleName(tile_text)
            tile = QGridLayout(btn)
            tile.setContentsMargins(10, 6, 10, 6)
            tile.setSpacing(2)
            tile.setColumnStretch(0, 1)
            for line, col, value, size, color in (
                (0, 0, row.theme_name, 14, MIDNIGHT_ANALYST.text_primary),
                (0, 1, primary_str, 14, MIDNIGHT_ANALYST.text_primary),
                (1, 0, secondary_line, 11, MIDNIGHT_ANALYST.text_secondary),
            ):
                label = QLabel(value, btn)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                label.setStyleSheet(
                    f"background: transparent; border: none; color: {color}; "
                    f"font-size: {size}px; font-weight: {500 if line else 700};"
                )
                if col == 0:
                    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                    label.setWordWrap(True)
                tile.addWidget(label, line, col, 1, 2 if line else 1)
            btn.setObjectName("industryThemeVisualHeatmapTile")
            btn.setMinimumWidth(0)
            btn.setMinimumHeight(88)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
            btn.setProperty("themeChainName", row.chain_name)
            btn.setProperty("themeName", row.theme_name)
            btn.setProperty("tileBgColor", bg)
            btn.setProperty("tileBorderColor", border_col)
            btn.setToolTip(
                f"{row.chain_name}／{row.theme_name}\n"
                f"平均日漲幅：{ret_str}（覆蓋 {cov.returns}/{cov.members}）\n"
                f"成交金額：{turn_str}（覆蓋 {cov.turnover}/{cov.members}）\n"
                f"法人淨流：{inst_str}（覆蓋 {cov.institutional_shares}/{cov.members}）"
            )
            btn.clicked.connect(
                lambda _checked=False, cname=row.chain_name, tn=row.theme_name: (
                    self._select_heatmap_theme(cname, tn)
                )
            )
            self._visual_heatmap_buttons.append(btn)
        self._sync_visual_heatmap_selection()
        self._relayout_visual_heatmap()

    def _select_visual_chain_and_theme(self, chain_name: str, theme_name: str) -> None:
        if self._snapshot is None or self._closed or self._busy:
            return
        chain_index = self.chain_filter.findData(chain_name)
        if chain_index >= 0 and self.chain_filter.currentIndex() != chain_index:
            self.chain_filter.setCurrentIndex(chain_index)
        theme_index = next(
            (
                idx
                for idx, option in enumerate(self._theme_options)
                if option == (chain_name, theme_name)
            ),
            -1,
        )
        if theme_index <= 0:
            theme_index = self.theme_filter.findText(theme_name)
        if theme_index > 0:
            self.theme_filter.setCurrentIndex(theme_index)
            self.scroll_area.ensureWidgetVisible(self.members_group, 0, 20)

    def _sync_explorer_header_direction(self) -> None:
        if not hasattr(self, "_explorer_header_layout"):
            return
        card_w = self.visual_explorer_card.width() if hasattr(self, "visual_explorer_card") else 0
        if card_w <= 120:
            avail = max(0, self.width() - 40)
            card_w = int(avail * 0.65) if self.width() >= 860 else avail
        header_dir = (
            QBoxLayout.Direction.LeftToRight
            if card_w >= 780
            else QBoxLayout.Direction.TopToBottom
        )
        if self._explorer_header_layout.direction() != header_dir:
            self._explorer_header_layout.setDirection(header_dir)

    def _sync_exploration_split_direction(self) -> None:
        split_dir = (
            QBoxLayout.Direction.LeftToRight
            if self.width() >= 860
            else QBoxLayout.Direction.TopToBottom
        )
        if (
            hasattr(self, "theme_exploration_split_layout")
            and self.theme_exploration_split_layout.direction() != split_dir
        ):
            self.theme_exploration_split_layout.setDirection(split_dir)
        if (
            hasattr(self, "theme_snapshot_bottom_preview_layout")
            and self.theme_snapshot_bottom_preview_layout.direction() != split_dir
        ):
            self.theme_snapshot_bottom_preview_layout.setDirection(split_dir)
        self._sync_explorer_header_direction()

    def _relayout_visual_chain_cards(self, width: int = 0) -> None:
        if not hasattr(self, "visual_chain_grid"):
            return
        host_width = width if width > 120 else self.visual_chain_grid_host.width()
        if host_width <= 120 and hasattr(self, "visual_explorer_card"):
            host_width = self.visual_explorer_card.width()
        if host_width <= 120:
            avail = max(0, self.width() - 40)
            host_width = int(avail * 0.65) if self.width() >= 860 else avail
        columns = 2 if host_width >= 520 else 1
        if columns == self._visual_chain_columns and self.visual_chain_grid.count() > 0:
            return
        cards = list(self._visual_chain_cards)
        for card in cards:
            self.visual_chain_grid.removeWidget(card)
        while self.visual_chain_grid.count():
            item = self.visual_chain_grid.takeAt(0)
            del item
        for col in range(2):
            self.visual_chain_grid.setColumnStretch(col, 1 if col < columns else 0)
        for idx, card in enumerate(cards):
            self.visual_chain_grid.addWidget(card, idx // columns, idx % columns)
        self._visual_chain_columns = columns
        QTimer.singleShot(0, self._sync_visual_chain_columns_deferred)

    def _sync_visual_chain_columns_deferred(self) -> None:
        if self._closed or not hasattr(self, "visual_chain_grid_host"):
            return
        w = self.visual_chain_grid_host.width()
        if w > 120:
            expected = 2 if w >= 520 else 1
            if expected != self._visual_chain_columns and self._visual_chain_cards:
                self._relayout_visual_chain_cards(w)

    def _render_exploration_visuals(self) -> None:
        if not hasattr(self, "visual_chain_grid"):
            return
        self._sync_version_loaded_badge()
        self._sync_exploration_split_direction()
        presentation = self._presentation
        snapshot = self._snapshot
        self._clear_widget_layout(self.visual_chain_grid)
        self._visual_chain_cards = []
        self._visual_chain_pill_buttons = []
        self._visual_chain_columns = 0
        if presentation is None or snapshot is None or self._closed:
            self._render_kpi_strip()
            self._render_visual_chain_filter_pills()
            self._render_visual_heatmap()
            self.visual_explorer_empty_label.show()
            self.visual_chains_expand_button.hide()
            self._render_exploration_context_guide()
            self._render_bottom_preview_cards()
            return
        chains = tuple(presentation.chains)
        if not chains:
            self._render_kpi_strip()
            self._render_visual_chain_filter_pills()
            self._render_visual_heatmap()
            self.visual_explorer_empty_label.show()
            self.visual_chains_expand_button.hide()
            self._render_exploration_context_guide()
            self._render_bottom_preview_cards()
            return
        self.visual_explorer_empty_label.hide()
        show_limit = len(chains) if self._visual_chains_expanded else 6
        visible_chains = chains[:show_limit]
        if len(chains) > 6:
            self.visual_chains_expand_button.setText(
                "收合產業鏈" if self._visual_chains_expanded else f"展開全部產業鏈 (共 {len(chains)} 條)"
            )
            self.visual_chains_expand_button.show()
        else:
            self.visual_chains_expand_button.hide()

        selected_chain = self.chain_filter.currentData()
        selected_key = (
            self._theme_options[self.theme_filter.currentIndex()]
            if 0 < self.theme_filter.currentIndex() < len(self._theme_options)
            else None
        )
        for directory in visible_chains:
            themes = tuple(sorted(set(directory.themes)))
            is_selected_chain = selected_chain == directory.chain_name
            card = QFrame(self.visual_chain_grid_host)
            card.setObjectName("industryThemeChainVisualCard")
            card.setMinimumWidth(0)
            card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            border_color = (
                MIDNIGHT_ANALYST.accent
                if is_selected_chain
                else MIDNIGHT_ANALYST.border
            )
            card.setStyleSheet(
                f"QFrame#industryThemeChainVisualCard {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {border_color}; border-radius: 8px; }}"
            )
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 8, 10, 8)
            card_layout.setSpacing(6)

            top_row = QHBoxLayout()
            top_row.setContentsMargins(0, 0, 0, 0)
            top_row.setSpacing(6)
            name_label = QLabel(directory.chain_name, card)
            name_label.setWordWrap(True)
            name_label.setMinimumWidth(0)
            name_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13px; font-weight: 700; border: none;"
            )
            enter_btn = QPushButton("篩選 →", card)
            enter_btn.setProperty("variant", "secondary")
            enter_btn.setMinimumWidth(0)
            enter_btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            enter_btn.clicked.connect(
                lambda _checked=False, cname=directory.chain_name: self._select_visual_chain(cname)
            )
            top_row.addWidget(name_label, 1)
            top_row.addWidget(enter_btn, 0)
            card_layout.addLayout(top_row)

            up_n = down_n = flat_n = unk_n = 0
            for tname in themes:
                row = self._rows_by_theme.get((directory.chain_name, tname))
                coverage = getattr(row, "coverage", None)
                members = getattr(coverage, "members", None)
                returns = getattr(coverage, "returns", None)
                val = getattr(row, "mean_return_pct", None) if row is not None else None
                if type(members) is not int or members <= 0 or returns != members:
                    val = None
                if val is None or (isinstance(val, Decimal) and not val.is_finite()):
                    unk_n += 1
                elif val > 0:
                    up_n += 1
                elif val < 0:
                    down_n += 1
                else:
                    flat_n += 1
            meta_label = QLabel(
                f"{len(themes)} 個題材｜{len(set(directory.stock_ids))} 檔成員"
                f"｜題材平均漲跌：漲 {up_n} / 跌 {down_n} / 平 {flat_n} / 未知 {unk_n}",
                card,
            )
            meta_label.setWordWrap(True)
            meta_label.setMinimumWidth(0)
            meta_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;"
            )
            card_layout.addWidget(meta_label)
            card_layout.addWidget(
                self._create_chain_mini_breadth_bar(up_n, down_n, flat_n, unk_n, parent=card)
            )

            pills_grid = QGridLayout()
            pills_grid.setContentsMargins(0, 2, 0, 0)
            pills_grid.setSpacing(4)
            for idx, tname in enumerate(themes[:4]):
                row = self._rows_by_theme.get((directory.chain_name, tname))
                coverage = getattr(row, "coverage", None)
                members = getattr(coverage, "members", None)
                returns = getattr(coverage, "returns", None)
                val = getattr(row, "mean_return_pct", None) if row is not None else None
                if type(members) is not int or members <= 0 or returns != members:
                    val = None
                if val is None or (isinstance(val, Decimal) and not val.is_finite()):
                    ret_str = "未知"
                    color = MIDNIGHT_ANALYST.text_secondary
                elif val > 0:
                    ret_str = f"+{val:.1f}%"
                    color = MIDNIGHT_ANALYST.market_up
                elif val < 0:
                    ret_str = f"{val:.1f}%"
                    color = MIDNIGHT_ANALYST.market_down
                else:
                    ret_str = "0.0%"
                    color = MIDNIGHT_ANALYST.market_flat
                pill = QPushButton(f"{tname} ({ret_str})", card)
                pill.setObjectName("industryThemeVisualPillButton")
                pill.setProperty("themeChainName", directory.chain_name)
                pill.setProperty("themeName", tname)
                pill.setProperty("pillTextColor", color)
                pill.setMinimumWidth(0)
                self._apply_visual_pill_style(
                    pill,
                    color,
                    selected_key == (directory.chain_name, tname),
                )
                pill.clicked.connect(
                    lambda _checked=False, cname=directory.chain_name, tn=tname: (
                        self._select_visual_chain_and_theme(cname, tn)
                    )
                )
                pills_grid.addWidget(pill, idx // 2, idx % 2)
                self._visual_chain_pill_buttons.append(pill)
            card_layout.addLayout(pills_grid)
            self._visual_chain_cards.append(card)

        self._relayout_visual_chain_cards()
        self._render_kpi_strip()
        self._render_visual_chain_filter_pills()
        self._render_visual_heatmap()
        self._set_visual_explorer_mode(self._visual_explorer_mode)
        self._render_exploration_context_guide()
        self._render_bottom_preview_cards()

    @staticmethod
    def _apply_visual_pill_style(pill: QPushButton, text_color: str, active: bool) -> None:
        border = MIDNIGHT_ANALYST.accent if active else MIDNIGHT_ANALYST.border
        pill.setStyleSheet(
            f"QPushButton#industryThemeVisualPillButton {{ text-align: left; padding: 3px 6px; "
            f"font-size: 11px; color: {text_color}; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {border}; border-radius: 5px; }}"
        )

    def _render_exploration_context_guide(self) -> None:
        if not hasattr(self, "context_guide_title"):
            return
        selected_key = (
            self._theme_options[self.theme_filter.currentIndex()]
            if 0 < self.theme_filter.currentIndex() < len(self._theme_options)
            else None
        )
        chain_selected = self.chain_filter.currentData()
        for pill in getattr(self, "_visual_chain_pill_buttons", ()):
            cname = pill.property("themeChainName")
            tname = pill.property("themeName")
            p_color = str(pill.property("pillTextColor") or MIDNIGHT_ANALYST.text_primary)
            self._apply_visual_pill_style(pill, p_color, selected_key == (cname, tname))
        if selected_key is None or selected_key not in self._rows_by_theme:
            if hasattr(self, "context_guide_visual_layout"):
                self._clear_widget_layout(self.context_guide_visual_layout)
                self.context_guide_visual_host.hide()
            if hasattr(self, "inspector_metrics_grid"):
                self._clear_widget_layout(self.inspector_metrics_grid)
                self.inspector_metrics_host.hide()
            if hasattr(self, "inspector_members_layout"):
                self._clear_widget_layout(self.inspector_members_layout)
                self.inspector_members_host.hide()
            if hasattr(self, "inspector_overlap_layout"):
                self._clear_widget_layout(self.inspector_overlap_layout)
                self.inspector_overlap_host.hide()
            self.context_guide_title.setText(
                f"已選產業鏈：{chain_selected}" if chain_selected else "題材即時抽屜"
            )
            self.context_guide_body.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; border: none;"
            )
            self.context_guide_body.setText(
                "點選左側任一題材色塊，即可在此即時查看核心指標、資料覆蓋與成分股並直達個股研究。"
                if chain_selected
                else "點選左側盤面熱力色塊或上方焦點卡，立即展開題材指標與成分股清單。"
            )
            self.context_guide_steps.setText(
                "提示：點擊色塊不會跳頁捲動，可在此抽屜直接雙擊／點選成分股開啟個股研究。"
            )
            self.context_guide_jump_button.hide()
            return
        row = self._rows_by_theme[selected_key]
        cov = row.coverage
        ret = row.mean_return_pct
        if ret is not None and ret.is_finite():
            if ret > 0:
                ret_text = f"+{ret:.2f}%"
                ret_color = MIDNIGHT_ANALYST.market_up
            elif ret < 0:
                ret_text = f"{ret:.2f}%"
                ret_color = MIDNIGHT_ANALYST.market_down
            else:
                ret_text = f"{ret:.2f}%"
                ret_color = MIDNIGHT_ANALYST.market_flat
        else:
            ret_text = "未提供"
            ret_color = MIDNIGHT_ANALYST.text_muted
        self.context_guide_title.setText(f"{row.theme_name}｜{row.chain_name}")
        self.context_guide_body.setStyleSheet(
            f"color: {ret_color}; font-size: 17px; font-weight: 800; border: none;"
        )
        self.context_guide_body.setText(f"平均日漲幅：{ret_text}（非投資建議）")

        # 右側抽屜：2x2 核心指標迷你卡
        if hasattr(self, "inspector_metrics_grid"):
            self._clear_widget_layout(self.inspector_metrics_grid)
            turn_val, _, _ = self._leader_value_and_coverage("turnover", row)
            inst_val, _, _ = self._leader_value_and_coverage("institutional", row)
            vol_val, _, _ = self._leader_value_and_coverage("volume", row)
            metric_cells = (
                ("成交金額", turn_val if cov.turnover > 0 else "未提供"),
                ("法人淨流向", inst_val if cov.institutional_shares > 0 else "未提供"),
                ("五日量能", vol_val if cov.volume_history > 0 else "未提供"),
                ("成分股覆蓋", f"{cov.returns}/{cov.members} 檔"),
            )
            for idx, (m_title, m_val) in enumerate(metric_cells):
                cell = QFrame(self.inspector_metrics_host)
                cell.setStyleSheet(
                    f"QFrame {{ background: {MIDNIGHT_ANALYST.surface_1}; "
                    f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
                )
                cl = QVBoxLayout(cell)
                cl.setContentsMargins(8, 5, 8, 5)
                cl.setSpacing(1)
                t_lbl = QLabel(m_title, cell)
                t_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 10px; border: none;")
                v_lbl = QLabel(m_val, cell)
                v_lbl.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 12px; font-weight: 700; border: none;"
                )
                cl.addWidget(t_lbl)
                cl.addWidget(v_lbl)
                self.inspector_metrics_grid.addWidget(cell, idx // 2, idx % 2)
            self.inspector_metrics_host.show()

        if hasattr(self, "context_guide_visual_layout"):
            self._clear_widget_layout(self.context_guide_visual_layout)
            if cov.returns > 0 and (row.up_count + row.down_count + row.flat_count) > 0:
                breadth_hdr = QLabel(
                    f"成員漲跌分布：漲 {row.up_count} · 跌 {row.down_count} · 平 {row.flat_count}",
                    self.context_guide_visual_host,
                )
                breadth_hdr.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; font-weight: 600; border: none;"
                )
                self.context_guide_visual_layout.addWidget(breadth_hdr)
                self.context_guide_visual_layout.addWidget(
                    self._create_stacked_bar(
                        (
                            (row.up_count, MIDNIGHT_ANALYST.market_up),
                            (row.down_count, MIDNIGHT_ANALYST.market_down),
                            (row.flat_count, MIDNIGHT_ANALYST.market_flat),
                        ),
                        height=8,
                        parent=self.context_guide_visual_host,
                    )
                )
            cov_items = (
                ("報酬", cov.returns),
                ("成交額", cov.turnover),
                ("法人", cov.institutional_shares),
                ("量價", cov.volume_history),
            )
            for label_txt, avail_cnt in cov_items:
                bar_row = QWidget(self.context_guide_visual_host)
                bar_row_layout = QHBoxLayout(bar_row)
                bar_row_layout.setContentsMargins(0, 0, 0, 0)
                bar_row_layout.setSpacing(6)
                lbl = QLabel(label_txt, bar_row)
                lbl.setFixedWidth(40)
                lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10.5px; border: none;")
                fill_col = (
                    MIDNIGHT_ANALYST.success
                    if cov.members > 0 and avail_cnt >= cov.members
                    else (MIDNIGHT_ANALYST.warning if avail_cnt > 0 else MIDNIGHT_ANALYST.text_muted)
                )
                bar = self._create_proportional_bar(
                    avail_cnt, max(1, cov.members), fill_col, height=5, parent=bar_row
                )
                cnt_lbl = QLabel(f"{avail_cnt}/{cov.members}", bar_row)
                cnt_lbl.setFixedWidth(36)
                cnt_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                cnt_lbl.setStyleSheet(f"color: {fill_col}; font-size: 10.5px; font-weight: 700; border: none;")
                bar_row_layout.addWidget(lbl)
                bar_row_layout.addWidget(bar, 1)
                bar_row_layout.addWidget(cnt_lbl)
                self.context_guide_visual_layout.addWidget(bar_row)
            self.context_guide_visual_host.show()

        # 右側抽屜：成分股快速直達清單（前 6 檔，點擊直接開啟個股研究）
        if hasattr(self, "inspector_members_layout"):
            # 清空選取也會銷毀成分列。僅從目前版面取得有效列，避免重用已刪除的 Qt 物件。
            self._clear_widget_layout(self.inspector_members_layout)
            if row.stock_ids and self._snapshot is not None:
                identity = self._snapshot.identity_sha256
                key = (row.chain_name, row.theme_name)
                hdr = QLabel(
                    f"成分股快覽  {min(6, len(row.stock_ids))} / {len(row.stock_ids)} 檔  ·  點股名看研究",
                    self.inspector_members_host,
                )
                hdr.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; font-weight: 700; border: none;"
                )
                self.inspector_members_layout.addWidget(hdr)
                for stock_id in row.stock_ids[:6]:
                    mapping_row = self._mapping_by_theme_stock.get((row.chain_name, row.theme_name, stock_id))
                    stock_name = getattr(mapping_row, "stock_name", "") if mapping_row is not None else ""
                    tier_label = getattr(mapping_row, "chain_position", "") or getattr(mapping_row, "tier", "") if mapping_row is not None else ""
                    title = f"{stock_id} {stock_name}".strip()
                    btn_label = f"{title}　｜　{tier_label}" if tier_label else title
                    member_row = QWidget(self.inspector_members_host)
                    actions = QHBoxLayout(member_row)
                    actions.setContentsMargins(0, 0, 0, 0)
                    actions.setSpacing(5)
                    m_btn = QPushButton(f"{btn_label}  →", member_row)
                    m_btn.setToolTip(f"{btn_label} · 開啟個股研究")
                    m_btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                    m_btn.setObjectName("industryThemeInspectorMemberButton")
                    m_btn.setMinimumWidth(0)
                    m_btn.setStyleSheet(
                        f"QPushButton {{ text-align: left; padding: 5px 8px; border-radius: 6px; "
                        f"background: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
                        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11.5px; font-weight: 600; }}"
                        f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; background: {MIDNIGHT_ANALYST.surface_3}; }}"
                    )
                    m_btn.clicked.connect(
                        lambda _checked=False, sid=stock_id, version=identity, origin=key:
                            self._open_inspector_member(sid, version, origin)
                    )
                    actions.addWidget(m_btn, 1)
                    broker_btn = QPushButton("分點", member_row)
                    broker_btn.setObjectName("industryThemeInspectorBrokerButton")
                    broker_btn.setAccessibleName(f"{title} 查看分點")
                    broker_btn.setToolTip(f"{title} · 以本版資料日為截止日查看分點")
                    broker_btn.clicked.connect(
                        lambda _checked=False, sid=stock_id, version=identity, origin=key:
                            self._open_inspector_member(sid, version, origin, broker=True)
                    )
                    actions.addWidget(broker_btn)
                    self.inspector_members_layout.addWidget(member_row)
                self.inspector_members_host.show()
            else:
                self.inspector_members_host.hide()

        # 右側抽屜：維持共用成員鄰域延遲計算契約，僅提供快捷按鈕展開下方鄰域檢視
        if hasattr(self, "inspector_overlap_layout") and self._snapshot is not None:
            self._clear_widget_layout(self.inspector_overlap_layout)
            ov_btn = QPushButton("檢視同版本共用成員相關題材 →", self.inspector_overlap_host)
            ov_btn.setObjectName("industryThemeInspectorOpenOverlapButton")
            ov_btn.setMinimumWidth(0)
            ov_btn.setStyleSheet(
                f"QPushButton {{ text-align: left; padding: 4px 8px; border-radius: 8px; font-size: 11px; "
                f"background: transparent; border: 1px solid {MIDNIGHT_ANALYST.border}; "
                f"color: {MIDNIGHT_ANALYST.text_secondary}; }}"
                f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.text_primary}; }}"
            )
            ov_btn.clicked.connect(self._open_overlap_from_inspector)
            self.inspector_overlap_layout.addWidget(ov_btn)
            self.inspector_overlap_host.show()

        self.context_guide_steps.setText(
            f"成員總數：{cov.members} 檔｜報酬覆蓋 {cov.returns}/{cov.members}｜"
            f"成交 {cov.turnover}/{cov.members}｜法人 {cov.institutional_shares}/{cov.members}"
        )
        self.context_guide_jump_button.setText(
            "深入檢視全部 9 項指標與成分股 →" if self._focus_mode_enabled else "檢視完整 9 項指標與全部成分股 ↓"
        )
        self.context_guide_jump_button.show()
        self._sync_detail_breadcrumb()

    def _render_bottom_preview_cards(self) -> None:
        if not hasattr(self, "preview_leaders_grid"):
            return
        self._clear_widget_layout(self.preview_leaders_grid)
        self._clear_widget_layout(self.preview_turnover_list_layout)
        if hasattr(self, "preview_coverage_bars_layout"):
            self._clear_widget_layout(self.preview_coverage_bars_layout)
        presentation = self._presentation
        snapshot = self._snapshot
        if presentation is None or snapshot is None or self._closed:
            self.preview_leaders_empty_label.show()
            self.preview_coverage_summary_label.setText("尚未載入版本覆蓋統計。")
            self.preview_turnover_empty_label.show()
            return

        leaders = presentation.return_leaders[:4]
        if not leaders:
            self.preview_leaders_empty_label.show()
        else:
            self.preview_leaders_empty_label.hide()
            max_leader_abs = max(
                (abs(r.mean_return_pct) for r in leaders if r.mean_return_pct is not None and r.mean_return_pct.is_finite()),
                default=Decimal(0),
            )
            for r_idx, row in enumerate(leaders):
                btn = QPushButton(
                    f"{row.theme_name} ({row.chain_name})",
                    self.preview_leaders_grid_host,
                )
                btn.setProperty("variant", "secondary")
                btn.setMinimumWidth(0)
                btn.setStyleSheet("text-align: left; padding: 3px 6px; font-size: 11px;")
                btn.clicked.connect(
                    lambda _checked=False, cname=row.chain_name, tn=row.theme_name: (
                        self._select_visual_chain_and_theme(cname, tn)
                    )
                )
                cnt = QLabel(f"{row.coverage.members} 檔", self.preview_leaders_grid_host)
                cnt.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;")
                val = row.mean_return_pct
                bar_pct = 0
                if val is not None and val.is_finite():
                    if max_leader_abs > 0:
                        bar_pct = max(5, min(100, round(float(abs(val) / max_leader_abs) * 100)))
                    if val > 0:
                        vtxt, vcol, state = f"+{val:.2f}%", MIDNIGHT_ANALYST.market_up, "偏強"
                    elif val < 0:
                        vtxt, vcol, state = f"{val:.2f}%", MIDNIGHT_ANALYST.market_down, "轉弱"
                    else:
                        vtxt, vcol, state = "0.00%", MIDNIGHT_ANALYST.market_flat, "持平"
                else:
                    vtxt, vcol, state = "未提供", MIDNIGHT_ANALYST.text_muted, "未知"
                val_lbl = QLabel(vtxt, self.preview_leaders_grid_host)
                val_lbl.setStyleSheet(f"color: {vcol}; font-weight: 700; font-size: 11px; border: none;")
                st_lbl = QLabel(state, self.preview_leaders_grid_host)
                st_lbl.setStyleSheet(f"color: {vcol}; font-size: 11px; border: none;")
                strength_bar = self._create_proportional_bar(
                    bar_pct, 100, vcol, height=6, parent=self.preview_leaders_grid_host
                )
                strength_bar.setMinimumWidth(52)
                self.preview_leaders_grid.addWidget(btn, r_idx, 0)
                self.preview_leaders_grid.addWidget(cnt, r_idx, 1)
                self.preview_leaders_grid.addWidget(val_lbl, r_idx, 2)
                self.preview_leaders_grid.addWidget(strength_bar, r_idx, 3)
                self.preview_leaders_grid.addWidget(st_lbl, r_idx, 4)

        rows = snapshot.report.rows
        total_themes = len(rows)
        ret_full = sum(1 for r in rows if r.coverage.members > 0 and r.coverage.returns == r.coverage.members)
        turn_full = sum(1 for r in rows if r.coverage.members > 0 and r.coverage.turnover == r.coverage.members)
        inst_full = sum(
            1 for r in rows if r.coverage.members > 0 and r.coverage.institutional_shares == r.coverage.members
        )
        vol_full = sum(
            1 for r in rows if r.coverage.members > 0 and r.coverage.volume_history == r.coverage.members
        )
        self.preview_coverage_summary_label.setText(
            f"資料日：{snapshot.report.data_date.isoformat()}｜總題材 {total_themes} 個\n"
            f"完整覆蓋數：報酬 {ret_full}/{total_themes}｜成交 {turn_full}/{total_themes}｜"
            f"法人 {inst_full}/{total_themes}｜量價 {vol_full}/{total_themes}"
        )
        if hasattr(self, "preview_coverage_bars_layout") and total_themes > 0:
            for dim_name, full_cnt in (
                ("報酬", ret_full),
                ("成交", turn_full),
                ("法人", inst_full),
                ("量價", vol_full),
            ):
                crow = QWidget(self.preview_coverage_bars_host)
                cl = QHBoxLayout(crow)
                cl.setContentsMargins(0, 0, 0, 0)
                cl.setSpacing(6)
                dl = QLabel(dim_name, crow)
                dl.setFixedWidth(34)
                dl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10.5px; border: none;")
                dcol = (
                    MIDNIGHT_ANALYST.success
                    if full_cnt == total_themes
                    else (MIDNIGHT_ANALYST.warning if full_cnt > 0 else MIDNIGHT_ANALYST.text_muted)
                )
                dbar = self._create_proportional_bar(full_cnt, total_themes, dcol, height=5, parent=crow)
                dcnt = QLabel(f"{full_cnt}/{total_themes}", crow)
                dcnt.setFixedWidth(42)
                dcnt.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                dcnt.setStyleSheet(f"color: {dcol}; font-size: 10.5px; font-weight: 700; border: none;")
                cl.addWidget(dl)
                cl.addWidget(dbar, 1)
                cl.addWidget(dcnt)
                self.preview_coverage_bars_layout.addWidget(crow)
        t_leaders = presentation.turnover_leaders[:3]
        if not t_leaders:
            self.preview_turnover_empty_label.show()
        else:
            self.preview_turnover_empty_label.hide()
            max_turn = max(
                (r.turnover_twd for r in t_leaders if r.turnover_twd is not None and r.turnover_twd.is_finite()),
                default=Decimal(0),
            )
            for row in t_leaders:
                val, avail, members = self._leader_value_and_coverage("turnover", row)
                item_lbl = QLabel(
                    f"• <span style='color:{MIDNIGHT_ANALYST.text_primary};font-weight:600;'>{row.chain_name}／{row.theme_name}</span>："
                    f"<span style='color:{MIDNIGHT_ANALYST.accent};font-weight:700;'>{val}</span> "
                    f"<span style='color:{MIDNIGHT_ANALYST.text_muted};'>（覆蓋 {avail}/{members}）</span>",
                    self.preview_turnover_list_host,
                )
                item_lbl.setTextFormat(Qt.TextFormat.RichText)
                item_lbl.setWordWrap(True)
                item_lbl.setMinimumWidth(0)
                item_lbl.setStyleSheet("font-size: 11px; border: none;")
                self.preview_turnover_list_layout.addWidget(item_lbl)
                if max_turn > 0 and row.turnover_twd is not None and row.turnover_twd.is_finite():
                    turn_pct = max(4, min(100, round(float(row.turnover_twd / max_turn) * 100)))
                    self.preview_turnover_list_layout.addWidget(
                        self._create_proportional_bar(
                            turn_pct, 100, MIDNIGHT_ANALYST.accent, height=4, parent=self.preview_turnover_list_host
                        )
                    )

    def _render_presentation(self) -> None:
        presentation = self._presentation
        if presentation is None:
            return
        self._render_exploration_visuals()
        self._render_return_tiles()
        self._render_turnover_treemap()
        leader_lists = {
            "return": presentation.return_leaders,
            "return_laggard": (
                self._ascending_presentation.return_leaders
                if self._ascending_presentation is not None
                else ()
            ),
            "turnover": presentation.turnover_leaders,
            "institutional": presentation.institutional_leaders,
            "volume": presentation.volume_leaders,
        }
        missing: list[str] = []
        for key, rows in leader_lists.items():
            self.observation_cards[key].setVisible(bool(rows))
            if not rows:
                missing.append(self.observation_cards[key].title())
                self.leader_card_topics[key].setText("完整覆蓋題材不足")
                self.leader_card_values[key].setText("資料不足")
                self.leader_card_values[key].setToolTip(
                    "沒有成員覆蓋完整且具可用觀察值的題材。"
                )
                self.leader_card_coverages[key].setText(
                    "沒有成員覆蓋完整且具可用觀察值的題材。"
                )
                continue
            row = rows[0]
            value_key = "return" if key == "return_laggard" else key
            value, available, members = self._leader_value_and_coverage(value_key, row)
            self.leader_card_topics[key].setText(
                f"{row.chain_name}／{row.theme_name}"
            )
            self.leader_card_values[key].setText(value)
            if key in {"return", "return_laggard"}:
                direction_color = (
                    MIDNIGHT_ANALYST.market_up
                    if row.mean_return_pct is not None and row.mean_return_pct > 0
                    else MIDNIGHT_ANALYST.market_down
                    if row.mean_return_pct is not None and row.mean_return_pct < 0
                    else MIDNIGHT_ANALYST.market_flat
                )
                self.leader_card_values[key].setStyleSheet(
                    f"color: {direction_color}; font-size: 15px; font-weight: 700;"
                )
            self.leader_card_values[key].setToolTip(
                self._leader_original_value(value_key, row)
            )
            coverage_text = self._coverage(available, members)
            if key in {"return", "return_laggard"}:
                counts = (row.up_count, row.down_count, row.flat_count)
                direction_names = ("漲", "跌", "平")
                return_counts_are_ints = all(type(count) is int for count in counts)
                count_total = sum(counts) if return_counts_are_ints else -1
                return_coverage = row.coverage.returns
                member_total = row.coverage.members
                breadth_label = self.leader_card_breadth_labels[key]
                breadth_bar = self.leader_card_breadth_bars[key]
                segments = self.leader_card_breadth_segments[key]
                returns_counts_valid = (
                    return_counts_are_ints
                    and all(count >= 0 for count in counts)
                    and type(return_coverage) is int
                    and return_coverage > 0
                    and type(member_total) is int
                    and member_total >= 0
                    and return_coverage <= member_total
                    and count_total == return_coverage
                )
                if returns_counts_valid:
                    breadth_text = (
                        "題材成員："
                        + "／".join(
                            f"{name} {count}"
                            for name, count in zip(direction_names, counts)
                        )
                        + f"（{return_coverage} 位有漲跌資料；非全市場廣度）"
                    )
                    ratio = row.advancing_ratio
                    ratio_valid = (
                        type(ratio) is Decimal
                        and ratio.is_finite()
                        and Decimal(0) <= ratio <= Decimal(1)
                        and ratio == Decimal(row.up_count) / Decimal(return_coverage)
                    )
                    if ratio_valid:
                        ratio_text = self._display_decimal(ratio, percentage=True)
                        breadth_text += f"｜題材內上漲率 {ratio_text}"
                    else:
                        breadth_text += "｜題材內上漲率未知"
                    breadth_label.setText(breadth_text)
                    breadth_bar.setAccessibleDescription(breadth_text)
                    for segment, count in zip(segments, counts):
                        segment.hide()
                        if count > 0:
                            segment.show()
                            breadth_bar.layout().setStretch(
                                breadth_bar.layout().indexOf(segment), count
                            )
                else:
                    breadth_label.setText(
                        "題材成員漲跌：未知（家數型別、非負值或有效覆蓋分母不一致）"
                    )
                    breadth_bar.setAccessibleDescription(
                        breadth_label.text()
                    )
                    for segment in segments:
                        segment.hide()
                institutional_label = self.leader_card_institutional_labels[key]
                institutional_bar = self.leader_card_institutional_bars[key]
                institutional_segments = self.leader_card_institutional_segments[key]
                institutional_counts = (
                    row.institutional_buy_count,
                    row.institutional_sell_count,
                    row.institutional_flat_count,
                )
                institutional_coverage = row.coverage.institutional_shares
                if (
                    all(
                        type(count) is int and count >= 0
                        for count in institutional_counts
                    )
                    and type(institutional_coverage) is int
                    and institutional_coverage > 0
                    and type(row.coverage.members) is int
                    and row.coverage.members >= 0
                    and institutional_coverage <= row.coverage.members
                    and sum(institutional_counts) == institutional_coverage
                ):
                    institutional_text = (
                        "題材成員法人淨額：買超 "
                        f"{institutional_counts[0]}／賣超 {institutional_counts[1]}／"
                        f"持平 {institutional_counts[2]}（有淨股數 {institutional_coverage}／"
                        f"{row.coverage.members} 位成員；非全市場廣度；非多家法人共同買進同股統計）"
                    )
                    institutional_label.setText(institutional_text)
                    institutional_bar.setAccessibleDescription(institutional_text)
                    for segment, count in zip(
                        institutional_segments, institutional_counts
                    ):
                        segment.hide()
                        if count > 0:
                            segment.show()
                            institutional_bar.layout().setStretch(
                                institutional_bar.layout().indexOf(segment), count
                            )
                else:
                    institutional_label.setText(
                        "題材成員法人淨額：未知（沒有一致的有效淨股數覆蓋；非全市場廣度，"
                        "也不是多家法人共同買進同股統計）"
                    )
                    institutional_bar.setAccessibleDescription(
                        institutional_label.text()
                    )
                    for segment in institutional_segments:
                        segment.hide()
            self.leader_card_coverages[key].setText(coverage_text)
        self.observation_missing_label.setText(
            "資料不足：" + "、".join(missing) + "。沒有完整覆蓋觀察值，不能推定為零。"
            if missing else ""
        )
        self.observation_missing_label.setVisible(bool(missing))
        self._arrange_observation_cards()
        self._render_chain_directory()
        self._render_leaderboard()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if (
            hasattr(self, "scroll_area")
            and self.scroll_area.isVisible()
            and self.scroll_area.viewport() is not None
        ):
            vp_width = self.scroll_area.viewport().width()
            if vp_width >= 200:
                if hasattr(self, "scroll_container"):
                    self.scroll_container.setMaximumWidth(vp_width)
                if hasattr(self, "content"):
                    self.content.setMaximumWidth(vp_width)
        self._arrange_observation_cards()
        self._sync_exploration_split_direction()
        self._relayout_kpi_strip()
        if hasattr(self, "visual_chain_filter_host") and self._visual_chain_filter_buttons:
            self._relayout_visual_chain_filter_pills()
        if hasattr(self, "visual_heatmap_host") and self._visual_heatmap_buttons:
            self._relayout_visual_heatmap()
        if hasattr(self, "visual_chain_grid_host") and self._visual_chain_cards:
            self._relayout_visual_chain_cards()
        if hasattr(self, "return_tiles_grid") and self._return_tile_buttons:
            self._arrange_return_tile_buttons()
        if hasattr(self, "turnover_treemap_canvas") and self._turnover_treemap_buttons:
            self._arrange_turnover_treemap_buttons()
        if hasattr(self, "theme_detail_splitter"):
            orientation = Qt.Orientation.Horizontal if self.width() >= 1050 else Qt.Orientation.Vertical
            if self.theme_detail_splitter.orientation() != orientation:
                self.theme_detail_splitter.setOrientation(orientation)
            if orientation == Qt.Orientation.Horizontal:
                splitter_width = max(0, self.theme_detail_splitter.width() - 8)
                self.theme_detail_splitter.setSizes(
                    [int(splitter_width * 0.4), int(splitter_width * 0.6)]
                )
            else:
                self.theme_detail_splitter.setSizes([400, 600])

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt override
        if watched is getattr(self, "visual_explorer_card", None) and event.type() == QEvent.Type.Resize:
            self._sync_explorer_header_direction()
            if self._visual_chain_filter_buttons:
                self._relayout_visual_chain_filter_pills()
        if (
            hasattr(self, "chain_scroll")
            and watched is self.chain_scroll.viewport()
            and event.type() == QEvent.Type.Resize
            and self._visual_chain_filter_buttons
        ):
            self._relayout_visual_chain_filter_pills()
        if watched is getattr(self, "visual_heatmap_host", None) and event.type() == QEvent.Type.Resize:
            self._relayout_visual_heatmap()
        if (
            hasattr(self, "turnover_treemap_canvas")
            and watched is self.turnover_treemap_canvas
            and event.type() == QEvent.Type.Resize
            and self._turnover_treemap_buttons
        ):
            self._arrange_turnover_treemap_buttons()
        if (
            hasattr(self, "metrics_group")
            and watched is self.metrics_group
            and event.type() == QEvent.Type.Resize
            and self._metric_card_widgets
        ):
            self._arrange_metric_cards()
        if (
            hasattr(self, "ranking_group")
            and watched is self.ranking_group
            and event.type() == QEvent.Type.Resize
            and self._ranking_card_buttons
        ):
            self._arrange_ranking_cards()
        if (
            hasattr(self, "member_cards_widget")
            and watched is self.member_cards_widget
            and event.type() == QEvent.Type.Resize
            and self._member_card_frames
        ):
            self._arrange_member_cards()
        return super().eventFilter(watched, event)

    def _arrange_observation_cards(self) -> None:
        if not hasattr(self, "observation_cards"):
            return
        columns = 1 if self.width() < 650 else 2 if self.width() < 1100 else 4
        visible = [card for card in self.observation_cards.values() if not card.isHidden()]
        direction_cards = {
            self.observation_cards["return"],
            self.observation_cards["return_laggard"],
        }
        if not any(card in direction_cards for card in visible):
            columns = min(columns, max(1, len(visible)))
        for card in self.observation_cards.values():
            self.observation_cards_layout.removeWidget(card)
        row_index = 0
        column_index = 0
        for card in visible:
            span = 2 if card in direction_cards and columns >= 4 else 1
            if column_index + span > columns:
                row_index += 1
                column_index = 0
            self.observation_cards_layout.addWidget(
                card, row_index, column_index, 1, span
            )
            column_index += span
            if column_index >= columns:
                row_index += 1
                column_index = 0
        for column in range(4):
            self.observation_cards_layout.setColumnStretch(column, int(column < columns))

    def _clear_chain_directory(self) -> None:
        self._chain_directory_identity = None
        for button in self._chain_directory_buttons:
            button.setEnabled(False)
            button.hide()
        self._chain_directory_buttons.clear()
        self._chain_directory_cards.clear()
        self._clear_widget_layout(self.chain_directory_cards_layout)
        self.chain_directory_group.setVisible(False)
        blocker = QSignalBlocker(self.chain_directory_button)
        self.chain_directory_button.setChecked(False)
        del blocker
        self.chain_directory_button.setText("瀏覽產業鏈目錄（展開）")

    def _render_chain_directory(self) -> None:
        presentation = self._presentation
        snapshot = self._snapshot
        if presentation is None or snapshot is None or self._closed:
            self._clear_chain_directory()
            return

        self._clear_chain_directory()
        self._chain_directory_identity = snapshot.identity_sha256
        for chain_index, directory in enumerate(presentation.chains):
            themes = tuple(sorted(set(directory.themes)))
            card = QGroupBox(directory.chain_name, self.chain_directory_cards_widget)
            card.setObjectName("industryThemeChainDirectoryCard")
            card.setMinimumWidth(0)
            card.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            card_layout = QVBoxLayout(card)
            metadata = QLabel(
                f"{len(themes)} 個題材　｜　"
                f"{len(set(directory.stock_ids))} 檔不重複成員"
            )
            metadata.setAccessibleName(f"{directory.chain_name}題材與成員數")
            metadata.setWordWrap(True)
            card_layout.addWidget(metadata)

            for theme_name in themes[:3]:
                key = (directory.chain_name, theme_name)
                row = self._rows_by_theme.get(key)
                button = QPushButton(theme_name)
                button.setObjectName("industryThemeChainDirectoryShortcut")
                button.setAccessibleName(
                    f"{directory.chain_name}／{theme_name}題材捷徑"
                )
                button.setMinimumWidth(0)
                button.setSizePolicy(
                    QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
                )
                if row is not None:
                    button.setToolTip(self._chain_directory_shortcut_tooltip(row))
                value_label = QLabel(self._chain_directory_shortcut_text(row))
                value_label.setAccessibleName(
                    f"{directory.chain_name}／{theme_name}漲跌觀察與覆蓋"
                )
                value_label.setWordWrap(True)
                value_label.setTextFormat(Qt.TextFormat.PlainText)
                if row is not None:
                    value_label.setToolTip(self._chain_directory_shortcut_tooltip(row))
                button.setProperty("themeSnapshotIdentity", snapshot.identity_sha256)
                button.setProperty("themeChainName", directory.chain_name)
                button.setProperty("themeName", theme_name)
                button.clicked.connect(self._on_chain_directory_shortcut_clicked)
                card_layout.addWidget(button)
                card_layout.addWidget(value_label)
                self._chain_directory_buttons.append(button)

            row_index, column_index = divmod(chain_index, 2)
            self.chain_directory_cards_layout.addWidget(
                card, row_index, column_index
            )
            self._chain_directory_cards.append(card)

        self._update_chain_directory_controls()

    def _chain_directory_shortcut_text(self, row: ThemeDailyRow | None) -> str:
        if row is None:
            return "平均日漲跌幅：未提供｜題材報表列未提供"
        coverage = row.coverage
        value = row.mean_return_pct
        if (
            coverage.members > 0
            and coverage.returns == coverage.members
            and type(value) is Decimal
            and value.is_finite()
        ):
            displayed = self._display_decimal(value, suffix=" %")
        else:
            displayed = "漲跌未提供"
        return (
            f"平均日漲跌幅：{displayed}｜"
            f"{self._coverage(coverage.returns, coverage.members)}"
        )

    @staticmethod
    def _chain_directory_shortcut_tooltip(row: ThemeDailyRow) -> str:
        coverage = row.coverage
        value = row.mean_return_pct
        if (
            coverage.members > 0
            and coverage.returns == coverage.members
            and type(value) is Decimal
            and value.is_finite()
        ):
            return IndustryThemeMapView._decimal_tooltip(value, suffix=" %")
        return (
            "漲跌未提供；沒有用其他來源或日期補值。\n"
            f"原始覆蓋：{IndustryThemeMapView._coverage(coverage.returns, coverage.members)}"
        )

    @Slot(bool)
    def _toggle_chain_directory(self, expanded: bool) -> None:
        if self._closed or self._busy or self._snapshot is None:
            expanded = False
            blocker = QSignalBlocker(self.chain_directory_button)
            self.chain_directory_button.setChecked(False)
            del blocker
        self.chain_directory_group.setVisible(expanded)
        self.chain_directory_button.setText(
            "瀏覽產業鏈目錄（收合）" if expanded else "瀏覽產業鏈目錄（展開）"
        )

    def _update_chain_directory_controls(self) -> None:
        available = self._snapshot is not None and not self._closed and not self._busy
        self.chain_directory_button.setEnabled(available)
        for button in self._chain_directory_buttons:
            button.setEnabled(available)
        self.chain_directory_group.setEnabled(available)

    def _clear_return_tiles(self) -> None:
        self._return_tile_identity = None
        self._return_tile_buttons.clear()
        self._clear_widget_layout(self.return_tiles_grid)
        self.return_tiles_summary.setText("尚未載入題材漲跌格。")
        self.return_tiles_group.setVisible(False)
        blocker = QSignalBlocker(self.return_tiles_toggle)
        self.return_tiles_toggle.setChecked(False)
        del blocker
        self.return_tiles_toggle.setText("瀏覽完整覆蓋漲跌格（展開）")
        self.return_tiles_toggle.setEnabled(False)

    def _render_return_tiles(self) -> None:
        presentation = self._presentation
        snapshot = self._snapshot
        self._clear_return_tiles()
        if presentation is None or snapshot is None or self._closed:
            return
        self._return_tile_identity = snapshot.identity_sha256
        eligible = len(presentation.return_tiles)
        self.return_tiles_summary.setText(
            f"資料日：{snapshot.report.data_date.isoformat()}　｜　"
            f"完整覆蓋：{eligible} / {presentation.return_tile_total} 個報表題材列"
        )
        if not presentation.return_tiles:
            self.return_tiles_summary.setText(
                self.return_tiles_summary.text()
                + "　｜　目前沒有完整覆蓋且具有限漲跌值的題材。"
            )
            return
        filter_keys = set(self._theme_options[1:])
        selectable_tiles = tuple(
            tile for tile in presentation.return_tiles
            if (tile.chain_name, tile.theme_name) in filter_keys
            and (tile.chain_name, tile.theme_name) in self._rows_by_theme
        )
        if len(selectable_tiles) != eligible:
            self.return_tiles_summary.setText(
                self.return_tiles_summary.text()
                + f"　｜　可由既有篩選定位：{len(selectable_tiles)} 格"
            )
        if not selectable_tiles:
            self.return_tiles_summary.setText(
                self.return_tiles_summary.text() + "　｜　沒有對應的既有題材篩選選項。"
            )
        chain_labels = self._duplicate_theme_chain_labels(selectable_tiles)
        for tile in selectable_tiles:
            chain_label = chain_labels.get((tile.chain_name, tile.theme_name))
            visible_name = (
                f"{chain_label}｜{tile.theme_name}" if chain_label else tile.theme_name
            )
            button = QPushButton(
                f"{visible_name}\n{self._display_decimal(tile.mean_return_pct, suffix=' %')}"
            )
            button.setObjectName("industryThemeReturnTile")
            button.setCheckable(True)
            button.setMinimumHeight(68)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setAccessibleName(
                f"{tile.chain_name}／{tile.theme_name}，"
                f"平均日漲跌 {tile.mean_return_pct} 百分比，"
                f"完整覆蓋 {tile.returns_coverage} / {tile.members} 位成員"
            )
            button.setToolTip(
                f"{tile.chain_name}／{tile.theme_name}\n"
                f"原值：{tile.mean_return_pct} %\n"
                f"覆蓋：{tile.returns_coverage} / {tile.members} 位成員\n"
                f"資料日：{tile.data_date}\n"
                f"映射版本／可得：{tile.mapping_snapshot_date}／{tile.mapping_available_date}\n"
                f"讀取時間：{tile.known_at}\n"
                f"來源：{'、'.join(tile.source_ids) if tile.source_ids else '未提供'}\n"
                f"版本 SHA-256：{tile.snapshot_identity}"
            )
            button.setProperty("themeSnapshotIdentity", tile.snapshot_identity)
            button.setProperty("themeChainName", tile.chain_name)
            button.setProperty("themeName", tile.theme_name)
            if tile.mean_return_pct > 0:
                color = "#6F252B"  # chart-palette: treemap tile up
            elif tile.mean_return_pct < 0:
                color = "#25634A"  # chart-palette: treemap tile down
            else:
                color = MIDNIGHT_ANALYST.surface_3
            button.setStyleSheet(
                f"QPushButton {{ background-color: {color}; color: {MIDNIGHT_ANALYST.text_primary}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; padding: 6px; "
                f"font-weight: 600; }} QPushButton:focus {{ border: 2px solid {MIDNIGHT_ANALYST.warning}; }} "
                f"QPushButton:checked {{ border: 3px solid {MIDNIGHT_ANALYST.warning}; }}"
            )
            button.clicked.connect(self._on_return_tile_clicked)
            self._return_tile_buttons[(tile.chain_name, tile.theme_name)] = button
        self._arrange_return_tile_buttons()
        self._sync_return_tile_selection()
        self._update_return_tile_controls()

    def _arrange_return_tile_buttons(self) -> None:
        for button in self._return_tile_buttons.values():
            self.return_tiles_grid.removeWidget(button)
        while self.return_tiles_grid.count():
            item = self.return_tiles_grid.takeAt(0)
            del item
        columns = 2 if self.width() < 760 else 4
        for index, button in enumerate(self._return_tile_buttons.values()):
            row_index, column_index = divmod(index, columns)
            self.return_tiles_grid.addWidget(button, row_index, column_index)
        for column in range(columns):
            self.return_tiles_grid.setColumnStretch(column, 1)

    def _sync_return_tile_selection(self) -> None:
        chain_name = self.chain_filter.currentData()
        theme_index = self.theme_filter.currentIndex()
        selected_key = (
            self._theme_options[theme_index]
            if 0 < theme_index < len(self._theme_options) else None
        )
        if type(chain_name) is str and selected_key is not None:
            selected_key = (chain_name, selected_key[1])
        for key, button in self._return_tile_buttons.items():
            button.setChecked(key == selected_key)
        self._sync_turnover_treemap_selection()

    @Slot(bool)
    def _toggle_return_tiles(self, expanded: bool) -> None:
        if self._closed or self._busy or self._snapshot is None:
            expanded = False
            blocker = QSignalBlocker(self.return_tiles_toggle)
            self.return_tiles_toggle.setChecked(False)
            del blocker
        self.return_tiles_group.setVisible(expanded)
        self.return_tiles_toggle.setText(
            "瀏覽完整覆蓋漲跌格（收合）" if expanded else "瀏覽完整覆蓋漲跌格（展開）"
        )

    @Slot()
    def _on_return_tile_clicked(self) -> None:
        button = self.sender()
        snapshot = self._snapshot
        if not isinstance(button, QPushButton) or snapshot is None:
            return
        identity = button.property("themeSnapshotIdentity")
        chain_name = button.property("themeChainName")
        theme_name = button.property("themeName")
        key = (chain_name, theme_name)
        if (
            self._closed or self._busy
            or type(identity) is not str or type(chain_name) is not str
            or type(theme_name) is not str
            or identity != snapshot.identity_sha256
            or identity != self._return_tile_identity
            or key not in self._return_tile_buttons
            or key not in self._rows_by_theme
        ):
            return
        self._open_chain_directory_theme(identity, chain_name, theme_name)

    def _update_return_tile_controls(self) -> None:
        available = self._snapshot is not None and not self._closed and not self._busy
        self.return_tiles_toggle.setEnabled(available and bool(self._return_tile_buttons))
        self.return_tiles_group.setEnabled(available)
        for button in self._return_tile_buttons.values():
            button.setEnabled(available)
        if self._busy and self._snapshot is None:
            self.return_tiles_summary.setText("版本讀取中；題材漲跌格暫不顯示。")

    def _clear_turnover_treemap(self) -> None:
        self._turnover_treemap_identity = None
        self._turnover_treemap_buttons.clear()
        self._turnover_zero_buttons.clear()
        self._turnover_tiles_by_key.clear()
        for button in self.turnover_treemap_canvas.findChildren(QPushButton):
            button.setEnabled(False)
            button.hide()
            button.deleteLater()
        self._clear_widget_layout(self.turnover_zero_buttons_layout)
        self.turnover_treemap_summary.setText("尚未載入成交金額面積圖。")
        self.turnover_zero_summary.setText("零成交金額：無。")
        self.turnover_treemap_group.setVisible(False)
        blocker = QSignalBlocker(self.turnover_treemap_toggle)
        self.turnover_treemap_toggle.setChecked(False)
        del blocker
        self.turnover_treemap_toggle.setText("瀏覽完整覆蓋成交金額面積圖（展開）")
        self.turnover_treemap_toggle.setEnabled(False)

    def _render_turnover_treemap(self) -> None:
        presentation = self._presentation
        snapshot = self._snapshot
        self._clear_turnover_treemap()
        if presentation is None or snapshot is None or self._closed:
            return
        self._turnover_treemap_identity = snapshot.identity_sha256
        eligible = presentation.turnover_tiles
        self._turnover_tiles_by_key = {
            (tile.chain_name, tile.theme_name): tile for tile in eligible
        }
        positive = tuple(tile for tile in eligible if tile.turnover_twd > 0)
        zero = tuple(tile for tile in eligible if tile.turnover_twd == 0)
        filter_keys = set(self._theme_options[1:])
        all_selectable_positive = tuple(
            tile for tile in positive
            if (tile.chain_name, tile.theme_name) in filter_keys
            and (tile.chain_name, tile.theme_name) in self._rows_by_theme
        )
        selectable_positive = tuple(sorted(
            all_selectable_positive,
            key=lambda tile: (-tile.turnover_twd, tile.chain_name, tile.theme_name),
        )[:self._MAX_TURNOVER_AREA_TILES])
        chain_labels = self._duplicate_theme_chain_labels(selectable_positive)
        selectable_zero = tuple(
            tile for tile in zero
            if (tile.chain_name, tile.theme_name) in filter_keys
            and (tile.chain_name, tile.theme_name) in self._rows_by_theme
        )
        self.turnover_treemap_summary.setText(
            f"資料日：{snapshot.report.data_date.isoformat()}　｜　"
            f"完整覆蓋有效值：{len(eligible)} / {presentation.turnover_tile_total} 個報表題材列　｜　"
            f"正值面積：{len(positive)} 格　｜　零值：{len(zero)} 筆"
        )
        if len(all_selectable_positive) > len(selectable_positive):
            self.turnover_treemap_summary.setText(
                self.turnover_treemap_summary.text()
                + f"　｜　面積圖顯示成交金額前 {len(selectable_positive)} / {len(all_selectable_positive)} 格"
            )
        if len(all_selectable_positive) != len(positive) or len(selectable_zero) != len(zero):
            self.turnover_treemap_summary.setText(
                self.turnover_treemap_summary.text()
                + f"　｜　可由既有篩選定位：{len(all_selectable_positive) + len(selectable_zero)} 筆"
            )
        excluded = presentation.turnover_tile_total - len(eligible)
        self.turnover_treemap_summary.setText(
            self.turnover_treemap_summary.text()
            + f"　｜　覆蓋不全、缺值或非有限值：{excluded} 筆未畫面積"
        )
        self.turnover_treemap_canvas.setMinimumHeight(420 if len(selectable_positive) > 10 else 220)
        for tile in selectable_positive:
            display = self._turnover_area_label(tile.turnover_twd)
            chain_label = chain_labels.get((tile.chain_name, tile.theme_name))
            visible_name = (
                f"{tile.theme_name}\n{chain_label} · {display}"
                if chain_label else f"{tile.theme_name}\n{display}"
            )
            button = QPushButton(
                visible_name,
                self.turnover_treemap_canvas,
            )
            button.setObjectName("industryThemeTurnoverTreemapTile")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setAccessibleName(
                f"{tile.chain_name}／{tile.theme_name}，成交金額 {tile.turnover_twd} TWD，"
                f"完整覆蓋 {tile.turnover_coverage} / {tile.members} 位成員"
            )
            button.setToolTip(self._turnover_tile_tooltip(tile))
            button.setProperty("themeSnapshotIdentity", tile.snapshot_identity)
            button.setProperty("themeChainName", tile.chain_name)
            button.setProperty("themeName", tile.theme_name)
            button.setStyleSheet(
                f"QPushButton {{ background-color: {MIDNIGHT_ANALYST.table_selected}; color: {MIDNIGHT_ANALYST.text_primary}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 3px; padding: 3px; font-weight: 600; }} "
                f"QPushButton:focus {{ border: 2px solid {MIDNIGHT_ANALYST.warning}; }} "
                f"QPushButton:checked {{ border: 3px solid {MIDNIGHT_ANALYST.warning}; }}"
            )
            button.clicked.connect(self._on_turnover_tile_clicked)
            self._turnover_treemap_buttons[(tile.chain_name, tile.theme_name)] = button
        for tile in selectable_zero:
            button = QPushButton(f"{tile.chain_name}／{tile.theme_name}　0 TWD")
            button.setObjectName("industryThemeTurnoverZeroTile")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setAccessibleName(
                f"{tile.chain_name}／{tile.theme_name}，成交金額為零，沒有面積，"
                f"完整覆蓋 {tile.turnover_coverage} / {tile.members} 位成員"
            )
            button.setToolTip(self._turnover_tile_tooltip(tile) + "\n零值以文字列出，不占面積。")
            button.setProperty("themeSnapshotIdentity", tile.snapshot_identity)
            button.setProperty("themeChainName", tile.chain_name)
            button.setProperty("themeName", tile.theme_name)
            button.clicked.connect(self._on_turnover_tile_clicked)
            self._turnover_zero_buttons[(tile.chain_name, tile.theme_name)] = button
            self.turnover_zero_buttons_layout.addWidget(button)
        if zero:
            self.turnover_zero_summary.setText(
                "零成交金額（不占面積）：" + "、".join(
                    f"{tile.chain_name}／{tile.theme_name}（覆蓋 {tile.turnover_coverage} / {tile.members} 位）"
                    for tile in zero
                )
            )
        elif not eligible:
            self.turnover_zero_summary.setText("零成交金額：無；沒有完整覆蓋有效成交值。")
        self._arrange_turnover_treemap_buttons()
        self._sync_turnover_treemap_selection()
        self._update_turnover_treemap_controls()

    @staticmethod
    def _duplicate_theme_chain_labels(
        tiles: tuple[ThemeReturnTile, ...] | tuple[ThemeTurnoverTile, ...],
    ) -> dict[tuple[str, str], str]:
        """只為畫面中跨鏈同名題材產生最短可區分的鏈名標籤。"""
        chains_by_theme: dict[str, set[str]] = {}
        for tile in tiles:
            chains_by_theme.setdefault(tile.theme_name, set()).add(tile.chain_name)

        labels: dict[tuple[str, str], str] = {}
        for tile in tiles:
            chains = chains_by_theme[tile.theme_name]
            if len(chains) < 2:
                continue
            for length in range(1, len(tile.chain_name) + 1):
                candidate = tile.chain_name[:length]
                if all(
                    candidate != other[:min(length, len(other))]
                    for other in chains if other != tile.chain_name
                ):
                    labels[(tile.chain_name, tile.theme_name)] = candidate
                    break
            else:
                labels[(tile.chain_name, tile.theme_name)] = tile.chain_name
        return labels

    @staticmethod
    def _turnover_area_label(value: Decimal) -> str:
        """面積格的短字串；精確原值仍由提示與無障礙名稱保留。"""
        if value >= Decimal("100000000"):
            return f"約{value / Decimal('100000000'):,.1f}億"
        if value >= Decimal("10000"):
            return f"約{value / Decimal('10000'):,.0f}萬"
        return f"{value:,.2f} TWD"

    @staticmethod
    def _turnover_tile_tooltip(tile: ThemeTurnoverTile) -> str:
        return (
            f"{tile.chain_name}／{tile.theme_name}\n原成交金額：{tile.turnover_twd} TWD\n"
            f"覆蓋：{tile.turnover_coverage} / {tile.members} 位成員\n資料日：{tile.data_date}\n"
            f"映射版本／可得：{tile.mapping_snapshot_date}／{tile.mapping_available_date}\n"
            f"讀取時間：{tile.known_at}\n原題材列相關來源識別："
            f"{'、'.join(tile.source_ids) if tile.source_ids else '未提供'}\n"
            f"版本 SHA-256：{tile.snapshot_identity}"
        )

    def _arrange_turnover_treemap_buttons(self) -> None:
        buttons = self._turnover_treemap_buttons
        canvas = self.turnover_treemap_canvas
        if not buttons or canvas.width() <= 0 or canvas.height() <= 0:
            return
        values = tuple(sorted(
            ((key, self._turnover_tiles_by_key[key].turnover_twd)
             for key in buttons if key in self._turnover_tiles_by_key),
            key=lambda item: (-item[1], item[0]),
        ))
        rects = self._slice_turnover_rects(values, QRect(0, 0, canvas.width(), canvas.height()))
        for key, button in buttons.items():
            if key in rects:
                button.setGeometry(rects[key])

    @classmethod
    def _slice_turnover_rects(
        cls, values: tuple[tuple[tuple[str, str], Decimal], ...], rect: QRect,
    ) -> dict[tuple[str, str], QRect]:
        """依原成交額切分矩形；浮點比例只用於 Qt 像素幾何。"""
        if not values or rect.width() <= 0 or rect.height() <= 0:
            return {}
        if len(values) == 1:
            return {values[0][0]: rect}
        total = sum((value for _, value in values), Decimal(0))
        running = Decimal(0)
        split = 1
        best_gap: Decimal | None = None
        for index, (_, value) in enumerate(values[:-1], start=1):
            running += value
            gap = abs(total - running * 2)
            if best_gap is None or gap < best_gap:
                best_gap = gap
                split = index
        left_values, right_values = values[:split], values[split:]
        left_total = sum((value for _, value in left_values), Decimal(0))
        fraction = float(left_total / total) if total > 0 else len(left_values) / len(values)
        if rect.width() >= rect.height():
            first_size = min(rect.width() - 1, max(1, round(rect.width() * fraction)))
            first_rect = QRect(rect.x(), rect.y(), first_size, rect.height())
            second_rect = QRect(rect.x() + first_size, rect.y(), rect.width() - first_size, rect.height())
        else:
            first_size = min(rect.height() - 1, max(1, round(rect.height() * fraction)))
            first_rect = QRect(rect.x(), rect.y(), rect.width(), first_size)
            second_rect = QRect(rect.x(), rect.y() + first_size, rect.width(), rect.height() - first_size)
        result = cls._slice_turnover_rects(left_values, first_rect)
        result.update(cls._slice_turnover_rects(right_values, second_rect))
        return result

    def _sync_turnover_treemap_selection(self) -> None:
        chain_name = self.chain_filter.currentData()
        theme_index = self.theme_filter.currentIndex()
        selected_key = self._theme_options[theme_index] if 0 < theme_index < len(self._theme_options) else None
        if type(chain_name) is str and selected_key is not None:
            selected_key = (chain_name, selected_key[1])
        for key, button in (*self._turnover_treemap_buttons.items(), *self._turnover_zero_buttons.items()):
            button.setChecked(key == selected_key)

    @Slot(bool)
    def _toggle_turnover_treemap(self, expanded: bool) -> None:
        if self._closed or self._busy or self._snapshot is None:
            expanded = False
            blocker = QSignalBlocker(self.turnover_treemap_toggle)
            self.turnover_treemap_toggle.setChecked(False)
            del blocker
        self.turnover_treemap_group.setVisible(expanded)
        self.turnover_treemap_toggle.setText(
            "瀏覽完整覆蓋成交金額面積圖（收合）" if expanded
            else "瀏覽完整覆蓋成交金額面積圖（展開）"
        )

    @Slot()
    def _on_turnover_tile_clicked(self) -> None:
        button = self.sender()
        snapshot = self._snapshot
        if not isinstance(button, QPushButton) or snapshot is None:
            return
        identity = button.property("themeSnapshotIdentity")
        chain_name = button.property("themeChainName")
        theme_name = button.property("themeName")
        key = (chain_name, theme_name)
        if (
            self._closed or self._busy or type(identity) is not str
            or type(chain_name) is not str or type(theme_name) is not str
            or identity != snapshot.identity_sha256
            or identity != self._turnover_treemap_identity
            or (key not in self._turnover_treemap_buttons and key not in self._turnover_zero_buttons)
            or key not in self._rows_by_theme
        ):
            return
        self._open_chain_directory_theme(identity, chain_name, theme_name)

    def _update_turnover_treemap_controls(self) -> None:
        available = self._snapshot is not None and not self._closed and not self._busy
        has_items = bool(self._turnover_treemap_buttons or self._turnover_zero_buttons)
        self.turnover_treemap_toggle.setEnabled(available and has_items)
        self.turnover_treemap_group.setEnabled(available)
        for button in (*self._turnover_treemap_buttons.values(), *self._turnover_zero_buttons.values()):
            button.setEnabled(available)

    @Slot()
    def _on_chain_directory_shortcut_clicked(self) -> None:
        button = self.sender()
        if not isinstance(button, QPushButton):
            return
        identity = button.property("themeSnapshotIdentity")
        chain_name = button.property("themeChainName")
        theme_name = button.property("themeName")
        if not all(type(value) is str for value in (identity, chain_name, theme_name)):
            return
        self._open_chain_directory_theme(identity, chain_name, theme_name)

    def _open_chain_directory_theme(
        self, identity: str, chain_name: str, theme_name: str
    ) -> None:
        snapshot = self._snapshot
        presentation = self._presentation
        if (
            self._closed
            or self._busy
            or snapshot is None
            or presentation is None
            or identity != snapshot.identity_sha256
            or self._chain_directory_identity != snapshot.identity_sha256
        ):
            return
        directory = next(
            (item for item in presentation.chains if item.chain_name == chain_name),
            None,
        )
        if (
            directory is None
            or theme_name not in directory.themes
            or (chain_name, theme_name) not in self._rows_by_theme
        ):
            return
        chain_index = self.chain_filter.findData(chain_name)
        if chain_index < 0:
            return
        self.chain_filter.setCurrentIndex(chain_index)
        theme_index = self.theme_filter.findText(theme_name)
        if theme_index < 0:
            return
        self.theme_filter.setCurrentIndex(theme_index)
        self.chain_directory_button.setChecked(False)
        self.scroll_area.ensureWidgetVisible(self.metrics_group, 0, 0)
        self.scroll_area.ensureWidgetVisible(self.members_group, 0, 0)

    def _render_leaderboard(self, _index: int = -1) -> None:
        presentation = self._presentation
        if presentation is None or self._snapshot is None:
            self.ranking_table.setRowCount(0)
            self._clear_ranking_cards()
            self.ranking_empty_label.setText("尚未載入題材觀察排行。")
            self.ranking_empty_label.show()
            return
        direction = self.sorting_direction_combo.currentData()
        if direction is True or direction == "both":
            ascending_presentation = self._ascending_presentation
            if ascending_presentation is None:
                try:
                    ascending_presentation = build_theme_research_presentation(
                        self._snapshot,
                        ascending=True,
                    )
                except Exception as exc:
                    self.ranking_table.setRowCount(0)
                    self._clear_ranking_cards()
                    self.ranking_empty_label.setText(
                        "低值觀察排序無法產生；沒有沿用舊排行。"
                    )
                    self.ranking_empty_label.show()
                    first_line = str(exc).splitlines()[0] if str(exc).splitlines() else ""
                    self.status_label.setText(
                        f"低值觀察排序失敗；沒有沿用舊排行：{first_line}"
                    )
                    return
                self._ascending_presentation = ascending_presentation
            if direction is True:
                presentation = ascending_presentation
        ranking_type = self.ranking_type_combo.currentData()
        row_sets = {
            "return": presentation.return_leaders,
            "turnover": presentation.turnover_leaders,
            "institutional": presentation.institutional_leaders,
            "volume": presentation.volume_leaders,
        }
        leaders = row_sets.get(ranking_type, ())
        positions = [str(rank) for rank in range(1, len(leaders) + 1)]
        if direction == "both" and self._ascending_presentation is not None:
            low_sets = {
                "return": self._ascending_presentation.return_leaders,
                "turnover": self._ascending_presentation.turnover_leaders,
                "institutional": self._ascending_presentation.institutional_leaders,
                "volume": self._ascending_presentation.volume_leaders,
            }
            high = leaders[:2]
            low = low_sets.get(ranking_type, ())[:2]
            high_keys = {(row.chain_name, row.theme_name) for row in high}
            low_keys = {(row.chain_name, row.theme_name) for row in low}
            leaders = high + tuple(row for row in low if (row.chain_name, row.theme_name) not in high_keys)
            positions = ["兩端重疊" if (row.chain_name, row.theme_name) in low_keys else f"高 {rank}" for rank, row in enumerate(high, 1)]
            positions += [f"低 {rank}" for rank, row in enumerate(low, 1) if (row.chain_name, row.theme_name) not in high_keys]
            if len(leaders) == 1:
                positions = ["單一觀察"]
        self.ranking_table.setRowCount(len(leaders))
        self._clear_ranking_cards()
        if not leaders:
            self.ranking_empty_label.setText(
                "此欄資料不足：沒有對應值與成員覆蓋完整的題材可列入排行。"
            )
            self.ranking_empty_label.show()
        else:
            self.ranking_empty_label.hide()
        field_map = {
            "return": "mean_return_pct",
            "turnover": "turnover_twd",
            "institutional": "institutional_net_shares",
            "volume": "volume_multiple_5d",
        }
        active_field = field_map.get(str(ranking_type))
        max_abs_val = Decimal(0)
        if active_field:
            for row in leaders:
                raw = getattr(row, active_field, None)
                if raw is not None:
                    try:
                        d_val = abs(Decimal(str(raw)))
                        if d_val.is_finite() and d_val > max_abs_val:
                            max_abs_val = d_val
                    except Exception:
                        pass
        for rank, row in enumerate(leaders, start=1):
            value, available, members = self._leader_value_and_coverage(
                str(ranking_type), row
            )
            values = (
                positions[rank - 1],
                row.chain_name,
                row.theme_name,
                value,
                self._coverage(available, members),
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if column == 3:
                    item.setToolTip(self._leader_original_value(str(ranking_type), row))
                    raw = getattr(row, active_field, None) if active_field else None
                    item.setData(OBSERVATION_VALUE_ROLE, str(raw) if raw is not None else None)
                    item.setData(
                        OBSERVATION_DIRECTIONAL_ROLE,
                        str(ranking_type) in {"return", "institutional"},
                    )
                self.ranking_table.setItem(rank - 1, column, item)
            raw_num = getattr(row, active_field, None) if active_field else None
            self._add_ranking_card(
                position=positions[rank - 1],
                chain_name=row.chain_name,
                theme_name=row.theme_name,
                value=value,
                coverage=self._coverage(available, members),
                raw_value=self._leader_original_value(str(ranking_type), row),
                ranking_type=str(ranking_type),
                row_index=rank - 1,
                raw_numeric=raw_num,
                max_abs_numeric=max_abs_val,
            )
        self._arrange_ranking_cards(force=True)
        self.ranking_table.resizeRowsToContents()

    def _clear_ranking_cards(self) -> None:
        self._ranking_card_buttons.clear()
        self._ranking_card_columns = 0
        self._clear_widget_layout(self.ranking_cards_layout)

    def _add_ranking_card(
        self,
        *,
        position: str,
        chain_name: str,
        theme_name: str,
        value: str,
        coverage: str,
        raw_value: str,
        ranking_type: str,
        row_index: int,
        raw_numeric: object = None,
        max_abs_numeric: Decimal = Decimal(0),
    ) -> None:
        color = MIDNIGHT_ANALYST.accent
        if ranking_type == "return":
            metric_value = self._rows_by_theme[(chain_name, theme_name)].mean_return_pct
            if metric_value is not None:
                color = (
                    MIDNIGHT_ANALYST.market_up if metric_value > 0 else
                    MIDNIGHT_ANALYST.market_down if metric_value < 0 else
                    MIDNIGHT_ANALYST.market_flat
                )
        elif ranking_type == "institutional":
            metric_value = self._rows_by_theme[(chain_name, theme_name)].institutional_net_shares
            if metric_value is not None:
                color = (
                    MIDNIGHT_ANALYST.market_up if metric_value > 0 else
                    MIDNIGHT_ANALYST.market_down if metric_value < 0 else
                    MIDNIGHT_ANALYST.market_flat
                )
        card = QFrame(self.ranking_cards_widget)
        card.setObjectName("industryThemeRankingCard")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 9, 12, 9)
        card_layout.setSpacing(6)

        head_row = QHBoxLayout()
        head_row.setContentsMargins(0, 0, 0, 0)
        head_row.setSpacing(8)
        pos_color = (
            MIDNIGHT_ANALYST.market_up
            if position.startswith("高")
            else (
                MIDNIGHT_ANALYST.market_down
                if position.startswith("低")
                else (MIDNIGHT_ANALYST.warning if position == "兩端重疊" else color)
            )
        )
        pos_pill = QLabel(position, card)
        pos_pill.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {pos_color}; "
            f"border: 1px solid {pos_color}; border-radius: 4px; "
            "padding: 1px 6px; font-size: 11px; font-weight: 800;"
        )
        pos_pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        title = QLabel(f"{chain_name}／{theme_name}", card)
        title.setAccessibleName(f"排行{position}題材")
        title.setWordWrap(True)
        title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13px; font-weight: 700; border: none;"
        )
        open_button = QPushButton("查看題材")
        open_button.setObjectName("industryThemeRankingCardOpen")
        open_button.setProperty("variant", "secondary")
        open_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        open_button.setAccessibleName(f"查看排行{position}題材 {chain_name}／{theme_name}")
        open_button.setToolTip("點擊切換上方「步驟 2」檢視此題材的指標與成員")
        open_button.setProperty("themeSnapshotIdentity", self._snapshot.identity_sha256)
        open_button.setProperty("rankedChainName", chain_name)
        open_button.setProperty("rankedThemeName", theme_name)
        open_button.clicked.connect(
            lambda _checked=False, identity=self._snapshot.identity_sha256,
            chain=chain_name, theme=theme_name: self._select_ranked_theme(
                identity, chain, theme
            )
        )
        head_row.addWidget(pos_pill, 0)
        head_row.addWidget(title, 1)
        head_row.addWidget(open_button, 0)
        card_layout.addLayout(head_row)

        metrics_row = QHBoxLayout()
        metrics_row.setContentsMargins(0, 0, 0, 0)
        metrics_row.setSpacing(10)
        value_label = QLabel(value, card)
        value_label.setAccessibleName(f"排行{position}觀察值")
        value_label.setTextFormat(Qt.TextFormat.PlainText)
        value_label.setStyleSheet(
            f"color: {color}; font-size: 19px; font-weight: 800; border: none;"
        )
        coverage_label = QLabel(f"成員覆蓋：{coverage}", card)
        coverage_label.setAccessibleName(f"排行{position}成員覆蓋")
        coverage_label.setWordWrap(True)
        coverage_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;"
        )
        metrics_row.addWidget(value_label, 1)
        metrics_row.addWidget(coverage_label, 0, Qt.AlignmentFlag.AlignVCenter)
        card_layout.addLayout(metrics_row)

        if max_abs_numeric > 0 and raw_numeric is not None:
            try:
                num_d = Decimal(str(raw_numeric))
                if num_d.is_finite():
                    ratio_pct = max(4, min(100, round(float(abs(num_d) / max_abs_numeric) * 100)))
                    if ranking_type in {"return", "institutional"}:
                        signed = ratio_pct if num_d > 0 else (-ratio_pct if num_d < 0 else 0)
                        card_layout.addWidget(
                            self._create_bidirectional_bar(signed, color, height=7, parent=card)
                        )
                    else:
                        card_layout.addWidget(
                            self._create_proportional_bar(ratio_pct, 100, color, height=6, parent=card)
                        )
            except Exception:
                pass

        card.setToolTip(f"{chain_name}／{theme_name}\n原值：{raw_value}\n覆蓋：{coverage}")
        card.setStyleSheet(
            f"QFrame#industryThemeRankingCard {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-left: 4px solid {color}; border-radius: 6px; }}"
        )
        self.ranking_cards_layout.addWidget(card)
        self._ranking_card_buttons.append(open_button)
        open_button.setProperty("rankingRowIndex", row_index)

    def _arrange_ranking_cards(self, *, force: bool = False) -> None:
        avail_w = max(self.ranking_group.width(), self.width() - 48)
        columns = 2 if avail_w >= 640 else 1
        if not force and columns == self._ranking_card_columns:
            return
        cards = self.ranking_cards_widget.findChildren(
            QFrame,
            "industryThemeRankingCard",
            options=Qt.FindChildOption.FindDirectChildrenOnly,
        )
        for card in cards:
            self.ranking_cards_layout.removeWidget(card)
        while self.ranking_cards_layout.count():
            item = self.ranking_cards_layout.takeAt(0)
            del item
        for col in range(2):
            self.ranking_cards_layout.setColumnStretch(col, 1 if col < columns else 0)
        for index, card in enumerate(cards):
            self.ranking_cards_layout.addWidget(card, index // columns, index % columns)
        self._ranking_card_columns = columns

    def _set_ranking_presentation(self, _index: int = -1) -> None:
        cards = self.ranking_view_combo.currentData() == "cards"
        self.ranking_cards_widget.setVisible(cards)
        self.ranking_table.setVisible(not cards)

    def _select_ranked_theme(
        self, snapshot_identity: str, chain_name: str, theme_name: str,
    ) -> None:
        snapshot = self._snapshot
        if (
            self._closed or self._busy or snapshot is None
            or snapshot.identity_sha256 != snapshot_identity
            or (chain_name, theme_name) not in self._rows_by_theme
        ):
            return
        chain_index = self.chain_filter.findData(chain_name)
        if chain_index < 0:
            return
        self.chain_filter.setCurrentIndex(chain_index)
        theme_index = self.theme_filter.findText(theme_name)
        if theme_index < 0:
            return
        self.theme_filter.setCurrentIndex(theme_index)
        self.scroll_area.ensureWidgetVisible(self.members_group)

    def _leader_value_and_coverage(
        self, ranking_type: str, row: ThemeDailyRow
    ) -> tuple[str, int, int]:
        coverage = row.coverage
        if ranking_type == "return":
            return (
                self._display_decimal(row.mean_return_pct, suffix=" %"),
                coverage.returns,
                coverage.members,
            )
        if ranking_type == "turnover":
            value = row.turnover_twd
            if value is not None and value.is_finite() and abs(value) >= Decimal("100000000"):
                display = f"{value / Decimal('100000000'):,.2f} 億元 TWD"
            elif value is not None and value.is_finite() and abs(value) >= Decimal("10000"):
                display = f"{value / Decimal('10000'):,.2f} 萬元 TWD"
            else:
                display = self._display_decimal(value, suffix=" TWD")
            return (
                display,
                coverage.turnover,
                coverage.members,
            )
        if ranking_type == "institutional":
            value = self._display_optional_int(row.institutional_net_shares)
            if value != "未提供":
                value += " 股"
            return value, coverage.institutional_shares, coverage.members
        if ranking_type == "volume":
            return (
                self._display_decimal(row.volume_multiple_5d, suffix=" 倍"),
                coverage.volume_history,
                coverage.members,
            )
        return "資料不足", 0, coverage.members

    def _leader_original_value(self, ranking_type: str, row: ThemeDailyRow) -> str:
        if ranking_type == "return":
            return self._decimal_tooltip(row.mean_return_pct, suffix=" %")
        if ranking_type == "turnover":
            return self._decimal_tooltip(row.turnover_twd, suffix=" TWD")
        if ranking_type == "institutional":
            value = self._integer_tooltip(row.institutional_net_shares)
            return value if value == "未提供" else value + " 股"
        if ranking_type == "volume":
            return self._decimal_tooltip(row.volume_multiple_5d, suffix=" 倍")
        return "資料不足"

    @Slot(int, int)
    def _on_leaderboard_row_clicked(self, row_index: int, _column: int) -> None:
        chain_item = self.ranking_table.item(row_index, 1)
        theme_item = self.ranking_table.item(row_index, 2)
        if chain_item is None or theme_item is None:
            return
        snapshot = self._snapshot
        if snapshot is None:
            return
        self._select_ranked_theme(
            snapshot.identity_sha256, chain_item.text(), theme_item.text()
        )

    @Slot(int)
    def _on_chain_changed(self, _index: int) -> None:
        self._navigation_selection_revision += 1
        self._clear_classification_explorer(collapse=True)
        if self._snapshot is None:
            return
        self._populate_theme_filter()
        self._sync_chain_filter_pills()
        self._render_visual_heatmap()
        self._sync_return_tile_selection()
        self._render_exploration_context_guide()
        self._update_controls()

    @Slot(int)
    def _on_theme_changed(self, _index: int) -> None:
        self._navigation_selection_revision += 1
        self._render_selected_theme()
        self._sync_return_tile_selection()
        self._sync_visual_heatmap_selection()
        self._render_exploration_context_guide()
        self._update_controls()

    def _clear_theme_overlap(self, *, collapse: bool) -> None:
        """清除舊版本／題材的鄰域卡，避免延遲點擊定位過期身份。"""
        if collapse:
            blocker = QSignalBlocker(self.theme_overlap_toggle)
            self.theme_overlap_toggle.setChecked(False)
            del blocker
            self.theme_overlap_toggle.setText("查看共用成員鄰域（展開）")
        self.theme_overlap_group.setVisible(False)
        self.theme_overlap_summary.setText("展開後顯示同版本題材的共用成員。")
        self.theme_overlap_context.clear()
        self._theme_overlap_identity = None
        self._theme_overlap_key = None
        for button in self._theme_overlap_buttons:
            button.setEnabled(False)
            button.hide()
        self._clear_widget_layout(self.theme_overlap_cards_layout)
        self._theme_overlap_buttons.clear()

    @Slot(bool)
    def _toggle_theme_overlap(self, expanded: bool) -> None:
        if (self._closed or self._busy or self._snapshot is None
                or self.theme_filter.currentIndex() <= 0):
            expanded = False
            blocker = QSignalBlocker(self.theme_overlap_toggle)
            self.theme_overlap_toggle.setChecked(False)
            del blocker
        if expanded:
            self._render_theme_overlap()
        else:
            self._clear_theme_overlap(collapse=False)
        self.theme_overlap_group.setVisible(expanded)
        self.theme_overlap_toggle.setText(
            "查看共用成員鄰域（收合）" if expanded
            else "查看共用成員鄰域（展開）"
        )

    def _render_theme_overlap(
        self, selected_key: tuple[str, str] | None = None
    ) -> None:
        self._clear_theme_overlap(collapse=False)
        snapshot = self._snapshot
        index = self.theme_filter.currentIndex()
        if snapshot is None or index <= 0 or index >= len(self._theme_options):
            return
        key = selected_key or self._theme_options[index]
        if key is None or self._theme_options[index] != key:
            return
        try:
            presentation = build_theme_overlap_presentation(snapshot, key[0], key[1])
        except (TypeError, ValueError) as exc:
            self.theme_overlap_summary.setText(
                f"此版本無法呈現共用成員鄰域：{str(exc).splitlines()[0]}"
            )
            return
        self._theme_overlap_identity = presentation.snapshot_identity_sha256
        self._theme_overlap_key = key
        self.theme_overlap_summary.setText(
            f"{presentation.chain_name}／{presentation.theme_name}："
            f"共用成員數／所選題材成員數；僅列前 {len(presentation.neighbors)} 個鄰居。"
        )
        self.theme_overlap_context.setText(
            f"鄰居共 {presentation.total_neighbors} 個，省略 {presentation.omitted_neighbors} 個　｜　"
            f"資料日 {presentation.data_date}　｜　映射快照日 {presentation.mapping_snapshot_date}　｜　"
            f"映射可得日 {presentation.mapping_available_date}　｜　"
            f"版本讀取時間 {presentation.known_at}　｜　"
            f"版本 SHA-256 {presentation.snapshot_identity_sha256}\n"
            "僅靜態分類重疊，非供應鏈、因果、歷史 PIT。"
        )
        for card_index, neighbor in enumerate(presentation.neighbors):
            ids = neighbor.shared_stock_ids
            names = neighbor.shared_stock_names
            shared_list = "、".join(
                f"{stock_id} {name or '名稱未提供'}"
                for stock_id, name in zip(ids, names)
            )
            visible = "、".join(
                f"{stock_id} {name or '名稱未提供'}"
                for stock_id, name in list(zip(ids, names))[:2]
            )
            if len(ids) > 2:
                visible += f"、另 {len(ids) - 2} 檔"
            card = QFrame(self.theme_overlap_group)
            card.setObjectName("industryThemeOverlapNeighborCard")
            card.setFrameShape(QFrame.Shape.StyledPanel)
            card_layout = QVBoxLayout(card)
            button = QPushButton(
                f"{neighbor.chain_name}／{neighbor.theme_name}\n{visible}"
            )
            button.setObjectName("industryThemeOverlapNeighborButton")
            button.setAccessibleName(
                f"定位共用成員題材 {neighbor.chain_name}／{neighbor.theme_name}"
            )
            button.setProperty("themeSnapshotIdentity", presentation.snapshot_identity_sha256)
            button.setProperty("themeSelectedKey", key)
            button.setProperty("themeChainName", neighbor.chain_name)
            button.setProperty("themeName", neighbor.theme_name)
            tooltip_lines = [
                f"完整共用股票：{shared_list}",
                f"所選題材成員：{presentation.selected_member_count} 檔",
            ]
            mapping_fields = (
                ("stock_name", "股票名稱"),
                ("source_name", "來源"),
                ("source_tier", "來源層級"),
                ("assignment_method", "分配方法"),
                ("pit_mode", "PIT 模式"),
                ("evidence_note", "證據註記"),
                ("snapshot_date", "快照日"),
                ("available_date", "可得日"),
            )
            for shared_index, (stock_id, selected_row, neighbor_row) in enumerate(zip(
                ids,
                neighbor.selected_mapping_rows,
                neighbor.neighbor_mapping_rows,
            )):
                if shared_index >= 2:
                    break
                tooltip_lines.append(f"\n共用股票 {stock_id}：")
                for side_label, row in (
                    (f"所選題材 {key[0]}／{key[1]}", selected_row),
                    (f"鄰居題材 {neighbor.chain_name}／{neighbor.theme_name}", neighbor_row),
                ):
                    tooltip_lines.append(f"{side_label} 原分類列：")
                    for field_name, field_label in mapping_fields:
                        value = getattr(row, field_name)
                        tooltip_lines.append(
                            f"  {field_label}：{value if value else '未提供'}"
                        )
            if len(ids) > 2:
                tooltip_lines.append(
                    f"其餘 {len(ids) - 2} 檔可至所選與鄰居題材各自的「產業鏈／題材／成員分類」查看原列。"
                )
            tooltip_lines.extend((
                f"資料日：{presentation.data_date}",
                f"映射快照日：{presentation.mapping_snapshot_date}",
                f"映射可得日：{presentation.mapping_available_date}",
                f"版本讀取時間：{presentation.known_at}",
                f"版本 SHA-256：{presentation.snapshot_identity_sha256}",
                "僅靜態分類重疊，非供應鏈、因果、歷史 PIT。",
            ))
            button.setToolTip("\n".join(tooltip_lines))
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            button.clicked.connect(self._open_theme_overlap_neighbor)
            card_layout.addWidget(button)
            overlap_bar = QProgressBar(card)
            overlap_bar.setObjectName("industryThemeOverlapProgressBar")
            overlap_bar.setAccessibleName(
                f"{neighbor.chain_name}／{neighbor.theme_name}共用成員比例"
            )
            overlap_bar.setRange(0, presentation.selected_member_count)
            overlap_bar.setValue(len(ids))
            overlap_bar.setFormat("共用 %v / %m 檔")
            overlap_bar.setTextVisible(True)
            overlap_bar.setToolTip(
                f"共用成員數 {len(ids)}，所選題材有效成員數 {presentation.selected_member_count}。"
            )
            card_layout.addWidget(overlap_bar)
            self.theme_overlap_cards_layout.addWidget(card, card_index // 2, card_index % 2)
            self._theme_overlap_buttons.append(button)
        if not presentation.neighbors:
            self.theme_overlap_summary.setText(
                f"{presentation.chain_name}／{presentation.theme_name} 沒有同版本共用成員題材。"
            )

    @Slot()
    def _open_theme_overlap_neighbor(self) -> None:
        button = self.sender()
        snapshot = self._snapshot
        if (not isinstance(button, QPushButton)
                or button not in self._theme_overlap_buttons
                or self._closed or self._busy or snapshot is None):
            return
        identity = button.property("themeSnapshotIdentity")
        selected_key = button.property("themeSelectedKey")
        if isinstance(selected_key, (tuple, list)) and len(selected_key) == 2:
            selected_key = tuple(selected_key)
        chain_name = button.property("themeChainName")
        theme_name = button.property("themeName")
        index = self.theme_filter.currentIndex()
        current_key = (
            self._theme_options[index]
            if 0 < index < len(self._theme_options) else None
        )
        if (type(identity) is not str or identity != snapshot.identity_sha256
                or identity != self._theme_overlap_identity
                or selected_key != self._theme_overlap_key
                or selected_key != current_key
                or not all(type(value) is str for value in (chain_name, theme_name))):
            return
        self._open_chain_directory_theme(identity, chain_name, theme_name)
        if self._member_theme_key == (chain_name, theme_name):
            self.scroll_area.ensureWidgetVisible(self.selected_theme_summary, 0, 0)

    def _clear_classification_explorer(self, *, collapse: bool) -> None:
        """清除舊分類投影，避免選取或版本替換後留下過期成員。"""
        self._clear_member_l1_filter(render_table=True)
        self._classification_l1_filter_buttons.clear()
        self._classification_l1_active_filter_button = None
        self._classification_l1_reset_button = None
        self._classification_members_base_status = None
        if collapse:
            blocker = QSignalBlocker(self.classification_explorer_toggle)
            self.classification_explorer_toggle.setChecked(False)
            del blocker
            self.classification_explorer_toggle.setText(
                "查看所選題材分類成員（展開）"
            )
        self.classification_explorer_group.setVisible(False)
        self.classification_hierarchy_label.setText("尚未選擇題材。")
        self.classification_members_status.setText("展開後顯示分類成員。")
        self._classification_explorer_identity = None
        self._classification_explorer_key = None
        self._clear_widget_layout(self.classification_members_layout)

    def _visible_member_stock_ids(self) -> tuple[str, ...]:
        """回傳目前表格頁面使用的同一題材成員序列。"""
        if self._member_l1_filter_stock_ids is not None:
            return self._member_l1_filter_stock_ids
        return self._member_stock_ids

    def _clear_member_l1_filter(self, *, render_table: bool) -> None:
        had_filter = self._member_l1_filter_stock_ids is not None
        self._member_l1_filter_stock_ids = None
        self._member_l1_filter_label = None
        self._classification_l1_active_filter_button = None
        for button in self._classification_l1_filter_buttons:
            button.setChecked(False)
        if self._classification_l1_reset_button is not None:
            self._classification_l1_reset_button.setEnabled(False)
        if (had_filter and render_table and self._snapshot is not None
                and self._member_theme_key is not None):
            self._member_page_index = 0
            self._render_member_page()

    def _update_classification_l1_filter_buttons(self) -> None:
        snapshot = self._snapshot
        available = (
            snapshot is not None and not self._closed and not self._busy
            and self._classification_explorer_identity == snapshot.identity_sha256
            and self._classification_explorer_key == self._member_theme_key
        )
        for button in self._classification_l1_filter_buttons:
            button.setChecked(button is self._classification_l1_active_filter_button)
            button.setEnabled(available)
        if self._classification_l1_reset_button is not None:
            self._classification_l1_reset_button.setEnabled(
                available and self._member_l1_filter_stock_ids is not None
            )

    def _apply_classification_l1_filter(
        self,
        category_values: tuple[str, ...],
        include_missing: bool,
        label: str,
        snapshot_identity: str,
        theme_key: tuple[str, str],
        button: QPushButton,
        checked: bool,
    ) -> None:
        snapshot = self._snapshot
        if (
            self._closed or self._busy or snapshot is None
            or snapshot.identity_sha256 != snapshot_identity
            or self._classification_explorer_identity != snapshot_identity
            or self._classification_explorer_key != theme_key
            or self._member_snapshot_identity != snapshot_identity
            or self._member_theme_key != theme_key
        ):
            return
        if not checked:
            self._reset_classification_l1_filter(snapshot_identity, theme_key)
            return
        try:
            presentation = build_theme_classification_presentation(
                snapshot, theme_key[0], theme_key[1]
            )
        except (TypeError, ValueError):
            self._clear_member_l1_filter(render_table=True)
            self.classification_members_status.setText(
                "目前分類版本無法核對；已還原完整題材成員表。"
            )
            self._update_classification_l1_filter_buttons()
            return
        if presentation.snapshot_identity_sha256 != snapshot_identity:
            return

        selected_ids = tuple(
            member.stock_id
            for member in presentation.members
            if member.l1_industry_category in category_values
            and (not include_missing or not member.l1_industry_category.strip())
            and (include_missing or bool(member.l1_industry_category.strip()))
        )
        selected_id_set = set(selected_ids)
        visible_ids = tuple(
            stock_id for stock_id in self._member_stock_ids
            if stock_id in selected_id_set
        )
        if not selected_ids or len(visible_ids) != len(selected_ids):
            self._clear_member_l1_filter(render_table=True)
            self.classification_members_status.setText(
                "分類列與目前題材成員清單無法完整核對；已還原完整成員表。"
            )
            self._update_classification_l1_filter_buttons()
            return

        self._member_l1_filter_stock_ids = visible_ids
        self._member_l1_filter_label = label
        self._classification_l1_active_filter_button = button
        self._member_page_index = 0
        self._render_member_page()
        self.classification_members_status.setText(
            f"{self._classification_members_base_status or ''}\n"
            f"目前篩選：{label}；符合 {len(visible_ids)} / "
            f"本題材 {len(self._member_stock_ids)} 位。"
        )
        self._update_classification_l1_filter_buttons()
        content = self.scroll_area.widget()
        if content is not None:
            table_top = self.member_table.mapTo(
                content, self.member_table.rect().topLeft()
            ).y()
            self.scroll_area.verticalScrollBar().setValue(max(0, table_top - 8))

    def _reset_classification_l1_filter(
        self, snapshot_identity: str, theme_key: tuple[str, str],
    ) -> None:
        snapshot = self._snapshot
        if (
            self._closed or self._busy or snapshot is None
            or snapshot.identity_sha256 != snapshot_identity
            or self._classification_explorer_identity != snapshot_identity
            or self._classification_explorer_key != theme_key
            or self._member_snapshot_identity != snapshot_identity
            or self._member_theme_key != theme_key
        ):
            return
        self._clear_member_l1_filter(render_table=True)
        self.classification_members_status.setText(
            self._classification_members_base_status
            or "目前顯示完整題材分類成員。"
        )
        self._update_classification_l1_filter_buttons()

    @Slot(bool)
    def _toggle_classification_explorer(self, expanded: bool) -> None:
        if (self._closed or self._busy or self._snapshot is None
                or self.theme_filter.currentIndex() <= 0):
            expanded = False
            blocker = QSignalBlocker(self.classification_explorer_toggle)
            self.classification_explorer_toggle.setChecked(False)
            del blocker
        if expanded:
            self._render_classification_explorer()
        else:
            self._clear_classification_explorer(collapse=False)
        self.classification_explorer_group.setVisible(expanded)
        self.classification_explorer_toggle.setText(
            "查看所選題材分類成員（收合）" if expanded
            else "查看所選題材分類成員（展開）"
        )

    @staticmethod
    def _classification_value(value: str) -> str:
        return value.strip() if value.strip() else "未提供"

    def _add_classification_l1_summary(
        self, presentation: ThemeClassificationPresentation, total: int,
    ) -> None:
        """用目前題材的 typed members 顯示有界 L1 列數摘要。"""
        counts: dict[str, int] = {}
        missing_count = 0
        missing_values: dict[str, int] = {}
        for member in presentation.members:
            category = member.l1_industry_category
            if not category.strip():
                missing_count += 1
                missing_values[category] = missing_values.get(category, 0) + 1
                continue
            counts[category] = counts.get(category, 0) + 1

        ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        shown = ordered[:8]
        omitted = ordered[8:]
        card = QGroupBox("L1 產業組成（分類列數／本題材分類列總數）")
        card.setObjectName("industryThemeClassificationL1Summary")
        card.setAccessibleName("目前題材各 L1 產業的分類列數摘要")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(3)
        dates = QLabel(
            f"資料日 {presentation.data_date}；Mapping 日期 "
            f"{presentation.mapping_snapshot_date}／"
            f"{presentation.mapping_available_date}"
        )
        dates.setObjectName("industryThemeClassificationL1Dates")
        dates.setWordWrap(True)
        dates.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(dates)
        note = QLabel(
            "點選類別查看下方成員；依同一版本的分類列計數，"
            "不代表權重、供應關係或歷史 PIT。"
        )
        note.setObjectName("industryThemeClassificationL1Note")
        note.setWordWrap(True)
        note.setTextFormat(Qt.TextFormat.PlainText)
        note_row = QHBoxLayout()
        note_row.addWidget(note, 1)
        theme_key = (presentation.chain_name, presentation.theme_name)
        reset_button = QPushButton("全部成員")
        reset_button.setObjectName("industryThemeClassificationL1Reset")
        reset_button.setAccessibleName("還原完整題材成員清單")
        reset_button.setToolTip("清除 L1 類別篩選，還原此題材完整成員清單。")
        reset_button.clicked.connect(
            lambda _checked=False, identity=presentation.snapshot_identity_sha256,
            key=theme_key: self._reset_classification_l1_filter(identity, key)
        )
        note_row.addWidget(reset_button)
        layout.addLayout(note_row)
        self._classification_l1_reset_button = reset_button
        def add_bar(
            label_text: str,
            count: int,
            tooltip: str,
            category_values: tuple[str, ...],
            include_missing: bool = False,
        ) -> None:
            row = QHBoxLayout()
            category_label = QPushButton(label_text)
            category_label.setObjectName("industryThemeClassificationL1Category")
            category_label.setFixedWidth(190)
            category_label.setFixedHeight(23)
            display_label_text = QFontMetrics(category_label.font()).elidedText(
                label_text, Qt.TextElideMode.ElideRight, 190
            ).replace("&", "&&")
            category_label.setText(display_label_text)
            category_label.setAccessibleName(label_text)
            category_label.setAccessibleDescription(
                "按下以依此題材版本的原始 L1 分類篩選下方成員表。"
            )
            category_label.setToolTip(tooltip)
            category_label.setFlat(True)
            category_label.setCheckable(True)
            category_label.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            category_label.setCursor(Qt.CursorShape.PointingHandCursor)
            category_label.setStyleSheet(
                f"QPushButton {{ text-align: left; color: "
                f"{MIDNIGHT_ANALYST.text_primary}; border: 1px solid "
                f"{MIDNIGHT_ANALYST.border_subtle}; border-radius: 3px; "
                f"padding-left: 4px; }} "
                f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.border}; }} "
                f"QPushButton:checked {{ background-color: "
                f"{MIDNIGHT_ANALYST.surface_2}; "
                f"border-color: {MIDNIGHT_ANALYST.accent}; }}"
            )
            bar = QProgressBar()
            bar.setObjectName("industryThemeClassificationL1Bar")
            bar.setAccessibleName(f"{label_text}分類列數")
            bar.setRange(0, total)
            bar.setValue(count)
            bar.setFormat("%v / %m 列")
            bar.setTextVisible(True)
            bar.setToolTip(tooltip)
            bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; "
                f"border-radius: 3px; text-align: center; color: "
                f"{MIDNIGHT_ANALYST.text_primary}; }} "
                f"QProgressBar::chunk {{ background-color: "
                f"{MIDNIGHT_ANALYST.accent}; }}"
            )
            row.addWidget(category_label)
            row.addWidget(bar, 1)
            layout.addLayout(row)
            category_label.clicked.connect(
                lambda checked=False, values=category_values,
                missing=include_missing, text=label_text,
                identity=presentation.snapshot_identity_sha256, key=theme_key,
                button=category_label:
                self._apply_classification_l1_filter(
                    values, missing, text, identity, key, button, checked
                )
            )
            self._classification_l1_filter_buttons.append(category_label)

        for category, count in shown:
            category_label = f"「{category}」"
            add_bar(
                category_label, count,
                f"來源原值：{category!r}；{count} / {total} 筆分類列；"
                "同一題材與版本。",
                (category,),
            )
        if omitted:
            tooltip_limit = 12
            omitted_rows = "；".join(
                f"{category!r} {count} 列"
                for category, count in omitted[:tooltip_limit]
            )
            omitted_remaining = len(omitted) - min(len(omitted), tooltip_limit)
            if omitted_remaining:
                omitted_rows += (
                    f"；另有 {omitted_remaining} 個 L1 類別，"
                    "請至下方完整成員表查看"
                )
            add_bar(
                f"其他（合併 {len(omitted)} 個 L1 類別）",
                sum(count for _, count in omitted),
                f"合併其餘 {len(omitted)} 個 L1 類別；逐類計數：{omitted_rows}。",
                tuple(category for category, _count in omitted),
            )
        if missing_count:
            missing_values_limit = 12
            missing_value_rows = "；".join(
                f"{category!r} {count} 列"
                for category, count in sorted(missing_values.items())[
                    :missing_values_limit
                ]
            )
            missing_values_remaining = max(
                0, len(missing_values) - missing_values_limit
            )
            if missing_values_remaining:
                missing_value_rows += (
                    f"；另有 {missing_values_remaining} 種空白原值，"
                    "請至下方完整成員表查看"
                )
            add_bar(
                "未提供（欄位空白）", missing_count,
                f"L1 產業欄位原值為空白：{missing_count} / {total} 筆分類列；"
                f"各空白原值計數：{missing_value_rows}。",
                tuple(missing_values),
                include_missing=True,
            )
        if total == 0:
            empty = QLabel("本題材沒有可計數的分類列。")
            empty.setObjectName("industryThemeClassificationL1Empty")
            layout.addWidget(empty)
        self._update_classification_l1_filter_buttons()
        self.classification_members_layout.addWidget(card)

    def _render_classification_explorer(self) -> None:
        """依目前 typed mapping 投影靜態階層，不推導方向或關係。"""
        self._clear_classification_explorer(collapse=False)
        snapshot = self._snapshot
        index = self.theme_filter.currentIndex()
        if snapshot is None or index <= 0 or index >= len(self._theme_options):
            return
        key = self._theme_options[index]
        if key is None:
            return
        try:
            presentation = build_theme_classification_presentation(
                snapshot, key[0], key[1]
            )
        except (TypeError, ValueError):
            self.classification_hierarchy_label.setText(
                f"{key[0]}　›　{key[1]}"
            )
            self.classification_members_status.setText(
                "此版本缺少可展開的原始分類列；下方既有成員表仍可使用。"
            )
            return

        # 僅保存 SHA 與所選鍵；子控制項不保留舊 snapshot 或 DTO。
        self._classification_explorer_identity = presentation.snapshot_identity_sha256
        self._classification_explorer_key = key
        self.classification_hierarchy_label.setText(
            f"產業鏈：{presentation.chain_name}　›　題材：{presentation.theme_name}\n"
            "靜態分類層級；不表示供應、客戶、資金或因果方向。"
        )
        total = len(presentation.members)
        self._add_classification_l1_summary(presentation, total)
        displayed_members = presentation.members[:self._classification_explorer_member_limit]
        members_by_tier: dict[str, list[ThemeClassificationMember]] = {}
        tier_totals: dict[str, int] = {}
        for member in presentation.members:
            tier = self._classification_value(member.chain_tier)
            tier_totals[tier] = tier_totals.get(tier, 0) + 1
        for member in displayed_members:
            tier = self._classification_value(member.chain_tier)
            members_by_tier.setdefault(tier, []).append(member)

        for tier, members in members_by_tier.items():
            tier_group = QGroupBox(
                f"成員分類位置：{tier}（圖中 {len(members)} / 共 {tier_totals[tier]} 位）"
            )
            tier_group.setObjectName("industryThemeClassificationTier")
            tier_group.setAccessibleName(
                f"成員分類位置 {tier}，圖中 {len(members)} 位，共 {tier_totals[tier]} 位"
            )
            tier_layout = QGridLayout(tier_group)
            tier_layout.setContentsMargins(6, 6, 6, 6)
            tier_layout.setHorizontalSpacing(6)
            tier_layout.setVerticalSpacing(4)
            for member_index, member in enumerate(members):
                stock_name = self._classification_value(member.stock_name)
                button = QPushButton(f"{member.stock_id}　{stock_name}")
                button.setObjectName("industryThemeClassificationMemberButton")
                button.setAccessibleName(
                    f"分類成員 {member.stock_id} {stock_name}，位置 {tier}；"
                    "按下後定位下方題材成員卡片或資料表"
                )
                button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                button.setProperty(
                    "classificationSnapshotIdentity",
                    presentation.snapshot_identity_sha256,
                )
                button.setProperty("classificationChainName", key[0])
                button.setProperty("classificationThemeName", key[1])
                button.setProperty("classificationStockId", member.stock_id)
                button.setToolTip(
                    f"股票：{member.stock_id}　{stock_name}\n"
                    f"市場：{self._classification_value(member.market_type)}\n"
                    f"L1 產業：{self._classification_value(member.l1_industry_category)}\n"
                    f"分類位置：{tier}\n"
                    f"主要分類：{'是' if member.is_primary else '否'}\n"
                    f"分配方法：{self._classification_value(member.assignment_method)}\n"
                    f"來源：{self._classification_value(member.source_name)}\n"
                    f"來源層級：{self._classification_value(member.source_tier)}\n"
                    f"PIT 模式：{self._classification_value(member.pit_mode)}\n"
                    f"證據：{self._classification_value(member.evidence_note)}\n"
                    f"映射資料日：{self._classification_value(member.snapshot_date)}\n"
                    f"可得日期：{self._classification_value(member.available_date)}\n"
                    f"版本 SHA-256：{presentation.snapshot_identity_sha256}\n"
                    "按下只定位下方既有題材成員，不會開啟個股研究。"
                )
                button.clicked.connect(self._focus_classification_member)
                tier_layout.addWidget(button, member_index // 3, member_index % 3)
            self.classification_members_layout.addWidget(tier_group)

        shown = len(displayed_members)
        remaining = total - shown
        self._classification_members_base_status = (
            f"顯示 {shown} / {total} 位分類成員；資料日 {presentation.data_date}；"
            f"讀取時間 {presentation.known_at}；"
            f"映射版本／可得日 {presentation.mapping_snapshot_date}／"
            f"{presentation.mapping_available_date}；歷史 PIT 資格旗標 "
            f"{'是' if presentation.historical_pit_eligible else '否'}；版本 SHA-256 "
            f"{presentation.snapshot_identity_sha256}。"
            + (f"其餘 {remaining} 位請在下方既有題材成員表查閱。" if remaining else "")
        )
        self.classification_members_status.setText(
            self._classification_members_base_status
        )

    @Slot()
    def _focus_classification_member(self) -> None:
        button = self.sender()
        snapshot = self._snapshot
        if not isinstance(button, QPushButton) or snapshot is None:
            return
        identity = button.property("classificationSnapshotIdentity")
        chain_name = button.property("classificationChainName")
        theme_name = button.property("classificationThemeName")
        stock_id = button.property("classificationStockId")
        current_index = self.theme_filter.currentIndex()
        current_key = (
            self._theme_options[current_index]
            if 0 < current_index < len(self._theme_options) else None
        )
        if (
            self._closed or self._busy or type(identity) is not str
            or type(chain_name) is not str or type(theme_name) is not str
            or type(stock_id) is not str
            or identity != snapshot.identity_sha256
            or identity != self._classification_explorer_identity
            or (chain_name, theme_name) != current_key
            or (chain_name, theme_name) != self._classification_explorer_key
        ):
            return
        row_index = self._member_row_by_stock_id.get(stock_id)
        if row_index is None or not self._select_member_global_row(row_index):
            return

    def _on_member_cell_changed(
        self, _current_row: int, _current_column: int,
        _previous_row: int, _previous_column: int,
    ) -> None:
        self._navigation_selection_revision += 1
        self._refresh_member_action()

    def _refresh_member_action(self) -> None:
        item = self.member_table.item(self.member_table.currentRow(), 0)
        navigation = self.capture_selected_member_navigation(item.text()) if item else None
        self.open_member_button.setEnabled(navigation is not None)
        self.open_member_broker_button.setEnabled(navigation is not None)
        selected_stock_code = item.text() if navigation is not None and item else None
        for stock_code, button in self._member_card_buttons.items():
            button.setChecked(stock_code == selected_stock_code)
        if navigation is not None and item is not None:
            self.member_selection_label.setText(
                f"已選 {item.text()}｜沿目前題材版本研究 → 按「研究選取股票」"
            )
            self.member_selection_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.accent}; font-size: 12px; font-weight: 700;"
            )
            self.open_member_button.setProperty("variant", "primary")
        else:
            self.member_selection_label.setText("先選取一檔成員股票。")
            self.member_selection_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; font-weight: 500;"
            )
            self.open_member_button.setProperty("variant", "secondary")
        style = self.open_member_button.style()
        if style is not None:
            style.unpolish(self.open_member_button)
            style.polish(self.open_member_button)
        for stock_code, button in self._member_card_buttons.items():
            is_selected = stock_code == selected_stock_code
            button.setText("已選" if is_selected else "選取")
            button.setStyleSheet(
                f"QPushButton:checked {{ background-color: {MIDNIGHT_ANALYST.accent}; "
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; }}"
            )
            card = button.parentWidget()
            if isinstance(card, QFrame) and card.objectName() == "industryThemeMemberCard":
                tier_accent = str(card.property("tierAccentColor") or MIDNIGHT_ANALYST.border)
                border = MIDNIGHT_ANALYST.accent if is_selected else MIDNIGHT_ANALYST.border
                card.setStyleSheet(
                    f"QFrame#industryThemeMemberCard {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
                    f"border: 1px solid {border}; "
                    f"border-left: 3px solid {MIDNIGHT_ANALYST.accent if is_selected else tier_accent}; "
                    "border-radius: 6px; }"
                )

    def _clear_member_cards(self) -> None:
        self._member_card_buttons.clear()
        self._member_card_frames.clear()
        self._member_card_columns = 0
        self._clear_widget_layout(self.member_cards_layout)

    def _render_member_cards(self, stock_ids: tuple[str, ...]) -> None:
        self._clear_member_cards()
        snapshot = self._snapshot
        for page_row, stock_code in enumerate(stock_ids):
            code_item = self.member_table.item(page_row, 0)
            name_item = self.member_table.item(page_row, 1)
            tier_item = self.member_table.item(page_row, 2)
            basis_item = self.member_table.item(page_row, 3)
            if (
                code_item is None or name_item is None
                or tier_item is None or basis_item is None
            ):
                continue
            card = QFrame(self.member_cards_widget)
            card.setObjectName("industryThemeMemberCard")
            card.setFrameShape(QFrame.Shape.StyledPanel)
            card.setAccessibleName(f"題材成員 {stock_code} {name_item.text()}")
            card.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
            )
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(10, 8, 8, 8)
            card_layout.setSpacing(8)
            information = QVBoxLayout()
            information.setContentsMargins(0, 0, 0, 0)
            information.setSpacing(4)
            head_row = QHBoxLayout()
            head_row.setContentsMargins(0, 0, 0, 0)
            head_row.setSpacing(6)
            code_lbl = QLabel(stock_code, card)
            code_lbl.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.accent}; font-size: 14px; font-weight: 800; border: none;"
            )
            title = QLabel(name_item.text(), card)
            title.setAccessibleName(f"成員股票 {stock_code} 名稱")
            title.setWordWrap(True)
            title.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 15px; font-weight: 700; border: none;"
            )
            head_row.addWidget(code_lbl, 0)
            head_row.addWidget(title, 1)
            tier_text = tier_item.text().strip()
            tier_color = self._tier_accent_color(tier_text)
            card.setProperty("tierAccentColor", tier_color)
            if tier_text and tier_text != "未提供":
                tier_pill = QLabel(tier_text, card)
                tier_pill.setStyleSheet(
                    f"background: {MIDNIGHT_ANALYST.surface_3}; color: {tier_color}; "
                    f"border: 1px solid {tier_color}; border-radius: 4px; "
                    "padding: 1px 6px; font-size: 10.5px; font-weight: 700;"
                )
                head_row.addWidget(tier_pill, 0)
            basis_raw = basis_item.text().strip()
            basis_short = (
                basis_raw.split("；", 1)[0]
                if "；" in basis_raw and len(basis_raw) > 36
                else basis_raw
            )
            detail = QLabel(
                f"鏈別：{tier_text} ｜ 來源：{basis_short}",
                card,
            )
            detail.setAccessibleName(f"成員股票 {stock_code} 分類依據")
            detail.setWordWrap(True)
            detail.setTextFormat(Qt.TextFormat.PlainText)
            detail.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 10.5px; border: none;"
            )
            detail.setToolTip(f"鏈別位置：{tier_text}\n完整分類依據：{basis_item.toolTip()}")
            card.setToolTip(f"{stock_code} {name_item.text()}\n鏈別位置：{tier_text}\n分類依據：{basis_item.toolTip()}")
            information.addLayout(head_row)
            information.addWidget(detail)
            card_layout.addLayout(information, 1)
            select_button = QPushButton("選取")
            select_button.setObjectName("industryThemeSelectMemberCard")
            select_button.setAccessibleName(f"選取題材成員 {stock_code} {name_item.text()}")
            select_button.setCheckable(True)
            identity = snapshot.identity_sha256 if snapshot is not None else ""
            select_button.setProperty("themeSnapshotIdentity", identity)
            select_button.setProperty("memberStockCode", stock_code)
            select_button.clicked.connect(
                lambda _checked=False, code=stock_code, expected_identity=identity:
                self._select_member_card(code, expected_identity)
            )
            card_layout.addWidget(select_button)
            card.setStyleSheet(
                f"QFrame#industryThemeMemberCard {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 5px; }}"
            )
            self._member_card_frames.append(card)
            self._member_card_buttons[stock_code] = select_button
        self._arrange_member_cards()
        self._refresh_member_action()

    def _arrange_member_cards(self) -> None:
        if not self._member_card_frames:
            return
        width = self.member_cards_widget.width()
        columns = 1 if width < 600 else 2 if width < 980 else 3
        if columns == self._member_card_columns and self.member_cards_layout.count() == len(
            self._member_card_frames
        ):
            return
        for card in self._member_card_frames:
            self.member_cards_layout.removeWidget(card)
        while self.member_cards_layout.count():
            item = self.member_cards_layout.takeAt(0)
            del item
        for index, card in enumerate(self._member_card_frames):
            self.member_cards_layout.addWidget(card, index // columns, index % columns)
        for column in range(3):
            self.member_cards_layout.setColumnStretch(column, int(column < columns))
        self._member_card_columns = columns

    def _select_member_card(self, stock_code: str, snapshot_identity: str) -> None:
        snapshot = self._snapshot
        visible_stock_ids = self._visible_member_stock_ids()
        if (
            self._closed or self._busy or snapshot is None
            or snapshot.identity_sha256 != snapshot_identity
            or self._member_snapshot_identity != snapshot_identity
            or stock_code not in visible_stock_ids
        ):
            return
        button = self._member_card_buttons.get(stock_code)
        if button is None or button.property("themeSnapshotIdentity") != snapshot_identity:
            return
        try:
            row_index = visible_stock_ids.index(stock_code) - (
                self._member_page_index * self._MEMBER_PAGE_SIZE
            )
        except ValueError:
            return
        if not 0 <= row_index < self.member_table.rowCount():
            return
        item = self.member_table.item(row_index, 0)
        if item is None or item.text() != stock_code:
            return
        self.member_table.setCurrentCell(row_index, 0)
        self.member_table.selectRow(row_index)

    def _set_member_presentation(self, _index: int = -1) -> None:
        cards = self.member_view_combo.currentData() == "cards"
        self.member_cards_widget.setVisible(cards)
        self.member_table.setVisible(not cards)

    def _open_selected_member(self) -> None:
        item = self.member_table.item(self.member_table.currentRow(), 0)
        if item is not None and self.capture_selected_member_navigation(item.text()) is not None:
            self._emit_selected_stock(item)

    def _open_selected_member_broker(self) -> None:
        item = self.member_table.item(self.member_table.currentRow(), 0)
        if item is None:
            return
        navigation = self.capture_selected_member_navigation(item.text())
        if navigation is not None:
            self.brokerResearchRequested.emit(navigation.origin_stock_code, navigation.source_data_date)

    def _render_selected_theme(self) -> None:
        self._clear_classification_explorer(collapse=True)
        self._clear_theme_overlap(collapse=True)
        self.metrics_table.setRowCount(0)
        self._clear_metric_cards()
        self._member_stock_ids = ()
        self._member_row_by_stock_id = {}
        self._member_theme_key = None
        self._member_snapshot_identity = None
        self._member_page_index = 0
        self._render_member_page()
        self.selected_theme_summary.setText(
            "可先選產業鏈縮小清單，再明選題材；缺值維持未知。"
        )
        self.selected_theme_summary.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-left: 4px solid {MIDNIGHT_ANALYST.text_muted}; "
            "border-radius: 6px; padding: 8px 12px; font-size: 12.5px; font-weight: 600;"
        )
        self.metrics_group.setTitle("步驟 2A｜題材指標與欄位覆蓋")
        self.members_group.setTitle("步驟 2B｜題材成分股與下鑽研究")
        if hasattr(self, "metrics_visual_strip_layout"):
            self._clear_widget_layout(self.metrics_visual_strip_layout)
            self.metrics_visual_strip.hide()
        if hasattr(self, "member_tier_bar_layout"):
            self._clear_widget_layout(self.member_tier_bar_layout)
            self.member_tier_bar_host.hide()
        self.selected_theme_summary.setToolTip("")
        self._refresh_member_action()
        index = self.theme_filter.currentIndex()
        self.metrics_detail_toggle.setChecked(False)
        if index <= 0 or index >= len(self._theme_options):
            self.metrics_table.setToolTip("請選擇一個題材以查看指標與成員。")
            return
        key = self._theme_options[index]
        if key is None:
            return
        row = self._rows_by_theme.get(key)
        if row is None:
            return
        coverage = row.coverage
        report = self._snapshot.report if self._snapshot else None
        ret = row.mean_return_pct
        banner_accent = (
            MIDNIGHT_ANALYST.market_up
            if ret is not None and ret.is_finite() and ret > 0
            else (
                MIDNIGHT_ANALYST.market_down
                if ret is not None and ret.is_finite() and ret < 0
                else MIDNIGHT_ANALYST.accent
            )
        )
        self.selected_theme_summary.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-left: 4px solid {banner_accent}; "
            "border-radius: 6px; padding: 9px 14px; font-size: 13px; font-weight: 700;"
        )
        self.selected_theme_summary.setText(
            f"目前焦點：{row.chain_name}／{row.theme_name}｜"
            f"平均日漲跌 {self._display_decimal(row.mean_return_pct, suffix=' %')}｜"
            f"覆蓋 {self._coverage(coverage.returns, coverage.members)}｜"
            f"資料日 {report.data_date.isoformat() if report else '未提供'}　"
            "（下方「步驟 2」已更新指標與成員）"
        )
        self.metrics_group.setTitle(f"步驟 2A｜題材指標與欄位覆蓋（{row.theme_name}）")
        self.members_group.setTitle(f"步驟 2B｜題材成分股與下鑽研究（共 {len(row.stock_ids)} 檔）")
        self.selected_theme_summary.setToolTip(self._decimal_tooltip(row.mean_return_pct, suffix=" %"))
        metrics: tuple[tuple[str, str, str, str], ...] = (
            (
                "平均日漲跌幅",
                self._display_decimal(row.mean_return_pct, suffix=" %"),
                self._coverage(coverage.returns, coverage.members),
                self._decimal_tooltip(row.mean_return_pct, suffix=" %"),
            ),
            (
                "價格成交金額（TWD）",
                self._display_decimal(row.turnover_twd),
                self._coverage(coverage.turnover, coverage.members),
                self._decimal_tooltip(row.turnover_twd),
            ),
            (
                "成交量五日倍數",
                self._display_decimal(row.volume_multiple_5d),
                self._coverage(coverage.volume_history, coverage.members),
                self._decimal_tooltip(row.volume_multiple_5d),
            ),
            (
                ("法人淨股數（已覆蓋成員合計）" if 0 < coverage.institutional_shares < coverage.members else "法人流向淨股數"),
                self._display_optional_int(row.institutional_net_shares),
                self._coverage(coverage.institutional_shares, coverage.members),
                self._integer_tooltip(row.institutional_net_shares),
            ),
            (
                "法人流向淨金額（TWD）",
                self._display_decimal(row.institutional_net_turnover_twd),
                self._coverage(coverage.institutional_amount, coverage.members),
                self._decimal_tooltip(row.institutional_net_turnover_twd),
            ),
            ("上漲／下跌／平盤家數",
             (f"{row.up_count}／{row.down_count}／{row.flat_count}" if coverage.returns else "未提供"),
             self._coverage(coverage.returns, coverage.members), ""),
            (("法人買超／賣超／持平家數（已覆蓋成員）" if 0 < coverage.institutional_shares < coverage.members else "法人買超／賣超／持平家數"),
             (f"{row.institutional_buy_count}／{row.institutional_sell_count}／{row.institutional_flat_count}" if coverage.institutional_shares else "未提供"),
             self._coverage(coverage.institutional_shares, coverage.members), ""),
            (
                "上漲比例",
                self._display_decimal(row.advancing_ratio, percentage=True),
                self._coverage(coverage.returns, coverage.members),
                self._decimal_tooltip(row.advancing_ratio),
            ),
            (
                ("法人買超比例（已覆蓋成員）" if 0 < coverage.institutional_shares < coverage.members else "法人買超比例"),
                self._display_decimal(row.institutional_buy_ratio, percentage=True),
                self._coverage(coverage.institutional_shares, coverage.members),
                self._decimal_tooltip(row.institutional_buy_ratio),
            ),
        )
        self._render_metric_cards(metrics)
        if hasattr(self, "metrics_visual_strip_layout"):
            self._clear_widget_layout(self.metrics_visual_strip_layout)
            avail_metric_count = sum(1 for _, val, _, _ in metrics if val != "未提供")
            strip_top_host = QWidget(self.metrics_visual_strip)
            strip_top = QHBoxLayout(strip_top_host)
            strip_top.setContentsMargins(0, 0, 0, 0)
            strip_top.setSpacing(8)
            avail_pill = QLabel(
                f"有效指標 {avail_metric_count} / {len(metrics)} 項",
                strip_top_host,
            )
            avail_pill.setStyleSheet(
                f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.accent}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.accent}; border-radius: 4px; "
                "padding: 1px 8px; font-size: 11px; font-weight: 700;"
            )
            strip_top.addWidget(avail_pill, 0)
            if coverage.returns > 0 and (row.up_count + row.down_count + row.flat_count) > 0:
                b_txt = QLabel(
                    f"成員漲跌：漲 {row.up_count} · 跌 {row.down_count} · 平 {row.flat_count}",
                    strip_top_host,
                )
                b_txt.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11.5px; font-weight: 600; border: none;"
                )
                strip_top.addWidget(b_txt, 1)
                self.metrics_visual_strip_layout.addWidget(strip_top_host)
                self.metrics_visual_strip_layout.addWidget(
                    self._create_stacked_bar(
                        (
                            (row.up_count, MIDNIGHT_ANALYST.market_up),
                            (row.down_count, MIDNIGHT_ANALYST.market_down),
                            (row.flat_count, MIDNIGHT_ANALYST.market_flat),
                        ),
                        height=7,
                        parent=self.metrics_visual_strip,
                    )
                )
            else:
                self.metrics_visual_strip_layout.addWidget(strip_top_host)
            self.metrics_visual_strip.show()

        self.metrics_table.setRowCount(len(metrics))
        for row_index, (label, displayed_value, available, tooltip) in enumerate(metrics):
            for column, value in enumerate((label, displayed_value, available)):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if column == 1 and tooltip:
                    item.setToolTip(tooltip)
                self.metrics_table.setItem(row_index, column, item)

        self._member_stock_ids = tuple(row.stock_ids)
        self._member_row_by_stock_id = {}
        for member_index, stock_id in enumerate(self._member_stock_ids):
            self._member_row_by_stock_id.setdefault(stock_id, member_index)
        self._member_theme_key = key
        self._member_snapshot_identity = (
            self._snapshot.identity_sha256 if self._snapshot is not None else None
        )
        self._member_page_index = 0
        self._render_member_page()
        if hasattr(self, "member_tier_bar_layout"):
            self._clear_widget_layout(self.member_tier_bar_layout)
            tier_counts: dict[str, int] = {}
            for sid in self._member_stock_ids:
                m_row = self._mapping_by_theme_stock.get((*key, sid))
                t_name = self._mapping_text(m_row, "chain_tier")
                tier_counts[t_name] = tier_counts.get(t_name, 0) + 1
            if tier_counts and not (len(tier_counts) == 1 and "未提供" in tier_counts):
                chips_host = QWidget(self.member_tier_bar_host)
                chips_row = QHBoxLayout(chips_host)
                chips_row.setContentsMargins(0, 0, 0, 0)
                chips_row.setSpacing(6)
                hdr = QLabel("鏈別組成", chips_host)
                hdr.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; font-weight: 700; border: none;"
                )
                chips_row.addWidget(hdr, 0)
                bar_segments: list[tuple[int, str]] = []
                for t_label, t_cnt in tier_counts.items():
                    t_col = self._tier_accent_color(t_label)
                    bar_segments.append((t_cnt, t_col))
                    chip = QLabel(f"{t_label} {t_cnt}", chips_host)
                    chip.setStyleSheet(
                        f"color: {t_col}; background: {MIDNIGHT_ANALYST.surface_1}; "
                        f"border: 1px solid {t_col}; border-radius: 4px; "
                        "padding: 1px 6px; font-size: 10.5px; font-weight: 700;"
                    )
                    chips_row.addWidget(chip, 0)
                chips_row.addStretch(1)
                self.member_tier_bar_layout.addWidget(chips_host)
                self.member_tier_bar_layout.addWidget(
                    self._create_stacked_bar(tuple(bar_segments), height=6, parent=self.member_tier_bar_host)
                )
                self.member_tier_bar_host.show()
            else:
                self.member_tier_bar_host.hide()
        self._refresh_member_action()

    def _render_member_page(self) -> None:
        """只建立目前題材成員頁面需要的有限表格列。"""

        visible_stock_ids = self._visible_member_stock_ids()
        total = len(visible_stock_ids)
        page_count = (total + self._MEMBER_PAGE_SIZE - 1) // self._MEMBER_PAGE_SIZE
        if page_count == 0:
            self._member_page_index = 0
        else:
            self._member_page_index = min(self._member_page_index, page_count - 1)
        start = self._member_page_index * self._MEMBER_PAGE_SIZE
        end = min(total, start + self._MEMBER_PAGE_SIZE)
        page_stock_ids = visible_stock_ids[start:end]
        blocker = QSignalBlocker(self.member_table)
        self.member_table.clearSelection()
        self.member_table.setCurrentCell(-1, -1)
        self.member_table.setRowCount(len(page_stock_ids))
        for page_row, stock_id in enumerate(page_stock_ids):
            mapping_row = self._mapping_by_theme_stock.get(
                (*self._member_theme_key, stock_id)
            ) if self._member_theme_key is not None else None
            name = self._mapping_text(mapping_row, "stock_name")
            chain_tier = self._mapping_text(mapping_row, "chain_tier")
            basis = self._mapping_basis(mapping_row)
            for column, value in enumerate((stock_id, name, chain_tier, basis)):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setToolTip(value)
                self.member_table.setItem(page_row, column, item)
        self.member_table.resizeRowsToContents()
        self._render_member_cards(page_stock_ids)
        self.member_table.clearSelection()
        self.member_table.setCurrentCell(-1, -1)
        del blocker
        QToolTip.hideText()
        self.member_table.setToolTip("")
        self._navigation_selection_revision += 1
        if total:
            if self._member_l1_filter_stock_ids is None:
                self.member_page_status_label.setText(
                    f"顯示 {start + 1}–{end} / {total} 位成員；"
                    f"第 {self._member_page_index + 1} / {page_count} 頁"
                )
            else:
                self.member_page_status_label.setText(
                    f"L1 篩選：{self._member_l1_filter_label}；"
                    f"顯示 {start + 1}–{end} / {total} 位符合成員"
                    f"（本題材 {len(self._member_stock_ids)} 位）；"
                    f"第 {self._member_page_index + 1} / {page_count} 頁"
                )
        else:
            self.member_page_status_label.setText("顯示 0 / 0 位成員")
        self.member_page_status_label.setAccessibleDescription(
            self.member_page_status_label.text()
        )
        self.member_page_previous_button.setEnabled(
            total > 0 and self._member_page_index > 0 and not self._busy and not self._closed
        )
        self.member_page_next_button.setEnabled(
            total > 0 and self._member_page_index + 1 < page_count
            and not self._busy and not self._closed
        )
        self._refresh_member_action()

    def _change_member_page(self, offset: int) -> None:
        if self._closed or self._busy or self._snapshot is None:
            return
        visible_stock_ids = self._visible_member_stock_ids()
        page_count = (
            len(visible_stock_ids) + self._MEMBER_PAGE_SIZE - 1
        ) // self._MEMBER_PAGE_SIZE
        target_page = self._member_page_index + offset
        if target_page < 0 or target_page >= page_count:
            return
        self._member_page_index = target_page
        self._render_member_page()

    def _select_member_global_row(self, row_index: int, *, reveal: bool = True) -> bool:
        if (
            self._closed or self._busy or self._snapshot is None
            or self._member_snapshot_identity != self._snapshot.identity_sha256
            or self._member_theme_key is None
            or not 0 <= row_index < len(self._member_stock_ids)
        ):
            return False
        stock_id = self._member_stock_ids[row_index]
        visible_stock_ids = self._visible_member_stock_ids()
        if stock_id not in visible_stock_ids:
            # 既有搜尋／分類成員下鑽仍定位原題材列；目標列不在篩選內時，
            # 先明確還原完整清單，再沿原始列索引完成定位。
            had_l1_filter = self._member_l1_filter_stock_ids is not None
            self._clear_member_l1_filter(render_table=True)
            if had_l1_filter and self._classification_members_base_status:
                self.classification_members_status.setText(
                    self._classification_members_base_status
                )
            self._update_classification_l1_filter_buttons()
            visible_stock_ids = self._member_stock_ids
        try:
            visible_row_index = visible_stock_ids.index(stock_id)
        except ValueError:
            return False
        target_page = visible_row_index // self._MEMBER_PAGE_SIZE
        if target_page != self._member_page_index:
            self._member_page_index = target_page
            self._render_member_page()
        else:
            self.member_table.clearSelection()
            self.member_table.setCurrentCell(-1, -1)
            QToolTip.hideText()
            self.member_table.setToolTip("")
            self._navigation_selection_revision += 1
            self._refresh_member_action()
        page_row = visible_row_index - self._member_page_index * self._MEMBER_PAGE_SIZE
        item = self.member_table.item(page_row, 0)
        if item is None or item.text() != visible_stock_ids[visible_row_index]:
            return False
        self.member_table.setCurrentItem(item)
        self.member_table.selectRow(page_row)
        self.member_table.scrollToItem(
            item, QAbstractItemView.ScrollHint.PositionAtCenter
        )
        if not reveal:
            # 快覽僅同步選取，返回時仍停留在原來的熱力圖位置。
            return True
        self.scroll_area.ensureWidgetVisible(self.members_group, 0, 80)
        if self.member_view_combo.currentData() == "cards":
            card_button = self._member_card_buttons.get(stock_id)
            if card_button is not None:
                self.scroll_area.ensureWidgetVisible(card_button, 0, 80)
        else:
            self.scroll_area.ensureWidgetVisible(self.member_table, 0, 120)
        return True

    def _clear_metric_cards(self) -> None:
        self.metrics_card_labels.clear()
        self.metrics_cards_group.setVisible(False)
        self.theme_detail_splitter.setMinimumHeight(0)
        self._metric_card_columns = 0
        for layout in self.metrics_card_rows:
            self._clear_widget_layout(layout)
        self._metric_card_widgets.clear()

    def _toggle_metrics_table(self, expanded: bool) -> None:
        self.metrics_table.setVisible(expanded)
        self.metrics_detail_toggle.setText(
            "收合九項指標原表" if expanded else "檢視九項指標原表（展開）"
        )
        rows = (len(self._metric_card_widgets) + self._metric_card_columns - 1) // max(
            self._metric_card_columns, 1
        )
        cards_height = rows * 108 + max(0, rows - 1) * 6 + 36
        table_height = self.metrics_table.minimumHeight() if expanded else 0
        self.theme_detail_splitter.setMinimumHeight(
            cards_height + table_height + 60 if self._metric_card_widgets else 0
        )

    def _arrange_metric_cards(self) -> None:
        # 主頁 1280 寬時此欄只約 40% 畫面；三欄會擠掉長名稱與數值。
        columns = 3 if self.metrics_group.width() >= 640 else 2
        if columns == self._metric_card_columns:
            return
        for card in self._metric_card_widgets:
            for layout in self.metrics_card_rows:
                layout.removeWidget(card)
        for layout in self.metrics_card_rows:
            while layout.count():
                item = layout.takeAt(0)
                del item
        for index, card in enumerate(self._metric_card_widgets):
            self.metrics_card_rows[index // columns].addWidget(card, 1)
        self._metric_card_columns = columns
        rows = (len(self._metric_card_widgets) + columns - 1) // columns
        cards_height = rows * 108 + max(0, rows - 1) * 6 + 36
        self.metrics_cards_group.setMinimumHeight(cards_height)
        table_height = 0 if self.metrics_table.isHidden() else self.metrics_table.minimumHeight()
        self.theme_detail_splitter.setMinimumHeight(cards_height + table_height + 60)
        self.metrics_cards_group.updateGeometry()

    def _render_metric_cards(
        self, metrics: tuple[tuple[str, str, str, str], ...],
    ) -> None:
        self._clear_metric_cards()
        for label, displayed_value, coverage, tooltip in metrics:
            is_missing = displayed_value == "未提供"
            card = QWidget(self.metrics_cards_group)
            card.setObjectName("industryThemeMetricCard")
            card.setMinimumHeight(68 if is_missing else 108)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 6 if is_missing else 8, 10, 6 if is_missing else 8)
            card_layout.setSpacing(3)

            title = QLabel(label, card)
            title.setAccessibleName(f"{label}指標名稱")
            title.setWordWrap(True)
            title.setTextFormat(Qt.TextFormat.PlainText)
            title.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_muted if is_missing else MIDNIGHT_ANALYST.text_secondary}; "
                "font-size: 11px; font-weight: 600;"
            )

            accent_color = MIDNIGHT_ANALYST.border_subtle
            value_color = MIDNIGHT_ANALYST.text_muted if is_missing else MIDNIGHT_ANALYST.text_primary
            if not is_missing:
                accent_color = MIDNIGHT_ANALYST.accent
                if any(k in label for k in ("漲跌幅", "法人流向淨")):
                    cleaned = displayed_value.replace(",", "").replace("%", "").replace(" ", "")
                    try:
                        num = float(cleaned)
                        if num > 0:
                            value_color = MIDNIGHT_ANALYST.market_up
                            accent_color = MIDNIGHT_ANALYST.market_up
                        elif num < 0:
                            value_color = MIDNIGHT_ANALYST.market_down
                            accent_color = MIDNIGHT_ANALYST.market_down
                        else:
                            value_color = MIDNIGHT_ANALYST.market_flat
                            accent_color = MIDNIGHT_ANALYST.market_flat
                    except ValueError:
                        pass
                elif "比例" in label:
                    value_color = MIDNIGHT_ANALYST.accent

            value = QLabel(displayed_value, card)
            value.setAccessibleName(f"{label}觀察值")
            value.setWordWrap(True)
            value.setTextFormat(Qt.TextFormat.PlainText)
            if is_missing:
                value.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 12px; font-weight: 500;"
                )
            else:
                value_size = "15px" if "成交金額" in label else "17px"
                value.setStyleSheet(
                    f"color: {value_color}; font-size: {value_size}; font-weight: 800;"
                )

            unit_hint_label: QLabel | None = None
            if not is_missing and "價格成交金額" in label:
                try:
                    raw_num = Decimal(displayed_value.replace(",", ""))
                    if raw_num.is_finite() and abs(raw_num) >= Decimal("100000000"):
                        unit_hint_label = QLabel(
                            f"≈ {raw_num / Decimal('100000000'):,.2f} 億元", card
                        )
                    elif raw_num.is_finite() and abs(raw_num) >= Decimal("10000"):
                        unit_hint_label = QLabel(
                            f"≈ {raw_num / Decimal('10000'):,.2f} 萬元", card
                        )
                except Exception:
                    unit_hint_label = None

            cov_color = MIDNIGHT_ANALYST.text_muted
            if not is_missing and "/" in coverage:
                parts = [p.replace("位成員", "").strip() for p in coverage.split("/", 1)]
                if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                    cov_color = (
                        MIDNIGHT_ANALYST.success
                        if int(parts[0]) >= int(parts[1]) and int(parts[1]) > 0
                        else MIDNIGHT_ANALYST.warning
                    )

            denominator = QLabel(f"覆蓋：{coverage}", card)
            denominator.setAccessibleName(f"{label}覆蓋數")
            denominator.setWordWrap(True)
            denominator.setTextFormat(Qt.TextFormat.PlainText)
            denominator.setStyleSheet(
                f"color: {cov_color}; font-size: 10.5px; font-weight: 600;"
            )

            inline_bar: QWidget | None = None
            if not is_missing:
                if "／" in displayed_value and any(k in label for k in ("上漲／下跌／平盤", "買超／賣超／持平")):
                    counts_raw = [p.strip() for p in displayed_value.split("／")]
                    if len(counts_raw) == 3 and all(p.isdigit() for p in counts_raw):
                        inline_bar = self._create_stacked_bar(
                            (
                                (int(counts_raw[0]), MIDNIGHT_ANALYST.market_up),
                                (int(counts_raw[1]), MIDNIGHT_ANALYST.market_down),
                                (int(counts_raw[2]), MIDNIGHT_ANALYST.market_flat),
                            ),
                            height=6,
                            parent=card,
                        )
                elif "比例" in label and displayed_value.endswith("%"):
                    try:
                        pct_num = max(0, min(100, round(float(displayed_value.rstrip("%").strip()))))
                        inline_bar = self._create_proportional_bar(
                            pct_num, 100, MIDNIGHT_ANALYST.accent, height=6, parent=card
                        )
                    except ValueError:
                        inline_bar = None

            widgets_to_add: list[QWidget] = [title, value]
            if unit_hint_label is not None:
                unit_hint_label.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.accent}; font-size: 12px; font-weight: 700;"
                )
                unit_hint_label.setToolTip(tooltip)
                widgets_to_add.append(unit_hint_label)
            if inline_bar is not None:
                widgets_to_add.append(inline_bar)
            widgets_to_add.append(denominator)
            for widget in widgets_to_add:
                widget.setToolTip(tooltip)
                card_layout.addWidget(widget)
            card.setToolTip(tooltip)
            if is_missing:
                card.setStyleSheet(
                    "QWidget#industryThemeMetricCard { "
                    f"background-color: {MIDNIGHT_ANALYST.surface_1}; "
                    f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
                    "border-radius: 5px; }"
                )
            else:
                card.setStyleSheet(
                    "QWidget#industryThemeMetricCard { "
                    f"background-color: {MIDNIGHT_ANALYST.surface_2}; "
                    f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
                    f"border-left: 3px solid {accent_color}; "
                    "border-radius: 5px; }"
                )
            self._metric_card_widgets.append(card)
            self.metrics_card_labels.append((title, value, denominator))
        self._arrange_metric_cards()
        self.metrics_cards_group.setVisible(bool(metrics))

    @staticmethod
    def _tier_accent_color(tier_text: str) -> str:
        clean = str(tier_text or "").strip()
        if "上游" in clean:
            return MIDNIGHT_ANALYST.accent
        if "中游" in clean:
            return MIDNIGHT_ANALYST.info
        if "下游" in clean:
            return MIDNIGHT_ANALYST.accent_warm
        if "核心" in clean:
            return MIDNIGHT_ANALYST.success
        return MIDNIGHT_ANALYST.text_secondary

    @staticmethod
    def _display_decimal(
        value, *, suffix: str = "", percentage: bool = False
    ) -> str:
        if value is None:
            return "未提供"
        format_spec = ".2%" if percentage else ",.2f"
        return format(value, format_spec) + suffix

    @staticmethod
    def _decimal_tooltip(value, *, suffix: str = "") -> str:
        return "未提供" if value is None else str(value) + suffix

    @staticmethod
    def _display_optional_int(value: int | None) -> str:
        return "未提供" if value is None else str(value)

    @staticmethod
    def _integer_tooltip(value: int | None) -> str:
        return "未提供" if value is None else str(value)

    @staticmethod
    def _mapping_text(mapping_row: object | None, field_name: str) -> str:
        if mapping_row is None:
            return "未提供"
        value = getattr(mapping_row, field_name, None)
        if value is None or not str(value).strip():
            return "未提供"
        return str(value).strip()

    @classmethod
    def _mapping_basis(cls, mapping_row: object | None) -> str:
        if mapping_row is None:
            return "未提供"
        parts = [
            cls._mapping_text(mapping_row, "assignment_method"),
            cls._mapping_text(mapping_row, "source_name"),
            cls._mapping_text(mapping_row, "source_tier"),
            cls._mapping_text(mapping_row, "evidence_note"),
        ]
        available = [part for part in parts if part != "未提供"]
        return "；".join(available) if available else "未提供"

    @staticmethod
    def _coverage(available: int, members: int) -> str:
        return f"{available} / {members} 位成員"

    @Slot(QTableWidgetItem)
    def _emit_selected_stock(self, item: QTableWidgetItem) -> None:
        if self._busy or self._closed or self._snapshot is None:
            return
        identifier_item = self.member_table.item(item.row(), 0)
        if identifier_item is None:
            return
        stock_id = identifier_item.text().strip()
        if len(stock_id) == 4 and stock_id.isascii() and stock_id.isdigit():
            self.stockSelected.emit(stock_id)

    def _render_empty(self, message: str) -> None:
        self.summary_label.setText(message)
        self.metrics_table.setRowCount(0)
        self._clear_metric_cards()
        self.member_table.setRowCount(0)
        self.member_table.clearSelection()
        self.member_table.setCurrentCell(-1, -1)
        self.member_page_status_label.setText("顯示 0 / 0 位成員")
        self.member_page_status_label.setAccessibleDescription(
            self.member_page_status_label.text()
        )
        self.member_page_previous_button.setEnabled(False)
        self.member_page_next_button.setEnabled(False)

    @Slot(bool)
    def _toggle_source_details(self, expanded: bool) -> None:
        self.summary_group.setVisible(expanded)
        self.source_details_button.setText(
            "收合來源與限制" if expanded else "顯示來源與限制"
        )

    def _update_controls(self) -> None:
        available = self._snapshot is not None and not self._closed
        lookup_available = available and not self._busy
        catalog_scanning = self._catalog_scan_worker is not None
        building = self._build_worker is not None
        if hasattr(self, "build_latest_snapshot_button"):
            self.build_latest_snapshot_button.setEnabled(
                self._build_latest_snapshot_callback is not None
                and self._catalog_root is not None
                and not self._closed
                and not self._busy
                and not building
            )
        if hasattr(self, "loading_bar"):
            self.loading_bar.setVisible((self._busy or catalog_scanning or building) and not self._closed)
        selected_theme = (
            0 < self.theme_filter.currentIndex() < len(self._theme_options)
            and self._theme_options[self.theme_filter.currentIndex()] is not None
        )
        self.version_picker_help_label.setVisible(
            not available and not self._closed and not self._busy
            and not catalog_scanning and bool(self._catalog_entries)
        )
        self.empty_version_status.setVisible(not available and not self._closed)
        show_empty_catalog_action = (
            not available
            and not self._closed
            and not self._busy
            and not catalog_scanning
            and not self._catalog_entries
        )
        self.empty_catalog_action_button.setVisible(show_empty_catalog_action)
        self.empty_catalog_action_button.setEnabled(show_empty_catalog_action)
        self._sync_version_loaded_badge()
        self.version_status_label.setVisible(available)
        for widget in (
            self.overview_toggle, self.filter_group, self.selected_theme_summary,
            self.theme_kpi_strip, self.theme_exploration_split, self.theme_snapshot_bottom_preview,
            self.chain_directory_button, self.source_details_button,
        ):
            widget.setVisible(available)
        self.overview_label.setVisible(available and self.overview_toggle.isChecked())
        for widget in (
            self.observations_group, self.comparison_toggle, self.return_tiles_toggle,
            self.turnover_treemap_toggle, self.ranking_group,
        ):
            widget.setVisible(available and selected_theme)
        self.latest_snapshot_button.setEnabled(
            self._catalog_root is not None and self._catalog_root.is_dir()
            and not self._busy and not self._closed and not catalog_scanning
        )
        self.choose_catalog_root_button.setEnabled(
            not self._busy and not self._closed and not catalog_scanning
        )
        self.catalog_version_combo.setEnabled(
            bool(self._catalog_entries) and not self._busy and not self._closed
            and not catalog_scanning
        )
        selected_catalog_version = self.catalog_version_combo.currentData(
            Qt.ItemDataRole.UserRole
        )
        self.open_snapshot_button.setEnabled(
            type(selected_catalog_version) is int
            and 0 <= selected_catalog_version < len(self._catalog_entries)
            and not self._busy and not self._closed and not catalog_scanning
        )
        self.refresh_catalog_button.setEnabled(
            self._catalog_root is not None and self._catalog_root.is_dir()
            and not self._busy and not self._closed and not catalog_scanning
        )
        if self._busy:
            empty_status = "正在讀取所選版本…"
        elif catalog_scanning:
            empty_status = "正在核驗版本庫清單，請稍候。"
        elif self._catalog_entries:
            empty_status = f"找到 {len(self._catalog_entries)} 個可選版本。"
        elif self._catalog_root is None:
            empty_status = "尚未設定題材版本庫。"
        elif not self._catalog_root.is_dir():
            empty_status = "目前設定的版本庫資料夾不存在。"
        else:
            empty_status = self.catalog_list_status_label.text() or "目前沒有可載入的題材版本。"
        last_status = self.status_label.text()
        if not self._busy and not catalog_scanning and any(
            marker in last_status for marker in ("失敗", "無法啟動", "已取消", "未宣稱最新", "沒有可讀")
        ):
            empty_status += "\n" + last_status
        self.empty_version_status.setText(empty_status)
        has_current_load = (
            self._worker is not None
            and self._worker_generation == self._generation
        )
        self.clear_research_button.setEnabled(
            not self._closed and (self._snapshot is not None or has_current_load)
        )
        self.source_details_button.setEnabled(available and not self._busy)
        self.ranking_type_combo.setEnabled(available and not self._busy)
        self.sorting_direction_combo.setEnabled(available and not self._busy)
        self.ranking_view_combo.setEnabled(available and not self._busy)
        self.ranking_cards_widget.setEnabled(available and not self._busy)
        self.ranking_table.setEnabled(available and not self._busy)
        self.chain_filter.setEnabled(available and not self._busy)
        self.theme_filter.setEnabled(available and not self._busy)
        self.metrics_table.setEnabled(available and not self._busy)
        self.metrics_detail_toggle.setEnabled(
            available and not self._busy and bool(self._metric_card_widgets)
        )
        self.member_view_combo.setEnabled(available and not self._busy)
        self.member_cards_widget.setEnabled(available and not self._busy)
        self.member_table.setEnabled(available and not self._busy)
        self.classification_explorer_toggle.setEnabled(
            available and not self._busy and selected_theme
        )
        self.classification_explorer_toggle.setVisible(selected_theme)
        self.theme_overlap_toggle.setEnabled(
            available and not self._busy and selected_theme
        )
        self.theme_overlap_toggle.setVisible(selected_theme)
        self.theme_detail_splitter.setVisible(selected_theme)
        member_page_count = (
            len(self._visible_member_stock_ids()) + self._MEMBER_PAGE_SIZE - 1
        ) // self._MEMBER_PAGE_SIZE
        self.member_page_previous_button.setEnabled(
            available and not self._busy and self._member_page_index > 0
        )
        self.member_page_next_button.setEnabled(
            available and not self._busy
            and self._member_page_index + 1 < member_page_count
        )
        self._update_classification_l1_filter_buttons()
        self._refresh_member_action()
        self.stock_lookup_input.setEnabled(lookup_available)
        self.stock_lookup_results.setEnabled(
            lookup_available and self.stock_lookup_results.count() > 1
        )
        self.stock_lookup_locate_button.setEnabled(
            lookup_available
            and self._stock_lookup_selection(
                self.stock_lookup_results.currentData(Qt.ItemDataRole.UserRole)
            )
            is not None
        )
        self._update_theme_search_controls()
        self._update_chain_directory_controls()
        self._update_return_tile_controls()
        self._update_turnover_treemap_controls()
        self._update_comparison_controls()
        self._sync_quality_boundary_badge()
        self._apply_focus_mode_visibility()
        if self._closed:
            self.stock_lookup_status_label.setText(
                "頁面已關閉；股票反查已停用。"
            )
        elif self._busy:
            self.stock_lookup_status_label.setText(
                "版本讀取中；舊搜尋結果已清除，反查暫停。"
            )
        elif self._snapshot is None:
            self.stock_lookup_status_label.setText(
                "尚未載入版本；請先選取本機研究版本。"
            )
        elif (
            not self.stock_lookup_input.text().strip()
            and self.stock_lookup_results.count() == 1
            and "讀取中" in self.stock_lookup_status_label.text()
        ):
            self.stock_lookup_status_label.setText(
                "已載入本機版本；代號需完整四碼，名稱可輸入片段。"
            )
