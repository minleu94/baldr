from pathlib import Path

from .tokens import MIDNIGHT_ANALYST, ThemeTokens


def build_global_stylesheet(tokens: ThemeTokens = MIDNIGHT_ANALYST) -> str:
    icons_dir = Path(__file__).resolve().parent / "icons"
    arrow_down = (icons_dir / "arrow_down.svg").as_posix()
    arrow_up = (icons_dir / "arrow_up.svg").as_posix()
    return f"""
    QWidget {{
        background: {tokens.app_bg};
        color: {tokens.text_primary};
        font-family: {tokens.font_family};
        font-size: 10pt;
    }}
    QMainWindow, QDialog {{
        background: {tokens.app_bg};
    }}
    QLabel {{
        background: transparent;
    }}
    QLabel[role="page-title"] {{
        color: {tokens.text_primary};
        font-size: 19pt;
        font-weight: 700;
        padding-bottom: 5px;
        border-bottom: 2px solid {tokens.accent};
    }}
    QLabel[role="section-title"] {{
        color: {tokens.text_primary};
        font-size: 11pt;
        font-weight: 700;
    }}
    QToolTip {{
        background: {tokens.surface_1};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        padding: 6px 8px;
        border-radius: {tokens.radius_badge}px;
    }}
    QTabWidget::pane {{
        border: 1px solid {tokens.border};
        background: {tokens.surface_1};
        border-radius: {tokens.radius_panel}px;
    }}
    QTabBar::tab {{
        background: {tokens.surface_2};
        color: {tokens.text_secondary};
        padding: 7px 12px;
        border: 1px solid {tokens.border};
        border-bottom: none;
        min-height: 24px;
    }}
    QTabBar::tab:hover {{
        background: {tokens.surface_3};
        color: {tokens.text_primary};
    }}
    QTabBar::tab:selected {{
        background: {tokens.surface_1};
        color: {tokens.text_primary};
        border-top: 2px solid {tokens.accent};
    }}
    QPushButton {{
        background: {tokens.surface_3};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        padding: 7px 12px;
        min-height: 28px;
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
        border-color: {tokens.accent_hover};
    }}
    QPushButton:disabled {{
        color: {tokens.text_muted};
        background: {tokens.surface_1};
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
        background: {tokens.success};
        color: {tokens.app_bg};
        border-color: {tokens.success};
        font-weight: 700;
    }}
    QPushButton[variant="success"]:hover {{
        background: #4ade80;
        border-color: #4ade80;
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
        background: {tokens.danger};
        color: {tokens.text_primary};
        border-color: {tokens.danger};
        font-weight: 700;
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
        background: {tokens.surface_2};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        margin-top: 12px;
        padding: 16px 12px 12px 12px;
        font-weight: 700;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 2px 8px;
        background: {tokens.surface_2};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border_subtle};
        border-radius: {tokens.radius_badge}px;
    }}
    QGroupBox[sectionTone="info"] {{
        border-color: {tokens.accent};
    }}
    QGroupBox[sectionTone="info"]::title {{
        color: {tokens.accent_hover};
        border-color: {tokens.accent};
    }}
    QGroupBox[sectionTone="warning"] {{
        border-color: {tokens.warning};
    }}
    QGroupBox[sectionTone="warning"]::title {{
        color: {tokens.warning};
        border-color: {tokens.warning};
    }}
    QGroupBox[sectionTone="danger"] {{
        border-color: {tokens.danger};
    }}
    QGroupBox[sectionTone="danger"]::title {{
        color: {tokens.danger};
        border-color: {tokens.danger};
    }}
    QLabel[role="muted"] {{
        color: {tokens.text_secondary};
    }}
    QLabel[role="summary"] {{
        background: {tokens.surface_2};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        padding: 6px 10px;
    }}
    QLabel[role="hint"] {{
        background: {tokens.surface_2};
        color: {tokens.warning};
        border: 1px solid {tokens.warning};
        border-radius: {tokens.radius_panel}px;
        padding: 6px 10px;
    }}
    QLabel[role="status"] {{
        background: {tokens.surface_2};
        color: {tokens.text_primary};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius_panel}px;
        padding: 6px 10px;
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
        border-color: {tokens.accent};
    }}
    QGroupBox#watchlistCandidatePanel::title {{
        color: {tokens.accent_hover};
        border-color: {tokens.accent};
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
    QTableCornerButton::section {{
        background: {tokens.surface_2};
        border: 0;
        border-right: 1px solid {tokens.border};
        border-bottom: 1px solid {tokens.border};
    }}
    QHeaderView::section {{
        background: {tokens.surface_2};
        color: {tokens.text_secondary};
        padding: 6px 7px;
        border: 0;
        border-right: 1px solid {tokens.border};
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
        border-color: {tokens.accent};
    }}
    QComboBox::drop-down, QDateEdit::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: top right;
        border: 0;
        border-left: 1px solid {tokens.border_subtle};
        width: 24px;
        background: transparent;
    }}
    QComboBox::down-arrow, QDateEdit::down-arrow {{
        image: url("{arrow_down}");
        width: 12px;
        height: 12px;
    }}
    QSpinBox, QDoubleSpinBox {{
        padding-right: 24px;
    }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 20px;
        border-left: 1px solid {tokens.border_subtle};
        border-bottom: 1px solid {tokens.border_subtle};
        background: {tokens.surface_3};
        border-top-right-radius: {tokens.radius_panel}px;
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 20px;
        border-left: 1px solid {tokens.border_subtle};
        background: {tokens.surface_3};
        border-bottom-right-radius: {tokens.radius_panel}px;
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
        background: {tokens.table_hover};
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image: url("{arrow_up}");
        width: 10px;
        height: 10px;
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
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
    QScrollArea QWidget {{
        background: transparent;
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
        border: 1px dashed {tokens.border};
        border-radius: {tokens.radius_panel}px;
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
