"""回測工作區標題、執行狀態與來源提示。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.info_button import InfoButton


def build_workspace_header(parent, main_layout, toggle_config_panel):
    parts = SimpleNamespace()
    # 標題列（標題 + InfoButton）
    title_layout = QHBoxLayout()
    title = QLabel("策略回測")
    parts.workspace_title = title
    title.setProperty("role", "page-title")
    title_font = QFont()
    title_font.setPointSize(19)
    title_font.setBold(True)
    title.setFont(title_font)
    title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; padding-bottom: 4px;")
    title_layout.addWidget(title)
    title_layout.addStretch()
    parts.config_panel_expand_btn = QPushButton("展開左側設定")
    parts.config_panel_expand_btn.setToolTip("展開策略回測左側設定面板。")
    parts.config_panel_expand_btn.clicked.connect(toggle_config_panel)
    parts.config_panel_expand_btn.hide()
    title_layout.addWidget(parts.config_panel_expand_btn)
    info_btn = InfoButton("backtest", parent)
    title_layout.addWidget(info_btn)
    main_layout.addLayout(title_layout)

    parts.product_run_actions = QWidget(parent)
    parts.product_run_actions_layout = QHBoxLayout(parts.product_run_actions)
    parts.product_run_actions_layout.setContentsMargins(0, 0, 0, 0)
    parts.product_run_actions_layout.setSpacing(6)
    title_layout.insertWidget(1, parts.product_run_actions)
    parts.product_run_actions.hide()

    parts.product_run_status = QLabel("最近一次執行：尚未執行｜設定將用於下一次回測", parent)
    parts.product_run_status.setWordWrap(True)
    parts.product_run_status.setTextFormat(Qt.TextFormat.PlainText)
    parts.product_run_status.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; background-color: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 5px; padding: 4px 8px; font-size: 11px;"
    )
    # 狀態列只佔文字高度；否則會被 layout 拉成大片空白。
    parts.product_run_status.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    parts.product_run_status.hide()
    parts.product_progress = QWidget(parent)
    parts.product_progress.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    parts.product_progress_layout = QVBoxLayout(parts.product_progress)
    parts.product_progress_layout.setContentsMargins(0, 0, 0, 0)
    parts.product_progress_layout.setSpacing(3)
    parts.product_progress.hide()
    main_layout.addWidget(parts.product_run_status)
    main_layout.addWidget(parts.product_progress)

    parts.advice_contract_navigation_context_label = QLabel(parent)
    parts.advice_contract_navigation_context_label.setObjectName(
        "adviceContractNavigationContext"
    )
    parts.advice_contract_navigation_context_label.setTextFormat(
        Qt.TextFormat.PlainText
    )
    parts.advice_contract_navigation_context_label.setWordWrap(True)
    parts.advice_contract_navigation_context_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    parts.advice_contract_navigation_context_label.hide()
    main_layout.addWidget(parts.advice_contract_navigation_context_label)
    parts.saved_parameter_source_label = QLabel(parent)
    parts.saved_parameter_source_label.setTextFormat(Qt.TextFormat.PlainText)
    parts.saved_parameter_source_label.setWordWrap(True)
    source_policy = parts.saved_parameter_source_label.sizePolicy()
    source_policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
    parts.saved_parameter_source_label.setSizePolicy(source_policy)
    parts.saved_parameter_source_label.hide()
    main_layout.addWidget(parts.saved_parameter_source_label)

    return parts
