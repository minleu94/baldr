"""工作台佇列詳情檢視器與技術欄位控制項。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


def build_detail_inspector(panel_with_title, make_detail_box, open_selected_target, toggle_technical):
    parts = SimpleNamespace()
    detail_panel, parts.detail_section_title = panel_with_title("詳情檢視 / Inspector")
    detail_panel.setMinimumWidth(0)
    parts.detail_panel = detail_panel
    parts.detail_title_label = QLabel("尚未選取項目")
    detail_title_font = QFont()
    detail_title_font.setPointSize(13)
    detail_title_font.setBold(True)
    parts.detail_title_label.setFont(detail_title_font)
    parts.detail_title_label.setWordWrap(True)
    parts.detail_title_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    parts.detail_title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary};")
    parts.detail_status_label = QLabel("")
    parts.detail_status_label.setWordWrap(True)
    parts.detail_status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    parts.detail_status_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 700;"
    )
    parts.detail_body_label = QLabel("")
    parts.detail_body_label.setWordWrap(True)
    parts.detail_body_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    parts.detail_body_label.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 10px; line-height: 135%;"
    )
    parts.detail_drilldown_button = QPushButton("開啟下鑽")
    parts.detail_drilldown_button.setProperty("variant", "secondary")
    parts.detail_drilldown_button.clicked.connect(open_selected_target)
    parts._selected_detail_target = ""
    parts._selected_detail_item = None
    detail_panel.layout.addWidget(parts.detail_title_label)
    detail_header_row = QWidget()
    detail_header_layout = QHBoxLayout(detail_header_row)
    detail_header_layout.setContentsMargins(0, 0, 0, 0)
    detail_header_layout.setSpacing(8)
    parts.detail_status_badge = QLabel("")
    parts.detail_status_badge.setAlignment(Qt.AlignCenter)
    parts.detail_status_badge.setMinimumHeight(26)
    detail_header_layout.addWidget(parts.detail_status_badge, 0)
    detail_header_layout.addWidget(parts.detail_status_label, 1)
    detail_panel.layout.addWidget(detail_header_row)

    parts.detail_summary_box = make_detail_box()
    parts.detail_source_box = make_detail_box()
    parts.detail_diagnostics_box = make_detail_box()
    detail_panel.layout.addWidget(parts.detail_summary_box)
    detail_panel.layout.addWidget(parts.detail_source_box)
    detail_panel.layout.addWidget(parts.detail_diagnostics_box)
    parts.detail_body_label.setVisible(False)
    parts.detail_technical_button = QPushButton("查看技術欄位（DTO raw）")
    parts.detail_technical_button.setProperty("variant", "secondary")
    parts.detail_technical_button.setCheckable(True)
    parts.detail_technical_button.setAccessibleName("查看 Workbench 技術欄位")
    parts.detail_technical_button.setAccessibleDescription(
        "展開既有 DTO 的來源追蹤、診斷、代碼與欄位可用性；不會執行查詢或計算。"
    )
    parts.detail_technical_button.toggled.connect(toggle_technical)
    detail_panel.layout.addWidget(parts.detail_drilldown_button)
    detail_panel.layout.insertWidget(
        detail_panel.layout.indexOf(parts.detail_drilldown_button),
        parts.detail_body_label,
    )
    detail_panel.layout.insertWidget(
        detail_panel.layout.indexOf(parts.detail_drilldown_button),
        parts.detail_technical_button,
    )
    return parts
