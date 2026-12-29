"""回測工作區的可收合設定窗格。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.backtest.config_panel import BacktestConfigPanel


def build_config_pane(parent, collapse_panel):
    parts = SimpleNamespace()
    # 左側：配置面板（使用 ScrollArea 支援滾動）
    config_scroll = QScrollArea()
    config_scroll.setWidgetResizable(True)
    config_scroll.setMinimumWidth(0)
    # 設定面板有最低可讀寬度；在 390px 等窄視窗中保留水平捲動，
    # 避免右側控制欄遭裁切且使用者無從到達。
    config_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    config_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    config_container = QWidget()
    config_container_layout = QVBoxLayout(config_container)
    config_container_layout.setContentsMargins(0, 0, 0, 0)
    config_container_layout.setSpacing(8)
    parts.config_panel_header = QWidget(config_container)
    parts.config_panel_header.setObjectName("backtestConfigPanelHeader")
    config_header_layout = QHBoxLayout(parts.config_panel_header)
    config_header_layout.setContentsMargins(8, 0, 8, 0)
    config_header_layout.setSpacing(8)
    parts.config_panel_heading = QLabel("回測設定", parts.config_panel_header)
    parts.config_panel_heading.setObjectName("backtestConfigPanelHeading")
    parts.config_panel_heading.setStyleSheet(f"font-size: 12pt; font-weight: 700; color: {MIDNIGHT_ANALYST.accent}")
    config_header_layout.addWidget(parts.config_panel_heading)
    config_header_layout.addStretch(1)
    parts.config_panel_collapse_btn = QPushButton("收合左側設定")
    parts.config_panel_collapse_btn.setProperty("variant", "ghost")
    parts.config_panel_collapse_btn.setSizePolicy(
        QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred
    )
    parts.config_panel_collapse_btn.setToolTip("收合此設定面板，讓右側結果與 Registry 比較取得更多空間。")
    parts.config_panel_collapse_btn.clicked.connect(lambda _checked=False: collapse_panel())
    config_header_layout.addWidget(parts.config_panel_collapse_btn)
    config_container_layout.addWidget(parts.config_panel_header)
    parts.config_panel = BacktestConfigPanel(parent)
    config_container_layout.addWidget(parts.config_panel)
    config_scroll.setWidget(config_container)
    parts.config_scroll = config_scroll
    parts.config_pane = QWidget()
    parts.config_pane.setObjectName("backtestConfigPane")
    parts.config_pane.setMinimumWidth(0)
    config_pane_layout = QVBoxLayout(parts.config_pane)
    config_pane_layout.setContentsMargins(0, 0, 0, 0)
    config_pane_layout.setSpacing(6)
    config_pane_layout.addWidget(config_scroll, 1)
    parts.execution_dock = QWidget(parts.config_pane)
    parts.execution_dock.setObjectName("backtestExecutionDock")
    parts.execution_dock.setMinimumWidth(0)
    parts.execution_dock.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Maximum)
    parts.execution_dock_layout = QVBoxLayout(parts.execution_dock)
    parts.execution_dock_layout.setContentsMargins(0, 0, 0, 0)
    parts.execution_dock_layout.setSpacing(0)
    config_pane_layout.addWidget(parts.execution_dock, 0)
    return parts
