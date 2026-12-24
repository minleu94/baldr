from pathlib import Path

from PySide6.QtGui import QColor, QPalette

from .tokens import MIDNIGHT_ANALYST, ThemeTokens


def build_dark_palette(tokens: ThemeTokens = MIDNIGHT_ANALYST) -> QPalette:
    """建立 Midnight Analyst 深色基礎 Palette，搭配 QWidget 透明底避免子元件滲出黑塊。"""
    palette = QPalette()
    app_bg = QColor(tokens.app_bg)
    surface_1 = QColor(tokens.surface_1)
    surface_2 = QColor(tokens.surface_2)
    text_primary = QColor(tokens.text_primary)
    text_muted = QColor(tokens.text_muted)
    accent = QColor(tokens.accent)
    palette.setColor(QPalette.ColorRole.Window, app_bg)
    palette.setColor(QPalette.ColorRole.WindowText, text_primary)
    palette.setColor(QPalette.ColorRole.Base, surface_1)
    palette.setColor(QPalette.ColorRole.AlternateBase, surface_2)
    palette.setColor(QPalette.ColorRole.ToolTipBase, surface_1)
    palette.setColor(QPalette.ColorRole.ToolTipText, text_primary)
    palette.setColor(QPalette.ColorRole.Text, text_primary)
    palette.setColor(QPalette.ColorRole.Button, surface_2)
    palette.setColor(QPalette.ColorRole.ButtonText, text_primary)
    palette.setColor(QPalette.ColorRole.Highlight, accent)
    palette.setColor(QPalette.ColorRole.HighlightedText, app_bg)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, text_muted)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, text_muted)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, text_muted)
    return palette


