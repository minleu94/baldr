from collections.abc import Iterable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPaintEvent, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.empty_state_card import EmptyStateCard
from ui_qt.widgets.status_badge import StatusBadge as _BaseStatusBadge, normalize_status_tone


# 系統作業失敗／阻擋語意色：與台股紅漲綠跌明確區隔，避免刺眼螢光洋紅
_STATUS_ERROR_FG = (
    "#b794f4"
    if MIDNIGHT_ANALYST.status_error.lower() == "#e879f9"
    else MIDNIGHT_ANALYST.status_error
)
_STATUS_ERROR_BG = (
    "#1b182c"
    if MIDNIGHT_ANALYST.status_error.lower() == "#e879f9"
    else MIDNIGHT_ANALYST.status_error_bg
)
_STATUS_ERROR_BORDER = (
    "#635094"
    if MIDNIGHT_ANALYST.status_error.lower() == "#e879f9"
    else _STATUS_ERROR_FG
)


class ChevronComboBox(QComboBox):
    """即使佈景隱藏原生箭頭，仍明示下拉選單入口。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("QComboBox { padding-right: 24px; } QComboBox::down-arrow { image: none; }")

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = MIDNIGHT_ANALYST.text_secondary if self.isEnabled() else MIDNIGHT_ANALYST.text_muted
        painter.setPen(QColor(color))
        x, y = self.width() - 13, self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)
        painter.end()


class StatusBadge(_BaseStatusBadge):
    """舊版主題元件相容層：保留 (text, quality) 簽章與 inline styleSheet() 讀取契約。"""

    def __init__(self, text: str = "", quality: str = "observed", parent=None):
        font = QFont()
        font.setPointSize(MIDNIGHT_ANALYST.font_size_caption)
        font.setBold(True)
        super().__init__(text, tone=quality, parent=parent)
        self.setFont(font)

    def set_tone(self, tone: str) -> None:
        super().set_tone(tone)
        canonical = normalize_status_tone(tone)
        color = {
            "info": MIDNIGHT_ANALYST.status_info,
            "success": MIDNIGHT_ANALYST.status_success,
            "warning": MIDNIGHT_ANALYST.status_warning,
            "error": MIDNIGHT_ANALYST.status_error,
            "neutral": MIDNIGHT_ANALYST.text_muted,
        }[canonical]
        border_color = _STATUS_ERROR_BORDER if canonical == "error" else color
        bg_color = _STATUS_ERROR_BG if canonical == "error" else MIDNIGHT_ANALYST.surface_2
        self.setStyleSheet(
            f"background: {bg_color}; color: {color}; "
            f"border: 1px solid {border_color}; border-radius: {MIDNIGHT_ANALYST.radius_badge}px; "
            "padding: 2px 7px;"
        )


class SemanticChip(QLabel):
    def __init__(self, text: str, tone: str = "neutral", parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(False)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        colors = {
            "ready": (MIDNIGHT_ANALYST.status_success, MIDNIGHT_ANALYST.status_success_bg),
            "done": (MIDNIGHT_ANALYST.status_success, MIDNIGHT_ANALYST.status_success_bg),
            "passed": (MIDNIGHT_ANALYST.status_success, MIDNIGHT_ANALYST.status_success_bg),
            "estimated": (MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning_bg),
            "warning": (MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning_bg),
            "degraded": (MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning_bg),
            "action_required": (MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning_bg),
            "manual_required": (MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning_bg),
            "waiting_for_time": (MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning_bg),
            "missing": (MIDNIGHT_ANALYST.status_error, MIDNIGHT_ANALYST.status_error_bg),
            "critical": (MIDNIGHT_ANALYST.status_error, MIDNIGHT_ANALYST.status_error_bg),
            "blocked": (MIDNIGHT_ANALYST.status_error, MIDNIGHT_ANALYST.status_error_bg),
            "info": (MIDNIGHT_ANALYST.status_info, MIDNIGHT_ANALYST.status_info_bg),
            "observed": (MIDNIGHT_ANALYST.status_info, MIDNIGHT_ANALYST.status_info_bg),
            "manual_observed": (MIDNIGHT_ANALYST.status_info, MIDNIGHT_ANALYST.status_info_bg),
            "read_only": (MIDNIGHT_ANALYST.text_muted, MIDNIGHT_ANALYST.status_neutral_bg),
            "off": (MIDNIGHT_ANALYST.text_muted, MIDNIGHT_ANALYST.status_neutral_bg),
            "unknown": (MIDNIGHT_ANALYST.text_muted, MIDNIGHT_ANALYST.status_neutral_bg),
            "neutral": (MIDNIGHT_ANALYST.text_muted, MIDNIGHT_ANALYST.status_neutral_bg),
        }
        fg, bg = colors.get(tone, colors["neutral"])
        border = _STATUS_ERROR_BORDER if fg == MIDNIGHT_ANALYST.status_error else fg
        self.setProperty("statusTone", normalize_status_tone(tone))
        self.setStyleSheet(
            f"background: {bg}; color: {fg}; "
            f"border: 1px solid {border}; border-radius: {MIDNIGHT_ANALYST.radius_badge}px; "
            "padding: 2px 6px; font-size: 10px; font-weight: 600;"
        )


class ClickableCard(QFrame):
    clicked = Signal(int)
    doubleClicked = Signal(int)

    def __init__(self, index: int, parent=None):
        super().__init__(parent)
        self.index = index
        self.setObjectName("midnightClickableCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setStyleSheet(
            f"#midnightClickableCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
            f"#midnightClickableCard:hover {{ border: 1px solid {MIDNIGHT_ANALYST.accent}; }}"
            f"#midnightClickableCard:focus {{ border: 2px solid {MIDNIGHT_ANALYST.focus_ring}; }}"
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setFocus(Qt.MouseFocusReason)
            self.clicked.emit(self.index)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit(self.index)
            event.accept()
            return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.doubleClicked.emit(self.index)
        super().mouseDoubleClickEvent(event)


class TimelineCard(ClickableCard):
    def __init__(self, index: int, step_num: int, title: str, summary: str, status_text: str, status_tone: str, details_text: str, chips: list[tuple[str, str]], parent=None):
        super().__init__(index, parent)
        self.setMinimumHeight(108)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        top_row = QWidget()
        top_layout = QHBoxLayout(top_row)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(10)

        left_layout = QVBoxLayout()
        step_label = QLabel(f"{step_num:02d}")
        step_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 14px; font-weight: 800;")
        status_badge = StatusBadge(status_text, status_tone)
        left_layout.addWidget(step_label)
        left_layout.addWidget(status_badge)
        left_layout.addStretch()
        top_layout.addLayout(left_layout)

        mid_layout = QVBoxLayout()
        title_label = QLabel(title)
        title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13px; font-weight: bold;")
        summary_label = QLabel(summary)
        summary_label.setWordWrap(True)
        summary_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; line-height: 140%;")
        mid_layout.addWidget(title_label)
        mid_layout.addWidget(summary_label)
        mid_layout.addStretch()
        top_layout.addLayout(mid_layout, 1)

        right_layout = QVBoxLayout()
        right_layout.setAlignment(Qt.AlignTop | Qt.AlignRight)
        chip_layout = QHBoxLayout()
        chip_layout.setSpacing(4)
        for chip_text, chip_tone in chips:
            chip_layout.addWidget(SemanticChip(chip_text, chip_tone))
        chip_layout.addStretch()
        right_layout.addLayout(chip_layout)

        top_layout.addLayout(right_layout)
        layout.addWidget(top_row)

        if details_text:
            self.toggle_btn = QPushButton("展開細節")
            self.toggle_btn.setProperty("variant", "secondary")
            self.toggle_btn.setMinimumSize(96, 32)
            self.toggle_btn.clicked.connect(self._toggle_details)
            layout.addWidget(self.toggle_btn, 0, Qt.AlignRight)

        if details_text:
            self.details_label = QLabel(details_text)
            self.details_label.setWordWrap(True)
            self.details_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.details_label.setStyleSheet(
                f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_muted}; "
                f"border-top: 1px solid {MIDNIGHT_ANALYST.border}; padding: 10px; font-size: 11px; line-height: 140%; margin-top: 6px;"
            )
            self.details_label.setVisible(False)
            layout.addWidget(self.details_label)

    def _toggle_details(self):
        is_visible = self.details_label.isVisible()
        self.details_label.setVisible(not is_visible)
        self.toggle_btn.setText("收合細節" if not is_visible else "展開細節")


class StatusCard(ClickableCard):
    def __init__(self, index: int, title: str, summary: str, status_text: str, status_tone: str, parent=None):
        super().__init__(index, parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(12)

        badge = StatusBadge(status_text, status_tone)
        badge.setMinimumWidth(128)
        layout.addWidget(badge)

        mid_layout = QVBoxLayout()
        title_label = QLabel(title)
        title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold; font-size: 12px;")
        summary_label = QLabel(summary)
        summary_label.setWordWrap(True)
        summary_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;")
        mid_layout.addWidget(title_label)
        mid_layout.addWidget(summary_label)
        layout.addLayout(mid_layout, 1)


class SectionPanel(QFrame):
    def __init__(self, title: str, parent=None, *, card_tone: str = "accent"):
        super().__init__(parent)
        self.setObjectName("midnightSectionPanel")
        self.setProperty("cardTone", card_tone)
        self.setStyleSheet(
            f"#midnightSectionPanel {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-left: 4px solid {MIDNIGHT_ANALYST.accent}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(10, 8, 10, 8)
        self.layout.setSpacing(5)
        title_label = QLabel(title)
        title_label.setProperty("role", "section-title")
        title_label.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary}; "
            "border: 1px solid transparent; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_badge}px; "
            "font-weight: 800; font-size: 11pt; padding: 5px 8px;"
        )
        self.layout.addWidget(title_label)


class CollapsibleSectionPanel(QFrame):
    def __init__(
        self,
        title: str,
        *,
        collapsed: bool = False,
        subtitle: str = "",
        accent_color: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._collapsed = False
        self._accent_color = accent_color or MIDNIGHT_ANALYST.info
        self.setObjectName("midnightCollapsibleSectionPanel")
        self.setProperty("cardTone", "accent")
        self.setStyleSheet(
            f"#midnightCollapsibleSectionPanel {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-left: 4px solid {self._accent_color}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(12, 10, 12, 10)
        self.layout.setSpacing(6)

        header = QWidget()
        header.setObjectName("midnightCollapsibleHeader")
        header.setStyleSheet(f"#midnightCollapsibleHeader {{ background: {MIDNIGHT_ANALYST.surface_1}; }}")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            "font-weight: 800; font-size: 10.5pt; padding: 1px 0;"
        )
        title_col.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("midnightCollapsibleSubtitle")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; line-height: 135%;"
        )
        self.subtitle_label.setVisible(bool(subtitle.strip()))
        title_col.addWidget(self.subtitle_label)

        self.summary_badge = QLabel("")
        self.summary_badge.setObjectName("midnightCollapsibleSummaryBadge")
        self.summary_badge.setVisible(False)
        self.set_summary_badge("")

        self.toggle_button = QToolButton()
        self.toggle_button.setObjectName("midnightCollapsibleToggle")
        self.toggle_button.setAutoRaise(True)
        self.toggle_button.setStyleSheet(
            f"QToolButton#midnightCollapsibleToggle {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: 5px; padding: 3px 8px; min-height: 24px; "
            "font-weight: 700; font-size: 8.5pt; }"
            f"QToolButton#midnightCollapsibleToggle:hover {{ "
            f"background: {MIDNIGHT_ANALYST.surface_3}; "
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border-color: {MIDNIGHT_ANALYST.accent}; }}"
            f"QToolButton#midnightCollapsibleToggle:pressed {{ "
            f"background: {MIDNIGHT_ANALYST.app_bg}; "
            f"border-color: {MIDNIGHT_ANALYST.accent_hover}; }}"
            f"QToolButton#midnightCollapsibleToggle:focus {{ "
            f"border: 2px solid {MIDNIGHT_ANALYST.accent_hover}; }}"
        )
        self.toggle_button.setCheckable(True)
        self.toggle_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.toggle_button.setProperty("variant", "ghost")
        self.toggle_button.clicked.connect(self.toggle_collapsed)
        header_layout.addLayout(title_col, 1)
        header_layout.addWidget(self.summary_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self.toggle_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout.addWidget(header)

        self.header_divider = QFrame()
        self.header_divider.setFrameShape(QFrame.Shape.HLine)
        self.header_divider.setFixedHeight(1)
        self.header_divider.setStyleSheet(f"background: {MIDNIGHT_ANALYST.border_subtle}; border: none;")
        self.layout.addWidget(self.header_divider)

        self.content_widget = QWidget()
        self.content_widget.setObjectName("midnightCollapsibleContent")
        self.content_widget.setStyleSheet(f"#midnightCollapsibleContent {{ background: {MIDNIGHT_ANALYST.surface_1}; }}")
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(0, 2, 0, 0)
        self.content_layout.setSpacing(8)
        self.layout.addWidget(self.content_widget)
        self._default_tooltips = {
            f"展開「{title}」區塊",
            f"收合「{title}」區塊",
        }
        self.set_collapsed(collapsed)

    def set_subtitle(self, text: str) -> None:
        clean = str(text or "").strip()
        self.subtitle_label.setText(clean)
        self.subtitle_label.setVisible(bool(clean))

    def set_summary_badge(self, text: str, tone: str = "neutral") -> None:
        clean = str(text or "").strip()
        if not clean:
            self.summary_badge.setText("")
            self.summary_badge.hide()
            return
        tone_map = {
            "info": (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.status_info, MIDNIGHT_ANALYST.status_info),
            "warning": (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning),
            "success": (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.status_success, MIDNIGHT_ANALYST.status_success),
            "error": (MIDNIGHT_ANALYST.surface_2, _STATUS_ERROR_FG, _STATUS_ERROR_BORDER),
            "neutral": (MIDNIGHT_ANALYST.surface_2, MIDNIGHT_ANALYST.text_secondary, MIDNIGHT_ANALYST.border),
        }
        bg, fg, border = tone_map.get(tone, tone_map["neutral"])
        self.summary_badge.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 10px; padding: 2px 9px; font-size: 8pt; font-weight: 700;"
        )
        self.summary_badge.setText(clean)
        self.summary_badge.show()

    def is_collapsed(self) -> bool:
        return self._collapsed

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        self.content_widget.setVisible(not self._collapsed)
        self.header_divider.setVisible(not self._collapsed)
        self.toggle_button.setText("展開" if self._collapsed else "收合")
        self.toggle_button.setArrowType(
            Qt.ArrowType.RightArrow
            if self._collapsed
            else Qt.ArrowType.DownArrow
        )
        self.toggle_button.setChecked(not self._collapsed)
        state = "展開" if self._collapsed else "收合"
        accessible_name = self.toggle_button.accessibleName()
        if accessible_name.startswith("展開"):
            self.toggle_button.setAccessibleName(
                f"{state}{accessible_name[len('展開'):]}"
            )
        elif accessible_name.startswith("收合"):
            self.toggle_button.setAccessibleName(
                f"{state}{accessible_name[len('收合'):]}"
            )
        if self.toggle_button.toolTip() in self._default_tooltips:
            self.toggle_button.setToolTip(
                f"{state}「{self.title_label.text()}」區塊"
            )
        if self.toggle_button.accessibleName() == "":
            self.toggle_button.setAccessibleName(f"{state}{self.title_label.text()}")
        if self.toggle_button.toolTip() == "":
            self.toggle_button.setToolTip(
                f"{state}「{self.title_label.text()}」區塊"
            )


class MetricCard(QFrame):
    def __init__(self, title: str, value: str = "N/A", parent=None, *, card_tone: str = "default"):
        super().__init__(parent)
        self.setObjectName("midnightMetricCard")
        self.setProperty("cardTone", card_tone)
        self.setStyleSheet(
            f"#midnightMetricCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(3)
        self.title_label = QLabel(title)
        self.title_label.setProperty("role", "caption")
        self.title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        self.value_label = QLabel(value)
        self.value_label.setProperty("role", "kpi-value")
        self.value_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.value_label.setWordWrap(True)
        self.value_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 15pt; font-weight: 700;"
        )
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label, 1)


class EmptyStatePanel(EmptyStateCard):
    """舊版空狀態面板相容層：統一委派給 EmptyStateCard，並保留 body_label 別名與原排版策略。"""

    def __init__(self, title: str, body: str, parent=None):
        super().__init__(title, body, mode="empty", parent=parent)
        self.setMaximumWidth(16777215)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        title_font = QFont()
        title_font.setPointSize(MIDNIGHT_ANALYST.font_size_section_title)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.body_label = self.message_label


class CompactCodeList(QLabel):
    def __init__(self, limit: int = 8, parent=None):
        super().__init__("", parent)
        self.limit = limit
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; line-height: 130%;")

    def set_groups(self, groups: Iterable[tuple[str, Sequence[str]]]) -> None:
        self.setText("\n".join(self._format_group(label, codes) for label, codes in groups))

    def _format_group(self, label: str, codes: Sequence[str]) -> str:
        items = [str(code) for code in codes if str(code)]
        if not items:
            return f"{label}：無"
        shown = items[: self.limit]
        suffix = f"（另 {len(items) - self.limit} 檔）" if len(items) > self.limit else ""
        return f"{label}：" + ", ".join(shown) + suffix


class WarningList(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(10)
        self.empty_label = QLabel("無警示")
        self.empty_label.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 10px;"
        )
        self.layout.addWidget(self.empty_label)
        self._warnings_text = ""

    def set_warnings(self, warnings: Sequence[str]) -> None:
        self._warnings_text = "\n".join(warnings) if warnings else ""
        while self.layout.count():
            item = self.layout.takeAt(0)
            widget = item.widget() if item is not None else None
            del item
            if widget is None or widget is self.empty_label:
                continue
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()

        if not warnings:
            self.empty_label.setText("無警示")
            self.empty_label.setVisible(True)
            self.layout.addWidget(self.empty_label)
            return

        self.empty_label.setVisible(False)
        groups = self._group_warnings(warnings)
        for group_name, items in groups.items():
            card = self._build_group_card(group_name, items)
            self.layout.addWidget(card)

    def _group_warnings(self, warnings: Sequence[str]) -> dict[str, list[str]]:
        groups = {
            "來源讀取失敗": [],
            "唯讀 / Phase Gate": [],
            "缺漏來源": [],
            "Replay / 模擬資料": [],
            "資料品質": [],
            "需要人工覆盤": [],
            "其他警示": []
        }
        for w in warnings:
            w_lower = w.lower()
            if w.startswith("工作台來源讀取失敗："):
                groups["來源讀取失敗"].append(w)
            elif "read-only" in w_lower or "phase gate" in w_lower or "not_production" in w_lower or "pre-v2" in w_lower or "readonly" in w_lower:
                groups["唯讀 / Phase Gate"].append(w)
            elif "missing" in w_lower or "缺漏" in w_lower or "缺口" in w_lower or "gap" in w_lower:
                groups["缺漏來源"].append(w)
            elif "replay" in w_lower or "simulated" in w_lower or "模擬" in w_lower:
                groups["Replay / 模擬資料"].append(w)
            elif "degraded" in w_lower or "quality" in w_lower or "降級" in w_lower:
                groups["資料品質"].append(w)
            elif "manual" in w_lower or "人工" in w_lower or "waiting" in w_lower or "等待" in w_lower:
                groups["需要人工覆盤"].append(w)
            else:
                groups["其他警示"].append(w)
        return {k: v for k, v in groups.items() if v}

    def _build_group_card(self, title: str, items: list[str]) -> QWidget:
        card = QFrame()
        card.setObjectName("warningGroupCard")
        is_critical = title in {"來源讀取失敗", "缺漏來源", "資料品質"}
        fg_color = _STATUS_ERROR_FG if is_critical else MIDNIGHT_ANALYST.status_warning
        border_color = _STATUS_ERROR_BORDER if is_critical else MIDNIGHT_ANALYST.status_warning
        bg_color = _STATUS_ERROR_BG if is_critical else MIDNIGHT_ANALYST.status_warning_bg
        card.setProperty("cardTone", "error" if is_critical else "warning")

        card.setStyleSheet(
            f"#warningGroupCard {{ background: {bg_color}; "
            f"border: 1px solid {border_color}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)

        header_layout = QHBoxLayout()
        title_label = QLabel(f"{title} ({len(items)})")
        title_label.setWordWrap(True)
        title_label.setMinimumWidth(0)
        title_label.setStyleSheet(f"color: {fg_color}; font-weight: bold; font-size: 13px;")
        header_layout.addWidget(title_label)
        header_layout.addStretch()
        layout.addLayout(header_layout)

        shown = items[:3]
        for w in shown:
            w_label = QLabel(f"• {w}")
            w_label.setWordWrap(True)
            w_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 12px; line-height: 130%;")
            layout.addWidget(w_label)

        if len(items) > 3:
            hidden_text = "\n".join(f"• {w}" for w in items[3:])
            hidden_label = QLabel(hidden_text)
            hidden_label.setWordWrap(True)
            hidden_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; line-height: 130%;")
            hidden_label.setVisible(False)
            layout.addWidget(hidden_label)

            toggle_btn = QPushButton(f"展開其餘 {len(items)-3} 項")
            toggle_btn.setProperty("variant", "secondary")
            toggle_btn.setFixedSize(120, 24)
            toggle_btn.clicked.connect(lambda _checked=False, lbl=hidden_label, btn=toggle_btn: self._toggle_warnings(lbl, btn))
            layout.addWidget(toggle_btn, 0, Qt.AlignLeft)

        return card

    def _toggle_warnings(self, label: QLabel, button: QPushButton):
        visible = label.isVisible()
        label.setVisible(not visible)
        if visible:
            count = len(label.text().strip().split("\n"))
            button.setText(f"展開其餘 {count} 項")
        else:
            button.setText("收合")

    def toPlainText(self) -> str:
        return self._warnings_text

    def setPlainText(self, text: str) -> None:
        self.set_warnings(text.split("\n") if text else [])
