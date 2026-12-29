"""產業題材頁面區塊元件組裝。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget)
from ui_qt.theme import MIDNIGHT_ANALYST


def build_comparison_widgets(parent, callbacks):
    panel = SimpleNamespace()
    panel.comparison_toggle = QPushButton("雙版本題材原值比較（展開）")
    panel.comparison_toggle.setObjectName("industryThemeComparisonToggle")
    panel.comparison_toggle.setCheckable(True)
    panel.comparison_toggle.setAccessibleName("展開或收合雙版本題材原值比較")
    panel.comparison_toggle.toggled.connect(callbacks._toggle_comparison)
    panel.comparison_group = QGroupBox("雙版本題材原值並列（非跨期績效）")
    panel.comparison_group.setObjectName("industryThemeTwoVersionComparison")
    panel.comparison_group.setVisible(False)
    comparison_layout = QVBoxLayout(panel.comparison_group)
    comparison_note = QLabel(
        "請各自明選兩個本機 manifest；兩份檔案會分別經既有 reader 驗讀。"
        "讀取後再選鏈與題材，並列原值與各自身份／日期／映射／來源／覆蓋。"
        "缺列、部分覆蓋或缺值顯示「未知」；成員可能不同，不計算差額、排名或績效。"
    )
    comparison_note.setWordWrap(True)
    comparison_note.setTextFormat(Qt.TextFormat.PlainText)
    comparison_layout.addWidget(comparison_note)
    comparison_buttons = QHBoxLayout()
    panel.comparison_choose_button = QPushButton("選擇兩個 manifest 並讀取…")
    panel.comparison_choose_button.setObjectName("industryThemeChooseTwoVersions")
    panel.comparison_choose_button.clicked.connect(callbacks._choose_comparison_snapshots)
    comparison_buttons.addWidget(panel.comparison_choose_button)
    panel.comparison_load_button = QPushButton("重新讀取所選兩版")
    panel.comparison_load_button.setObjectName("industryThemeLoadTwoVersions")
    panel.comparison_load_button.clicked.connect(callbacks._load_comparison_snapshots)
    comparison_buttons.addWidget(panel.comparison_load_button)
    comparison_buttons.addStretch(1)
    comparison_layout.addLayout(comparison_buttons)
    panel.comparison_status = QLabel("尚未明選雙版本。")
    panel.comparison_status.setWordWrap(True)
    panel.comparison_status.setTextFormat(Qt.TextFormat.PlainText)
    comparison_layout.addWidget(panel.comparison_status)
    choice_row = QHBoxLayout()
    panel.comparison_chain_filter = QComboBox()
    panel.comparison_chain_filter.setAccessibleName("雙版本比較產業鏈")
    panel.comparison_theme_filter = QComboBox()
    panel.comparison_theme_filter.setAccessibleName("雙版本比較題材")
    panel.comparison_chain_filter.currentIndexChanged.connect(callbacks._populate_comparison_theme_filter)
    panel.comparison_theme_filter.currentIndexChanged.connect(callbacks._render_comparison)
    choice_row.addWidget(QLabel("鏈"))
    choice_row.addWidget(panel.comparison_chain_filter, 1)
    choice_row.addWidget(QLabel("題材"))
    choice_row.addWidget(panel.comparison_theme_filter, 1)
    comparison_layout.addLayout(choice_row)
    comparison_columns = QHBoxLayout()
    panel.comparison_version_labels: list[QLabel] = []
    panel.comparison_coverage_bars: list[QProgressBar] = []
    panel.comparison_coverage_status_labels: list[QLabel] = []
    for index in range(2):
        column = QWidget(panel.comparison_group)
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
        panel.comparison_coverage_bars.append(coverage_bar)
        panel.comparison_coverage_status_labels.append(coverage_status)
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
        panel.comparison_version_labels.append(label)
        column_layout.addWidget(label, 1)
        comparison_columns.addWidget(column, 1)
    comparison_layout.addLayout(comparison_columns)
    return panel
