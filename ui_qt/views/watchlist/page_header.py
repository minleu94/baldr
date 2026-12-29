"""自選清單頁標題、說明抽屜與儲存狀態控制列。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolButton, QVBoxLayout

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.info_button import InfoButton


def build_watchlist_header(parent, main_layout, toggle_page_details_drawer, upgrade_watchlist_storage, format_research_workflow_path):
    parts = SimpleNamespace()
    # 標題列與說明抽屜
    title_layout = QHBoxLayout()
    title_layout.setSpacing(8)
    title = QLabel("自選與名單")
    parts.page_title = title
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
    parts.page_details_toggle_btn = QToolButton()
    parts.page_details_toggle_btn.setObjectName("watchlistPageDetailsToggle")
    parts.page_details_toggle_btn.setText("使用說明與路徑")
    parts.page_details_toggle_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    parts.page_details_toggle_btn.setArrowType(Qt.RightArrow)
    parts.page_details_toggle_btn.setProperty("variant", "ghost")
    parts.page_details_toggle_btn.setCheckable(True)
    parts.page_details_toggle_btn.setChecked(False)
    parts.page_details_toggle_btn.toggled.connect(toggle_page_details_drawer)
    parts.page_details_toggle_btn.hide()
    title_layout.addWidget(parts.page_details_toggle_btn)
    info_btn = InfoButton("watchlist", parent)
    title_layout.addWidget(info_btn)
    main_layout.addLayout(title_layout)

    parts.page_details_drawer = QFrame()
    parts.page_details_drawer.setObjectName("watchlistPageDetailsDrawer")
    parts.page_details_drawer.setStyleSheet(
        f"QFrame#watchlistPageDetailsDrawer {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; }}"
    )
    drawer_layout = QVBoxLayout(parts.page_details_drawer)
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
    parts.page_details_drawer.setVisible(False)
    main_layout.addWidget(parts.page_details_drawer)

    storage_row = parts._storage_status_layout = QHBoxLayout()
    storage_row.setSpacing(8)
    parts.storage_status_label = QLabel("觀察清單儲存狀態：讀取中…")
    parts.storage_status_label.setObjectName("watchlistStorageStatus")
    parts.storage_status_label.setProperty("role", "status")
    parts.storage_status_label.setWordWrap(True)
    storage_row.addWidget(parts.storage_status_label, 1)
    parts.upgrade_storage_btn = QPushButton("升級觀察清單儲存")
    parts.upgrade_storage_btn.setObjectName("watchlistUpgradeStorage")
    parts.upgrade_storage_btn.setProperty("variant", "secondary")
    parts.upgrade_storage_btn.setAccessibleName("升級觀察清單儲存")
    parts.upgrade_storage_btn.setToolTip(
        "只在你明確按下後，將原 JSON 複製並核對到獨立 SQLite，成功後切換儲存；原 JSON 保留。"
    )
    parts.upgrade_storage_btn.clicked.connect(upgrade_watchlist_storage)
    storage_row.addWidget(parts.upgrade_storage_btn)
    main_layout.addLayout(storage_row)
    return parts, drawer_layout
