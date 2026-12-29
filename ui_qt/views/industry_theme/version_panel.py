"""產業題材版本選擇區域的元件組裝。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.layout_helpers import create_more_actions_button
from ui_qt.widgets.theme_widgets import StatusBadge


def build_version_panel(parent, page_header, callbacks, can_build_latest):
    panel = SimpleNamespace()
    panel.version_group = QFrame(parent)
    panel.version_group.setObjectName("industryThemeVersionPicker")
    panel.version_group.setStyleSheet(
        f"QFrame#industryThemeVersionPicker {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
    )
    version_layout = QVBoxLayout(panel.version_group)
    version_layout.setContentsMargins(10, 6, 10, 6)
    version_layout.setSpacing(4)

    version_help_row = QHBoxLayout()
    version_help_row.setContentsMargins(0, 0, 0, 0)
    version_help_row.setSpacing(8)
    panel.version_picker_help_label = QLabel(
        "系統將自動載入最新核驗版本；亦可從下方選單切換歷史版本。"
    )
    panel.version_picker_help_label.setObjectName("industryThemeVersionPickerHelp")
    panel.version_picker_help_label.setWordWrap(True)
    panel.version_picker_help_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; border: none;")
    panel.version_picker_help_label.hide()
    panel.version_loaded_badge = StatusBadge("版本：未載入", "off")
    panel.version_loaded_badge.setObjectName("industryThemeVersionLoadedBadge")
    panel.version_loaded_badge.setSizePolicy(
        QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
    )
    page_header.actions_layout.addWidget(panel.version_loaded_badge)
    version_help_row.addWidget(panel.version_picker_help_label, 1)
    version_layout.addLayout(version_help_row)

    version_controls = QHBoxLayout()
    version_controls.setSpacing(6)
    panel.catalog_version_combo = QComboBox()
    panel.catalog_version_combo.setObjectName("industryThemeSavedVersionCombo")
    panel.catalog_version_combo.setAccessibleName("已驗證的題材研究版本")
    panel.catalog_version_combo.addItem("正在讀取已保存版本…", None)
    panel.catalog_version_combo.currentIndexChanged.connect(callbacks._update_controls)
    panel.catalog_version_combo.setMinimumWidth(0)
    panel.catalog_version_combo.setMinimumContentsLength(14)
    panel.catalog_version_combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    panel.catalog_version_combo.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
    )
    version_controls.addWidget(panel.catalog_version_combo, 1)
    panel.open_snapshot_button = QPushButton("載入所選版本")
    panel.open_snapshot_button.setObjectName("industryThemeOpenSnapshotButton")
    panel.open_snapshot_button.setAccessibleName("載入清單中所選題材版本")
    panel.open_snapshot_button.clicked.connect(callbacks._load_selected_catalog_version)
    version_controls.addWidget(panel.open_snapshot_button)

    panel.build_latest_snapshot_button = QPushButton("更新最新快照")
    panel.build_latest_snapshot_button.setObjectName("industryThemeBuildLatestButton")
    panel.build_latest_snapshot_button.setAccessibleName("依最新行情產生並載入題材快照")
    panel.build_latest_snapshot_button.setProperty("variant", "secondary")
    panel.build_latest_snapshot_button.setToolTip(
        "依目前資料庫最新行情重新產生並載入最新題材研究快照。"
    )
    panel.build_latest_snapshot_button.clicked.connect(callbacks.build_latest_snapshot)
    panel.build_latest_snapshot_button.setVisible(can_build_latest)
    version_controls.addWidget(panel.build_latest_snapshot_button)

    panel.latest_snapshot_button = QPushButton("載入最新可讀版本")
    panel.latest_snapshot_button.setObjectName("industryThemeLoadLatestButton")
    panel.latest_snapshot_button.setAccessibleName("載入最新可讀價量題材版本")
    panel.latest_snapshot_button.setToolTip(
        "依資料日與保存時間載入版本庫中最新且完整通過既有 reader 的 price-v1。"
    )
    panel.latest_snapshot_button.clicked.connect(callbacks.load_latest_snapshot)
    panel.version_more_button = create_more_actions_button(
        "展開或收合版本庫位置、載入最新可讀、更新清單、清除研究與核驗狀態",
        object_name="industryThemeVersionMoreButton",
        accessible_name="展開或收合題材版本更多操作",
        parent=panel.version_group,
    )
    version_controls.addWidget(panel.version_more_button)
    version_layout.addLayout(version_controls)

    panel.version_more_drawer = QWidget(panel.version_group)
    panel.version_more_drawer.setObjectName("industryThemeVersionMoreDrawer")
    drawer_layout = QVBoxLayout(panel.version_more_drawer)
    drawer_layout.setContentsMargins(0, 4, 0, 0)
    drawer_layout.setSpacing(4)

    version_actions = QHBoxLayout()
    version_actions.setSpacing(6)
    panel.latest_snapshot_button.setToolTip(
        "進階捷徑：跳過手動挑選，載入版本庫中資料日最新且通過既有 reader 的 price-v1。"
    )
    version_actions.addWidget(panel.latest_snapshot_button)
    panel.refresh_catalog_button = QPushButton("更新清單")
    panel.refresh_catalog_button.setObjectName("industryThemeRefreshCatalogButton")
    panel.refresh_catalog_button.setAccessibleName("重新掃描題材已保存版本")
    panel.refresh_catalog_button.clicked.connect(callbacks.refresh_catalog_versions)
    version_actions.addWidget(panel.refresh_catalog_button)

    panel.choose_catalog_root_button = QPushButton("更換版本庫位置…")
    panel.choose_catalog_root_button.setObjectName("industryThemeChooseCatalogRootButton")
    panel.choose_catalog_root_button.setAccessibleName("更換本機題材版本庫位置")
    panel.choose_catalog_root_button.setToolTip(
        "一般情況使用預設版本庫；只有版本檔存放在其他位置時才需要更換。"
    )
    panel.choose_catalog_root_button.clicked.connect(callbacks._choose_catalog_root)
    version_actions.addWidget(panel.choose_catalog_root_button)

    panel.clear_research_button = QPushButton("清除研究")
    panel.clear_research_button.setObjectName("industryThemeClearResearchButton")
    panel.clear_research_button.setAccessibleName("清除目前題材研究")
    panel.clear_research_button.setToolTip(
        "只清除此頁目前顯示版本並停止讀取；未保存草稿會在確認後清除，"
        "已保存筆記與來源檔案不會刪除。"
    )
    panel.clear_research_button.clicked.connect(callbacks.clear_research)
    version_actions.addWidget(panel.clear_research_button)
    version_actions.addStretch(1)
    drawer_layout.addLayout(version_actions)

    version_location = QHBoxLayout()
    version_location.setSpacing(6)
    version_location.addWidget(QLabel("版本庫"))
    panel.catalog_root_label = QLabel("尚未設定")
    panel.catalog_root_label.setObjectName("industryThemeCatalogRootPath")
    panel.catalog_root_label.setAccessibleName("題材版本庫位置")
    panel.catalog_root_label.setTextFormat(Qt.TextFormat.PlainText)
    panel.catalog_root_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    panel.catalog_root_label.setWordWrap(True)
    panel.catalog_root_label.setMinimumWidth(0)
    version_location.addWidget(panel.catalog_root_label, 1)
    drawer_layout.addLayout(version_location)

    panel.catalog_list_status_label = QLabel("版本清單尚未載入。")
    panel.catalog_list_status_label.setObjectName("industryThemeCatalogListStatus")
    panel.catalog_list_status_label.setAccessibleName("題材版本清單狀態")
    panel.catalog_list_status_label.setWordWrap(True)
    panel.catalog_list_status_label.setMinimumWidth(0)
    panel.catalog_list_status_label.setTextFormat(Qt.TextFormat.PlainText)
    panel.catalog_list_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
    drawer_layout.addWidget(panel.catalog_list_status_label)

    panel.status_label = QLabel("尚未載入題材研究版本。")
    panel.status_label.setObjectName("industryThemeStatusLabel")
    panel.status_label.setAccessibleName("題材研究版本讀取狀態")
    panel.status_label.setWordWrap(True)
    panel.status_label.setMinimumWidth(0)
    panel.status_label.setTextFormat(Qt.TextFormat.PlainText)
    panel.status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
    drawer_layout.addWidget(panel.status_label)

    panel.version_more_drawer.setVisible(False)
    panel.version_more_button.toggled.connect(panel.version_more_drawer.setVisible)
    version_layout.addWidget(panel.version_more_drawer)
    panel.empty_version_status = QLabel("尚未載入題材研究版本。")
    panel.empty_version_status.setObjectName("industryThemeEmptyVersionStatus")
    panel.empty_version_status.setAccessibleName("題材版本選擇狀態")
    panel.empty_version_status.setTextFormat(Qt.TextFormat.PlainText)
    panel.empty_version_status.setWordWrap(True)
    panel.empty_version_status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
    empty_catalog_row = QHBoxLayout()
    empty_catalog_row.setSpacing(8)
    empty_catalog_row.addWidget(panel.empty_version_status, 1)
    panel.empty_catalog_action_button = QPushButton("選擇題材版本庫資料夾…")
    panel.empty_catalog_action_button.setObjectName(
        "industryThemeEmptyCatalogChooseRoot"
    )
    panel.empty_catalog_action_button.setAccessibleName(
        "選擇題材版本庫資料夾並重新掃描"
    )
    panel.empty_catalog_action_button.setToolTip(
        "版本庫不存在或沒有可讀版本時，選擇存放已保存題材版本的資料夾。"
        "選取後仍須明選版本並按「載入所選版本」。"
    )
    panel.empty_catalog_action_button.clicked.connect(callbacks._choose_catalog_root)
    empty_catalog_row.addWidget(panel.empty_catalog_action_button, 0)
    version_layout.addLayout(empty_catalog_row)
    return panel
