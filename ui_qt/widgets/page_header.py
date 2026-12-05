"""全站共用頁面標題列元件（統一 19pt Bold 標題、副標、單一 Primary CTA 與 (i) 說明鈕）。"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.info_button import InfoButton


class PageHeader(QWidget):
    """全站共用頁首：統一標題層級、單一主要動作與說明入口位置。"""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        *,
        info_topic: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("baldrPageHeader")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 4)
        outer.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        self.title_label = QLabel(title, self)
        self.title_label.setProperty("role", "page-title")
        self.title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 19pt; font-weight: 700; "
            f"padding-bottom: 4px; border-bottom: 2px solid {MIDNIGHT_ANALYST.accent};"
        )
        top_row.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        top_row.addStretch(1)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setContentsMargins(0, 0, 0, 0)
        self.actions_layout.setSpacing(6)
        top_row.addLayout(self.actions_layout)

        self.info_button: Optional[InfoButton] = None
        if info_topic:
            self.info_button = InfoButton(info_topic, self)
            top_row.addWidget(self.info_button, 0, Qt.AlignmentFlag.AlignVCenter)

        outer.addLayout(top_row)

        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setProperty("role", "muted")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt;"
        )
        self.subtitle_label.setVisible(bool(subtitle))
        outer.addWidget(self.subtitle_label)

    def add_action(self, button: QPushButton, *, primary: bool = False) -> QPushButton:
        """加入頁首動作按鈕（單一頁首建議至多一顆 Primary 按鈕）。"""
        button.setProperty("variant", "primary" if primary else "secondary")
        button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.actions_layout.addWidget(button)
        return button

    def set_subtitle(self, subtitle: str) -> None:
        self.subtitle_label.setText(subtitle)
        self.subtitle_label.setVisible(bool(subtitle))
