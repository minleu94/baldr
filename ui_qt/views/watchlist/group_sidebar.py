"""自選群組側欄的顯示與使用者動作。"""

from types import SimpleNamespace

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout

from ui_qt.theme import MIDNIGHT_ANALYST


def build_group_sidebar(select_group, create_group, delete_group):
    parts = SimpleNamespace()
    parts.group_sidebar = QFrame()
    parts.group_sidebar.setObjectName("watchlistGroupSidebar")
    parts.group_sidebar.setFixedWidth(176)
    parts.group_sidebar.setStyleSheet(
        f"QFrame#watchlistGroupSidebar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
    )
    layout = QVBoxLayout(parts.group_sidebar)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(6)
    title = QLabel("自選清單組別", parts.group_sidebar)
    title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; font-size: 9.5pt;")
    layout.addWidget(title)
    hint = QLabel("最多 5 組・純自選每組 50 檔", parts.group_sidebar)
    hint.setWordWrap(True)
    hint.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;")
    layout.addWidget(hint)
    parts.group_list_widget = QListWidget(parts.group_sidebar)
    parts.group_list_widget.setObjectName("watchlistGroupList")
    parts.group_list_widget.setAccessibleName("自選清單組別列表")
    parts.group_list_widget.setStyleSheet(
        f"QListWidget#watchlistGroupList::item:selected {{"
        f" color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.table_selected}; }}"
    )
    parts.group_list_widget.setMaximumHeight(180)
    parts.group_list_widget.currentRowChanged.connect(select_group)
    layout.addWidget(parts.group_list_widget)
    buttons = QHBoxLayout()
    buttons.setSpacing(4)
    parts.sidebar_add_group_btn = QPushButton("+ 新建", parts.group_sidebar)
    parts.sidebar_add_group_btn.setStyleSheet("padding: 3px 6px; min-height: 24px; font-size: 8.5pt;")
    parts.sidebar_add_group_btn.clicked.connect(create_group)
    buttons.addWidget(parts.sidebar_add_group_btn, 1)
    parts.sidebar_delete_group_btn = QPushButton("刪除", parts.group_sidebar)
    parts.sidebar_delete_group_btn.setStyleSheet("padding: 3px 6px; min-height: 24px; font-size: 8.5pt;")
    parts.sidebar_delete_group_btn.clicked.connect(delete_group)
    buttons.addWidget(parts.sidebar_delete_group_btn, 1)
    layout.addLayout(buttons)
    layout.addStretch(1)
    parts.group_sidebar.hide()
    return parts
