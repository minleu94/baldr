"""已保存選股清單面板；資料操作由呼叫端負責。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGroupBox, QHBoxLayout, QLabel, QListWidget, QPushButton,
    QSizePolicy, QSplitter, QVBoxLayout, QWidget,
)

from ui_qt.widgets.layout_helpers import ensure_visible_rows


def build_saved_universe_panel(work_title_font, refresh_universe_list, preview_universe_stocks,
                               select_universe_stock, open_universe_stock_analysis,
                               load_universe_to_watchlist, create_universe, edit_universe,
                               delete_universe):
    parts = SimpleNamespace()
    universe_group = QGroupBox("已保存選股清單")
    parts.saved_codes_panel = universe_group
    universe_group.setObjectName("watchlistUniversePanel")
    universe_layout = QVBoxLayout(universe_group)
    universe_layout.setSpacing(8)
    universe_layout.setContentsMargins(12, 14, 12, 12)

    universe_hint = QLabel("選取清單查看股票；可載入回候選池或管理清單內容。")
    universe_hint.setProperty("role", "muted")
    universe_hint.setObjectName("watchlistUniverseHint")
    parts.universe_hint = universe_hint
    universe_layout.addWidget(universe_hint)

    list_header_layout = QHBoxLayout()
    list_header = QLabel("已保存清單")
    list_header.setFont(work_title_font)
    list_header_layout.addWidget(list_header)
    list_header_layout.addStretch()
    parts.refresh_universe_btn = QPushButton("刷新")
    parts.refresh_universe_btn.setProperty("variant", "ghost")
    parts.refresh_universe_btn.setMinimumHeight(30)
    parts.refresh_universe_btn.setMaximumWidth(72)
    parts.refresh_universe_btn.clicked.connect(refresh_universe_list)
    list_header_layout.addWidget(parts.refresh_universe_btn)
    universe_layout.addLayout(list_header_layout)

    parts.universe_state_label = QLabel("尚未載入保存清單。")
    parts.universe_state_label.setProperty("role", "status")
    parts.universe_state_label.setProperty("statusTone", "info")
    parts.universe_state_label.setWordWrap(True)
    universe_layout.addWidget(parts.universe_state_label)

    # 右側內部只分割「清單」與「預覽」，而不是再切一個候選池操作欄。
    management_splitter = QSplitter(Qt.Vertical)
    management_splitter.setObjectName("watchlistManagementSplitter")
    management_splitter.setChildrenCollapsible(False)
    parts.management_splitter = management_splitter
    parts.universe_splitter = management_splitter

    universe_list_section = QWidget()
    universe_list_section.setObjectName("watchlistUniverseListSection")
    universe_list_section_layout = QVBoxLayout(universe_list_section)
    universe_list_section_layout.setSpacing(6)
    universe_list_section_layout.setContentsMargins(0, 0, 0, 0)
    parts.universe_list = QListWidget()
    parts.universe_list.setObjectName("watchlistUniverseList")
    parts.universe_list.setUniformItemSizes(True)
    parts.universe_list.setFocusPolicy(Qt.StrongFocus)
    parts.universe_list.setAccessibleName("已保存選股清單")
    parts.universe_list.setAccessibleDescription(
        "可用方向鍵選取保存清單；下方預覽只讀取既有清單內容。"
    )
    parts.universe_list.setMinimumHeight(100)
    parts.universe_list.setWordWrap(True)
    parts.universe_list.setUniformItemSizes(False)
    ensure_visible_rows(parts.universe_list, 5)
    universe_list_section_layout.addWidget(parts.universe_list)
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
    parts.universe_preview_status = QLabel("請先選取已保存的代碼清單，以預覽其中個股。")
    parts.universe_preview_status.setWordWrap(True)
    universe_preview_section_layout.addWidget(parts.universe_preview_status)
    parts.universe_stock_list = QListWidget()
    parts.universe_stock_list.setObjectName("watchlistUniverseStockList")
    parts.universe_stock_list.setUniformItemSizes(True)
    parts.universe_stock_list.setFocusPolicy(Qt.StrongFocus)
    parts.universe_stock_list.setAccessibleName("已保存清單個股預覽")
    parts.universe_stock_list.setAccessibleDescription(
        "按一下或用方向鍵選取，在清單上方查看行情摘要；雙擊開啟個股研究。"
    )
    parts.universe_stock_list.setMinimumHeight(100)
    parts.universe_stock_list.setWordWrap(True)
    parts.universe_stock_list.setUniformItemSizes(False)
    ensure_visible_rows(parts.universe_stock_list, 5)
    universe_preview_section_layout.addWidget(parts.universe_stock_list)
    management_splitter.addWidget(universe_preview_section)
    management_splitter.setStretchFactor(0, 2)
    management_splitter.setStretchFactor(1, 3)
    management_splitter.setSizes([220, 300])
    universe_layout.addWidget(management_splitter, stretch=1)

    parts.universe_list.itemSelectionChanged.connect(preview_universe_stocks)
    parts.universe_stock_list.currentItemChanged.connect(select_universe_stock)
    parts.universe_stock_list.itemDoubleClicked.connect(open_universe_stock_analysis)

    # 右側底部是同一組清單動作，採兩列緊湊排列以避免在 1280x720 裁切按鈕。
    universe_action_vbox = QVBoxLayout()
    universe_action_vbox.setSpacing(6)
    parts.load_to_watchlist_btn = QPushButton("載入到候選池")
    parts.load_to_watchlist_btn.setProperty("variant", "secondary")
    parts.load_to_watchlist_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    parts.load_to_watchlist_btn.clicked.connect(load_universe_to_watchlist)
    universe_action_vbox.addWidget(parts.load_to_watchlist_btn)

    universe_crud_layout = QHBoxLayout()
    universe_crud_layout.setSpacing(6)
    parts.create_universe_btn = QPushButton("新增")
    parts.create_universe_btn.setProperty("variant", "secondary")
    parts.create_universe_btn.clicked.connect(create_universe)
    universe_crud_layout.addWidget(parts.create_universe_btn)

    parts.edit_universe_btn = QPushButton("編輯")
    parts.edit_universe_btn.setProperty("variant", "secondary")
    parts.edit_universe_btn.clicked.connect(edit_universe)
    universe_crud_layout.addWidget(parts.edit_universe_btn)

    parts.delete_universe_btn = QPushButton("刪除")
    parts.delete_universe_btn.setProperty("variant", "danger")
    parts.delete_universe_btn.clicked.connect(delete_universe)
    universe_crud_layout.addWidget(parts.delete_universe_btn)
    universe_action_vbox.addLayout(universe_crud_layout)
    universe_layout.addLayout(universe_action_vbox)

    return parts, universe_group, universe_layout
