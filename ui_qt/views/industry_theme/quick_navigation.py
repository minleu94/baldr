"""產業題材頁面區塊元件組裝。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget)
from ui_qt.theme import MIDNIGHT_ANALYST


def build_quick_navigation(parent, callbacks):
    panel = SimpleNamespace()
    panel.section_quick_nav_bar = QFrame(parent)
    panel.section_quick_nav_bar.setObjectName("industryThemeSectionQuickNav")
    panel.section_quick_nav_bar.setStyleSheet(
        f"QFrame#industryThemeSectionQuickNav {{ background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
    )
    quick_nav_outer = QVBoxLayout(panel.section_quick_nav_bar)
    quick_nav_outer.setContentsMargins(10, 6, 10, 6)
    quick_nav_outer.setSpacing(6)

    quick_nav_layout = QHBoxLayout()
    quick_nav_layout.setContentsMargins(0, 0, 0, 0)
    quick_nav_layout.setSpacing(6)
    panel.quick_nav_browse_button = QPushButton("盤面熱力", panel.section_quick_nav_bar)
    panel.quick_nav_browse_button.setObjectName("industryThemeQuickNavBrowse")
    panel.quick_nav_browse_button.clicked.connect(
        lambda: callbacks._on_quick_nav_clicked("radar")
    )
    panel.quick_nav_members_button = QPushButton("題材深挖", panel.section_quick_nav_bar)
    panel.quick_nav_members_button.setObjectName("industryThemeQuickNavMembers")
    panel.quick_nav_members_button.clicked.connect(
        lambda: callbacks._on_quick_nav_clicked("detail")
    )
    panel.quick_nav_ranking_button = QPushButton("輪動與排行", panel.section_quick_nav_bar)
    panel.quick_nav_ranking_button.setObjectName("industryThemeQuickNavRanking")
    panel.quick_nav_ranking_button.clicked.connect(
        lambda: callbacks._on_quick_nav_clicked("rotation")
    )
    panel.quick_nav_audit_button = QPushButton("比較與稽核", panel.section_quick_nav_bar)
    panel.quick_nav_audit_button.setObjectName("industryThemeQuickNavAudit")
    panel.quick_nav_audit_button.clicked.connect(
        lambda: callbacks._on_quick_nav_clicked("audit")
    )
    panel._quick_nav_group = QButtonGroup(panel.section_quick_nav_bar)
    panel._quick_nav_group.setExclusive(True)
    panel._focus_nav_buttons: dict[str, QPushButton] = {
        "radar": panel.quick_nav_browse_button,
        "detail": panel.quick_nav_members_button,
        "rotation": panel.quick_nav_ranking_button,
        "audit": panel.quick_nav_audit_button,
    }
    for btn in (
        panel.quick_nav_browse_button,
        panel.quick_nav_members_button,
        panel.quick_nav_ranking_button,
        panel.quick_nav_audit_button,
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
        panel._quick_nav_group.addButton(btn)
    panel.quick_nav_browse_button.setChecked(True)
    quick_nav_layout.addWidget(panel.quick_nav_browse_button)
    quick_nav_layout.addWidget(panel.quick_nav_members_button)
    quick_nav_layout.addWidget(panel.quick_nav_ranking_button)
    quick_nav_layout.addWidget(panel.quick_nav_audit_button)
    quick_nav_layout.addStretch(1)

    # 常駐單一萬用反查框（搜題材關鍵字或 4 碼股票代號反查所屬題材）
    panel.unified_search_input = QLineEdit(panel.section_quick_nav_bar)
    panel.unified_search_input.setObjectName("industryThemeUnifiedSearch")
    panel.unified_search_input.setAccessibleName("統一搜尋題材或輸入股票代號反查所屬題材")
    panel.unified_search_input.setPlaceholderText("搜題材或 4 碼股號反查…")
    panel.unified_search_input.setClearButtonEnabled(True)
    panel.unified_search_input.setMinimumWidth(0)
    panel.unified_search_input.setMaximumWidth(260)
    panel.unified_search_input.setStyleSheet(
        f"QLineEdit {{ padding: 4px 9px; border-radius: 6px; font-size: 11.5px; "
        f"background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"color: {MIDNIGHT_ANALYST.text_primary}; }}"
        f"QLineEdit:focus {{ border-color: {MIDNIGHT_ANALYST.accent}; }}"
    )
    panel.unified_search_input.textChanged.connect(callbacks._on_unified_search_changed)
    quick_nav_layout.addWidget(panel.unified_search_input)

    # 精簡資料品質與研究邊界徽章（取代散落多處的重複警語）
    panel.quality_boundary_badge = QLabel("未載入版本｜非 PIT 研究", panel.section_quick_nav_bar)
    panel.quality_boundary_badge.setObjectName("industryThemeQualityBoundaryBadge")
    panel.quality_boundary_badge.setToolTip(
        "本機目前研究版本；不代表官方來源接受或歷史 PIT。缺值不補零，排行僅納完整覆蓋題材。"
    )
    panel.quality_boundary_badge.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 10px; "
        "padding: 3px 9px; font-size: 11px; font-weight: 600;"
    )
    quick_nav_layout.addWidget(panel.quality_boundary_badge)
    quick_nav_outer.addLayout(quick_nav_layout)

    # 萬用反查即時匹配結果膠囊列（有輸入時自動展開，點擊直達題材／成員）
    panel.unified_search_results_bar = QWidget(panel.section_quick_nav_bar)
    panel.unified_search_results_bar.setObjectName("industryThemeUnifiedSearchResults")
    panel.unified_search_results_layout = QHBoxLayout(panel.unified_search_results_bar)
    panel.unified_search_results_layout.setContentsMargins(0, 0, 0, 0)
    panel.unified_search_results_layout.setSpacing(6)
    panel.unified_search_results_bar.hide()
    quick_nav_outer.addWidget(panel.unified_search_results_bar)
    panel._unified_search_buttons: list[QPushButton] = []

    panel.quick_nav_layout = quick_nav_layout
    return panel
