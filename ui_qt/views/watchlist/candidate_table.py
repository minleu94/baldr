"""候選股票表格的唯讀外觀與基本互動。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QTableView
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.layout_helpers import ensure_visible_rows
from ui_qt.widgets.table_style import apply_financial_table_style


def build_candidate_table(show_context_menu):
    table = QTableView()
    apply_financial_table_style(table)
    table.setSelectionBehavior(QTableView.SelectRows)
    table.setSelectionMode(QAbstractItemView.ExtendedSelection)
    table.setSortingEnabled(True)
    table.setMinimumHeight(90)
    table.horizontalHeader().setStretchLastSection(True)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setFocusPolicy(Qt.StrongFocus)
    table.setTabKeyNavigation(True)
    table.setAlternatingRowColors(True)
    table.setAccessibleName("觀察候選池股票表")
    table.setAccessibleDescription(
        "唯讀候選池；可用方向鍵選列，選取後查看研究／等待狀態與來源詳情。"
    )
    table.verticalHeader().setDefaultSectionSize(28)
    table.verticalHeader().setMinimumSectionSize(28)
    ensure_visible_rows(table, 5)

    # 右鍵選單
    table.setContextMenuPolicy(Qt.CustomContextMenu)
    table.customContextMenuRequested.connect(show_context_menu)

    table.setMinimumHeight(210)
    table.setStyleSheet(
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
    return table
