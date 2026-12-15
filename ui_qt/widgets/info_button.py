"""
資訊按鈕元件
提供可重用的「i」圖標按鈕和資訊對話框
"""

from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ui_qt.tab_info_config import get_tab_info
from ui_qt.theme import MIDNIGHT_ANALYST


class InfoDialog(QDialog):
    """資訊對話框"""

    def __init__(self, tab_key: str, parent=None):
        """
        初始化資訊對話框

        Args:
            tab_key: Tab 的 key（例如 "update", "recommendation"）
            parent: 父窗口
        """
        super().__init__(parent)
        self.tab_key = tab_key
        self._setup_ui()

    def _setup_ui(self):
        """設置 UI"""
        self.setWindowTitle("頁面說明")
        self.resize(760, 680)
        self.setMinimumSize(500, 400)

        # 主布局（依設計系統 16px 外距與 12px 區塊間距統一對話框排版）
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(MIDNIGHT_ANALYST.space_md)
        main_layout.setContentsMargins(
            MIDNIGHT_ANALYST.space_lg,
            MIDNIGHT_ANALYST.space_lg,
            MIDNIGHT_ANALYST.space_lg,
            MIDNIGHT_ANALYST.space_lg,
        )

        # 獲取說明內容
        info = get_tab_info(self.tab_key)

        # 標題
        title_label = QLabel(info.get("title", "頁面說明"))
        title_label.setProperty("role", "page-title")
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title_label.setFont(title_font)
        main_layout.addWidget(title_label)

        # 可滾動區域
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll_widget = QWidget()
        scroll_layout = QVBoxLayout(scroll_widget)
        scroll_layout.setSpacing(MIDNIGHT_ANALYST.space_md)
        scroll_layout.setContentsMargins(0, 0, 0, 0)

        # 【這一頁在做什麼】
        what_frame = self._create_section(
            "這一頁在做什麼",
            info.get("what", ""),
        )
        scroll_layout.addWidget(what_frame)

        # 【你通常怎麼用它】
        sections = info.get("sections", [])
        for section in sections:
            scroll_layout.addWidget(
                self._create_section(section["title"], section["content"])
            )
        how_to_use = [] if sections else info.get("how_to_use", [])
        if how_to_use:
            how_frame = self._create_section(
                "你通常怎麼用它",
                self._format_list(how_to_use),
            )
            scroll_layout.addWidget(how_frame)

        scroll_layout.addStretch()
        scroll.setWidget(scroll_widget)
        main_layout.addWidget(scroll)

        # 關閉按鈕列
        button_layout = QHBoxLayout()
        button_layout.setContentsMargins(0, MIDNIGHT_ANALYST.space_xs, 0, 0)
        button_layout.addStretch()
        close_btn = QPushButton("關閉")
        close_btn.setProperty("variant", "secondary")
        close_btn.setMinimumWidth(100)
        close_btn.clicked.connect(self.accept)
        button_layout.addWidget(close_btn)
        main_layout.addLayout(button_layout)

    def _create_section(self, title: str, content: str) -> QFrame:
        """
        創建一個說明區塊

        Args:
            title: 區塊標題
            content: 區塊內容

        Returns:
            QFrame 元件
        """
        frame = QFrame()
        frame.setObjectName("pageHelpSection")
        frame.setProperty("cardTone", "default")
        frame.setFrameShape(QFrame.StyledPanel)
        frame.setStyleSheet(f"""
            QFrame#pageHelpSection {{
                background-color: {MIDNIGHT_ANALYST.surface_2};
                border: 1px solid {MIDNIGHT_ANALYST.border};
                border-radius: {MIDNIGHT_ANALYST.radius_md}px;
                padding: {MIDNIGHT_ANALYST.space_sm}px;
            }}
        """)

        layout = QVBoxLayout(frame)
        layout.setSpacing(MIDNIGHT_ANALYST.space_sm)
        layout.setContentsMargins(
            MIDNIGHT_ANALYST.space_lg,
            MIDNIGHT_ANALYST.space_md,
            MIDNIGHT_ANALYST.space_lg,
            MIDNIGHT_ANALYST.space_md,
        )

        # 標題
        title_label = QLabel(title)
        title_label.setProperty("role", "section-title")
        title_font = QFont()
        title_font.setPointSize(12)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary};")
        layout.addWidget(title_label)

        # 內容
        content_label = QLabel(content)
        content_label.setTextFormat(Qt.PlainText)
        content_label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        content_label.setWordWrap(True)
        content_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        layout.addWidget(content_label)

        return frame

    def _format_list(self, items: List[str]) -> str:
        """
        將列表格式化為文字

        Args:
            items: 列表項目

        Returns:
            格式化後的字串
        """
        formatted = []
        for i, item in enumerate(items, 1):
            formatted.append(f"{i}. {item}")
        return "\n".join(formatted)


class InfoButton(QPushButton):
    """資訊按鈕"""

    def __init__(self, tab_key: str, parent=None):
        """
        初始化資訊按鈕

        Args:
            tab_key: Tab 的 key（例如 "update", "recommendation"）
            parent: 父窗口
        """
        super().__init__(parent)
        self.tab_key = tab_key

        # 設置按鈕樣式
        self.setText("i")
        self.setAccessibleName("頁面說明")
        self.setAccessibleDescription("開啟目前頁面的操作、欄位與結果判讀說明")
        self.setToolTip("點擊查看頁面說明")
        self.setFixedSize(24, 24)

        # 設置字體
        font = QFont()
        font.setPointSize(10)
        font.setBold(True)
        self.setFont(font)

        # 設置樣式（低干擾、hover 才高亮）
        self.setStyleSheet(f"""
            QPushButton {{
                background-color: {MIDNIGHT_ANALYST.surface_2};
                color: {MIDNIGHT_ANALYST.accent};
                border: 1px solid {MIDNIGHT_ANALYST.accent};
                border-radius: 12px;
                padding: 0;
                min-width: 22px;
                max-width: 22px;
                min-height: 22px;
                max-height: 22px;
                font-family: Arial, sans-serif;
                font-size: 11pt;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {MIDNIGHT_ANALYST.surface_3};
                color: {MIDNIGHT_ANALYST.text_primary};
                border: 1px solid {MIDNIGHT_ANALYST.accent_hover};
            }}
            QPushButton:pressed {{
                background-color: {MIDNIGHT_ANALYST.app_bg};
                border-color: {MIDNIGHT_ANALYST.accent_hover};
            }}
        """)

        # 連接點擊事件
        self.clicked.connect(self._show_info)

    def _show_info(self):
        """顯示資訊對話框，並在關閉後還原原本焦點控制項。"""
        previous_focus = QApplication.focusWidget() or self
        dialog = InfoDialog(self.tab_key, self.parent())
        try:
            dialog.exec()
        finally:
            try:
                if previous_focus is not None and previous_focus.isVisible():
                    previous_focus.setFocus(Qt.FocusReason.OtherFocusReason)
            except RuntimeError:
                pass