def build_global_stylesheet(tokens: ThemeTokens = MIDNIGHT_ANALYST) -> str:
    icons_dir = Path(__file__).resolve().parent / "icons"
    arrow_down = (icons_dir / "arrow_down.svg").as_posix()
    arrow_up = (icons_dir / "arrow_up.svg").as_posix()
    # 系統任務／狀態語意色須與台股紅漲綠跌明確區隔，並避免刺眼螢光洋紅（#e879f9）外框
    status_error = (
        "#b794f4" if tokens.status_error.lower() == "#e879f9" else tokens.status_error
    )
    status_error_bg = (
        "#1b182c" if tokens.status_error.lower() == "#e879f9" else tokens.status_error_bg
    )
    status_error_border = (
        "#635094" if tokens.status_error.lower() == "#e879f9" else status_error
    )
    danger_color = "#c94f46" if tokens.danger.lower() == "#f05b5b" else tokens.danger
    danger_hover = "#d96158"
    return f"""
    QWidget {{
        color: {tokens.text_primary};
        font-family: {tokens.font_family};
        font-size: 10pt;
    }}
    QMainWindow, QDialog, QMessageBox, QStatusBar {{
        background-color: {tokens.app_bg};
    }}
    QStatusBar::item {{
        border: none;
        background: transparent;
    }}
    QMenu {{
        background: {tokens.surface_1};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        padding: 4px;
    }}
    QMenu::item {{
        padding: 5px 14px;
        border-radius: {tokens.radius_sm}px;
    }}
    QMenu::item:selected {{
        background: {tokens.table_selected};
        color: {tokens.text_primary};
    }}
    QLabel, QCheckBox, QRadioButton {{
        background: transparent;
    }}
    QLabel[role="page-title"] {{
        color: {tokens.text_primary};
        font-size: {tokens.font_size_page_title}pt;
        font-weight: 700;
        padding-bottom: 5px;
        border-bottom: 2px solid {tokens.accent};
    }}
    QLabel[role="section-title"] {{
        color: {tokens.text_primary};
        font-size: {tokens.font_size_section_title}pt;
        font-weight: 700;
    }}
    QLabel[role="kpi-value"] {{
        color: {tokens.text_primary};
        font-size: {tokens.font_size_kpi}pt;
        font-weight: 700;
        font-family: {tokens.mono_family};
    }}
    QLabel[role="caption"] {{
        color: {tokens.text_secondary};
        font-size: {tokens.font_size_caption}pt;
    }}
    QToolTip {{
        background: {tokens.surface_1};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        padding: 6px 8px;
        border-radius: {tokens.radius_badge}px;
    }}
    QDialog {{
        background: {tokens.app_bg};
        color: {tokens.text_primary};
    }}
    QDialogButtonBox {{
        dialogbuttonbox-buttons-have-icons: 0;
    }}
    QTabWidget::pane {{
        border: 1px solid {tokens.border_subtle};
        background: {tokens.surface_1};
        border-radius: {tokens.radius_panel}px;
    }}
    QTabBar::tab {{
        background: transparent;
        color: {tokens.text_secondary};
        padding: 6px 12px;
        border: none;
        border-bottom: 2px solid transparent;
        min-height: 24px;
    }}
    QTabBar::tab:hover {{
        background: {tokens.surface_2};
        color: {tokens.text_primary};
    }}
    QTabBar::tab:selected {{
        background: {tokens.table_selected};
        color: {tokens.accent};
        border-bottom: 2px solid {tokens.accent};
        font-weight: 700;
    }}
    QPushButton {{
        background: {tokens.surface_3};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        /* Qt adds vertical padding and both borders to the content minimum. */
        padding: 4px 12px;
        min-height: {max(0, tokens.control_height - 10)}px;
    }}
    QPushButton[density="compact"] {{
        padding: 3px 8px;
        min-height: {max(0, tokens.control_height_compact - 8)}px;
        font-size: {tokens.font_size_caption}pt;
    }}
    QPushButton:hover {{
        border-color: {tokens.accent};
        background: {tokens.surface_2};
    }}
    QPushButton:pressed {{
        background: {tokens.app_bg};
        border-color: {tokens.accent_hover};
    }}
    QPushButton:focus {{
        border-color: {tokens.focus_ring};
    }}
    QPushButton[sectionChoice="true"] {{
        background: transparent;
        color: {tokens.text_secondary};
        border: none;
        border-bottom: 2px solid transparent;
        border-radius: 0;
        padding: 5px 14px;
    }}
    QPushButton[sectionChoice="true"]:checked, QPushButton[sectionChoice="true"]:focus {{
        color: {tokens.accent};
        border-bottom: 2px solid {tokens.accent};
        font-weight: 700;
    }}
    QPushButton#pageFinder {{
        background: {tokens.table_selected};
        color: {tokens.accent};
        border: 1px solid {tokens.border};
        padding: 5px 12px;
    }}
    QPushButton#pageFinder:hover, QPushButton#pageFinder:focus {{
        border-color: {tokens.accent};
    }}
    QListWidget#pageFinderChoices::item {{
        padding: 9px 12px;
        border-bottom: 1px solid {tokens.border_subtle};
    }}
    QListWidget#pageFinderChoices::item:selected {{
        color: {tokens.accent};
        background: {tokens.table_selected};
    }}
    QPushButton:disabled {{
        color: {tokens.disabled_fg};
        background: {tokens.disabled_bg};
    }}
    QPushButton[variant="primary"] {{
        background: {tokens.accent};
        color: {tokens.app_bg};
        border-color: {tokens.accent};
        font-weight: 700;
    }}
    QPushButton[variant="primary"]:hover {{
        background: {tokens.accent_hover};
        border-color: {tokens.accent_hover};
    }}
    QPushButton[variant="primary"]:disabled,
    QPushButton[variant="secondary"]:disabled,
    QPushButton[variant="success"]:disabled,
    QPushButton[variant="warning"]:disabled,
    QPushButton[variant="danger"]:disabled,
    QPushButton[variant="ghost"]:disabled {{
        background: {tokens.surface_1};
        color: {tokens.text_muted};
        border-color: {tokens.border_subtle};
        font-weight: 400;
    }}
    QPushButton[variant="secondary"] {{
        background: {tokens.surface_2};
        color: {tokens.text_primary};
        border-color: {tokens.border};
    }}
    QPushButton[variant="secondary"]:hover {{
        background: {tokens.surface_3};
        border-color: {tokens.accent};
    }}
    QPushButton[variant="success"] {{
        background: {tokens.status_success};
        color: {tokens.app_bg};
        border-color: {tokens.status_success};
        font-weight: 700;
    }}
    QPushButton[variant="success"]:hover {{
        background: #5eead4;
        border-color: #5eead4;
    }}
    QPushButton[variant="warning"] {{
        background: {tokens.warning};
        color: {tokens.app_bg};
        border-color: {tokens.warning};
        font-weight: 700;
    }}
    QPushButton[variant="warning"]:hover {{
        background: #ffd27a;
        border-color: #ffd27a;
    }}
    QPushButton[variant="danger"] {{
        background: {danger_color};
        color: {tokens.text_primary};
        border-color: {danger_color};
        font-weight: 700;
    }}
    QPushButton[variant="danger"]:hover {{
        background: {danger_hover};
        border-color: {danger_hover};
    }}
    QPushButton[variant="ghost"] {{
        background: transparent;
        color: {tokens.text_secondary};
        border-color: {tokens.border_subtle};
    }}
    QPushButton[variant="ghost"]:hover {{
        background: {tokens.surface_2};
        color: {tokens.text_primary};
        border-color: {tokens.accent};
    }}
    QToolButton {{
        background: {tokens.surface_2};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        padding: 5px 10px;
    }}
    QToolButton:hover {{
        border-color: {tokens.accent};
        background: {tokens.surface_3};
    }}
    QToolButton:checked {{
        background: {tokens.surface_3};
        border-color: {tokens.accent};
        color: {tokens.text_primary};
        font-weight: 600;
    }}
    QToolButton:focus {{
        border-color: {tokens.accent_hover};
    }}
    QToolButton:disabled {{
        color: {tokens.text_muted};
        background: {tokens.surface_1};
        border-color: {tokens.border_subtle};
    }}
    QGroupBox {{
        background: {tokens.surface_1};
        border: 1px solid {tokens.border_subtle};
        border-radius: {tokens.radius_panel}px;
        margin-top: 10px;
        padding: 12px 10px 10px 10px;
        font-weight: 700;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 6px;
        background: {tokens.surface_1};
        color: {tokens.text_secondary};
        border: none;
        font-size: 9.5pt;
        font-weight: 700;
    }}
    QGroupBox[sectionTone="info"] {{
        border-color: {tokens.accent};
    }}
    QGroupBox[sectionTone="info"]::title {{
        color: {tokens.accent_hover};
    }}
    QGroupBox[sectionTone="warning"] {{
        border-color: {tokens.warning};
    }}
    QGroupBox[sectionTone="warning"]::title {{
        color: {tokens.warning};
    }}
    QGroupBox[sectionTone="danger"] {{
        border-color: {danger_color};
    }}
    QGroupBox[sectionTone="danger"]::title {{
        color: {danger_hover};
    }}
    QLabel[role="muted"] {{
        color: {tokens.text_secondary};
    }}
    QLabel[role="summary"] {{
        background: {tokens.surface_1};
        color: {tokens.text_secondary};
        border: 1px solid {tokens.border_subtle};
        border-radius: {tokens.radius_sm}px;
        padding: 4px 8px;
    }}
    QLabel[role="hint"] {{
        background: {tokens.surface_2};
        color: {tokens.warning};
        border: 1px solid {tokens.warning};
        border-radius: {tokens.radius_panel}px;
        padding: 4px 8px;
    }}
    QLabel[role="status"] {{
        background: {tokens.surface_1};
        color: {tokens.text_secondary};
        border: 1px solid {tokens.border_subtle};
        border-radius: {tokens.radius_sm}px;
        padding: 4px 8px;
    }}
    QLabel[statusTone="neutral"] {{
        color: {tokens.text_secondary};
        border-color: {tokens.border};
    }}
    QLabel[statusTone="info"] {{
        color: {tokens.status_info};
        border-color: {tokens.status_info};
    }}
    QLabel[statusTone="success"] {{
        color: {tokens.status_success};
        border-color: {tokens.status_success};
    }}
    QLabel[statusTone="warning"] {{
        color: {tokens.status_warning};
        border-color: {tokens.status_warning};
    }}
    QLabel[statusTone="error"] {{
        color: {tokens.status_error};
        border-color: {tokens.status_error};
    }}
    QLabel#baldrStatusBadge {{
        background: {tokens.status_neutral_bg};
        color: {tokens.text_secondary};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_badge}px;
        padding: 2px 8px;
        font-size: {tokens.font_size_caption}pt;
        font-weight: 700;
    }}
    QLabel#baldrStatusBadge[statusTone="neutral"] {{
        background: {tokens.surface_2};
        color: {tokens.text_secondary};
        border-color: {tokens.border};
    }}
    QLabel#baldrStatusBadge[statusTone="info"] {{
        background: {tokens.status_info_bg};
        color: {tokens.status_info};
        border-color: {tokens.status_info};
    }}
    QLabel#baldrStatusBadge[statusTone="success"] {{
        background: {tokens.status_success_bg};
        color: {tokens.status_success};
        border-color: {tokens.status_success};
    }}
    QLabel#baldrStatusBadge[statusTone="warning"] {{
        background: {tokens.status_warning_bg};
        color: {tokens.status_warning};
        border-color: {tokens.status_warning};
    }}
    QLabel#baldrStatusBadge[statusTone="error"] {{
        background: {status_error_bg};
        color: {status_error};
        border-color: {status_error_border};
    }}
    QFrame#baldrContextBanner {{
        background: {tokens.surface_1};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_badge}px;
    }}
    QFrame#baldrContextBanner[statusTone="info"] {{
        border-color: {tokens.status_info};
    }}
    QFrame#baldrContextBanner[statusTone="success"] {{
        border-color: {tokens.status_success};
    }}
    QFrame#baldrContextBanner[statusTone="warning"] {{
        border-color: {tokens.status_warning};
    }}
    QFrame#baldrContextBanner[statusTone="error"] {{
        background: {status_error_bg};
        border-color: {status_error_border};
    }}
    QFrame[cardTone="default"] {{
        background: {tokens.surface_2};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
    }}
    QFrame[cardTone="accent"] {{
        background: {tokens.surface_2};
        border: 1px solid {tokens.accent};
        border-radius: {tokens.radius_panel}px;
    }}
    QFrame[cardTone="info"] {{
        background: {tokens.status_info_bg};
        border: 1px solid {tokens.status_info};
        border-radius: {tokens.radius_panel}px;
    }}
    QFrame[cardTone="warning"] {{
        background: {tokens.status_warning_bg};
        border: 1px solid {tokens.status_warning};
        border-radius: {tokens.radius_panel}px;
    }}
    QFrame[cardTone="error"] {{
        background: {status_error_bg};
        border: 1px solid {status_error_border};
        border-radius: {tokens.radius_panel}px;
    }}
    QTextEdit[role="code"] {{
        background: {tokens.app_bg};
        color: {tokens.accent_hover};
        border: 1px solid {tokens.border_subtle};
        border-radius: {tokens.radius_panel}px;
        font-family: {tokens.mono_family};
        font-size: 9pt;
    }}
    QListWidget#updateNavigation {{
        background: {tokens.surface_1};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        padding: 4px;
    }}
    QListWidget#updateNavigation::item {{
        min-height: 22px;
        padding: 7px 9px;
        border-radius: {tokens.radius_badge}px;
        color: {tokens.text_secondary};
    }}
    QListWidget#updateNavigation::item:hover {{
        background: {tokens.surface_3};
        color: {tokens.text_primary};
    }}
    QListWidget#updateNavigation::item:selected {{
        background: {tokens.table_selected};
        color: {tokens.text_primary};
        border-left: 3px solid {tokens.accent};
        font-weight: 700;
    }}
    QPushButton#clearUpdateLog {{
        min-height: 21px;
        padding: 2px 5px;
        font-size: 9pt;
    }}
    QFrame#CardFrame {{
        background: {tokens.surface_2};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
    }}
    QFrame#CardFrame:hover {{
        background: {tokens.surface_3};
        border-color: {tokens.accent};
    }}
    QGroupBox#watchlistCandidatePanel {{
        border-color: {tokens.border_subtle};
    }}
    QGroupBox#watchlistCandidatePanel::title {{
        color: {tokens.text_primary};
        border: none;
    }}
    QGroupBox#watchlistUniversePanel {{
        border-color: {tokens.border};
    }}
    QGroupBox#watchlistOpsGroup,
    QGroupBox#watchlistNextActions {{
        background: transparent;
        border: 0;
        margin-top: 12px;
        padding: 6px 0 0 0;
    }}
    QGroupBox#watchlistOpsGroup::title,
    QGroupBox#watchlistNextActions::title {{
        background: transparent;
        color: {tokens.text_secondary};
        border: 0;
        left: 0px;
        padding: 0px 2px;
    }}
    QGroupBox#watchlistResearchSummary {{
        background: {tokens.surface_2};
        border-color: {tokens.border_subtle};
        margin-top: 8px;
        padding: 10px 8px 8px 8px;
    }}
    QGroupBox#watchlistResearchSummary::title {{
        background: {tokens.surface_2};
        color: {tokens.text_secondary};
        border-color: {tokens.border_subtle};
    }}
    QLabel#watchlistPageHint,
    QLabel#watchlistCandidateHint,
    QLabel#watchlistUniverseHint {{
        color: {tokens.text_secondary};
    }}
    QLabel#watchlistStats {{
        min-height: 22px;
        padding: 3px 8px;
    }}
    QLabel#watchlistStatus {{
        min-height: 22px;
        padding: 3px 8px;
    }}
    QTextEdit#watchlistAnalysisText {{
        background: {tokens.app_bg};
        border-color: {tokens.border_subtle};
    }}
    QSplitter#watchlistManagementSplitter::handle {{
        background: {tokens.border};
    }}
    QTableView {{
        background: {tokens.surface_1};
        background-color: {tokens.surface_1};
        alternate-background-color: {tokens.surface_2};
        color: {tokens.text_primary};
        gridline-color: {tokens.border_subtle};
        selection-background-color: {tokens.table_selected};
        selection-color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        font-family: {tokens.font_family};
    }}
    QTableView::viewport {{
        background: {tokens.surface_1};
    }}
    QTableView::item {{
        padding: 5px 8px;
        border: 0;
    }}
    QTableView::item:hover {{
        background: {tokens.table_hover};
    }}
    QTableView::item:selected,
    QTableView::item:selected:!active {{
        background: {tokens.table_selected};
        color: {tokens.text_primary};
    }}
    QTableCornerButton::section {{
        background: {tokens.surface_2};
        border: 0;
        border-right: 1px solid {tokens.border};
        border-bottom: 1px solid {tokens.border};
    }}
    QHeaderView::section {{
        background: #152333;
        color: {tokens.text_secondary};
        padding: 6px 7px;
        border: 0;
        border-right: none;
        border-bottom: 1px solid {tokens.border};
        font-weight: 700;
    }}
    QHeaderView {{
        background: {tokens.surface_1};
    }}
    QListWidget {{
        background: {tokens.surface_1};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        alternate-background-color: {tokens.surface_2};
    }}
    QListWidget::item {{
        padding: 6px 8px;
    }}
    QListWidget::item:selected {{
        background: {tokens.table_selected};
    }}
    QTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{
        background: {tokens.surface_2};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        padding: 5px 7px;
        selection-background-color: {tokens.surface_3};
        selection-color: {tokens.text_primary};
    }}
    QTextEdit::viewport {{
        background: {tokens.surface_2};
    }}
    QTextEdit:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {{
        border-color: {tokens.focus_ring};
    }}
    QTextEdit:disabled, QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateEdit:disabled {{
        background: {tokens.disabled_bg};
        color: {tokens.disabled_fg};
        border-color: {tokens.border_subtle};
    }}
    QLineEdit[density="compact"], QComboBox[density="compact"], QSpinBox[density="compact"], QDoubleSpinBox[density="compact"], QDateEdit[density="compact"] {{
        min-height: {tokens.control_height_compact}px;
        padding: 2px 6px;
        font-size: {tokens.font_size_caption}pt;
    }}
    QComboBox::drop-down, QDateEdit::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: top right;
        border: 0;
        border-left: 1px solid {tokens.border_subtle};
        width: 24px;
        background: transparent;
    }}
    QDateEdit::drop-down {{
        subcontrol-origin: border;
        border-left: 1px solid {tokens.border};
        background: {tokens.surface_3};
        border-top-right-radius: {tokens.radius_panel}px;
        border-bottom-right-radius: {tokens.radius_panel}px;
    }}
    QDateEdit::drop-down:hover {{
        background: {tokens.table_hover};
    }}
    QComboBox::down-arrow {{
        image: url("{arrow_down}");
        width: 12px;
        height: 12px;
    }}
    QSpinBox, QDoubleSpinBox, QDateEdit {{
        padding-right: 24px;
    }}
    QSpinBox[density="compact"], QDoubleSpinBox[density="compact"], QDateEdit[density="compact"] {{
        padding-right: 24px;
    }}
    QSpinBox::up-button, QDoubleSpinBox::up-button, QDateEdit::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 20px;
        border-left: 1px solid {tokens.border};
        border-bottom: 1px solid {tokens.border};
        background: {tokens.surface_3};
        border-top-right-radius: {tokens.radius_panel}px;
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button, QDateEdit::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 20px;
        border-left: 1px solid {tokens.border};
        background: {tokens.surface_3};
        border-bottom-right-radius: {tokens.radius_panel}px;
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QDateEdit::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover, QDateEdit::down-button:hover {{
        background: {tokens.table_hover};
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QDateEdit::up-arrow {{
        image: url("{arrow_up}");
        width: 10px;
        height: 10px;
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QDateEdit::down-arrow {{
        image: url("{arrow_down}");
        width: 10px;
        height: 10px;
    }}
    QLineEdit#sqliteInspectorBrokerBranchInput {{
        padding: 0 5px;
        border: 0;
        border-radius: 0;
        background: transparent;
    }}
    QComboBox QAbstractItemView {{
        background: {tokens.surface_1};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        selection-background-color: {tokens.surface_3};
    }}
    QScrollArea {{
        border: 0;
        background: transparent;
    }}
    QScrollArea::viewport {{
        background: transparent;
    }}
    QScrollArea QWidget {{
        background: transparent;
    }}
    QListWidget::viewport, QTreeView::viewport {{
        background: {tokens.surface_1};
    }}
    QSplitter::handle {{
        background: {tokens.border_subtle};
    }}
    QSplitter::handle:hover {{
        background: {tokens.border};
    }}
    QScrollBar:vertical {{
        background: {tokens.app_bg};
        width: 10px;
    }}
    QScrollBar::handle:vertical {{
        background: {tokens.surface_3};
        border-radius: 5px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {tokens.accent};
    }}
    QScrollBar:horizontal {{
        background: {tokens.app_bg};
        height: 10px;
    }}
    QScrollBar::handle:horizontal {{
        background: {tokens.surface_3};
        border-radius: 5px;
        min-width: 24px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {tokens.accent};
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        width: 0;
        height: 0;
    }}
    QProgressBar {{
        background: {tokens.surface_2};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        color: {tokens.app_bg};
        font-weight: 700;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background: {tokens.accent};
        border-radius: {tokens.radius_panel}px;
    }}
    QProgressBar[severity="warning"]::chunk {{
        background: {tokens.status_warning};
    }}
    QFrame#midnightEmptyState {{
        background: {tokens.surface_1};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
    }}
    QFrame#midnightEmptyState[cardTone="info"] {{
        background: {tokens.surface_1};
        border: 1px solid #2b4a6f;
    }}
    QFrame#midnightEmptyState[cardTone="warning"] {{
        background: {tokens.surface_1};
        border: 1px solid #6b4f24;
    }}
    QFrame#midnightEmptyState[cardTone="error"] {{
        background: {status_error_bg};
        border: 1px solid {status_error_border};
    }}
    QCheckBox {{
        color: {tokens.text_primary};
        spacing: 6px;
    }}
    QCheckBox::indicator {{
        width: 15px;
        height: 15px;
        border-radius: 3px;
    }}
    QCheckBox::indicator:unchecked {{
        border: 1.5px solid #475569;
        background: #101722;
    }}
    QCheckBox::indicator:unchecked:hover {{
        border: 1.5px solid {tokens.accent};
        background: {tokens.surface_2};
    }}
    QCheckBox::indicator:checked {{
        border: 1.5px solid {tokens.accent};
        background: {tokens.accent};
    }}
    """
